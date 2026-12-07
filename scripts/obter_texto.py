#!/usr/bin/env python3
"""Obtém o texto de um paper e grava em data/textos/<PMID>.txt.

Texto completo só para artigos de acesso aberto (Europe PMC, subconjunto OA). Nos demais,
usa título + abstract e registra fonte_texto = "abstract".

Uso: python3 scripts/obter_texto.py PMID [PMID ...]
"""
from __future__ import annotations

import sys
import xml.etree.ElementTree as ET

from comum import TEXTOS, atualizar_paper, imprimir_json, ler_papers, sessao_http

EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"


def _limpo(el) -> str:
    return " ".join("".join(el.itertext()).split())


def jats_para_texto(xml: str) -> str:
    """Converte JATS (Europe PMC) em texto: seções, parágrafos e tabelas. Ignora referências."""
    raiz = ET.fromstring(xml)
    linhas: list[str] = []

    titulo = raiz.find(".//article-meta/title-group/article-title")
    if titulo is not None:
        linhas += [f"# {_limpo(titulo)}", ""]
    resumo = raiz.find(".//article-meta/abstract")
    if resumo is not None:
        linhas += ["## Abstract"] + [_limpo(p) for p in resumo.iter("p")] + [""]

    def percorrer(el, nivel: int) -> None:
        for filho in el:
            tag = filho.tag
            if tag == "sec":
                t = filho.find("title")
                if t is not None:
                    linhas.extend(["", f"{'#' * min(nivel, 6)} {_limpo(t)}"])
                percorrer(filho, nivel + 1)
            elif tag == "p":
                # parágrafos podem conter tabelas/figuras aninhadas; o texto corrido basta
                linhas.append(_limpo(filho))
            elif tag in ("table-wrap", "boxed-text"):
                rotulo = filho.findtext("label") or ""
                legenda = filho.find("caption")
                linhas.extend(["", f"[Tabela] {rotulo} {_limpo(legenda) if legenda is not None else ''}".strip()])
                for tr in filho.iter("tr"):
                    celulas = [_limpo(c) for c in tr if c.tag in ("td", "th")]
                    linhas.append(" | ".join(celulas))
                for nota in filho.iter("table-wrap-foot"):
                    linhas.append(_limpo(nota))
            elif tag in ("list",):
                for item in filho.iter("list-item"):
                    linhas.append(f"- {_limpo(item)}")
            elif tag not in ("title", "ref-list", "fig"):
                percorrer(filho, nivel)

    corpo = raiz.find("body")
    if corpo is not None:
        percorrer(corpo, 2)
    # Agradecimentos, financiamento e conflitos de interesse ficam em <back>; o verificador precisa deles.
    back = raiz.find("back")
    if back is not None:
        for sec in list(back.iter("sec")) + list(back.iter("ack")) + list(back.iter("fn-group")):
            linhas.extend(["", _limpo(sec)])
    for fs in raiz.iter("funding-statement"):
        linhas.extend(["", f"Funding: {_limpo(fs)}"])
    return "\n".join(l for l in linhas if l is not None).strip() + "\n"


def obter(pmid: str, paper: dict, http) -> dict:
    TEXTOS.mkdir(parents=True, exist_ok=True)
    destino = TEXTOS / f"{pmid}.txt"
    fonte = "abstract"
    texto = None
    if paper.get("pmcid"):
        r = http.get(f"{EUROPEPMC}/{paper['pmcid']}/fullTextXML", timeout=60)
        if r.status_code == 200 and r.text.strip().startswith("<"):
            try:
                texto = jats_para_texto(r.text)
                fonte = "texto_completo"
            except ET.ParseError:
                texto = None
    if texto is None or len(texto) < 2000:  # texto curto demais = provavelmente sem corpo
        texto = f"# {paper['titulo']}\n\n## Abstract\n{paper.get('abstract') or '(sem abstract)'}\n"
        fonte = "abstract"
    destino.write_text(texto, encoding="utf-8")
    atualizar_paper(pmid, fonte_texto=fonte)
    return {"pmid": pmid, "fonte_texto": fonte, "arquivo": str(destino), "caracteres": len(texto)}


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    papers = ler_papers()
    http = sessao_http()
    saida = []
    for pmid in sys.argv[1:]:
        if pmid not in papers:
            saida.append({"pmid": pmid, "erro": "PMID não registrado"})
            continue
        saida.append(obter(pmid, papers[pmid], http))
    imprimir_json(saida)
    return 0 if all("erro" not in s for s in saida) else 1


if __name__ == "__main__":
    sys.exit(main())
