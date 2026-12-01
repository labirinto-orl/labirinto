"""Verificação semanal de saúde do Labirinto (robô "Saúde do site", toda quarta de manhã).

Confere tudo o que pode parar o site ao longo dos anos e só escreve (issue "⚠️ Labirinto: verificação
semanal", que chega por e-mail) quando algo precisa de atenção. Quando tudo volta ao normal, o aviso fecha sozinho.

1. O site está no ar e com a edição da semana (estado.json).
2. O certificado de segurança (HTTPS) tem folga; o GitHub o renova sozinho enquanto o DNS estiver certo.
3. O domínio não venceu (RDAP público; se a renovação automática falhar, o aviso chega antes de o site cair).
4. A API do Claude aceita a chave e tem crédito (pergunta mínima, fração de centavo).
5. Os robôs agendados continuam ativos; se o GitHub desativou algum por inatividade, este robô religa.
6. O GitHub não anunciou o fim de algo que os robôs usam (avisos de descontinuação nas últimas execuções).
7. A agenda tem eventos à frente.

Uso no GitHub Actions: python3 -m pipeline.saude
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import socket
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

from . import claude
from .util import RAIZ, config, hoje_brasilia, log

GITHUB_API = os.environ.get("GITHUB_API_URL", "https://api.github.com")
REPO = os.environ.get("GITHUB_REPOSITORY", "")
UA = "labirinto-orl-saude/1.0 (+https://labirinto-orl.org)"
ROBOS_ESSENCIAIS = ("preparar.yml", "publicar.yml", "site.yml", "saude.yml", "agenda.yml")
AVISO_DESCONTINUACAO = re.compile(
    r"deprecat|no longer supported|will be removed|will stop|end of life|end-of-life|\bEOL\b|retire|brownout|"
    r"forced to run on|will be disabled|scheduled for removal", re.I)


# ------------------------------------------------------------------ acesso

def gh(caminho: str, metodo: str = "GET", corpo: dict | None = None):
    """API do GitHub com o token do próprio robô."""
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN", "")
    req = urllib.request.Request(f"{GITHUB_API}{caminho}", method=metodo,
                                 data=json.dumps(corpo).encode("utf-8") if corpo is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                                          "X-GitHub-Api-Version": "2022-11-28", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        dados = r.read()
        return json.loads(dados) if dados else {}


def baixar(url: str, tentativas: int = 3, timeout: int = 30) -> tuple[int, bytes]:
    """(status, corpo). Repete falhas de rede e erros 5xx; 4xx volta direto."""
    for n in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            if e.code < 500 or n == tentativas - 1:
                return e.code, b""
        except Exception:
            if n == tentativas - 1:
                raise
        time.sleep(20)
    return 0, b""


# ------------------------------------------------------------------ checagens (cada uma devolve problemas e notas)

def checar_site(url: str, hoje: dt.date) -> tuple[list[tuple[str, str]], list[str]]:
    try:
        st, corpo = baixar(f"{url}/estado.json?v={int(time.time())}")
    except Exception as e:
        return [("site", f"O site **{url}** não respondeu ({type(e).__name__}), nem depois de três tentativas. "
                         "Se continuar assim, o mais provável é o domínio ou o DNS na Porkbun.")], []
    if st != 200:
        return [("site", f"O site **{url}** respondeu com erro {st}. Se continuar assim, rode **Actions → 3. Atualizar o site**.")], []
    estado = json.loads(corpo)
    ed = estado.get("edicao") or {}
    data = dt.date.fromisoformat(ed["data"])
    dias = (hoje - data).days
    nota = f"Site no ar; edição mais recente: nº {ed.get('num')}, de {data:%d/%m/%Y}."
    if dias > 9:
        return [("edicao", f"A edição mais recente no site é a nº {ed.get('num')}, de {data:%d/%m}: faz {dias} dias sem edição nova "
                           "(o normal é toda segunda). Se você não segurou nenhuma prévia, procure um aviso de falha mais antigo "
                           "ou rode **Actions → 1. Preparar edição → Run workflow**.")], [nota]
    return [], [nota]


def dias_certificado(host: str) -> int:
    ctx = ssl.create_default_context()
    with socket.create_connection((host, 443), timeout=20) as s, ctx.wrap_socket(s, server_hostname=host) as t:
        fim = ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
    return int((fim - time.time()) // 86400)


def checar_certificado(host: str) -> tuple[list[tuple[str, str]], list[str]]:
    try:
        dias = dias_certificado(host)
    except ssl.SSLCertVerificationError as e:
        return [("certificado", f"O certificado de segurança de **{host}** está inválido ({e.verify_message}). "
                                "Os navegadores mostram alerta de site inseguro. Confira em GitHub → Settings → Pages se o "
                                "domínio aparece com “DNS check successful” e “Enforce HTTPS” marcado.")], []
    except Exception as e:
        return [], [f"Não consegui conferir o certificado agora ({type(e).__name__})."]
    if dias < 14:
        return [("certificado", f"O certificado de segurança de **{host}** vence em {dias} dias e o GitHub ainda não renovou. "
                                "Isso costuma indicar mudança nos registros de DNS da Porkbun (devem apontar para "
                                "labirinto-orl.github.io). Confira em GitHub → Settings → Pages.")], []
    return [], [f"Certificado HTTPS válido por mais {dias} dias (renovação automática)."]


RDAP_POR_TLD = {"org": "https://rdap.publicinterestregistry.org/rdap/domain/", "com": "https://rdap.verisign.com/com/v1/domain/"}


def dias_dominio(dominio: str, hoje: dt.date) -> int | None:
    """Dias até o vencimento, pelo registro público (RDAP); tenta o serviço geral e, se falhar, o do registro do .org/.com."""
    fontes = ["https://rdap.org/domain/"]
    if dominio.rsplit(".", 1)[-1] in RDAP_POR_TLD:
        fontes.append(RDAP_POR_TLD[dominio.rsplit(".", 1)[-1]])
    for fonte in fontes:
        try:
            st, corpo = baixar(fonte + urllib.parse.quote(dominio), tentativas=2)
        except Exception:
            continue
        if st != 200:
            continue
        for ev in json.loads(corpo).get("events") or []:
            if ev.get("eventAction") == "expiration":
                return (dt.date.fromisoformat(ev["eventDate"][:10]) - hoje).days
    return None


def checar_dominio(dominio: str, hoje: dt.date) -> tuple[list[tuple[str, str]], list[str]]:
    try:
        dias = dias_dominio(dominio, hoje)
    except Exception as e:
        return [], [f"Não consegui consultar o vencimento do domínio agora ({type(e).__name__})."]
    if dias is None:
        return [], ["O registro público do domínio não informou a data de vencimento."]
    vence = hoje + dt.timedelta(days=dias)
    if dias < 0:
        return [("dominio", f"**O domínio {dominio} venceu em {vence:%d/%m/%Y} e não foi renovado.** Ele ainda funciona por "
                            "poucos dias. Entre em porkbun.com → Domain Management, clique no ícone de renovação ao lado do domínio "
                            "e renove (de preferência por vários anos). Se o cartão salvo venceu, troque-o em Account → Billing.")], []
    if dias < 3:
        return [("dominio", f"O domínio {dominio} vence em {dias} dia(s) ({vence:%d/%m/%Y}) e ainda não foi renovado. A Porkbun "
                            "renova sozinha perto do vencimento; se o cartão salvo venceu, a renovação falha. Confira em "
                            "porkbun.com → Domain Management.")], []
    return [], [f"Domínio {dominio} pago até {vence:%d/%m/%Y} ({dias} dias)."]


def checar_api() -> tuple[list[tuple[str, str]], list[str]]:
    modelos = config("site")["modelos"]
    problema = claude.checar_conta(modelos["triagem"])
    if problema and "instabilidade passageira" not in problema:
        return [("api", f"{problema} Sem isso, a edição de domingo não sai.")], []
    notas = [problema] if problema else ["API do Claude: chave aceita e com crédito."]
    notas += claude.AVISOS
    return [], notas


def checar_robos() -> tuple[list[tuple[str, str]], list[str]]:
    problemas, notas = [], []
    for w in gh(f"/repos/{REPO}/actions/workflows?per_page=100").get("workflows", []):
        arquivo = w.get("path", "").rsplit("/", 1)[-1]
        if arquivo not in ROBOS_ESSENCIAIS or w.get("state") == "active":
            continue
        if w.get("state") == "disabled_inactivity":
            try:
                gh(f"/repos/{REPO}/actions/workflows/{w['id']}/enable", metodo="PUT")
                notas.append(f"O GitHub tinha desativado o robô “{w['name']}” por inatividade; ele foi religado.")
                continue
            except Exception as e:
                log(f"Não consegui religar {arquivo}: {e}")
        problemas.append(("robos", f"O robô “{w['name']}” está desativado ({w.get('state')}). Para religar: aba **Actions**, "
                                   f"clique nele na coluna da esquerda e depois em **Enable workflow**."))
    if not problemas:
        notas.append("Robôs agendados ativos.")
    return problemas, notas


def avisos_github() -> list[str]:
    """Avisos de descontinuação nas últimas execuções concluídas dos robôs principais."""
    achados = []
    for arquivo in ("site.yml", "preparar.yml", "publicar.yml"):
        runs = gh(f"/repos/{REPO}/actions/workflows/{arquivo}/runs?per_page=1&status=completed").get("workflow_runs") or []
        if not runs:
            continue
        for job in gh(f"/repos/{REPO}/actions/runs/{runs[0]['id']}/jobs").get("jobs") or []:
            for a in gh(f"/repos/{REPO}/check-runs/{job['id']}/annotations") or []:
                msg = (a.get("message") or "").strip()
                if a.get("annotation_level") in ("warning", "failure") and AVISO_DESCONTINUACAO.search(msg):
                    achados.append(msg.split("\n")[0][:300])
    return sorted(set(achados))


def checar_avisos_github() -> tuple[list[tuple[str, str]], list[str]]:
    try:
        achados = avisos_github()
    except Exception as e:
        return [], [f"Não consegui ler os avisos do GitHub agora ({type(e).__name__})."]
    if achados:
        lista = "\n".join(f"  - {a}" for a in achados)
        return [("github", "O GitHub avisou que algo usado pelos robôs vai deixar de funcionar no futuro. Ainda funciona, "
                           "mas convém atualizar com antecedência: peça ao Claude “atualize os robôs do Labirinto conforme "
                           f"o aviso do GitHub” (uns 5 minutos). O aviso:\n{lista}")], []
    return [], ["Sem avisos de descontinuação do GitHub."]


def checar_agenda(hoje: dt.date) -> tuple[list[tuple[str, str]], list[str]]:
    agenda = json.loads((RAIZ / "data" / "agenda.json").read_text(encoding="utf-8"))
    futuros = [g for g in agenda if dt.date.fromisoformat(g["fim"]) >= hoje]
    proximos = [g for g in futuros if dt.date.fromisoformat(g["inicio"]) <= hoje + dt.timedelta(days=180)]
    nota = f"Agenda: {len(futuros)} eventos à frente, {len(proximos)} nos próximos 6 meses."
    if len(futuros) < 6 or len(proximos) < 2:
        return [("agenda", f"A agenda está ficando vazia ({len(futuros)} eventos à frente, {len(proximos)} nos próximos 6 meses). "
                           "O robô “Atualizar agenda” não encontrou datas novas nos sites oficiais. Peça ao Claude para "
                           "revisar as fontes da agenda.")], [nota]
    return [], [nota]


# ------------------------------------------------------------------ aviso por e-mail

def avisar(problemas: list[tuple[str, str]], notas: list[str], hoje: dt.date):
    """Abre (ou atualiza) o aviso quando há problemas; fecha o aviso quando tudo voltou ao normal."""
    abertos = gh(f"/repos/{REPO}/issues?labels=saude&state=open&per_page=10")
    if not problemas:
        for i in abertos:
            gh(f"/repos/{REPO}/issues/{i['number']}/comments", "POST", {"body": f"Tudo certo de novo na verificação de {hoje:%d/%m/%Y}."})
            gh(f"/repos/{REPO}/issues/{i['number']}", "PATCH", {"state": "closed"})
        return
    chaves = sorted({c for c, _ in problemas})
    marca = f"<!-- saude:{','.join(chaves)} -->"
    corpo = "\n".join([marca, f"A verificação semanal de {hoje:%d/%m/%Y} encontrou o que precisa de atenção:", "",
                       *[f"- {t}" for _, t in problemas], "", "<details><summary>O que está em ordem</summary>", "",
                       *[f"- {n}" for n in notas], "", "</details>", "",
                       "Este aviso fecha sozinho quando a próxima verificação (toda quarta) estiver limpa."])
    if abertos:
        atual = abertos[0]
        if marca not in (atual.get("body") or ""):  # problema novo: comenta (gera e-mail); o mesmo problema não repete
            gh(f"/repos/{REPO}/issues/{atual['number']}/comments", "POST", {"body": corpo})
        gh(f"/repos/{REPO}/issues/{atual['number']}", "PATCH", {"body": corpo})
        return
    try:
        gh(f"/repos/{REPO}/labels", "POST", {"name": "saude", "color": "d93f0b", "description": "Verificação semanal do site"})
    except urllib.error.HTTPError:
        pass  # já existe
    gh(f"/repos/{REPO}/issues", "POST", {"title": "⚠️ Labirinto: verificação semanal encontrou um problema", "body": corpo,
                                         "labels": ["saude"], "assignees": [REPO.split("/")[0]]})


def checar_config_pages(pages: dict) -> list[tuple[str, str]]:
    """O site é publicado do ramo gh-pages; se alguém mexer nisso em Settings → Pages, as edições param de aparecer."""
    if not pages:
        return []
    problemas = []
    if pages.get("build_type") != "legacy" or (pages.get("source") or {}).get("branch") != "gh-pages":
        problemas.append(("fonte", "O GitHub Pages deixou de publicar o ramo gh-pages, e as edições novas não chegam ao site. "
                                   "Em GitHub → Settings → Pages, em Source, escolha “Deploy from a branch”, ramo gh-pages, pasta / (root)."))
    dominio = config("site").get("dominio_proprio") or ""
    if dominio and (pages.get("cname") or "") != dominio:
        problemas.append(("dominio-pages", f"O domínio {dominio} saiu das configurações do GitHub Pages. "
                                           f"Em GitHub → Settings → Pages, em Custom domain, escreva {dominio} e salve."))
    return problemas


def main(argv=None):
    hoje = hoje_brasilia()
    pages = {}
    try:
        pages = gh(f"/repos/{REPO}/pages")
    except Exception as e:
        log(f"Pages: {e}")
    url = (pages.get("html_url") or "https://labirinto-orl.org").rstrip("/")
    host = urllib.parse.urlparse(url).hostname or "labirinto-orl.org"
    problemas: list[tuple[str, str]] = []
    notas: list[str] = []
    if pages and not pages.get("https_enforced"):
        problemas.append(("https", "O HTTPS obrigatório está desligado em GitHub → Settings → Pages (“Enforce HTTPS”)."))
    problemas += checar_config_pages(pages)

    checagens = [("site", lambda: checar_site(url, hoje)), ("certificado", lambda: checar_certificado(host)),
                 ("api", checar_api), ("robos", checar_robos), ("github", checar_avisos_github),
                 ("agenda", lambda: checar_agenda(hoje))]
    if not host.endswith("github.io"):
        checagens.insert(2, ("dominio", lambda: checar_dominio(host, hoje)))
    for nome, fn in checagens:
        try:
            p, n = fn()
            problemas += p
            notas += n
        except Exception as e:  # uma checagem com defeito não impede as outras
            notas.append(f"Não consegui fazer a checagem “{nome}” ({type(e).__name__}: {e}).")

    resumo = ["### Verificação semanal", "", *([f"- ⚠️ {t}" for _, t in problemas] or ["- ✅ Nada precisa de atenção."]),
              "", *[f"- {n}" for n in notas]]
    print("\n".join(resumo))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("\n".join(resumo) + "\n")
    if REPO and os.environ.get("SAUDE_SEM_AVISO") != "1":
        avisar(problemas, notas, hoje)


if __name__ == "__main__":
    main()
