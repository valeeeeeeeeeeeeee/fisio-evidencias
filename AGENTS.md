# Fisio Evidências: Joelho

Pipeline multiagente que busca papers em inglês de fisioterapia ortopédica do **joelho**,
extrai os exercícios com resultado satisfatório, verifica a confiabilidade de cada estudo
e monta uma planilha de treinamento no Google Sheets.

**Idioma:** as fontes são em inglês; tudo o que for escrito para o usuário (resumos,
planilha, mensagens) é em **português do Brasil**. Os trechos citados ficam no original, em inglês.

## Aviso clínico

A planilha é material de apoio para fisioterapeuta habilitado. Não é prescrição
para paciente sem avaliação. Toda saída final deve carregar esse aviso.

## Fluxo e status de cada paper (`data/papers.jsonl`)

```
encontrado ─(buscador: triagem)→ triado | excluido_triagem
triado ─(revisor)→ extraido | excluido_revisao
extraido ─(verificador)→ verificado_ok | verificado_ressalvas | reprovado
verificado_* ─(orquestrador)→ sem_recomendacao   (nenhum exercício atende o critério)
verificado_* ─(resumidor)→ resumido
resumido ─(você, via /aprovar)→ aprovado_humano | rejeitado_humano
aprovado_humano ─(gerar_planilha)→ na_planilha
```

Nunca edite `data/papers.jsonl` à mão: use `python3 scripts/estado.py`.

## Comandos

| Comando | O que faz |
|---|---|
| `/pipeline [condição] [--max N]` | Busca → triagem → extração → verificação → resumo. Para antes da planilha. |
| `/aprovar` | Mostra os papers resumidos, você aprova/rejeita, gera a planilha e envia ao Google Sheets. |
| `/registrar-erro <descrição>` | Analisa um erro de agente, propõe a correção e cria um caso de teste. |
| `/testar` | Roda os casos de regressão de `testes/casos/`. |

## Regras para todos os agentes

1. **Não invente dados.** Se o paper não informa (ex.: carga do exercício), registre `null`
   e diga "não informado". Nunca deduza dosagem.
2. **Todo dado extraído leva um `trecho` literal** do texto-fonte. `scripts/checar_citacoes.py`
   confere isso por código; extração com trecho inexistente é reprovada.
3. **Script antes de julgamento:** o que pode ser checado por código (DOI, retratação,
   formato, citações) é checado pelos scripts de `scripts/`, não "de cabeça".
4. **Os agentes trocam dados por arquivos** (`data/…`), nunca só pela conversa.
5. Critérios de inclusão, de satisfação e de verificação ficam em `config/criterios.yaml`.
   **Nenhum agente afrouxa esses critérios** nem as regras do verificador sem aprovação explícita do usuário.

## Skills por tarefa e melhoria contínua

Cada tarefa tem uma skill em `.claude/skills/` (`extrair-dosagem`, `classificar-satisfacao`,
`avaliar-qualidade`, `checar-integridade`). Quando um agente erra:

1. o erro é registrado com `/registrar-erro`;
2. a correção vai para o lugar mais forte possível: **script** > **validação automática** >
   **armadilha na skill da tarefa** (nunca uma skill nova por erro);
3. o erro vira um **caso de teste** em `testes/casos/`;
4. `/testar` roda todos os casos; só então a mudança é commitada, **com aprovação do usuário**.

Escreva a lição de forma geral ("dosagem por membro"), não presa a um paper.

## Persistência

As sessões na nuvem são temporárias. Ao fim de `/pipeline` e `/aprovar`, faça commit e push de
`data/` (exceto `data/textos/`, que fica fora do git por direitos autorais e é baixado de novo quando preciso).

## Scripts (Python 3, `pip install -r requirements.txt`)

`pubmed_search.py` · `obter_texto.py` · `checar_integridade.py` · `checar_citacoes.py` ·
`validar.py` · `estado.py` · `gerar_planilha.py` · `comparar_caso.py`. Testes: `python3 -m pytest tests`.
