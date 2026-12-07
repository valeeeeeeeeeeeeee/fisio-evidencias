#!/usr/bin/env python3
"""Valida extrações e verificações: formato (JSON Schema) + regras de consistência.

As regras aqui são a "validação automática" do pipeline: o agente não consegue entregar
um arquivo que as viole. Quando um erro de agente puder ser pego por regra, adicione-a aqui.

Uso:
  python3 scripts/validar.py extracao PMID [--arquivo caminho.json]
  python3 scripts/validar.py verificacao PMID [--arquivo caminho.json]
Código de saída 1 se houver erros.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

from comum import CHECAGENS, EXTRACOES, SCHEMAS, VERIFICACOES, ler_papers

DOMINIOS_SATISFACAO = {"dor", "funcao", "satisfacao"}


def erros_schema(dados: dict, schema_nome: str) -> list[str]:
    schema = json.loads((SCHEMAS / schema_nome).read_text(encoding="utf-8"))
    v = Draft202012Validator(schema)
    return [f"{'/'.join(map(str, e.absolute_path)) or '(raiz)'}: {e.message}"
            for e in sorted(v.iter_errors(dados), key=lambda e: list(map(str, e.absolute_path)))]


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
        cls = ex["classificacao_satisfacao"]
        base = []
        for idx in cls["desfechos_base"]:
            if idx >= len(d["desfechos"]):
                erros.append(f"{rot}: desfechos_base aponta índice {idx}, que não existe")
            else:
                base.append(d["desfechos"][idx])
        relevantes = [b for b in base if b["dominio"] in DOMINIOS_SATISFACAO]
        if cls["nivel"] == "recomendado":
            if not any(b["significativo_entre_grupos"] is True and b["atinge_mcid"] is True for b in relevantes):
                erros.append(f"{rot}: 'recomendado' exige desfecho de dor/função/satisfação com diferença "
                             "entre grupos significativa E >= MCID (significativo_entre_grupos e atinge_mcid = true)")
        elif cls["nivel"] == "promissor":
            if not any(b["melhora_intragrupo_atinge_mcid"] is True or b["atinge_mcid"] is True for b in relevantes):
                erros.append(f"{rot}: 'promissor' exige desfecho de dor/função/satisfação com melhora >= MCID")
        if cls["nivel"] != "nao_atende" and not cls["desfechos_base"]:
            erros.append(f"{rot}: nível '{cls['nivel']}' sem desfechos_base")
    for i, de in enumerate(d["desfechos"]):
        if de["atinge_mcid"] is not None and de["mcid_referencia"] is None:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): atinge_mcid preenchido sem mcid_referencia")
    return erros


def regras_verificacao(d: dict) -> list[str]:
    erros = []
    integ, fid, q = d["integridade"], d["fidelidade"], d["qualidade"]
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
    if deve_reprovar and d["veredito"] != "reprovado":
        erros.append(f"veredito deveria ser 'reprovado' ({'; '.join(deve_reprovar)})")
    if q["instrumento"] == "PEDro" and q["nota"] is not None and q["nota"] > 10:
        erros.append("nota PEDro acima de 10")
    if not d["concorda_classificacao"] and not d.get("classificacao_corrigida"):
        erros.append("concorda_classificacao = false sem classificacao_corrigida")
    return erros


def validar(tipo: str, pmid: str, arquivo: Path | None = None) -> list[str]:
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
    ap.add_argument("tipo", choices=["extracao", "verificacao"])
    ap.add_argument("pmid")
    ap.add_argument("--arquivo", type=Path)
    args = ap.parse_args()
    erros = validar(args.tipo, args.pmid, args.arquivo)
    print(json.dumps({"pmid": args.pmid, "tipo": args.tipo, "valido": not erros, "erros": erros},
                     ensure_ascii=False, indent=2))
    return 1 if erros else 0


if __name__ == "__main__":
    sys.exit(main())
