#!/usr/bin/env python3
"""Checagens de números contra alucinação (complementam checar_citacoes.py).

1. numeros_sem_suporte(extracao): todo número de um campo de dosagem, de população ou de resultado
   precisa aparecer no trecho citado para aquele dado. Trecho real que não sustenta o valor = erro.
2. numeros_resumo_sem_fonte(resumo, fontes): todo número do resumo precisa existir na extração,
   na verificação ou no registro do paper. Número inventado no resumo = erro.
3. possiveis_omissoes(extracao, texto): campo de dosagem marcado null cujo dado parece estar no
   texto-fonte (ex.: "3 sets"). Não é erro automático: o verificador confere cada um.
4. erros_mcid(extracao, tabela): 'atinge_mcid' e 'melhora_intragrupo_atinge_mcid' são calculados
   pelo número extraído com sinal e pela polaridade do instrumento (config: mcid → melhor): a diferença
   precisa ser a favor E >= MCID. A mcid_chave tem de corresponder ao instrumento e o valor, à chave.
5. erros_significancia(extracao): 'significativo_entre_grupos' é calculado pelo p (< 0,05) e pelo
   IC95% (não contém o valor nulo da 'medida': 0 para diferença, 1 para razão). Se p e IC divergem,
   o desfecho vai para 'divergencias_p_ic' e o verificador tem de decidir (revisão obrigatória).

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

from comum import CHECAGENS, CRITERIOS, EXTRACOES, RESUMOS, TEXTOS, VERIFICACOES, agora, carregar_criterios, ler_papers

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

# Convenção de sinal (config/criterios.yaml, seção mcid): diferenca_entre_grupos = 1º grupo de `comparacao` − 2º;
# melhora_intragrupo = final − basal; ambos na escala do instrumento. A polaridade ("melhor": menor/maior) vem da
# chave do MCID, e a chave tem de corresponder ao instrumento (padroes). Assim "a favor do exercício" e atinge_mcid
# saem do sinal do número, nunca do julgamento do agente.
# Extrações gravadas antes dessa regra (config/mcid_legado.txt) e sem mcid_chave ficam como estão.
LEGADO_MCID = CRITERIOS.parent / "mcid_legado.txt"


def pmids_legado_mcid() -> set[str]:
    if not LEGADO_MCID.exists():
        return set()
    return {l.strip() for l in LEGADO_MCID.read_text(encoding="utf-8").splitlines()
            if l.strip() and not l.lstrip().startswith("#")}


def chaves_do_instrumento(instrumento: str, tabela_mcid: dict) -> list[str]:
    """Chaves do MCID cujos padrões casam com o nome do instrumento."""
    return [k for k, v in tabela_mcid.items()
            if any(re.search(p, instrumento, re.I) for p in (v or {}).get("padroes", []))]


def melhora_intragrupo(de: dict) -> float | None:
    """Mudança com sinal (final − basal) relatada pelo paper; se não houver, calculada pelo script (nunca pelo agente)."""
    if de.get("melhora_intragrupo") is not None:
        return de["melhora_intragrupo"]
    b, f = de.get("basal_grupo"), de.get("final_grupo")
    return round(f - b, 4) if b is not None and f is not None else None


def efeito_favoravel(valor: float, melhor: str) -> float:
    """Converte uma diferença com sinal em 'quanto melhora': positivo = a favor (do 1º grupo, ou do basal ao final)."""
    return valor if melhor == "maior" else -valor


def a_favor_do_exercicio(de: dict, tabela_mcid: dict) -> bool | None:
    """A diferença entre grupos favorece o 1º grupo da comparação? None sem chave válida ou sem número."""
    ent = tabela_mcid.get(de.get("mcid_chave") or "")
    v = de.get("diferenca_entre_grupos")
    if not ent or v is None or v == 0:
        return None
    return efeito_favoravel(v, ent["melhor"]) > 0


def _conversao_de_escala(mcid: float, valor: float) -> bool:
    """mcid = valor × 10^k (k = ±1, ±2): ex. 20 mm → 2 cm."""
    return any(abs(mcid - valor * 10 ** k) < 1e-9 for k in (-2, -1, 1, 2))


def erros_mcid(ext: dict, tabela_mcid: dict, legado: bool = False) -> list[str]:
    erros = []
    for i, de in enumerate(ext["desfechos"]):
        rot = f"desfechos[{i}] ({de['instrumento']})"
        preenchidos = [c for c in ("atinge_mcid", "melhora_intragrupo_atinge_mcid") if de[c] is not None]
        if "mcid_chave" not in de:
            if not legado:
                erros.append(f"{rot}: falta mcid_chave (chave de config/criterios.yaml → mcid, ou null)")
            continue
        chave, mcid = de["mcid_chave"], de["mcid_referencia"]
        if chave is None:
            if mcid is not None or preenchidos:
                erros.append(f"{rot}: mcid_referencia/atinge_mcid exigem mcid_chave (a polaridade do instrumento vem "
                             "dela); instrumento fora de config/criterios.yaml → deixe tudo null")
            continue
        ent = tabela_mcid.get(chave)
        if not ent:
            erros.append(f"{rot}: mcid_chave '{chave}' não existe em config/criterios.yaml → mcid")
            continue
        casam = chaves_do_instrumento(de["instrumento"], tabela_mcid)
        if chave not in casam:
            erros.append(f"{rot}: o instrumento não corresponde à mcid_chave '{chave}' "
                         f"(casa com: {', '.join(casam) or 'nenhuma chave'})")
        if mcid is None:
            if preenchidos:
                erros.append(f"{rot}: {', '.join(preenchidos)} preenchido sem mcid_referencia")
            continue
        if mcid <= 0:
            erros.append(f"{rot}: mcid_referencia tem de ser positivo (a direção vem do sinal da diferença)")
            continue
        fonte = (de.get("mcid_fonte") or "").strip()
        if float(mcid) != float(ent["valor"]):
            if not fonte:
                erros.append(f"{rot}: mcid_referencia {mcid:g} difere do valor de '{chave}' ({ent['valor']:g}) e "
                             "não tem mcid_fonte")
            elif "criterios.yaml" in fonte and not _conversao_de_escala(mcid, ent["valor"]):
                erros.append(f"{rot}: mcid_referencia {mcid:g} é atribuído a config/criterios.yaml, mas '{chave}' "
                             f"vale {ent['valor']:g} (e não é conversão de escala ×10)")
        for campo_bool, campo_num, alvo in (("atinge_mcid", "diferenca_entre_grupos", "do 1º grupo da comparação"),
                                            ("melhora_intragrupo_atinge_mcid", "melhora_intragrupo", "do grupo")):
            declarado = de[campo_bool]
            valor = melhora_intragrupo(de) if campo_num == "melhora_intragrupo" else de.get(campo_num)
            if declarado is None:
                continue
            if valor is None:
                extra = " (ou basal_grupo e final_grupo)" if campo_num == "melhora_intragrupo" else ""
                erros.append(f"{rot}: {campo_bool} preenchido exige {campo_num}{extra} (números do paper); sem o "
                             "número, deixe null")
                continue
            efeito = efeito_favoravel(valor, ent["melhor"])
            calculado = efeito >= mcid
            if declarado != calculado:
                sentido = "a favor" if efeito > 0 else "contra" if efeito < 0 else "sem diferença"
                erros.append(f"{rot}: {campo_bool} = {str(declarado).lower()}, mas {campo_num} = {valor:+g} em "
                             f"'{chave}' ({ent['melhor']} é melhor) é {efeito:+g} {sentido} {alvo}, "
                             f"{'>=' if calculado else '<'} MCID {mcid:g} → deve ser {str(calculado).lower()}")
    return erros


# ------------------------------------------------------------------ 5. significância calculada

ALFA = 0.05


MEDIDAS = {"diferenca": 0.0, "razao": 1.0}   # medida do efeito entre grupos → valor nulo (sem efeito)


def medida(de: dict) -> str:
    """'diferenca' (MD, SMD; nulo 0) ou 'razao' (OR, RR, HR; nulo 1). Extração legada sem o campo = diferença."""
    return de.get("medida") or "diferenca"


def significancia_p(de: dict) -> bool | None:
    p, op = de.get("p_valor"), de.get("p_operador") or "="
    return None if p is None else (p < ALFA or (op in ("<", "<=") and p <= ALFA))


def significancia_ic(de: dict) -> bool | None:
    """O IC95% exclui o valor nulo da medida (0 para diferença, 1 para razão)?"""
    lo, hi = de.get("ic95_inferior"), de.get("ic95_superior")
    if lo is None or hi is None:
        return None
    nulo = MEDIDAS[medida(de)]
    return lo > nulo or hi < nulo


def divergencia_p_ic(de: dict) -> bool:
    """p e IC95% extraídos dão significâncias opostas: exige revisão do verificador."""
    sp, si = significancia_p(de), significancia_ic(de)
    return sp is not None and si is not None and sp != si


def significancia(de: dict) -> bool | None:
    """True/False pelo p e/ou pelo IC95%; None sem número ou com p e IC divergentes (decide o verificador)."""
    sinais = {s for s in (significancia_p(de), significancia_ic(de)) if s is not None}
    return sinais.pop() if len(sinais) == 1 else None


def divergencias_p_ic(ext: dict) -> list[dict]:
    """Desfechos com p e IC95% inconsistentes (lista gravada em data/checagens/<PMID>.numeros.json)."""
    return [{"desfecho": i, "instrumento": de["instrumento"], "medida": medida(de), "p_valor": de.get("p_valor"),
             "p_operador": de.get("p_operador"), "ic95": [de.get("ic95_inferior"), de.get("ic95_superior")],
             "significativo_pelo_p": significancia_p(de), "significativo_pelo_ic": significancia_ic(de)}
            for i, de in enumerate(ext["desfechos"]) if divergencia_p_ic(de)]


def erros_significancia(ext: dict, legado: bool = False) -> list[str]:
    erros = []
    for i, de in enumerate(ext["desfechos"]):
        rot = f"desfechos[{i}] ({de['instrumento']})"
        if "medida" not in de and not legado:
            erros.append(f"{rot}: falta medida ('diferenca' para MD/SMD, 'razao' para OR/RR/HR)")
        if medida(de) == "razao":
            lo = de.get("ic95_inferior")
            if lo is not None and lo <= 0:
                erros.append(f"{rot}: medida 'razao' com IC95% <= 0 (razão é sempre positiva; é uma diferença?)")
            mcid_campos = [c for c in ("mcid_chave", "mcid_referencia", "atinge_mcid") if de.get(c) is not None]
            if mcid_campos:
                erros.append(f"{rot}: medida 'razao' não tem MCID; deixe {', '.join(mcid_campos)} null")
        lo, hi = de.get("ic95_inferior"), de.get("ic95_superior")
        if (lo is None) != (hi is None):
            erros.append(f"desfechos[{i}] ({de['instrumento']}): IC95% com só um dos limites")
        elif lo is not None and lo > hi:
            erros.append(f"desfechos[{i}] ({de['instrumento']}): ic95_inferior maior que ic95_superior")
        declarado, calculado = de["significativo_entre_grupos"], significancia(de)
        if declarado is None or divergencia_p_ic(de):   # divergência: o verificador decide (divergencias_p_ic_revisadas)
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
            "texto_disponivel": bool(texto), "possiveis_omissoes": possiveis_omissoes(ext, texto) if texto else [],
            "divergencias_p_ic": divergencias_p_ic(ext)}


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
