#!/usr/bin/env python3
"""Painel ao vivo do pipeline: quantos papers em cada etapa, o que cada agente está fazendo
e os últimos eventos. Só lê arquivos (data/papers.jsonl e data/atividade.jsonl); não gasta tokens.

Uso (deixe num terminal ao lado do Claude Code):
  python3 scripts/painel.py               # atualiza a cada 2 s; Ctrl+C para sair
  python3 scripts/painel.py --intervalo 5
  python3 scripts/painel.py --uma-vez     # imprime uma vez e sai

Windows Terminal: Alt+Shift+D divide a tela. tmux: Ctrl+B depois %.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
import time
from datetime import datetime, timedelta, timezone

from comum import ler_atividade, ler_papers

AGENTES = ["buscador", "revisor", "verificador", "resumidor"]

# Quem produz cada status (para atribuir os eventos do histórico a um agente).
AUTOR_STATUS = {
    "encontrado": "buscador", "triado": "buscador", "excluido_triagem": "buscador",
    "extraido": "revisor", "excluido_revisao": "revisor",
    "verificado_ok": "verificador", "verificado_ressalvas": "verificador", "reprovado": "verificador",
    "sem_recomendacao": "orquestrador", "resumido": "resumidor",
    "aprovado_humano": "você", "rejeitado_humano": "você", "na_planilha": "planilha",
}

# Funil na ordem do fluxo: (rótulo, status que contam nele).
FUNIL = [
    ("Encontrados, aguardando triagem", ["encontrado"]),
    ("Triados, aguardando revisor", ["triado"]),
    ("Extraídos, aguardando verificador", ["extraido"]),
    ("Verificados, aguardando resumo", ["verificado_ok", "verificado_ressalvas"]),
    ("Resumidos, aguardando VOCÊ (/aprovar)", ["resumido"]),
    ("Aprovados, aguardando planilha", ["aprovado_humano"]),
    ("Na planilha", ["na_planilha"]),
]
DESCARTES = [
    ("excluídos na triagem", "excluido_triagem"), ("excluídos na revisão", "excluido_revisao"),
    ("reprovados pelo verificador", "reprovado"), ("sem recomendação", "sem_recomendacao"),
    ("rejeitados por você", "rejeitado_humano"),
]

# Trabalho iniciado há mais tempo que isso sem terminar é considerado abandonado (sessão fechada, erro).
LIMITE_ATIVO = timedelta(minutes=45)

COR = {"verde": "32", "amarelo": "33", "vermelho": "31", "ciano": "36", "cinza": "90", "negrito": "1"}
_usar_cor = True


def c(texto: str, cor: str) -> str:
    return f"\033[{COR[cor]}m{texto}\033[0m" if _usar_cor else texto


def _dt(iso: str) -> datetime:
    d = datetime.fromisoformat(iso)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _hora(iso: str) -> str:
    return _dt(iso).astimezone().strftime("%d/%m %H:%M")


def _duracao(desde: datetime, agora: datetime) -> str:
    s = int((agora - desde).total_seconds())
    return f"{s // 60} min {s % 60:02d} s" if s >= 60 else f"{s} s"


def eventos_status(papers: dict) -> list[dict]:
    ev = []
    for p in papers.values():
        for h in p.get("historico", []):
            ev.append({"quando": h["quando"], "pmid": p["pmid"], "status": h["status"],
                       "agente": AUTOR_STATUS.get(h["status"], "?"), "motivo": h.get("motivo")})
    return ev


def trabalhos_ativos(atividade: list[dict], ev_status: list[dict], agora: datetime) -> dict[str, list[dict]]:
    """Para cada agente, os trabalhos iniciados que ainda não terminaram.

    Um 'inicio' termina com um 'fim' do mesmo agente e PMID, ou com uma mudança de status
    feita por esse agente nesse PMID depois do início.
    """
    fins = [(e["pmid"], e["agente"], _dt(e["quando"])) for e in atividade if e.get("acao") == "fim"]
    fins += [(e["pmid"], e["agente"], _dt(e["quando"])) for e in ev_status]
    ultimo_inicio: dict[tuple[str, str], dict] = {}
    for e in atividade:
        if e.get("acao") == "inicio":
            ultimo_inicio[(e["pmid"], e["agente"])] = e
    ativos: dict[str, list[dict]] = {a: [] for a in AGENTES}
    for (pmid, agente), e in ultimo_inicio.items():
        t = _dt(e["quando"])
        if agora - t > LIMITE_ATIVO:
            continue
        if any(fp == pmid and fa == agente and ft >= t for fp, fa, ft in fins):
            continue
        ativos.setdefault(agente, []).append({**e, "desde": t})
    for lista in ativos.values():
        lista.sort(key=lambda x: x["desde"])
    return ativos


def montar(papers: dict, atividade: list[dict], agora: datetime | None = None, largura: int = 100) -> str:
    agora = agora or datetime.now(timezone.utc)
    ev_status = eventos_status(papers)
    contagem: dict[str, int] = {}
    for p in papers.values():
        contagem[p["status"]] = contagem.get(p["status"], 0) + 1
    linhas = []
    titulo = f" FISIO EVIDÊNCIAS: painel do pipeline   {agora.astimezone().strftime('%d/%m/%Y %H:%M:%S')} "
    linhas += [c(titulo, "negrito"), c("─" * min(largura, 78), "cinza")]

    # Agentes
    linhas.append(c("AGENTES", "negrito"))
    ativos = trabalhos_ativos(atividade, ev_status, agora)
    ultimos = {}
    acoes = {"inicio": "começou", "fim": "terminou"}
    for e in sorted(ev_status + [{**a, "status": acoes.get(a.get("acao"), a.get("acao"))} for a in atividade],
                    key=lambda x: x["quando"]):
        ultimos[e["agente"]] = e
    for ag in AGENTES:
        trab = ativos.get(ag, [])
        if trab:
            alvo = ", ".join(
                (t["pmid"] if t["pmid"] != "-" else "busca") + (f" ({t['etapa']})" if t.get("etapa") else "")
                + f" há {_duracao(t['desde'], agora)}" for t in trab)
            linhas.append(f"  {c('●', 'verde')} {ag:<12} {c('trabalhando', 'verde')}: {alvo}")
        else:
            u = ultimos.get(ag)
            alvo_u = "busca" if u and u["pmid"] == "-" else (u or {}).get("pmid")
            info = f"último: {alvo_u} → {u['status']} às {_hora(u['quando'])}" if u else "ainda não rodou"
            linhas.append(f"  {c('○', 'cinza')} {ag:<12} {c('parado', 'cinza')}  {c(info, 'cinza')}")
    linhas.append("")

    # Funil
    linhas.append(c("PAPERS POR ETAPA", "negrito"))
    maior = max([1] + [sum(contagem.get(s, 0) for s in sts) for _, sts in FUNIL])
    for rotulo, sts in FUNIL:
        n = sum(contagem.get(s, 0) for s in sts)
        barra = "█" * round(20 * n / maior) if n else ""
        cor = "amarelo" if "VOCÊ" in rotulo and n else ("ciano" if n else "cinza")
        linhas.append(f"  {rotulo:<40} {c(f'{n:>3}', cor)} {c(barra, cor)}")
    desc = [f"{contagem[s]} {r}" for r, s in DESCARTES if contagem.get(s)]
    linhas.append(c("  Fora: " + (" · ".join(desc) if desc else "nenhum"), "cinza"))
    linhas.append(f"  Total: {len(papers)} papers")
    linhas.append("")

    # Aguardando você
    pendentes = [p for p in papers.values() if p["status"] == "resumido"]
    if pendentes:
        linhas.append(c(f"AGUARDANDO SUA APROVAÇÃO ({len(pendentes)}): responda /aprovar", "amarelo"))
        for p in pendentes[:5]:
            linhas.append(f"  {p['pmid']}  {p.get('titulo', '')[:largura - 14]}")
        if len(pendentes) > 5:
            linhas.append(f"  … e mais {len(pendentes) - 5}")
        linhas.append("")

    # Últimos eventos
    linhas.append(c("ÚLTIMOS EVENTOS", "negrito"))
    todos = ev_status + [{"quando": a["quando"], "pmid": a["pmid"], "agente": a["agente"],
                          "status": "começou" if a.get("acao") == "inicio" else "terminou",
                          "motivo": a.get("etapa")} for a in atividade]
    todos.sort(key=lambda x: x["quando"], reverse=True)
    for e in todos[:10]:
        cor = {"reprovado": "vermelho", "excluido_triagem": "cinza", "excluido_revisao": "cinza",
               "verificado_ok": "verde", "resumido": "amarelo", "começou": "ciano"}.get(e["status"], "")
        st = c(e["status"], cor) if cor else e["status"]
        motivo = f"  {c(e['motivo'][:largura - 55], 'cinza')}" if e.get("motivo") else ""
        pmid = e["pmid"] if e["pmid"] != "-" else "busca"
        linhas.append(f"  {_hora(e['quando'])}  {e['agente']:<12} {pmid:<9} {st}{motivo}")
    if not todos:
        linhas.append(c("  nenhum evento ainda: rode /pipeline", "cinza"))
    linhas.append("")
    linhas.append(c("Ctrl+C para sair", "cinza"))
    return "\n".join(linhas)


def main() -> int:
    global _usar_cor
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--intervalo", type=float, default=2.0, help="segundos entre atualizações (padrão 2)")
    ap.add_argument("--uma-vez", action="store_true", help="imprime uma vez e sai")
    ap.add_argument("--sem-cor", action="store_true")
    args = ap.parse_args()
    _usar_cor = not args.sem_cor and sys.stdout.isatty()
    if os.name == "nt":
        os.system("")  # liga as cores ANSI no console do Windows

    if args.uma_vez:
        print(montar(ler_papers(), ler_atividade(), largura=shutil.get_terminal_size().columns))
        return 0
    # Tela alternativa (como o top/less): cada quadro substitui o anterior e nada vai para o histórico.
    sys.stdout.write("\033[?1049h\033[?25l")
    try:
        while True:
            tamanho = shutil.get_terminal_size()
            try:
                tela = montar(ler_papers(), ler_atividade(), largura=tamanho.columns)
            except Exception as erro:  # arquivo sendo gravado no meio da leitura: tenta de novo
                tela = f"(lendo os dados… {erro})"
            sys.stdout.write("\033[H\033[2J" + caber(tela, tamanho.lines))
            sys.stdout.flush()
            time.sleep(args.intervalo)
    except KeyboardInterrupt:
        pass
    finally:
        sys.stdout.write("\033[?25h\033[?1049l")
        sys.stdout.flush()
    return 0


def caber(tela: str, altura: int) -> str:
    """Corta a tela para caber na altura do terminal; se passar, o terminal rola e o topo se repete."""
    linhas = tela.split("\n")
    if len(linhas) <= altura - 1:
        return tela
    return "\n".join(linhas[:max(altura - 2, 1)] + [c("… (aumente o terminal para ver o resto)", "cinza")])


if __name__ == "__main__":
    sys.exit(main())
