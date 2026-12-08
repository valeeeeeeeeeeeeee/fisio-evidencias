---
name: extrair-dosagem
description: Como extrair exercícios e sua dosagem (séries, repetições, carga, frequência, duração, progressão) de um paper de fisioterapia. Usada pelo agente revisor.
---
# Extrair exercícios e dosagem

## Onde procurar (nesta ordem)
1. Métodos → "Intervention", "Exercise program", "Treatment protocol".
2. **Tabelas** do protocolo: muitas vezes a dosagem só aparece ali. No texto-fonte elas vêm como `[Tabela] …`, com as células separadas por `|`.
3. Apêndices e material suplementar normalmente **não** estão no texto. Se o paper disser "see Supplementary
   Table S1" e a dosagem não estiver no corpo, registre `null` e escreva em `observacoes`:
   "dosagem no material suplementar, não disponível".
4. O abstract só serve se for a única fonte (`fonte_texto = abstract`).

## Um item em `exercicios` por exercício
- Se o protocolo lista exercícios individuais (ex.: tabela com 6 exercícios), crie **um item para cada**.
- Se o paper só descreve o programa em bloco ("programa de fortalecimento de quadril e joelho"), crie um item
  "Programa de …" e liste os componentes em `descricao`.
- Protocolo com fases que mudam a dosagem: um item por fase, preenchendo `fase` (ex.: "semanas 1-4").
- `grupo` deve ser exatamente o `nome` de um item de `grupos`.

## Especificidade (`especificidade` de cada item)
Pergunta que decide: **dá para reproduzir só com o que o paper descreve?**

| `nivel` | Quando | Exemplos |
|---|---|---|
| `especifico` | um movimento nomeado, com a execução descrita | agachamento 45° apertando uma bola entre os joelhos; alongamento da banda iliotibial |
| `programa` | conjunto de exercícios que o paper **lista** pelo nome | "equilíbrio unipodal em espuma, hop-and-hold, passos reativos" |
| `generico` | só modalidade, categoria, grupo muscular ou conceito | aeróbico, mente-corpo, Tai Chi, misto, "fortalecimento de quadril", "reabilitação supervisionada" |

- `especifico` e `programa` exigem `especificidade.trecho`: a frase ou linha de tabela, literal, que descreve a
  execução ou lista os exercícios. Sem esse trecho no texto-fonte, é `generico`. Nunca complete de memória
  como o exercício é feito.
- Ter dosagem não torna o item específico, e um item específico pode não ter dosagem.
- Categoria agrupada em meta-análise é `generico`.

## Convenções de preenchimento
| Campo | Exemplos de valor | Observação |
|---|---|---|
| `series` | "3", "2-3" | texto, não número |
| `repeticoes` | "10", "10 por perna", "30 s de sustentação", "até a fadiga" | sempre com a unidade se não for repetição simples |
| `carga` | "70% de 1RM", "RPE 5-7 (0-10)", "faixa elástica vermelha", "peso corporal" | como o paper descreve |
| `frequencia_semanal` | "3x/semana", "diária" | |
| `duracao_semanas` | "12" | duração total do programa |
| `progressao` | "aumentar 5% da carga quando completar 3x15 sem dor > 2/10" | critério + incremento |
| `supervisionado` | true / false / null | domiciliar sem supervisão = false |

Em `nome`, use português com o termo original entre parênteses: "Elevação lateral da perna em decúbito (side-lying hip abduction)".

## Trechos
- Cada exercício precisa de pelo menos um trecho que contenha a dosagem. Se a dosagem estiver numa linha de tabela,
  copie a linha da tabela.
- Cite a frase inteira (mínimo de 4 palavras), copiada literalmente. Para juntar duas partes da mesma frase, use `...`.

## Armadilhas conhecidas
<!-- Formato de cada armadilha (adicionada via /registrar-erro, com aprovação do usuário):
### <lição geral, ex.: Dosagem por membro>
- **Erro:** o que o agente fez
- **Certo:** o que deve fazer
- **Caso de teste:** testes/casos/NNN-nome
- **Desde:** AAAA-MM-DD
-->
(nenhuma ainda)
