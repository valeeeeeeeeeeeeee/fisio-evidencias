#!/usr/bin/env python3
"""Gera data/planilha_treinamento.xlsx a partir dos papers aprovados por você.

Determinístico: só copia o que está nas extrações e verificações; nada é escrito pela IA aqui.
Entram: papers com status 'aprovado_humano' ou 'na_planilha', veredito diferente de 'reprovado',
e exercícios com nível final 'recomendado' ou 'promissor' (a correção do verificador prevalece).

Uso: python3 scripts/gerar_planilha.py [--marcar]   (--marcar muda aprovado_humano → na_planilha)
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from comum import DADOS, EXTRACOES, VERIFICACOES, atualizar_paper, carregar_criterios, ler_papers

SAIDA = DADOS / "planilha_treinamento.xlsx"
ORDEM_NIVEL = {"recomendado": 0, "promissor": 1}
ORDEM_CERTEZA = {"alta": 0, "moderada": 1, "baixa": 2, "muito_baixa": 3}

COLUNAS_EX = [
    ("Condição", 22), ("Nível", 13), ("Exercício", 30), ("Descrição", 45), ("Fase/objetivo", 18),
    ("Séries", 10), ("Repetições", 14), ("Carga/intensidade", 22), ("Frequência/semana", 13),
    ("Duração (semanas)", 12), ("Progressão", 35), ("Supervisionado", 12), ("Efeito observado", 50),
    ("Qualidade", 16), ("Certeza", 12), ("Verificação", 18), ("Base do dado", 14),
    ("Referência", 40), ("DOI", 28), ("PMID", 11),
]
COLUNAS_REF = [("PMID", 11), ("Referência", 45), ("Título", 60), ("Tipo de estudo", 18), ("Qualidade", 16),
               ("Certeza", 12), ("Veredito", 22), ("Motivos/ressalvas", 60), ("Base do dado", 14), ("DOI", 30)]

AVISO = ("Material de apoio para fisioterapeuta habilitado. Não substitui avaliação clínica individual "
         "nem constitui prescrição para pacientes. Verifique contraindicações e adapte a dosagem a cada caso.")


def _nd(v) -> str:
    return "não informado" if v in (None, "") else str(v)


def _cabecalho(ws, colunas):
    ws.append([c for c, _ in colunas])
    for i, (_, larg) in enumerate(colunas, start=1):
        ws.column_dimensions[get_column_letter(i)].width = larg
        cel = ws.cell(row=1, column=i)
        cel.font = Font(bold=True, color="FFFFFF")
        cel.fill = PatternFill("solid", fgColor="2F5D62")
        cel.alignment = Alignment(wrap_text=True, vertical="center")
    ws.freeze_panes = "A2"


def montar_linhas(papers: dict, nomes_cond: dict) -> tuple[list[list], list[list], list[str]]:
    linhas_ex, linhas_ref, incluidos = [], [], []
    for pmid, p in papers.items():
        if p["status"] not in ("aprovado_humano", "na_planilha"):
            continue
        arq_e, arq_v = EXTRACOES / f"{pmid}.json", VERIFICACOES / f"{pmid}.json"
        if not (arq_e.exists() and arq_v.exists()):
            print(f"aviso: {pmid} sem extração ou verificação, ignorado", file=sys.stderr)
            continue
        ext = json.loads(arq_e.read_text(encoding="utf-8"))
        ver = json.loads(arq_v.read_text(encoding="utf-8"))
        if ver["veredito"] == "reprovado":
            continue
        correcoes = {c["exercicio"]: c["nivel"] for c in ver.get("classificacao_corrigida") or []}
        q = ver["qualidade"]
        qualidade = (f"PEDro {q['nota']:g}/10" if q["instrumento"] == "PEDro" and q["nota"] is not None
                     else f"{q['instrumento']}: {q['classificacao']}")
        ref = f"{p.get('autores') or ''} ({p.get('ano')}). {p.get('revista') or ''}".strip()
        doi = f"https://doi.org/{p['doi']}" if p.get("doi") else ""
        verif = {"aprovado": "aprovado", "aprovado_com_ressalvas": "com ressalvas"}[ver["veredito"]]
        base = "texto completo" if ext["fonte_texto"] == "texto_completo" else "só abstract"
        condicao = nomes_cond.get(ext["condicao"], ext["condicao"])

        n_ex = 0
        for i, ex in enumerate(ext["exercicios"]):
            nivel = correcoes.get(i, ex["classificacao_satisfacao"]["nivel"])
            if nivel not in ORDEM_NIVEL:
                continue
            efeitos = [f"{ext['desfechos'][k]['instrumento']} ({ext['desfechos'][k]['momento']}): "
                       f"{ext['desfechos'][k]['resultado']}"
                       for k in ex["classificacao_satisfacao"]["desfechos_base"] if k < len(ext["desfechos"])]
            sup = {True: "sim", False: "não", None: "não informado"}[ex["supervisionado"]]
            linhas_ex.append([
                condicao, nivel, ex["nome"], ex["descricao"], _nd(ex.get("fase")),
                _nd(ex["series"]), _nd(ex["repeticoes"]), _nd(ex["carga"]), _nd(ex["frequencia_semanal"]),
                _nd(ex["duracao_semanas"]), _nd(ex["progressao"]), sup, "\n".join(efeitos),
                qualidade, ver["certeza"], verif, base, ref, doi, pmid,
            ])
            n_ex += 1
        if n_ex:
            incluidos.append(pmid)
            motivos = "; ".join(ver["motivos"] + ver["integridade"]["ressalvas"])
            linhas_ref.append([pmid, ref, p["titulo"], ext["tipo_estudo"], qualidade, ver["certeza"],
                               verif, motivos, base, doi])
    linhas_ex.sort(key=lambda r: (r[0], ORDEM_NIVEL[r[1]], ORDEM_CERTEZA.get(r[14], 9), r[2]))
    return linhas_ex, linhas_ref, incluidos


def gerar(marcar: bool = False) -> dict:
    crit = carregar_criterios()
    nomes_cond = {c["id"]: c["nome"] for c in crit["escopo"]["condicoes"]}
    papers = ler_papers()
    linhas_ex, linhas_ref, incluidos = montar_linhas(papers, nomes_cond)

    wb = Workbook()
    ws = wb.active
    ws.title = "Exercícios"
    _cabecalho(ws, COLUNAS_EX)
    for linha in linhas_ex:
        ws.append(linha)
    ws.auto_filter.ref = ws.dimensions
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        cor = "E3F2E1" if row[1].value == "recomendado" else "FFF6D6"
        row[1].fill = PatternFill("solid", fgColor=cor)

    wr = wb.create_sheet("Referências")
    _cabecalho(wr, COLUNAS_REF)
    for linha in linhas_ref:
        wr.append(linha)
    for row in wr.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")

    wl = wb.create_sheet("Leia-me")
    wl.column_dimensions["A"].width = 120
    for texto in [
        f"Planilha de treinamento: {crit['escopo']['regiao']} (gerada em {date.today():%d/%m/%Y})",
        "", "AVISO: " + AVISO, "",
        "Nível 'recomendado': " + crit["satisfacao"]["recomendado"],
        "Nível 'promissor': " + crit["satisfacao"]["promissor"], "",
        "Qualidade: escala PEDro (0-10) para ensaios clínicos; AMSTAR 2 para revisões sistemáticas.",
        "Certeza: estimativa no estilo GRADE para o estudo isolado (alta, moderada, baixa, muito baixa).",
        "Base do dado: 'só abstract' quando o texto completo não era de acesso aberto (confiança menor).",
        "'não informado' = o paper não relata o dado; nada foi deduzido.", "",
        f"{len(linhas_ex)} exercícios de {len(incluidos)} papers.",
    ]:
        wl.append([texto])
        wl.cell(row=wl.max_row, column=1).alignment = Alignment(wrap_text=True)
    wl["A1"].font = Font(bold=True, size=14)
    wl["A3"].font = Font(bold=True, color="B00020")
    wb.move_sheet("Leia-me", offset=-2)

    wb.save(SAIDA)
    if marcar:
        for pmid in incluidos:
            if papers[pmid]["status"] == "aprovado_humano":
                atualizar_paper(pmid, "na_planilha")
    return {"arquivo": str(SAIDA), "exercicios": len(linhas_ex), "papers": incluidos}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--marcar", action="store_true")
    args = ap.parse_args()
    print(json.dumps(gerar(args.marcar), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
