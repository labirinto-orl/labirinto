#!/usr/bin/env python3
"""Gera os ícones do app e a imagem de compartilhamento (rodar uma vez, localmente; precisa do Playwright).

Uso: python site/gerar_icones.py
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

PASTA = Path(__file__).resolve().parent / "assets" / "icons"
ESPIRAL = "M7 25V7h18v18H11V11h10v10h-6v-6"  # espiral quadrada: labirinto e cóclea
MARINHO = "#13294b"


def icone(tam: int, raio: float, escala: float) -> str:
    s = 32 * escala
    off = (32 - s) / 2
    r = 32 * raio
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{tam}" height="{tam}" viewBox="0 0 32 32">'
            f'<rect width="32" height="32" rx="{r}" fill="{MARINHO}"/>'
            f'<g transform="translate({off} {off}) scale({escala})"><path d="{ESPIRAL}" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></g></svg>')


OG = f"""<html><body style="margin:0"><div style="width:1200px;height:630px;background:#fff;display:flex;align-items:center;gap:56px;padding:0 90px;box-sizing:border-box;font-family:Georgia,serif">
<svg width="300" height="300" viewBox="0 0 32 32"><rect width="32" height="32" rx="7" fill="{MARINHO}"/><g transform="translate(4 4) scale(.75)"><path d="{ESPIRAL}" fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></g></svg>
<div><div style="font-size:104px;font-weight:700;color:#13294b;letter-spacing:-2px">Labirinto</div>
<div style="font-size:38px;color:#536079;line-height:1.25;margin-top:14px;max-width:640px">O seu atalho semanal para o que foi publicado em Otorrinolaringologia.</div></div></div></body></html>"""


def main():
    PASTA.mkdir(parents=True, exist_ok=True)
    (PASTA / "favicon.svg").write_text(icone(32, .22, .82), encoding="utf-8")
    alvos = [("icon-192.png", 192, .22, .78), ("icon-512.png", 512, .22, .78), ("maskable-512.png", 512, 0, .62), ("apple-touch-icon.png", 180, 0, .72)]
    with sync_playwright() as p:
        b = p.chromium.launch()
        for nome, tam, raio, esc in alvos:
            pg = b.new_page(viewport={"width": tam, "height": tam})
            pg.set_content(f'<html><body style="margin:0;background:transparent">{icone(tam, raio, esc)}</body></html>')
            pg.screenshot(path=str(PASTA / nome), omit_background=True, clip={"x": 0, "y": 0, "width": tam, "height": tam})
        pg = b.new_page(viewport={"width": 1200, "height": 630})
        pg.set_content(OG)
        pg.screenshot(path=str(PASTA / "og.png"))
        b.close()
    print("Ícones gerados em", PASTA)


if __name__ == "__main__":
    main()
