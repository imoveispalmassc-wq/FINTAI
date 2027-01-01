"""Índice do país e dólar acima da lista, com a mesma atualização dos preços (29/12/2026, pedido do usuário)."""
import pandas as pd

import tela.mercado
from tela import mercado
from tests.test_app import _carregar_funcao


def _funcoes():
    f = {n: _carregar_funcao(n) for n in ("_do_mercado", "_futuro", "_faixa_do_mercado")}
    for funcao in f.values():
        funcao.__globals__.update(f, tela=tela)
    return f


def _cot(preco, antes):
    return {"preco": preco, "bruta": {"regularMarketPreviousClose": antes}}


def test_cada_lista_com_os_indices_dela():
    nomes = lambda t: [n for _, n in _funcoes()["_do_mercado"](t)]      # noqa: E731
    assert nomes(["MU", "HPE"]) == ["S&P 500", "Nasdaq", "VIX", "Brent", "Dólar"] and nomes(["PETR4.SA"]) == ["Ibovespa", "Brent", "Dólar"]
    assert nomes(["MU", "PETR4.SA"]) == ["Ibovespa", "S&P 500", "Nasdaq", "VIX", "Brent", "Dólar"] and nomes([]) == []


def test_valor_e_variacao():
    ibov, dolar = _funcoes()["_faixa_do_mercado"](["PETR4.SA"], {"^BVSP": _cot(166830.0, 167000.0), "BRL=X": _cot(5.65, 5.60)})
    assert (ibov["nome"], ibov["moeda"], ibov["casas"], round(ibov["dia"], 2)) == ("Ibovespa", "", 0, -0.10)
    assert (dolar["nome"], dolar["moeda"], dolar["casas"], round(dolar["dia"], 2)) == ("Dólar", "R$ ", 2, 0.89)


def test_brent_em_dolar_na_troca_de_contrato():
    """31/12/2026: o histórico diário do Yahoo trazia 87,03 na véspera (contrato que venceu); o contrato de agora tinha fechado em 84,32."""
    brent = _funcoes()["_faixa_do_mercado"](["PETR4.SA"], {"BZ=F": {"preco": 90.26, "bruta": {"regularMarketPrice": 90.26, "regularMarketChange": 5.94}}})[0]
    assert (brent["nome"], brent["moeda"], brent["casas"], brent["casasNaTela"], round(brent["dia"], 2)) == ("Brent", "US$ ", 2, 2, 7.04)
    assert "barril" in brent["titulo"] and "contrato futuro" in brent["nota"]
    assert "Brent" not in [n for _, n in _funcoes()["_do_mercado"](["2330.TW"])]


def test_brent_mostra_o_dia_todo_em_brasilia():
    ny = _hora("2026-12-30 18:00", 23, "60min", "America/New_York")      # 20:00 daqui até as 18:00 do dia seguinte
    s = mercado.series(None, {"hoje": ny, "1s": ny}, 90.26, 84.32, "America/Sao_Paulo", dia_todo=True)
    hora = lambda p, i: pd.Timestamp(s[p]["t"][i], unit="ms")      # noqa: E731
    assert hora("hoje", 0) == pd.Timestamp("2026-12-31 00:00") and hora("hoje", -1) == pd.Timestamp("2026-12-31 18:00")
    assert len(s["1s"]["t"]) == 23


def test_fechamento_anterior_atrasado_do_yahoo_nao_muda_a_variacao():
    """31/12/2026: com a bolsa de Taiwan fechada, o Yahoo mandou o fechamento de 29/12 como "anterior" e a faixa mostrava alta num dia de queda."""
    bruta = {"regularMarketPrice": 38835.27, "regularMarketChange": -240.64, "regularMarketPreviousClose": 38774.44}
    taiwan = next(c for c in _funcoes()["_faixa_do_mercado"](["2330.TW"], {"^TWII": {"preco": 38835.27, "bruta": bruta}}) if c["simbolo"] == "^TWII")
    assert round(taiwan["dia"], 2) == -0.62 and round(taiwan["anterior"], 2) == 39075.91
    assert mercado.fechamento_anterior({"regularMarketPrice": 10.0, "regularMarketChange": 0.0, "regularMarketPreviousClose": 9.0}) == 10.0
    assert mercado.fechamento_anterior({"regularMarketPreviousClose": 9.0}) == 9.0 and mercado.fechamento_anterior(None) is None


def test_vix_com_duas_casas_e_sem_cor_de_alta_ou_queda():
    vix, dolar = _funcoes()["_faixa_do_mercado"](["MU"], {"^VIX": _cot(15.66, 15.43), "BRL=X": _cot(5.65, 5.60)})
    assert (vix["nome"], vix["casas"], vix["casasNaTela"], vix["medo"], round(vix["dia"], 2)) == ("VIX", 2, 2, True, 1.49) and not dolar["medo"]


def test_sem_cotacao_a_celula_some():
    f = _funcoes()["_faixa_do_mercado"]
    assert f(["PETR4.SA"], {}) == [] and [c["dia"] for c in f(["PETR4.SA"], {"BRL=X": _cot(5.6, None)})] == [None]


def test_mesma_consulta_dos_precos():
    fonte = open("app.py", encoding="utf-8").read()
    assert "*(s for s, _ in _do_mercado(tickers))" in fonte.split("def get_cotacoes(")[1][:500]


def _dia(anos, fuso="America/Sao_Paulo"):
    i = pd.bdate_range(end="2026-12-29", start=pd.Timestamp("2026-12-29") - pd.DateOffset(years=anos), tz=fuso)
    return pd.DataFrame({"Close": [100.0 + n for n in range(len(i))]}, index=i)


def _hora(inicio, n, passo, fuso):
    return pd.DataFrame({"Close": [5.0 + k / 100 for k in range(n)]}, index=pd.date_range(inicio, periods=n, freq=passo, tz=fuso))


def test_todos_os_periodos_terminam_no_preco_da_faixa():
    intra = {"hoje": _hora("2026-12-29 10:00", 5, "5min", "America/Sao_Paulo"), "1s": _hora("2026-12-22 10:00", 50, "3h", "America/Sao_Paulo"),
             "1m": _hora("2026-11-30 10:00", 90, "7h", "America/Sao_Paulo")}
    s = mercado.series(_dia(12), intra, 7.0, 6.9)
    assert list(s) == ["hoje", "1s", "1m", "1a", "5a", "max"]
    assert all(v["c"][-1] == 7.0 and len(v["t"]) == len(v["c"]) and v["t"] == sorted(v["t"]) for v in s.values())
    assert round(s["hoje"]["variacao"], 4) == round((7.0 / 6.9 - 1) * 100, 4) and s["hoje"]["desde"] == "no dia"      # a mesma da faixa
    assert s["1a"]["desde"] == "desde 29/12/2025" and s["5a"]["desde"] == "desde 29/12/2021"
    assert len(s["5a"]["c"]) < 270 and len(s["max"]["c"]) < 150


def test_periodo_sem_dado_ou_sem_historico_nao_entra():
    assert list(mercado.series(_dia(3), {}, 7.0, 6.9)) == ["1a", "max"]
    assert mercado.series(None, {"hoje": None}, 7.0, None) == {}


def test_dolar_abre_as_9_no_horario_de_brasilia():
    """29/12/2026, pedido do usuário. O Yahoo data o dólar em Londres (3 horas à frente) e traz as 24 horas."""
    hora = lambda s, i: pd.Timestamp(s["t"][i], unit="ms")      # noqa: E731
    londres = _hora("2026-12-29 01:00", 16, "60min", "Europe/London")
    s = mercado.series(None, {"hoje": londres, "1s": _hora("2026-12-22 01:00", 160, "60min", "Europe/London")}, 5.68, 5.67, "America/Sao_Paulo")
    assert hora(s["hoje"], 0) == pd.Timestamp("2026-12-29 09:00") and hora(s["hoje"], -1) == pd.Timestamp("2026-12-29 13:00")
    assert {hora(s["1s"], i).hour for i in range(len(s["1s"]["t"]) - 1)} == set(range(9, 18))
    cedo = mercado.series(None, {"hoje": londres.iloc[:8]}, 5.68, 5.67, "America/Sao_Paulo")["hoje"]      # 5:00 daqui: a madrugada
    assert hora(cedo, 0) == pd.Timestamp("2026-12-29 00:00")


def test_minima_e_maxima_do_periodo_longo_sao_as_do_dia():
    """29/12/2026: com um ponto por mês, a máxima do Ibovespa em "Máx." saía menor que a de 1 ano."""
    d = _dia(12)
    d.iloc[1000], d.iloc[-300] = 1.0, 9999.0
    s = mercado.series(d, {}, 7.0, 6.9)
    assert min(s["max"]["c"]) == 1.0 and max(s["max"]["c"]) == max(s["5a"]["c"]) == 9999.0


def test_suporte_e_resistencia_sao_onde_o_preco_mais_parou():
    """29/12/2026, pedido do usuário: marcar os pontos onde o preço mais parou."""
    n = mercado.niveis([50, 80, 20, 60, 21, 80, 40, 79, 20.5, 50])
    assert n["suporte"] == {"preco": 20.5, "toques": 3} and n["resistencia"]["toques"] == 3 and round(n["resistencia"]["preco"], 1) == 79.7


def test_nivel_de_uma_parada_so_ou_do_lado_errado_nao_aparece():
    assert mercado.niveis([50, 80, 20, 60]) == {} and mercado.niveis([5, 5, 5]) == {} and mercado.niveis([1, 2, 3, 4]) == {}
    assert "suporte" not in mercado.niveis([50, 80, 20, 60, 21, 80, 40, 79, 20.5, 50, 10])      # rompeu para baixo: não segura mais


def _ny(texto):
    return pd.Timestamp(texto, tz="America/New_York")


def test_futuro_so_com_a_bolsa_fechada():
    hora = _ny("2026-12-28 16:40").tz_convert("UTC")
    assert mercado.fechou_as({"marketState": "REGULAR"}, hora) is None and mercado.fechou_as({}, hora) is None and mercado.fechou_as({"marketState": "POST"}, None) is None
    assert mercado.fechou_as({"marketState": "PREPRE"}, hora) == _ny("2026-12-28 16:00")
    assert mercado.fechou_as({"marketState": "POST"}, _ny("2026-12-24 13:20")) == _ny("2026-12-24 13:00")      # meio pregão


def test_futuro_conta_desde_o_fechamento_da_bolsa():
    """29/12/2026, pedido do usuário: "como um after"."""
    barras = pd.DataFrame({"Close": [90.0, 100.0, 104.0]}, index=pd.DatetimeIndex([_ny("2026-12-28 15:50"), _ny("2026-12-28 15:55"), _ny("2026-12-28 16:00")]))
    assert mercado.futuro_no_fechamento(barras, _ny("2026-12-28 16:00")) == 100.0
    assert mercado.futuro_no_fechamento(barras, _ny("2026-12-29 16:00")) is None and mercado.futuro_no_fechamento(None, _ny("2026-12-28 16:00")) is None
    f = _funcoes()["_faixa_do_mercado"]
    f.__globals__["_futuro"].__globals__["_futuro_no_fechamento"] = lambda s, fechou: {"ES=F": 100.0}[s]
    indice = {"preco": 7400.0, "hora": _ny("2026-12-28 16:40"), "bruta": {"regularMarketPreviousClose": 7390.0, "marketState": "POST"}}
    cot = {"^GSPC": indice, "ES=F": {"preco": 100.5, "hora": _ny("2026-12-28 19:00")}, "^IXIC": indice, "NQ=F": {"preco": 200.0, "hora": _ny("2026-12-28 19:00")}}
    sp, nasdaq = f(["MU"], cot)
    assert round(sp["futuro"]["dia"], 2) == 0.5 and nasdaq["futuro"] is None          # sem o preço no fechamento, a linha some
    assert f(["MU"], {**cot, "^GSPC": {**indice, "bruta": {"marketState": "REGULAR"}}})[0]["futuro"] is None
