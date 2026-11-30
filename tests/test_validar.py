import json
import unittest
from pathlib import Path

from pipeline.validar import numero_suportado, numeros_fonte, numeros_pt, numeros_sem_fonte, termos_proibidos, validar_materia

RAIZ = Path(__file__).resolve().parent.parent


class TestNumeros(unittest.TestCase):
    def test_formatos_pt(self):
        vals = {t: v for t, v, _ in numeros_pt("Em 2.352 pacientes, OR 0,47 (IC 95%: 0,25 a 0,86); −6,8 pontos; 1.281 adultos.")}
        self.assertEqual(vals["2.352"], 2352)
        self.assertEqual(vals["0,47"], 0.47)
        self.assertEqual(vals["1.281"], 1281)
        self.assertIn("6,8", vals)

    def test_formatos_en_e_palavras(self):
        vals = [v for v, _ in numeros_fonte("Forty-one studies (243,454 patients); OR 0.47; p < .001; Ten patients; twenty-eight adults")]
        for esperado in (41, 243454, 0.47, 0.001, 10, 28):
            self.assertIn(esperado, vals)

    def test_arredondamento(self):
        fonte = numeros_fonte("OR 4.46 and 64.1%")
        self.assertTrue(numero_suportado(4.5, 1, fonte))
        self.assertTrue(numero_suportado(64, 0, fonte))
        self.assertFalse(numero_suportado(4.6, 1, fonte))

    def test_numero_inventado_e_barrado(self):
        faltam = numeros_sem_fonte(["Redução de 37% no grupo ativo"], "reduction was 12.3% (p = 0.04)")
        self.assertEqual(faltam, ["37"])

    def test_glossario(self):
        gl = json.loads((RAIZ / "config/glossario.json").read_text())
        achados = termos_proibidos(["Paciente com aparelho auditivo após amigdalectomia; dupilumabe ok"], gl)
        self.assertEqual(len(achados), 2)
        self.assertEqual(termos_proibidos(["Uso de dupilumabe e AASI após tonsilectomia"], gl), [])


class TestEdicaoUm(unittest.TestCase):
    def test_todos_os_numeros_tem_fonte(self):
        gl = json.loads((RAIZ / "config/glossario.json").read_text())
        fontes = json.loads((RAIZ / "tests/fixtures/numeros_resumos.json").read_text())
        ed = json.loads((RAIZ / "data/edicoes/2026-W49.json").read_text())
        for it in ed["itens"]:
            with self.subTest(item=it["id"]):
                self.assertEqual(validar_materia(it, fontes[it["pmid"]], gl), [])


if __name__ == "__main__":
    unittest.main()
