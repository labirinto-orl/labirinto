"""Robô "Atualizar agenda" (todo dia 5): mantém a agenda de congressos e cursos viva por anos, sem ninguém.

Para cada evento que se repete (config/agenda_fontes.json → "series"), lê as páginas oficiais e pede ao Claude
as próximas edições com datas. Nada entra sem prova: a resposta precisa trazer um trecho copiado da página
(“citação”), e o robô confere que esse trecho está mesmo no texto, com o dia, o mês e o ano da edição.
Também lê páginas de descoberta (a de eventos da ABORL-CCF) para incluir eventos brasileiros novos.
Eventos que já passaram há mais de 60 dias saem do arquivo.

Uso: python3 -m pipeline.agenda [--hoje AAAA-MM-DD] [--sem-salvar]
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from . import claude
from .util import RAIZ, config, hoje_brasilia, log, slug

AGENDA = RAIZ / "data" / "agenda.json"
FONTES = RAIZ / "config" / "agenda_fontes.json"
NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
             "Accept": "text/html,application/xhtml+xml", "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"}
MESES_PT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
NOMES_MES = {  # nomes e abreviações em português, inglês, espanhol, francês, alemão e italiano (sem acento)
    1: "janeiro jan january enero ene janvier janv januar gennaio gen",
    2: "fevereiro fev february feb febrero fevrier fevr februar febbraio",
    3: "marco mar march marzo mars marz",
    4: "abril abr april apr avril avr aprile",
    5: "maio mai may mayo maggio mag",
    6: "junho jun june junio juin juni giugno giu",
    7: "julho jul july julio juillet juil juli luglio lug",
    8: "agosto ago august aug aout",
    9: "setembro set september sep sept septiembre septembre settembre",
    10: "outubro out october oct octubre octobre oktober okt ottobre ott",
    11: "novembro nov november noviembre novembre",
    12: "dezembro dez december dec diciembre dic decembre dezember dicembre",
}
LIMITE_TEXTO = 24000

SISTEMA = """Você lê o texto de páginas oficiais de eventos médicos e extrai as datas das PRÓXIMAS edições.
Regras:
- Use só o que está escrito no texto. Nunca invente, complete nem deduza datas.
- Inclua apenas edições cujas datas de realização (início e fim do evento) aparecem no texto. Prazos de
  inscrição, de envio de resumos ou de hotel não são datas do evento.
- "citacao": trecho copiado EXATAMENTE do texto, caractere por caractere, de 4 a 30 palavras, que mostre as datas
  do evento (de preferência com o nome do evento ou da cidade).
- "inicio" e "fim" no formato AAAA-MM-DD. Evento de um dia só: inicio igual a fim.
- "cidade" e "pais" em português, com acentos (ex.: "Londres", "São Paulo", "Nova Orleans", "Estados Unidos"). Se o texto não disser, use "".
- Se não houver nenhuma edição futura com datas no texto, devolva a lista vazia."""

ESQUEMA = {
    "type": "object",
    "properties": {"edicoes": {"type": "array", "items": {
        "type": "object",
        "properties": {"nome": {"type": "string"}, "inicio": {"type": "string"}, "fim": {"type": "string"},
                       "cidade": {"type": "string"}, "pais": {"type": "string"}, "citacao": {"type": "string"},
                       "tipo": {"type": "string", "enum": ["Congresso", "Curso", "Prova", "Jornada", "Simpósio"]}},
        "required": ["nome", "inicio", "fim", "cidade", "pais", "citacao", "tipo"], "additionalProperties": False}}},
    "required": ["edicoes"], "additionalProperties": False,
}


# ------------------------------------------------------------------ páginas

def texto_da_pagina(bruto: bytes, charset: str | None = None) -> str:
    """Texto legível da página, mais os dados estruturados de eventos (JSON-LD), que costumam trazer as datas."""
    h = bruto.decode(charset or "utf-8", "replace")
    jsonld = re.findall(r"(?is)<script[^>]+application/ld\+json[^>]*>(.*?)</script>", h)
    h = re.sub(r"(?is)<(script|style|noscript|svg|template|iframe)\b.*?</\1\s*>", " ", h)
    h = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr|td|th|section|article|header|footer|span|a)\s*>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    linhas = [re.sub(r"[ \t ]+", " ", l).strip() for l in t.splitlines()]
    t = "\n".join(l for l in linhas if l)
    if jsonld:
        t += "\n" + "\n".join(re.sub(r"\s+", " ", j).strip() for j in jsonld)
    return t[:LIMITE_TEXTO]


def baixar_texto(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers=NAVEGADOR)
        with urllib.request.urlopen(req, timeout=30) as r:
            if r.status != 200:
                return None
            return texto_da_pagina(r.read(), r.headers.get_content_charset())
    except Exception as e:
        log(f"Agenda: não consegui ler {url} ({type(e).__name__})")
        return None


# ------------------------------------------------------------------ conferência

def normalizar(t: str) -> str:
    t = unicodedata.normalize("NFKC", t or "").lower()
    t = re.sub(r"[‐-―−]", "-", t)
    t = re.sub(r"[‘’‚‛]", "'", t)
    t = re.sub(r"[“”„‟]", '"', t)
    t = t.replace("​", "")
    return re.sub(r"\s+", " ", t).strip()


def mes_presente(mes: int, trecho: str) -> bool:
    """O mês aparece no trecho, por número (13/05/2027, 2027-05-13, 13.05.) ou por nome, palavra inteira, em seis línguas."""
    if re.search(rf"\d[./-]0?{mes}(?:[./-]\d{{2,4}}|(?!\d))|\d{{4}}-0?{mes}-\d", trecho):
        return True
    sem_acento = unicodedata.normalize("NFKD", trecho.lower()).encode("ascii", "ignore").decode()
    return any(re.search(rf"\b{nome}\b", sem_acento) for nome in NOMES_MES[mes].split())


def conferir(ed: dict, texto: str, hoje: dt.date) -> tuple[bool, str]:
    """A edição só entra se as datas fizerem sentido e a citação estiver na página, com dia, mês e ano."""
    try:
        ini, fim = dt.date.fromisoformat(ed["inicio"]), dt.date.fromisoformat(ed["fim"])
    except (ValueError, KeyError):
        return False, "data em formato inválido"
    if not (hoje < ini <= hoje + dt.timedelta(days=900)):
        return False, "data fora do intervalo plausível"
    if not (ini <= fim <= ini + dt.timedelta(days=14)):
        return False, "duração implausível"
    cit, tx = normalizar(ed.get("citacao", "")), normalizar(texto)
    if len(cit) < 10:
        return False, "citação curta demais"
    pos = tx.find(cit)
    if pos < 0:
        return False, "citação não encontrada na página"
    janela = tx[max(0, pos - 400): pos + len(cit) + 400]
    if str(ini.year) not in janela:
        return False, "ano não aparece junto da citação"
    if not re.search(rf"(?<!\d)0?{ini.day}(?!\d)", cit):
        return False, "dia de início não aparece na citação"
    if not mes_presente(ini.month, cit):
        return False, "mês não aparece na citação"
    return True, ""


# ------------------------------------------------------------------ agenda

def fmt_d(ini: dt.date, fim: dt.date) -> str:
    """'4 abr', '13 a 15 mai', '30 jun a 2 jul'."""
    if ini == fim:
        return f"{ini.day} {MESES_PT[ini.month - 1]}"
    if ini.month == fim.month:
        return f"{ini.day} a {fim.day} {MESES_PT[ini.month - 1]}"
    return f"{ini.day} {MESES_PT[ini.month - 1]} a {fim.day} {MESES_PT[fim.month - 1]}"


def palavras_nome(n: str) -> set[str]:
    sem_numeros = re.sub(r"\b(\d+(º|ª|st|nd|rd|th)?|[ivxlc]+)\b", " ", normalizar(n))
    return {p for p in re.findall(r"[a-zà-ú]{3,}", sem_numeros) if p not in {"the", "and", "for", "congress", "congresso", "meeting", "annual", "edition"}}


def parecido(a: str, b: str) -> bool:
    pa, pb = palavras_nome(a), palavras_nome(b)
    return bool(pa and pb) and len(pa & pb) / len(pa | pb) >= 0.34


def salvar(agenda: list[dict], caminho: Path | None = None):
    agenda.sort(key=lambda g: (g["inicio"], g["n"]))
    (caminho or AGENDA).write_text("[\n" + ",\n".join("  " + json.dumps(g, ensure_ascii=False) for g in agenda) + "\n]\n", encoding="utf-8")


def evento(ed: dict, serie: dict, url: str) -> dict:
    ini, fim = dt.date.fromisoformat(ed["inicio"]), dt.date.fromisoformat(ed["fim"])
    pais = (ed.get("pais") or "").strip()
    brasil = serie.get("brasil", False) or normalizar(pais) in ("brasil", "brazil")
    cidade = (ed.get("cidade") or "").strip()
    if brasil:
        local = cidade or "Brasil (cidade a confirmar)"
    else:
        local = ", ".join(x for x in (cidade, pais) if x) or "Local a confirmar"
    tipo = serie.get("tipo") or ed.get("tipo") or "Congresso"
    return {"inicio": ini.isoformat(), "fim": fim.isoformat(), "d": fmt_d(ini, fim), "n": re.sub(r"\s+", " ", ed["nome"]).strip()[:110],
            "l": local[:80], "a": serie["a"], "tipo": tipo, "brasil": brasil, "u": url, "serie": serie["id"]}


def nome_base(n: str) -> str:
    """Nome sem o ano, para reconhecer o mesmo curso repetido em datas diferentes."""
    return " ".join(re.sub(r"\b(19|20)\d{2}\b", " ", normalizar(n)).split())


def mesclar(agenda: list[dict], novo: dict, relatorio: list[str], varios: bool = False, vistos: set[int] | None = None) -> bool:
    """Acrescenta a edição, ou corrige datas e local de uma já conhecida. True se mudou algo.

    Série de um evento só: mesma série e mesmo ano = mesma edição. Fonte com vários eventos (lista de congressos,
    curso que se repete): só a data identifica a edição (até 3 dias de diferença), ou o mesmo nome no mesmo ano.
    De outra fonte: datas a até 3 dias e nome parecido. Cada evento conhecido é conferido uma vez por execução,
    e entre candidatos vale o de data mais próxima; assim, eventos de uma mesma página nunca trocam de datas entre si.
    """
    vistos = set() if vistos is None else vistos
    ano, ini = novo["inicio"][:4], dt.date.fromisoformat(novo["inicio"])

    def distancia(g: dict) -> int:
        return abs((dt.date.fromisoformat(g["inicio"]) - ini).days)

    def mesmo(g: dict) -> bool:
        if g.get("serie") == novo["serie"]:
            if varios:
                return distancia(g) <= 3 or (g["inicio"][:4] == ano and nome_base(g["n"]) == nome_base(novo["n"]))
            return g["inicio"][:4] == ano
        return distancia(g) <= 3 and parecido(g["n"], novo["n"])

    candidatos = [g for g in agenda if mesmo(g)]
    if not candidatos:
        agenda.append(novo)
        vistos.add(id(novo))
        relatorio.append(f"novo: {novo['n']} ({novo['d']} {novo['inicio'][:4]}, {novo['l']})")
        return True
    if any(id(g) in vistos for g in candidatos if distancia(g) <= 3):
        return False  # esta edição já foi conferida nesta execução (repetida na página ou achada por outra fonte)
    livres = [g for g in candidatos if id(g) not in vistos]
    if not livres:
        return False
    g = min(livres, key=distancia)
    vistos.add(id(g))
    if g.get("serie") != novo["serie"]:
        return False  # o mesmo evento achado por outra fonte: fica como está
    if (g["inicio"], g["fim"]) != (novo["inicio"], novo["fim"]):
        relatorio.append(f"datas atualizadas: {g['n']} ({g['d']} → {novo['d']})")
        g.update({k: novo[k] for k in ("inicio", "fim", "d")})
        return True
    if "a confirmar" in g.get("l", "") and "a confirmar" not in novo["l"]:
        relatorio.append(f"local confirmado: {g['n']} → {novo['l']}")
        g["l"] = novo["l"]
        return True
    return False


def perguntar(modelo: str, pedido: str, url: str, texto: str) -> list[dict]:
    usuario = f"{pedido}\n\nTexto da página oficial ({url}):\n<<<\n{texto}\n>>>"
    return claude.chamar(modelo, SISTEMA, usuario, ESQUEMA, max_tokens=3000).get("edicoes", [])


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--hoje")
    ap.add_argument("--sem-salvar", action="store_true")
    args = ap.parse_args(argv)
    hoje = dt.date.fromisoformat(args.hoje) if args.hoje else hoje_brasilia()
    fontes = json.loads(FONTES.read_text(encoding="utf-8"))
    agenda = json.loads(AGENDA.read_text(encoding="utf-8"))
    modelo = config("site")["modelos"]["triagem"]
    cache: dict[str, str | None] = {}
    relatorio, situacao, mudou = [], [], False
    vistos: set[int] = set()   # eventos já conferidos nesta execução

    def pagina(url):
        if url not in cache:
            cache[url] = baixar_texto(url)
        return cache[url]

    try:
        for serie in fontes["series"]:
            achou, lidas = 0, 0
            for url in serie["urls"]:
                texto = pagina(url)
                if not texto:
                    continue
                lidas += 1
                pedido = (f"Evento: {serie['nome']}.\nHoje é {hoje:%d/%m/%Y}. Liste as edições DESTE evento (e só dele) que "
                          "começam depois de hoje e cujas datas aparecem no texto.")
                for ed in perguntar(modelo, pedido, url, texto):
                    ok, motivo = conferir(ed, texto, hoje)
                    if not ok:
                        log(f"Agenda: {serie['id']}: descartado {ed.get('nome')!r} ({motivo})")
                        continue
                    achou += 1
                    mudou |= mesclar(agenda, evento(ed, serie, url), relatorio, serie.get("varios", False), vistos)
            situacao.append((serie["nome"], "página inacessível" if not lidas else (f"{achou} edição(ões) conferida(s)" if achou else "sem datas novas")))

        for d in fontes.get("descobrir", []):
            texto = pagina(d["url"])
            if not texto:
                situacao.append((d["url"], "página inacessível"))
                continue
            pedido = (f"Hoje é {hoje:%d/%m/%Y}. Liste TODOS os eventos (congressos, cursos, jornadas, provas) desta página que "
                      "começam depois de hoje e cujas datas aparecem no texto.")
            achou = 0
            for ed in perguntar(modelo, pedido, d["url"], texto):
                ok, motivo = conferir(ed, texto, hoje)
                if not ok:
                    log(f"Agenda: descoberta: descartado {ed.get('nome')!r} ({motivo})")
                    continue
                achou += 1
                serie = {"id": f"{d['prefixo']}-{slug(' '.join(sorted(palavras_nome(ed['nome']))) or ed['nome'], 40)}", "a": d["a"],
                         "brasil": d.get("brasil", False), "tipo": ed.get("tipo")}
                mudou |= mesclar(agenda, evento(ed, serie, d["url"]), relatorio, True, vistos)
            situacao.append((d["url"], f"{achou} evento(s) conferido(s)"))
    except claude.ErroFatal as e:
        raise SystemExit(f"Agenda não atualizada: {e}")

    antes = len(agenda)
    agenda[:] = [g for g in agenda if dt.date.fromisoformat(g["fim"]) >= hoje - dt.timedelta(days=60)]
    if len(agenda) != antes:
        relatorio.append(f"{antes - len(agenda)} evento(s) antigo(s) retirado(s) do arquivo")
        mudou = True

    futuros = [g for g in agenda if dt.date.fromisoformat(g["fim"]) >= hoje]
    resumo = ["### Agenda", "", f"{len(futuros)} eventos à frente. Custo desta atualização: cerca de US$ {claude.custo_estimado():.2f}.", "",
              *(["**Mudanças:**", *[f"- {r}" for r in relatorio], ""] if relatorio else ["Nenhuma mudança.", ""]),
              "| Fonte | Situação |", "| --- | --- |", *[f"| {n} | {s} |" for n, s in situacao]]
    print("\n".join(resumo))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(resumo) + "\n")
    if mudou and not args.sem_salvar:
        salvar(agenda)
        log("Agenda salva")


if __name__ == "__main__":
    main()
