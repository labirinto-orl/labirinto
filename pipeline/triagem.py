"""Triagem: duas avaliações independentes (editor clínico e metodologista) e seleção da edição."""
from __future__ import annotations

from . import claude, prompts
from .util import log

LOTE = 20


def _chamar_lote(modelo: str, perfil: str, lote: list[dict], areas: list[dict], esquema: dict, max_tokens: int) -> dict:
    """Avalia um lote. Uma falha passageira não derruba a semana: o lote fica para a repescagem."""
    try:
        return claude.chamar(modelo, prompts.SISTEMA_TRIAGEM[perfil], prompts.usuario_triagem(lote, areas), esquema, max_tokens=max_tokens)
    except claude.ErroFatal:
        raise
    except Exception as erro:
        log(f"Triagem {perfil}: lote de {len(lote)} falhou ({type(erro).__name__}: {erro}); fica para a repescagem")
        return {"avaliacoes": []}


def avaliar(candidatos: list[dict], areas: list[dict], modelo: str) -> dict[str, dict]:
    esquema = prompts.esquema_triagem(areas)
    notas: dict[str, dict] = {}
    for perfil, ordem in (("A", candidatos), ("B", list(reversed(candidatos)))):
        for i in range(0, len(ordem), LOTE):
            lote = ordem[i:i + LOTE]
            resp = _chamar_lote(modelo, perfil, lote, areas, esquema, 7000)
            for av in resp["avaliacoes"]:
                notas.setdefault(av["pmid"], {})[perfil] = av
        for tentativa in range(2):  # repesca: nenhum artigo pode ficar sem nota
            faltam = [c for c in candidatos if perfil not in notas.get(c["pmid"], {})]
            if not faltam:
                break
            log(f"Triagem {perfil}: {len(faltam)} sem nota; nova tentativa")
            for i in range(0, len(faltam), 10):
                resp = _chamar_lote(modelo, perfil, faltam[i:i + 10], areas, esquema, 4000)
                for av in resp["avaliacoes"]:
                    notas.setdefault(av["pmid"], {})[perfil] = av
        log(f"Triagem {perfil}: {sum(1 for n in notas.values() if perfil in n)} de {len(candidatos)} avaliados")
    return notas


def resumo_cobertura(candidatos: list[dict], notas: dict[str, dict]) -> dict:
    """Quantos candidatos receberam as duas notas, quantos ficaram fora do escopo e quais ficaram sem nota."""
    pmids = [c["pmid"] for c in candidatos]
    duas = [p for p in pmids if {"A", "B"} <= set(notas.get(p, {}))]
    fora = [p for p in duas if "fora" in (notas[p]["A"]["area"], notas[p]["B"]["area"])]
    return {"candidatos": len(pmids), "avaliados": len(duas), "fora_do_escopo": len(fora),
            "sem_nota": [p for p in pmids if p not in set(duas)]}


def consolidar(candidatos: list[dict], notas: dict[str, dict]) -> list[dict]:
    """Junta as duas notas. Descarta o que qualquer avaliador pôs fora do escopo ou o que ficou sem as duas notas."""
    saida = []
    for r in candidatos:
        n = notas.get(r["pmid"], {})
        if "A" not in n or "B" not in n:
            continue
        a, b = n["A"], n["B"]
        if "fora" in (a["area"], b["area"]):
            continue
        area = a["area"] if a["area"] == b["area"] else (a["area"] if a["nota"] >= b["nota"] else b["area"])
        saida.append({**r, "area": area, "desenho": b["desenho"], "nota": round((a["nota"] + b["nota"]) / 2, 1),
                      "motivo": a["motivo"], "notas": [a["nota"], b["nota"]]})
    return sorted(saida, key=lambda x: -x["nota"])


def selecionar(avaliados: list[dict], selecao: dict, folga: int = 6) -> list[dict]:
    """Os melhores acima da nota mínima, respeitando o teto por área. Traz alguns extras de reserva
    para substituir matérias que falharem na validação."""
    por_area: dict[str, int] = {}
    escolhidos = []
    limite = selecao["max_itens"] + folga
    # diretrizes e consensos formais bem avaliados entram sempre, sem disputar o teto da área
    for r in avaliados:
        if r.get("desenho") == "diretriz" and r["nota"] >= selecao["nota_minima"]:
            escolhidos.append(r)
            por_area[r["area"]] = por_area.get(r["area"], 0) + 1
    for r in avaliados:
        if r in escolhidos:
            continue
        if r["nota"] < selecao["nota_minima"]:
            break
        if por_area.get(r["area"], 0) >= selecao["max_por_area"]:
            continue
        escolhidos.append(r)
        por_area[r["area"]] = por_area.get(r["area"], 0) + 1
        if len(escolhidos) >= limite:
            break
    return escolhidos
