"""Robôs de longo prazo: agenda que se renova sozinha e verificação semanal de saúde."""
import datetime as dt
import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from pipeline import agenda, claude, saude

RAIZ = Path(__file__).resolve().parent.parent
HOJE = dt.date(2026, 12, 1)

PAGINA_ABORL = """<html><body><h1>Eventos</h1>
<h3>XII Combined Meeting + Congresso Norte e Nordeste 2027</h3><p>13/05/2027 - 15/05/2027</p>
<h3>57º Congresso Brasileiro de Otorrinolaringologia e Cirurgia Cérvico-Facial 2027</h3><p>18/11/2027 - 20/11/2027</p>
<h3>Curso Itinerante – Recife – Otologia</h3><p>12/03/2027 - 13/03/2027</p>
<script>window.x = "13/05/2099"</script></body></html>"""
PAGINA_AAO = """<html><body><h2>AAO-HNSF 2028 Annual Meeting &amp; OTO EXPO</h2>
<p>Join us in Chicago, IL, September 23–26, 2028.</p><p>Abstract deadline: March 1, 2028</p></body></html>"""


class TestAgenda(unittest.TestCase):
    def test_conferencia_exige_citacao_e_datas_no_texto(self):
        txt = agenda.texto_da_pagina(PAGINA_AAO.encode())
        ok = {"inicio": "2028-09-23", "fim": "2028-09-26", "citacao": "Chicago, IL, September 23–26, 2028"}
        self.assertEqual(agenda.conferir(ok, txt, HOJE), (True, ""))
        inventado = dict(ok, citacao="Chicago, September 20–23, 2028")
        self.assertFalse(agenda.conferir(inventado, txt, HOJE)[0])
        prazo = {"inicio": "2028-03-01", "fim": "2028-03-01", "citacao": "Abstract deadline: March 1, 2028"}
        self.assertTrue(agenda.conferir(prazo, txt, HOJE)[0])   # data existe na página; o prompt pede para não usar prazos
        mes_errado = dict(ok, inicio="2028-10-23", fim="2028-10-26")
        self.assertFalse(agenda.conferir(mes_errado, txt, HOJE)[0])
        passado = dict(ok, inicio="2026-09-23", fim="2026-09-26", citacao="September 23–26, 2028")
        self.assertFalse(agenda.conferir(passado, txt, HOJE)[0])
        longo = dict(ok, fim="2028-11-30")
        self.assertFalse(agenda.conferir(longo, txt, HOJE)[0])

    def test_texto_ignora_scripts(self):
        txt = agenda.texto_da_pagina(PAGINA_ABORL.encode())
        self.assertIn("13/05/2027 - 15/05/2027", txt)
        self.assertNotIn("2099", txt)

    def test_fmt_d(self):
        self.assertEqual(agenda.fmt_d(dt.date(2027, 6, 30), dt.date(2027, 7, 2)), "30 jun a 2 jul")
        self.assertEqual(agenda.fmt_d(dt.date(2027, 4, 4), dt.date(2027, 4, 4)), "4 abr")

    def test_robo_completo(self):
        d = Path(tempfile.mkdtemp())
        arq_agenda, arq_fontes = d / "agenda.json", d / "fontes.json"
        arq_agenda.write_text(json.dumps([
            {"inicio": "2027-05-13", "fim": "2027-05-15", "d": "13 a 15 mai", "n": "XII Combined Meeting ABORL-CCF + Congresso Norte e Nordeste",
             "l": "Brasil (cidade a confirmar)", "a": "Otorrinolaringologia geral", "tipo": "Congresso", "brasil": True,
             "u": "https://aborlccf.org.br/eventos/", "serie": "combined-aborl"},
            {"inicio": "2026-08-01", "fim": "2026-08-03", "d": "1 a 3 ago", "n": "Evento antigo", "l": "X", "a": "Y", "tipo": "Curso",
             "brasil": False, "u": "https://exemplo.org", "serie": "antigo"}]), encoding="utf-8")
        arq_fontes.write_text(json.dumps({
            "descobrir": [{"url": "https://aborlccf.org.br/eventos/", "a": "Otorrinolaringologia geral", "brasil": True, "prefixo": "aborl"}],
            "series": [{"id": "aao-hnsf", "nome": "AAO-HNSF Annual Meeting", "urls": ["https://www.entnet.org/annual-meeting"],
                        "a": "Otorrinolaringologia geral", "tipo": "Congresso", "brasil": False},
                       {"id": "fora", "nome": "Evento fora do ar", "urls": ["https://fora.example"], "a": "Z", "tipo": "Curso", "brasil": False}]}),
            encoding="utf-8")
        paginas = {"https://www.entnet.org/annual-meeting": agenda.texto_da_pagina(PAGINA_AAO.encode()),
                   "https://aborlccf.org.br/eventos/": agenda.texto_da_pagina(PAGINA_ABORL.encode()), "https://fora.example": None}

        def chamar(modelo, sistema, usuario, esquema, max_tokens=4000):
            if "entnet" in usuario:
                return {"edicoes": [
                    {"nome": "AAO-HNSF 2028 Annual Meeting & OTO EXPO", "inicio": "2028-09-23", "fim": "2028-09-26", "cidade": "Chicago",
                     "pais": "Estados Unidos", "citacao": "Chicago, IL, September 23–26, 2028", "tipo": "Congresso"},
                    {"nome": "AAO-HNSF 2028 (inventado)", "inicio": "2028-09-20", "fim": "2028-09-23", "cidade": "Chicago",
                     "pais": "Estados Unidos", "citacao": "September 20–23, 2028", "tipo": "Congresso"}]}
            return {"edicoes": [
                {"nome": "XII Combined Meeting + Congresso Norte e Nordeste 2027", "inicio": "2027-05-13", "fim": "2027-05-15",
                 "cidade": "", "pais": "Brasil", "citacao": "13/05/2027 - 15/05/2027", "tipo": "Congresso"},
                {"nome": "Curso Itinerante – Recife – Otologia", "inicio": "2027-03-12", "fim": "2027-03-13", "cidade": "Recife",
                 "pais": "Brasil", "citacao": "12/03/2027 - 13/03/2027", "tipo": "Curso"}]}

        with mock.patch.object(agenda, "AGENDA", arq_agenda), mock.patch.object(agenda, "FONTES", arq_fontes), \
             mock.patch.object(agenda, "baixar_texto", lambda u: paginas[u]), mock.patch.object(claude, "chamar", chamar), \
             redirect_stdout(io.StringIO()) as saida:
            agenda.main(["--hoje", HOJE.isoformat()])
        nova = json.loads(arq_agenda.read_text())
        nomes = [g["n"] for g in nova]
        self.assertIn("AAO-HNSF 2028 Annual Meeting & OTO EXPO", nomes)
        self.assertNotIn("AAO-HNSF 2028 (inventado)", nomes)                       # citação não está na página
        self.assertEqual(sum("Combined Meeting" in n for n in nomes), 1)            # não duplica o que já existe
        self.assertIn("Curso Itinerante – Recife – Otologia", nomes)                # evento brasileiro novo descoberto
        self.assertNotIn("Evento antigo", nomes)                                    # passou há mais de 60 dias
        aao = next(g for g in nova if g["serie"] == "aao-hnsf")
        self.assertEqual((aao["d"], aao["l"], aao["brasil"]), ("23 a 26 set", "Chicago, Estados Unidos", False))
        curso = next(g for g in nova if "Recife" in g["n"])
        self.assertEqual((curso["tipo"], curso["l"], curso["brasil"]), ("Curso", "Recife", True))
        self.assertEqual([g["inicio"] for g in nova], sorted(g["inicio"] for g in nova))
        self.assertIn("página inacessível", saida.getvalue())

    def test_fonte_com_varios_eventos_nao_mistura(self):
        base = {"a": "Medicina do sono", "tipo": "Congresso", "brasil": False, "u": "https://x", "serie": "sono"}
        def ev(n, ini, fim):
            i, f = dt.date.fromisoformat(ini), dt.date.fromisoformat(fim)
            return dict(base, n=n, inicio=ini, fim=fim, d=agenda.fmt_d(i, f), l="Cidade, País")
        fssm = ev("8th FSSM Congress (Federation of South East Asia Sleep Medicine)", "2026-12-13", "2026-12-15")
        assm = ev("5th ASSM Annual Meeting (Saudi Society of Sleep Medicine)", "2027-12-02", "2027-12-04")
        lista, rel, vistos = [dict(fssm), dict(assm)], [], set()
        for novo in (ev("Asian Sleep Research Society Congress", "2026-12-03", "2026-12-05"), fssm,
                     ev("Sleep Europe Congress", "2027-02-19", "2027-02-22"), ev("Congreso Latinoamericano de Sueño", "2027-04-15", "2027-04-16"),
                     assm):
            agenda.mesclar(lista, dict(novo), rel, True, vistos)
        self.assertEqual(len(lista), 5)
        self.assertFalse([r for r in rel if r.startswith("datas")], rel)
        self.assertEqual(next(g for g in lista if "FSSM" in g["n"])["inicio"], "2026-12-13")

    def test_nome_parecido_de_outro_congresso_nao_rouba_a_data(self):
        def ev(n, ini, fim):
            i, f = dt.date.fromisoformat(ini), dt.date.fromisoformat(fim)
            return {"serie": "sono", "n": n, "inicio": ini, "fim": fim, "d": agenda.fmt_d(i, f), "l": "Riad, Arábia Saudita",
                    "a": "Medicina do sono", "tipo": "Congresso", "brasil": False, "u": "https://x"}
        lista, rel, vistos = [ev("5th ASSM Annual Meeting (Saudi Society of Sleep Medicine)", "2027-12-02", "2027-12-04")], [], set()
        agenda.mesclar(lista, ev("Annual Meeting of the European Society of Sleep Medicine", "2027-06-12", "2027-06-13"), rel, True, vistos)
        agenda.mesclar(lista, ev("5th ASSM 2027 Annual Meeting", "2027-12-02", "2027-12-04"), rel, True, vistos)
        self.assertEqual(sorted((g["inicio"], g["n"][:9]) for g in lista), [("2027-06-12", "Annual Me"), ("2027-12-02", "5th ASSM ")])
        self.assertEqual(len(rel), 1)

    def test_curso_repetido_no_ano_e_serie_unica(self):
        def ev(serie, n, ini, fim):
            i, f = dt.date.fromisoformat(ini), dt.date.fromisoformat(fim)
            return {"serie": serie, "n": n, "inicio": ini, "fim": fim, "d": agenda.fmt_d(i, f), "l": "Ann Arbor, EUA",
                    "a": "Otologia", "tipo": "Curso", "brasil": False, "u": "https://x"}
        tb = "Temporal Bone Dissection Course (University of Michigan)"
        lista, rel, vistos = [ev("tb", tb, "2027-04-26", "2027-04-30"), ev("tb", tb, "2027-09-27", "2027-10-01")], [], set()
        agenda.mesclar(lista, ev("tb", tb, "2027-04-26", "2027-04-30"), rel, True, vistos)
        agenda.mesclar(lista, ev("tb", tb, "2027-10-04", "2027-10-08"), rel, True, vistos)   # o curso de setembro mudou
        self.assertEqual(sorted(g["inicio"] for g in lista), ["2027-04-26", "2027-10-04"])
        # Série de um evento só: duas datas no mesmo ano na página não fazem o evento oscilar.
        lista, rel, vistos = [ev("cbo", "Congresso Brasileiro de ORL", "2027-11-18", "2027-11-20")], [], set()
        agenda.mesclar(lista, ev("cbo", "57º Congresso Brasileiro de ORL", "2027-11-17", "2027-11-20"), rel, False, vistos)
        agenda.mesclar(lista, ev("cbo", "Curso pré-congresso", "2027-11-16", "2027-11-16"), rel, False, vistos)
        self.assertEqual([(g["inicio"], g["fim"]) for g in lista], [("2027-11-17", "2027-11-20")])
        self.assertEqual(len(rel), 1)

    def test_fontes_reais_bem_formadas(self):
        fontes = json.loads((RAIZ / "config/agenda_fontes.json").read_text())
        ids = [s["id"] for s in fontes["series"]]
        self.assertEqual(len(ids), len(set(ids)))
        for s in fontes["series"]:
            self.assertTrue(s["urls"] and all(u.startswith("https://") for u in s["urls"]), s["id"])
            self.assertIn(s["tipo"], ("Congresso", "Curso", "Prova", "Jornada", "Simpósio"))
        atuais = json.loads((RAIZ / "data/agenda.json").read_text())
        self.assertTrue(all(g.get("serie") in ids for g in atuais))


class TestSaude(unittest.TestCase):
    def test_site_desatualizado(self):
        estado = json.dumps({"edicao": {"id": "2026-W49", "num": 1, "data": "2026-11-30"}}).encode()
        with mock.patch.object(saude, "baixar", lambda *a, **k: (200, estado)):
            self.assertEqual(saude.checar_site("https://x", dt.date(2026, 12, 2))[0], [])
            self.assertEqual(saude.checar_site("https://x", dt.date(2026, 12, 14))[0][0][0], "edicao")
        with mock.patch.object(saude, "baixar", side_effect=OSError("fora")):
            self.assertEqual(saude.checar_site("https://x", HOJE)[0][0][0], "site")

    def test_dominio(self):
        for dias, alerta in ((300, False), (5, False), (2, True), (-3, True)):
            with mock.patch.object(saude, "dias_dominio", return_value=dias):
                self.assertEqual(bool(saude.checar_dominio("labirinto-orl.org", HOJE)[0]), alerta, dias)
        rdap = json.dumps({"events": [{"eventAction": "expiration", "eventDate": "2027-11-30T05:00:00Z"}]}).encode()
        with mock.patch.object(saude, "baixar", return_value=(200, rdap)):
            self.assertEqual(saude.dias_dominio("labirinto-orl.org", HOJE), 364)

    def test_certificado(self):
        with mock.patch.object(saude, "dias_certificado", return_value=60):
            self.assertEqual(saude.checar_certificado("labirinto-orl.org")[0], [])
        with mock.patch.object(saude, "dias_certificado", return_value=5):
            self.assertEqual(saude.checar_certificado("labirinto-orl.org")[0][0][0], "certificado")

    def test_api(self):
        with mock.patch.object(claude, "checar_conta", return_value="A conta da API do Claude está sem crédito."):
            self.assertEqual(saude.checar_api()[0][0][0], "api")
        with mock.patch.object(claude, "checar_conta", return_value=None):
            self.assertEqual(saude.checar_api()[0], [])

    def test_avisos_de_descontinuacao(self):
        respostas = {
            "/repos/o/r/actions/workflows/site.yml/runs?per_page=1&status=completed": {"workflow_runs": [{"id": 7}]},
            "/repos/o/r/actions/runs/7/jobs": {"jobs": [{"id": 70}]},
            "/repos/o/r/check-runs/70/annotations": [
                {"annotation_level": "warning", "message": "Node.js 20 is deprecated. The following actions target Node.js 20 but are being forced to run on Node.js 24"},
                {"annotation_level": "warning", "message": "Unexpected input 'x'"},
                {"annotation_level": "notice", "message": "deprecated but just a notice"}],
        }
        with mock.patch.object(saude, "REPO", "o/r"), mock.patch.object(saude, "gh", lambda c, *a, **k: respostas.get(c, {"workflow_runs": []})):
            achados = saude.avisos_github()
        self.assertEqual(len(achados), 1)
        self.assertIn("Node.js 20 is deprecated", achados[0])

    def test_religa_robo_desativado(self):
        chamadas = []
        def gh(c, metodo="GET", corpo=None):
            chamadas.append((metodo, c))
            if c.endswith("/workflows?per_page=100"):
                return {"workflows": [{"id": 1, "name": "1. Preparar edição", "path": ".github/workflows/preparar.yml", "state": "disabled_inactivity"},
                                      {"id": 2, "name": "Testes", "path": ".github/workflows/testes.yml", "state": "disabled_manually"}]}
            return {}
        with mock.patch.object(saude, "REPO", "o/r"), mock.patch.object(saude, "gh", gh):
            problemas, notas = saude.checar_robos()
        self.assertEqual(problemas, [])
        self.assertIn(("PUT", "/repos/o/r/actions/workflows/1/enable"), chamadas)
        self.assertIn("religado", notas[0])

    def test_aviso_abre_atualiza_e_fecha(self):
        issues, chamadas = [], []
        def gh(c, metodo="GET", corpo=None):
            chamadas.append((metodo, c, corpo))
            if c.startswith("/repos/o/r/issues?labels=saude"):
                return [i for i in issues if i["state"] == "open"]
            if metodo == "POST" and c == "/repos/o/r/issues":
                issues.append({"number": 9, "state": "open", "body": corpo["body"]})
                return issues[-1]
            if metodo == "PATCH" and c == "/repos/o/r/issues/9":
                issues[0].update({k: v for k, v in corpo.items() if k in ("state", "body")})
            return {}
        with mock.patch.object(saude, "REPO", "o/r"), mock.patch.object(saude, "gh", gh):
            saude.avisar([("api", "sem crédito")], [], HOJE)
            self.assertEqual(len(issues), 1)
            n_coment = lambda: sum(1 for m, c, _ in chamadas if m == "POST" and c.endswith("/comments"))
            saude.avisar([("api", "sem crédito")], [], HOJE + dt.timedelta(days=7))      # mesmo problema: sem e-mail novo
            self.assertEqual(n_coment(), 0)
            saude.avisar([("api", "x"), ("dominio", "y")], [], HOJE + dt.timedelta(days=14))  # problema novo: comenta
            self.assertEqual(n_coment(), 1)
            saude.avisar([], [], HOJE + dt.timedelta(days=21))                            # tudo certo: fecha
            self.assertEqual(issues[0]["state"], "closed")

    def test_configuracao_do_pages(self):
        certo = {"build_type": "legacy", "source": {"branch": "gh-pages", "path": "/"}, "cname": "labirinto-orl.org"}
        self.assertEqual(saude.checar_config_pages(certo), [])
        self.assertEqual(saude.checar_config_pages({}), [])
        self.assertEqual(saude.checar_config_pages(dict(certo, build_type="workflow"))[0][0], "fonte")
        self.assertEqual(saude.checar_config_pages(dict(certo, cname=None))[0][0], "dominio-pages")

    def test_publicacao_do_site_sem_acoes_de_terceiros(self):
        site = (RAIZ / ".github/workflows/site.yml").read_text()
        usadas = re.findall(r"uses:\s*(\S+)", site)
        self.assertEqual(usadas, ["actions/checkout@v5"])
        self.assertIn("HEAD:gh-pages", site)
        self.assertIn("public/CNAME", site)
        self.assertIn("estado.json?v=", site)                 # confere o site no ar depois de publicar
        for arq in ("publicar.yml", "agenda.yml", "reforcar.yml", "comecar.yml"):
            wf = (RAIZ / ".github/workflows" / arq).read_text()
            self.assertIn("contents: write", wf, arq)          # quem chama o site precisa poder gravar o ramo gh-pages
            self.assertNotIn("id-token", wf, arq)

    def test_agenda_vazia(self):
        self.assertEqual(saude.checar_agenda(HOJE)[0], [])
        self.assertEqual(saude.checar_agenda(dt.date(2028, 1, 1))[0][0][0], "agenda")


class TestTolerancia(unittest.TestCase):
    def preparar(self, mexer):
        from pipeline import prompts, redacao
        from tests.test_pipeline import claude_falso, registros
        reg = next(r for r in registros() if r["original"] == "43032763")
        base = claude_falso("m", "", "betahistine", prompts.ESQUEMA_MATERIA)
        ruim = mexer(json.loads(json.dumps(base)))
        def chamar(modelo, sistema, usuario, esquema, max_tokens=4000):
            return json.loads(usuario.split("Matéria a revisar:\n", 1)[1]) if "Matéria a revisar:" in usuario else json.loads(json.dumps(ruim))
        glossario = json.loads((RAIZ / "config/glossario.json").read_text())
        area = json.loads((RAIZ / "config/areas.json").read_text())[0]
        with mock.patch.object(claude, "chamar", chamar), redirect_stdout(io.StringIO()):
            return redacao.escrever(reg, area, glossario, {"redacao": "r", "revisao": "r"})

    def test_rotulo_um_pouco_longo_nao_derruba_o_estudo(self):
        def mexer(m):
            m["k"][0]["rotulo"] = "redução da tontura residual em pacientes adultos depois do tratamento"   # 10 palavras (limite 8)
            return m
        materia, problemas = self.preparar(mexer)
        self.assertIsNotNone(materia)
        self.assertEqual(problemas, [])

    def test_numero_inventado_continua_derrubando(self):
        def mexer(m):
            m["o"] = m["o"] + " Em 98765 pacientes."
            return m
        materia, problemas = self.preparar(mexer)
        self.assertIsNone(materia)

    def test_estouro_grande_continua_derrubando(self):
        def mexer(m):
            m["k"][0]["rotulo"] = " ".join(["palavra"] * 14)
            return m
        self.assertIsNone(self.preparar(mexer)[0])


class TestDoi(unittest.TestCase):
    def test_doi_nao_registrado_aponta_para_o_pubmed(self):
        import urllib.error
        from pipeline import fontes_externas as fx
        def nao_achou(url, *a, **k):
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        with mock.patch.object(fx, "_json", nao_achou):
            self.assertIs(fx.checar_doi("10.1/x")["registrado"], False)
        chamadas = []
        def so_doi_org(url, *a, **k):
            chamadas.append(url)
            if "crossref" in url:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
            return {"responseCode": 1}
        with mock.patch.object(fx, "_json", so_doi_org):
            self.assertIs(fx.checar_doi("10.1/jalc")["registrado"], True)   # DOI de outra agência continua valendo
        with mock.patch.object(fx, "_json", side_effect=OSError("rede")):
            self.assertIsNone(fx.checar_doi("10.1/x").get("registrado"))   # sem rede: não mexe no DOI


class TestEstado(unittest.TestCase):
    def test_site_publica_estado_para_a_verificacao(self):
        import sys
        sys.path.insert(0, str(RAIZ / "site"))
        import build
        d = Path(tempfile.mkdtemp())
        with redirect_stdout(io.StringIO()):
            build.main(["--saida", str(d), "--url-base", "https://labirinto-orl.org", "--hoje", "2026-12-01"])
        estado = json.loads((d / "estado.json").read_text())
        self.assertEqual(estado["edicao"]["id"], "2026-W49")
        busca = json.loads((d / "busca.json").read_text())
        self.assertLess(len(json.dumps(busca, ensure_ascii=False)) / len(busca["itens"]), 700)   # índice enxuto


if __name__ == "__main__":
    unittest.main()
