---
name: avaliar-qualidade
description: Como avaliar a qualidade metodológica (escala PEDro para ECR, AMSTAR 2 para revisões sistemáticas) e a certeza da evidência no estilo GRADE. Usada pelo agente verificador.
---
# Avaliar qualidade metodológica

Avalie pelo **texto-fonte** (`data/textos/<PMID>.txt`), nunca pela extração. Item não relatado = `nao_informado`,
que **não pontua**. Para cada item, uma justificativa curta e, se houver, o trecho.

## ECR: escala PEDro (0-10)
O item 1 não entra na nota. Itens 2 a 11 valem 1 ponto cada.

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

## Revisão sistemática / meta-análise: AMSTAR 2
Domínios **críticos**: (2) protocolo registrado antes da revisão · (4) busca abrangente · (7) lista justificada
de estudos excluídos · (9) avaliação de risco de viés adequada · (11) métodos de meta-análise adequados ·
(13) risco de viés considerado na interpretação · (15) viés de publicação investigado (quando há meta-análise).
Os demais 9 itens são não críticos.

| Classificação | Regra |
|---|---|
| alta | nenhuma ou uma fraqueza não crítica |
| moderada | mais de uma fraqueza não crítica |
| baixa | uma falha crítica (ressalva) |
| criticamente_baixa | mais de uma falha crítica (reprova) |

## Certeza (estilo GRADE, para o estudo isolado)
Comece em **alta** (ECR ou revisão de ECRs) e rebaixe um nível para cada problema sério:
- risco de viés: PEDro <= 5, ou AMSTAR 2 baixa;
- imprecisão: amostra pequena (< 100 no total, como regra prática) ou IC que cruza o MCID;
- evidência indireta: população, intervenção ou desfecho diferente do uso clínico pretendido;
- inconsistência (meta-análise): heterogeneidade alta e sem explicação;
- base só no abstract.
Termine em alta, moderada, baixa ou muito_baixa e diga quais rebaixamentos aplicou em `observacoes`.

## Armadilhas conhecidas
<!-- Formato: ### lição geral / Erro / Certo / Caso de teste / Desde -->
### Item não relatado conta como não atendido, nos dois instrumentos
**Erro:** numa revisão avaliada só pelo abstract, tratar os domínios críticos do AMSTAR 2 marcados `nao_informado`
como "não avaliáveis" e classificar como "baixa", enquanto no PEDro o mesmo `nao_informado` zera o item.
Também: escrever uma nota PEDro diferente da contagem dos itens.
**Certo:** `nao_informado` = não atendido no PEDro e no AMSTAR 2. A nota PEDro é o número de itens 2-11 com `sim`
(`parcial` não pontua). No AMSTAR 2, domínio crítico com `nao` ou `nao_informado` é falha crítica (`parcial` não é);
mais de uma falha → `criticamente_baixa` → reprova. Comece cada item pelo número ("7. ..."). Se a dúvida for sobre um
item (ex.: cegamento pouco crível), marque o item como `parcial` ou `nao`; não ajuste a nota à mão.
`scripts/validar.py` recusa nota ou classificação que não batam com os itens.
**Caso de teste:** `testes/casos/001-qualidade-so-abstract`
**Desde:** 2026-12-08
