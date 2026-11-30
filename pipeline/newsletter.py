"""Newsletter da edição via Buttondown: cria o e-mail e agenda o envio para segunda às 7h (Brasília).

Uso: python -m pipeline.newsletter [--edicao 2026-W49] [--previa]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import urllib.request

from .util import DADOS, EDICOES, config, edicoes, fmt_pub, ler_json, log, salvar_json, url_site

API = "https://api.buttondown.com/v1"
SIMBOLO = {"sim": "▲", "disc": "○", "nao": "×"}
ENVIADAS = DADOS / "enviadas.json"


def corpo(ed: dict, site: dict, areas: list[dict], agenda: list[dict]) -> tuple[str, str]:
    url = url_site(site) or "https://SEU-SITE"
    assunto = f"{site['nome']} nº {ed['num']}: o essencial da semana em otorrino"
    linhas = [f"*{site['lema']}*", "", "## O essencial", *[f"- {e}" for e in ed["essencial"]], ""]
    for a in areas:
        its = [i for i in ed["itens"] if i["sec"] == a["id"]]
        if not its:
            continue
        linhas.append(f"### {a['n']}")
        linhas += [f"- {SIMBOLO[i['muda']]} [{i['o']}]({url}/materias/{i['id']}.html) *{i['j']}*" for i in its]
        linhas.append("")
    linhas += [f"**[Leia a edição completa em 10 minutos →]({url}/edicoes/{ed['id']}.html#completa)**", ""]
    hoje = dt.date.fromisoformat(ed["data"])
    prox = [g for g in agenda if dt.date.fromisoformat(g["fim"]) >= hoje][:3]
    if prox:
        linhas += ["### Próximos congressos", *[f"- **{g['d']}**: {g['n']} ({g['l']})" for g in prox], ""]
    linhas += ["---", "▲ muda algo agora · ○ pode fomentar a discussão · × não muda agora", "",
               "As matérias resumem estudos publicados e não substituem a leitura do artigo original nem a avaliação de cada paciente."]
    return assunto, "\n".join(linhas)


def _api(metodo: str, caminho: str, dados: dict) -> dict:
    req = urllib.request.Request(f"{API}{caminho}", data=json.dumps(dados).encode(), method=metodo, headers={
        "Authorization": f"Token {os.environ['BUTTONDOWN_API_KEY']}",
        "Content-Type": "application/json",
        "X-API-Version": "2026-04-01",
    })
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode() or "{}")


def horario_envio(ed: dict, site: dict) -> str | None:
    h, m = map(int, site["envio"]["hora_local"].split(":"))
    local = dt.datetime.fromisoformat(ed["data"]).replace(hour=h, minute=m)
    utc = local - dt.timedelta(hours=site["envio"]["fuso_utc"])
    if utc <= dt.datetime.now(dt.timezone.utc).replace(tzinfo=None) + dt.timedelta(minutes=5):
        return None  # já passou do horário: publica imediatamente
    return utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--edicao")
    ap.add_argument("--previa", action="store_true", help="só imprime o e-mail, sem enviar")
    args = ap.parse_args(argv)
    site, areas, agenda = config("site"), config("areas"), ler_json(DADOS / "agenda.json")
    ed = ler_json(EDICOES / f"{args.edicao}.json") if args.edicao else edicoes()[-1]
    assunto, texto = corpo(ed, site, areas, agenda)
    if args.previa:
        print(f"Assunto: {assunto}\n\n{texto}")
        return
    if not os.environ.get("BUTTONDOWN_API_KEY"):
        log("Newsletter não configurada (sem BUTTONDOWN_API_KEY); nada a enviar")
        return
    if not url_site(site):
        log("Endereço do site desconhecido; newsletter não enviada")
        return
    enviadas = ler_json(ENVIADAS) if ENVIADAS.exists() else []
    if ed["id"] in enviadas:
        log(f"Edição {ed['id']} já foi enviada; nada a fazer")
        return
    email = _api("POST", "/emails", {"subject": assunto, "body": texto, "status": "draft"})
    quando = horario_envio(ed, site)
    _api("POST", f"/emails/{email['id']}/publish", {"publish_date": quando} if quando else {})
    log(f"Newsletter da edição {ed['id']} " + (f"agendada para {quando}" if quando else "enviada"))
    salvar_json(ENVIADAS, enviadas + [ed["id"]])


if __name__ == "__main__":
    main()
