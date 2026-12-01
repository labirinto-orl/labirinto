"""Monta a edição da semana: busca, triagem, redação, revisão, ajuste do tempo de leitura e prévia.

Uso: python -m pipeline.preparar [--hoje AAAA-MM-DD]
"""
from __future__ import annotations

import argparse
import datetime as dt

from . import claude, fontes_externas as fx, prompts, pubmed, redacao, triagem
from .util import (EDICOES, TMP, config, data_curta, edicoes, fmt_pub, fmt_tempo, hoje_brasilia, id_semana, log,
                   palavras_completa, palavras_resumo, revista_curta, salvar_json, segunda_alvo, tempo_leitura_seg)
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
        try:
            resp = claude.chamar(modelo, prompts.sistema_edicao(glossario), usuario, prompts.ESQUEMA_EDICAO, max_tokens=3000)
        except claude.ErroFatal:
            raise
        except Exception as erro:
            log(f"Abertura: erro na API ({type(erro).__name__}: {erro})")
            break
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


def janela_busca(hoje: dt.date, anteriores: list[dict], sel: dict) -> dt.date:
    """Início da busca: o dia seguinte ao fim da edição anterior, para não deixar buracos entre as edições.

    Nunca menos que `dias_busca` dias nem mais que `dias_busca_max` dias para trás.
    """
    minimo = hoje - dt.timedelta(days=sel["dias_busca"])
    limite = hoje - dt.timedelta(days=sel.get("dias_busca_max", 21))
    fim_anterior = (anteriores[-1].get("periodo") or {}).get("fim") if anteriores else None
    if not fim_anterior:
        return minimo
    continuacao = dt.date.fromisoformat(fim_anterior) + dt.timedelta(days=1)
    return max(min(continuacao, minimo), limite)


def previa(ed: dict, areas: list[dict], site: dict, recusados: list[tuple[dict, list[str]]], n_cand: int, t2: int, t10: int,
           cobertura: dict | None = None, avaliados: list[dict] | None = None, ensaio: bool = False) -> str:
    """Texto da prévia que chega ao editor por e-mail (issue do GitHub). Os estudos vão numerados para o REMOVER.

    No ensaio, a marca é outra (labirinto:ensaio=...), para o robô de publicação nunca confundir o teste com uma prévia.
    """
    nomes = {a["id"]: a["n"] for a in areas}
    dia = f"{ed['data'][8:10]}/{ed['data'][5:7]}"
    if ensaio:
        topo = [
            f"<!-- labirinto:ensaio={ed['id']} -->",
            f"## Ensaio: como ficaria a prévia do Labirinto nº {ed['num']} ({dia})",
            "",
            "**Isto é só um teste do robô. Nada foi publicado nem guardado, e os comandos abaixo não valem aqui.** "
            "A prévia de verdade chega no domingo à noite, neste mesmo formato.",
            "",
        ]
    else:
        topo = [
            f"<!-- labirinto:edicao={ed['id']} -->",
            f"## Labirinto nº {ed['num']}: prévia da edição de {dia}",
            "",
            f"**Não precisa fazer nada.** A edição é publicada sozinha na segunda, {dia}, por volta das 6h30.",
            "",
            "Se quiser mudar algo, responda este e-mail (ou comente aqui) com uma destas palavras, cada uma na sua linha:",
            "",
            "| Escreva | Para |",
            "| --- | --- |",
            "| `SEGURAR` | não publicar esta edição |",
            "| `REMOVER 4` | tirar o estudo nº 4 (vários: `REMOVER 4, 9`) |",
            "| `MANTER 4` | desfazer a remoção do nº 4 |",
            "| `PUBLICAR` | publicar agora, sem esperar a segunda |",
            "",
            "O robô responde em 1 ou 2 minutos confirmando o que entendeu.",
            "",
        ]
    linhas = [
        *topo,
        *([f"> **Aviso do robô:** {a}" for a in claude.AVISOS] + [""] if claude.AVISOS else []),
        f"Leitura estimada: resumo em {fmt_tempo(t2)} e versão completa em {fmt_tempo(t10)}. "
        f"{len(ed['itens'])} estudos escolhidos entre {n_cand} candidatos publicados de {ed['janela']}. "
        f"Custo da API nesta edição: cerca de US$ {claude.custo_estimado():.2f}.",
        "",
        "### O essencial",
        *[f"- {x}" for x in ed["essencial"]],
    ]
    atual = None
    for n, i in enumerate(ed["itens"], 1):
        if i["sec"] != atual:
            atual = i["sec"]
            linhas += ["", f"### {nomes[atual]}"]
        extra = f" · contexto OpenEvidence: {i['contexto']['alinhamento']}" if i.get("contexto") else ""
        nota = f"{i['nota']:.0f}" if isinstance(i.get("nota"), (int, float)) else "–"
        linhas.append(f"**{n}.** {SIMBOLO[i['muda']]} {i['o']} *({revista_curta(i['j'])}, {fmt_pub(i.get('pub'))}; nota {nota})* "
                      f"[PubMed](https://pubmed.ncbi.nlm.nih.gov/{i['pmid']}/){extra}  ")
    if recusados:
        linhas += ["", "### Recusados pelo validador", "Estudos bem avaliados que ficaram de fora porque a matéria não passou nas checagens:"]
        linhas += [f"- PMID {r['pmid']} ({r['titulo'][:90]}): {'; '.join(p)[:200]}" for r, p in recusados]
    if cobertura:
        sem = cobertura["sem_nota"]
        linhas += ["", "### Conferência",
                   f"- {cobertura['avaliados']} de {cobertura['candidatos']} artigos receberam as duas notas"
                   + (" (todos)." if not sem else f"; sem nota: {', '.join(sem[:20])}."),
                   f"- {cobertura['fora_do_escopo']} ficaram fora do escopo de otorrino."]
    if avaliados:
        dentro = {i["pmid"] for i in ed["itens"]}
        fora = [r for r in avaliados if r["pmid"] not in dentro][:30]
        if fora:
            linhas += ["", f"<details><summary>Os {len(fora)} mais bem avaliados que ficaram de fora</summary>", ""]
            linhas += [f"- {r['nota']:.0f} · {nomes.get(r['area'], r['area'])} · {r['titulo'][:110]} "
                       f"([PubMed](https://pubmed.ncbi.nlm.nih.gov/{r['pmid']}/))" for r in fora]
            linhas += ["", "</details>"]
    linhas += ["", "▲ muda algo agora · ○ pode fomentar a discussão · × não muda agora"]
    return "\n".join(linhas) + "\n"


def falhar(motivo: str):
    """Para a preparação com uma explicação em português, que vai para o aviso por e-mail."""
    TMP.mkdir(exist_ok=True)
    (TMP / "erro.md").write_text(motivo + "\n", encoding="utf-8")
    raise SystemExit(motivo)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoje", help="data de referência (AAAA-MM-DD); padrão: hoje, em Brasília")
    ap.add_argument("--ensaio", action="store_true", help="faz tudo, mas marca a prévia como teste")
    ap.add_argument("--so-alvo", action="store_true", help="só diz qual edição seria preparada (id=...)")
    args = ap.parse_args(argv)
    hoje = dt.date.fromisoformat(args.hoje) if args.hoje else hoje_brasilia()

    anteriores = edicoes()
    segunda = segunda_alvo(hoje, {e["id"] for e in anteriores})
    if args.so_alvo:
        print(f"id={id_semana(segunda)}\ndata={segunda.isoformat()}")
        return

    site, areas, fontes, glossario = config("site"), config("areas"), config("fontes"), config("glossario")
    publicados = {i["pmid"] for e in anteriores for i in e["itens"]}
    sel, modelos, ppm = site["selecao"], site["modelos"], site["leitura"]["palavras_por_minuto"]

    inicio = janela_busca(hoje, anteriores, sel)
    log(f"Edição de {segunda:%d/%m} ({id_semana(segunda)}); buscando estudos publicados de {inicio:%d/%m} a {hoje:%d/%m}")
    try:
        cands = pubmed.candidatos(fontes, inicio, hoje, publicados)
    except Exception as erro:
        falhar(f"O PubMed não respondeu ({erro}). Costuma ser manutenção passageira do NCBI.")
    if not cands:
        falhar("O PubMed não trouxe nenhum artigo novo de otorrino no período. Isso é muito raro; vale olhar se a busca mudou.")

    try:
        notas = triagem.avaliar(cands, areas, modelos["triagem"])
        cobertura = triagem.resumo_cobertura(cands, notas)
        avaliados = triagem.consolidar(cands, notas)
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
            if cr.get("registrado") is False:
                log(f"PMID {reg['pmid']}: DOI {reg['doi']} ainda não registrado; a matéria aponta para o PubMed")
                reg["doi"] = ""
            try:
                materia, problemas = redacao.escrever(reg, area_por_id[reg["area"]], glossario, modelos)
            except claude.ErroFatal:
                raise
            except Exception as erro:  # um estudo com problema técnico não derruba a edição inteira
                log(f"PMID {reg['pmid']}: erro ao escrever ({type(erro).__name__}: {erro}); estudo pulado")
                recusados.append((reg, [f"erro técnico ao escrever ({type(erro).__name__})"]))
                continue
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
            falhar(f"Só {len(itens)} matérias passaram nas checagens (o mínimo é 5), então a edição não foi montada.")

        itens = ordenar(itens, areas)
        ed = {"num": (anteriores[-1]["num"] + 1) if anteriores else 1, "id": id_semana(segunda), "data": segunda.isoformat(),
              "janela": f"{inicio.strftime('%d/%m')} a {hoje.strftime('%d/%m')}",
              "periodo": {"inicio": inicio.isoformat(), "fim": hoje.isoformat()}, "essencial": [], "leads": {}, "itens": itens}

        # Ajuste do tempo de leitura: sai o estudo de menor nota até caber nos limites de 2 e 10 minutos.
        lim2, lim10 = site["leitura"]["limite_resumo_seg"], site["leitura"]["limite_completo_seg"]
        for _ in range(6):
            ed["essencial"], ed["leads"] = abertura(ed["itens"], areas, glossario, modelos["revisao"])
            t2, t10 = tempos(ed, areas, ppm)
            if t2 <= lim2 and t10 <= lim10:
                break
            candidatos_saida = [i for i in ed["itens"] if i.get("desenho") != "diretriz"] or ed["itens"]
            pior = min(candidatos_saida, key=lambda i: i.get("nota") or 0)  # diretrizes nunca saem por falta de espaço
            log(f"Leitura {fmt_tempo(t2)}/{fmt_tempo(t10)} acima do limite; retirando {pior['id']}")
            ed["itens"].remove(pior)

        oe = site.get("openevidence", {})
        if oe.get("ativo") and fx.openevidence_disponivel():
            melhores = sorted(ed["itens"], key=lambda i: -(i.get("nota") or 0))[:oe.get("max_analises_por_edicao", 10)]
            regs = {r["pmid"]: r for r in escolhidos}
            for item in melhores:
                try:
                    ctx = redacao.contexto_openevidence(regs[item["pmid"]], item, glossario, modelos, oe)
                except claude.ErroFatal:
                    raise
                except Exception as erro:  # o contexto é opcional
                    log(f"PMID {item['pmid']}: contexto do OpenEvidence falhou ({erro})")
                    ctx = None
                if ctx:
                    item["contexto"] = ctx
    except claude.ErroFatal as erro:
        falhar(str(erro))

    t2, t10 = tempos(ed, areas, ppm)
    ed["gerado_em"] = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds") + "Z"
    ed["uso_api"] = {"chamadas": claude.USO["chamadas"], "custo_estimado_usd": round(claude.custo_estimado(), 2)}
    salvar_json(EDICOES / f"{ed['id']}.json", ed)

    TMP.mkdir(exist_ok=True)
    (TMP / "previa.md").write_text(previa(ed, areas, site, recusados, len(cands), t2, t10, cobertura, avaliados, ensaio=args.ensaio),
                                   encoding="utf-8")
    (TMP / "saida.env").write_text(
        f"EDICAO_ID={ed['id']}\nEDICAO_NUM={ed['num']}\nENSAIO={1 if args.ensaio else 0}\n"
        f"TITULO=Labirinto nº {ed['num']} ({data_curta(segunda)}): prévia da edição\n", encoding="utf-8")
    log(f"Edição nº {ed['num']} pronta: {len(ed['itens'])} estudos; leitura {fmt_tempo(t2)} / {fmt_tempo(t10)}")


if __name__ == "__main__":
    main()
