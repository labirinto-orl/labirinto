"""Checagens com fontes externas: Crossref (DOI e retratações), ClinicalTrials.gov e OpenEvidence (opcional)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request

from .util import log

UA = {"User-Agent": "Labirinto/1.0 (mailto:%s)" % os.environ.get("NCBI_EMAIL", "contato@labirinto-orl.org")}


def _json(url: str, dados: dict | None = None, cabecalhos: dict | None = None, timeout: int = 60):
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(url, data=corpo, headers={**UA, **(cabecalhos or {})})
    if corpo is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


# ---------------------------------------------------------------- Crossref

def checar_doi(doi: str) -> dict:
    """Confirma que o DOI existe e procura avisos de retratação ou correção registrados no Crossref.

    "registrado": False quando nem o Crossref nem o doi.org conhecem o DOI (revista que ainda não registrou);
    aí a matéria aponta para o PubMed, em vez de um link que daria erro.
    """
    if not doi:
        return {"ok": False, "motivo": "sem DOI"}
    try:
        msg = _json(f"https://api.crossref.org/works/{urllib.parse.quote(doi)}")["message"]
    except urllib.error.HTTPError as e:
        if e.code != 404:
            return {"ok": None, "motivo": f"Crossref indisponível ({e})"}
        try:  # outras agências (DataCite, JaLC, mEDRA) também registram DOIs: quem responde por todas é o doi.org
            _json(f"https://doi.org/api/handles/{urllib.parse.quote(doi)}", timeout=30)
            return {"ok": None, "registrado": True, "motivo": "DOI fora do Crossref"}
        except urllib.error.HTTPError as e2:
            return {"ok": None, "registrado": False if e2.code == 404 else None, "motivo": f"doi.org respondeu {e2.code}"}
        except Exception as e2:
            return {"ok": None, "motivo": f"doi.org indisponível ({e2})"}
    except Exception as e:
        return {"ok": None, "motivo": f"Crossref indisponível ({e})"}
    avisos = [u.get("type", "") for u in msg.get("updated-by", [])]
    retratado = any("retract" in a or "withdraw" in a for a in avisos)
    return {"ok": not retratado, "retratado": retratado, "registrado": True, "avisos": avisos}


# ---------------------------------------------------------------- ClinicalTrials.gov

def registro_ensaio(nct: str) -> dict | None:
    try:
        d = _json(f"https://clinicaltrials.gov/api/v2/studies/{nct}?fields=protocolSection.identificationModule,protocolSection.statusModule,protocolSection.sponsorCollaboratorsModule")
    except Exception as e:
        log(f"ClinicalTrials.gov indisponível para {nct}: {e}")
        return None
    ps = d.get("protocolSection", {})
    return {
        "nct": nct,
        "url": f"https://clinicaltrials.gov/study/{nct}",
        "status": ps.get("statusModule", {}).get("overallStatus", ""),
        "patrocinador": ps.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {}).get("name", ""),
    }


# ---------------------------------------------------------------- OpenEvidence (API oficial, acesso sob solicitação)

def openevidence_disponivel() -> bool:
    return bool(os.environ.get("OPENEVIDENCE_API_KEY"))


def openevidence_analise(pergunta: str, modelo: str = "oe-v2") -> dict | None:
    """POST /analysis da API do OpenEvidence. Devolve {'text', 'references'} ou None se falhar."""
    if not openevidence_disponivel():
        return None
    try:
        return _json(
            "https://api.openevidence.com/analysis",
            {"text": pergunta, "model": modelo},
            {"Authorization": f"Token {os.environ['OPENEVIDENCE_API_KEY']}", "Accept": "application/json"},
            timeout=180,
        )
    except Exception as e:
        log(f"OpenEvidence falhou: {e}")
        return None


def pergunta_openevidence(reg: dict) -> str:
    return ("How does the following new study fit with current clinical practice guidelines and prior evidence? "
            "Summarize what was already known, whether this study confirms, extends or contradicts it, and cite guidelines when available.\n\n"
            f"Study: {reg['titulo']} ({reg['revista']}).\nAbstract: {reg['resumo'][:2500]}")


def referencias_usadas(analise: dict, chaves: list[int]) -> list[dict]:
    saida = []
    for r in analise.get("references", []):
        if r.get("citation_key") in chaves:
            det = r.get("reference_detail", {}) or {}
            url = det.get("url") or (f"https://doi.org/{det['doi']}" if det.get("doi") else "")
            if not url:
                continue
            saida.append({
                "titulo": det.get("title") or r.get("reference_text", "")[:160],
                "fonte": det.get("journal_short_name") or det.get("journal_name") or "",
                "ano": (det.get("publication_date") or "")[:4],
                "url": url,
            })
    return saida[:3]
