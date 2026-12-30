"""Depois do fechamento o Yahoo manda a barra do dia sem Close (caso real, MU e AAPL em 22/12/2026)."""
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import tela.dados
import tela.estudo
from calculos import calcular, completar_ultimo_pregao, cotacao_do_grafico, fora_do_pregao_do_grafico
from tela.dados import fora_do_pregao, montar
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


def _fora(preco, pct, quando, campo="pre", dia="2026-12-22", tela=773.915, **extra):
    info = {f"{campo}MarketPrice": preco, f"{campo}MarketChangePercent": pct, "exchangeTimezoneName": NY,
            f"{campo}MarketTime": int(pd.Timestamp(quando, tz=NY).timestamp()), **extra}
    return fora_do_pregao(info, tela, dt.date.fromisoformat(dia))


AFTER = {"postMarketPrice": 781.33, "postMarketChangePercent": 0.958,
         "postMarketTime": int(pd.Timestamp("2026-12-22 19:59", tz=NY).timestamp())}


def test_pre_mercado_ganha_do_after_e_sai_em_horario_de_brasilia():
    r = _fora(789.39, 2.0, "2026-12-23 07:15", **AFTER)
    assert r == {"tipo": "pre", "rotulo": "Pré-mercado", "preco": 789.39, "variacao": 2.0, "hora": "09:15"}


def test_pre_mercado_some_quando_o_pregao_do_dia_abre():
    assert _fora(789.39, 2.0, "2026-12-23 09:29", dia="2026-12-23", tela=790.0) is None


def test_after_de_ontem_nao_fica_ao_lado_do_preco_de_hoje():
    assert _fora(781.33, 0.958, "2026-12-22 19:59", "post", dia="2026-12-23", tela=774.0) is None


def test_variacao_que_nao_bate_com_o_preco_da_tela_nao_aparece():
    assert _fora(789.39, 5.0, "2026-12-23 07:15") is None


def _noite(quando, dia="2026-12-22", tela=773.915, **extra):
    return _fora(770.71, -0.414, quando, "overnight", dia=dia, tela=tela, **extra)


def test_madrugada_mais_recente_que_o_after():
    r = _noite("2026-12-22 23:49", **AFTER)
    assert (r["tipo"], r["preco"], r["variacao"], r["hora"]) == ("madrugada", 770.71, -0.41, "01:49")
    assert _noite("2026-12-23 03:50")["hora"] == "05:50"


def test_pre_mercado_mais_recente_que_a_madrugada():
    pre = {"preMarketPrice": 789.39, "preMarketChangePercent": 2.0,
           "preMarketTime": int(pd.Timestamp("2026-12-23 04:05", tz=NY).timestamp())}
    assert _noite("2026-12-23 03:59", **pre)["tipo"] == "pre"


def test_madrugada_some_com_o_pregao_do_dia():
    assert _noite("2026-12-23 03:59", dia="2026-12-23", tela=774.0) is None


def test_after_da_tela_vem_da_consulta_propria():
    f = _carregar_funcao("com_fora_do_pregao")
    dados = {"preco": 773.915, "data": "22/12/2026", "after": {"preco": 781.33}}
    noite = {"overnightMarketPrice": 770.71, "overnightMarketChangePercent": -0.414, "exchangeTimezoneName": NY,
             "overnightMarketTime": int(pd.Timestamp("2026-12-22 23:49", tz=NY).timestamp())}
    f.__globals__.update(dt=dt, tela=tela, cotacao_fora_do_pregao=lambda t: noite)
    assert f("MU", dados)["after"]["preco"] == 770.71 and dados["after"]["preco"] == 781.33
    f.__globals__["cotacao_fora_do_pregao"] = lambda t: {}["quoteResponse"]      # Yahoo falhou: fica o do pacote
    assert f("MU", dados) is dados and f("PETR4.SA", dados) is dados


def test_b3_sem_campo_nao_mostra_nada():
    assert fora_do_pregao({"regularMarketPrice": 40.8}, 40.8, dt.date(2026, 12, 22)) is None


def test_coluna_do_comparativo():
    f = _carregar_funcao("_fora_do_pregao_comparativo")
    assert f({"after": {"tipo": "pre", "preco": 1789.39, "variacao": 2.0}}) == "Pré 1.789,39 (+2,00%)"
    assert f({"after": {"tipo": "after", "preco": 341.01, "variacao": -0.16}}) == "After 341,01 (-0,16%)"
    assert f({"after": None}) is None


def test_comparativo_ordena_pela_variacao_e_mostra_o_texto():
    f = _carregar_funcao("_tabela_comparativo")
    f.__globals__.update(pd=pd, tela=tela)
    linha = lambda t, texto, v: {"Ticker": t, "Preço": 1.0, "Fora do pregão": texto, "_variacao_fora": v}
    tab = f([linha("ASML", "After 1.362,50 (-0,18%)", -0.18), linha("SPCX", "After 155,03 (+0,07%)", 0.07),
             linha("SNDK", "After 86,07 (-1,43%)", -1.43), linha("XYZ", "After 9,00 (+0,07%)", 0.07),
             linha("PETR4.SA", None, None), {"Ticker": "RUIM", "_erro": "x"}])
    assert "_variacao_fora" not in tab.data and "_erro" not in tab.data
    assert list(tab.data["Fora do pregão"].sort_values().index[:2]) == ["SNDK", "ASML"]
    html = tab.to_html()
    for texto in ("After 1.362,50 (-0,18%)", "After 155,03 (+0,07%)", "After 9,00 (+0,07%)"):
        assert html.count(texto) == 1      # mesma variação em duas ações: cada uma com o seu texto
    assert "Fora do pregão" not in f([linha("PETR4.SA", None, None), linha("VALE3.SA", None, None)]).data
    assert "Fora do pregão" not in f([{"Ticker": "RUIM", "_erro": "x"}]).data


def test_comparativo_crescimento_ao_ano_e_o_mesmo_do_modo_crescimento():
    f = _carregar_funcao("_crescimento_comparativo")
    assert f({"lynch": {"pegRealizado": {"crescimento": -3.2}}}) == -3.2      # negativo real aparece
    assert f({"lynch": {"pegRealizado": {"crescimento": None}}}) is None and f({"lynch": None}) is None and f({}) is None
    tab = _carregar_funcao("_tabela_comparativo")
    tab.__globals__.update(pd=pd, tela=tela)
    linha = lambda t, g: {"Ticker": t, "P/L": 10.0, "Lucro a.a. %": g}
    assert "Lucro a.a. %" in tab([linha("NVDA", 50.0), linha("PETR4.SA", None)]).data
    assert "Lucro a.a. %" not in tab([linha("VALE3.SA", None), linha("PETR4.SA", None)]).data


def test_comparativo_numero_de_acoes_e_o_mesmo_dos_indicadores():
    f, q = _carregar_funcao("_acoes_comparativo"), _carregar_funcao("_quantidade")
    assert f({"acoes": 100, "dadosFixos": {"status": "ok", "acoesTotal": 200}}) == 100
    assert f({"acoes": None, "dadosFixos": {"status": "ok", "acoesTotal": 200}}) == 200
    assert f({"acoes": None, "dadosFixos": {"status": "nao_encontrado"}}) is None and f({}) is None
    assert [q(v) for v in (1.2e12, 5.57e9, 148.5e6, 950000)] == ["1,20 tri", "5,57 bi", "148,50 mi", "950.000"]
    tab = _carregar_funcao("_tabela_comparativo")
    tab.__globals__.update(pd=pd, tela=tela, _quantidade=q)
    t = tab([{"Ticker": "MU", "Nº de ações": 1.12e9}, {"Ticker": "X", "Nº de ações": None}])
    assert t.data["Nº de ações"].iloc[0] == 1.12e9 and "1,12 bi" in t.to_html()      # número por baixo: ordena certo
    assert "Nº de ações" not in tab([{"Ticker": "X", "Nº de ações": None}]).data


def test_comparativo_com_virgula_e_prejuizo_no_lugar_do_pl_vazio():
    tab = _carregar_funcao("_tabela_comparativo")
    tab.__globals__.update(pd=pd, tela=tela)
    linha = lambda t, preco, pl, prejuizo: {"Ticker": t, "Preço": preco, "P/L": pl, "_prejuizo": prejuizo}
    t = tab([linha("MGLU3.SA", 8.96, None, True), linha("LLY", 1362.5, 41.5, False), linha("HAPV3.SA", 9.0, None, False), {"Ticker": "RUIM", "_erro": "x"}])
    html = t.to_html()
    assert "1.362,50" in html and "8,96" in html and "41,50" in html and html.count("prejuízo") == 1     # sem o dado continua "—"
    assert list(t.data["P/L"].sort_values().index[:2]) == ["LLY", "MGLU3.SA"] and "_prejuizo" not in t.data
    assert "prejuízo" not in tab([linha("LLY", 1.0, 2.0, False)]).to_html()


def test_comparativo_zona_e_a_do_conservador_ou_a_de_52_semanas():
    f = _carregar_funcao("_zona_comparativo")
    semanas = {"zona": "Faixa inferior"}
    assert f({"conservadorFaixa": {"decisao": {"zona": "Zona neutra"}}, "decisao": semanas}) == "Zona neutra"   # CYRE3
    assert f({"conservadorFaixa": None, "decisao": semanas}) == "Faixa inferior"


def test_toque_no_ticker_do_comparativo():
    f = _carregar_funcao("_ticker_tocado")
    tickers = ["NVDA", "PETR4.SA"]
    assert f({"cells": [(1, "Ticker")]}, tickers) == "PETR4.SA"
    assert f({"cells": [(1, "Preço")]}, tickers) is None      # só a coluna Ticker abre a ação
    assert f({"cells": []}, tickers) is None and f({"cells": [(7, "Ticker")]}, tickers) is None


def test_comparativo_nao_volta_para_o_pregao_anterior():
    f = _carregar_funcao("_preco_comparativo")
    f.__globals__["dt"] = dt
    p = {"preco": 773.915, "data": "22/12/2026"}
    assert f(p, {"preco": 800.0, "data": dt.date(2026, 12, 21), "erro": False}) == 773.915
    assert f(p, {"preco": 775.0, "data": dt.date(2026, 12, 22), "erro": False}) == 775.0
    assert f(p, {"preco": None, "data": None, "erro": True}) == 773.915


SP = "America/Sao_Paulo"


def _b3(ultimo_dia, zerada):
    """Histórico da PETR4 até `ultimo_dia`; `zerada` = barra de 22/12 com 0 e sem Close."""
    idx = pd.bdate_range("2025-06-02", ultimo_dia, tz=SP)
    c = pd.Series(np.linspace(30, 41.57, len(idx)), idx)
    h = pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Adj Close": c,
                      "Volume": 1000, "Dividends": 0.0, "Stock Splits": 0.0})
    if zerada:
        z = pd.DataFrame([[0, 0, 0, np.nan, np.nan, 0, 1.187328, 0]], columns=h.columns,
                         index=pd.DatetimeIndex(["2026-12-22"]).tz_localize(SP))
        h = pd.concat([h, z])
    return h


def _cotacao(preco=40.8, quando="2026-12-22 18:05", anterior=41.57):
    return {"regularMarketPrice": preco, "regularMarketTime": int(pd.Timestamp(quando, tz=SP).timestamp()),
            "regularMarketPreviousClose": anterior, "exchangeTimezoneName": SP}


def _grafico(dia="2026-12-22"):
    return pd.DataFrame({"Open": [40.75, 40.7], "High": [41.11, 40.8], "Low": [40.51, 40.6], "Close": [40.7, 40.64],
                         "Volume": [10, 20]}, index=pd.DatetimeIndex([f"{dia} 10:00", f"{dia} 16:55"], tz=SP))


@pytest.mark.parametrize("zerada", [True, False])
def test_b3_dia_zerado_ou_faltando_usa_o_fechamento_do_dia(zerada):
    h = _b3("2026-12-21", zerada)
    antes = h.copy()
    r = completar_ultimo_pregao(h, _cotacao(), _grafico())
    b = r.iloc[-1]
    assert (b["Open"], b["High"], b["Low"], b["Close"], b["Volume"]) == (40.75, 41.11, 40.51, 40.8, 30)
    assert b["Dividends"] == (1.187328 if zerada else 0)
    c = calcular(r, None)
    assert c.preco_atual == 40.8 and c.data_ultimo.date() == dt.date(2026, 12, 22)
    assert c.variacao_dia == pytest.approx(-1.85, abs=0.01)
    pd.testing.assert_frame_equal(h, antes)


def test_b3_leilao_final_fora_da_faixa_dos_5_minutos_entra_na_maxima():
    b = completar_ultimo_pregao(_b3("2026-12-21", False), _cotacao(41.3), _grafico()).iloc[-1]
    assert b["High"] == b["Close"] == 41.3


@pytest.mark.parametrize("info,intra", [
    ({}, _grafico()),                                             # os 5 min sozinhos não têm o leilão final
    (_cotacao(), None),                                           # cotação sozinha não traz mínima e máxima
    (_cotacao(), _grafico("2026-12-21")),                         # dias diferentes
    (_cotacao(60.0), _grafico()),                                 # preços que não batem
])
def test_b3_sem_as_duas_provas_fica_o_pregao_anterior(info, intra):
    for zerada in (True, False):
        r = completar_ultimo_pregao(_b3("2026-12-21", zerada), info, intra)
        assert r["Close"].dropna().iloc[-1] == pytest.approx(41.57)


def test_b3_buraco_de_varios_pregoes_nao_recebe_o_dia_de_hoje():
    h = _b3("2026-12-17", False)                                  # caso real BOVA11: faltam 18 e 21
    assert len(completar_ultimo_pregao(h, _cotacao(anterior=45.0), _grafico())) == len(h)
    # feriado no meio: o fechamento anterior informado pelo Yahoo é o do último dia salvo
    assert len(completar_ultimo_pregao(h, _cotacao(anterior=41.57), _grafico())) == len(h) + 1


def _meta():
    return {"regularMarketPrice": 134.93, "regularMarketTime": pd.Timestamp("2026-12-22 16:00", tz=NY), "currency": "USD",
            "exchangeTimezoneName": NY}


def _barras(quando):
    fim = pd.Timestamp(quando, tz=NY)
    return pd.DataFrame({"Close": [135.1, 135.35, np.nan]}, index=[fim - pd.Timedelta("5min"), fim, fim + pd.Timedelta("5min")])


def test_yahoo_recusou_a_ficha_o_preco_oficial_vem_do_grafico():
    info = cotacao_do_grafico(_meta())
    assert info["regularMarketPrice"] == 134.93 and info["currency"] == "USD"
    assert pd.Timestamp(info["regularMarketTime"], unit="s", tz="UTC") == pd.Timestamp("2026-12-22 21:00", tz="UTC")
    assert cotacao_do_grafico(None) == {}


def test_yahoo_recusou_a_cotacao_o_pre_vem_do_grafico():
    q = fora_do_pregao_do_grafico(_barras("2026-12-23 07:13"), _meta())
    r = fora_do_pregao(q, 134.93, dt.date(2026, 12, 22))
    assert (r["tipo"], r["preco"], r["variacao"], r["hora"]) == ("pre", 135.35, 0.31, "09:13")
    assert fora_do_pregao(fora_do_pregao_do_grafico(_barras("2026-12-22 19:55"), _meta()), 134.93, dt.date(2026, 12, 22))["tipo"] == "after"
    assert fora_do_pregao_do_grafico(_barras("2026-12-23 12:00"), _meta()) == {} == fora_do_pregao_do_grafico(None, {})


def test_titulo_do_ticker_ordena_pelo_estudo():
    """27/12/2026, pedido do usuário: mais etapas aprovadas primeiro; no empate, ressalva, alerta, sem dado e (28/12/2026) receita que mais cresceu."""
    from tela.estudo import dados_de_ordem
    def linha(ticker, passa, receita=10.0, ressalva=False, alerta=None, falta="preço cair 5,0%"):
        a = {"passa": passa, "ressalva": ressalva, "alerta": alerta, "falta": falta}
        return {"Ticker": ticker, "Preço": 100.0, "_ordem": dados_de_ordem({"preco": 100.0, "lynch": {"receitaTrimestre": receita}}, a)}
    linhas = [{"Ticker": "ERRO", "_erro": "x"}, linha("SEMDADO", 0, falta="sem dado"), linha("MENOS", 1, 6.0), linha("ALERTA", 1, alerta="Fundamentos em alerta"),
              linha("MAIS", 1, 90.0), linha("RESSALVA", 1, 99.0, ressalva=True), linha("TRES", 3), linha("ZERO", 0, 300.0)]
    montar = _carregar_funcao("_tabela_comparativo")
    montar.__globals__.update(pd=pd, tela=tela)
    tabela = montar(linhas)
    assert list(tabela.data.sort_values("Ticker").index) == ["TRES", "MAIS", "MENOS", "ALERTA", "RESSALVA", "ZERO", "SEMDADO", "ERRO"]
    assert "_ordem" not in tabela.data and "MAIS</td>" in tabela.to_html()       # mostra o ticker, nunca a posição
    raiz = Path(__file__).parent.parent / "tela"       # uma ordem só: os dois arquivos procuram este título e esta largura
    app = (raiz.parent / "app.py").read_text(encoding="utf-8")
    assert '"Ticker ↕"' in app and 'width=LARGURA_COLUNA["Ticker"] if' in app
    assert "LARGURA_TICKER = 83" in (raiz / "abrir_aba.js").read_text(encoding="utf-8")


def test_sem_after_fica_no_fim_nas_duas_direcoes():
    """27/12/2026, pedido do usuário: vazio, a tabela trataria a ação sem after como 0% e ela cairia no meio ou no topo."""
    montar = _carregar_funcao("_tabela_comparativo")
    montar.__globals__.update(pd=pd, tela=tela)
    linhas = [{"Ticker": "BBAS3.SA", "Preço": 1.0, "Fora do pregão": None, "_variacao_fora": None},
              {"Ticker": "MU", "Preço": 1.0, "Fora do pregão": "After 2,00 (-0,37%)", "_variacao_fora": -0.37},
              {"Ticker": "UPST", "Preço": 1.0, "Fora do pregão": "After 3,00 (+1,20%)", "_variacao_fora": 1.2}]
    sobe, desce = montar(linhas, float("inf")), montar(linhas, float("-inf"))
    assert list(sobe.data["Fora do pregão"].sort_values().index) == ["MU", "UPST", "BBAS3.SA"]
    assert list(desce.data["Fora do pregão"].sort_values(ascending=False).index) == ["UPST", "MU", "BBAS3.SA"]
    assert "inf" not in sobe.to_html() and "—</td>" in desce.to_html()       # mostra o traço, nunca o valor interno


def test_comparativo_mostra_quantas_etapas_do_estudo_a_acao_passou():
    """28/12/2026, pedido do usuário (print da Lista Brasil): a contagem só aparecia dentro do Estudo."""
    linhas = [{"Ticker": "SNDK", "Etapas": 3, "Preço": 1.0}, {"Ticker": "MU", "Etapas": 0, "Preço": 1.0}, {"Ticker": "RUIM", "_erro": "x"}]
    montar = _carregar_funcao("_tabela_comparativo")
    montar.__globals__.update(pd=pd, tela=tela)
    tab = montar(linhas)
    assert list(tab.data.columns)[:3] == ["Ticker", "Etapas", "Preço"]
    pagina = tab.to_html()
    assert "3 de 3" in pagina and "0 de 3" in pagina and "nan de 3" not in pagina and pagina.count("#34d399") == 1
    fonte = open("app.py", encoding="utf-8").read()
    assert '"Etapas": estudo["passa"]' in fonte          # o mesmo número do título do Estudo
