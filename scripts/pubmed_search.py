#!/usr/bin/env python3
"""Busca papers no PubMed conforme config/criterios.yaml e registra os novos em data/papers.jsonl.

Uso:
  python3 scripts/pubmed_search.py                     # todas as condições ativas
  python3 scripts/pubmed_search.py --condicao lca --max 5
  python3 scripts/pubmed_search.py --mostrar-query     # só imprime as queries, sem buscar
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from datetime import date

from comum import (adicionar_papers, agora, carregar_criterios, imprimir_json, ler_papers,
                   params_ncbi, pausa_ncbi, sessao_http)

EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
TIPOS_REVISAO = ["Systematic Review", "Meta-Analysis"]
MAX_PAGINAS = 20  # teto de segurança da paginação por consulta


def montar_query(cond: dict, busca: dict, hoje: date | None = None, tipos: list[str] | None = None) -> str:
    hoje = hoje or date.today()
    termos_cond = [f'"{t}"[MeSH Terms]' for t in cond.get("termos_mesh", [])]
    termos_cond += [f'"{t}"[Title/Abstract]' for t in cond.get("termos_livres", [])]
    interv = " OR ".join(busca["termos_intervencao"])
    tipos = " OR ".join(f'"{t}"[Publication Type]' for t in (tipos or busca["tipos_estudo"]))
    ano_ini = hoje.year - busca["anos"]
    partes = [
        f"({' OR '.join(termos_cond)})",
        f"({interv})",
        f"({tipos})",
        f'("{ano_ini}/01/01"[Date - Publication] : "3000"[Date - Publication])',
        f'{busca.get("idioma", "English")}[Language]',
        # exclui estudos só em animais sem perder papers recentes ainda sem MeSH:
        "NOT (animals[MeSH Terms] NOT humans[MeSH Terms])",
    ]
    return " AND ".join(partes[:-1]) + " " + partes[-1]


def _texto(el) -> str:
    return " ".join("".join(el.itertext()).split()) if el is not None else ""


def parse_pubmed_xml(xml: str) -> list[dict]:
    raiz = ET.fromstring(xml)
    papers = []
    for art in raiz.findall("PubmedArticle"):
        mc = art.find("MedlineCitation")
        a = mc.find("Article")
        ids = {i.get("IdType"): (i.text or "").strip()
               for i in art.findall("PubmedData/ArticleIdList/ArticleId")}
        doi = ids.get("doi") or next(
            (e.text for e in a.findall("ELocationID") if e.get("EIdType") == "doi"), None)

        partes_abs = []
        for t in a.findall("Abstract/AbstractText"):
            rotulo = t.get("Label")
            partes_abs.append(f"{rotulo}: {_texto(t)}" if rotulo else _texto(t))

        ano = (a.findtext("Journal/JournalIssue/PubDate/Year")
               or (a.findtext("Journal/JournalIssue/PubDate/MedlineDate") or "")[:4]
               or a.findtext("ArticleDate/Year"))

        autores = a.findall("AuthorList/Author")
        primeiro = ((autores[0].findtext("LastName") or autores[0].findtext("CollectiveName"))
                    if autores else "")
        autor_txt = f"{primeiro} et al." if len(autores) > 1 else (primeiro or "")

        alertas = []
        for c in mc.findall("CommentsCorrectionsList/CommentsCorrections"):
            tipo = c.get("RefType")
            if tipo in ("RetractionIn", "ExpressionOfConcernIn", "RetractionOf"):
                alertas.append({"tipo": tipo, "ref": _texto(c.find("RefSource"))})
        tipos = [_texto(t) for t in a.findall("PublicationTypeList/PublicationType")]
        if "Retracted Publication" in tipos and not any(x["tipo"] == "RetractionIn" for x in alertas):
            alertas.append({"tipo": "RetractionIn", "ref": "PublicationType"})

        papers.append({
            "pmid": mc.findtext("PMID"),
            "doi": doi,
            "pmcid": ids.get("pmc"),
            "titulo": _texto(a.find("ArticleTitle")),
            "abstract": "\n".join(partes_abs),
            "autores": autor_txt,
            "ano": int(ano) if ano and ano.isdigit() else None,
            "revista": a.findtext("Journal/Title"),
            "issn": a.findtext("Journal/ISSN"),
            "tipos_publicacao": tipos,
            "status_medline": mc.get("Status"),
            "alertas_pubmed": alertas,
        })
    return papers


def pmids_novos(query: str, ordem: str, maximo: int, ja_vistos: set[str], http) -> list[str]:
    """Pagina o esearch (retstart) até achar `maximo` PMIDs ainda não vistos ou acabar o resultado."""
    novos: list[str] = []
    pagina = max(20, maximo * 5)
    for n in range(MAX_PAGINAS):
        pausa_ncbi()
        r = http.get(f"{EUTILS}/esearch.fcgi", timeout=30, params=params_ncbi(
            db="pubmed", term=query, retmode="json", retmax=pagina, retstart=n * pagina,
            sort="pub_date" if ordem == "recentes" else "relevance"))
        r.raise_for_status()
        res = r.json()["esearchresult"]
        for p in res["idlist"]:
            if p not in ja_vistos and p not in novos:
                novos.append(p)
        if len(novos) >= maximo or (n + 1) * pagina >= int(res.get("count", 0)) or not res["idlist"]:
            break
    return novos[:maximo]


def buscar(cond: dict, busca: dict, maximo: int, ja_vistos: set[str], http) -> tuple[str, list[dict]]:
    """Revisões primeiro (se busca.priorizar_revisoes), depois os demais tipos, até `maximo` novos."""
    ordem = busca.get("ordem", "recentes")
    rodadas = []
    if busca.get("priorizar_revisoes"):
        revisoes = [t for t in busca["tipos_estudo"] if t in TIPOS_REVISAO]
        if revisoes:
            rodadas.append(montar_query(cond, busca, tipos=revisoes))
    rodadas.append(montar_query(cond, busca))
    pmids: list[str] = []
    for query in rodadas:
        pmids += pmids_novos(query, ordem, maximo - len(pmids), ja_vistos | set(pmids), http)
        if len(pmids) >= maximo:
            break
    query = rodadas[-1]
    if not pmids:
        return query, []
    pausa_ncbi()
    r = http.get(f"{EUTILS}/efetch.fcgi", timeout=60,
                 params=params_ncbi(db="pubmed", id=",".join(pmids), retmode="xml"))
    r.raise_for_status()
    novos = parse_pubmed_xml(r.text)
    for p in novos:
        p["condicao"] = cond["id"]
        p["encontrado_em"] = agora()
    return query, novos


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--condicao", help="id da condição (padrão: todas as ativas)")
    ap.add_argument("--max", type=int, help="máximo de papers novos por condição")
    ap.add_argument("--mostrar-query", action="store_true")
    args = ap.parse_args()

    crit = carregar_criterios()
    condicoes = [c for c in crit["escopo"]["condicoes"]
                 if (c["id"] == args.condicao if args.condicao else c.get("ativo"))]
    if not condicoes:
        print(f"Condição não encontrada ou nenhuma ativa: {args.condicao}", file=sys.stderr)
        return 2
    busca = crit["busca"]
    maximo = args.max or busca["max_por_condicao"]

    if args.mostrar_query:
        for c in condicoes:
            print(f"# {c['id']}\n{montar_query(c, busca)}\n")
        return 0

    http = sessao_http()
    vistos = set(ler_papers())
    relatorio = []
    for c in condicoes:
        query, novos = buscar(c, busca, maximo, vistos, http)
        adicionados = adicionar_papers(novos)
        vistos.update(adicionados)
        relatorio.append({"condicao": c["id"], "novos": len(adicionados), "pmids": adicionados,
                          "query": query})
    imprimir_json(relatorio)
    return 0


if __name__ == "__main__":
    sys.exit(main())
