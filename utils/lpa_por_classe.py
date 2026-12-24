"""Lucro por ação de empresa com mais de uma classe (Visa, Berkshire): a SEC só separa por classe dentro do arquivo de dados de cada
balanço (<documento>_htm.xml); o companyfacts não traz (auditoria, 24/12/2026).

O número é o que a empresa publicou para a classe do ticker, nunca uma conta nossa. Visa: diluído da classe A. Berkshire: "net earnings per
average equivalent Class B share"; ela não publica diluído, e a classe B equivale a 1/1.500 da A. Sem rede aqui: quem chama passa `baixar`.
"""
from __future__ import annotations

import re

CLASSES = {
    "V": {"tag": "EarningsPerShareDiluted", "membro": "CommonClassAMember", "nome": "lucro por ação diluído da classe A"},
    "BRK-B": {"tag": "EarningsPerShareBasic", "membro": "EquivalentClassBMember", "nome": "lucro por ação equivalente classe B"},
    "BRK-A": {"tag": "EarningsPerShareBasic", "membro": "EquivalentClassAMember", "nome": "lucro por ação equivalente classe A"},
}
BALANCOS_TTM = 5            # cobre os 4 trimestres do TTM e os 4 anteriores (cada balanço repete o ano anterior)
_SEC = "https://www.sec.gov/Archives/edgar/data"


def balancos(submissions: dict, formularios: tuple[str, ...]) -> list[dict]:
    """10-Q/10-K do índice da SEC, do mais novo para o mais antigo."""
    rec = (submissions.get("filings") or {}).get("recent") or {}
    linhas = zip(rec.get("form", []), rec.get("filingDate", []), rec.get("accessionNumber", []), rec.get("primaryDocument", []))
    return sorted(({"form": f, "filed": d, "accn": a, "doc": p} for f, d, a, p in linhas if f in formularios and p), key=lambda x: x["filed"], reverse=True)


def fatos_do_documento(xml: str, tag: str, membro: str) -> list[dict]:
    """[{start, end, val}] da tag, só nos contextos que têm a classe como ÚNICA separação (sem segmento, plano etc.)."""
    datas = {}
    for m in re.finditer(r"<(?:\w+:)?context\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</(?:\w+:)?context>", xml, re.S):
        membros = re.findall(r"<(?:\w+:)?(?:explicit|typed)Member\b[^>]*>(.*?)</(?:\w+:)?(?:explicit|typed)Member>", m.group(2), re.S)
        if len(membros) != 1 or membros[0].strip().split(":")[-1] != membro:
            continue
        ini, fim = (re.search(rf"<(?:\w+:)?{n}>\s*(\d{{4}}-\d\d-\d\d)", m.group(2)) for n in ("startDate", "endDate"))
        if ini and fim:
            datas[m.group(1)] = (ini.group(1), fim.group(1))
    saida = {}
    for m in re.finditer(rf"<us-gaap:{tag}\b([^>]*)>\s*(-?[\d.]+)\s*</us-gaap:{tag}>", xml):
        ctx = re.search(r"\bcontextRef=\"([^\"]+)\"", m.group(1))
        periodo = datas.get(ctx.group(1)) if ctx else None
        if periodo:
            valor = float(m.group(2))
            if saida.setdefault(periodo, valor) != valor:
                raise ValueError(f"{tag} com dois valores para o mesmo período {periodo}")
    return [{"start": i, "end": f, "val": v} for (i, f), v in saida.items()]


def com_a_classe(ticker: str, cik: str, fatos: dict, submissions, baixar, *, anual: bool = False) -> dict:
    """companyfacts com o lucro por ação da classe no lugar de EarningsPerShareDiluted. Ticker comum: devolve `fatos` sem mudar nada.

    `submissions()` = índice da empresa; `baixar(url)` = texto. `anual`: só 10-K, o último e o de dois anos antes (5 anos). Falha em
    qualquer balanço sobe: a rodada mantém o valor gravado, nunca calcula pela metade."""
    cfg = CLASSES.get(ticker.upper())
    if not cfg:
        return fatos
    docs = balancos(submissions(), ("10-K",) if anual else ("10-Q", "10-K"))
    docs = docs[:3:2] if anual else docs[:BALANCOS_TTM]
    lista = []
    for d in docs:
        base = f"{_SEC}/{int(cik)}/{d['accn'].replace('-', '')}"
        achados = fatos_do_documento(baixar(f"{base}/{re.sub(r'[.]html?$', '', d['doc'])}_htm.xml"), cfg["tag"], cfg["membro"])
        lista += [{**x, "form": d["form"], "filed": d["filed"], "accn": d["accn"]} for x in achados]
    gaap = {k: v for k, v in ((fatos.get("facts") or {}).get("us-gaap") or {}).items()}
    gaap["EarningsPerShareDiluted"] = {"units": {"USD/shares": lista}}
    return {**fatos, "facts": {**(fatos.get("facts") or {}), "us-gaap": gaap}}
