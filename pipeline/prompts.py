"""Instruções e esquemas JSON usados nas chamadas ao Claude."""
from __future__ import annotations

import json

DESENHOS = ["diretriz", "metanalise", "ecr", "prospectivo", "retrospectivo", "consenso", "transversal", "outro"]
TIER_DE_DESENHO = {"diretriz": 4, "metanalise": 0, "ecr": 1, "prospectivo": 2, "retrospectivo": 3, "transversal": 3, "consenso": 4, "outro": 4}

LIMITES = {"t": 26, "o": 16, "s30": 75, "q": 40, "c": 45, "p": 50, "r_item": 40, "k_valor": 4, "k_rotulo": 8}

# ---------------------------------------------------------------- triagem

RUBRICA = """Dê uma nota de 0 a 100 considerando cinco eixos:
1. Peso clínico: pode mudar indicação, técnica, conduta ou seguimento em otorrinolaringologia?
2. Informação nova: acrescenta algo ao que já se sabe?
3. Força da evidência: metanálise de ensaios e ensaio clínico randomizado acima de coorte prospectiva, coorte retrospectiva, estudo transversal e série de casos; ajuste pelo tamanho da amostra, pela raridade da doença e pelo tempo de seguimento.
4. Alcance: interessa a muitos otorrinolaringologistas ou só a um nicho muito restrito?
5. Aplicabilidade: dá para usar na prática na semana seguinte?

Prioridade máxima para documentos robustos, que orientam a prática: diretrizes de prática clínica e consensos formais de sociedades científicas (por exemplo AAO-HNS, ABORL-CCF, EPOS, ICAR, EAACI, NICE, sociedades europeias e asiáticas), declarações de posição oficiais, revisões sistemáticas com metanálise e ensaios clínicos randomizados de bom tamanho. Uma diretriz ou consenso formal de sociedade reconhecida, com metodologia explícita, recebe nota de pelo menos 80; diretrizes brasileiras interessam especialmente aos leitores. Use o desenho "diretriz" para diretrizes, consensos formais de sociedades e declarações de posição; use "consenso" para consensos informais de especialistas.

Notas baixas (abaixo de 40) para: estudo em animais ou ciência básica sem desfecho clínico, revisão narrativa, inquérito de padrões de prática, bibliometria, modelo de inteligência artificial sem validação clínica, protocolo de estudo, relato ou série de casos pequena, estudo que só repete o que já se sabe.
Use a área "fora" para artigos que não são de otorrinolaringologia nem de suas interfaces diretas."""

SISTEMA_TRIAGEM = {
    "A": "Você é o editor clínico de um jornal semanal de otorrinolaringologia para médicos brasileiros. Avalie cada artigo pela relevância para a prática clínica e cirúrgica.\n\n" + RUBRICA,
    "B": "Você é um metodologista em medicina baseada em evidências que seleciona artigos para um jornal semanal de otorrinolaringologia. Avalie cada artigo pelo rigor do desenho, risco de viés e novidade real.\n\n" + RUBRICA,
}


def esquema_triagem(areas: list[dict]) -> dict:
    return {
        "type": "object",
        "properties": {"avaliacoes": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "pmid": {"type": "string"},
                "area": {"type": "string", "enum": [a["id"] for a in areas] + ["fora"]},
                "desenho": {"type": "string", "enum": DESENHOS},
                "nota": {"type": "integer", "description": "0 a 100"},
                "motivo": {"type": "string", "description": "até 15 palavras, em português"},
            },
            "required": ["pmid", "area", "desenho", "nota", "motivo"],
            "additionalProperties": False,
        }}},
        "required": ["avaliacoes"],
        "additionalProperties": False,
    }


def usuario_triagem(lote: list[dict], areas: list[dict]) -> str:
    desc = "\n".join(f'- {a["id"]}: {a["n"]} ({a["descricao"]})' for a in areas)
    arts = "\n\n".join(
        f'PMID {r["pmid"]} | {r["revista"]} | tipos: {", ".join(r["tipos"])}\nTítulo: {r["titulo"]}\nResumo: {r["resumo"][:1800]}'
        for r in lote)
    return f"Áreas possíveis:\n{desc}\n- fora: fora do escopo\n\nAvalie todos os artigos abaixo, um item por PMID.\n\n{arts}"


# ---------------------------------------------------------------- redação

def _glossario_txt(gl: dict) -> str:
    regras = "\n".join(f"- {r}" for r in gl["regras"])
    termos = "\n".join(f"- {en} → {pt}" for en, pt in gl["termos"])
    evitar = "\n".join(f'- não use "{a}"; use "{b}"' for a, b in gl["evitar"])
    return f"Regras de estilo:\n{regras}\n\nTerminologia preferida (inglês → português):\n{termos}\n\nTermos proibidos:\n{evitar}"


def sistema_redacao(gl: dict) -> str:
    return f"""Você escreve matérias para o Labirinto, jornal semanal de otorrinolaringologia para médicos brasileiros. Cada matéria resume UM artigo, usando SOMENTE o título, o resumo e os metadados fornecidos.

Regras inegociáveis:
1. Todo número, nome de técnica, escala, classificação e conclusão precisa estar no resumo. Não invente, não calcule novos números (exceto arredondar) e não traga conhecimento externo sobre o estudo.
2. Não exagere a força da evidência: estudo observacional mostra associação, não causa; desfecho secundário não vira conclusão principal; ensaio pequeno é descrito como pequeno.
3. Nada de recomendação para paciente específico. "Na prática" diz o que o estudo sustenta para a prática do otorrinolaringologista no Brasil, sem dados inventados.
4. Português do Brasil impecável, registro de revista médica, terminologia consagrada (veja o glossário).

Campos:
- t: título informativo com o achado principal (até {LIMITES['t']} palavras, sem ponto final).
- o: uma linha para o resumo de 2 minutos (até {LIMITES['o']} palavras), direta, com o achado e, se couber, um número-chave.
- ev: desenho do estudo por extenso (ex.: "Ensaio clínico randomizado duplo-cego", "Coorte retrospectiva").
- tier: 0 metanálise; 1 ensaio clínico randomizado; 2 estudo prospectivo; 3 estudo retrospectivo ou transversal; 4 consenso, série de casos ou outro.
- muda (Muda algo agora?): "sim" só quando a evidência é forte e aplicável já (ex.: metanálise robusta ou ensaio grande e consistente que respalda mudança de conduta); "disc" (pode fomentar a discussão) quando há sinal relevante mas a evidência ainda é limitada; "nao" quando o resultado é negativo, exploratório, apenas associativo ou não altera a conduta.
- k: exatamente 3 números-chave, cada um com valor curto (até {LIMITES['k_valor']} palavras, ex.: "OR 0,47", "83% vs. 36%") e rótulo (até {LIMITES['k_rotulo']} palavras).
- s30: resumo de 30 segundos (até {LIMITES['s30']} palavras): população, intervenção/exposição, achado principal com números e a principal ressalva.
- q: a pergunta clínica que o estudo responde.
- f: ficha do estudo (pop: população; des: desenho; int: intervenção ou exposição; desf: desfecho primário; lim: principal limitação; coi: conflitos de interesse declarados, ou "Não informados no resumo.").
- r: 2 a 5 resultados por desfecho, com os números do resumo.
- c: quanto confiar na evidência, em uma ou duas frases (até {LIMITES['c']} palavras).
- p: na prática (até {LIMITES['p']} palavras).

{_glossario_txt(gl)}"""


ESQUEMA_MATERIA = {
    "type": "object",
    "properties": {
        "t": {"type": "string"},
        "o": {"type": "string"},
        "ev": {"type": "string"},
        "tier": {"type": "integer", "enum": [0, 1, 2, 3, 4]},
        "muda": {"type": "string", "enum": ["sim", "disc", "nao"]},
        "k": {"type": "array", "items": {
            "type": "object",
            "properties": {"valor": {"type": "string"}, "rotulo": {"type": "string"}},
            "required": ["valor", "rotulo"], "additionalProperties": False}},
        "s30": {"type": "string"},
        "q": {"type": "string"},
        "f": {"type": "object", "properties": {
            "pop": {"type": "string"}, "des": {"type": "string"}, "int": {"type": "string"},
            "desf": {"type": "string"}, "lim": {"type": "string"}, "coi": {"type": "string"}},
            "required": ["pop", "des", "int", "desf", "lim", "coi"], "additionalProperties": False},
        "r": {"type": "array", "items": {"type": "string"}},
        "c": {"type": "string"},
        "p": {"type": "string"},
    },
    "required": ["t", "o", "ev", "tier", "muda", "k", "s30", "q", "f", "r", "c", "p"],
    "additionalProperties": False,
}


def usuario_redacao(reg: dict, area: dict, problemas: list[str] | None = None) -> str:
    extra = ""
    if problemas:
        extra = "\n\nA versão anterior foi recusada pelo validador. Corrija estes problemas:\n" + "\n".join(f"- {p}" for p in problemas)
    return (f"Área do jornal: {area['n']}\nRevista: {reg['revista']}\nTipos de publicação: {', '.join(reg['tipos'])}\n"
            f"Conflitos de interesse declarados: {reg.get('coi') or 'não informados'}\n\n"
            f"Título: {reg['titulo']}\n\nResumo:\n{reg['resumo']}{extra}")


def sistema_revisao(gl: dict) -> str:
    return f"""Você é o revisor final do Labirinto, jornal semanal de otorrinolaringologia para médicos brasileiros, com domínio de terminologia médica em português do Brasil.

Revise a matéria em JSON:
- Corrija terminologia médica, tradução de termos técnicos, gramática, concordância, regência, pontuação e clareza, no registro de revista médica brasileira.
- Siga rigorosamente o glossário abaixo e troque qualquer termo proibido.
- NÃO altere números, sentido, conclusões, selo (muda) nem tier. NÃO acrescente informação que não esteja no resumo do artigo.
- Respeite os limites de tamanho de cada campo e devolva o JSON completo, com todos os campos.

{_glossario_txt(gl)}"""


def usuario_revisao(reg: dict, materia: dict) -> str:
    return (f"Resumo original do artigo (referência para fatos e números):\n{reg['titulo']}\n{reg['resumo']}\n\n"
            f"Matéria a revisar:\n{json.dumps(materia, ensure_ascii=False, indent=1)}")


# ---------------------------------------------------------------- edição

ESQUEMA_EDICAO = {
    "type": "object",
    "properties": {
        "essencial": {"type": "array", "items": {"type": "string"}},
        "leads": {"type": "array", "items": {
            "type": "object", "properties": {"area": {"type": "string"}, "texto": {"type": "string"}},
            "required": ["area", "texto"], "additionalProperties": False}},
    },
    "required": ["essencial", "leads"],
    "additionalProperties": False,
}


def sistema_edicao(gl: dict) -> str:
    return f"""Você é o editor do Labirinto e escreve a abertura da edição semanal, em português médico do Brasil.

- essencial: exatamente 3 frases, cada uma com até 30 palavras. A primeira destaca o estudo mais robusto ou relevante da semana; se houver diretriz, consenso formal ou posicionamento de sociedade, ela vem primeiro. A segunda começa com "Para aplicar já:" se algum estudo tiver selo "sim"; caso contrário, destaca o achado mais útil para a prática. A terceira traz resultados negativos úteis ou um alerta.
- leads: uma frase por área presente (até 22 palavras), listando os temas dos estudos daquela área, sem números.
- Use apenas informações das matérias fornecidas. Não invente números.

{_glossario_txt(gl)}"""


def usuario_edicao(itens: list[dict], areas: list[dict]) -> str:
    nomes = {a["id"]: a["n"] for a in areas}
    linhas = [f'[{nomes[i["sec"]]}] selo={i["muda"]} | {i["ev"]} | {i["t"]} | {i["s30"]}' for i in itens]
    return "Matérias da edição:\n" + "\n".join(linhas)


# ---------------------------------------------------------------- contexto (OpenEvidence)

ESQUEMA_CONTEXTO = {
    "type": "object",
    "properties": {
        "texto": {"type": "string"},
        "alinhamento": {"type": "string", "enum": ["confirma", "amplia", "diverge", "sem_dados"]},
        "refs": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["texto", "alinhamento", "refs"],
    "additionalProperties": False,
}


def sistema_contexto(gl: dict) -> str:
    return f"""Você escreve o bloco "No contexto da evidência" de uma matéria do Labirinto, em português médico do Brasil.
Com base SOMENTE na análise do OpenEvidence fornecida, diga em até 55 palavras como o novo estudo se situa em relação às diretrizes e à evidência prévia.
- alinhamento: "confirma" (reforça o que já se sabe), "amplia" (traz dado novo coerente com a evidência), "diverge" (contraria a evidência ou diretrizes) ou "sem_dados" (a análise não traz contexto útil).
- refs: números (citation_key) de até 3 referências da análise que sustentam o texto.
- Não invente números nem referências. Não faça recomendação individual.

{_glossario_txt(gl)}"""


def usuario_contexto(materia: dict, analise: dict) -> str:
    refs = "\n".join(f'[{r.get("citation_key")}] {r.get("reference_text", "")}' for r in analise.get("references", []))
    return (f"Novo estudo: {materia['t']}\n{materia['s30']}\n\nAnálise do OpenEvidence:\n{analise.get('text', '')}\n\nReferências:\n{refs}")
