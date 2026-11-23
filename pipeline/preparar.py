"""Monta a edição da semana: busca, triagem, redação, revisão, ajuste do tempo de leitura e prévia.

Uso: python -m pipeline.preparar [--hoje AAAA-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt

from . import claude, fontes_externas as fx, prompts, pubmed, redacao, triagem
from .util import (EDICOES, TMP, config, data_curta, edicoes, fmt_pub, fmt_tempo, id_semana, log,
                   palavras_completa, palavras_resumo, proxima_segunda, salvar_json, tempo_leitura_seg)
from .validar import numeros_sem_fonte, termos_proibidos

SIMBOLO = {"sim": "▲", "disc": "○", "nao": "×"}


def tempos(ed: dict, areas: list[dict], ppm: int) -> tuple[int, int]:
    return (tempo_leitura_seg(palavras_resumo(ed, areas), ppm), tempo_leitura_seg(palavras_completa(ed, areas), ppm))


def abertura(itens: list[dict], areas: list[dict], glossario: dict, modelo: str) -> tuple[list[str], dict]:
    fonte = " ".join(f'{i["t"]} {i["s30"]} {i["ev"]} {" ".join(v for v, _ in i["k"])}' for i in itens)
    problemas: list[str] = []
    for _ in range(2):
        usuario = prompts.usuario_edicao(itens, areas)
        if problemas:
            usuario += "\n\nCorrija: " + "; ".join(problemas)
        resp = claude.chamar(modelo, prompts.sistema_edicao(glossario), usuario, prompts.ESQUEMA_EDICAO, max_tokens=1500)
        ess = resp["essencial"][:3]
        leads = {l["area"]: l["texto"] for l in resp["leads"]}
        problemas = []
        sem = numeros_sem_fonte(ess + list(leads.values()), fonte, fonte_pt=True)
        if sem:
            problemas.append("números sem fonte nas matérias: " + ", ".join(sem))
        problemas += termos_proibidos(ess + list(leads.values()), glossario)
        if len(ess) == 3 and not problemas:
            return ess, leads
    log(f"Abertura recusada ({problemas}); usando as linhas dos três primeiros estudos")
    top = sorted(itens, key=lambda i: -(i.get("nota") or 0))[:3]
    return [i["o"] for i in top], {}


def ordenar(itens: list[dict], areas: list[dict]) -> list[dict]:
    ordem = {a["id"]: n for n, a in enumerate(areas)}
    return sorted(itens, key=lambda i: (ordem.get(i["sec"], 99), -(i.get("nota") or 0)))


def previa_pr(ed: dict, areas: list[dict], site: dict, recusados: list[tuple[dict, list[str]]], n_cand: int, t2: int, t10: int) -> str:
    nomes = {a["id"]: a["n"] for a in areas}
    linhas = [
        f"## Labirinto nº {ed['num']}: prévia da edição de {ed['data'][8:10]}/{ed['data'][5:7]}",
        "",
        f"Esta edição sai **sozinha na segunda às {site['envio']['hora_local']}**. Para segurar, adicione a etiqueta `segurar` "
        "ou feche este pull request. Para corrigir um texto, edite o arquivo da edição nesta mesma página (aba *Files changed*, ícone de lápis).",
        "",
        f"Leitura estimada: resumo {fmt_tempo(t2)} e versão completa {fmt_tempo(t10)}. "
        f"{len(ed['itens'])} estudos escolhidos entre {n_cand} candidatos. Custo estimado da API: US$ {claude.custo_estimado():.2f}.",
        "",
        "### O essencial",
        *[f"- {e}" for e in ed["essencial"]],
    ]
    atual = None
    for i in ed["itens"]:
        if i["sec"] != atual:
            atual = i["sec"]
            linhas += ["", f"### {nomes[atual]}"]
        extra = f" · contexto OpenEvidence: {i['contexto']['alinhamento']}" if i.get("contexto") else ""
        linhas.append(f"- {SIMBOLO[i['muda']]} {i['o']} *({i['j']}, {fmt_pub(i.get('pub'))}; nota {i.get('nota')})* "
                      f"[PubMed](https://pubmed.ncbi.nlm.nih.gov/{i['pmid']}/){extra}")
    if recusados:
        linhas += ["", "### Recusados pelo validador", "Estudos bem avaliados que ficaram fora porque a matéria não passou nas checagens:"]
        linhas += [f"- PMID {r['pmid']} ({r['titulo'][:90]}): {'; '.join(p)[:200]}" for r, p in recusados]
    linhas += ["", "▲ muda algo agora · ○ pode fomentar a discussão · × não muda agora"]
    return "\n".join(linhas) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoje", help="data de referência (AAAA-MM-DD); padrão: hoje")
    args = ap.parse_args(argv)
    hoje = dt.date.fromisoformat(args.hoje) if args.hoje else (dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) - dt.timedelta(hours=3)).date()

    site, areas, fontes, glossario = config("site"), config("areas"), config("fontes"), config("glossario")
    anteriores = edicoes()
    publicados = {i["pmid"] for e in anteriores for i in e["itens"]}
    sel, modelos, ppm = site["selecao"], site["modelos"], site["leitura"]["palavras_por_minuto"]

    segunda = proxima_segunda(hoje)
    inicio = hoje - dt.timedelta(days=sel["dias_busca"])
    cands = pubmed.candidatos(fontes, inicio, hoje, publicados)
    if not cands:
        raise SystemExit("Nenhum candidato encontrado no PubMed nesta semana.")

    avaliados = triagem.consolidar(cands, triagem.avaliar(cands, areas, modelos["triagem"]))
    escolhidos = triagem.selecionar(avaliados, sel)
    log(f"{len(escolhidos)} estudos escolhidos para redação")

    area_por_id = {a["id"]: a for a in areas}
    itens, recusados = [], []
    ids = {i["id"] for e in anteriores for i in e["itens"]}  # endereços já usados em edições anteriores
    for reg in escolhidos:
        if len(itens) >= sel["max_itens"]:
            break
        cr = fx.checar_doi(reg.get("doi", ""))
        if cr.get("retratado"):
            log(f"PMID {reg['pmid']} retratado no Crossref; descartado")
            continue
        materia, problemas = redacao.escrever(reg, area_por_id[reg["area"]], glossario, modelos)
        if materia is None:
            recusados.append((reg, problemas))
            continue
        item = redacao.montar_item(reg, materia, ids)
        if reg.get("nct"):
            registro = fx.registro_ensaio(reg["nct"][0])
            if registro:
                item["registro"] = registro
        itens.append(item)

    if len(itens) < 5:
        raise SystemExit(f"Só {len(itens)} matérias passaram na validação; edição não montada.")

    itens = ordenar(itens, areas)
    ed = {"num": (anteriores[-1]["num"] + 1) if anteriores else 1, "id": id_semana(segunda), "data": segunda.isoformat(),
          "janela": f"{inicio.strftime('%d/%m')} a {hoje.strftime('%d/%m')}", "essencial": [], "leads": {}, "itens": itens}

    # Ajuste do tempo de leitura: sai o estudo de menor nota até caber nos limites de 2 e 10 minutos.
    lim2, lim10 = site["leitura"]["limite_resumo_seg"], site["leitura"]["limite_completo_seg"]
    for _ in range(6):
        ed["essencial"], ed["leads"] = abertura(ed["itens"], areas, glossario, modelos["revisao"])
        t2, t10 = tempos(ed, areas, ppm)
        if t2 <= lim2 and t10 <= lim10:
            break
        pior = min(ed["itens"], key=lambda i: i.get("nota") or 0)
        log(f"Leitura {fmt_tempo(t2)}/{fmt_tempo(t10)} acima do limite; retirando {pior['id']}")
        ed["itens"].remove(pior)

    oe = site.get("openevidence", {})
    if oe.get("ativo") and fx.openevidence_disponivel():
        melhores = sorted(ed["itens"], key=lambda i: -(i.get("nota") or 0))[:oe.get("max_analises_por_edicao", 10)]
        regs = {r["pmid"]: r for r in escolhidos}
        for item in melhores:
            ctx = redacao.contexto_openevidence(regs[item["pmid"]], item, glossario, modelos, oe)
            if ctx:
                item["contexto"] = ctx

    t2, t10 = tempos(ed, areas, ppm)
    ed["gerado_em"] = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"
    ed["uso_api"] = {"chamadas": claude.USO["chamadas"], "custo_estimado_usd": round(claude.custo_estimado(), 2)}
    salvar_json(EDICOES / f"{ed['id']}.json", ed)

    TMP.mkdir(exist_ok=True)
    (TMP / "pr.md").write_text(previa_pr(ed, areas, site, recusados, len(cands), t2, t10), encoding="utf-8")
    (TMP / "saida.env").write_text(
        f"EDICAO_ID={ed['id']}\nEDICAO_NUM={ed['num']}\n"
        f"PR_TITULO=Labirinto nº {ed['num']} ({data_curta(segunda)}): prévia da edição\n", encoding="utf-8")
    log(f"Edição nº {ed['num']} pronta: {len(ed['itens'])} estudos; leitura {fmt_tempo(t2)} / {fmt_tempo(t10)}")


if __name__ == "__main__":
    main()
