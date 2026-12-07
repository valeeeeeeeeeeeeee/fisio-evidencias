#!/usr/bin/env python3
"""Compara a saída de um agente com o esperado de um caso de teste (testes/casos/<caso>/).

Cada caso tem:
  caso.yaml     descrição, PMID, agente testado e lista de asserções
  texto.txt     texto-fonte congelado (para o teste não depender da internet)
  saida.json    gerado na hora pelo agente durante /testar (não versionado)

Asserções (em caso.yaml):
  - {tipo: contem,  caminho: "exercicios.*.repeticoes", valor: "por perna"}   # algum valor contém
  - {tipo: igual,   caminho: "tipo_estudo", valor: "ECR"}
  - {tipo: nao_contem, caminho: "exercicios.*.nome", valor: "TENS"}
  - {tipo: existe_exercicio, valor: "agachamento"}                            # algum nome contém
  - {tipo: nivel_exercicio, exercicio: "ponte", valor: "recomendado"}
  - {tipo: nulo, caminho: "exercicios.0.carga"}                                 # não informado no paper
"Caminho" usa pontos; "*" percorre todos os itens de uma lista.

Uso: python3 scripts/comparar_caso.py testes/casos/001-dosagem-por-membro [--saida arquivo.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from checar_citacoes import normalizar


def resolver(obj, caminho: str) -> list:
    valores = [obj]
    for parte in caminho.split("."):
        prox = []
        for v in valores:
            if parte == "*" and isinstance(v, list):
                prox.extend(v)
            elif isinstance(v, list) and parte.isdigit() and int(parte) < len(v):
                prox.append(v[int(parte)])
            elif isinstance(v, dict) and parte in v:
                prox.append(v[parte])
        valores = prox
    return valores


def avaliar(a: dict, saida: dict) -> tuple[bool, str]:
    t = a["tipo"]
    alvo = normalizar(str(a.get("valor", "")))
    if t == "igual":
        vals = resolver(saida, a["caminho"])
        return (any(v == a["valor"] for v in vals), f"valores: {vals}")
    if t in ("contem", "nao_contem"):
        vals = resolver(saida, a["caminho"])
        achou = any(v is not None and alvo in normalizar(str(v)) for v in vals)
        return (achou if t == "contem" else not achou, f"valores: {vals}")
    if t == "nulo":
        vals = resolver(saida, a["caminho"])
        return (bool(vals) and all(v is None for v in vals), f"valores: {vals}")
    if t == "existe_exercicio":
        nomes = [e["nome"] for e in saida.get("exercicios", [])]
        return (any(alvo in normalizar(n) for n in nomes), f"exercícios: {nomes}")
    if t == "nivel_exercicio":
        ex = [e for e in saida.get("exercicios", []) if normalizar(a["exercicio"]) in normalizar(e["nome"])]
        niveis = [e["classificacao_satisfacao"]["nivel"] for e in ex]
        return (bool(niveis) and all(n == a["valor"] for n in niveis), f"níveis: {niveis}")
    return (False, f"tipo de asserção desconhecido: {t}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("caso", type=Path)
    ap.add_argument("--saida", type=Path)
    args = ap.parse_args()
    caso = yaml.safe_load((args.caso / "caso.yaml").read_text(encoding="utf-8"))
    arq_saida = args.saida or args.caso / "saida.json"
    if not arq_saida.exists():
        print(f"Saída não encontrada: {arq_saida}", file=sys.stderr)
        return 2
    saida = json.loads(arq_saida.read_text(encoding="utf-8"))
    resultados = []
    for a in caso["assercoes"]:
        ok, detalhe = avaliar(a, saida)
        resultados.append({"assercao": a, "ok": ok, **({} if ok else {"detalhe": detalhe})})
    passou = all(r["ok"] for r in resultados)
    print(json.dumps({"caso": args.caso.name, "descricao": caso.get("descricao"), "passou": passou,
                      "falhas": [r for r in resultados if not r["ok"]],
                      "total": len(resultados)}, ensure_ascii=False, indent=2))
    return 0 if passou else 1


if __name__ == "__main__":
    sys.exit(main())
