#!/usr/bin/env python3
"""Gera o site estático (public/) a partir de config/ e data/. Sem dependências externas.

Uso: python site/build.py [--saida public] [--url-base https://SEU-USUARIO.github.io/labirinto]
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.util import (publico, revista_curta, DADOS, RAIZ, config, data_longa, edicoes, fmt_pub, ler_json,  # noqa: E402
                           palavras, palavras_completa, palavras_resumo, tempo_leitura_seg, url_site)


def fmt_tempo(seg: int) -> str:
    """Tempo de leitura para o leitor, em minutos redondos ("9 min"); menos de um minuto vira "1 min"."""
    return f"{max(1, round(seg / 60))} min"


ASSETS = Path(__file__).resolve().parent / "assets"
MUDA = {"sim": "Sim", "disc": "Pode fomentar a discussão", "nao": "Não"}
TALLY = {"sim": ("muda algo agora", "mudam algo agora"), "disc": ("pode fomentar a discussão", "podem fomentar a discussão"),
         "nao": ("não muda nada agora", "não mudam nada agora")}
TIERS = [["Metanálise", "MA"], ["Ensaio clínico randomizado", "ECR"], ["Estudo prospectivo", "Prosp."],
         ["Estudo retrospectivo", "Retro."], ["Diretriz, consenso ou outro", "Dir."]]
TIER_CURTO = ["Metanálise", "Ensaio randomizado", "Prospectivo", "Retrospectivo", "Diretriz ou consenso"]
ALINHAMENTO = {"confirma": "Confirma a evidência prévia", "amplia": "Amplia a evidência prévia", "diverge": "Diverge da evidência prévia"}


def e(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


# ---------------------------------------------------------------- ícones (SVG em linha)

def svg(path: str, fill: bool = False, cls: str = "") -> str:
    attrs = 'fill="currentColor"' if fill else 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"'
    return f'<svg viewBox="0 0 24 24" {attrs} aria-hidden="true"{f" class={cls!r}" if cls else ""}>{path}</svg>'


ESPIRAL = "M7 25V7h18v18H11V11h10v10h-6v-6"  # espiral quadrada: labirinto e cóclea ao mesmo tempo
LOGO = ('<svg viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'<path d="{ESPIRAL}"/></svg>')
I_CASA = '<path d="M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/>'
I_BUSCA = '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>'
I_MARCADOR = '<path d="M6 3h12v18l-6-4.5L6 21z"/>'
I_AGENDA = '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>'
I_MENU = '<path d="M4 6h16M4 12h16M4 18h16"/>'
I_VOLTAR = '<path d="M15 18l-6-6 6-6"/>'
I_COMPARTILHAR = '<path d="M12 3v13M7 8l5-5 5 5"/><path d="M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7"/>'
I_SETA = '<path d="M5 12h14M13 6l6 6-6 6"/>'
I_LINK = '<path d="M10 14a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1"/><path d="M14 10a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/>'
I_SINO = '<path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9"/><path d="M10 21h4"/>'
I_ARQUIVO = '<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v11a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8M10 12h4"/>'
I_CELULAR = '<rect x="6" y="2" width="12" height="20" rx="2.5"/><path d="M11 18h2"/>'
I_ADD = '<rect x="4" y="4" width="16" height="16" rx="3.5"/><path d="M12 8.5v7M8.5 12h7"/>'
I_PONTOS_H = '<circle cx="5.5" cy="12" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="18.5" cy="12" r="1.7"/>'
I_PONTOS_V = '<circle cx="12" cy="5.5" r="1.7"/><circle cx="12" cy="12" r="1.7"/><circle cx="12" cy="18.5" r="1.7"/>'
I_INFO = '<circle cx="12" cy="12" r="9"/><path d="M12 11v6M12 7.5v.5"/>'
I_X = '<path d="M6 6l12 12M18 6 6 18"/>'
I_EMAIL = '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 6.5 8.5 7 8.5-7"/>'
I_LIVRO = '<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 21V5M8 7h7"/>'
SELO = {
    "disc": '<svg class="sel" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="5.5" fill="none" stroke="var(--red)" stroke-width="2.2"/></svg>',
    "nao": '<svg class="sel" viewBox="0 0 16 16" aria-hidden="true"><path d="M3 3l10 10M13 3L3 13" stroke="var(--blue)" stroke-width="2.2" stroke-linecap="round"/></svg>',
    "sim": '<svg class="sel" viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.2l6.2 11H1.8z" fill="var(--ink)"/></svg>',
}
SELO_BADGE = {k: v.replace(' class="sel"', "").replace("var(--red)", "currentColor").replace("var(--blue)", "currentColor").replace("var(--ink)", "currentColor") for k, v in SELO.items()}
CHEV = '<svg class="chev" viewBox="0 0 16 16" aria-hidden="true"><path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
ABAS = [("edicao", "index.html", "Edição", I_CASA), ("busca", "busca.html", "Buscar", I_BUSCA), ("salvos", "salvos.html", "Salvos", I_MARCADOR),
        ("agenda", "agenda.html", "Agenda", I_AGENDA), ("mais", "sobre.html", "Mais", I_MENU)]


def badge(m: str) -> str:
    return f'<span class="badge {m}">{SELO_BADGE[m]}<small>Muda algo agora?</small>{MUDA[m]}</span>'


# ---------------------------------------------------------------- moldura das páginas

class Site:
    def __init__(self, url: str):
        self.cfg = config("site")
        self.areas = config("areas")
        self.area = {a["id"]: a for a in self.areas}
        self.url = url.rstrip("/")
        # versão dos arquivos de estilo e script: muda quando eles mudam, para o celular não ficar com a versão antiga
        self.versao = hashlib.sha1(b"".join((ASSETS / n).read_bytes() for n in ("app.css", "app.js"))).hexdigest()[:8]
        self.host = (urlparse(self.url).netloc + urlparse(self.url).path).rstrip("/") or "labirinto"
        self.ppm = self.cfg["leitura"]["palavras_por_minuto"]
        self.siglas = []
        for tipo in ("numeros", "siglas"):
            for d in config("siglas")[tipo]:
                padrao = d.get("padrao") or r"(?<![\w-])" + re.escape(d["s"]) + r"(?![\w-])"
                self.siglas.append({**d, "tipo": tipo, "re": re.compile(padrao)})
        self.siglas.sort(key=lambda d: -len(d["s"]))

    # ------------------------------------------------------------ siglas e números explicados

    def marcar(self, texto: str, vistos: set) -> str:
        """Escapa o texto e marca a primeira ocorrência de cada sigla ainda não vista nesta página.

        A marca vira um termo tocável que mostra a explicação (sem depender de passar o mouse)."""
        trechos = []
        for d in self.siglas:
            if d["s"] in vistos:
                continue
            m = d["re"].search(texto)
            if m and not any(a < m.end() and m.start() < b for a, b, _ in trechos):
                trechos.append((m.start(), m.end(), d))
                vistos.add(d["s"])
        saida, pos = [], 0
        for a, b, d in sorted(trechos, key=lambda t: t[0]):
            fim = a + 1 if d["s"] == "p" else b  # no valor de p, só a letra vira o termo
            saida.append(e(texto[pos:a]))
            saida.append(f'<abbr class="sg" tabindex="0" data-def="{e(d["explica"])}" data-nome="{e(d["nome"])}">{e(texto[a:fim])}</abbr>')
            pos = fim
        saida.append(e(texto[pos:]))
        return "".join(saida)

    def entenda(self, vistos: set, base: str) -> str:
        achados = [d for tipo in ("numeros", "siglas") for d in self.siglas if d["tipo"] == tipo and d["s"] in vistos]
        if not achados:
            return ""
        achados.sort(key=lambda d: (d["tipo"] != "numeros", d["s"].lower()))
        itens = "".join(f'<div><dt>{e(d["s"])}<span>{e(d["nome"])}</span></dt><dd>{e(d["explica"])}</dd></div>' for d in achados)
        return (f'<details class="entenda"><summary>{svg(I_INFO)}<span><b>Entenda os números e as siglas</b>'
                f'<small>{len(achados)} termos desta matéria, explicados</small></span>{CHEV}</summary>'
                f'<dl>{itens}</dl><p class="small"><a href="{base}glossario.html">Ver o glossário completo</a></p></details>')

    def pagina(self, rel: str, titulo: str, corpo: str, aba: str, descricao: str = "", topo: str | None = None,
               classe: str = "", og_tipo: str = "website", materia: str = "", absoluto: bool = False) -> str:
        prof = rel.count("/")
        base = f"{self.url}/" if absoluto else "../" * prof
        nome = self.cfg["nome"]
        desc = descricao or self.cfg["lema_curto"]
        titulo_html = f"{titulo} · {nome}" if titulo != nome else f"{nome}: {self.cfg['lema_curto']}"
        canon = f"{self.url}/{'' if rel == 'index.html' else rel}"
        abas = "".join(
            f'<a href="{base}{href}"{" aria-current=page" if k == aba else ""}>{svg(ic)}<span>{rot}</span></a>' for k, href, rot, ic in ABAS)
        nav = "".join(f'<a href="{base}{href}"{" aria-current=page" if k == aba else ""}>{rot}</a>' for k, href, rot, _ in ABAS[:4])
        nav += f'<a href="{base}sobre.html"{" aria-current=page" if aba == "mais" else ""}>Sobre</a>'
        if topo is None:
            barra = (f'<a class="brand" href="{base}index.html" aria-label="{e(nome)}, início">{LOGO}{e(nome)}</a>'
                     f'<nav class="topnav" aria-label="Seções">{nav}</nav><span class="spacer"></span>'
                     f'<a class="iconbtn instbtn" href="{base}instalar.html" aria-label="Salvar na tela de início">{svg(I_ADD)}</a>')
        else:
            fonte = ('<button class="iconbtn fonte" type="button" data-tamanho aria-label="Tamanho do texto">'
                     '<span aria-hidden="true">A<small>A</small></span></button>') if og_tipo == "article" else ""
            barra = (f'<a class="iconbtn" href="{base}index.html" data-voltar aria-label="Voltar">{svg(I_VOLTAR)}</a>'
                     f'<span class="title">{e(topo)}</span><nav class="topnav" aria-label="Seções">{nav}</nav>{fonte}'
                     f'<button class="iconbtn" type="button" data-compartilhar data-titulo="{e(titulo)}" aria-label="Compartilhar">{svg(I_COMPARTILHAR)}</button>')
        return f"""<!DOCTYPE html>
<html lang="pt-BR" data-base="{base}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{e(titulo_html)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{e(canon)}">
<meta name="theme-color" content="#13294b" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#0c1526" media="(prefers-color-scheme: dark)">
<link rel="manifest" href="{base}manifest.webmanifest">
<link rel="icon" href="{base}icons/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="{base}icons/apple-touch-icon.png">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="{e(nome)}">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<meta property="og:type" content="{og_tipo}">
<meta property="og:site_name" content="{e(nome)}">
<meta property="og:title" content="{e(titulo if titulo != nome else self.cfg['lema'])}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{e(canon)}">
<meta property="og:image" content="{self.url}/icons/og.png">
<meta property="og:locale" content="pt_BR">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Newsreader:opsz,wght@6..72,500;6..72,600;6..72,700&family=Public+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{base}assets/app.css?v={self.versao}">
<link rel="alternate" type="application/rss+xml" title="{e(nome)}" href="{base}feed.xml">
<script src="{base}assets/app.js?v={self.versao}" defer></script>
</head>
<body class="{classe}"{f' data-materia="{e(materia)}"' if materia else ""}>
<header class="appbar"><div class="wrap">{barra}</div></header>
<main id="conteudo">
{"" if rel == "instalar.html" else self.faixa(base)}
{corpo}
</main>
<nav class="tabbar" aria-label="Navegação principal">{abas}</nav>
<div class="toast" id="toast" role="status" aria-live="polite"></div>
</body>
</html>
"""

    def chamada_app(self, base: str) -> str:
        """Convite para salvar o site na tela de início (some quando já está instalado)."""
        return (f'<section class="card appcard"><div class="news-top"><img src="{base}icons/icon-192.png" alt="" width="48" height="48">'
                f'<div><h2>Leve o Labirinto no celular</h2><p>Salve na tela de início e abra como um app. A edição nova aparece toda segunda de manhã.</p></div></div>'
                f'<button class="cta" type="button" data-instalar hidden>{svg(I_CELULAR)} Instalar agora</button>'
                f'<a class="cta" href="{base}instalar.html" data-como-instalar>{svg(I_CELULAR)} Como salvar (10 segundos)</a></section>')

    def rodape(self) -> str:
        return (f'<footer class="foot"><div class="wrap">{e(self.cfg["lema"])} As matérias resumem estudos publicados e não substituem a leitura '
                f'do artigo original nem a avaliação de cada paciente.</div></footer>')

    # ------------------------------------------------------------ edição

    def linha(self, it: dict, base: str) -> str:
        return (f'<li><a class="row" data-id="{it["id"]}" href="{base}materias/{it["id"]}.html">{SELO[it["muda"]]}'
                f'<span class="txt">{e(it["o"])}<small>{TIER_CURTO[it["tier"]]} · {e(revista_curta(it["j"]))} · {fmt_pub(it.get("pub"))}</small></span>{CHEV}</a></li>')

    def post(self, it: dict, base: str) -> str:
        url = f'{base}materias/{it["id"]}.html'
        return (f'<article class="card post" data-id="{it["id"]}"><div class="meta"><span class="tagarea">{e(self.area[it["sec"]]["s"])}</span>'
                f'<span>{e(revista_curta(it["j"]))}</span><span>{fmt_pub(it.get("pub"))}</span></div>'
                f'<h3><a href="{url}">{e(it["t"])}</a></h3><div class="ev">{e(it["ev"])}</div><p>{self.marcar(it["s30"], set())}</p>{badge(it["muda"])}'
                f'<div class="actions"><button class="act" type="button" data-salvar="{it["id"]}" aria-pressed="false">{svg(I_MARCADOR)}<span>Salvar</span></button>'
                f'<button class="act" type="button" data-compartilhar data-url="{url}" data-titulo="{e(it["t"])}">{svg(I_COMPARTILHAR)}<span>Compartilhar</span></button>'
                f'<a class="act go" href="{url}">Matéria completa {svg(I_SETA)}</a></div></article>')

    def edicao(self, ed: dict, rel: str, agenda: list[dict]) -> str:
        base = "../" * rel.count("/")
        presentes = [a for a in self.areas if any(i["sec"] == a["id"] for i in ed["itens"])]
        t2 = tempo_leitura_seg(palavras_resumo(ed, self.areas), self.ppm)
        t10 = tempo_leitura_seg(palavras_completa(ed, self.areas), self.ppm)
        data = dt.date.fromisoformat(ed["data"])
        cont = {m: sum(1 for i in ed["itens"] if i["muda"] == m) for m in ("sim", "disc", "nao")}

        stories = ""
        for a in presentes:
            its = [i for i in ed["itens"] if i["sec"] == a["id"]]
            n = len(its)
            p_sim = sum(1 for i in its if i["muda"] == "sim") / n * 100
            p_disc = p_sim + sum(1 for i in its if i["muda"] == "disc") / n * 100
            anel = f"conic-gradient(var(--ink) 0 {p_sim:.0f}%,var(--red) {p_sim:.0f}% {p_disc:.0f}%,var(--blue) {p_disc:.0f}% 100%)"
            stories += (f'<button class="story" type="button" data-area="{a["id"]}" data-ids="{" ".join(i["id"] for i in its)}" aria-label="{e(a["n"])}: {n} estudos">'
                        f'<span class="ring" style="background:{anel}"><span><b>{n}</b></span></span><small>{e(a["s"])}</small></button>')

        tally = "".join(f'<span class="badge {m}">{SELO_BADGE[m]}{cont[m]} {TALLY[m][0 if cont[m] == 1 else 1]}</span>' for m in ("sim", "disc", "nao") if cont[m])
        v2 = "".join(
            f'<section class="area" id="s2-{a["id"]}"><div class="areahead"><h2>{e(a["n"])}</h2><span>{sum(1 for i in ed["itens"] if i["sec"] == a["id"])} estudos</span></div>'
            f'<ul class="rows">{"".join(self.linha(i, base) for i in ed["itens"] if i["sec"] == a["id"])}</ul></section>' for a in presentes)
        v10 = "".join(
            f'<section class="area" id="s10-{a["id"]}"><div class="areahead"><h2>{e(a["n"])}</h2></div>'
            f'<p class="lead">{e(ed.get("leads", {}).get(a["id"], ""))}</p>'
            f'<div class="posts10">{"".join(self.post(i, base) for i in ed["itens"] if i["sec"] == a["id"])}</div></section>' for a in presentes)
        mapa = json.dumps({"areas": [{"id": a["id"], "s": a["s"]} for a in presentes], "tiers": TIERS,
                           "itens": [{"id": i["id"], "sec": i["sec"], "tier": i["tier"], "muda": i["muda"], "o": i["o"]} for i in ed["itens"]]},
                          ensure_ascii=False).replace("</", "<\\/")
        legenda = "".join(f'<span>{SELO[m]}{r} ({cont[m]})</span>' for m, r in (("sim", "Muda agora"), ("disc", "Pode fomentar a discussão"), ("nao", "Não muda agora")) if cont[m])
        prox = [g for g in agenda if dt.date.fromisoformat(g["fim"]) >= data][:3]
        agmini = "".join(f'<li><div class="when"><b>{e(g["d"].split(" ")[0])}</b><span>{e(" ".join(g["d"].split(" ")[1:]))}</span></div>'
                         f'<div><h3>{e(g["n"])}</h3><p>{e(g["l"])}</p></div></li>' for g in prox)
        corpo = f"""<div class="wrap">
<section class="edhead"><div class="kicker">{'<span class="estreia">Estreia</span>' if ed["num"] == 1 else ""}Edição nº {ed["num"]} · {e(data_longa(data))}</div>
<h1>O essencial da semana em otorrino</h1><p class="lema">{e(self.cfg["lema_curto"])} Estudos publicados de {e(ed["janela"])}.</p></section>
<nav class="stories" aria-label="Áreas desta edição">{stories}</nav>
</div>
<div class="modebar"><div class="wrap"><div class="seg" role="group" aria-label="Profundidade de leitura">
<button type="button" data-modo="2" aria-pressed="true"><b>Em 2 min</b><span>resumo · {fmt_tempo(t2)}</span></button>
<button type="button" data-modo="10" aria-pressed="false"><b>Em 10 min</b><span>leia mais · {fmt_tempo(t10)}</span></button>
</div></div></div>
<div class="wrap edgrid">
<div class="feed">
<div class="v2">
<section class="card ess"><h2>O essencial</h2><ol>{"".join(f"<li>{e(x)}</li>" for x in ed["essencial"])}</ol></section>
<div class="tally">{tally}</div>
<p class="progresso" id="progresso" data-total="{len(ed["itens"])}" hidden></p>
{v2}
{self.chamada_app(base)}
<button class="more10" type="button" data-ir-modo="10"><div><b>Leia mais</b><span>O resumo de 30 segundos de cada estudo, em cerca de {fmt_tempo(t10)}</span></div>{svg(I_SETA)}</button>
</div>
<div class="v10">{v10}
{self.chamada_app(base)}
<button class="more10" type="button" data-ir-modo="2"><div><b>Voltar ao resumo</b><span>A edição inteira em {fmt_tempo(t2)}</span></div>{svg(I_SETA)}</button>
</div>
</div>
<aside class="side">
<section class="card mapa"><h2>Mapa da edição</h2><div class="legend">{legenda}</div>
<div class="fig" id="fig"><svg id="aud" role="img" aria-label="Audiograma da edição: estudos por área e desenho"></svg><div class="tip" id="tip"></div></div>
<p class="small muted" style="margin:6px 0 0">Colunas: {"; ".join(f"{t[1]} = {t[0].lower()}" for t in TIERS)}. Toque numa marca para abrir a matéria.</p></section>
<section class="card agmini"><h2 style="font-size:20px;margin-bottom:8px">Próximos eventos</h2><ul class="agenda">{agmini}</ul>
<p style="margin:10px 0 0"><a class="small" href="{base}agenda.html" style="color:var(--red);font-weight:600;text-decoration:none">Ver a agenda completa</a></p></section>
</aside>
</div>
<script type="application/json" id="dados-mapa">{mapa}</script>
{self.rodape()}"""
        return self.pagina(rel, self.cfg["nome"] if rel == "index.html" else f"Edição nº {ed['num']}", corpo, "edicao",
                           descricao=" ".join(ed["essencial"])[:300])

    # ------------------------------------------------------------ matéria

    def materia(self, it: dict, ed: dict, ant: dict | None = None, prox: dict | None = None) -> str:
        rel = f"materias/{it['id']}.html"
        base = "../"
        a = self.area[it["sec"]]
        f = it["f"]
        n = palavras(" ".join([it["t"], it["s30"], it["q"], *it["r"], it["c"], it["p"], *f.values()]))
        vistos: set = set()
        mk = lambda t: self.marcar(t, vistos)  # noqa: E731  (primeira ocorrência de cada sigla vira termo explicado)
        keys = "".join(f'<div class="key"><b{" class=longo" if len(v) > 10 else ""}>{e(v)}</b><span>{mk(r)}</span></div>' for v, r in it["k"])
        s30 = mk(it["s30"])
        q = mk(it["q"])
        res = "".join(f"<li>{mk(x)}</li>" for x in it["r"])
        conf = mk(it["c"])
        prat = mk(it["p"])
        fichas = [("População", f["pop"]), ("Desenho", f["des"]), ("Intervenção ou exposição", f["int"]),
                  ("Desfecho primário", f["desf"]), ("Principal limitação", f["lim"]), ("Conflitos de interesse", f["coi"])]
        ficha = "".join(f"<div><dt>{k}</dt><dd>{mk(v)}</dd></div>" for k, v in fichas)
        reg = it.get("registro")
        if reg:
            ficha += ("<div><dt>Registro do ensaio</dt><dd>" + f'<a href="{e(reg["url"])}" rel="noopener">{e(reg["nct"])}</a>'
                      + (f' ({e(reg["status"].lower().replace("_", " "))})' if reg.get("status") else "")
                      + (f'; patrocinador: {e(reg["patrocinador"])}' if reg.get("patrocinador") else "") + "</dd></div>")
        ctx = ""
        if it.get("contexto"):
            c = it["contexto"]
            refs = "".join(f'<li><a href="{e(r["url"])}" rel="noopener">{e(r["titulo"])}</a> {e(r.get("fonte", ""))} {e(r.get("ano", ""))}</li>' for r in c.get("refs", []))
            ctx = (f'<section class="ctx"><h2>No contexto da evidência</h2><p class="small muted" style="margin:0 0 6px">{e(ALINHAMENTO.get(c["alinhamento"], ""))}</p>'
                   f'<p>{mk(c["texto"])}</p>{f"<ol>{refs}</ol>" if refs else ""}<p class="small muted" style="margin:6px 0 0">Fonte: análise do {e(c.get("fonte", "OpenEvidence"))}, resumida pelo Labirinto.</p></section>')
        rel_its = [i for i in ed["itens"] if i["sec"] == it["sec"] and i["id"] != it["id"]]
        relacionados = "".join(f'<a href="{i["id"]}.html">{e(i["o"])}</a>' for i in rel_its)
        doi = f"https://doi.org/{it['doi']}" if it.get("doi") else f"https://pubmed.ncbi.nlm.nih.gov/{it['pmid']}/"
        seq = ""
        if ant or prox:
            seq = '<nav class="seq" aria-label="Continue lendo">'
            if ant:
                seq += (f'<a class="ant" href="{ant["id"]}.html"><small>{svg(I_VOLTAR)} Anterior · {e(self.area[ant["sec"]]["s"])}</small>'
                        f'<span>{e(ant["o"])}</span></a>')
            if prox:
                seq += (f'<a class="prox" href="{prox["id"]}.html"><small>Próximo · {e(self.area[prox["sec"]]["s"])} {svg(I_SETA)}</small>'
                        f'<span>{e(prox["o"])}</span></a>')
            seq += "</nav>"
        posicao = next((k for k, i in enumerate(ed["itens"], 1) if i["id"] == it["id"]), 0)
        corpo = f"""<div class="wrap matgrid mat">
<article>
<div class="meta"><span class="tagarea">{e(a["s"])}</span> {TIER_CURTO[it["tier"]]} · {e(revista_curta(it["j"]))} · {fmt_pub(it.get("pub"))} · {fmt_tempo(tempo_leitura_seg(n, self.ppm))} de leitura</div>
<h1>{e(it["t"])}</h1>
<div class="keys">{keys}</div>
<section class="s30"><b>Em 30 segundos</b><p>{s30}</p>{badge(it["muda"])}</section>
<h2>Pergunta clínica</h2><p>{q}</p>
<h2>Resultados</h2><ul>{res}</ul>
<h2>Quanto confiar</h2><p>{conf}</p>
<h2>Na prática</h2><p>{prat}</p>
{ctx}
<h2 class="fichatit">Ficha do estudo</h2><dl class="ficha">{ficha}</dl>
{self.correcoes(it)}
{self.entenda(vistos, base)}
<div class="matbar">
<button class="act" type="button" data-salvar="{it["id"]}" aria-pressed="false">{svg(I_MARCADOR)}<span>Salvar</span></button>
<button class="act" type="button" data-compartilhar data-titulo="{e(it["t"])}">{svg(I_COMPARTILHAR)}<span>Compartilhar</span></button>
<a class="act" href="{e(doi)}" rel="noopener">{svg(I_LINK)}<span>Original</span></a>
</div>
<p class="note">Matéria escrita com auxílio de inteligência artificial a partir do resumo do artigo (<a href="https://pubmed.ncbi.nlm.nih.gov/{it["pmid"]}/" rel="noopener">PMID {it["pmid"]}</a>), com os números conferidos automaticamente contra o resumo; estudo {posicao} de {len(ed["itens"])} da <a href="{base}edicoes/{ed["id"]}.html">edição nº {ed["num"]}</a>. O selo “Muda algo agora?” indica o que o estudo sustenta e não é recomendação para um paciente específico.</p>
{seq}
</article>
<aside>
{f'<h2 style="font-size:19px;margin:22px 0 4px">Mais em {e(a["n"].lower())}</h2><div class="related">{relacionados}</div>' if relacionados else ""}
{self.chamada_app(base)}
</aside>
</div>
{self.rodape()}"""
        return self.pagina(rel, it["t"], corpo, "edicao", descricao=it["s30"], topo=a["n"], og_tipo="article", materia=it["id"])

    @staticmethod
    def correcoes(it: dict) -> str:
        """Correções registradas na matéria: lista de {"data": "AAAA-MM-DD", "texto": "..."}."""
        cs = it.get("correcoes") or []
        if not cs:
            return ""
        linhas = "".join(f'<li><b>{e(c["data"][8:10])}/{e(c["data"][5:7])}/{e(c["data"][:4])}:</b> {e(c["texto"])}</li>' for c in cs)
        return f'<section class="correcoes"><h2>Correções</h2><ul>{linhas}</ul></section>'

    # ------------------------------------------------------------ páginas fixas

    def busca(self) -> str:
        chips_a = '<button class="chip" type="button" data-f-area="" aria-pressed="true">Todas</button>' + "".join(
            f'<button class="chip" type="button" data-f-area="{a["id"]}" aria-pressed="false">{e(a["s"])}</button>' for a in self.areas)
        chips_s = ('<button class="chip" type="button" data-f-sel="" aria-pressed="true">Qualquer selo</button>'
                   '<button class="chip" type="button" data-f-sel="sim" aria-pressed="false">▲ Muda agora</button>'
                   '<button class="chip" type="button" data-f-sel="disc" aria-pressed="false">○ Pode fomentar a discussão</button>'
                   '<button class="chip" type="button" data-f-sel="nao" aria-pressed="false">× Não muda agora</button>')
        corpo = f"""<div class="wrap page"><h1>Buscar</h1>
<label class="sr" for="q">Buscar matérias</label><input class="search" id="q" type="search" inputmode="search" placeholder="Zumbido, rinoplastia, disfagia, metanálise…" autocomplete="off">
<div class="chips">{chips_a}</div><div class="chips">{chips_s}</div>
<p class="small muted" id="contagem" aria-live="polite"></p><div id="resultados"></div></div>"""
        return self.pagina("busca.html", "Buscar", corpo, "busca", topo="Buscar")

    def salvos(self) -> str:
        corpo = '<div class="wrap page"><h1>Salvos</h1><p class="muted">Matérias que você marcou para ler depois. Ficam guardadas neste aparelho.</p><div id="lista-salvos"></div></div>'
        return self.pagina("salvos.html", "Salvos", corpo, "salvos", topo="Salvos")

    def agenda(self, agenda: list[dict], hoje: dt.date) -> str:
        futuros = sorted((g for g in agenda if dt.date.fromisoformat(g["fim"]) >= hoje), key=lambda g: (g["inicio"], g["n"]))
        meses = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"]
        blocos, atual = [], None
        for g in futuros:
            ini = dt.date.fromisoformat(g["inicio"])
            chave = (ini.year, ini.month)
            if chave != atual:
                if atual:
                    blocos.append("</ul></section>")
                atual = chave
                blocos.append(f'<section class="mes"><h2>{meses[ini.month - 1]} de {ini.year}</h2><ul class="agenda">')
            tipo = g.get("tipo", "Congresso")
            filtros = " ".join(filter(None, ["brasil" if g.get("brasil") else "exterior", "curso" if tipo == "Curso" else ""]))
            dia = g["d"].split(" ")
            blocos.append(
                f'<li data-filtro="{filtros}"><div class="when"><b>{e(dia[0])}</b><span>{e(" ".join(dia[1:]))}</span></div>'
                f'<div><span class="tipo t-{e(tipo.lower())}">{e(tipo)}</span>{"<span class=\"tipo t-br\">Brasil</span>" if g.get("brasil") else ""}'
                f'<h3>{e(g["n"])}</h3><p>{e(g["l"])} · {e(g["a"])}</p>'
                + (f'<p><a class="sitelink" href="{e(g["u"])}" rel="noopener">Site do evento</a></p>' if g.get("u") else "")
                + "</div></li>")
        if atual:
            blocos.append("</ul></section>")
        n_br = sum(1 for g in futuros if g.get("brasil"))
        chips = ('<div class="chips" role="group" aria-label="Filtrar eventos">'
                 '<button class="chip" type="button" data-f-ag="" aria-pressed="true">Todos</button>'
                 f'<button class="chip" type="button" data-f-ag="brasil" aria-pressed="false">No Brasil ({n_br})</button>'
                 '<button class="chip" type="button" data-f-ag="exterior" aria-pressed="false">No exterior</button>'
                 '<button class="chip" type="button" data-f-ag="curso" aria-pressed="false">Cursos</button></div>')
        corpo = (f'<div class="wrap page"><h1>Agenda</h1><p class="muted">{len(futuros)} congressos, cursos e datas importantes de otorrinolaringologia '
                 f'no Brasil e no mundo. Confirme no site oficial antes de se programar.</p>{chips}'
                 f'{"".join(blocos) or "<p>Nenhum evento cadastrado.</p>"}</div>{self.rodape()}')
        return self.pagina("agenda.html", "Agenda", corpo, "agenda", topo="Agenda")

    def sobre(self, eds: list[dict]) -> str:
        c = self.cfg
        areas = ", ".join(a["n"] for a in self.areas)
        corpo = f"""<div class="wrap page prose">
<h1>{e(c["nome"])}</h1><p class="muted">{e(c["lema"])}</p>
<ul class="menu">
<li><a href="arquivo.html">{svg(I_ARQUIVO)}Edições anteriores ({len(eds)})</a></li>
<li><a href="instalar.html">{svg(I_CELULAR)}Salvar na tela de início</a></li>
<li><a href="glossario.html">{svg(I_LIVRO)}Glossário: números e siglas</a></li>
<li><a href="#metodo">{svg(I_INFO)}Como funciona</a></li>
</ul>
<h2>O que é</h2>
<p>Um resumo semanal, independente e gratuito, do que foi publicado em otorrinolaringologia. Toda segunda de manhã, os estudos que mais importam para a prática, em português, para ler no intervalo entre um paciente e outro.</p>
<h2>Três profundidades de leitura</h2>
<ul><li><b>Em 2 minutos:</b> o essencial da semana e uma linha por estudo, com o selo “Muda algo agora?”.</li>
<li><b>Em 10 minutos:</b> o resumo de 30 segundos de cada estudo, por área.</li>
<li><b>Matéria completa:</b> números-chave, pergunta clínica, resultados, quanto confiar, o que muda na prática e a ficha do estudo. Toque numa sigla sublinhada para ver o que ela significa.</li></ul>
<h2>Áreas</h2><p>{e(areas)}.</p>
<h2 id="metodo">Como os estudos são escolhidos e escritos</h2>
<ul><li>Toda semana, a busca no PubMed cobre {len(config("fontes")["especialidade"])} revistas da especialidade, as principais revistas gerais nos temas de otorrinolaringologia e diretrizes e consensos de otorrino publicados em qualquer revista. Ficam de fora artigos retratados, cartas, editoriais e relatos de caso.</li>
<li>Todos os artigos encontrados recebem duas notas independentes de 0 a 100, uma com olhar clínico e outra metodológico: peso clínico, informação nova, força da evidência, alcance e aplicabilidade. Entram os mais bem avaliados, com limite por área, e diretrizes e consensos formais têm prioridade.</li>
<li>As notas e as matérias são produzidas com auxílio de inteligência artificial (Claude, da Anthropic), sempre a partir do título e do resumo publicados de cada artigo. Um validador automático confere se cada número citado aparece no resumo, e a terminologia segue um glossário de português médico do Brasil.</li>
<li>Quando disponível, o bloco “No contexto da evidência” situa o estudo em relação às diretrizes e à literatura anterior, com base no OpenEvidence.</li>
<li>O selo “Muda algo agora?” diz o que o estudo sustenta: sim, pode fomentar a discussão ou não. Não é recomendação para um paciente específico.</li>
<li>Antes de ir ao ar, cada edição passa por essas checagens automáticas e fica disponível para revisão editorial.</li></ul>
<h2>Correções</h2><p>Correções de substância ficam registradas no fim da matéria, com data e motivo. As matérias resumem estudos publicados e não substituem a leitura do artigo original nem a avaliação de cada paciente.</p>
</div>{self.rodape()}"""
        return self.pagina("sobre.html", "Sobre", corpo, "mais", topo="Mais")

    def glossario(self) -> str:
        def bloco(tipo: str) -> str:
            its = sorted((d for d in self.siglas if d["tipo"] == tipo), key=lambda d: d["s"].lower())
            return "".join(f'<div id="g-{re.sub(r"[^a-z0-9]+", "-", d["s"].lower())}"><dt>{e(d["s"])}<span>{e(d["nome"])}</span></dt><dd>{e(d["explica"])}</dd></div>' for d in its)
        corpo = f"""<div class="wrap page prose"><h1>Glossário</h1>
<p class="muted">O que significam os números e as siglas que aparecem nas matérias. Nas matérias, toque numa sigla sublinhada para ver a explicação ali mesmo.</p>
<h2>Como ler os números</h2><dl class="glos">{bloco("numeros")}</dl>
<h2>Siglas e escalas</h2><dl class="glos">{bloco("siglas")}</dl></div>{self.rodape()}"""
        return self.pagina("glossario.html", "Glossário", corpo, "mais", topo="Glossário")

    def arquivo(self, eds: list[dict]) -> str:
        linhas = "".join(
            f'<li><a class="row" href="edicoes/{ed["id"]}.html">{SELO["disc"]}<span class="txt">Edição nº {ed["num"]}: {e(data_longa(dt.date.fromisoformat(ed["data"])))}'
            f'<small>{len(ed["itens"])} estudos · {e(ed["essencial"][0][:110])}…</small></span>{CHEV}</a></li>' for ed in reversed(eds))
        corpo = f'<div class="wrap page"><h1>Edições anteriores</h1><ul class="rows">{linhas}</ul></div>'
        return self.pagina("arquivo.html", "Edições anteriores", corpo, "mais", topo="Edições")

    def faixa(self, base: str) -> str:
        """Linha fina no topo: salvar o site na tela de início, com o ícone do app ao lado."""
        return (f'<div class="faixa" id="faixa" hidden><a class="fx-link" href="{base}instalar.html">'
                f'<img src="{base}icons/icon-192.png" alt="" width="34" height="34">'
                f'<span><b>Salve o Labirinto na tela de início</b><small id="fx-como">Toque em ⋯ › Compartilhar › Adicionar à Tela de Início</small></span></a>'
                f'<button class="fx-instalar" type="button" data-instalar hidden>Instalar</button>'
                f'<button class="fx-x" type="button" id="fx-fechar" aria-label="Não mostrar mais">{svg(I_X)}</button></div>')

    def instalar(self) -> str:
        def tela(conteudo: str, legenda: str, n: int) -> str:
            return f'<figure class="passoimg"><div class="phone">{conteudo}</div><figcaption><b>{n}</b>{legenda}</figcaption></figure>'
        linhas = '<div class="ph-lines"><i></i><i></i><i class="c"></i><i></i><i class="c"></i></div>'
        ios = "".join([
            tela(f'{linhas}<div class="ph-menu ios-pop"><span>Copiar</span><span class="hl">{svg(I_COMPARTILHAR)} Compartilhar</span><span>Favoritos</span></div>'
                 f'<div class="ph-bottom"><span class="ph-url">{e(self.host)}</span><span class="ph-btn hl">{svg(I_PONTOS_H, True)}</span></div>',
                 "Toque em ⋯ e depois em <b>Compartilhar</b>", 1),
            tela(f'<div class="ph-sheet"><span>Copiar</span><span>Adicionar aos Favoritos</span><span class="hl">Adicionar à Tela de Início {svg(I_ADD)}</span><span>Buscar na Página</span></div>',
                 "Toque em <b>Adicionar à Tela de Início</b>", 2),
            tela(f'<div class="ph-dialog"><div class="ph-dtop"><span>Cancelar</span><span class="hl">Adicionar</span></div>'
                 f'<div class="ph-app"><img src="icons/icon-192.png" alt=""><span>Labirinto</span></div><div class="ph-toggle"><span>Abrir como App Web</span><i></i></div></div>',
                 "Mantenha a opção ligada e toque em <b>Adicionar</b>", 3),
        ])
        android = "".join([
            tela(f'<div class="ph-top"><span class="ph-url">{e(self.host)}</span><span class="ph-btn hl">{svg(I_PONTOS_V, True)}</span></div>{linhas}',
                 "No Chrome, toque no menu <b>⋮</b>", 1),
            tela(f'<div class="ph-top"><span class="ph-url">{e(self.host)}</span><span class="ph-btn">{svg(I_PONTOS_V, True)}</span></div>'
                 f'<div class="ph-menu and-pop"><span>Nova guia</span><span>Histórico</span><span class="hl">Adicionar à tela inicial</span><span>Configurações</span></div>',
                 "Toque em <b>Adicionar à tela inicial</b>", 2),
            tela(f'{linhas}<div class="ph-dialog and"><b>Instalar app</b><div class="ph-app"><img src="icons/icon-192.png" alt=""><span>Labirinto</span></div>'
                 f'<div class="ph-dbtn"><span>Cancelar</span><span class="hl">Instalar</span></div></div>',
                 "Confirme em <b>Instalar</b>", 3),
        ])
        corpo = f"""<div class="wrap page"><h1>Salve o Labirinto na tela inicial</h1>
<p class="muted">Em 10 segundos o Labirinto vira um app no seu celular: ícone próprio, tela cheia, matérias salvas disponíveis sem internet.</p>
<div class="so" role="group" aria-label="Seu celular"><button type="button" data-so="ios" aria-pressed="true">iPhone</button><button type="button" data-so="android" aria-pressed="false">Android</button></div>
<section data-painel="ios"><div class="passos">{ios}</div>
<p class="dica">Se o site abriu dentro do WhatsApp ou do Instagram, toque primeiro em <b>Abrir no Safari</b>. No Chrome do iPhone, o botão Compartilhar fica ao lado do endereço.</p></section>
<section data-painel="android" hidden><button class="cta inst-um" type="button" data-instalar hidden>{svg(I_CELULAR)} Instalar agora</button><div class="passos">{android}</div>
<p class="dica">No Samsung Internet: menu ≡ → <b>Adicionar página a</b> → <b>Tela inicial</b>. Se o site abriu dentro do WhatsApp, toque em ⋮ → <b>Abrir no Chrome</b> antes.</p></section>
<p class="pronto" id="inst-pronto" hidden>Tudo certo: você já está usando o Labirinto como app.</p>
</div>{self.rodape()}"""
        return self.pagina("instalar.html", "Salvar na tela inicial", corpo, "mais", topo="Instalar o app")

    def simples(self, rel: str, titulo: str, texto: str, absoluto: bool = False) -> str:
        """Página curta. Com absoluto=True os endereços não dependem da pasta (necessário na 404, servida em qualquer pasta)."""
        base = f"{self.url}/" if absoluto else ""
        corpo = f'<div class="wrap page"><h1>{e(titulo)}</h1><p class="muted">{texto}</p><p><a class="cta" href="{base}index.html">Ir para a edição</a></p></div>'
        return self.pagina(rel, titulo, corpo, "edicao", topo=titulo, absoluto=absoluto)


# ---------------------------------------------------------------- arquivos auxiliares

def manifest(cfg: dict) -> dict:
    return {
        "name": cfg["nome"], "short_name": cfg["nome"], "description": cfg["lema_curto"], "lang": "pt-BR",
        "start_url": "./index.html", "scope": "./", "display": "standalone", "orientation": "portrait",
        "background_color": "#ffffff", "theme_color": "#13294b", "categories": ["medical", "news", "education"],
        "icons": [
            {"src": "icons/icon-192.png", "sizes": "192x192", "type": "image/png"},
            {"src": "icons/icon-512.png", "sizes": "512x512", "type": "image/png"},
            {"src": "icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
        "shortcuts": [
            {"name": "Edição da semana", "url": "./index.html"},
            {"name": "Buscar", "url": "./busca.html"},
            {"name": "Salvos", "url": "./salvos.html"},
        ],
    }


def indice_busca(eds: list[dict], areas: dict) -> dict:
    itens = []
    for ed in reversed(eds):
        for i in ed["itens"]:
            j = revista_curta(i["j"])  # índice enxuto: com 5 anos de edições continua leve no celular
            itens.append({"id": i["id"], "o": i["o"], "j": j, "sec": i["sec"], "area": areas[i["sec"]]["s"], "muda": i["muda"], "ed": ed["num"],
                          "busca": " ".join([i["t"], j, i["ev"], areas[i["sec"]]["n"]])})
    return {"itens": itens}


def feed(site: Site, eds: list[dict]) -> str:
    itens = []
    for ed in reversed(eds[-3:]):
        quando = dt.datetime.fromisoformat(ed["data"] + "T10:00:00").strftime("%a, %d %b %Y %H:%M:%S +0000")
        for i in ed["itens"]:
            link = f"{site.url}/materias/{i['id']}.html"
            itens.append(f"<item><title>{e(i['t'])}</title><link>{link}</link><guid>{link}</guid><pubDate>{quando}</pubDate><description>{e(i['s30'])}</description></item>")
    return (f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>{e(site.cfg["nome"])}</title><link>{site.url}/</link>'
            f'<description>{e(site.cfg["lema"])}</description><language>pt-BR</language>{"".join(itens)}</channel></rss>\n')


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--saida", default=str(RAIZ / "public"))
    ap.add_argument("--url-base", default=None)
    ap.add_argument("--hoje", default=None)
    args = ap.parse_args(argv)
    cfg = config("site")
    site = Site(publico(args.url_base.rstrip("/")) if args.url_base else (url_site(cfg) or "http://localhost:8000"))
    out = Path(args.saida)
    if out.exists():
        shutil.rmtree(out)
    (out / "materias").mkdir(parents=True)
    (out / "edicoes").mkdir()
    eds = edicoes()
    if not eds:
        raise SystemExit("Nenhuma edição em data/edicoes/")
    agenda = ler_json(DADOS / "agenda.json")
    hoje = dt.date.fromisoformat(args.hoje) if args.hoje else dt.date.today()
    escrever = lambda rel, txt: (out / rel).write_text(txt, encoding="utf-8")

    atual = eds[-1]
    escrever("index.html", site.edicao(atual, "index.html", agenda))
    for ed in eds:
        escrever(f"edicoes/{ed['id']}.html", site.edicao(ed, f"edicoes/{ed['id']}.html", agenda))
        its = ed["itens"]
        for k, it in enumerate(its):
            escrever(f"materias/{it['id']}.html", site.materia(it, ed, its[k - 1] if k else None, its[k + 1] if k + 1 < len(its) else None))
    escrever("busca.html", site.busca())
    escrever("salvos.html", site.salvos())
    escrever("agenda.html", site.agenda(agenda, hoje))
    escrever("sobre.html", site.sobre(eds))
    escrever("arquivo.html", site.arquivo(eds))
    escrever("instalar.html", site.instalar())
    escrever("glossario.html", site.glossario())
    escrever("offline.html", site.simples("offline.html", "Sem conexão", "Você está sem internet. As edições e matérias que você já abriu, e as salvas, continuam disponíveis."))
    escrever("404.html", site.simples("404.html", "Página não encontrada", "O endereço pode ter mudado. Volte para a edição da semana ou use a busca.", absoluto=True))
    escrever("busca.json", json.dumps(indice_busca(eds, site.area), ensure_ascii=False, separators=(",", ":")))
    ult = eds[-1]
    escrever("estado.json", json.dumps({"edicao": {"id": ult["id"], "num": ult["num"], "data": ult["data"]},
                                        "gerado_em": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}))  # lido pelo robô de saúde
    escrever("manifest.webmanifest", json.dumps(manifest(cfg), ensure_ascii=False, indent=1))
    escrever("feed.xml", feed(site, eds))
    paginas = ["", "busca.html", "agenda.html", "sobre.html", "arquivo.html", "instalar.html", "glossario.html"] + \
              [f"edicoes/{ed['id']}.html" for ed in eds] + [f"materias/{i['id']}.html" for ed in eds for i in ed["itens"]]
    escrever("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
             + "".join(f"<url><loc>{site.url}/{p}</loc></url>" for p in paginas) + "</urlset>\n")
    escrever("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {site.url}/sitemap.xml\n")
    if cfg.get("dominio_proprio"):
        escrever("CNAME", cfg["dominio_proprio"] + "\n")
    (out / ".nojekyll").write_text("")

    shutil.copytree(ASSETS / "icons", out / "icons")
    (out / "assets").mkdir()
    for nome in ("app.css", "app.js"):
        shutil.copy(ASSETS / nome, out / "assets" / nome)
    versao = hashlib.sha1((atual["id"] + dt.datetime.now(dt.timezone.utc).replace(tzinfo=None).isoformat()).encode()).hexdigest()[:10]
    escrever("sw.js", (ASSETS / "sw.js").read_text(encoding="utf-8").replace("__VERSAO__", versao))
    n = sum(len(ed["itens"]) for ed in eds)
    print(f"Site gerado em {out}: {len(eds)} edição(ões), {n} matérias.")


if __name__ == "__main__":
    main()
