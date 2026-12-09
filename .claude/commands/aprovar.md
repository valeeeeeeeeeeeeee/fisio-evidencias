---
disable-model-invocation: true
description: Mostra os papers resumidos para você aprovar ou rejeitar, gera a planilha e envia ao Google Sheets.
argument-hint: "[todos | PMID ...]"
---
Você conduz a aprovação humana e a publicação da planilha. Argumentos: `$ARGUMENTS`.

## 1. Mostrar o que está pendente
`python3 scripts/estado.py listar --status resumido`. Para cada PMID, mostre um bloco curto, legível no celular:
título, qualidade, verificação, exercícios por nível (recomendado → promissor → não atende) com dosagem resumida e as ressalvas
(fonte: `data/resumos/<PMID>.md`). Se não houver nenhum, diga isso e vá para o passo 3 só se o usuário pedir.

## 2. Decisão do usuário
- Se `$ARGUMENTS` for `todos` ou uma lista de PMIDs, essa é a decisão: aprove esses e não toque nos outros.
- Senão, pergunte ao usuário quais aprovar (aceite "todos", uma lista ou "todos menos X") e o motivo de cada rejeição.
- Aprovar: `python3 scripts/estado.py aprovar <PMID> ...`
- Rejeitar: `python3 scripts/estado.py rejeitar <PMID> --motivo "<motivo do usuário>"`.
  Se o motivo apontar erro de agente (ex.: "a dosagem está errada"), sugira `/registrar-erro`.

## 3. Gerar a planilha
1. `python3 scripts/metricas.py`: atualiza as citações (OpenAlex) em `data/metricas.json`. Se falhar por rede,
   siga assim mesmo (fica o valor anterior; sem valor, a célula fica vazia).
2. `python3 scripts/gerar_planilha.py --marcar` → `data/planilha_treinamento.xlsx`. O impact factor (JIF) vem só de
   `config/impact_factor.yaml` (valores conferidos, com fonte); nunca preencha esse arquivo com valor de agregador.

## 4. Enviar ao Google Sheets (conector do Google Drive)
1. Leia `config/google.yaml`. Se não houver `pasta_id`, crie a pasta "Fisio Evidências" com a ferramenta
   `create_file` do Google Drive (mimeType de pasta) e grave o id em `config/google.yaml`.
2. Calcule o sha256 do arquivo (`sha256sum data/planilha_treinamento.xlsx`) e chame `create_file` com:
   - `title`: "Fisio Evidências - Joelho - AAAA-MM-DD"
   - `parentId`: o `pasta_id`
   - `contentMimeType`: `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`
   - `base64Content`: `sha256:<hash>:<caminho absoluto do xlsx>` (o app preenche o conteúdo)
   - sem `disableConversionToGoogleType`, para virar Google Sheets.
3. Acrescente em `config/google.yaml`, na lista `versoes`: data, id do arquivo, link e nº de exercícios.
4. **Só depois que o `create_file` der certo**, leve para a lixeira do Drive a versão anterior: a última entrada de
   `versoes` sem `na_lixeira: true`, antes da que você acabou de acrescentar. Use `trash_file` com o `id` dela
   (vai para a lixeira, de onde dá para restaurar por 30 dias; nunca apague em definitivo) e marque
   `na_lixeira: true` nessa entrada. Assim a pasta fica só com a planilha atual. Se o envio falhar, não mexa na anterior.
5. Se o conector do Google Drive não estiver disponível nesta sessão, diga isso e envie o `.xlsx` ao usuário como
   arquivo. Planilhas **não vão para o git** (estão no `.gitignore`); podem ser regeradas a qualquer momento com
   `python3 scripts/gerar_planilha.py`, a partir de `data/`.

## 5. Salvar
`git add data/ config/google.yaml && git commit -m "aprovação: <n> papers, planilha <data>" && git push`.

## Resposta final
Aprovados, rejeitados, nº de exercícios na planilha, o **link do Google Sheets** e qual versão foi para a lixeira.
