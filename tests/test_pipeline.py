"""Ensaio completo do pipeline com PubMed e Claude simulados (sem rede, sem chave)."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import claude, fontes_externas, preparar, prompts, pubmed

RAIZ = Path(__file__).resolve().parent.parent
XML = (RAIZ / "tests/fixtures/pubmed_2_artigos.xml").read_text(encoding="utf-8")
ED1 = json.loads((RAIZ / "data/edicoes/2026-W49.json").read_text())
MATERIA = {i["pmid"]: i for i in ED1["itens"]}


def registros():
    base = pubmed.ler_xml(XML)
    saida = []
    for n in range(4):  # 2 artigos reais, repetidos com PMIDs fictícios para simular uma semana com 8 candidatos
        for r in base:
            c = copy.deepcopy(r)
            c["pmid"] = f"{r['pmid']}{n}" if n else r["pmid"]
            c["original"] = r["pmid"]
            saida.append(c)
    return saida


def claude_falso(modelo, sistema, usuario, esquema, max_tokens=4000):
    claude.USO["chamadas"] += 1
    if "avaliacoes" in esquema["properties"]:
        import re
        pmids = re.findall(r"PMID (\d+)", usuario)
        return {"avaliacoes": [{"pmid": p, "area": "face" if p.startswith("43063986") else "neuro",
                                "desenho": "metanalise", "nota": 80 + (hash(p) % 10), "motivo": "teste"} for p in pmids]}
    if esquema is prompts.ESQUEMA_MATERIA:
        if "Matéria a revisar:" in usuario:
            return json.loads(usuario.split("Matéria a revisar:\n", 1)[1])
        orig = "43063986" if "Antibiotic Prophylaxis" in usuario else "43032763"
        it = MATERIA[orig]
        return {k: it[k] for k in ["t", "o", "ev", "tier", "muda", "s30", "q", "f", "r", "c", "p"]} | {
            "k": [{"valor": v, "rotulo": r} for v, r in it["k"]]}
    if esquema is prompts.ESQUEMA_EDICAO:
        return {"essencial": ["Primeira frase da edição de teste.", "Para aplicar já: dose única.", "Negativos úteis da semana."],
                "leads": [{"area": "face", "texto": "Antibioticoprofilaxia."}, {"area": "neuro", "texto": "Betaistina após Epley."}]}
    raise AssertionError("esquema inesperado")


class TestPipelineSimulado(unittest.TestCase):
    def test_monta_edicao(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            with mock.patch.object(pubmed, "candidatos", lambda *a, **k: registros()), \
                 mock.patch.object(claude, "chamar", claude_falso), \
                 mock.patch.object(fontes_externas, "checar_doi", lambda doi: {"ok": True}), \
                 mock.patch.object(fontes_externas, "registro_ensaio", lambda nct: None), \
                 mock.patch.object(preparar, "EDICOES", d / "edicoes"), \
                 mock.patch.object(preparar, "TMP", d / "tmp"), \
                 mock.patch.object(preparar, "edicoes", lambda: [ED1]):
                preparar.main(["--hoje", "2026-12-06"])
            ed = json.loads((d / "edicoes" / "2026-W50.json").read_text())
            self.assertEqual(ed["num"], 2)
            self.assertEqual(ed["data"], "2026-12-07")
            # continua de onde a edição de estreia parou (20/11), sem buraco entre as edições
            self.assertEqual(ed["periodo"], {"inicio": "2026-11-21", "fim": "2026-12-06"})
            self.assertEqual(ed["janela"], "21/11 a 06/12")
            self.assertEqual(len(ed["essencial"]), 3)
            self.assertGreaterEqual(len(ed["itens"]), 5)
            self.assertEqual(len({i["id"] for i in ed["itens"]}), len(ed["itens"]))
            self.assertFalse({i["id"] for i in ed["itens"]} & {i["id"] for i in ED1["itens"]})
            self.assertEqual([i["sec"] for i in ed["itens"]], sorted([i["sec"] for i in ed["itens"]], key=["oto", "neuro", "rino", "laringo", "fonia", "cp", "ped", "sono", "face"].index))
            pr = (d / "tmp" / "previa.md").read_text()
            self.assertIn("<!-- labirinto:edicao=2026-W50 -->", pr)
            self.assertIn("prévia da edição de 07/12", pr)
            self.assertIn("`SEGURAR`", pr)
            self.assertIn("**1.**", pr)
            env = (d / "tmp" / "saida.env").read_text()
            self.assertIn("EDICAO_ID=2026-W50", env)
            self.assertIn("TITULO=Labirinto nº 2", env)

    def test_janela_de_busca(self):
        sel = {"dias_busca": 7, "dias_busca_max": 21}
        d = preparar.dt.date
        ant = [{"periodo": {"fim": "2026-11-20"}}]
        self.assertEqual(preparar.janela_busca(d(2026, 12, 6), ant, sel), d(2026, 11, 21))   # continua a anterior
        self.assertEqual(preparar.janela_busca(d(2026, 11, 22), ant, sel), d(2026, 11, 15))  # nunca menos de 7 dias
        self.assertEqual(preparar.janela_busca(d(2027, 1, 31), ant, sel), d(2027, 1, 10))    # nunca mais de 21 dias
        self.assertEqual(preparar.janela_busca(d(2026, 12, 6), [], sel), d(2026, 11, 29))


if __name__ == "__main__":
    unittest.main()


class TestConferencia(unittest.TestCase):
    def test_auditoria_avalia_todos(self):
        from pipeline import auditar, triagem
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            with mock.patch.object(pubmed, "candidatos", lambda *a, **k: registros()), \
                 mock.patch.object(claude, "chamar", claude_falso), \
                 mock.patch.object(auditar, "TMP", d), \
                 mock.patch.object(auditar, "edicoes", lambda: [ED1]):
                auditar.main([])
            txt = (d / "auditoria.md").read_text()
            self.assertIn("✅ todos", txt)
            self.assertIn("Conferência da edição nº 1", txt)
            self.assertIn("Artigos avaliados por área", txt)


class TestReforco(unittest.TestCase):
    def test_troca_estudos_e_prioriza_diretriz(self):
        from pipeline import reforcar, triagem
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "edicoes").mkdir()
            ed = copy.deepcopy(ED1)
            ed["itens"] = [i for i in ed["itens"] if i["pmid"] not in {"43063986", "43032763"}]
            (d / "edicoes" / "2026-W49.json").write_text(json.dumps(ed, ensure_ascii=False))
            tirar = ed["itens"][0]["id"]
            with mock.patch.object(pubmed, "baixar", lambda pmids: [r for r in pubmed.ler_xml(XML) if r["pmid"] in pmids]), \
                 mock.patch.object(claude, "chamar", claude_falso), \
                 mock.patch.object(fontes_externas, "checar_doi", lambda doi: {"ok": True}), \
                 mock.patch.object(fontes_externas, "registro_ensaio", lambda nct: None), \
                 mock.patch.object(reforcar, "EDICOES", d / "edicoes"), \
                 mock.patch.object(reforcar, "TMP", d / "tmp"), \
                 mock.patch.object(reforcar, "edicoes", lambda: []):
                reforcar.main(["--edicao", "2026-W49", "--adicionar", "43063986", "--remover", tirar])
            novo = json.loads((d / "edicoes" / "2026-W49.json").read_text())
            self.assertNotIn(tirar, {i["id"] for i in novo["itens"]})
            self.assertIn("43063986", {i["pmid"] for i in novo["itens"]})
            self.assertIn("Entrou", (d / "tmp" / "reforco.md").read_text())
        # diretrizes entram mesmo com a área cheia
        av = [{"pmid": str(n), "area": "oto", "nota": 90 - n, "desenho": "ecr"} for n in range(5)] + \
             [{"pmid": "d", "area": "oto", "nota": 70, "desenho": "diretriz"}]
        av.sort(key=lambda r: -r["nota"])
        sel = triagem.selecionar(av, {"max_itens": 26, "max_por_area": 4, "nota_minima": 60})
        self.assertIn("d", {r["pmid"] for r in sel})
