"""Revisão pelo editor por e-mail: SEGURAR, REMOVER, MANTER e PUBLICAR."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from pipeline import editor

RAIZ = Path(__file__).resolve().parent.parent
ED = json.loads((RAIZ / "data/edicoes/2026-W49.json").read_text())


def c(texto, quem="OWNER"):
    return {"authorAssociation": quem, "body": texto}


class TestComandos(unittest.TestCase):
    def test_le_comandos_e_ignora_citacao(self):
        self.assertEqual(editor.comandos("Remover 4, 9 e 12"), [("remover", [4, 9, 12])])
        self.assertEqual(editor.comandos("Segurar, por favor"), [("segurar", [])])
        self.assertEqual(editor.comandos("ok\n\nEm dom., 6 de dez. de 2026 às 19:30, Labirinto escreveu:\n> SEGURAR"), [])
        self.assertEqual(editor.comandos("| `SEGURAR` | não publicar esta edição |"), [])
        self.assertEqual(editor.comandos("Acho que pode publicar"), [])

    def test_so_o_dono_manda(self):
        st = editor.estado([c("SEGURAR", "NONE"), c("REMOVER 2", "CONTRIBUTOR")], len(ED["itens"]))
        self.assertFalse(st["segurada"])
        self.assertEqual(st["remover"], set())

    def test_estado_acumula(self):
        st = editor.estado([c("REMOVER 2, 5"), c("SEGURAR"), c("MANTER 5"), c("REMOVER 99")], len(ED["itens"]))
        self.assertTrue(st["segurada"])
        self.assertEqual(st["remover"], {2})
        self.assertEqual(st["invalidos"], {99})


class TestDecisao(unittest.TestCase):
    def test_segunda_publica_sem_comentarios(self):
        acao, texto = editor.decidir("schedule", [], ED)
        self.assertEqual(acao, "publicar")
        self.assertIn(f"{len(ED['itens'])} estudos", texto)

    def test_segunda_respeita_segurar(self):
        acao, texto = editor.decidir("schedule", [c("SEGURAR")], ED)
        self.assertEqual(acao, "responder")
        self.assertIn("não foi publicada", texto)

    def test_resposta_confirma_remocao(self):
        acao, texto = editor.decidir("issue_comment", [c("REMOVER 3")], ED)
        self.assertEqual(acao, "responder")
        self.assertIn("3. " + ED["itens"][2]["o"], texto)

    def test_publicar_na_hora(self):
        acao, _ = editor.decidir("issue_comment", [c("SEGURAR"), c("PUBLICAR")], ED)
        self.assertEqual(acao, "publicar")

    def test_comentario_sem_comando_nao_responde(self):
        self.assertEqual(editor.decidir("issue_comment", [c("Ficou ótima!")], ED)[0], "nada")

    def test_nao_publica_quase_vazia(self):
        acao, texto = editor.decidir("schedule", [c("REMOVER " + ", ".join(str(n) for n in range(1, len(ED["itens"]) - 2)))], ED)
        self.assertEqual(acao, "responder")
        self.assertIn("sobrariam só 3", texto)


class TestAplicar(unittest.TestCase):
    def test_remove_e_mantem_abertura_sem_chave(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "2026-W49.json").write_text(json.dumps(ED, ensure_ascii=False))
            with mock.patch.object(editor, "EDICOES", d), \
                 mock.patch("pipeline.preparar.abertura", side_effect=RuntimeError("sem chave")):
                ed = editor.aplicar("2026-W49", [1, 2])
            self.assertEqual(len(ed["itens"]), len(ED["itens"]) - 2)
            self.assertEqual(ed["removidos_pelo_editor"], [ED["itens"][0]["pmid"], ED["itens"][1]["pmid"]])
            self.assertEqual(ed["essencial"], ED["essencial"])


if __name__ == "__main__":
    unittest.main()


class TestVerificar(unittest.TestCase):
    def test_mensagens_claras(self):
        from pipeline import verificar
        self.assertFalse(verificar.checar_pages("")[0])
        self.assertIn("gh-pages", verificar.checar_pages("workflow  https://x.github.io/labirinto/")[1])
        self.assertFalse(verificar.checar_pages("legacy main https://x.github.io/labirinto/")[0])
        self.assertTrue(verificar.checar_pages("legacy gh-pages https://labirinto-orl.org/")[0])
        ok, txt = verificar.checar_claude("", {"triagem": "m"})
        self.assertFalse(ok)
        self.assertIn("ANTHROPIC_API_KEY", txt)
        self.assertIn("sk-ant-", verificar.checar_claude("abc", {"triagem": "m"})[1])
        from pipeline import claude
        def sem_credito(metodo, caminho, corpo=None, timeout=600):
            raise claude.ErroApi(400, "invalid_request_error", "Your credit balance is too low to access the API")
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-ant-x"}), mock.patch.object(claude, "_http", sem_credito):
            self.assertIn("sem crédito", verificar.checar_claude("sk-ant-x", {"triagem": "m"})[1])
        with mock.patch.dict("os.environ", {"ANTHROPIC_API_KEY": "sk-ant-x"}), \
             mock.patch.object(claude, "_http", lambda *a, **k: {"content": [], "usage": {}}):
            self.assertTrue(verificar.checar_claude("sk-ant-x", {"triagem": "m", "redacao": "r", "revisao": "r"})[0])
