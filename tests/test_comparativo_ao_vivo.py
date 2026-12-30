"""Comparativo com a cotação de agora e a variação do dia (29/12/2026, pedido do usuário)."""
import datetime as dt

import pandas as pd

import tela
import tela.dados
import tela.estudo
import tela.mercado
from tests.test_app import _carregar_funcao


def _funcoes():
    nomes = ("_preco_comparativo", "_fora_do_pregao_comparativo", "_zona_comparativo", "_no_dia", "_ao_vivo", "_cotacao_lida")
    f = {n: _carregar_funcao(n) for n in nomes}
    for funcao in f.values():
        funcao.__globals__.update({**f, "dt": dt, "pd": pd, "tela": tela})
    return f


FAIXA = {"oportunidadeAte": 70.0, "caroAcima": 130.0, "decisao": {"zona": "Zona neutra"}}
PACOTE = {"ticker": "RENT3.SA", "preco": 28.33, "varDia": 0.39, "data": "29/12/2026", "after": None, "dividendo": 1.4, "conservadorFaixa": None,
          "decisao": {"zona": "Zona neutra"}}


def _cot(preco, dia, **campos):
    return {"preco": preco, "data": dia, "erro": False, "bruta": campos}


def test_variacao_do_dia_usa_a_base_do_card_e_nao_a_do_yahoo():
    f = _funcoes()["_ao_vivo"]
    # dia ex-JCP: o Yahoo diria +2,20% (28,35 sobre 27,74); o card compara com o fechamento de 28,22
    r = f(PACOTE, _cot(28.35, dt.date(2026, 12, 29), regularMarketChangePercent=2.1967795))
    assert r["Preço"] == 28.35 and round(r["No dia"], 1) == 0.5
    assert round(r["DY %"], 2) == round(1.4 / 28.35 * 100, 2)


def test_pregao_novo_compara_com_o_fechamento_do_pacote():
    f = _funcoes()["_no_dia"]
    assert round(f({**PACOTE, "data": "28/12/2026"}, 29.0, dt.date(2026, 12, 29)), 2) == round((29.0 / 28.33 - 1) * 100, 2)
    assert f({**PACOTE, "varDia": None}, 29.0, dt.date(2026, 12, 29)) is None and f(PACOTE, None, None) is None


def test_sem_cotacao_ou_de_pregao_anterior_fica_o_pacote():
    f = _funcoes()["_ao_vivo"]
    for cot in ({}, {"preco": None, "data": None, "erro": True}, _cot(20.0, dt.date(2026, 12, 28))):
        r = f(PACOTE, cot)
        assert r["Preço"] == 28.33 and round(r["No dia"], 2) == 0.39


def test_zona_acompanha_o_preco_de_agora():
    f = _funcoes()["_zona_comparativo"]
    p = {"conservadorFaixa": FAIXA, "decisao": {"zona": "Faixa superior"}}
    assert [f(p, v) for v in (70.0, 70.01, 130.0, 130.01)] == ["Faixa inferior", "Zona neutra", "Zona neutra", "Faixa superior"]
    assert f(p) == "Zona neutra" and f({"conservadorFaixa": None, "decisao": {"zona": "Faixa inferior"}}, 10.0) == "Faixa inferior"


def test_after_so_nos_eua():
    f = _funcoes()["_ao_vivo"]
    q = {"postMarketPrice": 101.0, "postMarketChangePercent": 1.0, "exchangeTimezoneName": "America/New_York",
         "postMarketTime": int(pd.Timestamp("2026-12-29 17:00", tz="America/New_York").timestamp())}
    p = {**PACOTE, "ticker": "MU", "preco": 100.0}
    r = f(p, _cot(100.0, dt.date(2026, 12, 29), **q))
    assert r["Fora do pregão"] == "After 101,00 (+1,00%)" and r["_variacao_fora"] == 1.0
    assert f(PACOTE, _cot(28.35, dt.date(2026, 12, 29), **q))["Fora do pregão"] is None


def test_cotacao_lida_da_o_dia_da_bolsa():
    f = _funcoes()["_cotacao_lida"]
    quando = int(pd.Timestamp("2026-12-29 16:00", tz="America/New_York").timestamp())
    r = f({"regularMarketPrice": 732.115, "regularMarketTime": quando, "exchangeTimezoneName": "America/New_York"})
    assert r["preco"] == 732.115 and r["data"] == dt.date(2026, 12, 29) and not r["erro"]
    assert f({})["erro"] and f({"regularMarketPrice": 1.0})["erro"]


def test_tabela_mostra_subindo_ou_caindo_com_seta_e_cor():
    montar = _carregar_funcao("_tabela_comparativo")
    montar.__globals__.update(pd=pd, tela=tela)
    linha = lambda t, v: {"Ticker": t, "Preço": 1.0, "No dia": v, "_vivo": {}, "_after": None}
    tab = montar([linha("SOBE", 1.489), linha("CAI", -1.89), linha("PARADA", 0.0), linha("SEM", None), {"Ticker": "RUIM", "_erro": "x"}])
    html = tab.to_html()
    assert "▲ 1,49%" in html and "▼ 1,89%" in html and "0,00%" in html and "▲ 0,00%" not in html and "nan" not in html
    assert html.count("#34d399") == 1 and html.count("#f87171") == 1
    assert "_vivo" not in tab.data and "_after" not in tab.data
    assert list(tab.data["No dia"].dropna().sort_values().index) == ["CAI", "PARADA", "SOBE"]


def test_uma_consulta_so_para_a_lista_e_renovacao_de_minuto_em_minuto():
    fonte = open("app.py", encoding="utf-8").read()
    assert '",".join(tickers)' in fonte and "yf.download(tickers=tickers, period=\"5d\"" not in fonte
    assert "@st.fragment(run_every=60)\ndef mostrar_comparativo" in fonte
