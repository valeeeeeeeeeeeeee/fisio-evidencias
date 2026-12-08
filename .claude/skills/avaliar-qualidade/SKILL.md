---
name: avaliar-qualidade
description: Como avaliar a qualidade metodológica (escala PEDro para ECR, AMSTAR 2 para revisões sistemáticas) e a certeza da evidência no estilo GRADE. Usada pelo agente verificador.
---
# Avaliar qualidade metodológica

Avalie pelo **texto-fonte** (`data/textos/<PMID>.txt`), nunca pela extração. Item não relatado = `nao_informado`,
que **não pontua** e conta como não atendido. Para cada item: número no início do nome ("7. ..."), justificativa curta
e o trecho literal.

`scripts/validar.py` recusa a avaliação que fuja das regras abaixo; a função `classificar_qualidade(q)` faz o cálculo.

## Regras comuns
- **Instrumento pelo tipo de publicação** (`tipos_publicacao` em `data/papers.jsonl`): "Randomized Controlled Trial" →
  `PEDro`; "Systematic Review", "Meta-Analysis" ou "Network Meta-Analysis" → `AMSTAR2` (se tiver os dois, AMSTAR 2).
  `outro` não existe.
- **Avaliação completa:** PEDro com exatamente os itens 1 a 11; AMSTAR 2 com exatamente os itens 1 a 16. Um de cada,
  sem lacuna nem repetição.
- **Trecho obrigatório** em todo item `sim` ou `parcial`: cópia literal do texto-fonte, em inglês. Depois de gravar a
  verificação, rode `python3 scripts/checar_citacoes.py <PMID> --verificacao`. Trecho não encontrado → veredito
  `reprovado` com o motivo "avaliação de qualidade com trecho inexistente: refazer".
- **Classificação é calculada**, nunca escolhida: escreva a que sai dos itens.

## ECR: escala PEDro (0-10)
Valores permitidos: **só** `sim`, `nao` e `nao_informado` (o PEDro não tem "parcial" nem "não se aplica").
O item 1 não entra na nota. `nota` = número de itens 2 a 11 com `sim` (obrigatória).

| # | Item (resumo) |
|---|---|
| 1 | Critérios de elegibilidade especificados (não pontua) |
| 2 | Alocação aleatória |
| 3 | Alocação sigilosa (concealed allocation) |
| 4 | Grupos semelhantes no início quanto aos principais prognósticos |
| 5 | Participantes cegos |
| 6 | Terapeutas cegos |
| 7 | Avaliadores cegos para pelo menos um desfecho-chave |
| 8 | Desfecho-chave medido em > 85% dos alocados |
| 9 | Análise por intenção de tratar (ou todos receberam o tratamento alocado) |
| 10 | Comparação estatística entre grupos em pelo menos um desfecho-chave |
| 11 | Medidas de efeito e de variabilidade em pelo menos um desfecho-chave |

Classificação: 9-10 excelente · 6-8 boa · 4-5 regular · < 4 ruim (reprova).
Cegar participante e terapeuta em estudo de exercício é quase impossível: 8/10 já é um teto realista.

**Regra fixa, alocação quase-aleatória:** alternância, data de nascimento, número de prontuário par/ímpar, dia da
semana ou ordem de chegada → item 2 = `nao` **e** item 3 = `nao`, mesmo que a sequência tenha sido gerada por
computador ou o paper diga que ela ficou oculta.

## Revisão sistemática / meta-análise: AMSTAR 2
`nota` = null. Domínios **críticos**: (2) protocolo registrado antes da revisão · (4) busca abrangente ·
(7) lista justificada de estudos excluídos · (9) avaliação de risco de viés adequada · (11) métodos de meta-análise
adequados · (13) risco de viés considerado na interpretação · (15) viés de publicação investigado.
Os demais 9 itens são não críticos.

Valores permitidos:
- `sim`, `nao`, `nao_informado` em qualquer item;
- `parcial` **só** nos itens 2, 4, 7, 8 e 9 (os únicos com "sim parcial" no instrumento);
- `nao_aplicavel` **só** nos itens 11, 12 e 15, e só quando **não houve meta-análise** (aí os três são
  `nao_aplicavel`).

Falha crítica = domínio crítico com `nao` ou `nao_informado`. Fraqueza não crítica = item não crítico com `nao` ou
`nao_informado`. `parcial` e `nao_aplicavel` não são falha nem fraqueza.

| Classificação | Regra |
|---|---|
| criticamente_baixa | mais de uma falha crítica (reprova) |
| baixa | uma falha crítica (ressalva) |
| moderada | nenhuma falha crítica e mais de uma fraqueza não crítica |
| alta | nenhuma falha crítica e no máximo uma fraqueza não crítica |

Decisões do usuário (2026-12-08):
- **D1, item 15 com menos de 10 estudos:** houve meta-análise e não houve teste de viés de publicação (funil, Egger)
  porque havia < 10 estudos → `nao`. A justificativa dos autores pode ser correta, mas o item não foi atendido;
  não use `parcial` (não existe no 15) nem `nao_aplicavel` (houve meta-análise).
- **D2, item 7 com a lista só no material suplementar que não foi aberto:** `nao_informado` (falha crítica igual;
  registre na justificativa que a lista pode estar no suplemento).
- **D3, paper só com abstract:** continua sendo ressalva (no máximo `aprovado_com_ressalvas`), não reprova.

Se `checar_integridade.py` achou um registro PROSPERO (CRD…) no texto, o item 2 não pode ser `nao` nem
`nao_informado`: é `sim` ou `parcial`, conforme a data do registro e os desvios declarados.

## Veredito mínimo
Qualquer motivo de `ressalvas_se` impede o `aprovado`: PEDro 4-5, AMSTAR 2 baixa, extração só pelo abstract,
integridade com ressalvas (registro retrospectivo, fora do MEDLINE, conflito de interesse). `validar.py` confere.

## Certeza (estilo GRADE, para o estudo isolado)
Comece em **alta** (ECR ou revisão de ECRs) e rebaixe um nível por domínio com problema sério. Registre cada
rebaixamento em `rebaixamentos` (`dominio` + `motivo`):

| `dominio` | Quando |
|---|---|
| `risco_de_vies` | PEDro <= 5, ou AMSTAR 2 baixa/criticamente baixa, ou falha de método que afete o desfecho |
| `imprecisao` | amostra pequena (< 100 no total, como regra prática) ou IC que cruza o MCID |
| `evidencia_indireta` | população, intervenção ou desfecho diferente do uso clínico pretendido |
| `inconsistencia` | (meta-análise) heterogeneidade alta e sem explicação |
| `so_abstract` | avaliação só pelo abstract |

Teto calculado por `validar.py`: alta menos um nível por domínio presente (o mesmo domínio duas vezes conta uma) e,
além disso, no máximo **moderada** se PEDro <= 5, AMSTAR 2 baixa (ou pior) ou fonte só abstract. A `certeza` pode
ficar abaixo do teto, nunca acima. Termine em alta, moderada, baixa ou muito_baixa.

## Armadilhas conhecidas
<!-- Formato: ### lição geral / Erro / Certo / Caso de teste / Desde -->
### Item não relatado conta como não atendido, nos dois instrumentos
**Erro:** numa revisão avaliada só pelo abstract, tratar os domínios críticos do AMSTAR 2 marcados `nao_informado`
como "não avaliáveis" e classificar como "baixa", enquanto no PEDro o mesmo `nao_informado` zera o item.
Também: escrever uma nota PEDro diferente da contagem dos itens.
**Certo:** `nao_informado` = não atendido no PEDro e no AMSTAR 2. A nota PEDro é o número de itens 2-11 com `sim`.
No AMSTAR 2, domínio crítico com `nao` ou `nao_informado` é falha crítica; mais de uma falha →
`criticamente_baixa` → reprova. Não ajuste a nota nem a classificação à mão.
**Caso de teste:** `testes/casos/001-qualidade-so-abstract`
**Desde:** 2026-12-08

### "Parcial" só onde o instrumento tem "sim parcial"
**Erro:** marcar `parcial` num item que o instrumento só aceita como sim/não (ex.: item 11 do AMSTAR 2, métodos de
meta-análise incompletos) para não contar uma falha crítica; ou usar `parcial` no PEDro.
**Certo:** no AMSTAR 2, `parcial` só nos itens 2, 4, 7, 8 e 9; nos outros, o que não atende por inteiro é `nao`.
No PEDro, só `sim`, `nao` ou `nao_informado`: atendimento incompleto do critério é `nao`.
**Caso de teste:** `testes/casos/003-amstar-parcial-item-11`
**Desde:** 2026-12-08

### Viés de publicação não testado por haver poucos estudos é "não" (D1)
**Erro:** no item 15 do AMSTAR 2, aceitar a justificativa "menos de 10 estudos, teste não confiável" como `parcial`
ou `nao_aplicavel`, numa revisão que fez meta-análise.
**Certo:** `nao_aplicavel` só quando não houve meta-análise. Com meta-análise e sem investigação do viés de
publicação, o item 15 é `nao` (falha crítica), por mais razoável que seja o motivo dos autores.
**Caso de teste:** `testes/casos/004-amstar-item-15-menos-de-10-estudos`
**Desde:** 2026-12-08

### Alocação quase-aleatória não pontua nem em aleatorização nem em sigilo
**Erro:** dar `parcial` (ou `sim`) no item 2 do PEDro porque a sequência foi gerada por computador, quando os
participantes foram distribuídos por alternância (ou data de nascimento, prontuário, dia da semana).
**Certo:** alocação por alternância ou regra previsível → item 2 = `nao` e item 3 = `nao`, sempre.
**Caso de teste:** `testes/casos/005-ecr-alocacao-por-alternancia`
**Desde:** 2026-12-08

### A avaliação de qualidade também precisa de trecho que exista no texto
**Erro:** justificar um item `sim`/`parcial` sem trecho, ou com trecho parafraseado que não está no texto-fonte;
escolher a classificação "de cabeça" (ex.: PEDro 3 "boa", AMSTAR 2 "alta" com 9 fraquezas, "otima").
**Certo:** todo `sim`/`parcial` tem trecho literal, conferido por `checar_citacoes.py --verificacao`; a classificação
é a calculada pelos itens. Trecho inexistente → `reprovado` com "avaliação de qualidade com trecho inexistente:
refazer".
**Caso de teste:** `tests/test_scripts.py` (testes de qualidade)
**Desde:** 2026-12-08
