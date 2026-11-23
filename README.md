# Labirinto

**O seu atalho semanal para o que foi publicado em Otorrinolaringologia.**

Site e newsletter semanais que se montam sozinhos: toda semana o sistema busca os estudos novos de otorrino no PubMed, escolhe os mais relevantes, escreve as matérias em português médico, publica o site e agenda a newsletter. O editor recebe uma prévia no domingo à noite e só precisa agir se quiser corrigir ou segurar algo.

## Como funciona toda semana

| Quando (Brasília) | O que acontece |
| --- | --- |
| Domingo, ~19h | Busca no PubMed os artigos dos últimos 7 dias em 33 revistas da especialidade e, nas revistas gerais (NEJM, Lancet, JAMA, BMJ e outras), os que tratam de otorrino. Exclui retratações, cartas, editoriais e relatos de caso. |
| | Cada artigo recebe duas notas independentes de 0 a 100 (editor clínico e metodologista). Entram os melhores, até 26 estudos e no máximo 4 por área. |
| | Cada matéria é escrita só com o resumo do artigo. Um validador confere se **todo número aparece no resumo** e se não há termo proibido do glossário; se falhar, a matéria é reescrita (até 3 vezes) ou descartada. Depois, um revisor padroniza a terminologia médica. |
| | Checagens externas: DOI e avisos de retratação no Crossref, registro do ensaio no ClinicalTrials.gov e, se houver chave, contexto do OpenEvidence. |
| | O tempo de leitura é medido: o resumo precisa caber em 2 minutos e a versão completa em 10; se passar, sai o estudo de menor nota. |
| | Abre um *pull request* no GitHub com a prévia da edição. Você recebe um e-mail do GitHub. |
| Segunda, ~06h20 | Se você não marcou a edição com `segurar`, ela é publicada no site. |
| Segunda, 07h00 | A newsletter sai pelo Buttondown. |

## O que você precisa (uma vez)

| Conta | Para quê | Custo |
| --- | --- | --- |
| GitHub | Guardar o código, rodar a automação e hospedar o site (GitHub Pages) | Gratuito com repositório público |
| Claude API (platform.claude.com) | Triagem, redação e revisão das matérias | Cerca de US$ 1 a 2 por edição (o valor real aparece em cada prévia) |
| Buttondown | Lista de assinantes e envio da newsletter | Tem plano gratuito para começar |
| Domínio (registro.br) | Endereço próprio, por exemplo labirinto.com.br | Cerca de R$ 40 por ano |
| OpenEvidence API (opcional) | Bloco “No contexto da evidência” | Sob consulta; acesso limitado, pedido em openevidence.com/product/api |
| NCBI (opcional) | Chave do PubMed para buscas mais rápidas | Gratuito |

> O repositório pode ser público: as chaves ficam guardadas como *secrets* do GitHub e nunca aparecem no código. O GitHub Pages em repositório privado exige plano pago.

## Instalação, passo a passo

1. **Crie o repositório.** No GitHub, crie um repositório chamado `labirinto` e envie todos os arquivos desta pasta (inclusive a pasta oculta `.github`). O jeito mais simples é o GitHub Desktop: *File → Add local repository*, escolher a pasta e *Publish repository*.
2. **Chave da API do Claude.** Em platform.claude.com, crie uma chave (*API keys*) e coloque créditos. No GitHub: *Settings → Secrets and variables → Actions → New repository secret*, nome `ANTHROPIC_API_KEY`.
3. **Buttondown.** Crie a conta, escolha o nome de usuário (ex.: `labirinto`) e copie a chave da API em *Settings → API*. Crie o secret `BUTTONDOWN_API_KEY`. Se o usuário não for `labirinto`, ajuste `buttondown_usuario` em `config/site.json`.
4. **E-mail para o PubMed.** Em *Secrets and variables → Actions → Variables*, crie a variável `NCBI_EMAIL` com seu e-mail (pedido do NCBI para identificar quem usa a API). Opcional: secret `NCBI_API_KEY`.
5. **Permissões da automação.** *Settings → Actions → General → Workflow permissions*: marque **Read and write permissions** e **Allow GitHub Actions to create and approve pull requests**.
6. **Site.** *Settings → Pages → Build and deployment → Source:* **GitHub Actions**. Depois, em *Actions*, rode **3. Atualizar o site** (*Run workflow*). O site fica em `https://SEU-USUARIO.github.io/labirinto/`.
7. **Domínio próprio.** No registro.br, na zona DNS do domínio, crie quatro registros **A** para `185.199.108.153`, `185.199.109.153`, `185.199.110.153` e `185.199.111.153`, e um **CNAME** `www` apontando para `SEU-USUARIO.github.io`. Em *Settings → Pages → Custom domain*, informe o domínio e marque *Enforce HTTPS*. Confira se `url` e `dominio_proprio` em `config/site.json` estão iguais ao domínio.
8. **Primeira edição automática.** Em *Actions → 1. Preparar edição (domingo) → Run workflow*. Em cerca de 20 a 40 minutos aparece o *pull request* com a prévia. Para publicar na hora, rode **2. Publicar edição (segunda)**.
9. **OpenEvidence (quando tiver acesso).** Crie o secret `OPENEVIDENCE_API_KEY`. A partir da edição seguinte, os 10 estudos mais bem avaliados ganham o bloco “No contexto da evidência”.

## Como revisar, corrigir ou segurar uma edição

- A prévia chega por e-mail como *pull request*. Ela mostra o essencial, uma linha por estudo, os estudos recusados pelo validador e o custo da semana.
- **Segurar:** adicione a etiqueta `segurar` ao *pull request* (ou feche-o). Na segunda, nada é publicado.
- **Corrigir um texto:** no *pull request*, aba *Files changed*, abra o arquivo da edição (`data/edicoes/AAAA-Wnn.json`), clique no lápis, edite e salve (*Commit changes*). Os testes rodam de novo para conferir.
- **Corrigir depois de publicado:** edite o arquivo em `data/edicoes/` direto na branch `main`; o site se atualiza sozinho em poucos minutos.

## O que dá para ajustar sem programar

| Arquivo | O que controla |
| --- | --- |
| `config/site.json` | Nome, lema, editor, domínio, horário de envio, número de estudos, nota mínima, limites de leitura (2 e 10 min) e modelos do Claude |
| `config/areas.json` | As 9 áreas e a descrição usada para classificar os artigos |
| `config/fontes.json` | Revistas acompanhadas, termos de busca e tipos de publicação excluídos |
| `config/glossario.json` | Padrão de terminologia médica: regras de estilo, termos preferidos e termos proibidos (o validador barra esses) |
| `data/agenda.json` | Congressos exibidos na agenda (eventos passados somem sozinhos) |

## O app no celular

O site é um PWA: no iPhone, Safari → Compartilhar → **Adicionar à Tela de Início**; no Android, Chrome → **Instalar app**. Ele abre em tela cheia, com barra de abas (Edição, Buscar, Salvos, Agenda, Mais), guarda as matérias salvas no aparelho e funciona sem internet para o que já foi aberto.

## Comandos locais (opcional)

```bash
python -m unittest discover -s tests -t .   # testes (sem internet e sem chave)
python site/build.py                        # gera o site em public/
python -m http.server -d public 8000        # abre em http://localhost:8000
python -m pipeline.newsletter --previa      # mostra o e-mail da última edição
python -m pipeline.checar                   # confere as edições
```

## Estrutura

```
config/            configurações editáveis (site, áreas, revistas, glossário)
data/edicoes/      uma edição por semana, em JSON (o conteúdo do site)
data/agenda.json   congressos
pipeline/          busca no PubMed, triagem, redação, revisão, validação, newsletter
site/              gerador do site estático, CSS, JavaScript, service worker e ícones
tests/             testes automáticos
.github/workflows/ agendamento semanal (preparar, publicar, atualizar o site, testes)
```

As matérias resumem estudos publicados e não substituem a leitura do artigo original nem a avaliação de cada paciente.
