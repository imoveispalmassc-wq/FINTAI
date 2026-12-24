"""Leitura do LPA do trimestre no press release / 8-K / 6-K (EUA), só texto -> número.

Extraído de utils/fetch_guidance.py sem mudar comportamento (mesmas regex, mesmas regras).
fetch_guidance reexporta todos os nomes (fachada de compatibilidade).
"""
from __future__ import annotations

import datetime as dt
import re


# LPA ajustado do trimestre no press release (8-K Exhibit 99.1): "Third quarter adjusted EPS of $1.77"
RE_EPS_AJUSTADO_TRI = re.compile(
    r"adjusted(?:\s?\(\d\))?\s+(?:net\s+)?(?:diluted\s+)?(?:earnings\s+per\s+(?:diluted\s+)?share|eps)(?:\b|(?=\d))[^$.]{0,60}?(\(?\s?\$\s?\(?\s?-?)(\d{1,3}\.\d{2})", re.I)
# O valor é do ano anterior ("compared to adjusted EPS of $0.42 in the prior year", CSX) ou é faixa de previsão ("$0.95 to $1.01", VRT)
RE_COMPARACAO_ANTES = re.compile(r"(?:compared\s+(?:to|with)|versus|vs\.?|from|up\s+from|down\s+from)\s+(?:an?\s+)?$", re.I)
RE_OUTRO_PERIODO_DEPOIS = re.compile(r"^\)?\d?,?\s*(?:(?:to|-|–|—|\+/-|±)\s*\$?\s?\(?\d|(?:per\s+share\s+)?,?\s*(?:in|for)\s+(?:the\s+)?"
                                     r"(?:prior|previous|same|year[- ]ago|full[- ]year|fiscal\s+year|(?:first|second|third|fourth)\s+quarter\s+(?:of\s+)?last))", re.I)


RE_NAO_TRIMESTRE = re.compile(r"full[- ]year|year[- ]to[- ]date|\bytd\b|nine months|six months|annual|outlook|guidance|"
                              r"expects?|forecast|\b20\d{2}\s+adjusted", re.I)


def _secao_do_ano(antes: str) -> bool:
    """O último período citado antes do valor é o ano inteiro ("Full-Year 2025 Highlights ... adjusted EPS $16.46", LIN)."""
    citados = re.findall(r"full[- ]year|quarter", antes, re.I)
    return bool(citados) and citados[-1].lower().startswith("full")


def extrair_eps_ajustado_trimestre(texto: str) -> float | None:
    """Primeiro LPA ajustado do comunicado que é do trimestre (não do ano, do acumulado nem da projeção)."""
    for m in RE_EPS_AJUSTADO_TRI.finditer(texto):
        antes = texto[max(0, m.start() - 90): m.start()] + m.group(0)
        if RE_NAO_TRIMESTRE.search(antes) or _secao_do_ano(texto[max(0, m.start() - 400): m.start()]) or RE_COMPARACAO_ANTES.search(texto[max(0, m.start() - 40): m.start()]) \
                or RE_OUTRO_PERIODO_DEPOIS.search(texto[m.end(): m.end() + 60]):
            continue
        # prejuízo entre parênteses, antes ou depois do cifrão: "($0.34)" e "$(0.34)" (IONQ, 24/12/2026: saía como lucro)
        return -float(m.group(2)) if "(" in m.group(1) or "-" in m.group(1) else float(m.group(2))
    return None


# Quando o 10-Q/10-K formal do trimestre mais recente ainda não foi protocolado na SEC, o LPA GAAP (não
# ajustado) desse trimestre é buscado no press release/8-K-6-K mais novo - mesma hierarquia de fonte já
# usada no projeto (release no RI > 8-K/6-K na SEC > CVM/ITR). Dois formatos aceitos:
# (1) frase única, muito comum: "GAAP and non-GAAP earnings per diluted share were $2.70 and $2.68,
#     respectively." (ex.: NVIDIA, 3T FY2027)
# (2) tabela "GAAP (...) ... Diluted earnings per share $X.XX ... Non-GAAP (...) ... $Y.YY": usa o
#     primeiro valor antes do cabeçalho "Non-GAAP".
RE_EPS_GAAP_FRASE = re.compile(
    r"GAAP\s+and\s+non-GAAP\s+(?:diluted\s+)?earnings per (?:diluted )?share\s+(?:were|was)\s+"
    r"\$\s?(-?\d{1,3}\.\d{2})\s+and\s+\$\s?(-?\d{1,3}\.\d{2})", re.I)


RE_EPS_GAAP_TABELA = re.compile(r"\bdiluted (?:net )?earnings per (?:diluted )?share\s*\$?\s*(-?\d{1,3}\.\d{2})\b", re.I)


RE_FIM_TRIMESTRE = re.compile(r"(?:quarter|period)\s+ended\s+([A-Za-z]+\.?\s+\d{1,2},?\s+20\d{2})", re.I)


MESES_EN = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
            "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}


def extrair_eps_gaap_trimestre(texto: str) -> float | None:
    """Primeiro LPA GAAP (diluído, não ajustado) do trimestre no press release/8-K/6-K - nunca o do
    ano, do acumulado nem da projeção (mesma lista RE_NAO_TRIMESTRE do LPA ajustado)."""
    m = RE_EPS_GAAP_FRASE.search(texto)
    if m:
        antes = texto[max(0, m.start() - 90): m.start()]
        if not RE_NAO_TRIMESTRE.search(antes):
            return float(m.group(1))
    pos_non_gaap = texto.lower().find("non-gaap")
    janela = texto[:pos_non_gaap] if pos_non_gaap > 0 else texto
    for m in RE_EPS_GAAP_TABELA.finditer(janela):
        antes = janela[max(0, m.start() - 90): m.start()] + m.group(0)
        if RE_NAO_TRIMESTRE.search(antes):
            continue
        return float(m.group(1))
    return None


def extrair_fim_trimestre(texto: str) -> dt.date | None:
    """'the third quarter ended October 25, 2026' -> date(2026, 10, 25). Sem a data por extenso no
    comunicado, devolve None (nunca estima o fim do trimestre)."""
    m = RE_FIM_TRIMESTRE.search(texto)
    if not m:
        return None
    m2 = re.match(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+(20\d{2})", m.group(1))
    if not m2:
        return None
    mes = MESES_EN.get(m2.group(1)[:3].lower())
    if not mes:
        return None
    try:
        return dt.date(int(m2.group(3)), mes, int(m2.group(2)))
    except ValueError:
        return None
