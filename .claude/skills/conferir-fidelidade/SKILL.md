---
name: conferir-fidelidade
description: Como o verificador confere a extração contra o texto-fonte, quais dados são críticos e o que é erro relevante (reprova) ou erro menor (ressalva). Usada pelo agente verificador.
---
# Conferir fidelidade da extração

Os scripts já garantem que cada trecho existe (`checar_citacoes.py`) e que cada número está no trecho citado
(`checar_numeros.py`). Esta conferência pega o que script não vê: **trecho certo no lugar errado** (outro grupo,
outro momento, outra comparação), direção do efeito e dado omitido.

## O que conferir (todos, não uma amostra)
Leia no texto-fonte, não na extração:
1. **Dosagem de cada exercício:** séries, repetições, carga, frequência, duração, progressão. É do **grupo
   certo**? É "por perna"/"por lado" quando o paper diz? A unidade está certa (semanas × meses, s × min)?
2. **Desfechos em `desfechos_base`** de cada exercício: diferença entre grupos, IC95%, p, melhora intragrupo.
   É o **momento** certo (ex.: 12 semanas, não 6)? A **comparação** certa (exercício vs controle, não vs basal)?
3. **Sinal e direção do efeito:** o script deriva "a favor" e `atinge_mcid` do sinal de `diferenca_entre_grupos`
   (1º grupo de `comparacao` − 2º), de `melhora_intragrupo` (final − basal) e da polaridade da `mcid_chave`. Confira no
   texto que o sinal segue essa ordem (o trecho pode trazer o número na ordem inversa) e, em SMD, que positivo é o lado
   "favours" do 1º grupo. Sinal invertido = direção do efeito invertida (erro relevante).
   **Medida:** `razao` (OR, RR, HR) ou `diferenca`? Medida trocada muda o valor nulo (1 × 0) e a significância.
4. **Divergência p × IC** (revisão obrigatória): para cada desfecho em `divergencias_p_ic` de
   `data/checagens/<PMID>.numeros.json`, leia o texto e responda em `fidelidade.divergencias_p_ic_revisadas`:
   `vale_p` / `vale_ic` (o texto mostra qual reflete a comparação certa; ex.: o p é de outra análise, ou o IC é de
   outro momento) ou `erro_extracao` (número copiado errado; vai também para `erros_de_extracao`). Se o que vale
   contradiz o `significativo_entre_grupos` da extração, é `erro_extracao`. Na dúvida real (o próprio paper é
   inconsistente), escolha o mais conservador (não significativo) e diga isso na justificativa.
5. **Possíveis omissões** de `data/checagens/<PMID>.numeros.json`: responda cada uma em `omissoes_revisadas`.
6. **Grupo e população:** exercício no braço certo; condição e n coerentes com o texto.
7. **Especificidade** (regra na skill `extrair-dosagem`): o trecho descreve mesmo a execução ou lista os exercícios
   **daquele item**? Se o nível estiver errado, preencha `especificidade_corrigida`; não é motivo de reprovação.
   Descrição de execução que o paper não traz é erro relevante.

## Erro relevante → `fidelidade.erros_de_extracao` → veredito `reprovado`
Qualquer erro que mude **o que vai para a planilha**:
- dosagem errada, de outro grupo ou omitida (omissão confirmada);
- número de resultado errado, de outro momento ou de outra comparação;
- direção do efeito invertida;
- exercício atribuído ao grupo errado;
- nível de satisfação que depende de um desses erros.
Motivo do veredito: "extração com erros: refazer" (o orquestrador devolve ao revisor).

## Erro menor → `fidelidade.erros_menores` → veredito no máximo `aprovado_com_ressalvas`
Erro que **não muda** dosagem, resultado nem nível:
- `observacoes` com afirmação errada (ex.: chamar registro retrospectivo de prospectivo);
- descrição de eventos adversos ou financiamento generalizada ou imprecisa;
- nome ou descrição do exercício impreciso, com a dosagem certa.

Na dúvida entre os dois, pergunte: "a linha da planilha mudaria se eu corrigisse?" Sim = relevante.

## Armadilhas conhecidas
- **PMID 42895359:** dois erros (registro chamado de prospectivo; eventos adversos generalizados para os dois
  grupos) foram listados como erros de extração sem reprovar. Pela régua acima, ambos são **menores**:
  vão para `erros_menores` e o veredito fica "com ressalvas". `validar.py` agora reprova qualquer item em
  `erros_de_extracao`; não coloque erro menor lá.
- Não liste como erro aquilo que é limitação do paper (ex.: o paper não informa a carga); isso é ressalva de qualidade.
