"""Leitura do outlook TRIMESTRAL (EUA) no press release - só informativo, nunca entra no P/L.

Extraído de utils/fetch_guidance.py sem mudar comportamento (mesmas regex, mesmas regras).
fetch_guidance reexporta todos os nomes (fachada de compatibilidade).
"""
from __future__ import annotations

import re

from utils.guidance_padroes import normalizar


RE_OUTLOOK_TRI = re.compile(
    r"(?:(?:guidance\s+for\s+the|(?:’s|'s)\s+outlook\s+for\s+the)\s+(first|second|third|fourth)\s+quarter"
    r"\s+of\s+(?:fiscal\s+)?(\d{4}))"
    r"|(?:for\s+the\s+fiscal\s+(first|second|third|fourth)\s+quarter\s+(\d{4}),?\s+we\s+expect)"
    r"|(?:for\s+the\s+(first|second|third|fourth)\s+quarter\s+of\s+(?:fiscal\s+)?(\d{4}),?\s+[A-Z][\w.&]*\s+expects)"
    # "ASML expects Q4 2026 total net sales..." (abreviado "QN AAAA", sem "quarter" por extenso - ex. ASML)
    r"|(?:[A-Z][\w.&]*\s+expects\s+Q([1-4])\s+(\d{4}))"
    # "We expect fourth-quarter 2026 total net sales..." (composto com hífen, ex. ASML no CEO statement)
    r"|(?:[Ww]e\s+expect\s+(first|second|third|fourth)-quarter\s+(\d{4}))"
    # título de tabela "Business Outlook for Fiscal Second Quarter of 2027" (SNDK)
    r"|(?:Business\s+Outlook\s+for\s+(?:the\s+)?(?:Fiscal\s+)?(first|second|third|fourth)\s+Quarter\s+of\s+(?:Fiscal\s+)?(\d{4}))",
    re.I)


_ORDINAL_TRI = {"first": 1, "second": 2, "third": 3, "fourth": 4, "1": 1, "2": 2, "3": 3, "4": 4}


_NUM_TRI = r"[\$€]?\s*([\d][\d,]*\.?\d*)"


_ESCALA_TRI = {"billion": 1e9, "million": 1e6}


_SIMBOLO_MOEDA_TRI = {"€": "EUR"}   # hoje só euro->dólar (ver converter_outlook_para_usd); $/sem símbolo = USD


def _moeda_tri(trecho: str) -> str | None:
    """Moeda do trecho casado pela regex, pelo símbolo logo antes do número: "€" -> EUR, "$" ou sem
    símbolo -> None (USD, já na moeda da tela - não precisa converter nem marcar)."""
    for simbolo, moeda in _SIMBOLO_MOEDA_TRI.items():
        if simbolo in trecho:
            return moeda
    return None


def _faixa_tri(rotulo: str, texto: str, unidade: bool = False) -> tuple[float, float, str | None] | None:
    """Acha a faixa de 'rotulo' logo depois do rótulo, em qualquer um destes formatos:
    'X ± Y [bilhão/milhão]', 'X to Y [bilhão/milhão]', ou 'X, plus or minus Z%' (faixa por
    percentual do valor central). Devolve já convertido pela unidade (bilhão/milhão), se houver, e a
    moeda do valor original (None = USD; ex. "EUR" quando o documento usa "€" - ver _moeda_tri)."""
    pad_unid = r"\s*(billion|million)?" if unidade else ""
    m = re.search(rf"{rotulo}\D{{0,25}}{_NUM_TRI}{pad_unid}\s*±\s*{_NUM_TRI}", texto, re.I)
    if m:
        unid = m.group(2) if unidade else None
        delta_i = 3 if unidade else 2
        meio, delta = float(m.group(1).replace(",", "")), float(m.group(delta_i).replace(",", ""))
        fator = _ESCALA_TRI.get(unid, 1)
        return (meio - delta) * fator, (meio + delta) * fator, _moeda_tri(m.group(0))
    m = re.search(rf"{rotulo}\D{{0,25}}{_NUM_TRI}{pad_unid}\s*,?\s*plus or minus\s*([\d.]+)\s*%", texto, re.I)
    if m:
        unid = m.group(2) if unidade else None
        pct_i = 3 if unidade else 2
        meio, pct = float(m.group(1).replace(",", "")), float(m.group(pct_i)) / 100
        fator = _ESCALA_TRI.get(unid, 1)
        return meio * (1 - pct) * fator, meio * (1 + pct) * fator, _moeda_tri(m.group(0))
    m = re.search(rf"{rotulo}\D{{0,25}}{_NUM_TRI}{pad_unid}\s*(?:to|-|–)\s*{_NUM_TRI}", texto, re.I)
    if m:
        unid = m.group(2) if unidade else None
        b_i = 3 if unidade else 2
        a, b = float(m.group(1).replace(",", "")), float(m.group(b_i).replace(",", ""))
        fator = _ESCALA_TRI.get(unid, 1)
        return min(a, b) * fator, max(a, b) * fator, _moeda_tri(m.group(0))
    # "between X [bilhão] and Y [bilhão]" (ex.: ASML) - unidade pode repetir em cada lado
    m = re.search(rf"{rotulo}\D{{0,25}}between\s+{_NUM_TRI}{pad_unid}\s+and\s+{_NUM_TRI}{pad_unid}", texto, re.I)
    if m:
        unid = (m.group(2) or m.group(4)) if unidade else None
        b_i = 3 if unidade else 2
        a, b = float(m.group(1).replace(",", "")), float(m.group(b_i).replace(",", ""))
        fator = _ESCALA_TRI.get(unid, 1)
        return min(a, b) * fator, max(a, b) * fator, _moeda_tri(m.group(0))
    return None


def _margem_tri(texto: str) -> float | None:
    """Margem bruta guiada: um valor único (ex. 'Approximately 86%') ou uma faixa ('between 71% and
    72%'); nesse caso devolve o ponto médio (o card mostra o trecho original para conferência)."""
    m = re.search(r"[Gg]ross margins?\D{0,45}between\s+([\d.]+)\s*%\s+and\s+([\d.]+)\s*%", texto, re.I)
    if m:
        return round((float(m.group(1)) + float(m.group(2))) / 2, 2)
    m = re.search(r"[Gg]ross margins?\D{0,45}([\d.]+)\s*%\s*(?:-|–|—|to)\s*([\d.]+)\s*%", texto, re.I)   # "84.4% - 85.4%" (SNDK)
    if m:
        return round((float(m.group(1)) + float(m.group(2))) / 2, 2)
    m = re.search(r"[Gg]ross margins?\D{0,45}([\d.]+)\s*%", texto, re.I)
    return float(m.group(1)) if m else None


# rótulo do LPA guiado; "non-GAAP"/"adjusted" antes ou depois de "Diluted" = não-GAAP (ex. PANW:
# "Diluted non-GAAP net income per share"; LIN: "adjusted diluted earnings per share")
_RE_ROTULO_LPA = re.compile(r"(?:(non-GAAP|adjusted)\s+)?Diluted(\s+non-GAAP|\s+adjusted)?\s+"
                            r"(?:net income per share|earnings per share)", re.I)
# cabeçalho de tabela com a coluna GAAP ANTES da coluna Non-GAAP (ex. MU: "FQ1-27 GAAP (1) Outlook
# Non-GAAP (2) Outlook") - aí o 1º número da linha do LPA é o GAAP
_RE_GAAP_SEM_VALOR = re.compile(r"\s*(?:\(\d\)\s*)?N/?A\b", re.I)   # coluna GAAP vazia: o 1º número é o ajustado (SNDK)
_RE_EM_MILHOES = re.compile(r"\(\s*(?:\$\s*)?in\s+millions", re.I)
_RE_CABECALHO_GAAP = re.compile(r"(?<![Nn]on-)(?<![Nn]on )\bGAAP\b.{0,60}?\bNon-GAAP\b", re.S)


def base_lpa_outlook(texto: str | None) -> str | None:
    """Base do LPA do guidance trimestral: "GAAP", "não-GAAP" ou None (não dá para confirmar).

    Não-GAAP quando o próprio rótulo diz ("Diluted non-GAAP net income per share", ex. PANW;
    "adjusted diluted earnings per share", ex. LIN). GAAP
    só quando a tabela tem a coluna GAAP antes da Non-GAAP e o rótulo não diz non-GAAP (o 1º número
    lido é o da coluna GAAP). Qualquer outro formato: None - quem usa trata como não confirmado."""
    if not texto:
        return None
    t = normalizar(texto)
    m = _RE_ROTULO_LPA.search(t)
    if m and (m.group(1) or m.group(2)):
        return "não-GAAP"
    if m and _RE_GAAP_SEM_VALOR.match(t, m.end()):
        return "não-GAAP" if _RE_CABECALHO_GAAP.search(t[: m.start()]) else None
    return "GAAP" if _RE_CABECALHO_GAAP.search(t[: m.start()] if m else t) else None


# "Non-GAAP diluted net income per share guidance excludes these items totaling $146 million to $197 million" (SNDK)
_RE_EXCLUIDO_DO_LPA = re.compile(r"diluted\s+(?:net income|earnings)\s+per\s+share\s+guidance\s+excludes\s+[^.$]{0,80}?totaling\s+"
                                 r"(?:approximately\s+)?\$\s*([\d.,]+)\s*(million|billion)?\s*(?:to|-|–)\s*\$\s*([\d.,]+)\s*(million|billion)", re.I)
_RE_ACOES_DILUIDAS = re.compile(r"diluted\s+shares(?:\s+outstanding)?\D{0,12}([\d][\d,]*\.?\d*)", re.I)


def ajuste_por_acao(texto: str) -> tuple[float, float] | None:
    """(mínimo, máximo) por ação do que a EMPRESA diz ter deixado de fora do LPA ajustado guiado: valor total informado ÷
    ações diluídas da própria tabela de guidance (em milhões). Faltou qualquer um dos dois: None, nada é estimado."""
    m, a = _RE_EXCLUIDO_DO_LPA.search(texto), _RE_ACOES_DILUIDAS.search(texto)
    if not m or not a or not _RE_EM_MILHOES.search(texto[:200]):
        return None
    acoes = float(a.group(1).replace(",", "")) * 1e6
    fim = _ESCALA_TRI[m.group(4).lower()]
    ini = _ESCALA_TRI[m.group(2).lower()] if m.group(2) else fim
    lo, hi = float(m.group(1).replace(",", "")) * ini, float(m.group(3).replace(",", "")) * fim
    return (round(lo / acoes, 4), round(hi / acoes, 4)) if acoes > 0 and 0 < lo <= hi else None


def extrair_outlook_trimestral_eua(texto: str) -> dict | None:
    """Guidance TRIMESTRAL da própria empresa (receita, margem bruta, LPA do próximo trimestre),
    direto do texto do earnings release (8-K/6-K Exhibit 99.1 na SEC). Informativo: não participa
    do "Previsão atual"/P/L nem do selo GUIDANCE OFICIAL (aquele é guidance ANUAL, campo diferente -
    usar o LPA de 1 trimestre como se fosse do ano inteiro distorceria o P/L). Só pelos padrões de
    texto (sem API do Claude, sem as 4 travas): sem achar com segurança, devolve None e a tela
    simplesmente não mostra o card - nunca inventa um número. Nem toda empresa dá guidance de LPA
    (algumas só dão receita/margem): o que não for achado fica None, sem travar o resto.

    Devolve {"periodo", "receita_min", "receita_max" (na moeda original, já convertido pela unidade),
    "margem_bruta" (%, opcional), "lpa_min", "lpa_max", "lpa_base" ("GAAP"/"não-GAAP"/None - ver
    base_lpa_outlook), "moeda" (None = USD; "EUR" quando o documento
    usa "€" - ver converter_outlook_para_usd para converter pra dólar antes de mostrar na tela),
    "trecho"} ou None."""
    texto = normalizar(texto)
    m = RE_OUTLOOK_TRI.search(texto)
    if not m:
        return None
    ordinal, ano_txt = next((m.group(i), m.group(i + 1)) for i in (1, 3, 5, 7, 9, 11) if m.group(i))
    tri, ano = _ORDINAL_TRI[ordinal.lower()], int(ano_txt)
    janela = texto[m.end(): m.end() + 2000]   # a tabela/lista de outlook vem logo depois do título
    receita = _faixa_tri(r"(?:Revenue|[Tt]otal net sales|[Nn]et sales)", janela, unidade=True)
    lpa = _faixa_tri(r"Diluted(?:\s+non-GAAP)?\s+(?:net income per share|earnings per share)", janela)
    if not receita and not lpa:
        return None
    if receita and receita[1] < 1e6 and _RE_EM_MILHOES.search(janela[:200]):   # unidade no topo da tabela, não no número
        receita = (receita[0] * 1e6, receita[1] * 1e6, receita[2])
    elif receita and receita[1] < 1e6 and re.search(r"Revenue\s*\(\$\s*B\)", janela[:400], re.I):   # "Revenue ($B) $15.0 - $16.0" (INTC)
        receita = (receita[0] * 1e9, receita[1] * 1e9, receita[2])
    base = base_lpa_outlook(janela) if lpa else None
    # a nota de rodapé com o valor excluído fica depois da tabela, fora da janela curta
    ajuste = ajuste_por_acao(texto[m.end(): m.end() + 6000]) if base == "não-GAAP" else None
    return {**({"lpa_ajuste_min": ajuste[0], "lpa_ajuste_max": ajuste[1]} if ajuste else {}),
            "periodo": f"{tri}T FY{ano}",
            "receita_min": receita[0] if receita else None, "receita_max": receita[1] if receita else None,
            "margem_bruta": _margem_tri(janela),
            "lpa_min": lpa[0] if lpa else None, "lpa_max": lpa[1] if lpa else None,
            "lpa_base": base,
            "moeda": (receita[2] if receita else None) or (lpa[2] if lpa else None),
            "trecho": texto[m.start(): m.end() + 300].strip()[:400]}
