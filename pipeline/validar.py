"""Validador das matérias: números rastreáveis ao resumo, limites de tamanho, campos e glossário."""
from __future__ import annotations

import re

from .prompts import LIMITES
from .util import palavras

UNIDADES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
            "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19}
DEZENAS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
SEMPRE_PERMITIDOS = {0.0, 1.0, 2.0}

_RE_EN = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{3})+(?:\.\d+)?(?![\w])|(?<![\w,])\d+(?:\.\d+)?")
_RE_PT = re.compile(r"(?<![\w,])\d{1,3}(?:\.\d{3})+(?:,\d+)?(?![\d])|(?<![\w.])\d+(?:,\d+)?")


def _palavras_numericas(texto: str) -> list[float]:
    achados = []
    t = texto.lower()
    for m in re.finditer(r"\b(" + "|".join(DEZENAS) + r")(?:[\s-](" + "|".join(k for k in UNIDADES if UNIDADES[k] < 10) + r"))?\b", t):
        achados.append(float(DEZENAS[m.group(1)] + (UNIDADES[m.group(2)] if m.group(2) else 0)))
    for m in re.finditer(r"\b(" + "|".join(UNIDADES) + r")\b", t):
        achados.append(float(UNIDADES[m.group(1)]))
    for m in re.finditer(r"\b(\d+)\s+hundred\b", t):
        achados.append(float(m.group(1)) * 100)
    return achados


def numeros_fonte(texto: str) -> list[tuple[float, int]]:
    """Números de um texto em inglês (resumo do PubMed): vírgula de milhar, ponto decimal."""
    saida = []
    for tok in re.findall(r"(?<![\w.])\.\d+", texto):  # ".001" (p < .001)
        saida.append((float("0" + tok), len(tok) - 1))
    for tok in _RE_EN.findall(texto):
        limpo = tok.replace(",", "")
        dec = len(limpo.split(".")[1]) if "." in limpo else 0
        saida.append((float(limpo), dec))
    saida += [(v, 0) for v in _palavras_numericas(texto)]
    return saida


def numeros_pt(texto: str) -> list[tuple[str, float, int]]:
    """Números de um texto em português: ponto de milhar, vírgula decimal."""
    saida = []
    for tok in _RE_PT.findall(texto):
        limpo = tok.replace(".", "") if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", tok) else tok
        limpo = limpo.replace(",", ".")
        dec = len(limpo.split(".")[1]) if "." in limpo else 0
        saida.append((tok, float(limpo), dec))
    return saida


def numero_suportado(valor: float, dec: int, fonte: list[tuple[float, int]]) -> bool:
    if valor in SEMPRE_PERMITIDOS:
        return True
    for s, _ in fonte:
        if abs(s - valor) < 1e-9:
            return True
        if abs(round(s, dec) - valor) < 1e-9:  # arredondamento permitido (4,46 -> 4,5)
            return True
    return False


def textos_materia(m: dict) -> list[str]:
    partes = [m.get("t", ""), m.get("o", ""), m.get("s30", ""), m.get("q", ""), m.get("c", ""), m.get("p", ""), m.get("ev", "")]
    partes += list(m.get("f", {}).values()) + list(m.get("r", []))
    for k in m.get("k", []):
        partes += list(k.values()) if isinstance(k, dict) else list(k)
    return partes


def numeros_sem_fonte(textos: list[str], texto_fonte: str, fonte_pt: bool = False) -> list[str]:
    if fonte_pt:
        fonte = [(v, d) for _, v, d in numeros_pt(texto_fonte)]
    else:
        fonte = numeros_fonte(texto_fonte)
    faltando = []
    for t in textos:
        for tok, v, d in numeros_pt(t):
            if not numero_suportado(v, d, fonte) and tok not in faltando:
                faltando.append(tok)
    return faltando


def termos_proibidos(textos: list[str], glossario: dict) -> list[str]:
    junto = " \n ".join(textos).lower()
    achados = []
    for ruim, bom in glossario["evitar"]:
        if re.search(r"(?<![\w])" + re.escape(ruim.lower()) + r"(?![\w])", junto):
            achados.append(f'termo "{ruim}" deve ser "{bom}"')
    return achados


def tamanho_tolerado(m: dict) -> bool:
    """Estouros pequenos de tamanho (até 15% ou 3 palavras além do limite). Usado só como última chance,
    depois das 3 tentativas, para não perder um bom estudo por uma palavra a mais num rótulo."""
    def cabe(texto: str, limite: int) -> bool:
        return palavras(texto) <= limite + max(3, -(-limite * 15 // 100))
    if not all(cabe(str(m.get(c, "")), LIMITES[c]) for c in ["t", "o", "s30", "q", "c", "p"]):
        return False
    if not all(cabe(r, LIMITES["r_item"]) for r in m.get("r", [])):
        return False
    for k in m.get("k", []):
        valor, rotulo = (k["valor"], k["rotulo"]) if isinstance(k, dict) else k
        if not (cabe(valor, LIMITES["k_valor"]) and cabe(rotulo, LIMITES["k_rotulo"])):
            return False
    return True


def validar_materia(m: dict, fonte: str, glossario: dict, checar_tamanho: bool = True) -> list[str]:
    problemas = []
    for campo in ["t", "o", "ev", "s30", "q", "c", "p"]:
        if not str(m.get(campo, "")).strip():
            problemas.append(f"campo {campo} vazio")
    if m.get("muda") not in ("sim", "disc", "nao"):
        problemas.append("selo 'muda' inválido")
    if m.get("tier") not in (0, 1, 2, 3, 4):
        problemas.append("tier inválido")
    if len(m.get("k", [])) != 3:
        problemas.append("são necessários exatamente 3 números-chave em k")
    if not 2 <= len(m.get("r", [])) <= 6:
        problemas.append("r deve ter de 2 a 6 resultados")
    for campo in ["pop", "des", "int", "desf", "lim", "coi"]:
        if not str(m.get("f", {}).get(campo, "")).strip():
            problemas.append(f"ficha: campo {campo} vazio")
    if checar_tamanho:
        for campo in ["t", "o", "s30", "q", "c", "p"]:
            n = palavras(m.get(campo, ""))
            if n > LIMITES[campo]:
                problemas.append(f"{campo} tem {n} palavras (máximo {LIMITES[campo]})")
        for i, r in enumerate(m.get("r", [])):
            if palavras(r) > LIMITES["r_item"]:
                problemas.append(f"resultado {i + 1} longo demais")
        for k in m.get("k", []):
            valor, rotulo = (k["valor"], k["rotulo"]) if isinstance(k, dict) else k
            if palavras(valor) > LIMITES["k_valor"]:
                problemas.append(f'o valor do número-chave "{valor}" tem {palavras(valor)} palavras (máximo {LIMITES["k_valor"]})')
            if palavras(rotulo) > LIMITES["k_rotulo"]:
                problemas.append(f'o rótulo do número-chave "{valor}" tem {palavras(rotulo)} palavras (máximo {LIMITES["k_rotulo"]}); '
                                 f'encurte o rótulo, não o valor')
    faltam = numeros_sem_fonte(textos_materia(m), fonte)
    if faltam:
        problemas.append("números que não aparecem no resumo: " + ", ".join(faltam) + " (remova ou use o valor exato do resumo)")
    problemas += termos_proibidos(textos_materia(m), glossario)
    return problemas
