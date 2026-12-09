#!/usr/bin/env python3
"""Valida extrações e verificações: formato (JSON Schema) + regras de consistência.

As regras aqui são a "validação automática" do pipeline: o agente não consegue entregar
um arquivo que as viole. Quando um erro de agente puder ser pego por regra, adicione-a aqui.

Uso:
  python3 scripts/validar.py extracao PMID [--arquivo caminho.json]
  python3 scripts/validar.py verificacao PMID [--arquivo caminho.json]
  python3 scripts/validar.py resumo PMID        (números do resumo têm de existir nas fontes)
Código de saída 1 se houver erros.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

import checar_citacoes
import checar_numeros
from comum import (CHECAGENS, EXTRACOES, MOTIVO_SEM_TEXTO, SCHEMAS, VERIFICACOES, carregar_criterios,
                   exige_texto_completo, ler_papers)

DOMINIOS_SATISFACAO = {"dor", "funcao", "satisfacao"}
AMSTAR2_CRITICOS = {2, 4, 7, 9, 11, 13, 15}
AMSTAR2_PARCIAL = {2, 4, 7, 8, 9}          # únicos itens com "sim parcial" no instrumento
AMSTAR2_NAO_APLICAVEL = {11, 12, 15}       # só quando não houve meta-análise
PEDRO_VALORES = {"sim", "nao", "nao_informado"}
FALHA = {"nao", "nao_informado"}  # item não relatado conta como não atendido (PEDro e AMSTAR 2)
TIPOS_REVISAO = {"Systematic Review", "Meta-Analysis", "Network Meta-Analysis"}
TIPOS_META = {"Meta-Analysis", "Network Meta-Analysis"}
MOTIVO_TRECHO_QUALIDADE = "avaliação de qualidade com trecho inexistente: refazer"
# Versão das regras da verificação (este arquivo, a skill e as seções verificacao/satisfacao/mcid do critério).
# Some 1 sempre que uma regra mudar: toda verificação gravada com versão anterior deixa de valer e volta à fila
# (python3 scripts/estado.py revalidar).
VERSAO_REGRAS = 1


def erros_schema(dados: dict, schema_nome: str) -> list[str]:
    schema = json.loads((SCHEMAS / schema_nome).read_text(encoding="utf-8"))
    v = Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path)) or '(raiz)'}: {e.message}"
            for e in sorted(v.iter_errors(dados), key=lambda e: list(map(str, e.absolute_path)))]


def erros_nivel(rot: str, nivel: str, desfechos_base: list[int], desfechos: list[dict]) -> list[str]:
    """Regras de satisfação de config/criterios.yaml, iguais para o revisor e para a correção do verificador."""
    erros, base = [], []
    for idx in desfechos_base:
        if idx >= len(desfechos):
            erros.append(f"{rot}: desfechos_base aponta índice {idx}, que não existe")
        else:
            base.append(desfechos[idx])
    relevantes = [b for b in base if b["dominio"] in DOMINIOS_SATISFACAO]
    if nivel == "recomendado":
        if not any(b["significativo_entre_grupos"] is True and b["atinge_mcid"] is True for b in relevantes):
            erros.append(f"{rot}: 'recomendado' exige desfecho de dor/função/satisfação com diferença "
                         "entre grupos significativa E >= MCID (significativo_entre_grupos e atinge_mcid = true)")
    elif nivel == "promissor":
        if not any(b["melhora_intragrupo_atinge_mcid"] is True or b["atinge_mcid"] is True for b in relevantes):
            erros.append(f"{rot}: 'promissor' exige desfecho de dor/função/satisfação com melhora >= MCID")
    if nivel != "nao_atende" and not desfechos_base:
        erros.append(f"{rot}: nível '{nivel}' sem desfechos_base")
    return erros


SEMANAS_POR = {"dias": 1 / 7, "semanas": 1, "meses": 52 / 12, "anos": 52}
TERMO_FASE = {"aguda": r"(?<!sub-)\bacute", "subaguda": r"\bsub-?acute", "cronica": r"\bchronic"}


def fase_por_tempo(semanas: float, crit: dict) -> str:
    if semanas < crit.get("aguda_ate_semanas", 6):
        return "aguda"
    return "subaguda" if semanas <= crit.get("subaguda_ate_semanas", 12) else "cronica"


def erros_fase(rot: str, f: dict | None, crit: dict) -> list[str]:
    """Fase da reabilitação: termo presente no trecho, ou tempo do trecho classificado pelos cortes do critério."""
    if not f:
        return []
    rot = f"{rot}: fase_reabilitacao"
    if f["base"] == "termo":
        if not re.search(TERMO_FASE[f["nivel"]], f["trecho"], re.I):
            return [f"{rot} '{f['nivel']}' por termo, mas o trecho não usa o termo correspondente (acute/subacute/chronic)"]
        return []
    t = f.get("tempo")
    if not t:
        return [f"{rot}: base 'tempo' exige o campo tempo (min, max, unidade)"]
    erros = []
    nums = checar_numeros.numeros(f["trecho"], palavras=True)
    for v in (t["min"], t["max"]):
        if v is not None and checar_numeros._canon(f"{v:g}") not in nums:
            erros.append(f"{rot}: tempo {v:g} não aparece no trecho")
    extremos = [t["min"] * SEMANAS_POR[t["unidade"]] + (1e-6 if t.get("min_exclusivo") else 0)]
    # max null = sem teto ("at least X"): a faixa vai até o infinito, então só é uma fase se já for crônica
    extremos.append(float("inf") if t["max"] is None else t["max"] * SEMANAS_POR[t["unidade"]])
    fases = {fase_por_tempo(s, crit) for s in extremos}
    if len(fases) > 1:
        erros.append(f"{rot}: a faixa de tempo cruza fases ({', '.join(sorted(fases))}); deixe null")
    elif fases != {f["nivel"]}:
        erros.append(f"{rot}: pelo tempo informado a fase é '{fases.pop()}', não '{f['nivel']}'")
    return erros


def regras_extracao(d: dict, paper: dict | None) -> list[str]:
    erros = []
    crit_fase = carregar_criterios().get("fase_reabilitacao", {})
    nomes_grupos = {g["nome"] for g in d["grupos"]}
    if d["triagem"]["incluido"] and d["fonte_texto"] != "texto_completo" and exige_texto_completo():
        erros.append("extração só pelo abstract: config/criterios.yaml → texto_completo.obrigatorio; "
                     f"grave triagem.incluido = false e marque excluido_revisao ({MOTIVO_SEM_TEXTO})")
    if d["triagem"]["incluido"] and not d["exercicios"]:
        erros.append("triagem.incluido = true mas nenhum exercício foi extraído")
    if paper and paper.get("fonte_texto") and paper["fonte_texto"] != d["fonte_texto"]:
        erros.append(f"fonte_texto '{d['fonte_texto']}' difere do registrado ({paper['fonte_texto']})")
    for i, ex in enumerate(d["exercicios"]):
        rot = f"exercicios[{i}] ({ex['nome']})"
        if nomes_grupos and ex["grupo"] is not None and ex["grupo"] not in nomes_grupos:
            erros.append(f"{rot}: grupo '{ex['grupo']}' não existe em 'grupos'")
        esp = ex["especificidade"]
        if esp["nivel"] != "generico" and not esp["trecho"]:
            erros.append(f"{rot}: especificidade '{esp['nivel']}' exige o trecho que descreve a execução ou lista os "
                         "exercícios; sem ele, é 'generico'")
        erros += erros_fase(rot, ex.get("fase_reabilitacao"), crit_fase)
        cls = ex["classificacao_satisfacao"]
        erros += erros_nivel(rot, cls["nivel"], cls["desfechos_base"], d["desfechos"])
    for i, de in enumerate(d["desfechos"]):
        if de.get("grupo") is not None and nomes_grupos and de["grupo"] not in nomes_grupos:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): grupo '{de['grupo']}' não existe em 'grupos'")
    # Contra alucinação (scripts/checar_numeros.py): o trecho tem de sustentar cada número, e o MCID é calculado.
    erros += checar_numeros.numeros_sem_suporte(d)
    erros += checar_numeros.erros_mcid(d, carregar_criterios().get("mcid", {}),
                                       legado=d["pmid"] in checar_numeros.pmids_legado_mcid())
    erros += checar_numeros.erros_significancia(d, legado=d["pmid"] in checar_numeros.pmids_legado_mcid())
    return erros


def _numero_item(texto: str) -> int | None:
    m = re.match(r"\s*(\d+)", texto)
    return int(m.group(1)) if m else None


def _norm(s: str | None) -> str:
    return re.sub(r"[\s-]+", "_", (s or "").strip().lower())


def instrumento_esperado(tipos_publicacao: list[str] | None) -> str | None:
    """Instrumento que o tipo de publicação do PubMed exige (revisão vence ECR quando há os dois)."""
    tipos = set(tipos_publicacao or [])
    if tipos & TIPOS_REVISAO:
        return "AMSTAR2"
    if "Randomized Controlled Trial" in tipos:
        return "PEDro"
    return None


def _itens_por_numero(q: dict) -> dict[int, dict] | None:
    """{número do item: item}, ou None se algum item não começa pelo número."""
    itens = {}
    for i in q["itens"]:
        n = _numero_item(i["item"])
        if n is None:
            return None
        itens.setdefault(n, i)
    return itens


def nota_pedro(q: dict) -> int:
    """Itens 2-11 com 'sim' (o item 1 não pontua; 'nao_informado' não pontua)."""
    itens = _itens_por_numero(q) or {}
    return sum(1 for n, i in itens.items() if 2 <= n <= 11 and i["atende"] == "sim")


def falhas_amstar2(q: dict) -> tuple[list[int], list[int]]:
    """(falhas críticas, fraquezas não críticas): item com 'nao' ou 'nao_informado'.
    'parcial' e 'nao_aplicavel' não são falha nem fraqueza."""
    itens = _itens_por_numero(q) or {}
    falhas = sorted(n for n, i in itens.items() if n in AMSTAR2_CRITICOS and i["atende"] in FALHA)
    fraquezas = sorted(n for n, i in itens.items() if n not in AMSTAR2_CRITICOS and i["atende"] in FALHA)
    return falhas, fraquezas


def classificar_qualidade(q: dict) -> str | None:
    """Classificação calculada pelos itens (mesma regra para o verificador, o validador e os testes).

    PEDro: 9-10 excelente · 6-8 boa · 4-5 regular · < 4 ruim.
    AMSTAR 2: > 1 falha crítica → criticamente_baixa; 1 → baixa; 0 falhas e > 1 fraqueza não crítica →
    moderada; senão alta. None se o instrumento não for PEDro/AMSTAR2 ou se os itens não tiverem número.
    """
    if _itens_por_numero(q) is None:
        return None
    if q["instrumento"] == "PEDro":
        n = nota_pedro(q)
        return "excelente" if n >= 9 else "boa" if n >= 6 else "regular" if n >= 4 else "ruim"
    if q["instrumento"] == "AMSTAR2":
        falhas, fraquezas = falhas_amstar2(q)
        if len(falhas) > 1:
            return "criticamente_baixa"
        if falhas:
            return "baixa"
        return "moderada" if len(fraquezas) > 1 else "alta"
    return None


def regras_qualidade(q: dict, tipos_publicacao: list[str] | None = None,
                     houve_meta_analise: bool | None = None) -> list[str]:
    """Avaliação completa, valores permitidos por item, nota e classificação calculadas pelos itens.

    tipos_publicacao: do paper em data/papers.jsonl (o instrumento tem de combinar).
    houve_meta_analise: True se o paper tem meta-análise ('nao_aplicavel' fica proibido nos itens 11, 12 e 15).
    """
    instr = q["instrumento"]
    if instr not in ("PEDro", "AMSTAR2"):
        return [f"qualidade.instrumento '{instr}' não é aceito: use PEDro (ECR) ou AMSTAR2 (revisão sistemática "
                "ou meta-análise)"]
    erros = []
    esperado_instr = instrumento_esperado(tipos_publicacao)
    if esperado_instr and esperado_instr != instr:
        erros.append(f"qualidade.instrumento '{instr}' não combina com tipos_publicacao {tipos_publicacao}: "
                     f"use {esperado_instr} (ECR → PEDro; Systematic Review/Meta-Analysis → AMSTAR2)")
    if not q["itens"]:
        return erros + [f"qualidade.itens vazio: avalie todos os itens do {instr}"]
    nums = [_numero_item(i["item"]) for i in q["itens"]]
    if None in nums:
        return erros + ["qualidade.itens: cada item deve começar pelo número (ex.: '7. Lista de excluídos')"]
    total = 11 if instr == "PEDro" else 16
    repetidos = sorted({n for n in nums if nums.count(n) > 1})
    faltando = sorted(set(range(1, total + 1)) - set(nums))
    sobrando = sorted(set(nums) - set(range(1, total + 1)))
    if repetidos or faltando or sobrando:
        partes = ([f"repetidos {repetidos}"] if repetidos else []) + ([f"faltando {faltando}"] if faltando else []) \
            + ([f"fora da escala {sobrando}"] if sobrando else [])
        return erros + [f"{instr} exige exatamente os itens 1 a {total}, um de cada ({'; '.join(partes)})"]
    itens = dict(zip(nums, q["itens"]))
    for n, i in sorted(itens.items()):
        v = i["atende"]
        if instr == "PEDro" and v not in PEDRO_VALORES:
            erros.append(f"PEDro item {n}: '{v}' não existe na escala PEDro; use 'sim', 'nao' ou 'nao_informado'")
        if instr == "AMSTAR2":
            if v == "parcial" and n not in AMSTAR2_PARCIAL:
                erros.append(f"AMSTAR 2 item {n}: 'parcial' só existe nos itens 2, 4, 7, 8 e 9 ('sim parcial' do "
                             "instrumento); aqui é 'sim' ou 'nao'")
            if v == "nao_aplicavel" and n not in AMSTAR2_NAO_APLICAVEL:
                erros.append(f"AMSTAR 2 item {n}: 'nao_aplicavel' só vale nos itens 11, 12 e 15, sem meta-análise")
            elif v == "nao_aplicavel" and houve_meta_analise:
                erros.append(f"AMSTAR 2 item {n}: 'nao_aplicavel' só vale quando não houve meta-análise, e este paper "
                             "tem meta-análise")
        if v in ("sim", "parcial") and not (i.get("trecho") or "").strip():
            erros.append(f"{instr} item {n}: '{v}' exige o trecho literal do texto que sustenta o item")
    if instr == "AMSTAR2":
        na = {n for n in AMSTAR2_NAO_APLICAVEL if itens[n]["atende"] == "nao_aplicavel"}
        if na and na != AMSTAR2_NAO_APLICAVEL:
            erros.append(f"AMSTAR 2: itens {sorted(na)} 'nao_aplicavel' (sem meta-análise), mas os itens "
                         f"{sorted(AMSTAR2_NAO_APLICAVEL - na)} foram avaliados como se houvesse; sem meta-análise, "
                         "11, 12 e 15 são todos 'nao_aplicavel'")
    if instr == "PEDro":
        soma = nota_pedro(q)
        if q["nota"] is None:
            erros.append(f"nota PEDro obrigatória: pelos itens, {soma}")
        elif q["nota"] != soma:
            erros.append(f"nota PEDro {q['nota']} difere dos itens 2-11 com 'sim' ({soma}); 'nao_informado' "
                         "não pontua")
    elif q["nota"] is not None:
        erros.append("AMSTAR 2 não tem nota: use nota = null")
    calc = classificar_qualidade(q)
    if calc and _norm(q["classificacao"]) != calc:
        if instr == "PEDro":
            erros.append(f"classificação PEDro '{q['classificacao']}' difere da calculada '{calc}' (nota {nota_pedro(q)}; "
                         "9-10 excelente, 6-8 boa, 4-5 regular, < 4 ruim)")
        else:
            falhas, fraquezas = falhas_amstar2(q)
            erros.append(f"AMSTAR 2 com {len(falhas)} falha(s) crítica(s) {falhas} e {len(fraquezas)} fraqueza(s) "
                         f"não crítica(s) {fraquezas} exige '{calc}', não '{q['classificacao']}' ('nao' e "
                         "'nao_informado' contam; 'parcial' e 'nao_aplicavel' não)")
    return erros


def regras_verificacao(d: dict) -> list[str]:
    integ, fid, q = d["integridade"], d["fidelidade"], d["qualidade"]
    pmid = d["pmid"]
    paper = ler_papers().get(pmid)
    arq_e = EXTRACOES / f"{pmid}.json"
    ext = json.loads(arq_e.read_text(encoding="utf-8")) if arq_e.exists() else None
    erros = []
    if d.get("versao_regras") != VERSAO_REGRAS:
        erros.append(f"versao_regras = {d.get('versao_regras')!r}, mas as regras atuais são a versão {VERSAO_REGRAS}: "
                     f"refaça a verificação com as regras atuais e grave versao_regras = {VERSAO_REGRAS}")
    if paper is None:
        erros.append(f"PMID {pmid} não está em data/papers.jsonl: não dá para conferir o instrumento")
    tipos = (paper or {}).get("tipos_publicacao")
    houve_meta = bool(set(tipos or []) & TIPOS_META) or bool(ext and ext["tipo_estudo"] == "meta_analise")
    erros += regras_qualidade(q, tipos, houve_meta)
    calc = classificar_qualidade(q) if q["instrumento"] in ("PEDro", "AMSTAR2") else None
    cls = calc or _norm(q["classificacao"])
    nota = nota_pedro(q) if calc and q["instrumento"] == "PEDro" else q["nota"]
    so_abstract = bool((ext and ext["fonte_texto"] == "abstract") or (paper or {}).get("fonte_texto") == "abstract")

    # O verificador não pode contradizer os scripts:
    arq_i = CHECAGENS / f"{pmid}.integridade.json"
    registros = []
    if arq_i.exists():
        real_i = json.loads(arq_i.read_text(encoding="utf-8"))
        registros = (real_i.get("checagens") or {}).get("registros") or []
        if real_i["resultado"] != integ["resultado_script"]:
            erros.append(f"integridade.resultado_script = '{integ['resultado_script']}', mas o script deu "
                         f"'{real_i['resultado']}'")
    else:
        erros.append("checar_integridade.py não foi executado para este PMID")
    prospero = [r["id"] for r in registros if r.get("registro") == "PROSPERO"]
    if prospero and q["instrumento"] == "AMSTAR2":
        item2 = next((i for i in q["itens"] if _numero_item(i["item"]) == 2), None)
        if item2 and item2["atende"] in FALHA:
            erros.append(f"checar_integridade.py achou registro PROSPERO ({', '.join(prospero)}): o item 2 do AMSTAR 2 "
                         f"não pode ser '{item2['atende']}' (é 'sim' ou 'parcial', conforme data e desvios)")
    arq_c = CHECAGENS / f"{pmid}.citacoes.json"
    if arq_c.exists():
        real = json.loads(arq_c.read_text(encoding="utf-8"))
        if real["aprovado"] != fid["citacoes_aprovadas"]:
            erros.append("fidelidade.citacoes_aprovadas contradiz checar_citacoes.py")
    else:
        erros.append("checar_citacoes.py não foi executado para este PMID")
    # Trechos da avaliação de qualidade (checar_citacoes.py --verificacao):
    trecho_qualidade_falso = False
    arq_cq = CHECAGENS / f"{pmid}.citacoes_qualidade.json"
    if arq_cq.exists():
        real_q = json.loads(arq_cq.read_text(encoding="utf-8"))
        conferidos = sorted(i["trecho"] for i in real_q.get("itens") or [])
        atuais = sorted(t for _, t in checar_citacoes.trechos_qualidade(d))
        if conferidos != atuais:
            erros.append(f"data/checagens/{pmid}.citacoes_qualidade.json está desatualizado (os trechos da qualidade "
                         f"mudaram): rode python3 scripts/checar_citacoes.py {pmid} --verificacao")
        elif not real_q["aprovado"]:
            trecho_qualidade_falso = True
            faltam = [i["caminho"] for i in real_q["itens"] if i["resultado"] == "nao_encontrado"]
            if not any(MOTIVO_TRECHO_QUALIDADE in m for m in d["motivos"]):
                erros.append(f"trecho da avaliação de qualidade não encontrado no texto ({', '.join(faltam)}): "
                             f"inclua em motivos '{MOTIVO_TRECHO_QUALIDADE}'")
    else:
        erros.append(f"checar_citacoes.py --verificacao não foi executado (falta data/checagens/{pmid}."
                     "citacoes_qualidade.json)")

    deve_reprovar = []
    if integ["resultado_script"] == "bloqueado":
        deve_reprovar.append("integridade bloqueada")
    if not fid["citacoes_aprovadas"]:
        deve_reprovar.append("citações não encontradas")
    if trecho_qualidade_falso:
        deve_reprovar.append(MOTIVO_TRECHO_QUALIDADE)
    if q["instrumento"] == "PEDro" and nota is not None and nota < 4:
        deve_reprovar.append(f"PEDro {nota} < 4")
    if q["instrumento"] == "AMSTAR2" and cls == "criticamente_baixa":
        deve_reprovar.append("AMSTAR 2 criticamente baixa")
    if fid["erros_de_extracao"]:
        deve_reprovar.append("erros de extração apontados (refazer a extração)")
    if deve_reprovar and d["veredito"] != "reprovado":
        erros.append(f"veredito deveria ser 'reprovado' ({'; '.join(deve_reprovar)})")
    # Motivo de ressalva (config/criterios.yaml → verificacao.ressalvas_se) impede o veredito 'aprovado'.
    ressalvas = []
    if q["instrumento"] == "PEDro" and nota is not None and 4 <= nota <= 5:
        ressalvas.append(f"PEDro {nota:g}")
    if q["instrumento"] == "AMSTAR2" and cls == "baixa":
        ressalvas.append("AMSTAR 2 baixa")
    if so_abstract:
        ressalvas.append("extração só pelo abstract")
    if fid.get("erros_menores"):
        ressalvas.append("erros menores de extração")
    if integ["resultado_script"] == "ressalvas" or integ["ressalvas"]:
        ressalvas.append("ressalvas de integridade (registro, MEDLINE, conflito de interesse)")
    if ressalvas and d["veredito"] == "aprovado":
        erros.append(f"veredito deveria ser 'aprovado_com_ressalvas' ({'; '.join(ressalvas)})")
    # A correção do verificador segue as mesmas regras de nível que o revisor.
    if ext:
        for c in d.get("classificacao_corrigida") or []:
            if c["exercicio"] >= len(ext["exercicios"]):
                erros.append(f"classificacao_corrigida: exercício {c['exercicio']} não existe na extração")
                continue
            ex = ext["exercicios"][c["exercicio"]]
            erros += erros_nivel(f"classificacao_corrigida exercicios[{c['exercicio']}] ({ex['nome']})", c["nivel"],
                                 ex["classificacao_satisfacao"]["desfechos_base"], ext["desfechos"])
    if ext:
        for c in d.get("especificidade_corrigida") or []:
            if c["exercicio"] >= len(ext["exercicios"]):
                erros.append(f"especificidade_corrigida: exercício {c['exercicio']} não existe na extração")
            elif c["nivel"] != "generico" and not (ext["exercicios"][c["exercicio"]].get("especificidade") or {}).get("trecho"):
                erros.append(f"especificidade_corrigida: exercicios[{c['exercicio']}] não tem trecho de execução na "
                             "extração; se o paper descreve, é erro de extração (erros_de_extracao)")
    if q["instrumento"] == "PEDro" and q["nota"] is not None and q["nota"] > 10:
        erros.append("nota PEDro acima de 10")
    arq_n = CHECAGENS / f"{d['pmid']}.numeros.json"
    if arq_n.exists():
        omissoes = json.loads(arq_n.read_text(encoding="utf-8")).get("possiveis_omissoes", [])
        revisadas = {(o["exercicio"], o["campo"]): o for o in fid.get("omissoes_revisadas") or []}
        for o in omissoes:
            if (o["exercicio"], o["campo"]) not in revisadas:
                erros.append(f"possível omissão não revisada: exercicios[{o['exercicio']}].{o['campo']} é null, mas o "
                             "texto parece informar (veja data/checagens/<PMID>.numeros.json); responda em "
                             "fidelidade.omissoes_revisadas")
        if any(r["conclusao"] == "omissao" for r in revisadas.values()) and not fid["erros_de_extracao"]:
            erros.append("omissão confirmada em omissoes_revisadas, mas fidelidade.erros_de_extracao está vazio")
    else:
        erros.append("checar_numeros.py não foi executado para este PMID")
    if ext:
        erros += erros_divergencias_p_ic(ext, fid)
    if not d["concorda_classificacao"] and not d.get("classificacao_corrigida"):
        erros.append("concorda_classificacao = false sem classificacao_corrigida")
    return erros


def erros_divergencias_p_ic(ext: dict, fid: dict) -> list[str]:
    """Revisão obrigatória: cada desfecho com p e IC95% divergentes precisa de resposta do verificador.
    Calculado da extração (não do arquivo de checagem), para não passar com checagem antiga."""
    erros = []
    revisadas = {r["desfecho"]: r for r in fid.get("divergencias_p_ic_revisadas") or []}
    for div in checar_numeros.divergencias_p_ic(ext):
        i = div["desfecho"]
        de = ext["desfechos"][i]
        rot = f"desfechos[{i}] ({de['instrumento']})"
        r = revisadas.get(i)
        if r is None:
            erros.append(f"{rot}: p ({'significativo' if div['significativo_pelo_p'] else 'não significativo'}) e "
                         f"IC95% ({'significativo' if div['significativo_pelo_ic'] else 'não significativo'}) divergem; "
                         "responda em fidelidade.divergencias_p_ic_revisadas (vale_p, vale_ic ou erro_extracao)")
            continue
        if r["conclusao"] == "erro_extracao":
            if not fid["erros_de_extracao"]:
                erros.append(f"{rot}: divergência p × IC concluída como erro_extracao, mas fidelidade.erros_de_extracao "
                             "está vazio")
            continue
        certo = div["significativo_pelo_p"] if r["conclusao"] == "vale_p" else div["significativo_pelo_ic"]
        if de["significativo_entre_grupos"] is not certo:
            erros.append(f"{rot}: divergência p × IC resolvida como {r['conclusao']} (significativo = "
                         f"{str(certo).lower()}), mas a extração tem significativo_entre_grupos = "
                         f"{str(de['significativo_entre_grupos']).lower()}: é erro_extracao")
    for i in revisadas:
        if i >= len(ext["desfechos"]) or not checar_numeros.divergencia_p_ic(ext["desfechos"][i]):
            erros.append(f"divergencias_p_ic_revisadas: desfechos[{i}] não tem divergência p × IC")
    return erros


def validar(tipo: str, pmid: str, arquivo: Path | None = None) -> list[str]:
    if tipo == "resumo":
        return checar_numeros.checar_resumo(pmid)
    pasta = EXTRACOES if tipo == "extracao" else VERIFICACOES
    arq = arquivo or pasta / f"{pmid}.json"
    if not arq.exists():
        return [f"arquivo não encontrado: {arq}"]
    try:
        dados = json.loads(arq.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"JSON inválido: {e}"]
    erros = erros_schema(dados, f"{tipo}.schema.json")
    if erros:
        return erros  # sem formato correto, as regras não fazem sentido
    if dados["pmid"] != pmid:
        erros.append(f"pmid no arquivo ({dados['pmid']}) difere do informado ({pmid})")
    if tipo == "extracao":
        erros += regras_extracao(dados, ler_papers().get(pmid))
    else:
        erros += regras_verificacao(dados)
    return erros


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tipo", choices=["extracao", "verificacao", "resumo"])
    ap.add_argument("pmid")
    ap.add_argument("--arquivo", type=Path)
    args = ap.parse_args()
    erros = validar(args.tipo, args.pmid, args.arquivo)
    print(json.dumps({"pmid": args.pmid, "tipo": args.tipo, "valido": not erros, "erros": erros},
                     ensure_ascii=False, indent=2))
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
