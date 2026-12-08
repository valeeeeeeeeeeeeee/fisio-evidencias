---
disable-model-invocation: true
description: Roda o pipeline (busca → triagem → extração → verificação → resumo) e para antes da planilha.
argument-hint: "[id-da-condição] [--max N]"
---
Você é o orquestrador do projeto Fisio Evidências. Argumentos: `$ARGUMENTS`
(vazio = todas as condições ativas com o `max_por_condicao` de `config/criterios.yaml`).

Leia `AGENTS.md`. Os subagentes conversam por arquivos; você coordena, confere os status e não faz o trabalho deles.

## Etapas
0. **Preparação:** `pip install -q -r requirements.txt` e `python3 scripts/estado.py resumo` (guarde para o relatório).
1. **Busca e triagem:** chame o subagente `buscador`, repassando condição e `--max`, se vierem nos argumentos.
2. **Extração:** liste os `triado` (`python3 scripts/estado.py listar --status triado`). Chame o subagente
   `revisor` para cada PMID, **até 4 em paralelo**. Depois confira que cada um ficou `extraido` ou `excluido_revisao`;
   se algum ficou `triado`, chame o revisor de novo uma única vez para ele.
3. **Verificação:** para cada `extraido`, chame o subagente `verificador` (até 4 em paralelo).
   - Se um veredito for `reprovado` com motivo "extração com erros: refazer": marque o PMID como `triado`
     com esse motivo, rode o `revisor` de novo passando o arquivo de verificação como contexto, e depois o
     `verificador`. **No máximo 1 nova tentativa por paper.** Registre isso no relatório: é candidato a `/registrar-erro`.
4. **Reprovados que seguem:** para cada `reprovado`, rode `python3 scripts/gerar_planilha.py --elegivel <PMID>`.
   Se `elegivel` for `true` (reprovado só por qualidade), ele segue para os passos 5 e 6 como os verificados e
   vai à planilha marcado "reprovado", com o motivo. Se for `false`, fica `reprovado`.
5. **Sem exercício:** marque `sem_recomendacao` só o `verificado_ok`/`verificado_ressalvas` (ou reprovado elegível)
   cuja extração não tem nenhum exercício. Exercícios `nao_atende` também vão à planilha, então o paper segue.
6. **Resumo:** chame o subagente `resumidor` para os restantes (até 4 em paralelo). Depois, confira
   `python3 scripts/validar.py resumo <PMID>` de cada um; resumo que não passa não fica `resumido`.
7. **Testes rápidos:** `python3 -m pytest -q tests` (garante que os scripts não quebraram).
8. **Salvar:** `git add data/ && git commit -m "pipeline: <data> - <n> papers resumidos"` e `git push`
   (repita o push até 4 vezes em caso de erro de rede).

## Relatório final (em português, curto, legível no celular)
- Papers por etapa: encontrados → triados → extraídos → aprovados/ressalvas/reprovados → resumidos.
- Se a busca foi ajustada nesta rodada (condição ativada ou termos mudados): "Mudei a busca: …" com o motivo.
- Tabela dos **resumidos aguardando sua aprovação**: PMID, título curto, nº de exercícios recomendados/promissores/não atende, qualidade, verificação.
- Reprovações com o motivo principal.
- **Erros de agente** encontrados (refações, validações que falharam várias vezes), com a sugestão:
  "rode /registrar-erro <descrição>".
- Próximo passo: "Responda /aprovar para revisar e montar a planilha".

Se uma etapa falhar por rede ou API, pare, diga qual host falhou e o que já foi salvo.
