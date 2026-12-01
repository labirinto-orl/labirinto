"""O robô semanal precisa rodar sozinho: datas, novas tentativas, avisos, ensaio e falhas parciais."""
import datetime as dt
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from pipeline import claude, editor, fontes_externas, links, preparar, pubmed, redacao
from pipeline.util import id_semana, segunda_alvo
from tests.test_pipeline import ED1, claude_falso, registros

RAIZ = Path(__file__).resolve().parent.parent


class TestDatas(unittest.TestCase):
    def test_segunda_alvo(self):
        pub = {"2026-W49"}
        self.assertEqual(segunda_alvo(dt.date(2026, 12, 6), pub), dt.date(2026, 12, 7))    # domingo → amanhã
        self.assertEqual(segunda_alvo(dt.date(2026, 12, 7), pub), dt.date(2026, 12, 7))    # nova tentativa na madrugada de segunda
        self.assertEqual(segunda_alvo(dt.date(2026, 12, 7), pub | {"2026-W50"}), dt.date(2026, 12, 14))  # já publicada → próxima
        self.assertEqual(segunda_alvo(dt.date(2026, 12, 1), pub), dt.date(2026, 12, 7))    # terça → próxima segunda
        self.assertEqual(segunda_alvo(dt.date(2026, 11, 30), pub), dt.date(2026, 12, 7))   # hoje: a nº 1 já saiu

    def test_virada_do_ano(self):
        self.assertEqual(id_semana(segunda_alvo(dt.date(2026, 12, 27))), "2026-W53")
        self.assertEqual(id_semana(segunda_alvo(dt.date(2027, 1, 3))), "2027-W01")
        self.assertEqual(id_semana(segunda_alvo(dt.date(2027, 12, 26))), "2027-W52")


class TestErrosDaApi(unittest.TestCase):
    def erro(self, status, texto, nome="APIStatusError"):
        e = type(nome, (Exception,), {})(texto)
        e.status_code = status
        return e

    def test_classifica(self):
        self.assertIn("sem crédito", claude.motivo_fatal(self.erro(400, "Your credit balance is too low to access the Anthropic API")))
        self.assertIn("recusada", claude.motivo_fatal(self.erro(401, "invalid x-api-key", "AuthenticationError")))
        self.assertIn("modelo", claude.motivo_fatal(self.erro(404, "model not found", "NotFoundError")))
        self.assertIsNone(claude.motivo_fatal(self.erro(529, "overloaded")))
        self.assertIsNone(claude.motivo_fatal(self.erro(400, "max_tokens too large")))

    def test_sem_credito_para_na_hora(self):
        chamadas = []
        def http(metodo, caminho, corpo=None, timeout=600):
            chamadas.append(caminho)
            raise claude.ErroApi(400, "invalid_request_error", "Your credit balance is too low to access the Anthropic API")
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-ant-x"}), mock.patch.object(claude, "_http", http), \
             mock.patch.object(claude.time, "sleep") as dorme:
            with self.assertRaises(claude.ErroFatal):
                claude.chamar("claude-haiku-5-5", "s", "u", {"type": "object"})
        self.assertEqual(chamadas, ["/messages"])
        dorme.assert_not_called()


class TestClienteApi(unittest.TestCase):
    """O cliente da API sobrevive às mudanças previsíveis em 5 anos: modelos aposentados, formato, instabilidade."""

    ESQ = {"type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"], "additionalProperties": False}

    def setUp(self):
        claude._SUBSTITUTOS.clear()
        claude.AVISOS.clear()
        claude._ESTRUTURADO = True
        self.env = mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-ant-x"})
        self.env.start()
        self.dorme = mock.patch.object(claude.time, "sleep")
        self.dorme.start()

    def tearDown(self):
        self.env.stop()
        self.dorme.stop()
        claude._ESTRUTURADO = True
        claude._SUBSTITUTOS.clear()
        claude.AVISOS.clear()

    @staticmethod
    def ok(texto, modelo="m"):
        return {"model": modelo, "stop_reason": "end_turn", "usage": {"input_tokens": 10, "output_tokens": 5},
                "content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": texto}]}

    def test_modelo_aposentado_troca_pelo_mais_novo_da_linha(self):
        pedidos = []
        def http(metodo, caminho, corpo=None, timeout=600):
            pedidos.append((caminho, (corpo or {}).get("model")))
            if caminho.startswith("/models"):
                return {"data": [{"id": "claude-sonnet-6", "created_at": "2028-01-01T00:00:00Z"},
                                 {"id": "claude-sonnet-7", "created_at": "2029-05-01T00:00:00Z"},
                                 {"id": "claude-haiku-7", "created_at": "2029-06-01T00:00:00Z"},
                                 {"id": "claude-mythos-7", "created_at": "2029-07-01T00:00:00Z"}], "has_more": False}
            if corpo["model"] == "claude-sonnet-5-5":
                raise claude.ErroApi(404, "not_found_error", "model: claude-sonnet-5-5")
            return self.ok('{"x": 1}', corpo["model"])
        with mock.patch.object(claude, "_http", http):
            self.assertEqual(claude.chamar("claude-sonnet-5-5", "s", "u", self.ESQ), {"x": 1})
            self.assertEqual(claude.chamar("claude-sonnet-5-5", "s", "u", self.ESQ), {"x": 1})   # já sabe a troca
        self.assertEqual(pedidos[-1], ("/messages", "claude-sonnet-7"))
        self.assertEqual(sum(1 for c, _ in pedidos if c.startswith("/models")), 1)
        self.assertIn("claude-sonnet-7", claude.AVISOS[0])

    def test_sem_saida_estruturada_pede_json_pelo_texto(self):
        corpos = []
        def http(metodo, caminho, corpo=None, timeout=600):
            corpos.append(corpo)
            if "output_config" in corpo:
                raise claude.ErroApi(400, "invalid_request_error", "output_config: Extra inputs are not permitted")
            return self.ok('Aqui está:\n```json\n{"x": 2}\n```')
        with mock.patch.object(claude, "_http", http):
            self.assertEqual(claude.chamar("m", "s", "u", self.ESQ), {"x": 2})
        self.assertIn('"required": ["x"]', corpos[-1]["messages"][0]["content"])
        self.assertTrue(claude.AVISOS)

    def test_instabilidade_passageira(self):
        respostas = [claude.ErroApi(529, "overloaded_error", "Overloaded"), TimeoutError("lento"),
                     claude.ErroApi(429, "rate_limit_error", "slow down", "1"), self.ok('{"x": 3}')]
        def http(*a, **k):
            r = respostas.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(claude, "_http", http):
            self.assertEqual(claude.chamar("m", "s", "u", self.ESQ), {"x": 3})

    def test_resposta_fora_do_esquema_repete(self):
        respostas = [self.ok('{"y": 1}'), self.ok('{"x": "texto"}'), self.ok('{"x": 4}')]
        with mock.patch.object(claude, "_http", lambda *a, **k: respostas.pop(0)):
            self.assertEqual(claude.chamar("m", "s", "u", self.ESQ), {"x": 4})

    def test_limite_de_saida_menor(self):
        limites = []
        def http(metodo, caminho, corpo=None, timeout=600):
            limites.append(corpo["max_tokens"])
            if corpo["max_tokens"] > 8192:
                raise claude.ErroApi(400, "invalid_request_error", "max_tokens: 12000 > 8192, which is the maximum allowed")
            return self.ok('{"x": 5}')
        with mock.patch.object(claude, "_http", http):
            self.assertEqual(claude.chamar("m", "s", "u", self.ESQ, max_tokens=12000), {"x": 5})
        self.assertEqual(limites, [12000, 8192])

    def test_conforma(self):
        self.assertTrue(claude.conforma({"x": 1}, self.ESQ))
        self.assertFalse(claude.conforma({"x": True}, self.ESQ))
        self.assertFalse(claude.conforma([], self.ESQ))
        esq = {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}
        self.assertTrue(claude.conforma(["a", "b"], esq))
        self.assertFalse(claude.conforma(["c"], esq))


class TestPreparo(unittest.TestCase):
    def rodar(self, argv, chamar=claude_falso):
        d = Path(tempfile.mkdtemp())
        with mock.patch.object(pubmed, "candidatos", lambda *a, **k: registros()), \
             mock.patch.object(claude, "chamar", chamar), \
             mock.patch.object(fontes_externas, "checar_doi", lambda doi: {"ok": True}), \
             mock.patch.object(fontes_externas, "registro_ensaio", lambda nct: None), \
             mock.patch.object(preparar, "EDICOES", d / "edicoes"), \
             mock.patch.object(preparar, "TMP", d / "tmp"), \
             mock.patch.object(preparar, "edicoes", lambda: [ED1]):
            preparar.main(argv)
        return d

    def test_ensaio_nao_se_parece_com_previa(self):
        d = self.rodar(["--hoje", "2026-12-06", "--ensaio"])
        pr = (d / "tmp" / "previa.md").read_text()
        self.assertIn("<!-- labirinto:ensaio=2026-W50 -->", pr)
        self.assertNotIn("labirinto:edicao=", pr)       # o robô de publicação nunca confunde com uma prévia
        self.assertNotIn("`SEGURAR`", pr)
        self.assertIn("ENSAIO=1", (d / "tmp" / "saida.env").read_text())
        self.assertIsNone(editor.MARCA.search(pr))

    def test_um_estudo_com_erro_nao_derruba_a_edicao(self):
        def chamar(modelo, sistema, usuario, esquema, max_tokens=4000):
            if esquema is preparar.prompts.ESQUEMA_MATERIA and "Matéria a revisar:" not in usuario and "430327631" in usuario:
                raise RuntimeError("timeout")
            return claude_falso(modelo, sistema, usuario, esquema, max_tokens)
        with mock.patch.object(redacao.prompts, "usuario_redacao", lambda reg, area, probs=None: f"PMID {reg['pmid']} " + (
                "Antibiotic Prophylaxis" if reg["original"] == "43063986" else "betahistine")):
            d = self.rodar(["--hoje", "2026-12-06"], chamar)
        ed = json.loads((d / "edicoes" / "2026-W50.json").read_text())
        self.assertNotIn("430327631", {i["pmid"] for i in ed["itens"]})
        self.assertGreaterEqual(len(ed["itens"]), 5)
        self.assertIn("erro técnico", (d / "tmp" / "previa.md").read_text())

    def test_sem_credito_explica_o_motivo(self):
        def chamar(*a, **k):
            raise claude.ErroFatal("A conta da API do Claude está sem crédito.")
        with self.assertRaises(SystemExit):
            d = Path(tempfile.mkdtemp())
            with mock.patch.object(pubmed, "candidatos", lambda *a, **k: registros()), \
                 mock.patch.object(claude, "chamar", chamar), \
                 mock.patch.object(preparar, "TMP", d / "tmp"), \
                 mock.patch.object(preparar, "edicoes", lambda: [ED1]):
                preparar.main(["--hoje", "2026-12-06"])
        self.assertIn("sem crédito", (d / "tmp" / "erro.md").read_text())

    def test_pubmed_fora_do_ar_explica_o_motivo(self):
        d = Path(tempfile.mkdtemp())
        def falha(*a, **k):
            raise RuntimeError("PubMed indisponível: esearch.fcgi")
        with self.assertRaises(SystemExit), mock.patch.object(pubmed, "candidatos", falha), \
             mock.patch.object(preparar, "TMP", d / "tmp"), mock.patch.object(preparar, "edicoes", lambda: [ED1]):
            preparar.main(["--hoje", "2026-12-06"])
        self.assertIn("PubMed", (d / "tmp" / "erro.md").read_text())

    def test_so_alvo(self):
        with mock.patch.object(preparar, "edicoes", lambda: [ED1]):
            saida = io.StringIO()
            with redirect_stdout(saida):
                preparar.main(["--so-alvo", "--hoje", "2026-12-07"])
        self.assertEqual(saida.getvalue().split(), ["id=2026-W50", "data=2026-12-07"])


class TestPublicacao(unittest.TestCase):
    def test_segurada_avisa_uma_vez_so(self):
        ed = json.loads((RAIZ / "data/edicoes/2026-W49.json").read_text())
        dono = {"authorAssociation": "OWNER", "body": "SEGURAR"}
        self.assertEqual(editor.decidir("schedule", [dono], ed)[0], "responder")
        robo = {"authorAssociation": "NONE", "body": editor.AVISO_SEGURADA}
        self.assertEqual(editor.decidir("schedule", [dono, robo], ed)[0], "nada")   # nova tentativa das 9h53 não repete

    def test_aviso_de_edicao_que_nao_saiu(self):
        self.assertEqual(editor.faltou(dt.date(2026, 11, 30), {"2026-W49"}), "")          # em dia
        self.assertIn("não saiu", editor.faltou(dt.date(2026, 12, 7), {"2026-W49"}))     # segunda sem edição
        self.assertEqual(editor.faltou(dt.date(2026, 12, 8), {"2026-W49"}), "")           # só avisa na segunda


class TestRobos(unittest.TestCase):
    def wf(self, nome):
        import yaml
        return yaml.safe_load((RAIZ / ".github/workflows" / nome).read_text())

    def setUp(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("PyYAML ausente")

    def test_todos_os_robos_sao_validos(self):
        for f in (RAIZ / ".github/workflows").glob("*.yml"):
            with self.subTest(robo=f.name):
                w = self.wf(f.name)
                self.assertIn("jobs", w)
                for nome, job in w["jobs"].items():
                    for passo in job.get("steps", []):
                        run = passo.get("run", "")
                        # texto vindo de fora (comentários, títulos, entradas manuais) só entra no shell por variável de ambiente
                        for proibido in ("${{ inputs.", "${{ github.event.comment", "${{ github.event.issue.title", "${{ github.event.issue.body"):
                            self.assertNotIn(proibido, run, f"{nome}: {passo.get('name', '')}")

    def test_domingo_e_segunda_tem_nova_tentativa(self):
        prep = self.wf("preparar.yml")[True]["schedule"]
        pub = self.wf("publicar.yml")[True]["schedule"]
        self.assertEqual([c["cron"] for c in prep], ["17 22 * * 0", "47 1 * * 1"])
        self.assertEqual([c["cron"] for c in pub], ["23 9 * * 1", "53 12 * * 1"])

    def test_sem_dependencias_externas(self):
        """Só a biblioteca padrão do Python: nada para desatualizar ou sumir com os anos."""
        import ast
        import sys
        externos = set()
        for f in [*(RAIZ / "pipeline").glob("*.py"), RAIZ / "site" / "build.py"]:  # gerar_icones.py é ferramenta manual
            for no in ast.walk(ast.parse(f.read_text())):
                if isinstance(no, ast.Import):
                    nomes = [a.name.split(".")[0] for a in no.names]
                elif isinstance(no, ast.ImportFrom) and no.level == 0:
                    nomes = [(no.module or "").split(".")[0]]
                else:
                    continue
                externos |= {n for n in nomes if n and n not in sys.stdlib_module_names and n != "pipeline"}
        self.assertEqual(externos, set())
        self.assertFalse((RAIZ / "requirements.txt").exists())

    def test_robos_sem_instalacao_e_com_flags_de_texto(self):
        for f in (RAIZ / ".github/workflows").glob("*.yml"):
            texto = f.read_text()
            with self.subTest(robo=f.name):
                self.assertNotIn("pip install", texto)
                self.assertNotIn("setup-python", texto)
                self.assertNotRegex(texto, r"(?<![\w/])python (?!3)")
        prep = self.wf("preparar.yml")
        self.assertNotIn("inputs", prep[True]["workflow_dispatch"] or {})
        env = prep["jobs"]["preparar"]["env"]
        self.assertTrue(all("&& 'sim' || 'nao'" in v for v in env.values()), env)
        self.assertIn("--ensaio", (RAIZ / ".github/workflows/ensaio.yml").read_text())


class TestValidador(unittest.TestCase):
    def test_diz_se_o_problema_e_o_rotulo_ou_o_valor(self):
        from pipeline.validar import validar_materia
        ed = json.loads((RAIZ / "data/edicoes/2026-W49.json").read_text())
        it = dict(ed["itens"][0])
        gl = json.loads((RAIZ / "config/glossario.json").read_text())
        it["k"] = [["0,81", "razão de chances para o desfecho primário composto em doze meses de seguimento"]] + it["k"][1:]
        probs = " ".join(validar_materia(it, "0,81 " + it["s30"], gl, checar_tamanho=True))
        self.assertIn('o rótulo do número-chave "0,81"', probs)
        self.assertNotIn('o valor do número-chave "0,81"', probs)


class TestLinks(unittest.TestCase):
    def test_coleta_so_externos(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "a.html").write_text('<a href="https://labirinto-orl.org/x.html">x</a><a href="https://doi.org/10.1/abc">d</a>'
                                             '<link href="https://fonts.googleapis.com/css2?f=1">', encoding="utf-8")
            self.assertEqual(list(links.coletar(Path(d))), ["https://doi.org/10.1/abc"])


class TestSiteGerado(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        sys.path.insert(0, str(RAIZ / "site"))
        import build
        cls.build = build
        cls.dir = Path(tempfile.mkdtemp())
        with redirect_stdout(io.StringIO()):
            build.main(["--saida", str(cls.dir), "--url-base", "http://labirinto-orl.org/", "--hoje", "2026-11-30"])

    def ler(self, rel):
        return (self.dir / rel).read_text(encoding="utf-8")

    def test_404_funciona_em_qualquer_pasta(self):
        h = self.ler("404.html")
        self.assertIn('href="https://labirinto-orl.org/assets/app.css', h)
        self.assertIn('href="https://labirinto-orl.org/index.html"', h)
        self.assertNotRegex(h, r'(?:href|src)="(?!https?://|#|mailto:)[^"]+"')   # nenhum endereço relativo

    def test_enderecos_publicos_em_https(self):
        self.assertIn("Sitemap: https://labirinto-orl.org/sitemap.xml", self.ler("robots.txt"))
        self.assertIn('rel="canonical" href="https://labirinto-orl.org/"', self.ler("index.html"))

    def test_sobre_diz_como_o_texto_e_feito(self):
        h = self.ler("sobre.html")
        self.assertIn("inteligência artificial", h)
        self.assertNotIn("Uma revisão editorial confere cada edição", h)
        self.assertIn("diretrizes e consensos", h)

    def test_materia_avisa_ia_e_arredonda_tempo(self):
        h = self.ler("materias/diretriz-brasileira-perda-auditiva-subita.html")
        self.assertIn("com auxílio de inteligência artificial", h)
        self.assertRegex(h, r"· \d+ min de leitura")
        self.assertNotRegex(h, r"\d+ s de leitura")
        self.assertIn('<b class=longo>Corticosteroide</b>', h)

    def test_correcoes_aparecem_na_materia(self):
        it = dict(json.loads((RAIZ / "data/edicoes/2026-W49.json").read_text())["itens"][0])
        self.assertEqual(self.build.Site.correcoes(it), "")
        it["correcoes"] = [{"data": "2026-12-02", "texto": "O IC 95% do desfecho primário foi corrigido."}]
        self.assertIn("<b>02/12/2026:</b> O IC 95%", self.build.Site.correcoes(it))

    def test_agenda_sem_eventos_passados_e_em_ordem(self):
        h = self.ler("agenda.html")
        anos_meses = re.findall(r"<h2>(\w+) de (\d{4})</h2>", h)
        meses = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
        chaves = [(int(a), meses.index(m)) for m, a in anos_meses]
        self.assertEqual(chaves, sorted(chaves))
        self.assertGreaterEqual(chaves[0], (2026, 10))


if __name__ == "__main__":
    unittest.main()
