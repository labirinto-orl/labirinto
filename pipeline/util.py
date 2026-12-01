"""Utilidades compartilhadas: caminhos, JSON, datas em português, contagem de palavras e tempo de leitura."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config"
DADOS = RAIZ / "data"
EDICOES = DADOS / "edicoes"
TMP = RAIZ / "tmp"

MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]
MESES_CURTOS = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]


def log(*partes):
    print("[labirinto]", *partes, file=sys.stderr, flush=True)


def ler_json(caminho: Path):
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def salvar_json(caminho: Path, dados, compacto: bool = False):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "w", encoding="utf-8") as f:
        if compacto:
            json.dump(dados, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(dados, f, ensure_ascii=False, indent=2)
        f.write("\n")


def config(nome: str):
    return ler_json(CONFIG / f"{nome}.json")


def url_site(cfg: dict | None = None) -> str:
    """Endereço público do site, sem barra no fim.

    Ordem: variável LABIRINTO_URL (os robôs do GitHub preenchem com o endereço do GitHub Pages ou do domínio
    próprio), depois "url" em config/site.json. Vazio quando nenhum dos dois existe (por exemplo, no computador).
    """
    cfg = cfg if cfg is not None else config("site")
    return publico((os.environ.get("LABIRINTO_URL") or cfg.get("url") or "").strip().rstrip("/"))


def publico(url: str) -> str:
    """Endereços públicos sempre em https (o GitHub Pages entrega https em todo domínio)."""
    if url.startswith("http://") and not url.startswith(("http://localhost", "http://127.0.0.1")):
        return "https://" + url[len("http://"):]
    return url


def edicoes() -> list[dict]:
    """Todas as edições publicadas, da mais antiga para a mais recente."""
    eds = [ler_json(p) for p in sorted(EDICOES.glob("*.json"))]
    return sorted(eds, key=lambda e: e["num"])


def palavras(texto: str) -> int:
    return len([p for p in re.split(r"\s+", texto or "") if p])


def tempo_leitura_seg(n_palavras: int, ppm: int) -> int:
    return round(n_palavras / ppm * 60)


def fmt_tempo(seg: int) -> str:
    if seg < 60:
        return f"{seg} s"
    m, s = divmod(seg, 60)
    return f"{m} min" + (f" {s} s" if s else "")


def palavras_resumo(ed: dict, areas: list[dict]) -> int:
    """Camada de 2 minutos: o essencial, uma linha por estudo e os nomes das áreas presentes."""
    presentes = {i["sec"] for i in ed["itens"]}
    nomes = [a["n"] for a in areas if a["id"] in presentes]
    return palavras(" ".join(ed["essencial"] + [i["o"] for i in ed["itens"]] + nomes))


def palavras_completa(ed: dict, areas: list[dict]) -> int:
    """Camada de 10 minutos: abertura de cada área, título e resumo de 30 segundos de cada estudo."""
    presentes = {i["sec"] for i in ed["itens"]}
    leads = [a["n"] + " " + ed.get("leads", {}).get(a["id"], "") for a in areas if a["id"] in presentes]
    return palavras(" ".join(leads + [i["t"] + " " + i["s30"] for i in ed["itens"]]))


def data_longa(d: dt.date) -> str:
    return f"{DIAS[d.weekday()].capitalize()}, {d.day} de {MESES[d.month - 1]} de {d.year}"


def data_curta(d: dt.date) -> str:
    return f"{d.day} {MESES_CURTOS[d.month - 1]}"


def fmt_pub(pub: str | None) -> str:
    """'2026-11-02' -> '02/11'; '2026-11' -> 'nov'."""
    if not pub:
        return ""
    partes = pub.split("-")
    if len(partes) == 3:
        return f"{partes[2]}/{partes[1]}"
    if len(partes) == 2:
        return MESES_CURTOS[int(partes[1]) - 1]
    return partes[0]


def proxima_segunda(hoje: dt.date) -> dt.date:
    dias = (7 - hoje.weekday()) % 7
    return hoje + dt.timedelta(days=dias or 7)


def id_semana(d: dt.date) -> str:
    ano, semana, _ = d.isocalendar()
    return f"{ano}-W{semana:02d}"


def hoje_brasilia() -> dt.date:
    """Data de hoje em Brasília, pelo fuso oficial (acompanha se o horário de verão voltar); sem a tabela de fusos, UTC-3."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    except Exception:
        return (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=3)).date()


def revista_curta(nome: str) -> str:
    """Nome da revista sem o subtítulo oficial do PubMed.

    'European archives of oto-rhino-laryngology : official journal of the European Federation...' → 'European archives of oto-rhino-laryngology'
    """
    curto = (nome or "").split(" : ")[0].split(": official journal")[0].strip().rstrip(".").strip()
    return (curto[:1].upper() + curto[1:]) if curto else (nome or "")


def segunda_alvo(hoje: dt.date, publicadas: set[str] | frozenset[str] = frozenset()) -> dt.date:
    """Segunda-feira da edição a preparar.

    De terça a domingo, é a próxima segunda. Na própria segunda, é o mesmo dia enquanto a edição dele ainda não
    saiu (por exemplo, numa nova tentativa de madrugada); depois de publicada, passa para a segunda seguinte.
    """
    seg = hoje + dt.timedelta(days=(7 - hoje.weekday()) % 7)
    while id_semana(seg) in publicadas:
        seg += dt.timedelta(days=7)
    return seg


_SOLTAS = {"a", "o", "as", "os", "ao", "aos", "de", "da", "do", "das", "dos", "e", "em", "na", "no", "nas", "nos", "com", "por", "para", "que", "um", "uma"}


def slug(texto: str, limite: int = 60) -> str:
    t = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    if len(t) > limite:
        t = t[:limite].rsplit("-", 1)[0]
    partes = t.split("-")
    while len(partes) > 1 and partes[-1] in _SOLTAS:
        partes.pop()
    t = "-".join(partes)
    return t or "materia"
