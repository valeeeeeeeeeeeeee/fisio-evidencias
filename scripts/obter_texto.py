#!/usr/bin/env python3
"""Obtém o texto de um paper e grava em data/textos/<PMID>.txt.

Texto completo só de acesso aberto, nesta ordem:
  1. Europe PMC (JATS, inclui as tabelas do <floats-group>);
  2. Unpaywall: PDF de acesso aberto fora do PMC (precisa da variável UNPAYWALL_EMAIL, um e-mail de
     contato exigido pela API; sem ela, este passo é pulado).
Só conta como texto completo o que passa em `texto_completo_valido` (config/criterios.yaml → texto_completo:
pelo menos N caracteres além do título e do abstract). Nos demais, grava título + abstract e registra
fonte_texto = "abstract": com `texto_completo.obrigatorio`, o paper é excluído na revisão.

Uso: python3 scripts/obter_texto.py PMID [PMID ...]
"""
from __future__ import annotations

import io
import os
import sys
import xml.etree.ElementTree as ET

import requests

from comum import TEXTOS, atualizar_paper, carregar_criterios, imprimir_json, ler_papers, sessao_http

EUROPEPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
UNPAYWALL = "https://api.unpaywall.org/v2"
MIN_CORPO_PADRAO = 5000  # se config/criterios.yaml não definir texto_completo.min_caracteres_corpo


def min_corpo() -> int:
    return int((carregar_criterios().get("texto_completo") or {}).get("min_caracteres_corpo", MIN_CORPO_PADRAO))


def tamanho_corpo(texto: str, paper: dict) -> int:
    """Caracteres do texto além do título e do abstract (o que o abstract sozinho não daria).
    Desconta os dois sempre, mesmo se a fonte os formatar diferente do PubMed: na dúvida, conta a menos."""
    return max(len(texto) - len(paper.get("titulo") or "") - len(paper.get("abstract") or ""), 0)


def texto_completo_valido(texto: str | None, paper: dict) -> bool:
    """Definição de texto completo do projeto (config/criterios.yaml → texto_completo)."""
    return bool(texto) and tamanho_corpo(texto, paper) >= min_corpo()


def _limpo(el) -> str:
    return " ".join("".join(el.itertext()).split())


def _tabela(filho, linhas: list[str]) -> None:
    rotulo = filho.findtext("label") or ""
    legenda = filho.find("caption")
    linhas.extend(["", f"[Tabela] {rotulo} {_limpo(legenda) if legenda is not None else ''}".strip()])
    for tr in filho.iter("tr"):
        celulas = [_limpo(c) for c in tr if c.tag in ("td", "th")]
        linhas.append(" | ".join(celulas))
    for nota in filho.iter("table-wrap-foot"):
        linhas.append(_limpo(nota))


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
                _tabela(filho, linhas)
            elif tag in ("list",):
                for item in filho.iter("list-item"):
                    linhas.append(f"- {_limpo(item)}")
            elif tag not in ("title", "ref-list", "fig"):
                percorrer(filho, nivel)

    corpo = raiz.find("body")
    if corpo is not None:
        percorrer(corpo, 2)
    # Muitas revistas põem as tabelas (às vezes o protocolo de exercício inteiro) fora do corpo.
    floats = raiz.find("floats-group")
    if floats is not None:
        linhas.extend(["", "## Tabelas e quadros"])
        for tw in list(floats.iter("table-wrap")) + list(floats.iter("boxed-text")):
            _tabela(tw, linhas)
    # Agradecimentos, financiamento e conflitos de interesse ficam em <back>; o verificador precisa deles.
    back = raiz.find("back")
    if back is not None:
        for sec in list(back.iter("sec")) + list(back.iter("ack")) + list(back.iter("fn-group")):
            linhas.extend(["", _limpo(sec)])
    for fs in raiz.iter("funding-statement"):
        linhas.extend(["", f"Funding: {_limpo(fs)}"])
    return "\n".join(l for l in linhas if l is not None).strip() + "\n"


def pdf_para_texto(dados: bytes) -> str:
    from pypdf import PdfReader  # import tardio: só quem usa Unpaywall precisa do pypdf
    leitor = PdfReader(io.BytesIO(dados))
    return "\n".join((pag.extract_text() or "") for pag in leitor.pages)


def _get(http, url: str, avisos: list[str], **kw):
    """GET que não derruba o script: erro de rede (inclusive 500 persistente) vira aviso e devolve None,
    para seguir para a próxima fonte (Europe PMC → Unpaywall → abstract)."""
    try:
        return http.get(url, **kw)
    except requests.RequestException as e:
        avisos.append(f"{url.split('/')[2]} indisponível ({type(e).__name__}); fonte pulada")
        return None


def texto_unpaywall(doi: str, http, email: str, avisos: list[str] | None = None) -> tuple[str, str] | None:
    """PDF de acesso aberto via Unpaywall. Devolve (texto, url) ou None."""
    avisos = [] if avisos is None else avisos
    r = _get(http, f"{UNPAYWALL}/{doi}", avisos, params={"email": email}, timeout=30)
    if r is None or r.status_code != 200:
        return None
    info = r.json()
    locais = ([info["best_oa_location"]] if info.get("best_oa_location") else []) + (info.get("oa_locations") or [])
    for url in dict.fromkeys(l.get("url_for_pdf") for l in locais if l and l.get("url_for_pdf")):
        try:
            pdf = http.get(url, timeout=60)
        except Exception:
            continue
        if pdf.status_code == 200 and pdf.content[:5] == b"%PDF-":
            try:
                return pdf_para_texto(pdf.content), url
            except Exception:
                continue
    return None


def obter(pmid: str, paper: dict, http) -> dict:
    TEXTOS.mkdir(parents=True, exist_ok=True)
    destino = TEXTOS / f"{pmid}.txt"
    fonte = "abstract"
    texto = None
    avisos: list[str] = []
    if paper.get("pmcid"):
        r = _get(http, f"{EUROPEPMC}/{paper['pmcid']}/fullTextXML", avisos, timeout=60)
        if r is not None and r.status_code == 200 and r.text.strip().startswith("<"):
            try:
                # JATS sem <body> é só metadado + abstract, por maior que fique
                if ET.fromstring(r.text).find("body") is not None:
                    texto = jats_para_texto(r.text)
                    fonte = "texto_completo"
            except ET.ParseError:
                texto = None
    email = os.environ.get("UNPAYWALL_EMAIL")
    if not texto_completo_valido(texto, paper) and paper.get("doi") and email:
        achado = texto_unpaywall(paper["doi"], http, email, avisos)
        if achado and texto_completo_valido(achado[0], paper):
            texto = f"# {paper['titulo']}\n(fonte: PDF de acesso aberto via Unpaywall: {achado[1]})\n\n{achado[0]}\n"
            fonte = "texto_completo"
    if not texto_completo_valido(texto, paper):
        texto = f"# {paper['titulo']}\n\n## Abstract\n{paper.get('abstract') or '(sem abstract)'}\n"
        fonte = "abstract"
    destino.write_text(texto, encoding="utf-8")
    atualizar_paper(pmid, fonte_texto=fonte)
    saida = {"pmid": pmid, "fonte_texto": fonte, "arquivo": str(destino), "caracteres": len(texto)}
    if avisos:
        saida["avisos"] = avisos   # ex.: texto completo existe no PMC, mas não pôde ser baixado agora
    return saida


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
