import json
import tempfile
import unittest
from pathlib import Path

from pipeline.checar import checar
import importlib.util

_spec = importlib.util.spec_from_file_location("site_build", Path(__file__).resolve().parent.parent / "site" / "build.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
build = _mod.main


class TestSite(unittest.TestCase):
    def test_gera_site_completo(self):
        with tempfile.TemporaryDirectory() as d:
            build(["--saida", d, "--hoje", "2026-11-29", "--url-base", "https://gabriel.github.io/labirinto"])
            out = Path(d)
            ed = json.loads(Path("data/edicoes/2026-W49.json").read_text())
            idx = (out / "index.html").read_text()
            self.assertIn("O essencial", idx)
            self.assertIn('data-modo="10"', idx)
            self.assertIn("manifest.webmanifest", idx)
            for it in ed["itens"]:
                pag = out / "materias" / f"{it['id']}.html"
                self.assertTrue(pag.exists(), it["id"])
                self.assertIn('data-base="../"', pag.read_text())
            busca = json.loads((out / "busca.json").read_text())
            self.assertEqual(len(busca["itens"]), len(ed["itens"]))
            man = json.loads((out / "manifest.webmanifest").read_text())
            self.assertEqual(man["display"], "standalone")
            self.assertNotIn("__VERSAO__", (out / "sw.js").read_text())
            self.assertIn('class="estreia"', idx)
            self.assertIn('id="faixa"', idx)                      # linha "salve na tela de início" no topo
            self.assertIn('class="card appcard"', idx)            # convite para salvar na tela de início
            self.assertNotIn("assine.html", idx)                  # sem newsletter
            mat = (out / "materias" / f"{ed['itens'][0]['id']}.html").read_text()
            self.assertIn("data-materia=", mat)
            self.assertIn('class="sg"', mat)                      # siglas tocáveis
            self.assertIn('class="entenda"', mat)                 # "Entenda os números e as siglas"
            self.assertIn('class="seq"', mat)                     # próximo estudo
            self.assertTrue((out / "glossario.html").exists())
            self.assertNotIn("editor", json.loads(Path("config/site.json").read_text()))  # o site não identifica ninguém
            for pag in out.rglob("*.html"):
                self.assertNotIn("Editor responsável", pag.read_text(), pag.name)
            self.assertIn("data-tamanho", mat)
            self.assertIn("https://gabriel.github.io/labirinto/materias/", (out / "feed.xml").read_text())
            self.assertIn("gabriel.github.io/labirinto", (out / "instalar.html").read_text())
            self.assertFalse((out / "CNAME").exists())             # sem domínio próprio ainda
            self.assertFalse((out / "assine.html").exists())
            for icone in ("icon-192.png", "icon-512.png", "maskable-512.png", "apple-touch-icon.png", "og.png"):
                self.assertTrue((out / "icons" / icone).exists(), icone)

    def test_edicoes_sem_erros(self):
        self.assertEqual(checar(), [])


if __name__ == "__main__":
    unittest.main()
