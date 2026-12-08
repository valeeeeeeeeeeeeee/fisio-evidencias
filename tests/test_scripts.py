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
    (comum.CHECAGENS / "99999999.numeros.json").write_text(json.dumps({"possiveis_omissoes": []}))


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
        return "Full text. " * 300, "https://example.org/paper.pdf"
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


def test_gerar_planilha(dados_tmp):
    from openpyxl import load_workbook
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao()))
    res = gerar_planilha.gerar(marcar=True)
    assert res["exercicios"] == 1
    wb = load_workbook(res["arquivo"])
    assert wb.sheetnames == ["Leia-me", "Específicos", "Programas", "Modalidades", "Referências"]
    assert wb["Programas"].max_row == 1 and wb["Modalidades"].max_row == 1
    linha = [c.value for c in wb["Específicos"][2]]
    assert linha[1] == "recomendado" and linha[7] == "10 por perna" and linha[12] == "não informado"
    assert comum.ler_papers()["99999999"]["status"] == "na_planilha"


def test_planilha_aplica_correcao_do_verificador(dados_tmp):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    ver["concorda_classificacao"] = False
    ver["classificacao_corrigida"] = [{"exercicio": 0, "nivel": "nao_atende", "motivo": "teste"}]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    linhas_ex, _, _ = gerar_planilha.montar_linhas(comum.ler_papers(), {})
    assert [l[1] for l in linhas_ex] == ["nao_atende"]


def test_planilha_ordena_por_nivel(dados_tmp):
    import copy
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"] = [copy.deepcopy(ext["exercicios"][0]) for _ in range(3)]
    for ex, nivel in zip(ext["exercicios"], ["nao_atende", "promissor", "recomendado"]):
        ex["classificacao_satisfacao"]["nivel"] = nivel
    _gravar_extracao(dados_tmp, ext)
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(_verificacao()))
    linhas_ex, _, _ = gerar_planilha.montar_linhas(comum.ler_papers(), {})
    assert [l[1] for l in linhas_ex] == ["recomendado", "promissor", "nao_atende"]


def test_planilha_inclui_reprovado_por_qualidade_com_motivo(dados_tmp):
    from openpyxl import load_workbook
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao(veredito="reprovado", nota=2)
    ver["motivos"] = ["ECR com PEDro 2/10 (< 4)"]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    res = gerar_planilha.gerar()
    assert res["exercicios"] == 1
    ws = load_workbook(res["arquivo"])["Específicos"]
    cab = [c.value for c in ws[1]]
    linha = dict(zip(cab, [c.value for c in ws[2]]))
    assert linha["Verificação"] == "reprovado" and "PEDro 2/10" in linha["Motivos/ressalvas"]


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


def test_planilha_mostra_especificidade_e_correcao_do_verificador(dados_tmp):
    comum.adicionar_papers([_paper(status="aprovado_humano")])
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao()
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert gerar_planilha.montar_linhas(comum.ler_papers(), {})[0][0][2] == "específico"
    ver["especificidade_corrigida"] = [{"exercicio": 0, "nivel": "generico", "motivo": "teste"}]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert gerar_planilha.montar_linhas(comum.ler_papers(), {})[0][0][2] == "modalidade"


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


def test_mcid_e_calculado_pelo_numero():
    ext = copy.deepcopy(EXTRACAO)
    ext["desfechos"][0]["diferenca_entre_grupos"] = 1.5
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, {"NPRS": 2}))
    ext["desfechos"][0]["diferenca_entre_grupos"] = None
    assert any("exige" in e for e in checar_numeros.erros_mcid(ext, {"NPRS": 2}))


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


def test_verificacao_exige_ressalvas_e_reprova_erro_de_extracao(dados_tmp):
    _gravar_checagens()
    _gravar_extracao(dados_tmp, EXTRACAO)
    ver = _verificacao(nota=5)
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert any("aprovado_com_ressalvas" in e for e in validar.validar("verificacao", "99999999"))
    ver = _verificacao()
    ver["fidelidade"]["erros_de_extracao"] = ["dosagem errada"]
    (comum.VERIFICACOES / "99999999.json").write_text(json.dumps(ver))
    assert any("deveria ser 'reprovado'" in e for e in validar.validar("verificacao", "99999999"))


def test_correcao_do_verificador_segue_regras_de_nivel(dados_tmp):
    _gravar_checagens()
    ext = copy.deepcopy(EXTRACAO)
    ext["exercicios"][0]["classificacao_satisfacao"]["nivel"] = "nao_atende"
    ext["desfechos"][0]["atinge_mcid"] = False
    ext["desfechos"][0]["diferenca_entre_grupos"] = 1.0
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
    assert checar_numeros.melhora_intragrupo(de) == 3.5
    assert checar_numeros.erros_mcid(ext, {"NPRS": 2}) == []
    de.update(final_grupo=5.5)
    assert any("deve ser false" in e for e in checar_numeros.erros_mcid(ext, {"NPRS": 2}))
