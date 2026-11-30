"""Cliente mínimo da API do Claude (SDK oficial `anthropic`), com saída em JSON estruturado.

Os testes trocam `chamar` por uma função falsa, então nada aqui roda sem chave.
"""
from __future__ import annotations

import json
import os
import time

from .util import log

USO = {"entrada": 0, "saida": 0, "chamadas": 0}
PRECO_POR_MTOK = {  # US$ por milhão de tokens (entrada, saída) — confira em platform.claude.com/docs/en/about-claude/pricing
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
}
_cliente = None


class ErroFatal(RuntimeError):
    """Erro que não adianta repetir: conta sem crédito, chave recusada, sem permissão ou modelo inexistente."""


def motivo_fatal(erro: Exception) -> str | None:
    """Explicação em português quando o erro da API não se resolve tentando de novo; None nos demais casos."""
    status = getattr(erro, "status_code", None)
    nome = type(erro).__name__
    texto = str(erro).lower()
    if status == 400 and ("credit" in texto or "billing" in texto):
        return ("A conta da API do Claude está sem crédito. Adicione crédito em platform.claude.com → Settings → Billing "
                "(dá para ligar a recarga automática ali mesmo).")
    if status == 401 or nome == "AuthenticationError":
        return ("A chave da API do Claude foi recusada (apagada, vencida ou colada errada). Crie uma nova em "
                "platform.claude.com → Settings → API keys e substitua o segredo ANTHROPIC_API_KEY no GitHub.")
    if status == 403 or nome == "PermissionDeniedError":
        return "A chave da API do Claude não tem permissão para usar o modelo. Confira o workspace da chave no Claude Console."
    if status == 404 or nome == "NotFoundError":
        return ("O modelo configurado em config/site.json não existe mais para esta conta (os modelos são aposentados "
                "com aviso prévio). É preciso trocar o nome do modelo nesse arquivo.")
    return None


def _sdk():
    global _cliente
    if _cliente is None:
        import anthropic  # instalado no GitHub Actions via requirements.txt
        _cliente = anthropic.Anthropic(api_key=os.environ["ANTHROPIC_API_KEY"], max_retries=5)
    return _cliente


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


def chamar(modelo: str, sistema: str, usuario: str, esquema: dict, max_tokens: int = 6000) -> dict:
    """Envia uma mensagem e devolve o JSON validado pelo esquema (structured outputs)."""
    limite = max_tokens
    for tentativa in range(4):
        try:
            resp = _sdk().messages.create(
                model=modelo,
                max_tokens=limite,
                system=sistema,
                messages=[{"role": "user", "content": usuario}],
                extra_body={"output_config": {"format": {"type": "json_schema", "schema": esquema}}},
            )
            USO["entrada"] += resp.usage.input_tokens
            USO["saida"] += resp.usage.output_tokens
            USO["chamadas"] += 1
            USO.setdefault("por_modelo", {}).setdefault(modelo, [0, 0])
            USO["por_modelo"][modelo][0] += resp.usage.input_tokens
            USO["por_modelo"][modelo][1] += resp.usage.output_tokens
            texto = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            try:
                return _extrair_json(texto)
            except json.JSONDecodeError:
                motivo = getattr(resp, "stop_reason", "?")
                log(f"Resposta fora do formato JSON (parada: {motivo}; {len(texto)} caracteres; início: {texto[:160]!r}); repetindo")
                if motivo == "max_tokens":
                    limite = min(limite * 2, 16000)
        except Exception as e:
            motivo = motivo_fatal(e)
            if motivo:
                raise ErroFatal(motivo) from e
            if tentativa == 3:
                raise
            log(f"Erro na API do Claude ({type(e).__name__}: {e}); repetindo")
            time.sleep(5 * (tentativa + 1))
    raise RuntimeError("Não foi possível obter JSON válido do Claude")


def custo_estimado() -> float:
    total = 0.0
    for modelo, (ent, sai) in USO.get("por_modelo", {}).items():
        p_ent, p_sai = PRECO_POR_MTOK.get(modelo, (2.0, 10.0))
        total += ent / 1e6 * p_ent + sai / 1e6 * p_sai
    return total
