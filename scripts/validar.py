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

import checar_numeros
from comum import CHECAGENS, EXTRACOES, SCHEMAS, VERIFICACOES, carregar_criterios, ler_papers

DOMINIOS_SATISFACAO = {"dor", "funcao", "satisfacao"}
AMSTAR2_CRITICOS = {2, 4, 7, 9, 11, 13, 15}
FALHA = {"nao", "nao_informado"}  # item não relatado conta como não atendido (PEDro e AMSTAR 2)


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


def regras_extracao(d: dict, paper: dict | None) -> list[str]:
    erros = []
    nomes_grupos = {g["nome"] for g in d["grupos"]}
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
        cls = ex["classificacao_satisfacao"]
        erros += erros_nivel(rot, cls["nivel"], cls["desfechos_base"], d["desfechos"])
    for i, de in enumerate(d["desfechos"]):
        if de.get("grupo") is not None and nomes_grupos and de["grupo"] not in nomes_grupos:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): grupo '{de['grupo']}' não existe em 'grupos'")
        if de["atinge_mcid"] is not None and de["mcid_referencia"] is None:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): atinge_mcid preenchido sem mcid_referencia")
    # Contra alucinação (scripts/checar_numeros.py): o trecho tem de sustentar cada número, e o MCID é calculado.
    erros += checar_numeros.numeros_sem_suporte(d)
    erros += checar_numeros.erros_mcid(d, carregar_criterios().get("mcid", {}))
    erros += checar_numeros.erros_significancia(d)
    return erros


def _numero_item(texto: str) -> int | None:
    m = re.match(r"\s*(\d+)", texto)
    return int(m.group(1)) if m else None


def regras_qualidade(q: dict) -> list[str]:
    """A nota e a classificação têm de sair dos itens, com a mesma regra para PEDro e AMSTAR 2."""
    if not q["itens"] or q["instrumento"] not in ("PEDro", "AMSTAR2"):
        return []
    nums = [_numero_item(i["item"]) for i in q["itens"]]
    if None in nums:
        return ["qualidade.itens: cada item deve começar pelo número (ex.: '7. Lista de excluídos')"]
    itens = list(zip(nums, q["itens"]))
    if q["instrumento"] == "PEDro":
        soma = sum(1 for n, i in itens if 2 <= n <= 11 and i["atende"] == "sim")
        if q["nota"] != soma:
            return [f"nota PEDro {q['nota']} difere dos itens 2-11 com 'sim' ({soma}); 'parcial' e "
                    "'nao_informado' não pontuam"]
        return []
    falhas = sorted(n for n, i in itens if n in AMSTAR2_CRITICOS and i["atende"] in FALHA)
    cls = q["classificacao"].lower().replace(" ", "_")
    esperado = "criticamente_baixa" if len(falhas) > 1 else "baixa" if falhas else None
    if esperado and cls != esperado:
        return [f"AMSTAR 2 com {len(falhas)} falha(s) crítica(s) (itens {falhas}; 'nao' e 'nao_informado' "
                f"contam como falha, 'parcial' não) exige '{esperado}', não '{cls}'"]
    return []


def regras_verificacao(d: dict) -> list[str]:
    integ, fid, q = d["integridade"], d["fidelidade"], d["qualidade"]
    erros = regras_qualidade(q)
    # O verificador não pode contradizer os scripts:
    arq_i = CHECAGENS / f"{d['pmid']}.integridade.json"
    if arq_i.exists():
        real = json.loads(arq_i.read_text(encoding="utf-8"))["resultado"]
        if real != integ["resultado_script"]:
            erros.append(f"integridade.resultado_script = '{integ['resultado_script']}', mas o script deu '{real}'")
    else:
        erros.append("checar_integridade.py não foi executado para este PMID")
    arq_c = CHECAGENS / f"{d['pmid']}.citacoes.json"
    if arq_c.exists():
        real = json.loads(arq_c.read_text(encoding="utf-8"))
        if real["aprovado"] != fid["citacoes_aprovadas"]:
            erros.append("fidelidade.citacoes_aprovadas contradiz checar_citacoes.py")
    else:
        erros.append("checar_citacoes.py não foi executado para este PMID")

    deve_reprovar = []
    if integ["resultado_script"] == "bloqueado":
        deve_reprovar.append("integridade bloqueada")
    if not fid["citacoes_aprovadas"]:
        deve_reprovar.append("citações não encontradas")
    if q["instrumento"] == "PEDro" and q["nota"] is not None and q["nota"] < 4:
        deve_reprovar.append(f"PEDro {q['nota']} < 4")
    if q["instrumento"] == "AMSTAR2" and q["classificacao"].lower().replace(" ", "_") == "criticamente_baixa":
        deve_reprovar.append("AMSTAR 2 criticamente baixa")
    if fid["erros_de_extracao"]:
        deve_reprovar.append("erros de extração apontados (refazer a extração)")
    if deve_reprovar and d["veredito"] != "reprovado":
        erros.append(f"veredito deveria ser 'reprovado' ({'; '.join(deve_reprovar)})")
    # Motivo de ressalva (config/criterios.yaml → verificacao.ressalvas_se) impede o veredito 'aprovado'.
    arq_e = EXTRACOES / f"{d['pmid']}.json"
    ext = json.loads(arq_e.read_text(encoding="utf-8")) if arq_e.exists() else None
    ressalvas = []
    if q["instrumento"] == "PEDro" and q["nota"] is not None and 4 <= q["nota"] <= 5:
        ressalvas.append(f"PEDro {q['nota']:g}")
    if q["instrumento"] == "AMSTAR2" and q["classificacao"].lower().replace(" ", "_") == "baixa":
        ressalvas.append("AMSTAR 2 baixa")
    if ext and ext["fonte_texto"] == "abstract":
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
    if not d["concorda_classificacao"] and not d.get("classificacao_corrigida"):
        erros.append("concorda_classificacao = false sem classificacao_corrigida")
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
