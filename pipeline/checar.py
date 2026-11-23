"""Confere as edições antes de publicar: estrutura, áreas, selos, glossário e tempo de leitura.

Uso: python -m pipeline.checar        (sai com erro se algo estiver errado)
"""
from __future__ import annotations

import sys

from .util import config, edicoes, fmt_tempo, palavras_completa, palavras_resumo, tempo_leitura_seg
from .validar import termos_proibidos, textos_materia

CAMPOS = ["id", "sec", "j", "ev", "tier", "muda", "o", "t", "k", "s30", "q", "f", "r", "c", "p", "pmid"]


def checar(eds: list[dict] | None = None) -> list[str]:
    site, areas, gl = config("site"), config("areas"), config("glossario")
    ids_areas = {a["id"] for a in areas}
    eds = eds if eds is not None else edicoes()
    erros, avisos, ids = [], [], set()
    for ed in eds:
        rot = f"edição nº {ed.get('num')}"
        for campo in ("num", "id", "data", "essencial", "itens"):
            if campo not in ed:
                erros.append(f"{rot}: falta o campo {campo}")
        if len(ed.get("essencial", [])) != 3:
            erros.append(f"{rot}: 'essencial' deve ter 3 frases")
        for it in ed.get("itens", []):
            r = f"{rot}, {it.get('id', '?')}"
            for campo in CAMPOS:
                if campo not in it or it[campo] in ("", None, []):
                    erros.append(f"{r}: campo {campo} ausente ou vazio")
            if it.get("sec") not in ids_areas:
                erros.append(f"{r}: área '{it.get('sec')}' não existe em config/areas.json")
            if it.get("muda") not in ("sim", "disc", "nao"):
                erros.append(f"{r}: selo inválido")
            if it.get("tier") not in (0, 1, 2, 3, 4):
                erros.append(f"{r}: tier inválido")
            if len(it.get("k", [])) != 3:
                erros.append(f"{r}: precisa de 3 números-chave")
            if it.get("id") in ids:
                erros.append(f"{r}: id repetido (vira endereço da página; precisa ser único)")
            ids.add(it.get("id"))
            avisos += [f"{r}: {t}" for t in termos_proibidos(textos_materia(it), gl)]
        ppm = site["leitura"]["palavras_por_minuto"]
        t2, t10 = tempo_leitura_seg(palavras_resumo(ed, areas), ppm), tempo_leitura_seg(palavras_completa(ed, areas), ppm)
        if t2 > site["leitura"]["limite_resumo_seg"]:
            avisos.append(f"{rot}: resumo com {fmt_tempo(t2)} (alvo: até {fmt_tempo(site['leitura']['limite_resumo_seg'])})")
        if t10 > site["leitura"]["limite_completo_seg"]:
            avisos.append(f"{rot}: versão completa com {fmt_tempo(t10)} (alvo: até {fmt_tempo(site['leitura']['limite_completo_seg'])})")
    for a in avisos:
        print("aviso:", a)
    return erros


def main():
    erros = checar()
    for e in erros:
        print("ERRO:", e)
    if erros:
        sys.exit(1)
    print("Edições conferidas: tudo certo.")


if __name__ == "__main__":
    main()
