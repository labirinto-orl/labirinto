"""Reforça uma edição já publicada: tira estudos fracos e escreve matérias para estudos melhores, pelo PMID.

Uso: python -m pipeline.reforcar --edicao 2026-W49 --adicionar 42981831,42982504 --remover id-da-materia,outro-id
Os estudos novos passam pela mesma triagem, redação, validação de números e revisão da edição semanal.
"""
from __future__ import annotations

import argparse
import re

from . import claude, fontes_externas as fx, preparar, pubmed, redacao, triagem
from .util import EDICOES, TMP, config, edicoes, fmt_tempo, ler_json, log, salvar_json


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--edicao", required=True)
    ap.add_argument("--adicionar", default="")
    ap.add_argument("--remover", default="")
    args = ap.parse_args(argv)
    site, areas, glossario = config("site"), config("areas"), config("glossario")
    modelos, ppm = site["modelos"], site["leitura"]["palavras_por_minuto"]
    caminho = EDICOES / f"{args.edicao}.json"
    ed = ler_json(caminho)
    relatorio = [f"## Reforço da edição nº {ed['num']}", ""]

    tirar = [x.strip() for x in args.remover.split(",") if x.strip()]
    saiu = [i for i in ed["itens"] if i["id"] in tirar]
    ed["itens"] = [i for i in ed["itens"] if i["id"] not in tirar]
    relatorio += [f"- Saiu: {i['o']}" for i in saiu]

    pmids = re.findall(r"\d+", args.adicionar)
    ja = {i["pmid"] for e in edicoes() for i in e["itens"]} | {i["pmid"] for i in ed["itens"]}
    pmids = [p for p in pmids if p not in ja]
    if pmids:
        regs = pubmed.baixar(pmids)
        avaliados = {r["pmid"]: r for r in triagem.consolidar(regs, triagem.avaliar(regs, areas, modelos["triagem"]))}
        area_por_id = {a["id"]: a for a in areas}
        ids = {i["id"] for e in edicoes() for i in e["itens"]}
        for p in pmids:
            reg = avaliados.get(p)
            if not reg:
                relatorio.append(f"- PMID {p}: considerado fora do escopo; não entrou")
                continue
            cr = fx.checar_doi(reg.get("doi", ""))
            if cr.get("retratado"):
                relatorio.append(f"- PMID {p}: retratado; não entrou")
                continue
            if cr.get("registrado") is False:
                reg["doi"] = ""  # DOI ainda não registrado: a matéria aponta para o PubMed
            materia, problemas = redacao.escrever(reg, area_por_id[reg["area"]], glossario, modelos)
            if materia is None:
                relatorio.append(f"- PMID {p}: a matéria não passou no validador ({'; '.join(problemas)[:160]})")
                continue
            item = redacao.montar_item(reg, materia, ids)
            if reg.get("nct"):
                registro = fx.registro_ensaio(reg["nct"][0])
                if registro:
                    item["registro"] = registro
            ed["itens"].append(item)
            relatorio.append(f"- Entrou (nota {reg['nota']:.0f}): {item['o']}")

    ed["itens"] = preparar.ordenar(ed["itens"], areas)
    lim2, lim10 = site["leitura"]["limite_resumo_seg"], site["leitura"]["limite_completo_seg"]
    for _ in range(6):
        ed["essencial"], ed["leads"] = preparar.abertura(ed["itens"], areas, glossario, modelos["revisao"])
        t2, t10 = preparar.tempos(ed, areas, ppm)
        if t2 <= lim2 and t10 <= lim10:
            break
        candidatos = [i for i in ed["itens"] if i.get("desenho") != "diretriz"] or ed["itens"]
        pior = min(candidatos, key=lambda i: i.get("nota") or 55)
        relatorio.append(f"- Saiu para caber no tempo de leitura: {pior['o']}")
        ed["itens"].remove(pior)
    t2, t10 = preparar.tempos(ed, areas, ppm)
    relatorio += ["", f"{len(ed['itens'])} estudos; leitura {fmt_tempo(t2)} / {fmt_tempo(t10)}; custo US$ {claude.custo_estimado():.2f}."]
    salvar_json(caminho, ed)
    TMP.mkdir(exist_ok=True)
    (TMP / "reforco.md").write_text("\n".join(relatorio) + "\n", encoding="utf-8")
    log("\n".join(relatorio))


if __name__ == "__main__":
    main()
