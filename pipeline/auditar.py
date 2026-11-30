"""Conferência de uma edição: refaz a busca no PubMed para o mesmo período, dá nota a TODOS os artigos encontrados
e mostra se algum estudo bem avaliado ficou de fora. Não muda nada no site.

Uso: python -m pipeline.auditar [--edicao 2026-W49] [--top 25]
Custo: só a triagem (modelo barato), em geral menos de US$ 0,20.
"""
from __future__ import annotations

import argparse
import datetime as dt
import os

from . import claude, pubmed, triagem
from .util import EDICOES, TMP, config, edicoes, ler_json, log


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--edicao", default="")
    ap.add_argument("--top", type=int, default=25)
    args = ap.parse_args(argv)
    site, areas, fontes = config("site"), config("areas"), config("fontes")
    ed = ler_json(EDICOES / f"{args.edicao}.json") if args.edicao else edicoes()[-1]
    per = ed.get("periodo") or {}
    if not per:
        raise SystemExit(f"A edição {ed['id']} não tem período registrado.")
    inicio, fim = dt.date.fromisoformat(per["inicio"]), dt.date.fromisoformat(per["fim"])
    nomes = {a["id"]: a["n"] for a in areas}

    cands = pubmed.candidatos(fontes, inicio, fim, set())
    notas = triagem.avaliar(cands, areas, site["modelos"]["triagem"])
    cob = triagem.resumo_cobertura(cands, notas)
    avaliados = triagem.consolidar(cands, notas)
    posicao = {r["pmid"]: k for k, r in enumerate(avaliados, 1)}
    por_pmid = {r["pmid"]: r for r in avaliados}
    na_edicao = {i["pmid"] for i in ed["itens"]}
    pmids_cand = {c["pmid"] for c in cands}

    linhas = [f"## Conferência da edição nº {ed['num']} ({per['inicio']} a {per['fim']})", "",
              "| | |", "| --- | --- |",
              f"| Artigos encontrados no PubMed (após filtros) | {cob['candidatos']} |",
              f"| Avaliados pelos dois avaliadores | {cob['avaliados']} {'✅ todos' if not cob['sem_nota'] else '⚠️ faltaram ' + str(len(cob['sem_nota']))} |",
              f"| Fora do escopo de otorrino | {cob['fora_do_escopo']} |",
              f"| Dentro do escopo, com nota | {len(avaliados)} |",
              f"| Custo desta conferência | US$ {claude.custo_estimado():.2f} |", "",
              "### Os estudos da edição, na avaliação de hoje",
              "| Estudo | Nota | Posição |", "| --- | --- | --- |"]
    for it in ed["itens"]:
        r = por_pmid.get(it["pmid"])
        if r:
            linhas.append(f"| {it['o'][:90]} | {r['nota']:.0f} | {posicao[it['pmid']]}º de {len(avaliados)} |")
        elif it["pmid"] in pmids_cand:
            linhas.append(f"| {it['o'][:90]} | — | considerado fora do escopo |")
        else:
            linhas.append(f"| {it['o'][:90]} | — | não apareceu na busca deste período |")

    fora = [r for r in avaliados if r["pmid"] not in na_edicao and r["nota"] >= site["selecao"]["nota_minima"]]
    linhas += ["", f"### Bem avaliados (nota ≥ {site['selecao']['nota_minima']}) que não entraram: {len(fora)}",
               "| Nota | Área | Estudo | Revista |", "| --- | --- | --- | --- |"]
    linhas += [f"| {r['nota']:.0f} | {nomes.get(r['area'], r['area'])} | [{r['titulo'][:100]}](https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/) | {r['revista_abrev'] or r['revista']} |"
               for r in fora[:args.top]]
    contagem = {}
    for r in avaliados:
        contagem[r["area"]] = contagem.get(r["area"], 0) + 1
    linhas += ["", "### Artigos avaliados por área", "| Área | Artigos | Na edição |", "| --- | --- | --- |"]
    linhas += [f"| {a['n']} | {contagem.get(a['id'], 0)} | {sum(1 for i in ed['itens'] if i['sec'] == a['id'])} |" for a in areas]
    texto = "\n".join(linhas) + "\n"
    print(texto)
    TMP.mkdir(exist_ok=True)
    (TMP / "auditoria.md").write_text(texto, encoding="utf-8")
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(texto)
    log(f"Conferência concluída: {cob['avaliados']} de {cob['candidatos']} avaliados; {len(fora)} bem avaliados fora da edição")


if __name__ == "__main__":
    main()
