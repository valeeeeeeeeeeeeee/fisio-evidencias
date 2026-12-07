#!/usr/bin/env python3
"""Confere se cada trecho citado numa extração existe de verdade no texto-fonte.

Percorre todos os campos "trecho"/"trechos" de data/extracoes/<PMID>.json e procura em
data/textos/<PMID>.txt. Resultado por trecho:
  exato          encontrado (após normalizar espaços, aspas, traços, ×)
  aproximado     similaridade >= 0.92 e os mesmos números (aceito, mas sinalizado)
  nao_encontrado reprova a extração
Trechos com "..." são divididos e cada parte precisa ser encontrada.

Grava data/checagens/<PMID>.citacoes.json. Código de saída 1 se algum trecho não for encontrado.
Uso: python3 scripts/checar_citacoes.py PMID [--extracao caminho.json] [--texto caminho.txt]
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

from comum import CHECAGENS, EXTRACOES, TEXTOS, agora

LIMIAR_APROXIMADO = 0.92
MIN_PALAVRAS = 4


def normalizar(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[‐-―−]", "-", s)       # traços e sinal de menos
    s = re.sub(r"[‘’´`]", "'", s)
    s = re.sub(r"[“”]", '"', s)
    s = s.replace("×", "x").replace("|", " ")
    s = re.sub(r"\s*-\s*\n\s*", "-", s)                 # hifenização em quebra de linha
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def coletar_trechos(obj, caminho: str = "") -> list[tuple[str, str]]:
    achados = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            sub = f"{caminho}.{k}" if caminho else k
            if k == "trecho" and isinstance(v, str):
                achados.append((sub, v))
            elif k == "trechos" and isinstance(v, list):
                achados += [(f"{sub}[{i}]", t) for i, t in enumerate(v) if isinstance(t, str)]
            else:
                achados += coletar_trechos(v, sub)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            achados += coletar_trechos(v, f"{caminho}[{i}]")
    return achados


def _numeros(s: str) -> list[str]:
    return re.findall(r"\d+(?:[.,]\d+)?", s)


def _melhor_aproximacao(fragmento: str, palavras_texto: list[str]) -> tuple[float, str]:
    """Melhor janela do texto parecida com o fragmento. Devolve (similaridade, janela)."""
    alvo = fragmento.split()
    k = len(alvo)
    if k == 0 or not palavras_texto:
        return 0.0, ""
    melhor, melhor_janela = 0.0, ""
    for tam in {k - 1, k, k + 1} - {0}:
        for i in range(0, max(1, len(palavras_texto) - tam + 1)):
            janela = " ".join(palavras_texto[i:i + tam])
            sm = difflib.SequenceMatcher(None, fragmento, janela, autojunk=False)
            if sm.real_quick_ratio() <= melhor or sm.quick_ratio() <= melhor:
                continue
            r = sm.ratio()
            if r > melhor:
                melhor, melhor_janela = r, janela
    return melhor, melhor_janela


def checar_trecho(trecho: str, texto_norm: str, palavras: list[str]) -> dict:
    if not trecho or not trecho.strip():
        return {"resultado": "nao_encontrado", "detalhe": "trecho vazio"}
    fragmentos = [normalizar(f) for f in re.split(r"\s*(?:\.\.\.|…|\[\.\.\.\])\s*", trecho) if f.strip()]
    piores = []
    numeros_diferentes = False
    for frag in fragmentos:
        if frag in texto_norm:
            piores.append(1.0)
            continue
        sim, janela = _melhor_aproximacao(frag, palavras)
        # Aproximação só vale se TODOS os números forem idênticos: "3/10" nunca pode casar com "9/10".
        if sim >= LIMIAR_APROXIMADO and _numeros(frag) != _numeros(janela):
            numeros_diferentes = True
            sim = min(sim, LIMIAR_APROXIMADO - 0.001)
        piores.append(sim)
    pior = min(piores)
    if numeros_diferentes and pior < LIMIAR_APROXIMADO:
        res = {"resultado": "nao_encontrado", "similaridade": round(pior, 3),
               "detalhe": "texto parecido existe, mas com números diferentes"}
    elif pior >= 0.999:
        res = {"resultado": "exato"}
    elif pior >= LIMIAR_APROXIMADO:
        res = {"resultado": "aproximado", "similaridade": round(pior, 3)}
    else:
        res = {"resultado": "nao_encontrado", "similaridade": round(pior, 3)}
    if len(normalizar(trecho).split()) < MIN_PALAVRAS:
        res["aviso"] = "trecho curto demais para comprovar o dado; cite a frase inteira"
    return res


def checar(extracao: dict, texto: str) -> dict:
    texto_norm = normalizar(texto)
    palavras = texto_norm.split()
    itens = []
    for caminho, trecho in coletar_trechos(extracao):
        r = checar_trecho(trecho, texto_norm, palavras)
        itens.append({"caminho": caminho, "trecho": trecho, **r})
    falhas = [i for i in itens if i["resultado"] == "nao_encontrado"]
    return {
        "total": len(itens),
        "exatos": sum(i["resultado"] == "exato" for i in itens),
        "aproximados": sum(i["resultado"] == "aproximado" for i in itens),
        "nao_encontrados": len(falhas),
        "aprovado": len(itens) > 0 and not falhas,
        "itens": itens,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pmid")
    ap.add_argument("--extracao", type=Path)
    ap.add_argument("--texto", type=Path)
    ap.add_argument("--nao-gravar", action="store_true")
    args = ap.parse_args()

    arq_ext = args.extracao or EXTRACOES / f"{args.pmid}.json"
    arq_txt = args.texto or TEXTOS / f"{args.pmid}.txt"
    if not arq_txt.exists():
        print(f"Texto-fonte não encontrado: {arq_txt}. Rode: python3 scripts/obter_texto.py {args.pmid}",
              file=sys.stderr)
        return 2
    res = checar(json.loads(arq_ext.read_text(encoding="utf-8")), arq_txt.read_text(encoding="utf-8"))
    res = {"pmid": args.pmid, "quando": agora(), **res}
    if not args.nao_gravar:
        CHECAGENS.mkdir(parents=True, exist_ok=True)
        (CHECAGENS / f"{args.pmid}.citacoes.json").write_text(
            json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    resumo = {k: res[k] for k in ("pmid", "total", "exatos", "aproximados", "nao_encontrados", "aprovado")}
    resumo["problemas"] = [i for i in res["itens"] if i["resultado"] != "exato" or "aviso" in i]
    print(json.dumps(resumo, ensure_ascii=False, indent=2))
    return 0 if res["aprovado"] else 1


if __name__ == "__main__":
    sys.exit(main())
