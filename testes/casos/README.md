# Casos de regressão dos agentes

Cada erro de agente corrigido vira um caso aqui (via `/registrar-erro`). `/testar` roda todos.

```
testes/casos/001-dosagem-por-membro/
├── caso.yaml   # descrição, pmid, agente e asserções
├── texto.txt   # texto-fonte congelado (o teste não depende da internet)
└── saida.json  # gerado durante /testar (fora do git)
```

Exemplo de `caso.yaml`:

```yaml
descricao: Dosagem unilateral deve indicar "por perna"
pmid: "12345678"
agente: revisor
desde: 2026-12-07
assercoes:
  - {tipo: existe_exercicio, valor: "agachamento unipodal"}
  - {tipo: contem, caminho: "exercicios.*.repeticoes", valor: "por perna"}
  - {tipo: nulo, caminho: "exercicios.0.carga"}
  - {tipo: nivel_exercicio, exercicio: "agachamento", valor: "promissor"}
```

Tipos de asserção: `igual`, `contem`, `nao_contem`, `nulo`, `existe_exercicio`, `nivel_exercicio`
(detalhes em `scripts/comparar_caso.py`).

Regra: o caso precisa **falhar com a saída errada** que gerou o problema e **passar com a correta**.
