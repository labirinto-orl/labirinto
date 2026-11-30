"""Revisão da edição pelo editor, por respostas ao e-mail da prévia (comentários na issue do GitHub).

Comandos, um por linha, em maiúsculas ou minúsculas:
  SEGURAR        não publicar esta edição
  PUBLICAR       publicar agora (também libera uma edição segurada)
  REMOVER 4      tirar o estudo nº 4 da edição (vários: REMOVER 4, 9 e 12)
  MANTER 4       desfazer a remoção do nº 4

Só valem comentários do dono do repositório. O texto citado da resposta de e-mail (linhas com ">" e
"Em ... escreveu:") é ignorado.

Uso (pelos robôs do GitHub):
  python -m pipeline.editor revisar --issue tmp/issue.json --evento schedule|issue_comment|workflow_dispatch
      lê a prévia e os comentários, decide o que fazer e escreve tmp/decisao.env e tmp/resposta.md
  python -m pipeline.editor aplicar --edicao 2026-W50 [--remover 4,9]
      tira os estudos removidos do arquivo da edição e refaz a abertura (o essencial e as aberturas das áreas)
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess

from .util import EDICOES, TMP, config, edicoes, hoje_brasilia, id_semana, ler_json, log, salvar_json, url_site

MARCA = re.compile(r"<!--\s*labirinto:edicao=([0-9]{4}-W[0-9]{2})\s*-->")
COMANDO = re.compile(r"^\s*[*`]*(remover|manter)[*`]*\b[\s:]*((?:\d+|[,;]|\se\s|\s)+)[.!]?\s*$"
                     r"|^\s*[*`]*(segurar|publicar)[*`]*\b[^\d]{0,40}$", re.IGNORECASE)
CITACAO = re.compile(r"^\s*>|^\s*(em|on)\s.*(escreveu|wrote)\s*:?\s*$|^\s*-----", re.IGNORECASE)
MINIMO_ITENS = 5
AVISO_SEGURADA = ("Hoje a edição **não foi publicada** porque está segurada. "
                  "Para publicar, responda `PUBLICAR`. Se não fizer nada, a prévia do próximo domingo substitui esta.")


def comandos(texto: str) -> list[tuple[str, list[int]]]:
    """Comandos de um comentário, na ordem em que aparecem. Para no início do texto citado."""
    achados = []
    for linha in (texto or "").splitlines():
        if CITACAO.search(linha):
            break
        m = COMANDO.match(linha)
        if m and m.group(1):
            achados.append((m.group(1).lower(), [int(n) for n in re.findall(r"\d+", m.group(2))]))
        elif m:
            achados.append((m.group(3).lower(), []))
    return achados


def do_editor(comentarios: list[dict]) -> list[dict]:
    return [c for c in comentarios if c.get("authorAssociation") == "OWNER"]


def estado(comentarios: list[dict], n_itens: int) -> dict:
    """Resultado de todos os comandos do editor, do mais antigo para o mais recente."""
    st = {"segurada": False, "publicar": False, "remover": set(), "invalidos": set()}
    for c in do_editor(comentarios):
        for verbo, nums in comandos(c.get("body", "")):
            if verbo == "segurar":
                st["segurada"], st["publicar"] = True, False
            elif verbo == "publicar":
                st["segurada"], st["publicar"] = False, True
            else:
                validos = {n for n in nums if 1 <= n <= n_itens}
                st["invalidos"] |= set(nums) - validos
                if verbo == "remover":
                    st["remover"] |= validos
                else:
                    st["remover"] -= validos
    return st


def _lista(ed: dict, numeros) -> str:
    return "\n".join(f"- {n}. {ed['itens'][n - 1]['o']}" for n in sorted(numeros))


def decidir(evento: str, comentarios: list[dict], ed: dict) -> tuple[str, str]:
    """Devolve (ação, texto da resposta). Ações: publicar, responder, nada."""
    n = len(ed["itens"])
    st = estado(comentarios, n)
    restantes = n - len(st["remover"])
    url = url_site()
    pagina = f"{url}/edicoes/{ed['id']}.html" if url else ""

    situacao = []
    if st["remover"]:
        situacao.append(f"Sairão da edição {len(st['remover'])} estudo(s):\n{_lista(ed, st['remover'])}")
    if st["invalidos"]:
        situacao.append(f"Não existe estudo com o(s) número(s) {', '.join(map(str, sorted(st['invalidos'])))}; a prévia vai do 1 ao {n}.")

    if evento == "issue_comment":
        meus = do_editor(comentarios)
        ultimos = comandos(meus[-1].get("body", "")) if meus else []
        if not ultimos:
            return "nada", ""
        publicar_agora = st["publicar"]  # um PUBLICAR ainda não desfeito por um SEGURAR posterior
    else:  # segunda de manhã (agenda) ou disparo manual
        publicar_agora = not st["segurada"]
        if st["segurada"]:
            ja_avisou = any("não foi publicada** porque está segurada" in (c.get("body") or "")
                            for c in comentarios if c.get("authorAssociation") != "OWNER")
            return ("nada", "") if ja_avisou else ("responder", AVISO_SEGURADA)

    if publicar_agora:
        if restantes < MINIMO_ITENS:
            return "responder", (f"Não publiquei: sobrariam só {restantes} estudos (o mínimo é {MINIMO_ITENS}). "
                                 "Responda `MANTER` e o número de algum estudo removido e depois `PUBLICAR`.")
        texto = f"Edição nº {ed['num']} publicada com {restantes} estudos."
        if pagina:
            texto += f" Veja em {pagina}"
        if st["remover"]:
            texto += f"\n\nRetirados a seu pedido:\n{_lista(ed, st['remover'])}"
        return "publicar", texto

    if st["segurada"]:
        partes = ["Entendido: a edição está **segurada** e não será publicada na segunda. Para liberar, responda `PUBLICAR`."]
    else:
        partes = ["Entendido. A edição será publicada na segunda por volta das 6h30."]
    return "responder", "\n\n".join(partes + situacao)


def aplicar(edicao_id: str, remover: list[int]) -> dict:
    caminho = EDICOES / f"{edicao_id}.json"
    ed = ler_json(caminho)
    if not remover:
        return ed
    saem = {ed["itens"][n - 1]["id"] for n in remover if 1 <= n <= len(ed["itens"])}
    ed["removidos_pelo_editor"] = [i["pmid"] for i in ed["itens"] if i["id"] in saem]
    ed["itens"] = [i for i in ed["itens"] if i["id"] not in saem]
    presentes = {i["sec"] for i in ed["itens"]}
    ed["leads"] = {k: v for k, v in ed.get("leads", {}).items() if k in presentes}
    try:  # refaz o essencial e as aberturas sem os estudos retirados
        from . import preparar
        ess, leads = preparar.abertura(ed["itens"], config("areas"), config("glossario"), config("site")["modelos"]["revisao"])
        ed["essencial"] = ess
        if leads:
            ed["leads"] = {k: v for k, v in leads.items() if k in presentes}
    except Exception as erro:  # sem chave ou sem rede: mantém o texto anterior
        log(f"Abertura não refeita ({erro}); mantendo o essencial anterior")
    salvar_json(caminho, ed)
    log(f"Edição {edicao_id}: {len(saem)} estudo(s) retirado(s), {len(ed['itens'])} ficam")
    return ed


def faltou(hoje=None, publicadas: set[str] | None = None) -> str:
    """Texto do aviso quando a edição desta segunda não saiu; vazio quando está tudo em dia (ou não é segunda)."""
    hoje = hoje or hoje_brasilia()
    if hoje.weekday() != 0:
        return ""
    alvo = id_semana(hoje)
    publicadas = publicadas if publicadas is not None else {e["id"] for e in edicoes()}
    if alvo in publicadas:
        return ""
    return (f"A edição desta segunda ({hoje:%d/%m}) **não saiu**: não havia prévia pronta para publicar.\n\n"
            "Isso acontece quando o robô de domingo não conseguiu preparar a edição (o motivo costuma estar num aviso "
            "anterior, como falta de crédito na API do Claude ou o PubMed fora do ar).\n\n"
            "**Para resolver:** na aba **Actions** do repositório, abra **1. Preparar edição**, clique em **Run workflow** "
            "e, quando a prévia chegar por e-mail, responda `PUBLICAR`. Se preferir, peça ajuda ao Claude.\n\n"
            "O site continua no ar com a edição anterior.\n")


def _edicao_do_ramo(edicao_id: str) -> dict:
    texto = subprocess.run(["git", "show", f"origin/edicao/{edicao_id}:data/edicoes/{edicao_id}.json"],
                           check=True, capture_output=True, text=True).stdout
    return json.loads(texto)


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("revisar")
    r.add_argument("--issue", required=True)
    r.add_argument("--evento", required=True)
    a = sub.add_parser("aplicar")
    a.add_argument("--edicao", required=True)
    a.add_argument("--remover", default="")
    sub.add_parser("faltou")
    args = ap.parse_args(argv)

    if args.cmd == "faltou":
        print(faltou(), end="")
        return
    if args.cmd == "aplicar":
        aplicar(args.edicao, [int(n) for n in re.findall(r"\d+", args.remover)])
        return

    issue = ler_json(args.issue)
    m = MARCA.search(issue.get("body", ""))
    TMP.mkdir(exist_ok=True)
    if not m:
        acao, resposta, ed = "nada", "", None
        log("Esta issue não é uma prévia do Labirinto")
    else:
        ed = _edicao_do_ramo(m.group(1))
        acao, resposta = decidir(args.evento, issue.get("comments", []), ed)
    st = estado(issue.get("comments", []), len(ed["itens"])) if ed else {"remover": set()}
    (TMP / "resposta.md").write_text(resposta + "\n", encoding="utf-8")
    (TMP / "decisao.env").write_text(
        f"ACAO={acao}\nEDICAO_ID={m.group(1) if m else ''}\nEDICAO_NUM={ed['num'] if ed else ''}\n"
        f"REMOVER={','.join(map(str, sorted(st['remover'])))}\n", encoding="utf-8")
    log(f"Decisão: {acao}")


if __name__ == "__main__":
    main()
