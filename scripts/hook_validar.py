#!/usr/bin/env python3
"""Hook PostToolUse do Claude Code: valida na hora toda extração, verificação ou resumo gravado.

Recebe no stdin o JSON do hook. Se o arquivo gravado for data/extracoes/<PMID>.json,
data/verificacoes/<PMID>.json ou data/resumos/<PMID>.md, roda validar.py. Com erros, sai com
código 2 e os erros no stderr: o Claude Code devolve isso ao agente, que precisa corrigir.
Configurado em .claude/settings.json.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

ALVOS = [
    (re.compile(r"data[\\/]extracoes[\\/](\d+)\.json$"), "extracao"),
    (re.compile(r"data[\\/]verificacoes[\\/](\d+)\.json$"), "verificacao"),
    (re.compile(r"data[\\/]resumos[\\/](\d+)\.md$"), "resumo"),
]


def main() -> int:
    sys.stderr.reconfigure(encoding="utf-8")
    try:
        evento = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    caminho = (evento.get("tool_input") or {}).get("file_path") or ""
    for padrao, tipo in ALVOS:
        m = padrao.search(caminho)
        if not m:
            continue
        import validar  # só importa quando o arquivo interessa (o hook roda em toda gravação)
        pmid = m.group(1)
        erros = validar.validar(tipo, pmid)
        if erros:
            print(f"validar.py {tipo} {pmid} encontrou {len(erros)} erro(s); corrija antes de marcar o status:",
                  file=sys.stderr)
            for e in erros:
                print(f"- {e}", file=sys.stderr)
            return 2
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
