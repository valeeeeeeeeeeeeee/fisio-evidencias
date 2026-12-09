---
disable-model-invocation: true
description: Registra um erro de agente, encontra a causa, propõe a correção (script, validação ou skill) e cria um caso de teste.
argument-hint: "<descrição do erro, ex.: o revisor errou a dosagem do PMID 123456>"
---
O usuário relatou um erro de agente: `$ARGUMENTS`

Siga as regras de melhoria contínua do `AGENTS.md`. **Não aplique nada sem a aprovação do usuário.**

## 1. Reproduzir e entender
- Identifique o PMID, o agente e a etapa. Leia a saída do agente (`data/extracoes|verificacoes|resumos/<PMID>…`),
  o texto-fonte (`python3 scripts/obter_texto.py <PMID>` se faltar) e a skill da tarefa.
- Confirme o erro com o trecho do texto que mostra o certo. Se não for erro (o agente estava certo), explique e pare.

## 2. Causa raiz (escolha uma)
- **mecânica**: dá para detectar ou fazer por código;
- **formato/consistência**: uma regra em `scripts/validar.py` pegaria;
- **julgamento**: faltou orientação ou havia ambiguidade na skill;
- **critério**: o próprio `config/criterios.yaml` está ambíguo (só o usuário decide mudar).

## 3. Propor a correção mais forte possível
script > validação automática > armadilha na skill **existente** da tarefa. Nunca crie uma skill nova para um único erro.
Para armadilha na skill, use o formato do comentário em "Armadilhas conhecidas" e escreva a **lição geral**.

## 4. Criar o caso de teste
Pasta `testes/casos/NNN-<lição-curta>/` (NNN = próximo número livre) com:
- `texto.txt`: cópia de `data/textos/<PMID>.txt` (só se o paper for de acesso aberto; senão use o abstract);
- `caso.yaml`: `descricao`, `pmid`, `agente` (revisor/verificador/resumidor) e `assercoes` que **falham com a saída
  errada e passam com a certa** (formatos em `scripts/comparar_caso.py`).
Confira: `python3 scripts/comparar_caso.py testes/casos/NNN-... --saida <saída errada atual>` deve **falhar**.

## 5. Mostrar ao usuário e pedir aprovação
Mostre: o erro, a causa, o diff da correção e o caso de teste. Pergunte se pode aplicar.
Mudança que afrouxe critérios do verificador ou de `config/criterios.yaml` exige aprovação explícita e destacada.

## 6. Depois de aprovado
Aplique a correção, rode `/testar` (todos os casos, não só o novo), refaça o paper afetado
(marque como `triado` e rode `revisor` → `verificador`) e faça commit com a mensagem
`correção: <lição> (caso NNN)` e push.
