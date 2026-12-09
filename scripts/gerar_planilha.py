#!/usr/bin/env python3
"""Gera data/planilha_treinamento.xlsx a partir dos papers aprovados por você.

Determinístico: só copia o que está nas extrações e verificações; nada é escrito pela IA aqui.
Entram: papers com status 'aprovado_humano' ou 'na_planilha' e todos os exercícios, em ordem de nível
final: 'recomendado', 'promissor', 'nao_atende' (a correção do verificador prevalece). Papers reprovados por qualidade
(PEDro < 4, AMSTAR 2 criticamente baixa) entram marcados 'reprovado', com o motivo. Ficam de fora só
os que não passam nas checagens que tornam o dado não confiável (ver `motivo_exclusao`).

Uso: python3 scripts/gerar_planilha.py [--marcar]   (--marcar muda aprovado_humano → na_planilha)
     python3 scripts/gerar_planilha.py --elegivel PMID  (diz se um paper verificado pode ir à planilha)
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
import metricas

SAIDA = DADOS / "planilha_treinamento.xlsx"
ORDEM_NIVEL = {"recomendado": 0, "promissor": 1, "nao_atende": 2}
COR_NIVEL = {"recomendado": "E3F2E1", "promissor": "FFF6D6", "nao_atende": "EEEEEE"}
ORDEM_VERIF = {"aprovado": 0, "com ressalvas": 1, "reprovado": 2}
ROTULO_ESPEC = {"especifico": "específico", "programa": "programa descrito", "generico": "modalidade"}
# Uma aba por especificidade; o que não for específico nem programa cai em Modalidades.
ABAS_ESPEC = [("Específicos", "específico"), ("Programas", "programa descrito"), ("Modalidades", "modalidade")]
ROTULO_FASE = {"aguda": "aguda", "subaguda": "subaguda", "cronica": "crônica"}
ROTULO_VERIF = {"aprovado": "aprovado", "aprovado_com_ressalvas": "com ressalvas", "reprovado": "reprovado"}

COLUNAS_EX = [
    ("Condição", 22), ("Nível", 13), ("Especificidade", 18), ("Exercício", 30), ("Descrição", 45), ("Fase/objetivo", 18),
    ("Fase da reabilitação", 14),
    ("Séries", 10), ("Repetições", 14), ("Carga/intensidade", 22), ("Frequência/semana", 13),
    ("Duração (semanas)", 12), ("Progressão", 35), ("Supervisionado", 12), ("Efeito observado", 50),
    ("Qualidade", 16), ("Verificação", 18), ("Motivos/ressalvas", 60), ("Base do dado", 14),
    ("Referência", 40), ("DOI", 28), ("PMID", 11), ("Citações", 11),
]
COLUNAS_REF = [("PMID", 11), ("Referência", 45), ("Título", 60), ("Tipo de estudo", 18), ("Qualidade", 16),
               ("Veredito", 22), ("Motivos/ressalvas", 60), ("Base do dado", 14), ("DOI", 30),
               ("Citações", 11)]
COL_VERIF = [c for c, _ in COLUNAS_EX].index("Verificação")
COLUNA_JIF = ("Impact factor (JIF)", 13)   # só entra se config/impact_factor.yaml tiver valores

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


def motivo_exclusao(ver: dict) -> str | None:
    """Motivo para deixar o paper fora da planilha mesmo aprovado por você, ou None.

    Só exclui quando o próprio dado não é confiável: paper retratado/DOI inválido, trecho citado que não
    existe no texto, ou erro de extração apontado pelo verificador. Nota baixa de qualidade não exclui.
    """
    if ver["integridade"]["resultado_script"] == "bloqueado":
        return "integridade bloqueada: " + "; ".join(ver["integridade"].get("bloqueios") or [])
    fid = ver["fidelidade"]
    if not fid["citacoes_aprovadas"]:
        return "trechos citados não encontrados no texto-fonte"
    if fid.get("erros_de_extracao"):
        return "erros de extração apontados pelo verificador"
    return None


def montar_linhas(papers: dict, nomes_cond: dict) -> tuple[list[list], list[list], list[str]]:
    """Linhas das abas. Citações e JIF ficam no fim de cada linha (JIF só se houver algum cadastrado)."""
    linhas_ex, linhas_ref, incluidos = [], [], []
    citacoes = metricas.carregar_citacoes()
    jifs = metricas.carregar_impact_factor()
    for pmid, p in papers.items():
        if p["status"] not in ("aprovado_humano", "na_planilha"):
            continue
        arq_e, arq_v = EXTRACOES / f"{pmid}.json", VERIFICACOES / f"{pmid}.json"
        if not (arq_e.exists() and arq_v.exists()):
            print(f"aviso: {pmid} sem extração ou verificação, ignorado", file=sys.stderr)
            continue
        ext = json.loads(arq_e.read_text(encoding="utf-8"))
        ver = json.loads(arq_v.read_text(encoding="utf-8"))
        excluir = motivo_exclusao(ver)
        if excluir:
            print(f"aviso: {pmid} fora da planilha ({excluir})", file=sys.stderr)
            continue
        correcoes = {c["exercicio"]: c["nivel"] for c in ver.get("classificacao_corrigida") or []}
        corr_espec = {c["exercicio"]: c["nivel"] for c in ver.get("especificidade_corrigida") or []}
        q = ver["qualidade"]
        qualidade = (f"PEDro {q['nota']:g}/10" if q["instrumento"] == "PEDro" and q["nota"] is not None
                     else f"{q['instrumento']}: {q['classificacao']}")
        ref = f"{p.get('autores') or ''} ({p.get('ano')}). {p.get('revista') or ''}".strip()
        doi = f"https://doi.org/{p['doi']}" if p.get("doi") else ""
        verif = ROTULO_VERIF[ver["veredito"]]
        motivos = "; ".join(ver["motivos"] + ver["integridade"]["ressalvas"]) or "nenhuma"
        base = "texto completo" if ext["fonte_texto"] == "texto_completo" else "só abstract"
        condicao = nomes_cond.get(ext["condicao"], ext["condicao"])
        cit = (citacoes.get(pmid) or {}).get("citacoes")
        extras = [cit if isinstance(cit, int) else None]
        if jifs:
            extras.append((jifs.get(str(p.get("issn") or "").upper()) or {}).get("jif"))

        n_ex = 0
        for i, ex in enumerate(ext["exercicios"]):
            nivel = correcoes.get(i, ex["classificacao_satisfacao"]["nivel"])
            if nivel not in ORDEM_NIVEL:
                print(f"aviso: {pmid} exercício {i} com nível desconhecido '{nivel}', ignorado", file=sys.stderr)
                continue
            efeitos = [f"{ext['desfechos'][k]['instrumento']} ({ext['desfechos'][k]['momento']}): "
                       f"{ext['desfechos'][k]['resultado']}"
                       for k in ex["classificacao_satisfacao"]["desfechos_base"] if k < len(ext["desfechos"])]
            sup = {True: "sim", False: "não", None: "não informado"}[ex["supervisionado"]]
            espec = corr_espec.get(i, (ex.get("especificidade") or {}).get("nivel"))
            linhas_ex.append([
                condicao, nivel, ROTULO_ESPEC.get(espec, "não classificado"), ex["nome"], ex["descricao"], _nd(ex.get("fase")),
                ROTULO_FASE.get((ex.get("fase_reabilitacao") or {}).get("nivel"), "não informado"),
                _nd(ex["series"]), _nd(ex["repeticoes"]), _nd(ex["carga"]), _nd(ex["frequencia_semanal"]),
                _nd(ex["duracao_semanas"]), _nd(ex["progressao"]), sup, "\n".join(efeitos),
                qualidade, verif, motivos, base, ref, doi, pmid, *extras,
            ])
            n_ex += 1
        if n_ex:
            incluidos.append(pmid)
            linhas_ref.append([pmid, ref, p["titulo"], ext["tipo_estudo"], qualidade,
                               verif, motivos, base, doi, *extras])
    linhas_ex.sort(key=lambda r: (ORDEM_NIVEL[r[1]], ORDEM_VERIF[r[COL_VERIF]], r[0], r[3]))
    return linhas_ex, linhas_ref, incluidos


def _colunas(base: list, com_jif: bool) -> list:
    return base + [COLUNA_JIF] if com_jif else base


def _aba_exercicios(ws, linhas: list[list], com_jif: bool) -> None:
    _cabecalho(ws, _colunas(COLUNAS_EX, com_jif))
    for linha in linhas:
        ws.append(linha)
    ws.auto_filter.ref = ws.dimensions
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        row[1].fill = PatternFill("solid", fgColor=COR_NIVEL[row[1].value])
        cor_v = {"aprovado": "E3F2E1", "com ressalvas": "FFF6D6", "reprovado": "F8D7DA"}[row[COL_VERIF].value]
        row[COL_VERIF].fill = PatternFill("solid", fgColor=cor_v)


def gerar(marcar: bool = False) -> dict:
    crit = carregar_criterios()
    nomes_cond = {c["id"]: c["nome"] for c in crit["escopo"]["condicoes"]}
    papers = ler_papers()
    linhas_ex, linhas_ref, incluidos = montar_linhas(papers, nomes_cond)
    com_jif = bool(metricas.carregar_impact_factor())
    consulta = sorted({c.get("consultado_em", "") for c in metricas.carregar_citacoes().values()})

    wb = Workbook()
    wb.remove(wb.active)
    for aba, rotulo in ABAS_ESPEC:
        outros = {r for _, r in ABAS_ESPEC} - {rotulo}
        linhas = [l for l in linhas_ex
                  if l[2] == rotulo or (rotulo == "modalidade" and l[2] not in outros)]
        _aba_exercicios(wb.create_sheet(aba), linhas, com_jif)

    wr = wb.create_sheet("Referências")
    _cabecalho(wr, _colunas(COLUNAS_REF, com_jif))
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
        "Nível 'promissor': " + crit["satisfacao"]["promissor"],
        "Nível 'nao_atende': " + crit["satisfacao"]["nao_atende"],
        "Ordem: recomendado → promissor → nao_atende; dentro de cada nível, verificação (aprovado → reprovado).", "",
        "Abas por especificidade: 'Específicos' = um movimento nomeado com a execução descrita; "
        "'Programas' = conjunto cujos exercícios o paper lista; 'Modalidades' = só modalidade, categoria ou "
        "grupo muscular. A aba não muda o nível; a ordem abaixo vale dentro de cada aba.", "",
        "Qualidade: escala PEDro (0-10) para ensaios clínicos; AMSTAR 2 para revisões sistemáticas.",
        "Verificação: 'aprovado', 'com ressalvas' ou 'reprovado' pelo agente verificador. Estudos reprovados "
        "por qualidade (PEDro < 4 ou AMSTAR 2 criticamente baixa) aparecem por último dentro de cada nível; "
        "a coluna Motivos/ressalvas diz por quê. Use-os com cautela.",
        "Ficam fora: papers retratados ou com DOI inválido, com trecho citado que não existe no texto, "
        "ou com erro de extração apontado pelo verificador.",
        "Fase da reabilitação: aguda (< 6 semanas), subaguda (6 a 12 semanas) ou crônica (> 12 semanas), pelo termo "
        "que o paper usa para a população ou pelo tempo desde a lesão, a cirurgia ou o início dos sintomas; "
        "'não informado' = o paper não diz.",
        "Base do dado: 'só abstract' quando o texto completo não era de acesso aberto (confiança menor).",
        "'não informado' = o paper não relata o dado; nada foi deduzido.", "",
        "Citações: número de citações do estudo no OpenAlex"
        + (f" (consultado em {consulta[-1]})" if consulta else "") + ". Célula vazia = sem DOI ou não encontrado.",
        ("Impact factor (JIF): Journal Impact Factor do Journal Citation Reports (Clarivate), da edição indicada em "
         "config/impact_factor.yaml. Célula vazia = revista sem valor conferido."
         if com_jif else
         "Impact factor: não incluído; o JIF oficial (Clarivate) não pôde ser obtido de fonte verificável."), "",
        f"{len(linhas_ex)} exercícios de {len(incluidos)} papers.",
    ]:
        wl.append([texto])
        wl.cell(row=wl.max_row, column=1).alignment = Alignment(wrap_text=True)
    wl["A1"].font = Font(bold=True, size=14)
    wl["A3"].font = Font(bold=True, color="B00020")
    wb.move_sheet("Leia-me", offset=-(len(wb.sheetnames) - 1))

    wb.save(SAIDA)
    if marcar:
        for pmid in incluidos:
            if papers[pmid]["status"] == "aprovado_humano":
                atualizar_paper(pmid, "na_planilha")
    return {"arquivo": str(SAIDA), "exercicios": len(linhas_ex), "papers": incluidos}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--marcar", action="store_true")
    ap.add_argument("--elegivel", metavar="PMID")
    args = ap.parse_args()
    if args.elegivel:
        ver = json.loads((VERIFICACOES / f"{args.elegivel}.json").read_text(encoding="utf-8"))
        motivo = motivo_exclusao(ver)
        print(json.dumps({"pmid": args.elegivel, "elegivel": motivo is None, "motivo": motivo}, ensure_ascii=False))
        return 0
    print(json.dumps(gerar(args.marcar), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
