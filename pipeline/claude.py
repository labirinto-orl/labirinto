"""Cliente da API do Claude feito só com a biblioteca padrão do Python.

Pensado para rodar anos sem manutenção:
- Sem bibliotecas externas: nada para desatualizar, quebrar ou sumir do PyPI.
- Modelo aposentado pela Anthropic (erro 404): troca sozinho pelo mais novo da mesma linha
  (haiku → haiku, sonnet → sonnet) e registra a troca em AVISOS, que aparece na prévia.
- Saída em JSON estruturado (output_config). Se um dia a API recusar esse parâmetro, o cliente pede o JSON
  pelo próprio texto e confere o formato do mesmo jeito.
- Erros passageiros (sobrecarga, limite de requisições, rede): novas tentativas com espera crescente.
- Erros que não se resolvem repetindo (sem crédito, chave recusada): ErroFatal, com explicação em português.

Os testes trocam `chamar` (ou `_http`) por funções falsas, então nada aqui roda sem chave.
"""
from __future__ import annotations

import http.client
import json
import os
import random
import re
import time
import urllib.error
import urllib.request

from .util import log

API = os.environ.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com").rstrip("/") + "/v1"
VERSAO_API = "2023-06-01"  # versão estável da API de mensagens
TRANSITORIOS = {408, 409, 429, 500, 502, 503, 504, 529}
LINHAS = ("haiku", "sonnet", "opus")
PREFERENCIA = {"haiku": ("haiku", "sonnet"), "sonnet": ("sonnet", "opus", "haiku"), "opus": ("opus", "sonnet")}
RESTRITOS = ("mythos", "fable")  # linhas de acesso restrito ou muito mais caras: nunca escolhidas sozinhas

USO = {"entrada": 0, "saida": 0, "chamadas": 0}
AVISOS: list[str] = []  # trocas automáticas feitas nesta execução (modelo aposentado, formato de saída)
PRECO_POR_MTOK = {  # US$ por milhão de tokens (entrada, saída) — confira em platform.claude.com/docs/en/about-claude/pricing
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
}
PRECO_POR_LINHA = {"haiku": (1.0, 5.0), "sonnet": (3.0, 15.0), "opus": (5.0, 25.0)}  # estimativa para modelos futuros

_SUBSTITUTOS: dict[str, str] = {}
_ESTRUTURADO = True


class ErroFatal(RuntimeError):
    """Erro que não adianta repetir: conta sem crédito, chave recusada, sem permissão ou nenhum modelo disponível."""


class ErroApi(RuntimeError):
    """Resposta de erro da API, com o código HTTP em status_code."""

    def __init__(self, status_code: int, tipo: str, mensagem: str, espera: str | None = None):
        super().__init__(f"{status_code} {tipo}: {mensagem}")
        self.status_code, self.tipo, self.mensagem, self.espera = status_code, tipo, mensagem, espera


def motivo_fatal(erro: Exception) -> str | None:
    """Explicação em português quando o erro da API não se resolve tentando de novo; None nos demais casos."""
    status = getattr(erro, "status_code", None)
    nome = type(erro).__name__
    texto = str(erro).lower()
    if status == 402 or (status == 400 and ("credit" in texto or "billing" in texto)):
        return ("A conta da API do Claude está sem crédito. Adicione crédito em platform.claude.com → Settings → Billing "
                "(dá para ligar a recarga automática ali mesmo).")
    if status == 401 or nome == "AuthenticationError":
        return ("A chave da API do Claude foi recusada (apagada, vencida ou colada errada). Crie uma nova em "
                "platform.claude.com → Settings → API keys e substitua o segredo ANTHROPIC_API_KEY no GitHub.")
    if status == 403 or nome == "PermissionDeniedError":
        return "A chave da API do Claude não tem permissão para usar o modelo. Confira o workspace da chave no Claude Console."
    if status == 404 or nome == "NotFoundError":
        return ("A API do Claude não encontrou o modelo nem um substituto da mesma linha para esta conta. "
                "É preciso escolher outro modelo em config/site.json.")
    return None


def linha(modelo: str) -> str | None:
    """Linha do modelo ('haiku', 'sonnet' ou 'opus'), pelo nome."""
    return next((l for l in LINHAS if l in modelo), None)


# ------------------------------------------------------------------ HTTP

def _http(metodo: str, caminho: str, corpo: dict | None = None, timeout: int = 600) -> dict:
    """Uma requisição à API. Erros HTTP viram ErroApi; falhas de rede sobem como OSError."""
    chave = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not chave:
        raise ErroFatal("Falta a chave da API do Claude: o segredo ANTHROPIC_API_KEY não está configurado no GitHub.")
    dados = json.dumps(corpo).encode("utf-8") if corpo is not None else None
    req = urllib.request.Request(API + caminho, data=dados, method=metodo, headers={
        "x-api-key": chave, "anthropic-version": VERSAO_API, "content-type": "application/json",
        "accept": "application/json", "user-agent": "labirinto-orl/1.0 (+https://labirinto-orl.org)"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        bruto = e.read().decode("utf-8", "replace")
        try:
            erro = (json.loads(bruto) or {}).get("error") or {}
        except (json.JSONDecodeError, AttributeError):
            erro = {}
        espera = e.headers.get("retry-after") if e.headers else None
        raise ErroApi(e.code, erro.get("type", ""), erro.get("message", bruto[:300]), espera) from None


def _espera(tentativa: int, sugerida: str | None = None) -> float:
    try:
        if sugerida is not None and 0 <= float(sugerida) <= 120:
            return float(sugerida) + random.uniform(0, 2)
    except ValueError:
        pass
    return min(60.0, 2.0 ** (tentativa + 1)) + random.uniform(0, 2)


def _enviar(caminho: str, corpo: dict | None = None, metodo: str = "POST", tentativas: int = 6) -> dict:
    """Requisição com novas tentativas para erros passageiros (sobrecarga, limite de taxa, rede)."""
    for n in range(tentativas):
        try:
            return _http(metodo, caminho, corpo)
        except ErroApi as e:
            if e.status_code not in TRANSITORIOS or n == tentativas - 1:
                raise
            pausa = _espera(n, e.espera)
            log(f"API do Claude ocupada ({e.status_code} {e.tipo}); nova tentativa em {pausa:.0f} s")
        except (OSError, http.client.HTTPException) as e:  # rede instável, tempo esgotado, conexão caída
            if n == tentativas - 1:
                raise
            pausa = _espera(n)
            log(f"Falha de rede com a API do Claude ({type(e).__name__}: {e}); nova tentativa em {pausa:.0f} s")
        time.sleep(pausa)
    raise RuntimeError("inalcançável")


# ------------------------------------------------------------------ modelos

def modelos_disponiveis() -> list[dict]:
    """Modelos que a conta pode usar agora (API de modelos, com paginação)."""
    lista, depois = [], None
    for _ in range(20):
        resp = _enviar("/models?limit=100" + (f"&after_id={depois}" if depois else ""), metodo="GET")
        lista += resp.get("data") or []
        if not resp.get("has_more"):
            break
        depois = resp.get("last_id")
    return lista


def substituto(modelo: str) -> str:
    """Modelo mais novo da mesma linha, para quando o configurado foi aposentado."""
    if modelo in _SUBSTITUTOS:
        return _SUBSTITUTOS[modelo]
    disponiveis = [m for m in modelos_disponiveis()
                   if m.get("id") and not any(r in m["id"] for r in RESTRITOS) and m["id"] != modelo]
    for l in PREFERENCIA.get(linha(modelo) or "sonnet", ("sonnet", "haiku")):
        candidatos = [m for m in disponiveis if l in m["id"]]
        if candidatos:
            novo = max(candidatos, key=lambda m: (m.get("created_at") or "", m["id"]))["id"]
            _SUBSTITUTOS[modelo] = novo
            aviso = f"O modelo {modelo} foi aposentado pela Anthropic; o robô passou a usar {novo} automaticamente."
            AVISOS.append(aviso)
            log(aviso)
            return novo
    raise ErroFatal(motivo_fatal(ErroApi(404, "not_found_error", "model")))


# ------------------------------------------------------------------ JSON

def _extrair_json(texto: str) -> dict:
    """Lê o JSON da resposta, tolerando cercas de código ou texto em volta."""
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        t = texto.strip()
        if t.startswith("```"):
            t = t.split("\n", 1)[1] if "\n" in t else t
            t = t.rsplit("```", 1)[0]
        ini, fim = t.find("{"), t.rfind("}")
        if ini >= 0 and fim > ini:
            return json.loads(t[ini:fim + 1])
        raise


def conforma(dado, esquema: dict) -> bool:
    """Confere o essencial do esquema JSON (tipos, campos obrigatórios, enums). Vale nos dois modos de saída."""
    tipo = esquema.get("type")
    if "enum" in esquema and dado not in esquema["enum"]:
        return False
    if tipo == "object":
        if not isinstance(dado, dict) or any(k not in dado for k in esquema.get("required", [])):
            return False
        props = esquema.get("properties", {})
        return all(conforma(v, props[k]) for k, v in dado.items() if k in props)
    if tipo == "array":
        if not isinstance(dado, list):
            return False
        itens = esquema.get("items")
        return all(conforma(v, itens) for v in dado) if isinstance(itens, dict) else True
    if tipo == "string":
        return isinstance(dado, str)
    if tipo == "integer":
        return isinstance(dado, int) and not isinstance(dado, bool)
    if tipo == "number":
        return isinstance(dado, (int, float)) and not isinstance(dado, bool)
    if tipo == "boolean":
        return isinstance(dado, bool)
    return True


def _corpo(modelo: str, sistema: str, usuario: str, esquema: dict, limite: int) -> dict:
    corpo = {"model": modelo, "max_tokens": limite, "system": sistema, "messages": [{"role": "user", "content": usuario}]}
    if _ESTRUTURADO:
        corpo["output_config"] = {"format": {"type": "json_schema", "schema": esquema}}
    else:
        corpo["messages"][0]["content"] = (usuario + "\n\nResponda somente com um objeto JSON válido, sem nenhum texto antes ou "
                                           "depois, seguindo exatamente este esquema JSON:\n" + json.dumps(esquema, ensure_ascii=False))
    return corpo


def _contar(resp: dict, modelo: str):
    uso = resp.get("usage") or {}
    ent = sum(int(uso.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    sai = int(uso.get("output_tokens") or 0)
    USO["entrada"] += ent
    USO["saida"] += sai
    USO["chamadas"] += 1
    por = USO.setdefault("por_modelo", {}).setdefault(modelo, [0, 0])
    por[0] += ent
    por[1] += sai


def chamar(modelo: str, sistema: str, usuario: str, esquema: dict, max_tokens: int = 6000) -> dict:
    """Envia uma mensagem e devolve o JSON no formato do esquema."""
    global _ESTRUTURADO
    usado = _SUBSTITUTOS.get(modelo, modelo)
    limite, falhas, trocas = max_tokens, 0, 0
    while falhas < 4:
        try:
            resp = _enviar("/messages", _corpo(usado, sistema, usuario, esquema, limite))
        except ErroApi as e:
            msg = (e.mensagem or "").lower()
            if e.status_code == 404 and "model" in msg and trocas < 2:
                usado, trocas = substituto(modelo), trocas + 1
                continue
            if e.status_code == 400 and _ESTRUTURADO and any(k in msg for k in ("output_config", "json_schema", "output format", "structured output")):
                _ESTRUTURADO = False
                aviso = "A API recusou a saída estruturada; o robô passou a pedir o JSON pelo texto e a conferir o formato."
                AVISOS.append(aviso)
                log(aviso)
                continue
            if e.status_code == 400 and "max_tokens" in msg:  # modelo novo com limite de saída menor
                menores = [int(n) for n in re.findall(r"\d{3,6}", msg) if int(n) < limite]
                if menores:
                    limite = max(menores)
                    log(f"Limite de saída do modelo é menor; usando max_tokens={limite}")
                    continue
            motivo = motivo_fatal(e)
            if motivo:
                raise ErroFatal(motivo) from e
            falhas += 1
            if falhas >= 4:
                raise
            log(f"Erro na API do Claude ({e}); repetindo")
            time.sleep(5 * falhas)
            continue
        except (OSError, http.client.HTTPException) as e:
            falhas += 1
            if falhas >= 4:
                raise
            log(f"Sem conexão com a API do Claude ({type(e).__name__}: {e}); repetindo")
            time.sleep(15 * falhas)
            continue

        _contar(resp, usado)
        texto = "".join(b.get("text", "") for b in resp.get("content") or [] if b.get("type") == "text")
        parada = resp.get("stop_reason", "?")
        try:
            dado = _extrair_json(texto)
            if conforma(dado, esquema):
                return dado
            log(f"Resposta fora do esquema (parada: {parada}); repetindo")
        except json.JSONDecodeError:
            log(f"Resposta fora do formato JSON (parada: {parada}; {len(texto)} caracteres; início: {texto[:160]!r}); repetindo")
            if parada == "max_tokens":
                limite = min(limite * 2, 16000)
        falhas += 1
    raise RuntimeError("Não foi possível obter JSON válido do Claude")


def checar_conta(modelo: str) -> str | None:
    """Pergunta mínima (custa uma fração de centavo) para saber se a chave e o crédito estão em dia.

    Devolve None quando está tudo certo, ou a explicação do problema.
    """
    usado = _SUBSTITUTOS.get(modelo, modelo)
    for _ in range(2):
        try:
            _enviar("/messages", {"model": usado, "max_tokens": 1, "messages": [{"role": "user", "content": "ok"}]}, tentativas=4)
            return None
        except ErroFatal as e:
            return str(e)
        except ErroApi as e:
            if e.status_code == 404 and "model" in (e.mensagem or "").lower():
                try:
                    usado = substituto(modelo)
                    continue
                except ErroFatal as f:
                    return str(f)
            return motivo_fatal(e) or f"A API do Claude respondeu com erro: {e}"
        except (OSError, http.client.HTTPException) as e:
            return f"Não consegui falar com a API do Claude ({type(e).__name__}); pode ser instabilidade passageira."
    return None


def custo_estimado() -> float:
    total = 0.0
    for modelo, (ent, sai) in USO.get("por_modelo", {}).items():
        p_ent, p_sai = PRECO_POR_MTOK.get(modelo) or PRECO_POR_LINHA.get(linha(modelo) or "", (3.0, 15.0))
        total += ent / 1e6 * p_ent + sai / 1e6 * p_sai
    return total
