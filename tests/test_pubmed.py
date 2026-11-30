import unittest
from pathlib import Path

from pipeline import pubmed
from pipeline.util import config

XML = (Path(__file__).resolve().parent / "fixtures/pubmed_2_artigos.xml").read_text(encoding="utf-8")


class TestPubMed(unittest.TestCase):
    def test_leitura_xml(self):
        regs = {r["pmid"]: r for r in pubmed.ler_xml(XML)}
        a = regs["43063986"]
        self.assertEqual(a["doi"], "10.1055/a-3010-5633")
        self.assertEqual(a["pub"], "2026-11-20")
        self.assertTrue(a["resumo"].startswith("AIMS AND BACKGROUND:"))
        self.assertIn("243,454", a["resumo"])
        self.assertEqual(a["revista_abrev"], "Facial Plast Surg")
        self.assertFalse(a["retratado"])
        b = regs["43032763"]
        self.assertEqual(b["pub"], "2026")
        self.assertEqual(b["doi"], "10.22038/ijorl.2026.97375.4208")

    def test_consultas(self):
        consultas = pubmed.montar_consultas(config("fontes"))
        self.assertEqual(len(consultas), 3)
        self.assertIn("Practice Guideline", consultas[2])  # diretrizes de qualquer revista
        self.assertIn('"Laryngoscope"[ta]', consultas[0])
        self.assertIn('NOT ("Case Reports"[pt]', consultas[0])
        self.assertIn('tinnitus[tiab]', consultas[1])


if __name__ == "__main__":
    unittest.main()
