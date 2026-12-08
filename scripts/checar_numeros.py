#!/usr/bin/env python3
"""Checagens de números contra alucinação (complementam checar_citacoes.py).

1. numeros_sem_suporte(extracao): todo número de um campo de dosagem, de população ou de resultado
   precisa aparecer no trecho citado para aquele dado. Trecho real que não sustenta o valor = erro.
2. numeros_resumo_sem_fonte(resumo, fontes): todo número do resumo precisa existir na extração,
   na verificação ou no registro do paper. Número inventado no resumo = erro.
3. possiveis_omissoes(extracao, texto): campo de dosagem marcado null cujo dado parece estar no
   texto-fonte (ex.: "3 sets"). Não é erro automático: o verificador confere cada um.
4. erros_mcid(extracao, tabela): 'atinge_mcid' e 'melhora_intragrupo_atinge_mcid' são calculados
   pelo número extraído (|diferença| >= MCID), não pelo julgamento do agente.
5. erros_significancia(extracao): 'significativo_entre_grupos' é calculado pelo p (< 0,05) ou pelo
   IC95% (não contém 0) extraídos como números.

As regras 1 e 4 rodam dentro de validar.py (extração); a 2 em `validar.py resumo`; a 3 grava
data/checagens/<PMID>.numeros.json e validar.py exige que o verificador responda a cada item.

Uso:
  python3 scripts/checar_numeros.py PMID            # 1 e 3: grava data/checagens/<PMID>.numeros.json
  python3 scripts/checar_numeros.py PMID --resumo   # 2: confere data/resumos/<PMID>.md
Código de saída 1 se houver número sem suporte (1) ou sem fonte (2).
"""
from __future__ import annotations

import argparse
import json
import re
import sys

from comum import CHECAGENS, EXTRACOES, RESUMOS, TEXTOS, VERIFICACOES, agora, carregar_criterios, ler_papers

CAMPOS_DOSAGEM = ["series", "repeticoes", "carga", "frequencia_semanal", "duracao_semanas", "progressao"]

PALAVRAS_NUM = {
    "once": "1", "one": "1", "single": "1", "twice": "2", "two": "2", "thrice": "3", "three": "3",
    "four": "4", "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "fifteen": "15", "twenty": "20", "thirty": "30", "sixty": "60",
    "daily": "7", "weekly": "1", "half": "0.5", "thirteen": "13", "fourteen": "14", "sixteen": "16",
    "seventeen": "17", "eighteen": "18", "nineteen": "19", "forty": "40", "fifty": "50", "seventy": "70",
    "eighty": "80", "ninety": "90", "hundred": "100",
}
DEZENAS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
UNIDADES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}

# Rótulos de unidade/estatística que contêm dígitos mas não são dados (IC95%, I², KL I-IV, 1RM...).
RUIDO = [r"\b(?:ic|ci)\s*95\s*%", r"95\s*%\s*(?:ic|ci)\b", r"\bi\s*[2²]\b", r"\b1\s*-?\s*rm\b",
         r"\bpedro\b[^0-9]*\d+\s*/\s*10\b", r"/\s*10\b", r"\b0\s*-\s*10\b", r"\b0\s*-\s*100\b",
         r"\b0\s*-\s*80\b", r"\bsf-?36\b", r"\bsf-?12\b", r"\beq-?5d\b", r"\bhttps?://\S+", r"\b10\.\d{4,}/\S+"]

# Padrões de dosagem no texto-fonte, por campo (regra 3).
PADROES_DOSAGEM = {
    "series": [r"\b(?:\d+|one|two|three|four|five|six)\s*(?:sets?|series)\b", r"(?<![\w.])\d+\s*[x×]\s*\d+\b"],
    "repeticoes": [r"\b\d+\s*(?:-\s*\d+\s*)?(?:repetitions?|reps?)\b", r"(?<![\w.])\d+\s*[x×]\s*\d+\b",
                   r"\b\d+\s*(?:s|sec|seconds?)\s*(?:hold|isometric)", r"\bhold\w*\s+(?:for\s+)?\d+\s*(?:s|sec|seconds?)\b"],
    "carga": [r"\b\d+\s*%\s*(?:of\s*)?(?:the\s*)?(?:1\s*-?\s*rm|one[- ]repetition maximum|mvc|mvic|hr\s*max|"
              r"maximum heart rate|heart rate reserve|hrr|vo2)", r"\b(?:rpe|borg)\b[^.]{0,30}\d+", r"\b\d+\s*kg\b(?!\s*/\s*m)"],
    "frequencia_semanal": [r"\b(?:\d+|once|twice|two|three|four|five)\s*(?:times|sessions?|days?|x)?\s*(?:per|a|/|each)\s*week\b",
                           r"\b(?:\d+|two|three|four|five)\s*(?:sessions?|times)\s*weekly\b", r"\bdaily\b(?!\s*(?:activit|living|life))"],
    "duracao_semanas": [r"\b\d+\s*(?:-\s*\d+\s*)?(?:-?\s*)weeks?\b", r"\b\d+\s*(?:-\s*\d+\s*)?(?:-?\s*)months?\b",
                        r"\b(?:four|six|eight|twelve)\s*(?:-\s*)?weeks?\b"],
}


def _canon(n: str) -> str:
    n = n.replace(",", ".")
    if "." in n:
        n = n.rstrip("0").rstrip(".")
    n = n.lstrip("0") or "0"
    return "0" + n if n.startswith(".") else n


def numeros(texto: str | None, palavras: bool = False) -> set[str]:
    """Números de um texto, em forma canônica ('6,15' = '6.15'; ',05' = '0.05'). Ignora rótulos (IC95%, I²...)."""
    if not texto:
        return set()
    s = texto.lower().replace("−", "-").replace("–", "-").replace("—", "-")
    for r in RUIDO:
        s = re.sub(r, " ", s)
    s = re.sub(r"(?<![\d])([.,])(\d)", r"0.\2", s)
    achados = set()
    # Milhar separado por espaço ("15 684", estilo BMJ/Lancet; também espaço fino/inseparável):
    # acrescenta o número inteiro sem perder as partes, como no milhar com vírgula/ponto.
    for m in re.findall(r"(?<![\d.,])\d{1,3}(?:[    ]\d{3})+(?![\d.,]\d)", s):
        achados.add(_canon(re.sub(r"\D", "", m)))
    for n in re.findall(r"\d+(?:[.,]\d+)*", s):
        partes = re.split(r"[.,]", n)
        if len(partes) > 1 and len(partes[0]) <= 3 and all(len(x) == 3 for x in partes[1:]):
            achados.add(_canon("".join(partes)))  # separador de milhar: 3,045 / 3.808
            if len(partes) > 2:
                continue
        achados.update(_canon(x) for x in re.findall(r"\d+(?:[.,]\d+)?", n))
    if palavras:
        achados |= {v for k, v in PALAVRAS_NUM.items() if re.search(rf"\b{k}\b", s)}
        for d, u in re.findall(rf"\b({'|'.join(DEZENAS)})[- ]({'|'.join(UNIDADES)})\b", s):
            achados.add(str(DEZENAS[d] + UNIDADES[u]))
    return achados


def _faltam(achados: set[str], base: set[str]) -> set[str]:
    """Números sem suporte. '3.808' é aceito se '3808' estiver na base (milhar, não decimal)."""
    faltam = achados - base
    return {n for n in faltam if not (re.fullmatch(r"\d{1,3}\.\d{3}", n) and n.replace(".", "") in base)
            and not (n.isdigit() and len(n) >= 4 and any(b.replace(".", "") == n for b in base))}


# ------------------------------------------------------------------ 1. trecho sustenta o valor

def numeros_sem_suporte(ext: dict) -> list[str]:
    erros = []
    pop = ext["populacao"]
    if pop.get("n_total") is not None and str(pop["n_total"]) not in numeros(pop["trecho"], palavras=True):
        # "Sixty participants" etc.: aceita n por extenso só via soma de grupos; senão é erro
        erros.append(f"populacao.n_total = {pop['n_total']} não aparece no trecho da população")
    for i, ex in enumerate(ext["exercicios"]):
        base = set().union(*(numeros(t, palavras=True) for t in ex["trechos"])) if ex["trechos"] else set()
        for campo in CAMPOS_DOSAGEM:
            faltam = sorted(_faltam(numeros(ex.get(campo)), base), key=float)
            if faltam:
                erros.append(f"exercicios[{i}].{campo} = '{ex[campo]}': número(s) {', '.join(faltam)} não "
                             "aparecem nos trechos do exercício (cite o trecho que tem o valor ou use null)")
    for i, de in enumerate(ext["desfechos"]):
        base = numeros(de["trecho"], palavras=True)
        faltam = sorted(_faltam(numeros(de["resultado"]), base), key=float)
        for campo in ("diferenca_entre_grupos", "melhora_intragrupo", "ic95_inferior", "ic95_superior", "p_valor",
                      "basal_grupo", "final_grupo"):
            v = de.get(campo)
            if v is not None and _canon(f"{abs(v):g}") not in base:
                faltam.append(f"{campo}={v:g}")
        if faltam:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): número(s) {', '.join(map(str, faltam))} do "
                         "resultado não aparecem no trecho do desfecho")
    return erros


# ------------------------------------------------------------------ 2. resumo só com números das fontes

def numeros_fontes(*objs) -> set[str]:
    achados: set[str] = set()

    def visitar(o):
        if isinstance(o, dict):
            for v in o.values():
                visitar(v)
        elif isinstance(o, list):
            for v in o:
                visitar(v)
        elif isinstance(o, bool) or o is None:
            return
        elif isinstance(o, (int, float)):
            achados.add(_canon(f"{o:g}"))
        else:
            achados.update(numeros(str(o), palavras=True))

    for o in objs:
        visitar(o)
    arredondados = set()
    for n in achados:  # o resumo pode arredondar: 88,1% → 88%; 0,937 → 0,94
        if "." in n:
            v = float(n)
            arredondados |= {_canon(str(int(v + 0.5))), _canon(f"{int(v * 10 + 0.5) / 10:g}"),
                             _canon(f"{int(v * 100 + 0.5) / 100:g}")}
    return achados | arredondados


def numeros_resumo_sem_fonte(resumo: str, fontes: set[str]) -> list[str]:
    sem_fonte = []
    for linha in resumo.splitlines():
        if linha.lstrip().startswith(">"):  # aviso clínico fixo
            continue
        for n in sorted(_faltam(numeros(linha), fontes), key=float):
            sem_fonte.append(f"'{n}' em: {linha.strip()[:120]}")
    return sem_fonte


def checar_resumo(pmid: str) -> list[str]:
    arq = RESUMOS / f"{pmid}.md"
    if not arq.exists():
        return [f"resumo não encontrado: {arq}"]
    ext = json.loads((EXTRACOES / f"{pmid}.json").read_text(encoding="utf-8"))
    arq_v = VERIFICACOES / f"{pmid}.json"
    ver = json.loads(arq_v.read_text(encoding="utf-8")) if arq_v.exists() else {}
    paper = ler_papers().get(pmid, {})
    fontes = numeros_fontes(ext, ver, paper, carregar_criterios().get("mcid", {}))
    return numeros_resumo_sem_fonte(arq.read_text(encoding="utf-8"), fontes)


# ------------------------------------------------------------------ 3. dado de dosagem que parece omitido

def possiveis_omissoes(ext: dict, texto: str) -> list[dict]:
    achados = []
    t = re.sub(r"\s+", " ", texto)
    for i, ex in enumerate(ext["exercicios"]):
        for campo, padroes in PADROES_DOSAGEM.items():
            if ex.get(campo) is not None:
                continue
            trechos = []
            for p in padroes:
                for m in re.finditer(p, t, flags=re.I):
                    ini, fim = max(0, m.start() - 60), min(len(t), m.end() + 60)
                    trechos.append(t[ini:fim].strip())
            if trechos:
                achados.append({"exercicio": i, "campo": campo, "trechos_no_texto": list(dict.fromkeys(trechos))[:3]})
    return achados


# ------------------------------------------------------------------ 4. MCID calculado

def melhora_intragrupo(de: dict) -> float | None:
    """A melhora relatada pelo paper; se não houver, |final − basal| calculado pelo script (nunca pelo agente)."""
    if de.get("melhora_intragrupo") is not None:
        return de["melhora_intragrupo"]
    b, f = de.get("basal_grupo"), de.get("final_grupo")
    return round(abs(f - b), 4) if b is not None and f is not None else None


def erros_mcid(ext: dict, tabela_mcid: dict) -> list[str]:
    erros = []
    valores_tabela = {float(v) for v in tabela_mcid.values()}
    for i, de in enumerate(ext["desfechos"]):
        rot = f"desfechos[{i}] ({de['instrumento']})"
        mcid = de["mcid_referencia"]
        if mcid is not None and float(mcid) not in valores_tabela and not (de.get("mcid_fonte") or "").strip():
            erros.append(f"{rot}: mcid_referencia {mcid:g} não está em config/criterios.yaml e não tem mcid_fonte")
        for campo_bool, campo_num in (("atinge_mcid", "diferenca_entre_grupos"),
                                      ("melhora_intragrupo_atinge_mcid", "melhora_intragrupo")):
            declarado = de[campo_bool]
            valor = melhora_intragrupo(de) if campo_num == "melhora_intragrupo" else de.get(campo_num)
            if declarado is None:
                continue
            if mcid is None or valor is None:
                extra = " (ou basal_grupo e final_grupo)" if campo_num == "melhora_intragrupo" else ""
                erros.append(f"{rot}: {campo_bool} preenchido exige mcid_referencia e {campo_num}{extra} (números do "
                             "paper); sem o número, deixe null")
                continue
            calculado = abs(valor) >= mcid
            if declarado != calculado:
                erros.append(f"{rot}: {campo_bool} = {str(declarado).lower()}, mas |{valor:g}| "
                             f"{'>=' if calculado else '<'} MCID {mcid:g} → deve ser {str(calculado).lower()}")
    return erros


# ------------------------------------------------------------------ 5. significância calculada

ALFA = 0.05


def significancia(de: dict) -> bool | None:
    """True/False pelo p ou pelo IC95% (efeito de diferença: valor nulo = 0); None sem número."""
    sinais = []
    p, op = de.get("p_valor"), de.get("p_operador") or "="
    if p is not None:
        sinais.append(p < ALFA or (op in ("<", "<=") and p <= ALFA))
    lo, hi = de.get("ic95_inferior"), de.get("ic95_superior")
    if lo is not None and hi is not None:
        sinais.append(lo > 0 or hi < 0)
    return any(sinais) if sinais else None


def erros_significancia(ext: dict) -> list[str]:
    erros = []
    for i, de in enumerate(ext["desfechos"]):
        lo, hi = de.get("ic95_inferior"), de.get("ic95_superior")
        if (lo is None) != (hi is None):
            erros.append(f"desfechos[{i}] ({de['instrumento']}): IC95% com só um dos limites")
        elif lo is not None and lo > hi:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): ic95_inferior maior que ic95_superior")
        declarado, calculado = de["significativo_entre_grupos"], significancia(de)
        if declarado is None:
            continue
        if calculado is None:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): significativo_entre_grupos preenchido sem p_valor "
                         "nem IC95% (números do paper); sem eles, deixe null")
        elif declarado != calculado:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): significativo_entre_grupos = {str(declarado).lower()}, "
                         f"mas p/IC95% extraídos dão {str(calculado).lower()}")
    return erros


# ------------------------------------------------------------------ CLI

def checar(pmid: str) -> dict:
    ext = json.loads((EXTRACOES / f"{pmid}.json").read_text(encoding="utf-8"))
    arq_t = TEXTOS / f"{pmid}.txt"
    texto = arq_t.read_text(encoding="utf-8") if arq_t.exists() else ""
    sem_suporte = numeros_sem_suporte(ext)
    return {"pmid": pmid, "quando": agora(), "aprovado": not sem_suporte, "numeros_sem_suporte": sem_suporte,
            "texto_disponivel": bool(texto), "possiveis_omissoes": possiveis_omissoes(ext, texto) if texto else []}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("pmid")
    ap.add_argument("--resumo", action="store_true", help="confere os números de data/resumos/<PMID>.md")
    args = ap.parse_args()
    if args.resumo:
        erros = checar_resumo(args.pmid)
        print(json.dumps({"pmid": args.pmid, "aprovado": not erros, "numeros_sem_fonte": erros},
                         ensure_ascii=False, indent=2))
        return 1 if erros else 0
    res = checar(args.pmid)
    CHECAGENS.mkdir(parents=True, exist_ok=True)
    (CHECAGENS / f"{args.pmid}.numeros.json").write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["aprovado"] else 1


if __name__ == "__main__":
    sys.exit(main())
