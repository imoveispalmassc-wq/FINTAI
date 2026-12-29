"""Lucro por ação do trimestre lido no comunicado de resultados (8-K, Exhibit 99.1), antes do 10-Q/10-K.

Caso real (ADBE, 24/12/2026): resultado do ano divulgado em 09/12, 10-K só em janeiro; a tela ficou um trimestre atrás. No 4º tri do
calendário isso atinge quase todas as empresas dos EUA ao mesmo tempo.

O comunicado mistura lucro contábil e ajustado, trimestre e ano, e cada empresa usa uma ordem de colunas. Por isso o número só vale com
PROVA na própria linha: ao lado dele têm de estar valores que já conhecemos do balanço oficial (o mesmo trimestre do ano anterior, o
trimestre anterior ou o ano anterior inteiro). Linha ajustada não casa com o contábil e fica de fora. Duas linhas que casam e discordam:
nenhuma vale. Sem prova, a tela espera o 10-Q/10-K. Só texto -> número; sem rede.
"""
from __future__ import annotations

import datetime as dt
import re

from utils import base_acoes
from utils.sec_eps_trimestre import MESES_EN

IGUAL = 0.0051            # mesmo valor publicado
CENTAVOS_4T = 0.021       # 4º tri do ano anterior por conta (ano - 9 meses) x o publicado: difere em até 2 centavos (ADBE: 4,44 x 4,45)

_NUM = r"(?<![\d,.])(?:\$\s*)?(\(\s*)?(?:\$\s*)?(-\s?)?(?:\$\s*)?(\d{1,4}\.\d{2,3})(?![\d.]|\s*\)?\s*%)(?:\s*\))?"
RE_NUM = re.compile(_NUM)
RE_SEQUENCIA = re.compile(_NUM + r"\s*")
RE_ROTULO = re.compile(r"\bdilut(?:ed|ion)\b", re.I)
RE_DATA = re.compile(r"\b(?:ended|ending|as of|at)\b[^.;]{0,50}?\b([A-Z][a-z]{2,8})\.?\s+(\d{1,2}),?\s+(20\d{2})(?:\s+(20\d{2})\b)?", re.S | re.I)
RE_OUTRO_NUMERO = re.compile(r"\d\d|\d,\d")      # nota de rodapé de um dígito pode ("diluted 2 $ 5.12", CAT); outro número no meio do rótulo não


def fim_do_trimestre(texto: str, apos: dt.date, ano_antes: dt.date, entregue: dt.date) -> dt.date | None:
    """A data de fim escrita no comunicado: 1 trimestre depois de `apos` e 1 ano depois de `ano_antes`. Mais de uma: None."""
    achadas = set()
    for m in RE_DATA.finditer(texto):
        mes = MESES_EN.get(m.group(1)[:3].lower())
        for ano in filter(None, m.group(3, 4)):              # "December 31, 2024 2025": duas colunas com o mesmo dia
            try:
                d = dt.date(int(ano), mes or 0, int(m.group(2)))
            except ValueError:
                continue
            if base_acoes.consecutivos([apos, d]) and 357 <= (d - ano_antes).days <= 378 and d < entregue:
                achadas.add(d)
    return achadas.pop() if len(achadas) == 1 else None


def linhas(texto: str) -> list[list[float]]:
    """Sequência de números de cada linha com "diluted"/"dilution" no rótulo."""
    saida = []
    for r in RE_ROTULO.finditer(texto):
        trecho = texto[r.end(): r.end() + 700]
        m = RE_NUM.search(trecho[:160])
        if not m or RE_OUTRO_NUMERO.search(trecho[:m.start()]):
            continue
        valores, pos = [], m.start()
        while (n := RE_SEQUENCIA.match(trecho, pos)):
            valores.append((-1 if n.group(1) or n.group(2) else 1) * float(n.group(3)))
            pos = n.end()
        saida.append(valores)
    return saida


def _igual(a: float, b: float | None, folga: float = IGUAL) -> bool:
    return b is not None and abs(a - b) <= folga


def _provar(v: list[float], c: dict, atual_primeiro: bool) -> dict | None:
    """Trimestre novo (e ano, se houver) na linha, pela posição dos valores já conhecidos. `atual_primeiro`: alguma linha do ano provou que
    a coluna nova vem antes; sem isso, dois trimestres quase iguais não dizem qual é o novo (0,53 e 0,51)."""
    folga = CENTAVOS_4T if c.get("ano_antes_calculado") else IGUAL
    ultimos = c["ultimos"]                                   # 3 trimestres anteriores ao novo, do mais antigo ao mais novo
    if len(v) >= 5 and _igual(v[0], c["ano_antes"], folga) and all(_igual(a, b) for a, b in zip(v[1:4], ultimos)):
        novo, antes, resto = v[4], v[0], []                  # 5 trimestres em ordem crescente
    elif len(v) >= 3 and _igual(v[1], ultimos[-1]) and _igual(v[2], c["ano_antes"], folga):
        novo, antes, resto = v[0], v[2], v[3:]
    elif len(v) >= 2 and _igual(v[1], c["ano_antes"], folga):
        if not atual_primeiro and c.get("ano_antes_calculado") and v[0] != v[1] and _igual(v[0], c["ano_antes"], folga):
            return {"lpa": None}                             # dúvida: derruba a leitura toda, não só a linha
        novo, antes, resto = v[0], v[1], v[2:]
    elif len(v) >= 4 and _igual(v[0], c["ano_antes"], folga) and _fecha_o_ano(v[3], v[2], v[1], c):
        return {"lpa": v[1], "ano_antes": v[0], "ano": v[3]}  # ano antigo primeiro (UBER): só com o ano inteiro provando a ordem
    else:
        return None
    ano = next((a for a, ant in zip(resto, resto[1:]) if _fecha_o_ano(a, ant, novo, c)), None)
    return {"lpa": novo, "ano_antes": antes, "ano": ano}


def _fecha_o_ano(ano: float, ano_ant: float, novo: float | None, c: dict) -> bool:
    """4º tri: a coluna do ano anterior é a oficial e ano - 9 meses dá o trimestre (folga da média de ações). Sem `novo`: o valor do ano
    anterior, com o trimestre implícito na faixa do ano (serve só para a ordem das colunas)."""
    if novo is None:
        return _igual(ano_ant, c["anual_antes"]) and not _igual(ano, c["ano_antes"], CENTAVOS_4T) \
            and abs(ano - c["nove_meses"]) <= max(0.05, abs(ano))
    return c.get("anual_antes") is not None and _igual(ano_ant, c["anual_antes"]) \
        and abs(ano - c["nove_meses"] - novo) <= max(0.05, 0.03 * abs(ano))


def ler(texto: str, conhecidos: dict, entregue: dt.date) -> tuple[dict | None, str]:
    """(achado, motivo). `conhecidos`: apos, ano_antes_fim, ano_antes, ano_antes_calculado, ultimos e, no 4º tri, anual_antes e nove_meses."""
    fim = fim_do_trimestre(texto, conhecidos["apos"], conhecidos["ano_antes_fim"], entregue)
    if not fim:
        return None, "não achei a data de fim do trimestre no comunicado"
    if re.search(r"discontinued operations", texto, re.I):       # a tela usa as contínuas: só o balanço separa com segurança (AMD, 4T25)
        return None, "comunicado com operações descontinuadas: espera o 10-Q/10-K"
    todas = linhas(texto)
    anual = conhecidos.get("anual_antes")
    ordem = {ant_em_2o for v in todas for a, b in zip(v, v[1:]) for ant_em_2o in (True, False)
             if anual is not None and _fecha_o_ano(*((a, b) if ant_em_2o else (b, a)), None, conhecidos)}
    provados = [p for v in todas if (p := _provar(v, conhecidos, ordem == {True}))]
    if not provados:
        return None, "nenhuma linha do comunicado bate com o lucro oficial do ano anterior"
    if any(p["lpa"] is None for p in provados):
        return None, "trimestres quase iguais e sem prova de qual coluna é a nova"
    if len({round(p["lpa"], 3) for p in provados}) > 1:
        return None, "linhas do comunicado com valores diferentes para o mesmo trimestre"
    novo = provados[0]["lpa"]                                     # o ano pode estar em outra tabela (KO)
    anos = {round(p["ano"], 3) for p in provados if p["ano"] is not None} \
        | {round(a, 3) for v in todas for a, ant in zip(v, v[1:]) if _fecha_o_ano(a, ant, novo, conhecidos)}
    return {**provados[0], "ano": anos.pop() if len(anos) == 1 else None, "fim": fim}, ""


# receita do trimestre (29/12/2026): sem ela a 1ª etapa do Estudo ficava "Sem dado" entre o comunicado e o balanço (CEG, CTAS)
RE_RECEITA = re.compile(r"\b(?:revenues?|sales)\b[^\d$%.;]{0,40}?(?=\$?\s*\d)", re.I)
RE_VALOR = re.compile(r"\$?\s*(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(?![\d,.]*\d|\s*%)\s*")
ESCALAS = (1.0, 1e3, 1e6)
DIGITOS_PROVA = 4          # menos que isso ("9.6 bilhões", "412") pode coincidir por acaso


def ler_receita(texto: str, antes: float, ultimo: float | None = None, oficiais=()) -> float | None:
    """Receita do trimestre novo, em dólares. Mesma regra do lucro por ação: só vale com a receita OFICIAL do mesmo trimestre do ano anterior
    na coluna seguinte (ou o trimestre anterior e depois ela). `oficiais`: receitas já conhecidas; se a 1ª coluna é uma delas, a tabela vai
    do ano antigo para o novo e a linha não serve. Linhas que discordam (receita ajustada, orgânica): nenhuma vale."""
    achados = []
    for r in RE_RECEITA.finditer(texto):
        valores, pos = [], r.end()
        while len(valores) < 3 and (m := RE_VALOR.match(texto, pos)):
            casas = len(m.group(2) or ".") - 1
            valores.append((float(m.group(1).replace(",", "") + (m.group(2) or "")), 0.51 * 10 ** -casas, len(re.sub(r"\D", "", m.group(0)))))
            pos = m.end()
        for escala in ESCALAS:
            def bate(i, oficial):
                return oficial is not None and len(valores) > i and valores[i][2] >= DIGITOS_PROVA \
                    and abs(valores[i][0] * escala - oficial) <= valores[i][1] * escala
            if not (bate(1, antes) or (bate(1, ultimo) and bate(2, antes))):
                continue
            novo = valores[0][0] * escala
            if valores[0][2] >= DIGITOS_PROVA and 0.2 <= novo / antes <= 5 and not any(bate(0, o) for o in oficiais):
                achados.append((valores[0][1] * escala, novo))
    if not achados:
        return None
    fino = min(achados)
    return fino[1] if all(abs(v - fino[1]) <= folga + fino[0] for folga, v in achados) else None
