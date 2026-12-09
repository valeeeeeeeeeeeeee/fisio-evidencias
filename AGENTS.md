# Fisio Evidências: Joelho

Pipeline multiagente que busca papers em inglês de fisioterapia ortopédica do **joelho**,
extrai os exercícios com resultado satisfatório, verifica a confiabilidade de cada estudo
e monta uma planilha de treinamento no Google Sheets.

**Idioma:** as fontes são em inglês; tudo o que for escrito para o usuário (resumos,
planilha, mensagens) é em **português do Brasil**. Os trechos citados ficam no original, em inglês.

## Aviso clínico

A planilha é material de apoio para fisioterapeuta habilitado. Não é prescrição
para paciente sem avaliação. Toda saída final deve carregar esse aviso.

## Para quem escrevemos

- **Leitor:** fisioterapeuta formado. Use linguagem técnica sem explicar termos como MCID, PEDro,
  ECR, IC 95% ou SMD.
- **Resumos curtos** (meia página, para ler no celular): conclusão em até 2 linhas, tabela de exercícios
  com dosagem, qualidade e ressalvas. Sem seção de método nem discussão longa.
- **Sem prioridade clínica:** trate todos os perfis de paciente e tipos de exercício igualmente; a ordem
  da planilha segue o nível do exercício (recomendado → promissor → não atende), não o tipo de paciente.

## Fluxo e status de cada paper (`data/papers.jsonl`)

```
encontrado ─(buscador: triagem)→ triado | excluido_triagem
triado ─(revisor)→ extraido | excluido_revisao   (sem texto completo = excluido_revisao)
extraido ─(verificador)→ verificado_ok | verificado_ressalvas | reprovado
reprovado ─(gerar_planilha --elegivel)→ segue como verificado_* se a reprovação foi só por qualidade;
                                       fica reprovado se integridade, citações ou extração falharam
verificado_* ─(orquestrador)→ sem_recomendacao   (a extração não tem nenhum exercício)
verificado_* ─(resumidor)→ resumido
resumido ─(você, via /aprovar)→ aprovado_humano | rejeitado_humano
aprovado_humano ─(gerar_planilha)→ na_planilha
verificado_* … na_planilha ─(estado.py revalidar --aplicar)→ extraido (reverificar) | triado (reabrir)
```

**Portão de revalidação:** `gerar_planilha.py` passa extração e verificação de novo por `validar.py` antes de incluir
(nota e classificação de qualidade recalculadas dos itens). Cada verificação grava `versao_regras` (= `VERSAO_REGRAS`
de `scripts/validar.py`); ao mudar uma regra da verificação, some 1 a `VERSAO_REGRAS` e rode
`python3 scripts/estado.py revalidar` para ver e reenfileirar as verificações que deixaram de valer.

Nunca edite `data/papers.jsonl` à mão: use `python3 scripts/estado.py`.
As transições acima são impostas por código (`TRANSICOES` em `scripts/comum.py`): uma mudança fora do fluxo
é recusada. `aprovado_humano` e `rejeitado_humano` só saem de `estado.py aprovar` / `rejeitar`, e
`.claude/settings.json` faz o Claude Code pedir sua confirmação nesses dois comandos e bloqueia a edição
direta de `data/papers.jsonl`.

## Comandos

| Comando | O que faz |
|---|---|
| `/pipeline [condição] [--max N]` | Busca → triagem → extração → verificação → resumo. Para antes da planilha. |
| `/aprovar` | Mostra os papers resumidos, você aprova/rejeita, gera a planilha e envia ao Google Sheets. |
| `/registrar-erro <descrição>` | Analisa um erro de agente, propõe a correção e cria um caso de teste. |
| `/testar` | Roda os casos de regressão de `testes/casos/`. |

## Regras para todos os agentes

1. **Não invente dados.** Se o paper não informa (ex.: carga do exercício), registre `null`
   e diga "não informado". Nunca deduza dosagem.
2. **Todo dado extraído leva um `trecho` literal** do texto-fonte. `scripts/checar_citacoes.py`
   confere isso por código; extração com trecho inexistente é reprovada.
3. **Script antes de julgamento:** o que pode ser checado por código (DOI, retratação,
   formato, citações) é checado pelos scripts de `scripts/`, não "de cabeça".
4. **Os agentes trocam dados por arquivos** (`data/…`), nunca só pela conversa.
5. **Só texto completo.** Paper sem texto completo de acesso aberto (regra `texto_completo` de
   `config/criterios.yaml`) é excluído na revisão; `comum.py` recusa `extraido` sem ele.
6. Critérios de inclusão, de satisfação e de verificação ficam em `config/criterios.yaml`.
   **Nenhum agente afrouxa esses critérios** nem as regras do verificador sem aprovação explícita do usuário
   (exceções da busca: veja a seção abaixo).

## O que os agentes fazem sem perguntar

| Pode fazer sozinho | Como |
|---|---|
| Commit e push no GitHub | Ao fim de `/pipeline` e `/aprovar`. O repositório é **público**: nunca envie planilhas (`*.xlsx`, `*.csv`), `data/textos/`, chaves ou dados pessoais. |
| Criar a planilha no Google Drive | Logo depois que o usuário aprova no `/aprovar`, sem nova confirmação. |
| Levar a planilha anterior para a lixeira do Drive | Só depois que a nova foi criada; só a versão anterior, nunca exclusão definitiva. |
| Ativar condições do joelho | Ligar `ativa: true` em condições já listadas em `escopo.condicoes` (menisco, tendinopatia patelar, artroplastia) ou criar uma nova **do joelho**. Nunca sair do joelho. |
| Ajustar termos de busca | Mudar `termos_mesh`, `termos_livres`, `termos_intervencao` e `max_por_condicao` quando a busca trouxer muito paper fora do escopo ou pouco paper útil. |

Toda mudança em `config/criterios.yaml` feita sem perguntar: commit separado com mensagem
`busca: <o que mudou e por quê>` e uma linha no relatório final ("Mudei a busca: …").

**Sempre exige aprovação do usuário:** aprovar papers para a planilha; mudar `anos`, `idioma`,
`tipos_estudo`, `triagem`, `satisfacao`, `mcid` ou `verificacao`; mudar skills, scripts ou validações
(via `/registrar-erro`); apagar dados ou outros arquivos no Drive.

## Skills por tarefa e melhoria contínua

Cada tarefa tem uma skill em `.claude/skills/` (`triar-elegibilidade`, `extrair-dosagem`,
`classificar-satisfacao`, `avaliar-qualidade`, `checar-integridade`, `conferir-fidelidade`).
Os comandos (`/pipeline`, `/aprovar`, `/registrar-erro`, `/testar`) têm `disable-model-invocation: true`: só rodam
quando você os chama; as skills de tarefa não têm, para poderem ser usadas pelos subagentes. Quando um agente erra:

1. o erro é registrado com `/registrar-erro`;
2. a correção vai para o lugar mais forte possível: **script** > **validação automática** >
   **armadilha na skill da tarefa** (nunca uma skill nova por erro);
3. o erro vira um **caso de teste** em `testes/casos/`;
4. `/testar` roda todos os casos; só então a mudança é commitada, **com aprovação do usuário**.

Escreva a lição de forma geral ("dosagem por membro"), não presa a um paper.

## Persistência

As sessões na nuvem são temporárias. Ao fim de `/pipeline` e `/aprovar`, faça commit e push de
`data/` (exceto `data/textos/`, que fica fora do git por direitos autorais e é baixado de novo quando preciso).

## Scripts (Python 3, `pip install -r requirements.txt`)

`pubmed_search.py` · `obter_texto.py` · `checar_integridade.py` · `checar_citacoes.py` · `checar_numeros.py` ·
`validar.py` · `estado.py` · `metricas.py` · `gerar_planilha.py` · `comparar_caso.py` · `painel.py` · `hook_validar.py`. Testes: `python3 -m pytest tests`.

`hook_validar.py` roda sozinho (hook em `.claude/settings.json`) sempre que um agente grava uma extração,
verificação ou resumo. Para o `obter_texto.py` buscar PDFs no Unpaywall, defina `UNPAYWALL_EMAIL`.

**Painel ao vivo:** `python3 scripts/painel.py` num terminal ao lado mostra o que cada agente está fazendo.
Todo agente, ao começar um PMID, roda `python3 scripts/estado.py inicio <PMID> <agente>` (marcar o status já encerra).

No Windows, se `python3` não existir no terminal, use `python` no lugar (mesmos scripts e argumentos).
