"""Variação de ações do mesmo setor: linhas nativas (Altair), em % desde o mesmo dia. Sem conta de pixel nem desenho com div/CSS."""
import altair as alt
import pandas as pd
import streamlit as st

from utils.formato import EIXO

ALTURA_PX = 210
COR_DA_ACAO, COR_DO_BRENT = "#83c9ff", "#f5a524"
CORES = ("#4ade80", "#e879f9", "#f87171", "#facc15", "#a78bfa", "#2dd4bf", "#fb923c", "#f9a8d4", "#a3e635", "#cbd5e1", "#c08457")      # cada empresa fica com a sua, entre ou saia outra


def cores(nome: str, opcoes: list[str], brent: str) -> dict[str, str]:
    empresas = [o for o in opcoes if o != brent]
    return {nome: COR_DA_ACAO, brent: COR_DO_BRENT, **{e: CORES[i % len(CORES)] for i, e in enumerate(empresas)}}


def render_preco_chart(comparacao: dict, cor: dict[str, str], dia_a_dia: bool = False) -> None:
    nomes = [x["nome"] for x in comparacao["linhas"]]
    linhas = alt.Chart(pd.DataFrame(comparacao["pontos"])).mark_line().encode(
        x=alt.X("dia:T", title=None, axis=alt.Axis(format="%d/%m" if dia_a_dia else "%m/%y", tickCount=5 if dia_a_dia else 6, labelFontSize=11, grid=False)),
        y=alt.Y("valor:Q", title=None, scale=alt.Scale(nice=False), axis=alt.Axis(labelExpr=EIXO + " + '%'", tickCount=5)),
        color=alt.Color("nome:N", scale=alt.Scale(domain=nomes, range=[cor[n] for n in nomes]), legend=None),
        strokeWidth=alt.condition(alt.datum.nome == nomes[0], alt.value(2.8), alt.value(1.7)),
        tooltip=[alt.Tooltip("dia:T", title="Dia", format="%d/%m/%Y"), alt.Tooltip("nome:N", title=" "), alt.Tooltip("valor:Q", title="%", format="+.1f")])
    zero = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(color="#64748b", strokeDash=[4, 4]).encode(y="y:Q")
    st.altair_chart((zero + linhas).properties(height=ALTURA_PX), width="stretch")
