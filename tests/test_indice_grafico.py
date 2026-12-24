"""Linha do índice da bolsa no gráfico do Quantitativo (pedido do usuário, 23/12/2026)."""
import pandas as pd
import pytest

from calculos import cotacao_do_grafico
from tela.montagem_js import js_da_tela
from tela.series import indice_da_bolsa, indice_nas_series, series_do_grafico


def _df(valores, fim="2026-12-22", freq="B", tz="America/New_York"):
    idx = pd.date_range(end=fim, periods=len(valores), freq=freq, tz=tz)
    c = pd.Series(valores, idx, dtype=float)
    return pd.DataFrame({"Open": c, "High": c, "Low": c, "Close": c, "Volume": 1.0})


def _dias(n, inicio, passo):
    return [inicio + passo * i for i in range(n)]


@pytest.mark.parametrize("ticker, bolsa, esperado", [
    ("PETR4.SA", "SAO", "^BVSP"), ("SNDK", "NMS", "^IXIC"), ("GE", "NYQ", "^GSPC"), ("SPY", "PCX", "^GSPC")])
def test_indice_e_o_da_bolsa_do_ticker(ticker, bolsa, esperado):
    assert indice_da_bolsa(ticker, {"exchange": bolsa})[0] == esperado


@pytest.mark.parametrize("ticker, info", [("SAP.DE", {"exchange": "GER"}), ("MU", {}), ("MU", None), ("^IXIC", {"exchange": "NMS"})])
def test_outra_bolsa_ou_sem_ficha_nao_inventa_indice(ticker, info):
    assert indice_da_bolsa(ticker, info) is None


def test_ficha_recusada_pelo_yahoo_usa_a_bolsa_do_grafico():
    assert indice_da_bolsa("SNDK", cotacao_do_grafico({"exchangeName": "NMS", "regularMarketPrice": 85.0}))[1] == "Nasdaq"


def test_parte_do_mesmo_dia_que_o_ticker():
    acao, ind = _df(_dias(1600, 50, 0.1)), _df(_dias(1700, 1000, 1))
    s = indice_nas_series(series_do_grafico(acao, {}), acao, ind, {})
    c = ind["Close"]
    assert s["10d"]["indice"][0] == 0 and len(s["10d"]["indice"]) == len(s["10d"]["c"]) == 11
    assert s["10d"]["indice"][-1] == pytest.approx((c.iloc[-1] / c.iloc[-11] - 1) * 100, abs=1e-3)
    # 5 anos: mesma data-base da variação do ticker, não a primeira semana desenhada
    base = c[c.index <= c.index[-1] - pd.DateOffset(years=5)].iloc[-1]
    assert s["5a"]["indice"][-1] == pytest.approx((c.iloc[-1] / base - 1) * 100, abs=1e-3)
    assert s["max"]["indice"][0] == 0


def test_hoje_compara_com_o_fechamento_anterior():
    acao, ind = _df([100.0] * 30), _df([1000.0] * 30)
    hoje = lambda v: _df(v, fim="2026-12-22 11:00", freq="5min")
    s = indice_nas_series(series_do_grafico(acao, {"hoje": hoje([101, 102, 103])}), acao, ind, {"hoje": hoje([1010, 1020, 1030])})
    assert s["hoje"]["indice"] == [1.0, 2.0, 3.0]
    assert s["10d"]["indice"][-1] == 3.0             # o último dia usa o índice de agora


def test_10d_leva_o_fechamento_do_indice_do_proprio_dia():
    acao, ind = _df(_dias(30, 100, 1)), _df(_dias(30, 1000, 10))
    r = indice_nas_series(series_do_grafico(acao, {}), acao, ind, {})
    assert r["10d"]["indicePontos"] == [round(x, 2) for x in ind["Close"].iloc[-11:]] and "indicePontos" not in r["1a"]
    falta = indice_nas_series(series_do_grafico(acao, {}), acao, ind.drop(index=ind.index[-3]), {})["10d"]
    assert falta["indicePontos"][-3] is None and falta["indice"][-3] is None     # nunca repete o da véspera


def test_sem_indice_a_linha_some():
    acao = _df(_dias(300, 50, 0.1))
    antes = series_do_grafico(acao, {})
    assert indice_nas_series(antes, acao, None, {}) == antes
    velho = _df(_dias(300, 1000, 1), fim="2026-06-30")
    assert "indice" not in indice_nas_series(antes, acao, velho, {})["10d"]
    novo = _df(_dias(20, 1000, 1))                    # índice começa depois do período: não desenha pela metade
    assert "indice" not in indice_nas_series(antes, acao, novo, {})["1a"]


def test_indice_fica_no_bloco_proprio_e_so_no_quantitativo():
    js = js_da_tela("detalhe")
    assert "const mostra = modo === 'simons' && (!!abaExtra || (!!idx && tem(idx[n - 1])));" in js
    assert "['gbox', 'gvela', 'gvar', 'glegenda'].forEach(id => { $(id).hidden = mostra; });" in js   # sem índice, o de preço continua


def test_tabela_por_dia_so_no_10d():
    assert "escala !== '10d' ? '' : `<table" in js_da_tela("detalhe")


def test_pregao_encerrado_usa_o_fechamento_oficial_dos_dois():
    """Bug de 23/12/2026: o card dizia -0,37% e o comparativo -0,45% (último preço de 5 min, sem o leilão)."""
    acao, ind = _df([100.0] * 29 + [104.0]), _df([1000.0] * 29 + [1050.0])
    cinco = lambda v: {k: _df(v, fim="2026-12-22 15:55", freq="5min") for k in ("hoje", "1s", "1m")}
    ser = series_do_grafico(acao, cinco([101, 102, 103]))
    assert all(ser[k]["c"][-1] == 104 and ser[k]["h"][-1] == 104 for k in ("hoje", "1s", "1m"))
    s = indice_nas_series(ser, acao, ind, cinco([1010, 1020, 1030]), lambda dia: True)
    assert s["hoje"]["indice"][-1] == 5.0 and s["10d"]["indicePontos"][-1] == 1050
    aberto = indice_nas_series(ser, acao, ind, cinco([1010, 1020, 1030]), lambda dia: False)
    assert aberto["10d"]["indicePontos"][-1] == 1030            # pregão aberto: o de 5 min é o mais novo
