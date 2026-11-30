"""Busca e leitura de artigos no PubMed (NCBI E-utilities), só com a biblioteca padrão do Python."""
from __future__ import annotations

import datetime as dt
import os
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .util import log

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
MESES_EN = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def _get(endpoint: str, params: dict, tentativas: int = 7) -> str:
    params = dict(params, tool="labirinto", email=os.environ.get("NCBI_EMAIL", ""))
    if os.environ.get("NCBI_API_KEY"):
        params["api_key"] = os.environ["NCBI_API_KEY"]
    url = f"{EUTILS}/{endpoint}?{urllib.parse.urlencode(params)}"
    for n in range(tentativas):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                texto = r.read().decode("utf-8")
            time.sleep(0.12 if "api_key" in params else 0.4)
            return texto
        except Exception as e:  # rede instável, limite de requisições ou manutenção do NCBI
            espera = min(2 ** n, 60)
            log(f"PubMed falhou ({e}); nova tentativa em {espera}s")
            time.sleep(espera)
    raise RuntimeError(f"PubMed indisponível: {endpoint}")


def montar_consultas(fontes: dict) -> list[str]:
    tipos = " OR ".join(f'"{t}"[pt]' for t in fontes["excluir_tipos"])
    esp = " OR ".join(f'"{j}"[ta]' for j in fontes["especialidade"])
    ger = " OR ".join(f'"{j}"[ta]' for j in fontes["gerais"])
    termos = " OR ".join(f'"{t}"[tiab]' if " " in t else f"{t}[tiab]" for t in fontes["termos"])
    base = f"hasabstract NOT ({tipos})"
    diretrizes = ('"Practice Guideline"[pt] OR "Guideline"[pt] OR "Consensus Development Conference"[pt] OR guideline[ti] '
                  'OR guidelines[ti] OR consensus[ti] OR "position statement"[ti] OR "clinical practice"[ti] OR recommendations[ti]')
    # diretrizes e consensos de otorrino publicados em QUALQUER revista, além das acompanhadas
    return [f"({esp}) AND {base}", f"({ger}) AND ({termos}) AND {base}", f"({diretrizes}) AND ({termos}) AND {base}"]


def buscar(consulta: str, inicio: dt.date, fim: dt.date) -> list[str]:
    import json
    texto = _get("esearch.fcgi", {
        "db": "pubmed", "term": consulta, "retmode": "json", "retmax": 3000,
        "datetype": "edat", "mindate": inicio.strftime("%Y/%m/%d"), "maxdate": fim.strftime("%Y/%m/%d"),
    })
    resultado = json.loads(texto).get("esearchresult") or {}
    if "idlist" not in resultado:
        raise RuntimeError(f"PubMed recusou a busca: {texto[:300]}")
    return resultado["idlist"]


def baixar(pmids: list[str], lote: int = 150) -> list[dict]:
    registros = []
    for i in range(0, len(pmids), lote):
        xml = _get("efetch.fcgi", {"db": "pubmed", "retmode": "xml", "id": ",".join(pmids[i:i + lote])})
        registros.extend(ler_xml(xml))
    return registros


def _texto(el) -> str:
    return "".join(el.itertext()).strip() if el is not None else ""


def _data(art) -> str | None:
    ad = art.find(".//ArticleDate")
    if ad is not None and ad.findtext("Year"):
        return f'{ad.findtext("Year")}-{int(ad.findtext("Month")):02d}-{int(ad.findtext("Day")):02d}'
    pd = art.find(".//Journal/JournalIssue/PubDate")
    if pd is None or not pd.findtext("Year"):
        return None
    ano, mes, dia = pd.findtext("Year"), pd.findtext("Month"), pd.findtext("Day")
    if mes:
        m = int(mes) if mes.isdigit() else MESES_EN.get(mes[:3].lower())
        if m:
            return f"{ano}-{m:02d}" + (f"-{int(dia):02d}" if dia and dia.isdigit() else "")
    return ano


def ler_xml(xml: str) -> list[dict]:
    raiz = ET.fromstring(xml)
    saida = []
    for pa in raiz.findall("PubmedArticle"):
        mc = pa.find("MedlineCitation")
        art = mc.find("Article")
        partes = []
        for at in art.findall("Abstract/AbstractText"):
            rotulo = at.get("Label")
            t = _texto(at)
            if t:
                partes.append(f"{rotulo}: {t}" if rotulo else t)
        tipos = [_texto(t) for t in art.findall("PublicationTypeList/PublicationType")]
        doi = ""
        for aid in pa.findall("PubmedData/ArticleIdList/ArticleId"):
            if aid.get("IdType") == "doi":
                doi = _texto(aid)
        if not doi:
            for el in art.findall("ELocationID"):
                if el.get("EIdType") == "doi":
                    doi = _texto(el)
        correcoes = [c.get("RefType") for c in mc.findall("CommentsCorrectionsList/CommentsCorrections")]
        resumo = "\n".join(partes)
        ncts = {_texto(a) for a in mc.findall(".//DataBank[DataBankName='ClinicalTrials.gov']/AccessionNumberList/AccessionNumber")}
        ncts |= set(re.findall(r"NCT\d{8}", resumo))
        saida.append({
            "pmid": mc.findtext("PMID"),
            "titulo": _texto(art.find("ArticleTitle")),
            "resumo": resumo,
            "revista": _texto(art.find("Journal/Title")),
            "revista_abrev": _texto(art.find("Journal/ISOAbbreviation")),
            "tipos": tipos,
            "doi": doi,
            "pub": _data(art),
            "idioma": [_texto(l) for l in art.findall("Language")],
            "coi": _texto(pa.find(".//CoiStatement")),
            "nct": sorted(ncts),
            "retratado": "RetractionIn" in correcoes or "Retracted Publication" in tipos,
            "errata": "ErratumIn" in correcoes,
        })
    return saida


def candidatos(fontes: dict, inicio: dt.date, fim: dt.date, ja_publicados: set[str]) -> list[dict]:
    pmids: list[str] = []
    for consulta in montar_consultas(fontes):
        ids = buscar(consulta, inicio, fim)
        log(f"PubMed: {len(ids)} resultados")
        pmids.extend(i for i in ids if i not in pmids)
    novos = [p for p in pmids if p not in ja_publicados]
    regs = baixar(novos)
    excluir = set(fontes["excluir_tipos"])
    bons = []
    for r in regs:
        if r["retratado"] or excluir & set(r["tipos"]):
            continue
        if len(r["resumo"]) < 400:  # resumo curto demais para escrever matéria confiável
            continue
        if r["idioma"] and not {"eng", "por", "spa"} & set(r["idioma"]):
            continue
        bons.append(r)
    log(f"Candidatos após filtros: {len(bons)} de {len(regs)}")
    return bons
