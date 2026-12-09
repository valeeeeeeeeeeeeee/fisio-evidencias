#!/usr/bin/env python3
"""Métricas bibliométricas da planilha: citações de cada estudo e impact factor da revista.

- Citações: `cited_by_count` do OpenAlex, pelo DOI. Gravadas em data/metricas.json com a data da consulta.
  Paper sem DOI, ou que o OpenAlex não acha, fica sem citação (célula vazia na planilha).
- Impact factor: o JIF oficial (Clarivate) não tem API aberta, então vem de config/impact_factor.yaml,
  uma entrada por ISSN com o valor, o ano do JCR e a fonte. Revista fora desse arquivo fica sem JIF.

Uso: python3 scripts/metricas.py            (atualiza as citações dos papers aprovados / na planilha)
     python3 scripts/metricas.py --todos    (de todos os papers com DOI)
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date

import yaml

from comum import DADOS, RAIZ, ler_papers, sessao_http

METRICAS = DADOS / "metricas.json"
IMPACT_FACTOR = RAIZ / "config" / "impact_factor.yaml"
OPENALEX = "https://api.openalex.org/works/doi:{doi}"
STATUS_PLANILHA = ("aprovado_humano", "na_planilha", "resumido")


def carregar_citacoes(caminho=None) -> dict[str, dict]:
    caminho = caminho or METRICAS
    if not caminho.exists():
        return {}
    return json.loads(caminho.read_text(encoding="utf-8"))


def carregar_impact_factor(caminho=None) -> dict[str, dict]:
    """ISSN → {jif, ano_jcr, fonte, ...}. Só entradas com jif numérico contam."""
    caminho = caminho or IMPACT_FACTOR
    if not caminho.exists():
        return {}
    dados = yaml.safe_load(caminho.read_text(encoding="utf-8")) or {}
    saida = {}
    for issn, info in (dados.get("revistas") or {}).items():
        if isinstance(info, dict) and isinstance(info.get("jif"), (int, float)) and info.get("fonte"):
            for i in [issn, *(info.get("outros_issn") or [])]:
                saida[str(i).upper()] = info
    return saida


def citacoes_openalex(doi: str, sessao) -> int | None:
    r = sessao.get(OPENALEX.format(doi=doi), params={"select": "cited_by_count"}, timeout=30)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    valor = r.json().get("cited_by_count")
    return valor if isinstance(valor, int) else None


def atualizar(todos: bool = False) -> dict:
    papers = ler_papers()
    atual = carregar_citacoes()
    sessao = sessao_http()
    hoje = date.today().isoformat()
    ok, sem = [], []
    for pmid, p in papers.items():
        if not p.get("doi") or (not todos and p["status"] not in STATUS_PLANILHA):
            continue
        try:
            n = citacoes_openalex(p["doi"], sessao)
        except Exception as e:  # rede/servidor: mantém o valor anterior, se houver
            print(f"aviso: {pmid} falhou no OpenAlex ({e})", file=sys.stderr)
            sem.append(pmid)
            continue
        if n is None:
            atual.pop(pmid, None)
            sem.append(pmid)
        else:
            atual[pmid] = {"citacoes": n, "fonte": "OpenAlex", "doi": p["doi"], "consultado_em": hoje}
            ok.append(pmid)
        time.sleep(0.15)
    METRICAS.write_text(json.dumps(dict(sorted(atual.items())), ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
    return {"arquivo": str(METRICAS), "atualizados": len(ok), "sem_citacao": sem}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--todos", action="store_true")
    args = ap.parse_args()
    print(json.dumps(atualizar(args.todos), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
