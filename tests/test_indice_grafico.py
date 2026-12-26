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
    um = c[c.index <= c.index[-1] - pd.DateOffset(years=1)].iloc[-1]
    assert s["1a"]["indice"][0] == 0 and len(s["1a"]["indice"]) == len(s["1a"]["c"])
    assert s["1a"]["indice"][-1] == pytest.approx((c.iloc[-1] / um - 1) * 100, abs=1e-3)
    # 5 anos: mesma data-base da variação do ticker, não a primeira semana desenhada
    base = c[c.index <= c.index[-1] - pd.DateOffset(years=5)].iloc[-1]
    assert s["5a"]["indice"][-1] == pytest.approx((c.iloc[-1] / base - 1) * 100, abs=1e-3)
    assert s["max"]["indice"][0] == 0


def test_hoje_compara_com_o_fechamento_anterior():
    acao, ind = _df([100.0] * 30), _df([1000.0] * 30)
    hoje = lambda v: _df(v, fim="2026-12-22 11:00", freq="5min")
    s = indice_nas_series(series_do_grafico(acao, {"hoje": hoje([101, 102, 103])}), acao, ind, {"hoje": hoje([1010, 1020, 1030])})
    assert s["hoje"]["indice"] == [1.0, 2.0, 3.0]
    assert s["1a"]["indice"][-1] == 3.0              # o último dia usa o índice de agora


def test_sem_indice_a_linha_some():
    acao = _df(_dias(300, 50, 0.1))
    antes = series_do_grafico(acao, {})
    assert indice_nas_series(antes, acao, None, {}) == antes
    velho = _df(_dias(300, 1000, 1), fim="2026-06-30")
    assert indice_nas_series(antes, acao, velho, {})["max"]["indice"][-1] is None      # índice velho nunca chega ao fim: a tela não desenha
    novo = _df(_dias(20, 1000, 1))                    # índice começa depois do período: não desenha pela metade
    assert "indice" not in indice_nas_series(antes, acao, novo, {})["1a"]


def test_indice_fica_no_bloco_proprio_e_so_no_quantitativo():
    js = js_da_tela("detalhe")
    assert "const mostra = modo === 'simons' && (!!abaExtra || (!!idx && tem(idx[n - 1])));" in js
    assert "['gbox', 'gvela', 'gvar', 'glegenda'].forEach(id => { $(id).hidden = mostra; });" in js   # sem índice, o de preço continua


def test_sem_aba_de_10_dias_e_abre_nas_minimas():
    """Pedido do usuário (24/12/2026)."""
    js = js_da_tela("detalhe")
    assert "10D" not in js and "10d" not in series_do_grafico(_df(_dias(300, 50, 0.1)), {})
    assert "trocar(d.minimas && series['1a'] ? 'min' : series['1m'] ? '1m' : escala)" in js


def test_pregao_encerrado_usa_o_fechamento_oficial_dos_dois():
    """Bug de 23/12/2026: o card dizia -0,37% e o comparativo -0,45% (último preço de 5 min, sem o leilão)."""
    acao, ind = _df([100.0] * 29 + [104.0]), _df([1000.0] * 29 + [1050.0])
    cinco = lambda v: {k: _df(v, fim="2026-12-22 15:55", freq="5min") for k in ("hoje", "1s", "1m")}
    ser = series_do_grafico(acao, cinco([101, 102, 103]))
    assert all(ser[k]["c"][-1] == 104 and ser[k]["h"][-1] == 104 for k in ("hoje", "1s", "1m"))
    s = indice_nas_series(ser, acao, ind, cinco([1010, 1020, 1030]), lambda dia: True)
    assert s["hoje"]["indice"][-1] == 5.0 and s["1a"]["indice"][-1] == 5.0
    aberto = indice_nas_series(ser, acao, ind, cinco([1010, 1020, 1030]), lambda dia: False)
    assert aberto["1a"]["indice"][-1] == 3.0            # pregão aberto: o de 5 min é o mais novo


def _com_provento(n, dia, valor, preco=100.0):
    """Preço parado; no dia ex cai o valor do provento. Ajustado do Yahoo: tudo antes do dia ex é multiplicado."""
    d = _df([preco] * dia + [preco - valor] * (n - dia), tz="America/Sao_Paulo")
    d["Adj Close"] = d["Close"]
    d.iloc[:dia, d.columns.get_loc("Adj Close")] *= (preco - valor) / preco
    return d


def test_contra_o_ibovespa_a_acao_entra_com_dividendos():
    """Pedido do usuário (26/12/2026, PETR4 5A): o Ibovespa inclui dividendos; a ação só preço parecia perder dele."""
    acao, ind = _com_provento(1600, 1500, 10), _df([1000.0] * 1600, tz="America/Sao_Paulo")
    ser = series_do_grafico(acao, {})
    s = indice_nas_series(ser, acao, ind, {}, proventos=True)
    for k in ("1a", "5a", "max"):
        assert ser[k]["c"][-1] / (ser[k]["base"] or ser[k]["c"][0]) == pytest.approx(0.9)
        assert s[k]["acao"][-1] == pytest.approx(0, abs=1e-6) and len(s[k]["acao"]) == len(s[k]["c"])
        assert s[k]["c"] == ser[k]["c"]                     # o preço gravado não muda
    assert all("acao" not in v for v in indice_nas_series(ser, acao, ind, {}).values() if v)      # S&P 500 e Nasdaq: só preço


def test_cinco_anos_com_dividendos_e_igual_ao_retorno_do_app():
    from calculos import retorno_periodo
    acao = _com_provento(1600, 900, 7)
    acao["Close"] += pd.Series(_dias(1600, 0, 0.02), acao.index)
    acao["Adj Close"] = acao["Close"] * ([0.93] * 900 + [1.0] * 700)
    s = indice_nas_series(series_do_grafico(acao, {}), acao, _df([1000.0] * 1600, tz="America/Sao_Paulo"), {}, proventos=True)
    assert s["5a"]["acao"][-1] == pytest.approx(retorno_periodo(acao["Adj Close"], 5), abs=0.01)
    assert s["1a"]["acao"][-1] == pytest.approx(retorno_periodo(acao["Adj Close"], 1), abs=0.01)


def test_dia_ex_soma_o_provento_no_periodo_curto():
    acao, ind = _com_provento(30, 29, 5), _df([1000.0] * 30, tz="America/Sao_Paulo")
    hoje = lambda v: _df(v, fim="2026-12-22 11:00", freq="5min", tz="America/Sao_Paulo")
    ser = series_do_grafico(acao, {"hoje": hoje([95, 95, 95])})
    s = indice_nas_series(ser, acao, ind, {"hoje": hoje([1000, 1000, 1000])}, proventos=True)
    assert ser["hoje"]["base"] == 100 and s["hoje"]["acao"] == [0, 0, 0]


def test_sem_ajustado_continua_so_preco_e_a_tela_diz_qual_e():
    acao = _df([100.0] * 300)
    assert "acao" not in indice_nas_series(series_do_grafico(acao, {}), acao, _df([1000.0] * 300), {}, proventos=True)["1a"]
    js = js_da_tela("detalhe")
    assert "s.acao ? 'com dividendos nos dois' : 'só preço'" in js and "const acao = s.acao || " in js


def test_nivel_final_do_indice_vai_junto_para_a_media_das_minimas():
    acao = _df([100.0] * 300)
    s = indice_nas_series(series_do_grafico(acao, {}), acao, _df([1000.0] * 299 + [1100.0]), {})["1a"]
    assert s["indiceFim"] == 1100 and s["indice"][-1] == 10


def test_media_das_minimas_em_todas_as_abas_e_diferenca_nas_abas_de_extremos():
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "mediasNaEscala(s, fimA, fimI, vs," in js and "fora desta escala" in js
    extremos = js.split("function extremosGrafico")[1].split("function quedaDoTopo")[0]
    assert "Diferença" in extremos and "cor(" not in extremos
