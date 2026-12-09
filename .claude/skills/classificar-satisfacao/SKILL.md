---
name: classificar-satisfacao
description: Como decidir se um exercício é "recomendado", "promissor" ou "não atende" pelo critério de satisfação do projeto (significância + MCID). Usada pelo revisor e conferida pelo verificador.
---
# Classificar a satisfação de um exercício

O critério oficial está em `config/criterios.yaml` (seções `satisfacao` e `mcid`). Esta skill explica como aplicá-lo.

## Passo a passo
1. **Escolha os desfechos:** dor, função ou satisfação do paciente. Prefira o desfecho **primário** e o momento
   principal do estudo (o do cálculo amostral). Força muscular e amplitude de movimento sozinhas não bastam.
2. **Ache o MCID:** use o que o paper declarar (registre em `mcid_fonte`); senão, o valor de `config/criterios.yaml`.
   Escala diferente (ex.: dor 0-100 em vez de 0-10)? Converta e explique em `mcid_fonte`. Instrumento sem MCID na
   lista e sem MCID no paper: `mcid_referencia = null` e `atinge_mcid = null`.
3. **Compare entre grupos:** extraia `p_valor`/`p_operador` e `ic95_inferior`/`ic95_superior` como números.
   `significativo_entre_grupos` = p < 0,05 ou IC95% sem o 0 (calculado por `checar_numeros.py`; só diferenças, não razões).
   `atinge_mcid` = |`diferenca_entre_grupos`| >= MCID (também calculado). O script não sabe a direção:
   se a diferença significativa favorece o **controle**, o exercício é `nao_atende`, nunca recomendado/promissor.
4. **Veja a melhora intragrupo:** `melhora_intragrupo_atinge_mcid` = a melhora do grupo do exercício, do início ao fim, é >= MCID.
   Se o paper relata a mudança, use `melhora_intragrupo`. Se só relata basal e final, preencha `basal_grupo` e
   `final_grupo` (com o trecho) e deixe `melhora_intragrupo` null: o script calcula |final − basal|. Nunca faça a conta você.
   Os campos intragrupo valem para o `grupo` indicado no desfecho. Comparando dois exercícios, registre **um desfecho
   por braço** (mesmo instrumento e momento, `grupo` diferente) e aponte em `desfechos_base` o desfecho do braço do exercício.
5. **Decida o nível:**

| Situação | Nível |
|---|---|
| Exercício vs controle/placebo/cuidado usual: diferença significativa E >= MCID | recomendado |
| Exercício A vs exercício B: A superior com diferença significativa e >= MCID | A recomendado; B promissor se melhorou >= MCID |
| Dois protocolos sem diferença entre si, ambos com melhora intragrupo >= MCID | ambos promissores |
| Diferença significativa mas < MCID | não atende (ou promissor, se a melhora intragrupo for >= MCID) |
| Exercício + X vs exercício (o que se testa é X) | o exercício no máximo promissor por esta comparação |
| Meta-análise: efeito agrupado significativo e >= MCID (ou SMD >= valor de `mcid`) | recomendado |
| Sem dados numéricos suficientes (ex.: só "improved significantly") | não atende; explique na justificativa |

6. Em `justificativa`, escreva em uma ou duas frases qual desfecho, qual diferença e qual MCID sustentam o nível.
   Em `desfechos_base`, os índices dos desfechos usados.

## Cuidados
- Efeito só no curto prazo que some no seguimento: classifique pelo momento principal e registre a perda de efeito na justificativa.
- Diferença "a favor do controle" nunca sustenta o exercício.
- `validar.py` recusa "recomendado" sem desfecho significativo e >= MCID; não tente contornar.

## Armadilhas conhecidas
<!-- Formato: ### lição geral / Erro / Certo / Caso de teste / Desde -->
(nenhuma ainda)
