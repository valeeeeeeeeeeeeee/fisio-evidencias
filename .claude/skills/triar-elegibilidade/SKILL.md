---
name: triar-elegibilidade
description: Régua única de elegibilidade de um paper (triagem do buscador por título/abstract e confirmação do revisor com o texto completo), com os sinais de exclusão que já apareceram. Usada pelo buscador e pelo revisor.
---
# Triar elegibilidade

A mesma régua vale nas duas etapas. O buscador aplica com título + abstract; o revisor confirma com o texto
completo. Os critérios oficiais estão em `config/criterios.yaml` (`escopo` e `triagem`); esta skill diz como aplicá-los.

## As 4 perguntas (todas precisam ser "sim")
1. **Condição do joelho ativa?** A população tem uma condição de `escopo.condicoes` com `ativo: true`.
   Condição do joelho listada mas inativa (ex.: artroplastia) = excluir, citando "condição inativa".
2. **Exercício é a intervenção avaliada?** Pelo menos um braço tem exercício terapêutico **e o efeito do
   exercício pode ser atribuído**: o exercício difere entre os braços (inclusive exercício vs controle sem
   exercício), ou a revisão analisa programas de exercício. Ensaio que testa um **acréscimo** (NMES, BFR, órtese,
   medicamento) com o **mesmo** exercício em todos os braços é "não", mesmo que o braço só de exercício tenha
   resultado próprio: ali ele é o controle, não a intervenção avaliada.
3. **Desfecho clínico?** Dor, função, satisfação ou retorno ao esporte (escala de paciente ou teste funcional).
4. **Desenho comparativo com resultado?** ECR, revisão sistemática ou meta-análise que **compara intervenções**
   e traz resultados (não protocolo, não estudo de associação).

## Sinais de exclusão visíveis no abstract (casos reais)
| Sinal | Exemplos já excluídos tarde, pelo revisor |
|---|---|
| Intervenção testada é passiva; exercício é só cointervenção igual nos dois braços | taping, dry needling/IASTM, órtese, PRP, NMES/BFR adicionados ao mesmo programa |
| Desfecho só biomecânico, cinemático ou neuromuscular | vGRF, excursão de adução do quadril, ativação muscular |
| Estudo de associação/correlação, não de eficácia | "association between changes in strength and outcomes", testes clínicos vs PROMs |
| Condição inativa no escopo | telerreabilitação ou saúde digital após artroplastia total |
| Intervenção não é exercício dosável | incentivo comportamental/gamificação de passos, "digital health interventions" genéricas |
| Revisão multi-lesão sem resultado separado do joelho | "musculoskeletal injuries in athletes" |
| Só cirurgia, diagnóstico, momento da cirurgia, retorno ao trabalho | osteotomia, elastografia, timing da reconstrução |

## Quando incluir na dúvida
O buscador **inclui** (`triado`) quando o abstract não permite responder a uma das 4 perguntas (ex.: não diz
se o exercício difere entre braços). Mas, se o abstract **mostra** um dos sinais acima, exclua já: cada
paper triado à toa custa uma leitura completa do revisor.

## Confirmação pelo revisor (texto completo)
- Responda às 4 perguntas de novo com o texto completo. Se uma for "não", `triagem.incluido = false`,
  `exercicios: []` e motivo citando a pergunta (ex.: "pergunta 2: NMES é o fator testado; exercício igual nos dois braços").
- Abstract que parecia elegível pode não ser: confira os braços no Métodos.

## Motivo (buscador e revisor)
Curto, citando o critério: "condição inativa (artroplastia)", "intervenção passiva (taping)",
"desfecho só biomecânico (vGRF)", "estudo de associação", "exercício igual nos braços; fator testado é a órtese".

## Armadilhas conhecidas
- Exercício citado no abstract não basta: veja se é ele que está sendo testado (pergunta 2).
- "Rehabilitation" no título não significa exercício dosado nem desfecho clínico.
