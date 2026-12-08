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
import checar_integridade  # noqa: E402
import comparar_caso  # noqa: E402
import comum  # noqa: E402
import gerar_planilha  # noqa: E402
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
        for mod in (validar, gerar_planilha, checar_citacoes, checar_integridade, obter_texto):
            if hasattr(mod, nome):
                monkeypatch.setattr(mod, nome, pasta)
    monkeypatch.setattr(comum, "PAPERS", tmp_path / "papers.jsonl")
    monkeypatch.setattr(gerar_planilha, "SAIDA", tmp_path / "planilha.xlsx")
    return tmp_path


# ------------------------------------------------------------ citações

def test_normalizar_unifica_aspas_tracos_e_espacos():
    assert checar_citacoes.normalizar("3 × 10 –  “reps”\n per  leg") == '3 x 10 - "reps" per leg'


def test_citacoes_da_extracao_sintetica_passam():
    res = checar_citacoes.checar(EXTRACAO, TEXTO)
    assert res["aprovado"], [i for i in res["itens"] if i["resultado"] != "exato"]
    assert res["total"] == 6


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


def _verificacao(veredito="aprovado", nota=7):
    return {
        "pmid": "99999999", "veredito": veredito, "motivos": [],
        "qualidade": {"instrumento": "PEDro", "nota": nota, "classificacao": "boa", "itens": []},
        "certeza": "moderada",
        "integridade": {"resultado_script": "ok", "bloqueios": [], "ressalvas": []},
        "fidelidade": {"citacoes_aprovadas": True, "nao_encontrados": 0, "erros_de_extracao": []},
        "concorda_classificacao": True, "observacoes": "",
    }


def _gravar_checagens(integridade="ok", citacoes=True):
    (comum.CHECAGENS / "99999999.integridade.json").write_text(json.dumps({"resultado": integridade}))
    (comum.CHECAGENS / "99999999.citacoes.json").write_text(json.dumps({"aprovado": citacoes}))


def test_verificacao_coerente_passa(dados_tmp):
    _gravar_checagens()
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao()))
    assert validar.validar("verificacao", "99999999") == []


def test_verificador_nao_pode_aprovar_pedro_baixo_nem_contrariar_script(dados_tmp):
    _gravar_checagens(integridade="bloqueado")
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao(nota=3)))
    erros = validar.validar("verificacao", "99999999")
    assert any("PEDro 3 < 4" in e for e in erros)
    assert any("o script deu 'bloqueado'" in e for e in erros)


def _itens(atendem: dict[int, str], ate: int) -> list[dict]:
    return [{"item": f"{n}. item", "atende": atendem.get(n, "sim"), "justificativa": ""} for n in range(1, ate + 1)]


def test_nota_pedro_tem_de_bater_com_os_itens():
    q = {"instrumento": "PEDro", "nota": 8, "classificacao": "boa",
         "itens": _itens({6: "nao", 3: "nao_informado"}, 11)}   # itens 2-11 com 'sim': 8
    assert validar.regras_qualidade(q) == []
    q["nota"] = 9
    assert any("difere dos itens" in e for e in validar.regras_qualidade(q))


def test_amstar_nao_informado_em_dominio_critico_conta_como_falha():
    # caso 001: revisão só com abstract, domínios críticos não relatados
    q = {"instrumento": "AMSTAR2", "nota": None, "classificacao": "baixa",
         "itens": _itens({2: "nao_informado", 7: "nao_informado", 13: "parcial"}, 16)}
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


def test_gerar_planilha(dados_tmp):
    from openpyxl import load_workbook
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao()))
    res = gerar_planilha.gerar(marcar=True)
    assert res["exercicios"] == 1
    wb = load_workbook(res["arquivo"])
    assert wb.sheetnames == ["Leia-me", "Exercícios", "Referências"]
    linha = [c.value for c in wb["Exercícios"][2]]
    assert linha[1] == "recomendado" and linha[6] == "10 por perna" and linha[11] == "não informado"
    assert comum.ler_papers()["99999999"]["status"] == "na_planilha"


def test_planilha_aplica_correcao_do_verificador(dados_tmp):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    ver["concorda_classificacao"] = False
    ver["classificacao_corrigida"] = [{"exercicio": 0, "nivel": "nao_atende", "motivo": "teste"}]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert gerar_planilha.gerar()["exercicios"] == 0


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
    comum.adicionar_papers([_paper(status="triado")])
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
