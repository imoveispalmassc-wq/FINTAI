"""Depois do fechamento o Yahoo manda a barra do dia sem Close (caso real, MU e AAPL em 22/12/2026)."""
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from calculos import calcular, completar_ultimo_pregao
from tela.dados import montar
from tests.test_app import _carregar_funcao

NY = "America/New_York"


def _hist(close=np.nan, high=777.40, low=747.85):
    idx = pd.bdate_range("2025-06-02", "2026-12-22", tz=NY)
    c = pd.Series(np.linspace(300, 806, len(idx)), idx)
    c.iloc[-2] = 800.0
    h = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Adj Close": c,
                      "Volume": 1000, "Dividends": 0.0, "Stock Splits": 0.0})
    h.iloc[-1, :5] = [758.13, high, low, close, close]
    return h


def _info(preco=773.915, quando="2026-12-22 16:00", **mais):
    return {"regularMarketPrice": preco, "regularMarketTime": int(pd.Timestamp(quando, tz=NY).timestamp()),
            "exchangeTimezoneName": NY, **mais}


def _5min(preco=773.92, dia="2026-12-22"):
    return pd.DataFrame({"Close": [770.0, preco]}, index=pd.DatetimeIndex([f"{dia} 15:50", f"{dia} 15:55"], tz=NY))


def test_barra_do_dia_sem_close_usa_o_fechamento_de_hoje_e_nao_o_de_ontem():
    r = calcular(completar_ultimo_pregao(_hist(), _info()), None)
    assert r.preco_atual == 773.915 and r.data_ultimo.date() == dt.date(2026, 12, 22)
    assert r.variacao_dia == pytest.approx(-3.26, abs=0.01)


def test_sem_preco_no_info_usa_o_grafico_de_5_minutos():
    assert completar_ultimo_pregao(_hist(), {}, _5min())["Close"].iloc[-1] == 773.92
    assert completar_ultimo_pregao(_hist(), None, _5min())["Adj Close"].iloc[-1] == 773.92


@pytest.mark.parametrize("info,intra", [
    ({}, None),                                                   # nenhuma fonte
    (_info(quando="2026-12-21 16:00"), None),                     # preço de outro dia
    (_info(preco=800.0), None),                                   # fora da mínima/máxima do dia
    (_info(preco=float("nan")), None),
    ({}, _5min(dia="2026-12-21")),
])
def test_sem_confirmacao_nao_inventa_preco(info, intra):
    h = completar_ultimo_pregao(_hist(), info, intra)
    assert pd.isna(h["Close"].iloc[-1]) and calcular(h, None).preco_atual == 800.0


def test_barra_completa_nao_muda():
    h = _hist(close=770.0)
    pd.testing.assert_frame_equal(completar_ultimo_pregao(h, _info(), _5min()), h)


def test_nao_altera_o_historico_recebido():
    h = _hist()
    completar_ultimo_pregao(h, _info())
    assert pd.isna(h["Close"].iloc[-1])


def _after(hist):
    info = _info(postMarketPrice=781.33, postMarketChangePercent=0.958,
                 postMarketTime=int(pd.Timestamp("2026-12-22 19:59", tz=NY).timestamp()))
    d = {"hist": hist, "info": info, "intraday": {}, **dict.fromkeys(
        ("lpa_tri", "lucro_tri", "lpa_anual", "receita_anual", "receita_tri", "est_lucro", "est_receita", "est_cresc"))}
    return montar("MU", d, calcular(hist, None), {}, None)["after"]


def test_after_market_so_aparece_junto_do_preco_do_mesmo_pregao():
    assert _after(completar_ultimo_pregao(_hist(), _info()))["preco"] == 781.33
    assert _after(_hist()) is None                                # preço ficou em 21/12: a % seria de outro preço


def test_comparativo_nao_volta_para_o_pregao_anterior():
    f = _carregar_funcao("_preco_comparativo")
    f.__globals__["dt"] = dt
    p = {"preco": 773.915, "data": "22/12/2026"}
    assert f(p, {"preco": 800.0, "data": dt.date(2026, 12, 21), "erro": False}) == 773.915
    assert f(p, {"preco": 775.0, "data": dt.date(2026, 12, 22), "erro": False}) == 775.0
    assert f(p, {"preco": None, "data": None, "erro": True}) == 773.915
