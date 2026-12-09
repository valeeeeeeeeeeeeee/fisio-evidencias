#!/usr/bin/env python3
"""Checagens de integridade de um paper, feitas por código (sem julgamento da IA).

- Retratação / expressão de preocupação: PubMed (CommentsCorrections) + Crossref (filter=updates:DOI)
- DOI existe no Crossref e o título bate com o PubMed
- Revista indexada no MEDLINE
- Registro do ensaio (NCT, ISRCTN, ACTRN, ChiCTR, ReBEC, PROSPERO...) e, para NCT, se existe no ClinicalTrials.gov
  e se o registro é retrospectivo (primeiro envio depois do início do estudo)

Grava data/checagens/<PMID>.integridade.json e imprime o resultado.
Uso: python3 scripts/checar_integridade.py PMID [PMID ...]
"""
from __future__ import annotations

import difflib
import json
import re
import sys
from datetime import date
from urllib.parse import quote

from comum import CHECAGENS, TEXTOS, agora, imprimir_json, ler_papers, sessao_http

CROSSREF = "https://api.crossref.org"
CTGOV = "https://clinicaltrials.gov/api/v2/studies"

PADROES_REGISTRO = {
    "ClinicalTrials.gov": r"\bNCT\d{8}\b",
    "ISRCTN": r"\bISRCTN\d{8}\b",
    "ANZCTR": r"\bACTRN\d{14}\b",
    "ChiCTR": r"\bChiCTR[-\w]{6,}\b",
    "ReBEC": r"\bRBR-\w{6,8}\b",
    "PROSPERO": r"\bCRD\d{8,14}\b",
    "DRKS": r"\bDRKS\d{8}\b",
    "IRCT": r"\bIRCT\d{6,}\w*\b",
    "CTRI": r"\bCTRI/\d{4}/\d{2,3}/\d{5,6}\b",
}


def achar_registros(texto: str) -> list[dict]:
    achados = []
    for registro, padrao in PADROES_REGISTRO.items():
        for m in sorted(set(re.findall(padrao, texto))):
            achados.append({"registro": registro, "id": m})
    return achados


def data_parcial(s: str | None) -> date | None:
    """'2024-09-15', '2024-09' ou '2024' → date; parte que falta conta como o primeiro dia (do mês/ano)."""
    m = re.fullmatch(r"\s*(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?\s*", s or "")
    if not m:
        return None
    return date(int(m.group(1)), int(m.group(2) or 1), int(m.group(3) or 1))


def ressalvas_registro(registros: list[dict]) -> list[str]:
    """Registro retrospectivo: NCT com primeiro envio posterior ao início do estudo."""
    ressalvas = []
    for reg in registros:
        if reg.get("registro") != "ClinicalTrials.gov":
            continue
        envio, inicio = data_parcial(reg.get("primeiro_envio")), data_parcial(reg.get("data_inicio"))
        if envio and inicio and envio > inicio:
            ressalvas.append(f"registro retrospectivo ({reg['id']}): primeiro envio {reg['primeiro_envio']}, "
                             f"início do estudo {reg['data_inicio']}")
    return ressalvas


def _similaridade(a: str, b: str) -> float:
    norm = lambda s: re.sub(r"[^a-z0-9 ]", "", (s or "").lower())
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def checar(paper: dict, http) -> dict:
    res: dict = {"pmid": paper["pmid"], "doi": paper.get("doi"), "quando": agora(),
                 "bloqueios": [], "ressalvas": [], "checagens": {}}
    ch = res["checagens"]

    # 1. PubMed
    alertas = paper.get("alertas_pubmed") or []
    ch["pubmed_alertas"] = alertas
    for a in alertas:
        if a["tipo"] in ("RetractionIn", "ExpressionOfConcernIn"):
            res["bloqueios"].append(f"PubMed indica {a['tipo']}: {a['ref']}")

    # 2. Crossref
    doi = paper.get("doi")
    if not doi:
        res["ressalvas"].append("Paper sem DOI: não foi possível checar no Crossref")
        ch["crossref"] = None
    else:
        r = http.get(f"{CROSSREF}/works/{quote(doi, safe='/')}", timeout=30)
        if r.status_code == 404:
            res["bloqueios"].append(f"DOI {doi} não existe no Crossref")
            ch["crossref"] = {"existe": False}
        else:
            r.raise_for_status()
            msg = r.json()["message"]
            titulo_cr = (msg.get("title") or [""])[0]
            sim = round(_similaridade(titulo_cr, paper.get("titulo", "")), 2)
            ch["crossref"] = {"existe": True, "titulo": titulo_cr, "similaridade_titulo": sim,
                              "revista": (msg.get("container-title") or [None])[0],
                              "editora": msg.get("publisher")}
            if sim < 0.8:
                res["bloqueios"].append(
                    f"Título no Crossref difere do PubMed (similaridade {sim}): possível DOI errado")
        # Notas que atualizam este DOI (retratação, expressão de preocupação, correção)
        r = http.get(f"{CROSSREF}/works", timeout=30,
                     params={"filter": f"updates:{doi}", "rows": 20})
        notas = []
        if r.ok:
            for item in r.json()["message"].get("items", []):
                for upd in item.get("update-to", []):
                    if upd.get("DOI", "").lower() == doi.lower():
                        notas.append({"tipo": upd.get("type"), "doi_nota": item.get("DOI")})
        ch["crossref_atualizacoes"] = notas
        for n in notas:
            tipo = (n["tipo"] or "").lower()
            if "retraction" in tipo or "withdrawal" in tipo or "removal" in tipo:
                res["bloqueios"].append(f"Crossref: {n['tipo']} ({n['doi_nota']})")
            elif "concern" in tipo:
                res["bloqueios"].append(f"Crossref: expressão de preocupação ({n['doi_nota']})")
            elif "correction" in tipo or "erratum" in tipo:
                res["ressalvas"].append(f"Crossref: há correção publicada ({n['doi_nota']}); conferir se afeta os dados")

    # 3. MEDLINE
    ch["status_medline"] = paper.get("status_medline")
    if paper.get("status_medline") != "MEDLINE":
        res["ressalvas"].append(f"Revista/registro fora do MEDLINE (status: {paper.get('status_medline')})")

    # 4. Registro do ensaio
    arq = TEXTOS / f"{paper['pmid']}.txt"
    texto = arq.read_text(encoding="utf-8") if arq.exists() else (paper.get("abstract") or "")
    registros = achar_registros(texto)
    for reg in registros:
        if reg["registro"] == "ClinicalTrials.gov":
            r = http.get(f"{CTGOV}/{reg['id']}", timeout=30)
            reg["existe"] = r.status_code == 200
            if r.ok:
                st = r.json().get("protocolSection", {}).get("statusModule", {})
                reg["data_inicio"] = (st.get("startDateStruct") or {}).get("date")
                reg["primeiro_envio"] = st.get("studyFirstSubmitDate")
            elif r.status_code == 404:
                res["ressalvas"].append(f"{reg['id']} citado no texto mas não existe no ClinicalTrials.gov")
    ch["registros"] = registros
    res["ressalvas"] += ressalvas_registro(registros)
    ch["texto_usado"] = "texto_completo" if arq.exists() and paper.get("fonte_texto") == "texto_completo" else "abstract"
    eh_ecr = "Randomized Controlled Trial" in (paper.get("tipos_publicacao") or [])
    if eh_ecr and not registros:
        res["ressalvas"].append("ECR sem número de registro encontrado no texto disponível")

    res["resultado"] = "bloqueado" if res["bloqueios"] else ("ressalvas" if res["ressalvas"] else "ok")
    return res


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    papers = ler_papers()
    http = sessao_http()
    CHECAGENS.mkdir(parents=True, exist_ok=True)
    saida = []
    for pmid in sys.argv[1:]:
        if pmid not in papers:
            saida.append({"pmid": pmid, "erro": "PMID não registrado"})
            continue
        res = checar(papers[pmid], http)
        (CHECAGENS / f"{pmid}.integridade.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        saida.append(res)
    imprimir_json(saida)
    return 0


if __name__ == "__main__":
    sys.exit(main())
