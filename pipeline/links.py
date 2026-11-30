"""Confere os links externos do site gerado: sites dos eventos da agenda, PubMed e DOIs.

Uso: python -m pipeline.links public      (escreve um resumo em Markdown; nunca falha o robô)
"""
from __future__ import annotations

import concurrent.futures
import html
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

PROPRIOS = ("labirinto-orl.org", "fonts.googleapis.com", "fonts.gstatic.com")
NAVEGADOR = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15",
             "Accept": "text/html,application/xhtml+xml"}


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def coletar(raiz: Path) -> dict[str, set[str]]:
    """{url: {páginas onde aparece}} para os links externos."""
    achados: dict[str, set[str]] = {}
    for f in sorted(raiz.rglob("*.html")):
        for u in re.findall(r'href="(https?://[^"]+)"', f.read_text(encoding="utf-8")):
            u = html.unescape(u)
            if urlparse(u).netloc.endswith(PROPRIOS):
                continue
            achados.setdefault(u, set()).add(str(f.relative_to(raiz)))
    return achados


def checar(url: str) -> str:
    """'ok', 'ok (redireciona)' ou a descrição do problema."""
    doi = urlparse(url).netloc == "doi.org"
    abridor = urllib.request.build_opener(_SemRedirecionar) if doi else urllib.request.build_opener()
    try:
        with abridor.open(urllib.request.Request(url, headers=NAVEGADOR), timeout=25) as r:
            return "ok" if r.status < 400 else f"erro {r.status}"
    except urllib.error.HTTPError as e:
        if doi and e.code in (301, 302, 303, 307, 308):
            return "ok (redireciona)"
        if e.code in (401, 403, 429):
            return f"bloqueia robôs ({e.code}); abrir no navegador"
        return f"erro {e.code}"
    except Exception as e:
        return f"sem resposta ({type(e).__name__})"


def main(argv=None):
    raiz = Path((argv or sys.argv[1:] or ["public"])[0])
    links = coletar(raiz)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        resultados = dict(zip(links, ex.map(checar, links)))
    ruins = {u: r for u, r in resultados.items() if not r.startswith("ok")}
    print(f"### Links externos do site\n\n{len(links)} links conferidos; {len(links) - len(ruins)} abrindo normalmente.\n")
    if ruins:
        print("| Situação | Link | Onde aparece |\n| --- | --- | --- |")
        for u, r in sorted(ruins.items(), key=lambda x: x[1]):
            onde = ", ".join(sorted(links[u]))[:120]
            print(f"| {r} | {u} | {onde} |")
    print()


if __name__ == "__main__":
    main()
