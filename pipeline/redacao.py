"""Redação, revisão terminológica e validação de cada matéria; contexto opcional do OpenEvidence."""
from __future__ import annotations

from . import claude, fontes_externas as fx, prompts
from .util import log, slug
from .validar import numeros_sem_fonte, tamanho_tolerado, validar_materia


def _fonte(reg: dict) -> str:
    return f"{reg['titulo']}\n{reg['resumo']}"


def escrever(reg: dict, area: dict, glossario: dict, modelos: dict) -> tuple[dict | None, list[str]]:
    """Devolve (matéria, avisos). Matéria None quando não passou na validação após as tentativas."""
    sistema = prompts.sistema_redacao(glossario)
    problemas: list[str] = []
    materia = None
    quase: list[dict] = []   # versões só com tamanho um pouco acima do limite (números e termos conferidos)
    for tentativa in range(3):
        materia = claude.chamar(modelos["redacao"], sistema, prompts.usuario_redacao(reg, area, problemas or None), prompts.ESQUEMA_MATERIA)
        problemas = validar_materia(materia, _fonte(reg), glossario)
        if not problemas:
            break
        log(f"PMID {reg['pmid']}: tentativa {tentativa + 1} recusada: {problemas}")
        if not validar_materia(materia, _fonte(reg), glossario, checar_tamanho=False) and tamanho_tolerado(materia):
            quase.append(materia)
    if problemas and quase:
        materia, problemas = quase[-1], []
        log(f"PMID {reg['pmid']}: aceita a última versão com texto um pouco acima do limite de tamanho")
    if problemas:
        return None, problemas

    revisada = claude.chamar(modelos["revisao"], prompts.sistema_revisao(glossario), prompts.usuario_revisao(reg, materia), prompts.ESQUEMA_MATERIA)
    revisada["muda"], revisada["tier"] = materia["muda"], materia["tier"]  # o revisor não muda selo nem desenho
    probs_rev = validar_materia(revisada, _fonte(reg), glossario)
    if probs_rev:
        log(f"PMID {reg['pmid']}: revisão descartada ({probs_rev}); mantida a versão validada")
    else:
        materia = revisada
    return materia, []


def contexto_openevidence(reg: dict, materia: dict, glossario: dict, modelos: dict, oe: dict) -> dict | None:
    analise = fx.openevidence_analise(fx.pergunta_openevidence(reg), oe.get("modelo", "oe-v2"))
    if not analise or not analise.get("text"):
        return None
    ctx = claude.chamar(modelos["revisao"], prompts.sistema_contexto(glossario), prompts.usuario_contexto(materia, analise), prompts.ESQUEMA_CONTEXTO, max_tokens=2000)
    if ctx["alinhamento"] == "sem_dados":
        return None
    if numeros_sem_fonte([ctx["texto"]], analise["text"]):
        log(f"PMID {reg['pmid']}: contexto do OpenEvidence com número sem fonte; descartado")
        return None
    refs = fx.referencias_usadas(analise, ctx["refs"])
    return {"texto": ctx["texto"], "alinhamento": ctx["alinhamento"], "refs": refs, "fonte": "OpenEvidence"}


def montar_item(reg: dict, materia: dict, ids_usados: set[str]) -> dict:
    base = slug(materia["t"], 56)
    ident = base if base not in ids_usados else f"{base}-{reg['pmid']}"
    ids_usados.add(ident)
    item = {
        "id": ident, "sec": reg["area"], "j": reg["revista"], "pub": reg.get("pub"),
        "ev": materia["ev"], "tier": materia["tier"], "muda": materia["muda"],
        "o": materia["o"], "t": materia["t"], "k": [[k["valor"], k["rotulo"]] for k in materia["k"]],
        "s30": materia["s30"], "q": materia["q"], "f": materia["f"], "r": materia["r"],
        "c": materia["c"], "p": materia["p"], "doi": reg.get("doi", ""), "pmid": reg["pmid"],
        "nota": reg.get("nota"), "desenho": reg.get("desenho"),
    }
    return item
