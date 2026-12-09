"""Testes dos scripts do pipeline (offline, com dados sintéticos)."""
from __future__ import annotations

import copy
import json
import sys
from datetime import date
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))

import checar_citacoes  # noqa: E402
import checar_numeros  # noqa: E402
import checar_integridade  # noqa: E402
import comparar_caso  # noqa: E402
import comum  # noqa: E402
import gerar_planilha  # noqa: E402
import metricas  # noqa: E402
import obter_texto  # noqa: E402
import pubmed_search  # noqa: E402
import validar  # noqa: E402

FIX = Path(__file__).parent / "fixtures"
TEXTO = (FIX / "texto_sintetico.txt").read_text(encoding="utf-8")
EXTRACAO = json.loads((FIX / "extracao_sintetica.json").read_text(encoding="utf-8"))


@pytest.fixture
def dados_tmp(tmp_path, monkeypatch):
    """Redireciona data/ para uma pasta temporária."""
    for nome in ("EXTRACOES", "VERIFICACOES", "CHECAGENS", "TEXTOS", "RESUMOS"):
        pasta = tmp_path / nome.lower()
        pasta.mkdir()
        monkeypatch.setattr(comum, nome, pasta)
        for mod in (validar, gerar_planilha, checar_citacoes, checar_integridade, obter_texto, checar_numeros):
            if hasattr(mod, nome):
                monkeypatch.setattr(mod, nome, pasta)
    monkeypatch.setattr(comum, "PAPERS", tmp_path / "papers.jsonl")
    monkeypatch.setattr(gerar_planilha, "SAIDA", tmp_path / "planilha.xlsx")
    monkeypatch.setattr(metricas, "METRICAS", tmp_path / "metricas.json")
    monkeypatch.setattr(metricas, "IMPACT_FACTOR", tmp_path / "impact_factor.yaml")
    return tmp_path


# ------------------------------------------------------------ citações

def test_normalizar_unifica_aspas_tracos_e_espacos():
    assert checar_citacoes.normalizar("3 × 10 –  “reps”\n per  leg") == '3 x 10 - "reps" per leg'


def test_citacoes_da_extracao_sintetica_passam():
    res = checar_citacoes.checar(EXTRACAO, TEXTO)
    assert res["aprovado"], [i for i in res["itens"] if i["resultado"] != "exato"]
    assert res["total"] == 7


def test_citacao_com_numero_trocado_reprova_mesmo_parecida():
    texto_n = checar_citacoes.normalizar(TEXTO)
    r = checar_citacoes.checar_trecho("Load was progressed ... pain below 9/10", texto_n, texto_n.split())
    assert r["resultado"] == "nao_encontrado"
    # frase quase idêntica (similaridade alta), mas com 12 no lugar de 10 repetições:
    r = checar_citacoes.checar_trecho(
        "side-lying hip abduction with an elastic band, 3 sets of 12 repetitions on each leg", texto_n, texto_n.split())
    assert r["resultado"] == "nao_encontrado" and "números diferentes" in r["detalhe"]


def test_citacao_com_erro_de_digitacao_e_aproximada():
    texto_n = checar_citacoes.normalizar(TEXTO)
    r = checar_citacoes.checar_trecho("No adverse event were reported in either group.", texto_n, texto_n.split())
    assert r["resultado"] == "aproximado"


def test_citacao_inventada_reprova():
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["trechos"].append("participants performed 4 sets of 12 repetitions with 80% of 1RM")
    res = checar_citacoes.checar(ext, TEXTO)
    assert not res["aprovado"] and res["nao_encontrados"] == 1


def test_citacao_curta_gera_aviso():
    texto_n = checar_citacoes.normalizar(TEXTO)
    assert "aviso" in checar_citacoes.checar_trecho("Wall squat", texto_n, texto_n.split())


# ------------------------------------------------------------ validação

def _gravar_extracao(dados_tmp, ext):
    (comum.EXTRACOES / f"{ext['pmid']}.json").write_text(json.dumps(ext), encoding="utf-8")


def test_extracao_sintetica_valida(dados_tmp):
    _gravar_extracao(dados_tmp, EXTRACAO)
    assert validar.validar("extracao", "99999999") == []


def test_recomendado_sem_mcid_e_recusado(dados_tmp):
    ext = copy.deepcopy(EXTRACAO)
    ext["desfechos"][0]["atinge_mcid"] = False
    _gravar_extracao(dados_tmp, ext)
    erros = validar.validar("extracao", "99999999")
    assert any("'recomendado' exige" in e for e in erros)


def test_grupo_inexistente_e_campo_faltando(dados_tmp):
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["grupo"] = "grupo fantasma"
    _gravar_extracao(dados_tmp, ext)
    assert any("grupo fantasma" in e for e in validar.validar("extracao", "99999999"))
    del ext["exercicios"][0]["series"]
    _gravar_extracao(dados_tmp, ext)
    assert any("series" in e for e in validar.validar("extracao", "99999999"))


# Trechos do texto sintético que sustentam cada item PEDro com 'sim'.
TRECHOS_PEDRO = {
    1: "Sixty participants (mean age 27 years) with patellofemoral pain were randomised",
    2: "were randomised to hip and knee strengthening (n = 30) or knee strengthening only (n = 30)",
    3: "Allocation was concealed using sequentially numbered, sealed opaque envelopes",
    4: "Groups were similar at baseline for age, sex, pain and function.",
    5: "participants and therapists were not blinded",
    6: "participants and therapists were not blinded",
    7: "The outcome assessor was blinded to group allocation",
    8: "All randomised participants completed the final assessment",
    9: "were analysed in the groups to which they were allocated",
    10: "the between-group difference in pain (NPRS 0-10) was 2.4 points",
    11: "2.4 points (95% CI 1.1 to 3.7; p < 0.001)",
}
ORDEM_PONTOS_PEDRO = [2, 10, 11, 4, 7, 8, 9, 3, 6, 5]   # quais itens pontuam primeiro, para nota = N


def _itens_pedro(nota: int) -> list[dict]:
    sim = {1, *ORDEM_PONTOS_PEDRO[:nota]}
    return [{"item": f"{n}. item PEDro", "atende": "sim" if n in sim else "nao", "justificativa": "",
             "trecho": TRECHOS_PEDRO[n] if n in sim else None} for n in range(1, 12)]


def _classe_pedro(nota: int) -> str:
    return "excelente" if nota >= 9 else "boa" if nota >= 6 else "regular" if nota >= 4 else "ruim"


def _verificacao(veredito="aprovado", nota=7):
    """Avaliação PEDro completa e coerente: itens 1-11, nota = itens 2-11 com 'sim', classificação calculada."""
    return {
        "pmid": "99999999", "versao_regras": validar.VERSAO_REGRAS, "veredito": veredito, "motivos": [],
        "qualidade": {"instrumento": "PEDro", "nota": nota, "classificacao": _classe_pedro(nota),
                      "itens": _itens_pedro(nota)},
        "integridade": {"resultado_script": "ok", "bloqueios": [], "ressalvas": []},
        "fidelidade": {"citacoes_aprovadas": True, "nao_encontrados": 0, "erros_de_extracao": []},
        "concorda_classificacao": True, "observacoes": "",
    }


def _gravar_checagens(integridade="ok", citacoes=True, ver=None, registros=None,
                      tipos=("Randomized Controlled Trial",), fonte_texto=None):
    """Grava as checagens que validar.py exige e o paper (ECR por padrão) em papers.jsonl."""
    p = _paper()
    p["tipos_publicacao"] = list(tipos)
    if fonte_texto:
        p["fonte_texto"] = fonte_texto
    comum.PAPERS.write_text(json.dumps(p) + "\n", encoding="utf-8")   # sobrescreve: cada chamada define o paper
    (comum.CHECAGENS / "99999999.integridade.json").write_text(
        json.dumps({"resultado": integridade, "checagens": {"registros": registros or []}}))
    (comum.CHECAGENS / "99999999.citacoes.json").write_text(json.dumps({"aprovado": citacoes}))
    (comum.CHECAGENS / "99999999.numeros.json").write_text(json.dumps({"possiveis_omissoes": []}))
    (comum.CHECAGENS / "99999999.citacoes_qualidade.json").write_text(
        json.dumps(checar_citacoes.checar_qualidade(ver or _verificacao(), TEXTO)))


def _validar_ver(ver, **kw) -> list[str]:
    """Grava a verificação e as checagens coerentes com ela; devolve os erros de validar.py."""
    _gravar_checagens(ver=ver, **kw)
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    return validar.validar("verificacao", "99999999")


def test_verificacao_coerente_passa(dados_tmp):
    assert _validar_ver(_verificacao()) == []


def test_verificador_nao_pode_aprovar_pedro_baixo_nem_contrariar_script(dados_tmp):
    erros = _validar_ver(_verificacao(nota=3), integridade="bloqueado")
    assert any("PEDro 3 < 4" in e for e in erros)
    assert any("o script deu 'bloqueado'" in e for e in erros)


def _itens(atendem: dict[int, str], ate: int) -> list[dict]:
    return [{"item": f"{n}. item", "atende": v, "justificativa": "",
             "trecho": "trecho" if v in ("sim", "parcial") else None}
            for n in range(1, ate + 1) for v in [atendem.get(n, "sim")]]


def test_nota_pedro_tem_de_bater_com_os_itens():
    q = {"instrumento": "PEDro", "nota": 8, "classificacao": "boa",
         "itens": _itens({6: "nao", 3: "nao_informado"}, 11)}   # itens 2-11 com 'sim': 8
    assert validar.regras_qualidade(q) == []
    q["nota"] = 9
    assert any("difere dos itens" in e for e in validar.regras_qualidade(q))


def test_amstar_nao_informado_em_dominio_critico_conta_como_falha():
    # caso 001: revisão só com abstract, domínios críticos não relatados
    q = {"instrumento": "AMSTAR2", "nota": None, "classificacao": "baixa",
         "itens": _itens({2: "nao_informado", 7: "nao_informado", 4: "parcial"}, 16)}
    assert any("exige 'criticamente_baixa'" in e for e in validar.regras_qualidade(q))
    q["classificacao"] = "criticamente_baixa"
    assert validar.regras_qualidade(q) == []
    q["itens"] = _itens({7: "nao", 4: "parcial"}, 16)   # uma falha crítica; 'parcial' não conta
    q["classificacao"] = "baixa"
    assert validar.regras_qualidade(q) == []


def test_item_de_qualidade_sem_numero_e_recusado():
    q = {"instrumento": "PEDro", "nota": 0, "classificacao": "ruim",
         "itens": [{"item": "Alocação aleatória", "atende": "nao", "justificativa": ""}]}
    assert any("começar pelo número" in e for e in validar.regras_qualidade(q))


def test_verificacao_sem_scripts_rodados_e_recusada(dados_tmp):
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao()))
    erros = validar.validar("verificacao", "99999999")
    assert any("checar_integridade.py não foi executado" in e for e in erros)


# ------------------------------------------------------------ PubMed / textos / integridade

def test_montar_query():
    crit = comum.carregar_criterios()
    cond = next(c for c in crit["escopo"]["condicoes"] if c["id"] == "patelofemoral")
    q = pubmed_search.montar_query(cond, crit["busca"], hoje=date(2026, 12, 7))
    assert '"Patellofemoral Pain Syndrome"[MeSH Terms]' in q
    assert '"2021/01/01"[Date - Publication]' in q
    assert '"Randomized Controlled Trial"[Publication Type]' in q
    assert q.count("(") == q.count(")")


def test_parse_pubmed_xml():
    p = pubmed_search.parse_pubmed_xml((FIX / "pubmed_sintetico.xml").read_text())[0]
    assert p["pmid"] == "99999999" and p["doi"] == "10.0000/synthetic.1" and p["pmcid"] == "PMC0000001"
    assert p["titulo"] == "Hip strengthening for patellofemoral pain"
    assert p["abstract"].startswith("BACKGROUND: Background text.")
    assert p["ano"] == 2024 and p["autores"] == "Silva et al." and p["status_medline"] == "MEDLINE"
    assert p["alertas_pubmed"][0]["tipo"] == "RetractionIn"


def test_jats_para_texto_inclui_tabelas_e_ignora_referencias():
    xml = """<article><front><article-meta><title-group><article-title>T</article-title></title-group>
    <abstract><p>Resumo.</p></abstract></article-meta></front>
    <body><sec><title>Methods</title><p>We did 3 sets.</p>
      <table-wrap><label>Table 1</label><caption><p>Protocol</p></caption>
        <table><tr><th>Exercise</th><th>Sets</th></tr><tr><td>Squat</td><td>3</td></tr></table></table-wrap>
    </sec></body><back><ref-list><ref>Reference X</ref></ref-list></back></article>"""
    txt = obter_texto.jats_para_texto(xml)
    assert "## Methods" in txt and "We did 3 sets." in txt and "Squat | 3" in txt
    assert "Reference X" not in txt


class _HttpSoFalhas:
    """Simula fontes fora do ar: todo GET para um host da lista lança o RetryError do 500 persistente."""
    def __init__(self, hosts_fora):
        self.hosts_fora = hosts_fora
        self.urls = []

    def get(self, url, **kw):
        import requests
        self.urls.append(url)
        if url.split("/")[2] in self.hosts_fora:
            raise requests.exceptions.RetryError("too many 500 error responses")
        raise AssertionError(f"GET inesperado: {url}")


def _paper_pmc(dados_tmp):
    p = {"pmid": "99999999", "titulo": "Synthetic BFR trial", "doi": "10.0000/synthetic.1",
         "pmcid": "PMC0000001", "abstract": "Synthetic abstract.", "status": "triado", "condicao": "lca"}
    comum.adicionar_papers([p])
    return p


def test_obter_texto_cai_para_abstract_se_europepmc_falha(dados_tmp, monkeypatch):
    monkeypatch.delenv("UNPAYWALL_EMAIL", raising=False)
    p = _paper_pmc(dados_tmp)
    res = obter_texto.obter("99999999", p, _HttpSoFalhas({"www.ebi.ac.uk"}))
    assert res["fonte_texto"] == "abstract"
    assert any("www.ebi.ac.uk" in a for a in res["avisos"])
    assert "Synthetic abstract." in (comum.TEXTOS / "99999999.txt").read_text(encoding="utf-8")
    assert comum.ler_papers()["99999999"]["fonte_texto"] == "abstract"


def test_obter_texto_tenta_unpaywall_se_europepmc_falha(dados_tmp, monkeypatch):
    monkeypatch.setenv("UNPAYWALL_EMAIL", "teste@example.org")
    chamadas = []
    def unpaywall_falso(doi, http, email, avisos=None):
        chamadas.append(doi)
        return "Full text. " * 600, "https://example.org/paper.pdf"
    monkeypatch.setattr(obter_texto, "texto_unpaywall", unpaywall_falso)
    p = _paper_pmc(dados_tmp)
    res = obter_texto.obter("99999999", p, _HttpSoFalhas({"www.ebi.ac.uk"}))
    assert chamadas == ["10.0000/synthetic.1"]
    assert res["fonte_texto"] == "texto_completo"
    assert any("www.ebi.ac.uk" in a for a in res["avisos"])


def test_obter_texto_sobrevive_a_falha_do_unpaywall(dados_tmp, monkeypatch):
    monkeypatch.setenv("UNPAYWALL_EMAIL", "teste@example.org")
    p = _paper_pmc(dados_tmp)
    res = obter_texto.obter("99999999", p, _HttpSoFalhas({"www.ebi.ac.uk", "api.unpaywall.org"}))
    assert res["fonte_texto"] == "abstract"
    assert {a.split()[0] for a in res["avisos"]} == {"www.ebi.ac.uk", "api.unpaywall.org"}


def test_achar_registros():
    regs = checar_integridade.achar_registros("Registered at NCT01234567 and RBR-6xyz12 (CRD42023456789).")
    assert {r["registro"] for r in regs} == {"ClinicalTrials.gov", "ReBEC", "PROSPERO"}


# ------------------------------------------------------------ estado e planilha

def _paper(pmid="99999999", status="encontrado"):
    return {"pmid": pmid, "titulo": "Synthetic", "doi": "10.0000/synthetic.1", "autores": "Silva et al.",
            "ano": 2024, "revista": "Synthetic Journal", "condicao": "patelofemoral", "status": status}


def test_estado_adiciona_sem_duplicar_e_valida_status(dados_tmp):
    assert comum.adicionar_papers([_paper()]) == ["99999999"]
    assert comum.adicionar_papers([_paper()]) == []
    comum.atualizar_paper("99999999", "triado", "ok")
    p = comum.ler_papers()["99999999"]
    assert p["status"] == "triado" and p["historico"][-1]["motivo"] == "ok"
    with pytest.raises(ValueError):
        comum.atualizar_paper("99999999", "status_inventado")


def _gravar_ver_planilha(ver):
    """Grava a verificação com as checagens coerentes, mantendo o paper (status, issn) já cadastrado:
    o portão de gerar_planilha revalida tudo com validar.py."""
    p = comum.ler_papers()["99999999"]
    _gravar_checagens(ver=ver)
    p["tipos_publicacao"] = ["Randomized Controlled Trial"]
    comum.PAPERS.write_text(json.dumps(p) + "\n", encoding="utf-8")
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))


def test_gerar_planilha(dados_tmp):
    from openpyxl import load_workbook
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    _gravar_ver_planilha(_verificacao())
    res = gerar_planilha.gerar(marcar=True)
    assert res["exercicios"] == 1
    wb = load_workbook(res["arquivo"])
    assert wb.sheetnames == ["Leia-me", "Específicos", "Programas", "Modalidades", "Referências"]
    assert wb["Programas"].max_row == 1 and wb["Modalidades"].max_row == 1
    linha = [c.value for c in wb["Específicos"][2]]
    assert linha[1] == "recomendado" and linha[8] == "10 por perna" and linha[13] == "não informado"
    assert linha[6] == "não informado"   # fase da reabilitação
    assert comum.ler_papers()["99999999"]["status"] == "na_planilha"


def test_planilha_aplica_correcao_do_verificador(dados_tmp):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    ver["concorda_classificacao"] = False
    ver["classificacao_corrigida"] = [{"exercicio": 0, "nivel": "nao_atende", "motivo": "teste"}]
    _gravar_ver_planilha(ver)
    linhas_ex, *_ = gerar_planilha.montar_linhas(comum.ler_papers(), {})
    assert [l[1] for l in linhas_ex] == ["nao_atende"]
    assert linhas_ex[0][2].startswith("Corrigido pelo verificador") and linhas_ex[0][2].endswith("teste")


def test_planilha_traz_justificativa_do_nivel(dados_tmp):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    _gravar_ver_planilha(_verificacao())
    linhas_ex, *_ = gerar_planilha.montar_linhas(comum.ler_papers(), {})
    assert linhas_ex[0][2] == EXTRACAO["exercicios"][0]["classificacao_satisfacao"]["justificativa"]


def test_planilha_ordena_por_nivel(dados_tmp):
    import copy
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"] = [copy.deepcopy(ext["exercicios"][0]) for _ in range(3)]
    for ex, nivel in zip(ext["exercicios"], ["nao_atende", "promissor", "recomendado"]):
        ex["classificacao_satisfacao"]["nivel"] = nivel
    _gravar_extracao(dados_tmp, ext)
    _gravar_ver_planilha(_verificacao())
    linhas_ex, *_ = gerar_planilha.montar_linhas(comum.ler_papers(), {})
    assert [l[1] for l in linhas_ex] == ["recomendado", "promissor", "nao_atende"]


def test_planilha_inclui_reprovado_por_qualidade_com_motivo(dados_tmp):
    from openpyxl import load_workbook
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao(veredito="reprovado", nota=2)
    ver["motivos"] = ["ECR com PEDro 2/10 (< 4)"]
    _gravar_ver_planilha(ver)
    res = gerar_planilha.gerar()
    assert res["exercicios"] == 1
    ws = load_workbook(res["arquivo"])["Específicos"]
    cab = [c.value for c in ws[1]]
    linha = dict(zip(cab, [c.value for c in ws[2]]))
    assert "Verificação" not in cab and "PEDro 2/10" in linha["Motivos/ressalvas"]
    assert ws.cell(row=2, column=cab.index("Qualidade") + 1).fill.fgColor.rgb.endswith(
        gerar_planilha.FAIXA_QUALIDADE["ruim"][1])


@pytest.mark.parametrize("texto,faixa", [
    ("PEDro 0/10", "ruim"), ("PEDro 3/10", "ruim"), ("PEDro 4/10", "regular"), ("PEDro 5/10", "regular"),
    ("PEDro 6/10", "bom"), ("PEDro 8/10", "bom"), ("PEDro 9/10", "excelente"), ("PEDro 10/10", "excelente"),
    ("AMSTAR2: alta", "bom"), ("AMSTAR2: moderada", "regular"), ("AMSTAR2: baixa", "baixa"),
    ("AMSTAR2: criticamente_baixa", "ruim"), ("PEDro: None", None),
])
def test_faixa_qualidade(texto, faixa):
    assert gerar_planilha.faixa_qualidade(texto) == faixa


@pytest.mark.parametrize("mudar", [
    lambda v: v["integridade"].update(resultado_script="bloqueado", bloqueios=["retratado"]),
    lambda v: v["fidelidade"].update(citacoes_aprovadas=False),
    lambda v: v["fidelidade"].update(erros_de_extracao=["dosagem errada"]),
])
def test_planilha_exclui_dado_nao_confiavel(dados_tmp, mudar):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao(veredito="reprovado")
    mudar(ver)
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert gerar_planilha.motivo_exclusao(ver)
    assert gerar_planilha.gerar()["exercicios"] == 0


def test_especificidade_exige_trecho(dados_tmp):
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["especificidade"] = {"nivel": "especifico", "trecho": None}
    _gravar_extracao(dados_tmp, ext)
    assert any("especificidade" in e for e in validar.validar("extracao", "99999999"))
    ext["exercicios"][0]["especificidade"] = {"nivel": "generico", "trecho": None}
    _gravar_extracao(dados_tmp, ext)
    assert not any("especificidade" in e for e in validar.validar("extracao", "99999999"))


def test_planilha_separa_abas_por_especificidade_e_correcao_do_verificador(dados_tmp):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    _gravar_ver_planilha(ver)
    assert gerar_planilha.montar_linhas(comum.ler_papers(), {})[1][0] == "específico"
    ver["especificidade_corrigida"] = [{"exercicio": 0, "nivel": "generico", "motivo": "teste"}]
    _gravar_ver_planilha(ver)
    assert gerar_planilha.montar_linhas(comum.ler_papers(), {})[1][0] == "modalidade"


# ------------------------------------------------------------ casos de regressão

def test_comparar_caso_assercoes():
    av = comparar_caso.avaliar
    assert av({"tipo": "contem", "caminho": "exercicios.*.repeticoes", "valor": "por perna"}, EXTRACAO)[0]
    assert not av({"tipo": "contem", "caminho": "exercicios.*.repeticoes", "valor": "por braço"}, EXTRACAO)[0]
    assert av({"tipo": "igual", "caminho": "tipo_estudo", "valor": "ECR"}, EXTRACAO)[0]
    assert av({"tipo": "nulo", "caminho": "exercicios.0.supervisionado"}, EXTRACAO)[0]
    assert av({"tipo": "existe_exercicio", "valor": "abdução de quadril"}, EXTRACAO)[0]
    assert av({"tipo": "nivel_exercicio", "exercicio": "abdução", "valor": "recomendado"}, EXTRACAO)[0]
    assert av({"tipo": "nao_contem", "caminho": "exercicios.*.nome", "valor": "TENS"}, EXTRACAO)[0]


# ------------------------------------------------------------ painel

def test_painel_mostra_agente_trabalhando_e_encerra_ao_marcar(dados_tmp, monkeypatch):
    import painel
    from datetime import datetime, timezone
    monkeypatch.setattr(comum, "ATIVIDADE", dados_tmp / "atividade.jsonl")
    comum.adicionar_papers([{**_paper(status="triado"), "fonte_texto": "texto_completo"}])
    comum.registrar_atividade("99999999", "revisor", "inicio")
    tela = painel.montar(comum.ler_papers(), comum.ler_atividade())
    assert "revisor      trabalhando: 99999999" in tela.replace("\033[32m", "").replace("\033[0m", "")
    comum.atualizar_paper("99999999", "extraido")
    tela = painel.montar(comum.ler_papers(), comum.ler_atividade())
    assert "trabalhando" not in tela and "Extraídos, aguardando verificador" in tela


def test_painel_ignora_trabalho_abandonado(dados_tmp, monkeypatch):
    import painel
    from datetime import datetime, timedelta, timezone
    ativ = [{"quando": "2026-01-01T10:00:00+00:00", "pmid": "1", "agente": "verificador", "acao": "inicio"}]
    tarde = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    assert painel.trabalhos_ativos(ativ, [], tarde)["verificador"] == []
    cedo = datetime(2026, 1, 1, 10, 5, tzinfo=timezone.utc)
    assert len(painel.trabalhos_ativos(ativ, [], cedo)["verificador"]) == 1


# ------------------------------------------------------------ números (contra alucinação)

def test_numero_sem_suporte_no_trecho_e_recusado():
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["series"] = "4"
    assert any("series" in e for e in checar_numeros.numeros_sem_suporte(ext))
    assert checar_numeros.numeros_sem_suporte(EXTRACAO) == []


def test_milhar_com_espaco_e_um_numero_so():
    # Caso 002: "15 684 participants" (BMJ) deve sustentar n_total = 15684
    assert "15684" in checar_numeros.numeros("involving 15 684 participants")
    assert "15684" in checar_numeros.numeros("15 684 people")
    assert checar_numeros.numeros("scores 3 4 5") == {"3", "4", "5"}
    ext = copy.deepcopy(EXTRACAO)
    ext["populacao"]["n_total"] = 15684
    ext["populacao"]["trecho"] = "217 randomised controlled trials involving 15 684 participants were included."
    assert not any("n_total" in e for e in checar_numeros.numeros_sem_suporte(ext))


MCID = comum.carregar_criterios()["mcid"]


def test_mcid_e_calculado_pelo_numero():
    ext = copy.deepcopy(EXTRACAO)
    assert checar_numeros.erros_mcid(ext, MCID) == []
    ext["desfechos"][0]["diferenca_entre_grupos"] = -1.5
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, MCID))
    ext["desfechos"][0]["diferenca_entre_grupos"] = None
    assert any("exige" in e for e in checar_numeros.erros_mcid(ext, MCID))


def test_mcid_diferenca_contra_o_exercicio_nao_atinge():
    """Dor (menor é melhor): +2,4 = o 1º grupo ficou com mais dor; |2,4| >= 2 não basta."""
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de["diferenca_entre_grupos"] = 2.4
    assert checar_numeros.a_favor_do_exercicio(de, MCID) is False
    assert any("contra" in e and "deve ser false" in e for e in checar_numeros.erros_mcid(ext, MCID))


def test_mcid_polaridade_maior_e_melhor():
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de.update(instrumento="KOOS dor (0-100)", mcid_chave="KOOS (cada subescala, 0-100)", mcid_referencia=8,
              diferenca_entre_grupos=9.0)
    assert checar_numeros.a_favor_do_exercicio(de, MCID) is True
    assert checar_numeros.erros_mcid(ext, MCID) == []
    de["diferenca_entre_grupos"] = -9.0
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, MCID))


def test_mcid_chave_tem_de_corresponder_ao_instrumento():
    ext = copy.deepcopy(EXTRACAO)
    ext["desfechos"][0]["mcid_chave"] = "KOOS (cada subescala, 0-100)"
    assert any("não corresponde" in e for e in checar_numeros.erros_mcid(ext, MCID))
    ext["desfechos"][0]["mcid_chave"] = "inexistente"
    assert any("não existe" in e for e in checar_numeros.erros_mcid(ext, MCID))


def test_mcid_valor_tem_de_corresponder_a_chave():
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de["mcid_referencia"] = 1.5                       # atribuído ao config, mas NPRS vale 2
    assert any("vale 2" in e for e in checar_numeros.erros_mcid(ext, MCID))
    de["mcid_fonte"] = None
    assert any("não tem mcid_fonte" in e for e in checar_numeros.erros_mcid(ext, MCID))
    de["mcid_fonte"] = "MCID de 1,5 declarado pelo paper"
    assert not any("mcid_referencia" in e for e in checar_numeros.erros_mcid(ext, MCID))


def test_mcid_conversao_de_escala_do_config_e_aceita():
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de.update(instrumento="VAS dor (0-10 cm)", mcid_chave="EVA/VAS dor (0-100 mm)", mcid_referencia=2,
              mcid_fonte="config/criterios.yaml: 20 mm convertido para 2 cm")
    assert checar_numeros.erros_mcid(ext, MCID) == []


def test_mcid_smd_positivo_e_a_favor():
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de.update(instrumento="Dor (SMD)", mcid_chave="SMD (meta-analise, sem unidade)", mcid_referencia=0.5,
              diferenca_entre_grupos=0.6)
    assert checar_numeros.erros_mcid(ext, MCID) == []
    de["diferenca_entre_grupos"] = -0.6
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, MCID))


def test_mcid_chave_obrigatoria_fora_do_legado():
    ext = copy.deepcopy(EXTRACAO)
    del ext["desfechos"][0]["mcid_chave"]
    assert any("falta mcid_chave" in e for e in checar_numeros.erros_mcid(ext, MCID))
    assert checar_numeros.erros_mcid(ext, MCID, legado=True) == []
    ext["desfechos"][0]["mcid_chave"] = None
    assert any("exigem mcid_chave" in e for e in checar_numeros.erros_mcid(ext, MCID, legado=True))


def test_omissao_de_dosagem_e_sinalizada():
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["series"] = None
    om = checar_numeros.possiveis_omissoes(ext, TEXTO)
    assert any(o["campo"] == "series" and "3 sets" in o["trechos_no_texto"][0] for o in om)


def test_resumo_com_numero_inventado_e_recusado():
    fontes = checar_numeros.numeros_fontes(EXTRACAO)
    assert checar_numeros.numeros_resumo_sem_fonte("3 séries de 10 por perna; NPRS 2,4", fontes) == []
    assert checar_numeros.numeros_resumo_sem_fonte("4 séries de 12", fontes)


# ------------------------------------------------------------ transições de status

def test_transicao_fora_do_fluxo_e_recusada(dados_tmp):
    comum.adicionar_papers([_paper()])
    with pytest.raises(ValueError, match="não permitida"):
        comum.atualizar_paper("99999999", "resumido")
    comum.atualizar_paper("99999999", "triado")
    assert comum.ler_papers()["99999999"]["status"] == "triado"


def test_aprovado_humano_so_pelo_comando_aprovar(dados_tmp):
    comum.adicionar_papers([_paper(status="resumido")])
    with pytest.raises(PermissionError):
        comum.atualizar_paper("99999999", "aprovado_humano")
    comum.atualizar_paper("99999999", "aprovado_humano", comando="aprovar")
    assert comum.ler_papers()["99999999"]["status"] == "aprovado_humano"


def test_todo_status_tem_transicoes_definidas():
    assert set(comum.TRANSICOES) == set(comum.STATUS)
    assert all(d in comum.STATUS for ds in comum.TRANSICOES.values() for d in ds)


def test_significancia_e_calculada_pelo_p_e_ic():
    ext = copy.deepcopy(EXTRACAO)
    assert checar_numeros.erros_significancia(ext) == []
    ext["desfechos"][0].update(p_valor=0.2, p_operador="=", ic95_inferior=-0.5, ic95_superior=3.7)
    assert any("dão false" in e for e in checar_numeros.erros_significancia(ext))
    ext["desfechos"][0].update(p_valor=None, ic95_inferior=None, ic95_superior=None)
    assert any("sem p_valor" in e for e in checar_numeros.erros_significancia(ext))


def test_razao_usa_valor_nulo_1():
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de.update(medida="razao", diferenca_entre_grupos=2.1, ic95_inferior=1.2, ic95_superior=3.6, p_valor=0.01,
              p_operador="=", mcid_chave=None, mcid_referencia=None, atinge_mcid=None)
    assert checar_numeros.significancia(de) is True
    assert checar_numeros.erros_significancia(ext) == []
    de.update(ic95_inferior=0.8, p_valor=0.3, significativo_entre_grupos=False)   # IC contém 1 (mas não 0)
    assert checar_numeros.significancia(de) is False
    assert checar_numeros.erros_significancia(ext) == []
    de.update(mcid_referencia=2)
    assert any("não tem MCID" in e for e in checar_numeros.erros_significancia(ext))
    de.update(mcid_referencia=None, ic95_inferior=-0.2)
    assert any("razão é sempre positiva" in e for e in checar_numeros.erros_significancia(ext))


def test_medida_obrigatoria_fora_do_legado():
    ext = copy.deepcopy(EXTRACAO)
    del ext["desfechos"][0]["medida"]
    assert any("falta medida" in e for e in checar_numeros.erros_significancia(ext))
    assert checar_numeros.erros_significancia(ext, legado=True) == []


def _divergente(ext):
    """p < 0,001 mas IC95% contém o 0: p e IC divergem."""
    ext["desfechos"][0].update(ic95_inferior=-3.7, ic95_superior=0.4)
    return ext


def test_divergencia_p_ic_nao_e_decidida_na_extracao():
    ext = _divergente(copy.deepcopy(EXTRACAO))
    de = ext["desfechos"][0]
    assert checar_numeros.divergencia_p_ic(de) and checar_numeros.significancia(de) is None
    assert checar_numeros.erros_significancia(ext) == []
    assert [d["desfecho"] for d in checar_numeros.divergencias_p_ic(ext)] == [0]


def test_divergencia_p_ic_exige_revisao_do_verificador(dados_tmp):
    ext = _divergente(copy.deepcopy(EXTRACAO))
    _gravar_extracao(dados_tmp, ext)
    ver = _verificacao()
    assert any("divergem" in e for e in _validar_ver(ver))
    ver["fidelidade"]["divergencias_p_ic_revisadas"] = [
        {"desfecho": 0, "conclusao": "vale_p", "justificativa": "teste"}]
    assert not any("p × IC" in e or "divergem" in e for e in _validar_ver(ver))
    ver["fidelidade"]["divergencias_p_ic_revisadas"][0]["conclusao"] = "vale_ic"   # extração diz true; IC dá false
    assert any("é erro_extracao" in e for e in _validar_ver(ver))
    ver["fidelidade"]["divergencias_p_ic_revisadas"][0]["conclusao"] = "erro_extracao"
    assert any("erros_de_extracao" in e and "p × IC" in e for e in _validar_ver(ver))


def test_divergencia_p_ic_revisada_sem_divergencia_e_recusada(dados_tmp):
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    ver["fidelidade"]["divergencias_p_ic_revisadas"] = [
        {"desfecho": 0, "conclusao": "vale_p", "justificativa": "teste"}]
    assert any("não tem divergência" in e for e in _validar_ver(ver))


def test_verificacao_exige_ressalvas_e_reprova_erro_de_extracao(dados_tmp):
    _gravar_extracao(dados_tmp, EXTRACAO)
    erros = _validar_ver(_verificacao(nota=5))
    assert any("aprovado_com_ressalvas" in e for e in erros) and not any("desatualizado" in e for e in erros)
    ver = _verificacao()
    ver["fidelidade"]["erros_de_extracao"] = ["dosagem errada"]
    assert any("deveria ser 'reprovado'" in e for e in _validar_ver(ver))


def test_correcao_do_verificador_segue_regras_de_nivel(dados_tmp):
    _gravar_checagens()
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["classificacao_satisfacao"]["nivel"] = "nao_atende"
    ext["desfechos"][0]["atinge_mcid"] = False
    ext["desfechos"][0]["diferenca_entre_grupos"] = -1.0
    _gravar_extracao(dados_tmp, ext)
    ver = _verificacao()
    ver["concorda_classificacao"] = False
    ver["classificacao_corrigida"] = [{"exercicio": 0, "nivel": "recomendado", "motivo": "teste"}]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert any("classificacao_corrigida" in e and "'recomendado' exige" in e
               for e in validar.validar("verificacao", "99999999"))


class _HttpFalso:
    """esearch paginado: 100 PMIDs ('1'..'100'); revisões são os pares."""
    def __init__(self):
        self.chamadas = []

    def get(self, url, timeout=None, params=None):
        self.chamadas.append(params)
        ids = [str(i) for i in range(1, 101)]
        if "Systematic Review" in params["term"] and "Randomized" not in params["term"]:
            ids = [i for i in ids if int(i) % 2 == 0]
        ini, n = params["retstart"], params["retmax"]

        class R:
            def raise_for_status(self): pass
            def json(self): return {"esearchresult": {"count": str(len(ids)), "idlist": ids[ini:ini + n]}}
        return R()


def test_busca_pagina_ate_achar_novos(monkeypatch):
    monkeypatch.setattr(pubmed_search, "pausa_ncbi", lambda: None)
    http = _HttpFalso()
    vistos = {str(i) for i in range(1, 46)}  # página de 25: a 1ª inteira e parte da 2ª já vistas
    novos = pubmed_search.pmids_novos("q", "relevancia", 5, vistos, http)
    assert novos == ["46", "47", "48", "49", "50"] and len(http.chamadas) == 2


def test_busca_prioriza_revisoes(monkeypatch):
    monkeypatch.setattr(pubmed_search, "pausa_ncbi", lambda: None)
    http = _HttpFalso()
    busca = {"termos_intervencao": ["exercise"], "tipos_estudo": ["Randomized Controlled Trial",
             "Systematic Review"], "anos": 5, "priorizar_revisoes": True}
    cond = {"id": "x", "termos_livres": ["knee"]}
    pmids = pubmed_search.pmids_novos(pubmed_search.montar_query(cond, busca, tipos=["Systematic Review"]),
                                      "relevancia", 3, set(), http)
    assert pmids == ["2", "4", "6"]


def test_jats_le_tabelas_do_floats_group():
    xml = """<article><front><article-meta><title-group><article-title>T</article-title></title-group>
    </article-meta></front><body><sec><title>Methods</title><p>See Table 2.</p></sec></body>
    <floats-group><table-wrap><label>Table 2</label><caption><p>Exercise protocol</p></caption>
      <table><tr><th>Exercise</th><th>Sets</th></tr><tr><td>Lunge</td><td>4</td></tr></table></table-wrap>
    </floats-group></article>"""
    txt = obter_texto.jats_para_texto(xml)
    assert "Table 2 Exercise protocol" in txt and "Lunge | 4" in txt


def test_unpaywall_pula_quem_nao_e_pdf(monkeypatch):
    class R:
        def __init__(self, status, js=None, content=b""):
            self.status_code, self._js, self.content = status, js, content
        def json(self): return self._js

    class Http:
        def get(self, url, params=None, timeout=None):
            if "unpaywall" in url:
                return R(200, {"best_oa_location": {"url_for_pdf": "https://x/a.pdf"},
                               "oa_locations": [{"url_for_pdf": "https://x/b.pdf"}]})
            return R(200, content=b"<html>" if url.endswith("a.pdf") else b"%PDF-1.7 ...")

    monkeypatch.setattr(obter_texto, "pdf_para_texto", lambda dados: "texto do pdf")
    assert obter_texto.texto_unpaywall("10.1/x", Http(), "contato@exemplo.org") == ("texto do pdf", "https://x/b.pdf")


def test_erro_menor_exige_ressalvas_e_nao_reprova(dados_tmp):
    _gravar_checagens()
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    ver["fidelidade"]["erros_menores"] = ["observacoes chama o registro de prospectivo"]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    erros = validar.validar("verificacao", "99999999")
    assert any("aprovado_com_ressalvas" in e for e in erros) and not any("'reprovado'" in e for e in erros)
    ver["veredito"] = "aprovado_com_ressalvas"
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert validar.validar("verificacao", "99999999") == []


def test_reabrir_devolve_a_triado_so_pelo_comando(dados_tmp):
    comum.adicionar_papers([_paper(status="na_planilha")])
    with pytest.raises(ValueError):
        comum.atualizar_paper("99999999", "triado")
    comum.atualizar_paper("99999999", "triado", "regra nova", comando="reabrir")
    assert comum.ler_papers()["99999999"]["status"] == "triado"


def test_melhora_intragrupo_calculada_de_basal_e_final():
    ext = copy.deepcopy(EXTRACAO)
    de = ext["desfechos"][0]
    de.update(basal_grupo=6.5, final_grupo=3.0, melhora_intragrupo=None, melhora_intragrupo_atinge_mcid=True)
    assert checar_numeros.melhora_intragrupo(de) == -3.5
    assert checar_numeros.erros_mcid(ext, MCID) == []
    de.update(final_grupo=5.5)
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, MCID))
    de.update(basal_grupo=3.0, final_grupo=6.5)        # dor piorou 3,5: não é melhora
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, MCID))


# ------------------------------------------------------------ qualidade (PEDro / AMSTAR 2)

def _amstar(atendem: dict[int, str], classificacao: str) -> dict:
    return {"instrumento": "AMSTAR2", "nota": None, "classificacao": classificacao, "itens": _itens(atendem, 16)}


def test_pedro_so_aceita_sim_nao_e_nao_informado():
    for valor in ("parcial", "nao_aplicavel"):
        q = {"instrumento": "PEDro", "nota": 9, "classificacao": "excelente", "itens": _itens({3: valor}, 11)}
        assert any("não existe na escala PEDro" in e for e in validar.regras_qualidade(q)), valor
    q = {"instrumento": "PEDro", "nota": 9, "classificacao": "excelente", "itens": _itens({3: "nao_informado"}, 11)}
    assert validar.regras_qualidade(q) == []


def test_amstar_parcial_so_nos_itens_com_sim_parcial():
    # já furou o validador: 'parcial' no item 11 (caso 003, PMID 43032781)
    assert any("item 11: 'parcial' só existe" in e
               for e in validar.regras_qualidade(_amstar({11: "parcial"}, "alta")))
    assert validar.regras_qualidade(_amstar({2: "parcial", 4: "parcial", 7: "parcial", 8: "parcial",
                                             9: "parcial"}, "alta")) == []


def test_amstar_nao_aplicavel_so_em_11_12_15_sem_meta_analise():
    sem_meta = {11: "nao_aplicavel", 12: "nao_aplicavel", 15: "nao_aplicavel"}
    assert validar.regras_qualidade(_amstar(sem_meta, "alta"), houve_meta_analise=False) == []
    assert any("tem meta-análise" in e
               for e in validar.regras_qualidade(_amstar(sem_meta, "alta"), houve_meta_analise=True))
    assert any("item 3: 'nao_aplicavel' só vale" in e
               for e in validar.regras_qualidade(_amstar({3: "nao_aplicavel"}, "alta")))
    # item 15 'nao_aplicavel' com o item 11 avaliado (houve meta-análise): incoerente (D1: < 10 estudos → 'nao')
    assert any("são todos 'nao_aplicavel'" in e
               for e in validar.regras_qualidade(_amstar({15: "nao_aplicavel"}, "alta")))


@pytest.mark.parametrize("itens, msg", [
    ([], "itens vazio"),
    (_itens({}, 3), "faltando [4, 5, 6, 7, 8, 9, 10, 11]"),
    (_itens({}, 11) + _itens({}, 1), "repetidos [1]"),
    (_itens({}, 12), "fora da escala [12]"),
])
def test_pedro_incompleto_ou_repetido_e_recusado(itens, msg):
    q = {"instrumento": "PEDro", "nota": 10, "classificacao": "excelente", "itens": itens}
    assert any(msg in e for e in validar.regras_qualidade(q)), validar.regras_qualidade(q)


def test_amstar_precisa_dos_16_itens_e_instrumento_outro_e_recusado():
    assert any("itens 1 a 16" in e for e in validar.regras_qualidade(
        {"instrumento": "AMSTAR2", "nota": None, "classificacao": "alta", "itens": _itens({}, 15)}))
    q = {"instrumento": "outro", "nota": None, "classificacao": "boa", "itens": _itens({}, 11)}
    assert any("'outro' não é aceito" in e for e in validar.regras_qualidade(q))
    assert validar.erros_schema(dict(_verificacao(), qualidade=q), "verificacao.schema.json")


def test_instrumento_tem_de_combinar_com_o_tipo_de_publicacao():
    pedro = {"instrumento": "PEDro", "nota": 10, "classificacao": "excelente", "itens": _itens({}, 11)}
    assert validar.regras_qualidade(pedro, ["Journal Article", "Randomized Controlled Trial"]) == []
    assert any("use AMSTAR2" in e for e in validar.regras_qualidade(pedro, ["Systematic Review"]))
    # ECR e revisão ao mesmo tempo: vale AMSTAR 2
    assert any("use AMSTAR2" in e for e in validar.regras_qualidade(
        pedro, ["Randomized Controlled Trial", "Network Meta-Analysis"]))
    assert any("use PEDro" in e for e in validar.regras_qualidade(_amstar({}, "alta"), ["Randomized Controlled Trial"]))


def test_nota_pedro_obrigatoria_e_amstar_sem_nota():
    q = {"instrumento": "PEDro", "nota": None, "classificacao": "excelente", "itens": _itens({}, 11)}
    assert any("nota PEDro obrigatória" in e for e in validar.regras_qualidade(q))
    q = _amstar({}, "alta")
    q["nota"] = 12
    assert any("use nota = null" in e for e in validar.regras_qualidade(q))


@pytest.mark.parametrize("nota, esperado", [(10, "excelente"), (9, "excelente"), (8, "boa"), (6, "boa"),
                                            (5, "regular"), (4, "regular"), (3, "ruim"), (0, "ruim")])
def test_classificacao_pedro_calculada(nota, esperado):
    q = _verificacao(nota=nota)["qualidade"]
    assert validar.classificar_qualidade(q) == esperado
    assert validar.regras_qualidade(q) == []


@pytest.mark.parametrize("atendem, esperado", [
    ({}, "alta"),
    ({3: "nao"}, "alta"),                                   # uma fraqueza não crítica
    ({3: "nao", 10: "nao_informado"}, "moderada"),          # mais de uma
    ({7: "nao", 3: "nao", 10: "nao"}, "baixa"),             # uma falha crítica (fraquezas não importam)
    ({2: "nao_informado", 15: "nao"}, "criticamente_baixa"),
    ({2: "parcial", 4: "parcial", 7: "parcial", 9: "parcial"}, "alta"),   # 'parcial' não é falha
])
def test_classificacao_amstar_calculada(atendem, esperado):
    assert validar.classificar_qualidade(_amstar(atendem, "x")) == esperado


def test_classificacao_diferente_da_calculada_e_recusada():
    # já furaram o validador: PEDro nota 3 'boa', AMSTAR 2 'alta' com 9 fraquezas, classificação 'otima'
    q = _verificacao(nota=3)["qualidade"]
    q["classificacao"] = "boa"
    assert any("difere da calculada 'ruim'" in e for e in validar.regras_qualidade(q))
    nove = {n: "nao" for n in (1, 3, 5, 6, 8, 10, 12, 14, 16)}
    assert any("exige 'moderada'" in e for e in validar.regras_qualidade(_amstar(nove, "alta")))
    assert validar.regras_qualidade(_amstar(nove, "moderada")) == []
    q = _verificacao(nota=8)["qualidade"]
    q["classificacao"] = "otima"
    assert any("difere da calculada 'boa'" in e for e in validar.regras_qualidade(q))
    # maiúsculas e espaços são normalizados
    assert validar.regras_qualidade(_amstar({2: "nao", 4: "nao"}, " Criticamente Baixa ")) == []


def test_sim_e_parcial_exigem_trecho():
    q = _verificacao(nota=8)["qualidade"]
    q["itens"][6]["trecho"] = ""     # item 7 'sim'
    assert any("item 7: 'sim' exige o trecho" in e for e in validar.regras_qualidade(q))
    q = _amstar({4: "parcial"}, "alta")
    q["itens"][3]["trecho"] = None
    assert any("item 4: 'parcial' exige o trecho" in e for e in validar.regras_qualidade(q))


def test_veredito_minimo_pelas_ressalvas(dados_tmp):
    # PEDro 4-5
    assert any("aprovado_com_ressalvas" in e for e in _validar_ver(_verificacao(nota=4)))
    # fonte só abstract (registrada no paper)
    erros = _validar_ver(_verificacao(), fonte_texto="abstract")
    assert any("aprovado_com_ressalvas" in e and "abstract" in e for e in erros)


def test_veredito_minimo_integridade_com_ressalvas(dados_tmp):
    ver = _verificacao()
    ver["integridade"].update(resultado_script="ressalvas", ressalvas=["registro retrospectivo (NCT01234567)"])
    assert any("aprovado_com_ressalvas" in e for e in _validar_ver(ver, integridade="ressalvas"))
    ver["veredito"] = "aprovado_com_ressalvas"
    assert _validar_ver(ver, integridade="ressalvas") == []


def _ver_amstar(atendem: dict[int, str], classificacao: str) -> dict:
    ver = _verificacao()
    ver["qualidade"] = _amstar(atendem, classificacao)
    for it in ver["qualidade"]["itens"]:
        if it["trecho"]:
            it["trecho"] = TRECHOS_PEDRO[1]          # qualquer trecho que exista no texto sintético
    return ver


def test_amstar_baixa_nao_pode_ser_aprovado(dados_tmp):
    ver = _ver_amstar({7: "nao"}, "baixa")
    erros = _validar_ver(ver, tipos=["Systematic Review"])
    assert any("aprovado_com_ressalvas" in e and "AMSTAR 2 baixa" in e for e in erros)
    ver["veredito"] = "aprovado_com_ressalvas"
    assert _validar_ver(ver, tipos=["Systematic Review"]) == []


def test_trecho_de_qualidade_inexistente_reprova(dados_tmp):
    ver = _verificacao()
    ver["qualidade"]["itens"][2]["trecho"] = "Randomisation was performed by a central web-based system"
    assert not checar_citacoes.checar_qualidade(ver, TEXTO)["aprovado"]
    erros = _validar_ver(ver)
    assert any("deveria ser 'reprovado'" in e and "trecho inexistente" in e for e in erros)
    assert any("inclua em motivos" in e for e in erros)
    ver["veredito"] = "reprovado"
    ver["motivos"] = [validar.MOTIVO_TRECHO_QUALIDADE]
    assert _validar_ver(ver) == []


def test_checagem_dos_trechos_de_qualidade_ausente_ou_desatualizada(dados_tmp):
    _gravar_checagens()
    (comum.CHECAGENS / "99999999.citacoes_qualidade.json").unlink()
    ver = _verificacao()
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert any("--verificacao não foi executado" in e for e in validar.validar("verificacao", "99999999"))
    _gravar_checagens(ver=_verificacao(nota=5))      # checagem feita sobre outra versão dos itens
    assert any("desatualizado" in e for e in validar.validar("verificacao", "99999999"))


def test_checar_citacoes_cli_grava_checagem_da_verificacao(dados_tmp, monkeypatch):
    (comum.TEXTOS / "99999999.txt").write_text(TEXTO, encoding="utf-8")
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao()))
    monkeypatch.setattr(sys, "argv", ["checar_citacoes.py", "99999999", "--verificacao"])
    assert checar_citacoes.main() == 0
    res = json.loads((comum.CHECAGENS / "99999999.citacoes_qualidade.json").read_text(encoding="utf-8"))
    assert res["aprovado"] and res["total"] == 8 and res["itens"][0]["caminho"] == "qualidade.itens[0].trecho"
    assert not (comum.CHECAGENS / "99999999.citacoes.json").exists()


def test_registro_retrospectivo_do_nct():
    assert checar_integridade.data_parcial("2024-09") == date(2024, 9, 1)
    assert checar_integridade.data_parcial("2024-09-15") == date(2024, 9, 15)
    regs = [{"registro": "ClinicalTrials.gov", "id": "NCT07679464", "primeiro_envio": "2026-06-25",
             "data_inicio": "2023-06"},
            {"registro": "ClinicalTrials.gov", "id": "NCT01234567", "primeiro_envio": "2023-05-30",
             "data_inicio": "2023-06"},
            {"registro": "ClinicalTrials.gov", "id": "NCT07654321", "primeiro_envio": "2023-06-01",
             "data_inicio": "2023-06"},       # mesmo dia (início parcial = dia 1): não é retrospectivo
            {"registro": "PROSPERO", "id": "CRD42023456789"}]
    r = checar_integridade.ressalvas_registro(regs)
    assert len(r) == 1 and r[0].startswith("registro retrospectivo (NCT07679464)")


def test_prospero_encontrado_impede_item_2_nao_informado(dados_tmp):
    prospero = [{"registro": "PROSPERO", "id": "CRD420251177632"}]
    ver = _ver_amstar({2: "nao_informado", 7: "nao"}, "criticamente_baixa")
    ver["veredito"] = "reprovado"
    erros = _validar_ver(ver, tipos=["Systematic Review"], registros=prospero)
    assert any("PROSPERO (CRD420251177632)" in e for e in erros)
    ver = _ver_amstar({2: "parcial", 7: "nao"}, "baixa")
    ver["veredito"] = "aprovado_com_ressalvas"
    assert _validar_ver(ver, tipos=["Systematic Review"], registros=prospero) == []


def test_planilha_traz_citacoes_e_so_mostra_jif_cadastrado(dados_tmp):
    from openpyxl import load_workbook
    comum.adicionar_papers([{**_paper(status="aprovado_humano"), "issn": "1234-5678"}])
    _gravar_extracao(dados_tmp, EXTRACAO)
    _gravar_ver_planilha(_verificacao())
    wb = load_workbook(gerar_planilha.gerar()["arquivo"])
    cab =[c.value for c in wb["Específicos"][1]]
    assert cab[-1] == "Citações" and "Impact factor (JIF)" not in cab   # sem JIF conferido, sem coluna
    assert wb["Específicos"][2][len(cab) - 1].value is None             # sem citação: célula vazia

    metricas.METRICAS.write_text(json.dumps({"99999999": {"citacoes": 12, "fonte": "OpenAlex"}}))
    metricas.IMPACT_FACTOR.write_text(
        "revistas:\n  '1234-5678': {jif: 4.5, ano_jcr: 2026, fonte: teste}\n  '1111-1111': {jif: 2.0}\n")
    assert set(metricas.carregar_impact_factor()) == {"1234-5678"}      # sem fonte não conta
    wb = load_workbook(gerar_planilha.gerar()["arquivo"])
    linha = [c.value for c in wb["Específicos"][2]]
    assert [c.value for c in wb["Específicos"][1]][-2:] == ["Citações", "Impact factor (JIF)"]
    assert linha[-2:] == [12, 4.5]
    assert [c.value for c in wb["Referências"][2]][-2:] == [12, 4.5]


def _fase(nivel, base, trecho, tempo=None):
    f = {"nivel": nivel, "base": base, "trecho": trecho}
    if tempo:
        f["tempo"] = tempo
    return f


def test_fase_reabilitacao_por_termo_e_por_tempo():
    crit = {"aguda_ate_semanas": 6, "subaguda_ate_semanas": 12}
    ok = [
        _fase("cronica", "termo", "participants with chronic patellar tendinopathy"),
        _fase("subaguda", "termo", "patients with subacute knee pain"),
        _fase("aguda", "termo", "patients with an acute knee injury"),
        _fase("cronica", "tempo", "knee pain for at least three months", {"min": 3, "max": None, "unidade": "meses"}),
        _fase("cronica", "tempo", "symptoms for more than 12 weeks",
              {"min": 12, "max": None, "unidade": "semanas", "min_exclusivo": True}),
        _fase("aguda", "tempo", "exercise started 2 weeks after surgery", {"min": 2, "max": 2, "unidade": "semanas"}),
    ]
    for f in ok:
        assert validar.erros_fase("ex", f, crit) == [], f
    ruins = [
        _fase("aguda", "termo", "patients with subacute knee pain"),              # subacute não é acute
        _fase("cronica", "termo", "patients with knee osteoarthritis"),           # sem o termo
        _fase("subaguda", "tempo", "knee pain for at least 3 months", {"min": 3, "max": None, "unidade": "meses"}),
        _fase("cronica", "tempo", "knee pain for at least 4 months", {"min": 3, "max": None, "unidade": "meses"}),
        _fase("aguda", "tempo", "started 2 to 10 weeks after surgery", {"min": 2, "max": 10, "unidade": "semanas"}),
        _fase("cronica", "tempo", "knee pain for at least 3 months"),             # tempo faltando
        _fase("aguda", "tempo", "at least four weeks after surgery", {"min": 4, "max": None, "unidade": "semanas"}),
    ]
    for f in ruins:
        assert validar.erros_fase("ex", f, crit), f


def test_planilha_mostra_fase_da_reabilitacao(dados_tmp):
    ext = json.loads(json.dumps(EXTRACAO))
    ext["exercicios"][0]["fase_reabilitacao"] = _fase("cronica", "termo", "chronic")
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, ext)
    _gravar_ver_planilha(_verificacao())
    assert gerar_planilha.montar_linhas(comum.ler_papers(), {})[0][0][6] == "crônica"


# --- texto completo obrigatório (config/criterios.yaml → texto_completo) ---

def test_obter_texto_recusa_pdf_curto_como_texto_completo(dados_tmp, monkeypatch):
    monkeypatch.setenv("UNPAYWALL_EMAIL", "teste@example.org")
    monkeypatch.setattr(obter_texto, "texto_unpaywall",
                        lambda doi, http, email, avisos=None: ("Short. " * 300, "https://example.org/p.pdf"))
    res = obter_texto.obter("99999999", _paper_pmc(dados_tmp), _HttpSoFalhas({"www.ebi.ac.uk"}))
    assert res["fonte_texto"] == "abstract"


def test_obter_texto_jats_sem_body_nao_e_texto_completo(dados_tmp, monkeypatch):
    monkeypatch.delenv("UNPAYWALL_EMAIL", raising=False)
    xml = ("<article><front><article-meta><title-group><article-title>T</article-title></title-group>"
           "<abstract><p>" + "Abstract only. " * 800 + "</p></abstract></article-meta></front></article>")
    class Http:
        def get(self, url, **kw):
            return type("R", (), {"status_code": 200, "text": xml})()
    res = obter_texto.obter("99999999", _paper_pmc(dados_tmp), Http())
    assert res["fonte_texto"] == "abstract"


def test_so_abstract_nao_vira_extraido(dados_tmp):
    comum.adicionar_papers([{**_paper(status="triado"), "fonte_texto": "abstract"}])
    with pytest.raises(ValueError, match="sem texto completo"):
        comum.atualizar_paper("99999999", "extraido")
    comum.atualizar_paper("99999999", "excluido_revisao", "sem texto completo")


def test_sem_texto_exclui_paper_ja_na_planilha(dados_tmp):
    comum.adicionar_papers([{**_paper(status="na_planilha"), "fonte_texto": "abstract"},
                            {**_paper("88888888", status="na_planilha"), "fonte_texto": "texto_completo"}])
    comum.atualizar_paper("99999999", "excluido_revisao", "x", comando="sem-texto")
    assert comum.ler_papers()["99999999"]["status"] == "excluido_revisao"
    with pytest.raises(ValueError, match="fonte_texto"):
        comum.atualizar_paper("88888888", "excluido_revisao", "x", comando="sem-texto")
    with pytest.raises(ValueError, match="não permitida"):
        comum.atualizar_paper("88888888", "excluido_revisao", "x")


def test_validar_recusa_extracao_incluida_so_pelo_abstract(dados_tmp):
    ext = copy.deepcopy(EXTRACAO)
    ext["fonte_texto"] = "abstract"
    assert any("texto_completo.obrigatorio" in e for e in validar.regras_extracao(ext, None))


# --- portão de revalidação (versao_regras) ---

def test_planilha_barra_verificacao_de_regras_antigas(dados_tmp):
    comum.adicionar_papers([_paper(status="na_planilha")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    del ver["versao_regras"]                          # verificação legada
    _gravar_ver_planilha(ver)
    assert any("versao_regras" in e for e in gerar_planilha.portao("99999999"))
    assert gerar_planilha.gerar()["exercicios"] == 0
    ver["versao_regras"] = validar.VERSAO_REGRAS
    _gravar_ver_planilha(ver)
    assert gerar_planilha.portao("99999999") == []
    assert gerar_planilha.gerar()["exercicios"] == 1


def test_planilha_recalcula_nota_e_classificacao():
    q = {"instrumento": "PEDro", "nota": 9, "classificacao": "excelente", "itens": _itens_pedro(5)}
    assert gerar_planilha.qualidade_recalculada(q) == "PEDro 5/10"
    q = {"instrumento": "AMSTAR2", "nota": None, "classificacao": "alta",
         "itens": _itens({2: "nao", 7: "nao"}, 16)}
    assert gerar_planilha.qualidade_recalculada(q) == "AMSTAR2: criticamente_baixa"


def test_reverificar_devolve_a_extraido_so_pelo_comando(dados_tmp):
    comum.adicionar_papers([{**_paper(status="na_planilha"), "fonte_texto": "texto_completo"}])
    with pytest.raises(ValueError):
        comum.atualizar_paper("99999999", "extraido")
    comum.atualizar_paper("99999999", "extraido", "regras novas", comando="reverificar")
    assert comum.ler_papers()["99999999"]["status"] == "extraido"


def test_revalidar_escolhe_destino_de_cada_paper(dados_tmp):
    import estado
    comum.adicionar_papers([{**_paper(status="na_planilha"), "fonte_texto": "texto_completo"}])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    del ver["versao_regras"]
    _gravar_ver_planilha(ver)
    assert [(i["pmid"], i["acao"]) for i in estado.plano_revalidacao()] == [("99999999", "reverificar")]
    p = comum.ler_papers()["99999999"]
    p["fonte_texto"] = "abstract"
    comum.PAPERS.write_text(json.dumps(p) + "\n", encoding="utf-8")
    assert estado.plano_revalidacao()[0]["acao"] == "sem-texto"
    ver["versao_regras"] = validar.VERSAO_REGRAS
    p["fonte_texto"] = "texto_completo"
    comum.PAPERS.write_text(json.dumps(p) + "\n", encoding="utf-8")
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert estado.plano_revalidacao() == []
