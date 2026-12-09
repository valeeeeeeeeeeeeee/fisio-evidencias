"""Caminhos, estado dos papers e acesso HTTP compartilhados pelos scripts."""
from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

import yaml

try:                      # Mac/Linux
    import fcntl
except ImportError:       # Windows
    fcntl = None
    import msvcrt

# Saída em UTF-8 também no terminal do Windows (acentos nos relatórios).
for _fluxo in (sys.stdout, sys.stderr):
    if hasattr(_fluxo, "reconfigure"):
        _fluxo.reconfigure(encoding="utf-8", errors="replace")

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "data"
PAPERS = DADOS / "papers.jsonl"
ATIVIDADE = DADOS / "atividade.jsonl"   # início/fim de trabalho dos agentes (para o painel)
TEXTOS = DADOS / "textos"
EXTRACOES = DADOS / "extracoes"
VERIFICACOES = DADOS / "verificacoes"
CHECAGENS = DADOS / "checagens"
RESUMOS = DADOS / "resumos"
CRITERIOS = RAIZ / "config" / "criterios.yaml"
SCHEMAS = RAIZ / "schemas"

STATUS = [
    "encontrado", "triado", "excluido_triagem",
    "extraido", "excluido_revisao",
    "verificado_ok", "verificado_ressalvas", "reprovado",
    "sem_recomendacao", "resumido",
    "aprovado_humano", "rejeitado_humano", "na_planilha",
]

# De cada status, para quais o paper pode ir (fluxo do AGENTS.md). Qualquer outra mudança é recusada.
TRANSICOES = {
    "encontrado": {"triado", "excluido_triagem"},
    "triado": {"extraido", "excluido_revisao"},
    "excluido_triagem": set(),
    "excluido_revisao": set(),
    "extraido": {"verificado_ok", "verificado_ressalvas", "reprovado"},
    "verificado_ok": {"sem_recomendacao", "resumido", "triado"},
    "verificado_ressalvas": {"sem_recomendacao", "resumido", "triado"},
    # reprovado: volta a 'triado' para refazer a extração; se elegível (só qualidade), segue para resumo
    "reprovado": {"triado", "sem_recomendacao", "resumido"},
    # sem_recomendacao: reaberto se o critério mudar (volta ao veredito do verificador)
    "sem_recomendacao": {"verificado_ok", "verificado_ressalvas", "reprovado"},
    "resumido": {"aprovado_humano", "rejeitado_humano"},
    "aprovado_humano": {"na_planilha", "rejeitado_humano"},
    "na_planilha": {"rejeitado_humano"},
    "rejeitado_humano": set(),
}
# Status que só a decisão humana grava, pelo subcomando indicado de scripts/estado.py.
SO_POR_COMANDO = {"aprovado_humano": "aprovar", "rejeitado_humano": "rejeitar"}
# `estado.py reabrir` devolve um paper já processado a 'triado' para refazer a extração (ex.: regra nova).
# Sai da planilha até ser reaprovado no /aprovar.
REABRIVEIS = {"verificado_ok", "verificado_ressalvas", "reprovado", "sem_recomendacao", "resumido",
              "aprovado_humano", "na_planilha"}

# `estado.py reverificar` devolve um paper já processado a 'extraido' para refazer só a verificação (regras novas
# da verificação; a extração continua válida). Sai da planilha até ser reaprovado no /aprovar.

# `estado.py sem-texto` tira do fluxo (→ excluido_revisao) um paper já processado que só tem o abstract,
# quando config/criterios.yaml → texto_completo.obrigatorio. Sai da planilha.
SEM_TEXTO_EXCLUIVEIS = {"triado", "extraido"} | REABRIVEIS
MOTIVO_SEM_TEXTO = "sem texto completo de acesso aberto (só abstract)"

USER_AGENT = "fisio-evidencias/0.1 (pipeline de pesquisa em fisioterapia)"


def agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def carregar_criterios(caminho: Path = CRITERIOS) -> dict:
    return yaml.safe_load(caminho.read_text(encoding="utf-8"))


def exige_texto_completo() -> bool:
    return bool((carregar_criterios().get("texto_completo") or {}).get("obrigatorio"))


# ---------------------------------------------------------------- estado

@contextmanager
def _trava():
    """Trava de arquivo: subagentes em paralelo podem gravar o estado ao mesmo tempo."""
    PAPERS.parent.mkdir(parents=True, exist_ok=True)
    with open(PAPERS.with_suffix(".lock"), "a+") as f:
        if fcntl:
            fcntl.flock(f, fcntl.LOCK_EX)
        else:
            f.seek(0)
            while True:
                try:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    time.sleep(0.05)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(f, fcntl.LOCK_UN)
            else:
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def ler_papers() -> dict[str, dict]:
    if not PAPERS.exists():
        return {}
    papers = {}
    for linha in PAPERS.read_text(encoding="utf-8").splitlines():
        if linha.strip():
            p = json.loads(linha)
            papers[p["pmid"]] = p
    return papers


def _gravar(papers: dict[str, dict]) -> None:
    tmp = PAPERS.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        for p in sorted(papers.values(), key=lambda p: int(p["pmid"])):
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    # No Windows, o OneDrive (ou um antivírus) às vezes trava o arquivo por instantes: tenta de novo.
    for tentativa in range(10):
        try:
            tmp.replace(PAPERS)
            return
        except PermissionError:
            if tentativa == 9:
                raise
            time.sleep(0.5 * (tentativa + 1))


def adicionar_papers(novos: list[dict]) -> list[str]:
    """Adiciona papers que ainda não existem. Devolve os PMIDs adicionados."""
    with _trava():
        papers = ler_papers()
        adicionados = []
        for p in novos:
            if p["pmid"] in papers:
                continue
            p.setdefault("status", "encontrado")
            p.setdefault("historico", [{"status": p["status"], "quando": agora()}])
            papers[p["pmid"]] = p
            adicionados.append(p["pmid"])
        _gravar(papers)
    return adicionados


def atualizar_paper(pmid: str, status: str | None = None, motivo: str | None = None,
                    comando: str | None = None, **campos) -> dict:
    """Atualiza um paper. Mudança de status só segue TRANSICOES; aprovar/rejeitar só pelo próprio comando."""
    if status is not None and status not in STATUS:
        raise ValueError(f"status inválido: {status}. Válidos: {', '.join(STATUS)}")
    if status in SO_POR_COMANDO and comando != SO_POR_COMANDO[status]:
        raise PermissionError(f"'{status}' é decisão do usuário: só `estado.py {SO_POR_COMANDO[status]}` grava esse status")
    with _trava():
        papers = ler_papers()
        if pmid not in papers:
            raise KeyError(f"PMID {pmid} não está em {PAPERS.name}")
        p = papers[pmid]
        reabrindo = ((comando == "reabrir" and status == "triado") or (comando == "reverificar" and status == "extraido"))             and p["status"] in REABRIVEIS
        sem_texto = (comando == "sem-texto" and status == "excluido_revisao"
                     and p["status"] in SEM_TEXTO_EXCLUIVEIS)
        if sem_texto and p.get("fonte_texto") != "abstract":
            raise ValueError(f"{pmid}: fonte_texto = {p.get('fonte_texto')!r}; `sem-texto` só exclui papers com "
                             "fonte_texto 'abstract' (rode obter_texto.py antes)")
        if status == "extraido" and exige_texto_completo() and p.get("fonte_texto") != "texto_completo":
            raise ValueError(f"{pmid}: sem texto completo (fonte_texto = {p.get('fonte_texto')!r}); "
                             "config/criterios.yaml → texto_completo.obrigatorio: marque excluido_revisao")
        if status is not None and not (reabrindo or sem_texto) and status not in TRANSICOES[p["status"]]:
            permitidos = ", ".join(sorted(TRANSICOES[p["status"]])) or "nenhum (status final)"
            raise ValueError(f"{pmid}: transição '{p['status']}' → '{status}' não permitida. "
                             f"De '{p['status']}' só pode ir para: {permitidos}")
        p.update(campos)
        if status is not None:
            p["status"] = status
            evento = {"status": status, "quando": agora()}
            if motivo:
                evento["motivo"] = motivo
            p.setdefault("historico", []).append(evento)
        _gravar(papers)
    return p


def registrar_atividade(pmid: str, agente: str, acao: str = "inicio", etapa: str | None = None) -> None:
    """Anota que um agente começou (ou terminou) um trabalho. Só alimenta o painel; não muda status."""
    evento = {"quando": agora(), "pmid": pmid, "agente": agente, "acao": acao}
    if etapa:
        evento["etapa"] = etapa
    with _trava():
        with open(ATIVIDADE, "a", encoding="utf-8") as f:
            f.write(json.dumps(evento, ensure_ascii=False) + "\n")


def ler_atividade() -> list[dict]:
    if not ATIVIDADE.exists():
        return []
    eventos = []
    for linha in ATIVIDADE.read_text(encoding="utf-8").splitlines():
        try:
            eventos.append(json.loads(linha))
        except json.JSONDecodeError:
            continue
    return eventos


# ---------------------------------------------------------------- HTTP

def sessao_http():
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry

    s = requests.Session()
    s.headers["User-Agent"] = USER_AGENT
    retry = Retry(total=4, backoff_factor=1.5, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET"])
    s.mount("https://", HTTPAdapter(max_retries=retry))
    return s


_ultima_chamada_ncbi = 0.0


def pausa_ncbi() -> None:
    """NCBI permite 3 req/s sem chave (10 com NCBI_API_KEY)."""
    global _ultima_chamada_ncbi
    intervalo = 0.11 if os.environ.get("NCBI_API_KEY") else 0.35
    espera = _ultima_chamada_ncbi + intervalo - time.monotonic()
    if espera > 0:
        time.sleep(espera)
    _ultima_chamada_ncbi = time.monotonic()


def params_ncbi(**extra) -> dict:
    p = {"tool": "fisio-evidencias", **extra}
    if os.environ.get("NCBI_API_KEY"):
        p["api_key"] = os.environ["NCBI_API_KEY"]
    return p


def imprimir_json(obj) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))
