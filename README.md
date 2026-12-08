# Fisio Evidências: Joelho

Sistema multiagente no Claude Code que pesquisa papers em inglês de fisioterapia ortopédica do joelho,
extrai os exercícios com resultado satisfatório, verifica a confiabilidade dos estudos e monta uma
planilha de treinamento no Google Sheets.

```
/pipeline → buscador (Haiku) → revisor (Sonnet) → verificador (Opus) → resumidor (Sonnet)
/aprovar  → você aprova pelo celular → gerar_planilha.py → Google Sheets
```

- Regras do projeto e fluxo de status: [`AGENTS.md`](AGENTS.md)
- Critérios (escopo, satisfação, MCID, verificação): [`config/criterios.yaml`](config/criterios.yaml)
- Agentes: `.claude/agents/` · Skills por tarefa: `.claude/skills/` · Comandos: `.claude/commands/`
- Casos de regressão dos agentes: [`testes/casos/`](testes/casos/README.md)

## Uso
| Onde | Como |
|---|---|
| Computador | `claude` na pasta do repositório, ou claude.ai/code |
| Celular | app Claude → Code → sessão neste repositório |

Comandos: `/pipeline`, `/aprovar`, `/registrar-erro <descrição>`, `/testar`.

### No seu computador (Windows, Mac ou Linux)
```bash
git clone https://github.com/valeeeeeeeeeeeeee/fisio-evidencias.git
cd fisio-evidencias
python -m pip install -r requirements.txt
python -m pytest -q tests
claude
```
Antes de cada uso: `git pull` (traz o que foi feito pela nuvem/celular).

**Painel ao vivo:** divida o terminal (Windows Terminal: Alt+Shift+D · tmux: Ctrl+B depois %) e rode
`python scripts/painel.py` num lado e `claude` no outro. O painel mostra o que cada agente está fazendo,
quantos papers há em cada etapa e o que aguarda sua aprovação. Não gasta tokens.

## Rede necessária (ambiente na nuvem)
`eutils.ncbi.nlm.nih.gov`, `www.ebi.ac.uk`, `api.crossref.org`, `clinicaltrials.gov`.
Opcional: variável `NCBI_API_KEY` (sobe o limite do PubMed de 3 para 10 req/s).

> Material de apoio para fisioterapeuta habilitado. Não substitui avaliação clínica.
