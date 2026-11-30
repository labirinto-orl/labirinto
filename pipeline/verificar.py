"""Confere se tudo está pronto para o robô funcionar e mostra o resultado em português, com o que fazer.

Roda no GitHub (workflow "0. Começar"). Lê a chave da API do Claude, testa uma chamada mínima (custa uma
fração de centavo), confere o PubMed, o GitHub Pages e as issues, e escreve um resumo na página do robô.

Variáveis: ANTHROPIC_API_KEY, BUTTONDOWN_API_KEY (opcional), PAGES ("tipo endereço", vazio se desligado),
ISSUES ("true"/"false"), GITHUB_STEP_SUMMARY e GITHUB_OUTPUT (preenchidas pelo GitHub).
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

from . import pubmed
from .util import config, log

API = "https://api.anthropic.com/v1"
OK, ERRO, OPCIONAL = "✅", "❌", "➖"


def _anthropic(metodo: str, caminho: str, chave: str, corpo: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(f"{API}{caminho}", method=metodo, data=json.dumps(corpo).encode() if corpo else None, headers={
        "x-api-key": chave, "anthropic-version": "2023-06-01", "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except ValueError:
            return e.code, {}


def checar_claude(chave: str, modelos: dict) -> tuple[bool, str]:
    if not chave:
        return False, ("A chave não foi encontrada. Em Settings → Secrets and variables → Actions, crie o segredo "
                       "**ANTHROPIC_API_KEY** (exatamente com esse nome) e cole a chave do Claude Console.")
    if not chave.startswith("sk-ant-"):
        return False, "O segredo ANTHROPIC_API_KEY existe, mas não parece uma chave do Claude (deveria começar com sk-ant-). Crie outra chave e cole de novo."
    try:
        st, resp = _anthropic("POST", "/messages", chave, {
            "model": modelos["triagem"], "max_tokens": 5, "messages": [{"role": "user", "content": "Responda apenas: ok"}]})
    except Exception as e:  # rede
        return False, f"Não consegui falar com a API do Claude ({e}). Rode de novo em alguns minutos."
    msg = (resp.get("error") or {}).get("message", "")
    if st == 401:
        return False, "A chave foi recusada (inválida ou apagada). Crie uma nova no Claude Console e substitua o segredo ANTHROPIC_API_KEY."
    if st == 400 and "credit" in msg.lower():
        return False, "A chave funciona, mas a conta está sem crédito. Adicione crédito em platform.claude.com → Settings → Billing."
    if st == 403:
        return False, f"A chave não tem permissão para usar a API ({msg}). Confira o workspace da chave no Claude Console."
    if st == 404:
        return False, f"O modelo {modelos['triagem']} não foi encontrado para esta conta. Me avise para eu ajustar config/site.json."
    if st == 429 or st >= 500:
        return False, "A API do Claude está ocupada agora. Rode de novo em alguns minutos."
    if st != 200:
        return False, f"Resposta inesperada da API do Claude ({st}: {msg})."
    faltando = []
    for papel in ("redacao", "revisao"):
        try:
            s2, _ = _anthropic("GET", f"/models/{modelos[papel]}", chave)
            if s2 == 404:
                faltando.append(modelos[papel])
        except Exception:
            pass
    if faltando:
        return False, f"A chave funciona, mas o modelo {', '.join(sorted(set(faltando)))} não está disponível. Me avise para eu ajustar config/site.json."
    return True, f"Chave aceita e com crédito; modelos {modelos['triagem']} e {modelos['redacao']} disponíveis."


def checar_pubmed() -> tuple[bool, str]:
    try:
        resp = json.loads(pubmed._get("esearch.fcgi", {"db": "pubmed", "term": "otolaryngology", "reldate": 7,
                                                       "datetype": "edat", "retmax": 0, "retmode": "json"}, tentativas=3))
        n = int(resp["esearchresult"]["count"])
        return True, f"PubMed respondendo ({n} artigos de otorrino indexados nos últimos 7 dias)."
    except Exception as e:
        return False, f"O PubMed não respondeu ({e}). Costuma ser passageiro: rode de novo mais tarde."


def checar_pages(pages: str) -> tuple[bool, str]:
    tipo, _, endereco = (pages or "").partition(" ")
    if not tipo:
        return False, "O site ainda está desligado. Em **Settings → Pages**, em **Source**, escolha **GitHub Actions** e rode este robô de novo."
    if tipo != "workflow":
        return False, "O GitHub Pages está ligado no modo errado. Em **Settings → Pages → Source**, troque **Deploy from a branch** por **GitHub Actions** e rode de novo."
    return True, f"Ligado. Endereço do site: {endereco}"


def main():
    site = config("site")
    linhas, obrigatorios = [], []

    def item(nome: str, ok: bool | None, texto: str, obrigatorio: bool = True):
        linhas.append(f"| {OK if ok else (OPCIONAL if ok is None else ERRO)} | {nome} | {texto} |")
        if obrigatorio:
            obrigatorios.append(bool(ok))

    ok_pages, txt_pages = checar_pages(os.environ.get("PAGES", ""))
    item("Site (GitHub Pages)", ok_pages, txt_pages)
    ok_claude, txt_claude = checar_claude(os.environ.get("ANTHROPIC_API_KEY", "").strip(), site["modelos"])
    item("Chave da API do Claude", ok_claude, txt_claude)
    ok_pm, txt_pm = checar_pubmed()
    item("PubMed", ok_pm, txt_pm)
    issues = os.environ.get("ISSUES", "true") == "true"
    item("Prévias por e-mail (Issues)", issues, "Ligadas." if issues else "Em **Settings → General → Features**, marque **Issues**.")
    if os.environ.get("BUTTONDOWN_API_KEY"):
        item("Newsletter (Buttondown)", bool(site.get("buttondown_usuario")),
             "Chave encontrada." if site.get("buttondown_usuario") else "Chave encontrada, mas falta o nome de usuário do Buttondown em config/site.json.", obrigatorio=False)
    else:
        item("Newsletter (Buttondown)", None, "Opcional, ainda não configurada.", obrigatorio=False)
    oe = os.environ.get("OPENEVIDENCE_API_KEY")
    item("OpenEvidence", True if oe else None, "Chave encontrada." if oe else "Opcional, sem chave por enquanto.", obrigatorio=False)

    tudo = all(obrigatorios)
    titulo = ("## Tudo pronto ✅\n\nO site está sendo publicado agora (leva 1 ou 2 minutos). O robô vai preparar a próxima edição "
              "no domingo à noite, e você recebe a prévia por e-mail.") if tudo else \
             "## Falta pouco\n\nCorrija os itens com ❌ e rode **0. Começar** de novo."
    if ok_pages and not tudo:
        titulo += " O site já está sendo publicado mesmo assim."
    resumo = "\n".join([titulo, "", "| | Item | Situação |", "| --- | --- | --- |", *linhas, ""])
    print(resumo)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(resumo + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as f:
            f.write(f"pages={'sim' if ok_pages else 'nao'}\ntudo={'sim' if tudo else 'nao'}\n")
    log("Verificação concluída: " + ("tudo certo" if tudo else "há pendências"))


if __name__ == "__main__":
    main()
