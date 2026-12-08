---
disable-model-invocation: true
description: Roda os testes dos scripts e todos os casos de regressão dos agentes (testes/casos/).
argument-hint: "[NNN-caso específico]"
---
Rode os testes do projeto. Argumentos: `$ARGUMENTS` (vazio = todos os casos).

1. Testes dos scripts: `python3 -m pytest -q tests`.
2. Para cada pasta em `testes/casos/` (ou só a indicada):
   - Leia `caso.yaml`. Chame o subagente indicado em `agente` (ex.: `revisor`) com a instrução:
     "Modo teste: use `testes/casos/<caso>/texto.txt` como texto-fonte (não baixe nada), grave a saída em
     `testes/casos/<caso>/saida.json`, valide com `scripts/validar.py extracao <PMID> --arquivo …` e `scripts/checar_citacoes.py <PMID> --extracao … --texto … --nao-gravar` e **não altere
     `data/` nem o status do paper**."
   - Rode `python3 scripts/comparar_caso.py testes/casos/<caso>`.
   - Casos independentes podem rodar em paralelo (até 4).
3. Relatório: tabela caso → passou/falhou; para as falhas, a asserção e o valor obtido.
   O modelo pode variar entre execuções: se um caso falhar, rode-o mais uma vez e informe se a falha se repetiu
   (falha intermitente também é sinal de skill ambígua).
