#!/usr/bin/env python3
"""Consulta e altera o status dos papers em data/papers.jsonl (única forma de mexer no estado).

Uso:
  python3 scripts/estado.py resumo
  python3 scripts/estado.py listar [--status S ...] [--condicao C] [--json]
  python3 scripts/estado.py marcar PMID STATUS [--motivo "texto"]   # segue TRANSICOES (scripts/comum.py)
  python3 scripts/estado.py aprovar PMID [PMID ...]      # só papers 'resumido'
  python3 scripts/estado.py rejeitar PMID [--motivo "texto"]
  python3 scripts/estado.py reabrir PMID --motivo "texto"   # volta a 'triado' para refazer (sai da planilha)
  python3 scripts/estado.py sem-texto PMID [PMID ...]   # exclui (excluido_revisao) quem só tem abstract
  python3 scripts/estado.py inicio PMID AGENTE [--etapa "texto"]   # avisa o painel (PMID "-" = sem paper)
  python3 scripts/estado.py fim PMID AGENTE                         # idem; marcar status já encerra
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter

from comum import MOTIVO_SEM_TEXTO, REABRIVEIS, SO_POR_COMANDO, STATUS, atualizar_paper, ler_papers, registrar_atividade


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("resumo")
    l = sub.add_parser("listar")
    l.add_argument("--status", nargs="*")
    l.add_argument("--condicao")
    l.add_argument("--json", action="store_true")
    m = sub.add_parser("marcar")
    m.add_argument("pmid")
    m.add_argument("status", choices=[s for s in STATUS if s not in SO_POR_COMANDO])
    m.add_argument("--motivo")
    a = sub.add_parser("aprovar")
    a.add_argument("pmids", nargs="+")
    r = sub.add_parser("rejeitar")
    r.add_argument("pmid")
    r.add_argument("--motivo", required=True)
    ra = sub.add_parser("reabrir")
    ra.add_argument("pmid")
    ra.add_argument("--motivo", required=True)
    st = sub.add_parser("sem-texto")
    st.add_argument("pmids", nargs="+")
    for nome in ("inicio", "fim"):
        x = sub.add_parser(nome)
        x.add_argument("pmid")
        x.add_argument("agente")
        x.add_argument("--etapa")
    args = ap.parse_args()

    if args.cmd in ("inicio", "fim"):
        registrar_atividade(args.pmid, args.agente, args.cmd, args.etapa)
        print(f"{args.agente} {args.cmd}: {args.pmid}")
        return 0

    papers = ler_papers()
    if args.cmd == "resumo":
        cont = Counter(p["status"] for p in papers.values())
        por_cond = Counter((p.get("condicao"), p["status"]) for p in papers.values())
        print(json.dumps({"total": len(papers), "por_status": dict(cont),
                          "por_condicao": {f"{c} / {s}": n for (c, s), n in sorted(por_cond.items())}},
                         ensure_ascii=False, indent=2))
    elif args.cmd == "listar":
        sel = [p for p in papers.values()
               if (not args.status or p["status"] in args.status)
               and (not args.condicao or p.get("condicao") == args.condicao)]
        if args.json:
            print(json.dumps(sel, ensure_ascii=False, indent=2))
        else:
            for p in sel:
                print(f"{p['pmid']}\t{p['status']}\t{p.get('condicao')}\t{p.get('ano')}\t{p['titulo'][:90]}")
    elif args.cmd == "marcar":
        try:
            atualizar_paper(args.pmid, args.status, args.motivo)
        except (ValueError, PermissionError) as e:
            print(f"erro: {e}", file=sys.stderr)
            return 1
        print(f"{args.pmid} → {args.status}")
    elif args.cmd == "aprovar":
        for pmid in args.pmids:
            atual = papers.get(pmid, {}).get("status")
            if atual != "resumido":
                print(f"{pmid}: não aprovado (status atual: {atual}; precisa ser 'resumido')", file=sys.stderr)
                continue
            atualizar_paper(pmid, "aprovado_humano", "aprovado pelo usuário", comando="aprovar")
            print(f"{pmid} → aprovado_humano")
    elif args.cmd == "reabrir":
        atual = papers.get(args.pmid, {}).get("status")
        if atual not in REABRIVEIS:
            print(f"{args.pmid}: não reaberto (status atual: {atual}; reabríveis: {', '.join(sorted(REABRIVEIS))})",
                  file=sys.stderr)
            return 1
        atualizar_paper(args.pmid, "triado", f"reaberto ({atual}): {args.motivo}", comando="reabrir")
        print(f"{args.pmid}: {atual} → triado")
    elif args.cmd == "sem-texto":
        falhas = 0
        for pmid in args.pmids:
            atual = papers.get(pmid, {}).get("status")
            try:
                atualizar_paper(pmid, "excluido_revisao", f"{MOTIVO_SEM_TEXTO} (era {atual})", comando="sem-texto")
            except (ValueError, KeyError) as e:
                print(f"erro: {e}", file=sys.stderr)
                falhas += 1
                continue
            print(f"{pmid}: {atual} → excluido_revisao")
        return 1 if falhas else 0
    elif args.cmd == "rejeitar":
        try:
            atualizar_paper(args.pmid, "rejeitado_humano", args.motivo, comando="rejeitar")
        except ValueError as e:
            print(f"erro: {e}", file=sys.stderr)
            return 1
        print(f"{args.pmid} → rejeitado_humano")
    return 0


if __name__ == "__main__":
    sys.exit(main())
