# Labirinto

**O seu atalho semanal para o que foi publicado em Otorrinolaringologia.**

Site semanal que se monta sozinho: toda semana o robô busca os estudos novos de otorrino no PubMed, escolhe os mais relevantes, escreve as matérias em português médico e publica o site, feito para ser salvo na tela de início do celular e usado como app. O editor recebe a prévia por e-mail no domingo à noite e só responde se quiser mudar algo.

> **Para colocar no ar, siga o passo a passo detalhado** (documento “Labirinto: passo a passo para colocar o site no ar”). Resumo: publicar a pasta no GitHub, criar o segredo `ANTHROPIC_API_KEY`, ligar *Settings → Pages → Source: GitHub Actions* e rodar **0. Começar** na aba *Actions*.

## Como funciona toda semana

| Quando (Brasília) | O que acontece |
| --- | --- |
| Domingo, ~19h | Busca no PubMed os artigos publicados desde o fim da edição anterior (de 7 a 21 dias) em 33 revistas da especialidade e, nas revistas gerais (NEJM, Lancet, JAMA, BMJ e outras), os que tratam de otorrino. Exclui retratações, cartas, editoriais e relatos de caso. |
| | Cada artigo recebe duas notas independentes de 0 a 100 (editor clínico e metodologista). Entram os melhores, até 26 estudos e no máximo 4 por área. |
| | Cada matéria é escrita só com o resumo do artigo. Um validador confere se **todo número aparece no resumo** e se não há termo proibido do glossário; se falhar, a matéria é reescrita (até 3 vezes) ou descartada. Depois, um revisor padroniza a terminologia médica. |
| | Checagens externas: DOI e avisos de retratação no Crossref, registro do ensaio no ClinicalTrials.gov e, se houver chave, contexto do OpenEvidence. |
| | O tempo de leitura é medido: o resumo precisa caber em 2 minutos e a versão completa em 10; se passar, sai o estudo de menor nota. |
| | A prévia chega ao editor **por e-mail** (é uma *issue* do GitHub), com os estudos numerados. |
| Até segunda cedo | O editor pode responder o e-mail com `SEGURAR`, `REMOVER 4`, `MANTER 4` ou `PUBLICAR`. O robô confirma em 1 ou 2 minutos. |
| Segunda, ~06h30 | Se a edição não estiver segurada, ela é publicada no site. |

## Robôs (aba Actions)

| Robô | Quando roda | O que faz |
| --- | --- | --- |
| **0. Começar** | Quando você manda | Confere chave, crédito, PubMed e GitHub Pages; mostra o que falta em português e publica o site |
| **1. Preparar edição** | Domingo, 19h17 (nova tentativa às 22h47 se a primeira falhar) | Monta a edição e manda a prévia por e-mail |
| **2. Publicar edição** | Segunda, 6h23 (nova tentativa às 9h53), e a cada resposta sua ao e-mail da prévia | Lê seus comandos e publica (ou segura); às 9h53 também atualiza o site |
| **3. Atualizar o site** | Quando algo muda em `data/`, `config/` ou `site/`, e depois de cada publicação | Gera o site, envia para o ramo `gh-pages` e confere no endereço público que a versão nova está no ar |
| **Saúde do site** | Toda quarta, 9h37 | Confere site no ar e atualizado, certificado HTTPS, vencimento do domínio, crédito da API, robôs ativos (religa os que o GitHub desativar), avisos de descontinuação do GitHub e agenda. Só escreve se algo precisar de atenção |
| **Atualizar agenda** | Todo dia 5, 10h07 | Lê os sites oficiais dos eventos (`config/agenda_fontes.json`) e acrescenta as próximas edições, conferindo que as datas estão escritas na página |
| **Ensaio do domingo** | Quando você manda | Faz tudo o que o robô de domingo faz e manda uma prévia de TESTE, sem publicar nem guardar nada |
| **Conferir edição** | Quando você manda | Refaz a busca do período de uma edição, dá nota a todos os artigos e mostra o que ficou de fora |
| **Reforçar edição** | Quando você manda | Tira estudos de uma edição e escreve matérias para outros, pelo PMID |
| **Testes** | A cada mudança | Confere o código |

**Se algo der errado, você recebe um e-mail** com o título “⚠️ Labirinto: …”, dizendo o motivo em português (por exemplo, falta de crédito na API do Claude ou o PubMed fora do ar) e o que fazer. O aviso fecha sozinho quando a próxima edição sai. Sem esse e-mail, está tudo funcionando.

## Contas e custos

| Conta | Para quê | Custo |
| --- | --- | --- |
| GitHub | Guardar o código, rodar os robôs e hospedar o site (GitHub Pages) | Gratuito com repositório público |
| Claude API (platform.claude.com) | Triagem, redação e revisão das matérias | Cerca de US$ 1 a 2 por edição (o valor aparece em cada prévia) |
| Domínio (Porkbun) | labirinto-orl.org, com renovação automática e dados do dono ocultos | Cerca de US$ 11 por ano |
| OpenEvidence API (opcional) | Bloco “No contexto da evidência” | Sob consulta; acesso limitado |

> O repositório pode ser público: as chaves ficam guardadas como *secrets* do GitHub e nunca aparecem no código.

## Opcionais

- **Domínio.** Na Porkbun, o registro **ALIAS** da raiz e o **CNAME** `www` apontam para `labirinto-orl.github.io`; o **TXT** `google-site-verification` confirma o domínio no Google Search Console. Em *Settings → Pages*: *Source* = **Deploy from a branch**, ramo **gh-pages**, pasta **/ (root)**; *Custom domain* = `labirinto-orl.org`; *Enforce HTTPS* marcado.
- **Alarme externo.** Para ser avisado mesmo se o GitHub inteiro parar, crie um verificador gratuito (por exemplo, em healthchecks.io, com período de 7 dias e tolerância de 1 dia) e guarde o endereço dele na variável `SINAL_SEMANAL` (*Secrets and variables → Actions → Variables*). O robô de publicação manda um sinal a cada edição publicada.
- **E-mail para o PubMed.** Em *Secrets and variables → Actions → Variables*, a variável `NCBI_EMAIL` com seu e-mail (o NCBI pede). Opcional: segredo `NCBI_API_KEY`.
- **OpenEvidence.** Quando tiver acesso, crie o segredo `OPENEVIDENCE_API_KEY`.

## Corrigir depois de publicado

Edite o arquivo da edição em `data/edicoes/` pelo próprio site do GitHub (ícone de lápis) e salve com *Commit changes*. O site se atualiza sozinho em poucos minutos.

## O que dá para ajustar sem programar

| Arquivo | O que controla |
| --- | --- |
| `config/site.json` | Nome, lema, editor, horário de envio, número de estudos, nota mínima, janela de busca, limites de leitura (2 e 10 min) e modelos do Claude |
| `config/areas.json` | As 9 áreas e a descrição usada para classificar os artigos |
| `config/fontes.json` | Revistas acompanhadas, termos de busca e tipos de publicação excluídos |
| `config/siglas.json` | Siglas e números explicados ao tocar (IAH, OR, IC 95%…) e a página Glossário |
| `config/glossario.json` | Padrão de terminologia médica: regras de estilo, termos preferidos e termos proibidos (o validador barra esses) |
| `data/agenda.json` | Congressos e datas da agenda (eventos passados somem sozinhos) |

## O app no celular

O site é um PWA: no iPhone, Safari → Compartilhar → **Adicionar à Tela de Início**; no Android, Chrome → **Instalar app**. Ele abre em tela cheia, com barra de abas (Edição, Buscar, Salvos, Agenda, Mais), guarda as matérias salvas no aparelho e funciona sem internet para o que já foi aberto.

## Comandos locais (opcional)

```bash
python3 -m unittest discover -s tests -t .   # testes (sem internet e sem chave)
python3 site/build.py                        # gera o site em public/
python3 -m http.server -d public 8000        # abre em http://localhost:8000
python3 -m pipeline.checar                   # confere as edições
```

## Estrutura

```
config/            configurações editáveis (site, áreas, revistas, glossário)
data/edicoes/      uma edição por semana, em JSON (o conteúdo do site)
data/agenda.json   congressos e datas
pipeline/          busca no PubMed, triagem, redação, revisão, validação, conferência
site/              gerador do site estático, CSS, JavaScript, service worker e ícones
tests/             testes automáticos
.github/workflows/ robôs: começar, preparar, publicar, atualizar o site, saúde, agenda, ensaio, testes
```

## Feito para durar

- **Sem bibliotecas externas.** Tudo roda com o Python que já vem no servidor do GitHub; não há nada para instalar, desatualizar ou sumir.
- **Publicação só com git.** O site vai para o ramo `gh-pages`, que o GitHub Pages publica desde sempre; não depende das ações de publicação que o GitHub troca de versão de tempos em tempos. Depois de enviar, o robô confere no endereço público que a versão nova entrou no ar.
- **Modelos do Claude aposentados.** Quando a Anthropic aposenta um modelo, o robô passa sozinho para o mais novo da mesma linha (haiku → haiku, sonnet → sonnet) e avisa na prévia.
- **Mudanças na API.** Se a saída estruturada deixar de existir, o robô pede o JSON pelo texto e confere o formato do mesmo jeito; limites menores de resposta são ajustados sozinhos.
- **Falhas passageiras.** PubMed e API têm novas tentativas com espera crescente; domingo e segunda têm uma segunda execução; um estudo com problema não derruba a edição.
- **Silêncio do GitHub.** O GitHub desliga robôs após 60 dias sem atividade: as edições semanais já contam como atividade, a segunda-feira faz um registro se passar 40 dias sem publicação e o robô de saúde religa o que estiver desligado.
- **Avisos com antecedência.** O robô de saúde lê os avisos de descontinuação do GitHub, o vencimento do domínio e do certificado e o crédito da API, e só escreve quando algo precisa de atenção.
- **Agenda viva.** Todo mês, as próximas edições dos congressos entram sozinhas, conferidas no site oficial.
- **Cópia fora do GitHub.** A cada publicação, o Internet Archive guarda uma cópia do site.

As matérias resumem estudos publicados e não substituem a leitura do artigo original nem a avaliação de cada paciente.
