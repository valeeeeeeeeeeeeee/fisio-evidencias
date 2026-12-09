---
name: classificar-satisfacao
description: Como decidir se um exercício é "recomendado", "promissor" ou "não atende" pelo critério de satisfação do projeto (significância + MCID). Usada pelo revisor e conferida pelo verificador.
---
# Classificar a satisfação de um exercício

O critério oficial está em `config/criterios.yaml` (seções `satisfacao` e `mcid`). Esta skill explica como aplicá-lo.

## Passo a passo
1. **Escolha os desfechos:** dor, função ou satisfação do paciente. Prefira o desfecho **primário** e o momento
   principal do estudo (o do cálculo amostral). Força muscular e amplitude de movimento sozinhas não bastam.
2. **Ache a chave do MCID:** `mcid_chave` = a chave de `config/criterios.yaml → mcid` do instrumento. Ela dá a
   polaridade (`melhor: menor` para dor/WOMAC; `maior` para KOOS, IKDC, AKPS, Lysholm, VISA-P, LEFS) e tem de casar
   com o nome do `instrumento` (os `padroes` da chave): escreva o nome do instrumento como o paper (ex.: "NPRS (0-10)",
   "KOOS dor (0-100)", "Dor (SMD)"). Instrumento sem chave no config: `mcid_chave`, `mcid_referencia` e `atinge_mcid`
   todos null (não sustenta recomendado/promissor; peça ao usuário para incluir o instrumento).
   **MCID:** `mcid_referencia` positivo. Use o do paper (registre em `mcid_fonte`); senão, o `valor` da chave.
   Escala diferente (ex.: VAS 0-10 cm vs 0-100 mm)? Converta (×10, ×100) e explique em `mcid_fonte`.
3. **Compare entre grupos, com sinal:** `diferenca_entre_grupos` = **1º grupo de `comparacao` − 2º**, na escala do
   instrumento; o IC95% na mesma ordem. Se o paper relata na ordem inversa (controle − exercício), troque o sinal da
   diferença e do IC (o trecho continua com o número do paper; o script compara o valor absoluto).
   **SMD:** convenção fixa, positivo = a favor do 1º grupo (o lado "favours" do forest plot), qualquer que seja a escala.
   **Medida:** `medida` = `diferenca` (MD, SMD; valor nulo 0) ou `razao` (OR, RR, HR; valor nulo 1). Em razão,
   `diferenca_entre_grupos` guarda a razão (1º/2º) e o IC dela; razão não tem MCID (`mcid_chave`, `mcid_referencia` e
   `atinge_mcid` null), então sozinha não sustenta "recomendado".
   `significativo_entre_grupos` = p < 0,05 e/ou IC95% sem o valor nulo da medida (calculado por `checar_numeros.py`).
   Se p e IC dão respostas opostas, o script não decide: o desfecho vai para revisão obrigatória do verificador.
   Grave o que o texto sustenta e explique a divergência em `resultado`; nunca "ajuste" o p ou o IC para concordarem.
   `atinge_mcid` = a diferença é **a favor do 1º grupo** (pelo sinal e pela polaridade) **e** >= MCID: calculado pelo
   script. Ex.: NPRS −2,4 com MCID 2 → true; NPRS +2,4 → false (o 1º grupo ficou com mais dor).
4. **Veja a melhora intragrupo:** `melhora_intragrupo` = **final − basal**, com sinal (dor que cai de 6,5 para 3,0 = −3,5).
   `melhora_intragrupo_atinge_mcid` = a mudança é melhora (pela polaridade) e >= MCID. Se o paper só relata basal e
   final, preencha `basal_grupo` e `final_grupo` (com o trecho) e deixe `melhora_intragrupo` null: o script calcula
   final − basal. Nunca faça a conta você.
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
- Diferença "a favor do controle" nunca sustenta o exercício: com o sinal certo, o script já dá `atinge_mcid = false`.
  O erro possível é o **sinal**: confira a ordem da comparação no texto antes de gravar.
- Para que o exercício B de "A vs B" use a comparação, registre outro desfecho com `comparacao` "B vs A" e o sinal invertido.
- `validar.py` recusa "recomendado" sem desfecho significativo e >= MCID; não tente contornar.

## Armadilhas conhecidas
<!-- Formato: ### lição geral / Erro / Certo / Caso de teste / Desde -->
(nenhuma ainda)
