---
name: checar-integridade
description: Como interpretar e complementar as checagens de integridade de um paper (retratação, DOI, MEDLINE, registro do ensaio, conflitos de interesse). Usada pelo agente verificador.
---
# Checar integridade

## 1. Rode o script e não o contrarie
`python3 scripts/checar_integridade.py <PMID>` grava `data/checagens/<PMID>.integridade.json` com
`resultado` = ok / ressalvas / bloqueado.
- `bloqueado` (retratação, expressão de preocupação, DOI inexistente ou de outro paper) → veredito **reprovado**.
- Copie `resultado`, `bloqueios` e `ressalvas` para a seção `integridade` da verificação. `validar.py` confere.

## 2. O que o script não faz (você faz, lendo o texto)
- **Registro prospectivo:** se houver NCT com `primeiro_envio`, compare com o início do recrutamento citado no
  texto. Registro feito depois do início = ressalva ("registro retrospectivo").
- **Troca de desfecho:** se o texto disser qual era o desfecho primário registrado e ele for diferente do
  relatado como primário, ressalva ("possível troca de desfecho primário").
- **Financiamento e conflitos:** leia "Funding" e "Conflict of interest". Financiamento de fabricante do produto
  testado (aparelho, suplemento, app) = ressalva. Exercício puro raramente tem esse problema.
- **Sinais de revista predatória** (somados à ausência no MEDLINE): editora desconhecida, prazo de revisão
  incomumente curto, escopo amplo demais. Se houver suspeita forte, reprove e explique.
- **Números incoerentes:** n do abstract diferente do n dos resultados sem explicação de perdas; percentuais que
  não fecham. Ressalva, ou reprovação se afetar o desfecho principal.

## 3. Sem texto completo
Desde 2026-12-09 só chega ao verificador paper com texto completo (`config/criterios.yaml` → `texto_completo`).
Se aparecer um com `fonte_texto = abstract`, é erro do fluxo: veredito `reprovado`, motivo "sem texto completo".

## Armadilhas conhecidas
<!-- Formato: ### lição geral / Erro / Certo / Caso de teste / Desde -->
(nenhuma ainda)
