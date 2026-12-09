#!/usr/bin/env python3
"""Gera data/planilha_treinamento.xlsx a partir dos papers aprovados por você.

Determinístico: só copia o que está nas extrações e verificações; nada é escrito pela IA aqui.
Portão de revalidação: antes de incluir, a extração e a verificação passam de novo por validar.py com as regras
atuais (regras_verificacao, versao_regras incluída); a nota e a classificação de qualidade saem recalculadas dos itens.
Quem não passa fica fora e é listado em `python3 scripts/estado.py revalidar`.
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
import validar

SAIDA = DADOS / "planilha_treinamento.xlsx"
ORDEM_NIVEL = {"recomendado": 0, "promissor": 1, "nao_atende": 2}
COR_NIVEL = {"recomendado": "E3F2E1", "promissor": "FFF6D6", "nao_atende": "EEEEEE"}
# Faixa de qualidade → (ordem dentro do nível, cor da célula Qualidade).
FAIXA_QUALIDADE = {
    "excelente": (0, "63BE7B"), "bom": (1, "C6EFCE"), "regular": (2, "FFEB9C"),
    "baixa": (3, "FFC78E"), "ruim": (4, "F4A6A6"), None: (5, None),
}
FAIXA_AMSTAR2 = {"alta": "bom", "moderada": "regular", "baixa": "baixa", "criticamente_baixa": "ruim"}
ROTULO_ESPEC = {"especifico": "específico", "programa": "programa descrito", "generico": "modalidade"}
# Uma aba por especificidade; o que não for específico nem programa cai em Modalidades.
ABAS_ESPEC = [("Específicos", "específico"), ("Programas", "programa descrito"), ("Modalidades", "modalidade")]
ROTULO_FASE = {"aguda": "aguda", "subaguda": "subaguda", "cronica": "crônica"}
ROTULO_VERIF = {"aprovado": "aprovado", "aprovado_com_ressalvas": "com ressalvas", "reprovado": "reprovado"}

COLUNAS_EX = [
    ("Condição", 22), ("Nível", 13), ("Justificativa do nível", 50), ("Exercício", 30), ("Descrição", 45), ("Fase/objetivo", 18),
    ("Fase da reabilitação", 14),
    ("Séries", 10), ("Repetições", 14), ("Carga/intensidade", 22), ("Frequência/semana", 13),
    ("Duração (semanas)", 12), ("Progressão", 35), ("Supervisionado", 12), ("Efeito observado", 50),
    ("Qualidade", 16), ("Motivos/ressalvas", 60),
    ("Referência", 40), ("DOI", 28), ("PMID", 11), ("Citações", 11),
]
COLUNAS_REF = [("PMID", 11), ("Referência", 45), ("Título", 60), ("Tipo de estudo", 18), ("Qualidade", 16),
               ("Veredito", 22), ("Motivos/ressalvas", 60), ("DOI", 30),
               ("Citações", 11)]
COL_QUAL = [c for c, _ in COLUNAS_EX].index("Qualidade")
COLUNA_JIF = ("Impact factor (JIF)", 13)   # só entra se config/impact_factor.yaml tiver valores

AVISO = ("Material de apoio para fisioterapeuta habilitado. Não substitui avaliação clínica individual "
         "nem constitui prescrição para pacientes. Verifique contraindicações e adapte a dosagem a cada caso.")


def faixa_qualidade(texto: str | None) -> str | None:
    """Faixa da célula Qualidade ("PEDro 7/10" ou "AMSTAR2: alta"): PEDro 0-3 ruim, 4-5 regular, 6-8 bom,
    9-10 excelente; AMSTAR 2 alta = bom, moderada = regular, baixa = baixa, criticamente baixa = ruim."""
    texto = texto or ""
    if texto.startswith("PEDro "):
        try:
            nota = float(texto[6:].split("/")[0])
        except ValueError:
            return None
        return "ruim" if nota < 4 else "regular" if nota < 6 else "bom" if nota < 9 else "excelente"
    if texto.startswith("AMSTAR2: "):
        return FAIXA_AMSTAR2.get(texto[9:].strip())
    return None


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


def portao(pmid: str) -> list[str]:
    """Revalida extração e verificação com as regras atuais. Lista vazia = pode ir à planilha."""
    return ([f"extração: {e}" for e in validar.validar("extracao", pmid)]
            + [f"verificação: {e}" for e in validar.validar("verificacao", pmid)])


def qualidade_recalculada(q: dict) -> str:
    """Texto da célula Qualidade com nota e classificação recalculadas dos itens (não as gravadas pelo agente)."""
    cls = validar.classificar_qualidade(q) or q["classificacao"]
    if q["instrumento"] == "PEDro":
        return f"PEDro {validar.nota_pedro(q):g}/10"
    return f"{q['instrumento']}: {cls}"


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


def _nivel_e_justificativa(ex: dict, correcao: dict | None) -> tuple[str, str]:
    """Nível final do exercício e o porquê: o do revisor, ou o do verificador quando ele corrigiu o nível."""
    cls = ex["classificacao_satisfacao"]
    if correcao:
        return correcao["nivel"], (f"Corrigido pelo verificador (revisor: {cls['nivel']}): "
                                   f"{correcao.get('motivo') or 'motivo não informado'}")
    return cls["nivel"], cls.get("justificativa") or "não informado"


def montar_linhas(papers: dict, nomes_cond: dict) -> tuple[list[list], list[str], list[list], list[str]]:
    """Linhas das abas e, em paralelo a linhas_ex, a especificidade de cada uma (decide a aba; não vira coluna).

    Citações e JIF ficam no fim de cada linha (JIF só se houver algum cadastrado)."""
    pares, linhas_ref, incluidos = [], [], []
    citacoes = metricas.carregar_citacoes()
    jifs = metricas.carregar_impact_factor()
    for pmid, p in papers.items():
        if p["status"] not in ("aprovado_humano", "na_planilha"):
            continue
        arq_e, arq_v = EXTRACOES / f"{pmid}.json", VERIFICACOES / f"{pmid}.json"
        if not (arq_e.exists() and arq_v.exists()):
            print(f"aviso: {pmid} sem extração ou verificação, ignorado", file=sys.stderr)
            continue
        erros = portao(pmid)
        if erros:
            print(f"aviso: {pmid} fora da planilha (não passa nas regras atuais, {len(erros)} erro(s): {erros[0]}); "
                  "rode python3 scripts/estado.py revalidar", file=sys.stderr)
            continue
        ext = json.loads(arq_e.read_text(encoding="utf-8"))
        ver = json.loads(arq_v.read_text(encoding="utf-8"))
        excluir = motivo_exclusao(ver)
        if excluir:
            print(f"aviso: {pmid} fora da planilha ({excluir})", file=sys.stderr)
            continue
        correcoes = {c["exercicio"]: c for c in ver.get("classificacao_corrigida") or []}
        corr_espec = {c["exercicio"]: c["nivel"] for c in ver.get("especificidade_corrigida") or []}
        q = ver["qualidade"]
        qualidade = qualidade_recalculada(q)
        ref = f"{p.get('autores') or ''} ({p.get('ano')}). {p.get('revista') or ''}".strip()
        doi = f"https://doi.org/{p['doi']}" if p.get("doi") else ""
        verif = ROTULO_VERIF[ver["veredito"]]
        motivos = "; ".join(ver["motivos"] + ver["integridade"]["ressalvas"]) or "nenhuma"
        condicao = nomes_cond.get(ext["condicao"], ext["condicao"])
        cit = (citacoes.get(pmid) or {}).get("citacoes")
        extras = [cit if isinstance(cit, int) else None]
        if jifs:
            extras.append((jifs.get(str(p.get("issn") or "").upper()) or {}).get("jif"))

        n_ex = 0
        for i, ex in enumerate(ext["exercicios"]):
            nivel, justificativa = _nivel_e_justificativa(ex, correcoes.get(i))
            if nivel not in ORDEM_NIVEL:
                print(f"aviso: {pmid} exercício {i} com nível desconhecido '{nivel}', ignorado", file=sys.stderr)
                continue
            efeitos = [f"{ext['desfechos'][k]['instrumento']} ({ext['desfechos'][k]['momento']}): "
                       f"{ext['desfechos'][k]['resultado']}"
                       for k in ex["classificacao_satisfacao"]["desfechos_base"] if k < len(ext["desfechos"])]
            sup = {True: "sim", False: "não", None: "não informado"}[ex["supervisionado"]]
            espec = corr_espec.get(i, (ex.get("especificidade") or {}).get("nivel"))
            pares.append((ROTULO_ESPEC.get(espec, "não classificado"), [
                condicao, nivel, justificativa, ex["nome"], ex["descricao"], _nd(ex.get("fase")),
                ROTULO_FASE.get((ex.get("fase_reabilitacao") or {}).get("nivel"), "não informado"),
                _nd(ex["series"]), _nd(ex["repeticoes"]), _nd(ex["carga"]), _nd(ex["frequencia_semanal"]),
                _nd(ex["duracao_semanas"]), _nd(ex["progressao"]), sup, "\n".join(efeitos),
                qualidade, motivos, ref, doi, pmid, *extras,
            ]))
            n_ex += 1
        if n_ex:
            incluidos.append(pmid)
            linhas_ref.append([pmid, ref, p["titulo"], ext["tipo_estudo"], qualidade,
                               verif, motivos, doi, *extras])
    pares.sort(key=lambda p: (ORDEM_NIVEL[p[1][1]], FAIXA_QUALIDADE[faixa_qualidade(p[1][COL_QUAL])][0], p[1][0], p[1][3]))
    return [r for _, r in pares], [a for a, _ in pares], linhas_ref, incluidos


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
        cor_q = FAIXA_QUALIDADE[faixa_qualidade(row[COL_QUAL].value)][1]
        if cor_q:
            row[COL_QUAL].fill = PatternFill("solid", fgColor=cor_q)


def gerar(marcar: bool = False) -> dict:
    crit = carregar_criterios()
    nomes_cond = {c["id"]: c["nome"] for c in crit["escopo"]["condicoes"]}
    papers = ler_papers()
    linhas_ex, abas_ex, linhas_ref, incluidos = montar_linhas(papers, nomes_cond)
    com_jif = bool(metricas.carregar_impact_factor())
    consulta = sorted({c.get("consultado_em", "") for c in metricas.carregar_citacoes().values()})

    wb = Workbook()
    wb.remove(wb.active)
    for aba, rotulo in ABAS_ESPEC:
        outros = {r for _, r in ABAS_ESPEC} - {rotulo}
        linhas = [l for l, a in zip(linhas_ex, abas_ex)
                  if a == rotulo or (rotulo == "modalidade" and a not in outros)]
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
        "Justificativa do nível: por que o exercício recebeu o nível (significância e MCID dos desfechos). "
        "Quando o verificador corrigiu o nível do revisor, a coluna começa com 'Corrigido pelo verificador' e traz o motivo.",
        "Ordem: recomendado → promissor → nao_atende; dentro de cada nível, qualidade (melhor → pior).", "",
        "Abas por especificidade: 'Específicos' = um movimento nomeado com a execução descrita; "
        "'Programas' = conjunto cujos exercícios o paper lista; 'Modalidades' = só modalidade, categoria ou "
        "grupo muscular. A aba não muda o nível; a ordem abaixo vale dentro de cada aba.", "",
        "Qualidade: escala PEDro (0-10) para ensaios clínicos; AMSTAR 2 para revisões sistemáticas. Cor da célula: "
        "PEDro 9-10 verde escuro (excelente), 6-8 verde (bom), 4-5 amarelo (regular), 0-3 vermelho (ruim); "
        "AMSTAR 2 alta verde, moderada amarelo, baixa laranja, criticamente baixa vermelho. Estudos de qualidade "
        "ruim (PEDro < 4 ou AMSTAR 2 criticamente baixa) aparecem por último dentro de cada nível; a coluna "
        "Motivos/ressalvas diz por quê. Use-os com cautela. O veredito do verificador fica na aba Referências.",
        "Ficam fora: papers retratados ou com DOI inválido, com trecho citado que não existe no texto, "
        "ou com erro de extração apontado pelo verificador.",
        "Fase da reabilitação: aguda (< 6 semanas), subaguda (6 a 12 semanas) ou crônica (> 12 semanas), pelo termo "
        "que o paper usa para a população ou pelo tempo desde a lesão, a cirurgia ou o início dos sintomas; "
        "'não informado' = o paper não diz.",
        "Só entram estudos lidos no texto completo (de acesso aberto); os que só tinham o abstract ficam fora.",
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
        erros = portao(args.elegivel)
        motivo = ("não passa nas regras atuais: " + "; ".join(erros)) if erros else motivo_exclusao(
            json.loads((VERIFICACOES / f"{args.elegivel}.json").read_text(encoding="utf-8")))
        print(json.dumps({"pmid": args.elegivel, "elegivel": motivo is None, "motivo": motivo}, ensure_ascii=False))
        return 0
    print(json.dumps(gerar(args.marcar), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
