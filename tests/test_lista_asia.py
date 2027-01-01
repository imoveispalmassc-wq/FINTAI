"""Lista da Ásia (29/12/2026, pedido do usuário): índices e ações de lá, só para acompanhar."""
import datetime as dt

import pandas as pd

import tela.estudo
import tela.mercado
import utils.lista_asia
from tests.test_app import _carregar_funcao
from utils import guardados, lista_asia


def test_faixa_da_asia_so_na_lista_da_asia():
    f = _carregar_funcao("_do_mercado")
    f.__globals__.update(utils=utils, tela=tela)
    assert [n for _, n in f(list(lista_asia.ACOES))] == ["Japão", "Coreia", "Taiwan", "China", "Hong Kong"]
    assert [n for _, n in f(["2330.TW", "PETR4.SA"])] == ["Ibovespa", "Brent", "Dólar"]          # na lista da pessoa, uma da Ásia não traz os índices dos EUA


def test_preco_na_moeda_da_bolsa():
    assert lista_asia.preco("000660.KS", 1157000.0) == "₩ 1.157.000" and lista_asia.preco("0700.HK", 348.2) == "HK$ 348,20"
    assert lista_asia.nome("2330.TW") == "TSMC" and lista_asia.nome("PETR4.SA") == "PETR4" and not lista_asia.so_asia([])


def test_tabela_sem_pl_nem_dividendo():
    linha = lambda t, v: {"Ticker": t, "Etapas": 0, "Preço": 2140.0, "No dia": v, "Zona": "Zona neutra", "P/L": 21.9, "DY %": 1.2, "Ret. 1a %": 41.6}      # noqa: E731
    f = _carregar_funcao("_tabela_comparativo")
    f.__globals__.update(pd=pd, tela=tela, curto=_carregar_funcao("curto"), _quantidade=_carregar_funcao("_quantidade"))
    tab = f([{**linha("005930.KS", 1.3), "_bolsa": "🔴 03:30"}, linha("2330.TW", 0.9)])
    assert list(tab.data.columns) == ["Ticker", "País", "Preço", "No dia", "Zona", "Ret. 1a %"]
    assert tab.data["Ticker"].to_dict() == {"005930.KS": 2, "2330.TW": 1}          # tocar no título volta à ordem da lista
    html = tab.to_html()
    assert "🔴 Samsung" in html and "_bolsa" not in tab.data and tab.data.attrs["bolsas"] == {"005930.KS": "🔴 03:30"}
    assert "TSMC" in html and "NT$ 2.140" in html and "₩ 2.140" in html


def test_pregao_da_asia_no_relogio_de_la():
    noite = dt.datetime(2026, 12, 29, 1, 0, tzinfo=dt.timezone.utc)          # 22:00 de 28/12 em Brasília, 10:00 de 29/12 em Tóquio
    assert guardados.pregao("8035.T", noite) == dt.date(2026, 12, 29) and guardados.pregao("0700.HK", noite) == dt.date(2026, 12, 28)
    assert all(guardados.fuso_da_bolsa(t) for t in lista_asia.ACOES) and guardados.fuso_da_bolsa("SAP.DE") is None
    assert pd.Series(list(lista_asia.ACOES)).is_unique


def test_lista_da_asia_nao_pede_nada_na_fila_publica():
    """29/12/2026: abrir a lista pedia as 11 ações ao robô, que só lê CVM e SEC. A função para antes de consultar a fila."""
    f = _carregar_funcao("aviso_guidance_pendente")
    f.__globals__.update(codigo_dos_dados=lambda t: 1 / 0)
    assert [f(t) for t in lista_asia.ACOES] == [None] * len(lista_asia.ACOES)


def test_busca_pelo_nome_acha_a_da_asia_e_mantem_as_outras():
    from utils import busca_nome
    tsm = [{"symbol": "TSM", "exchange": "NYQ", "quoteType": "EQUITY", "longname": "Taiwan Semiconductor"}]
    assert [o["ticker"] for o in busca_nome.buscar("TSMC", lambda *_: tsm)] == ["TSM", "2330.TW"]
    assert [o["ticker"] for o in busca_nome.buscar("Tokyo Electron", lambda *_: [])] == ["8035.T"]
    assert [o["ticker"] for o in busca_nome.buscar("samsung", lambda *_: 1 / 0)] == ["005930.KS"]          # busca fora do ar
    assert busca_nome.buscar("petrobras", lambda *_: []) == [] and lista_asia.procurar("sk") == []


def test_aba_mostra_o_nome_sem_trocar_o_codigo():
    css = lista_asia.css_das_abas(["PETR4.SA", "2330.TW"])
    assert ":nth-of-type(2) p::after { content:'TSMC'" in css and ":nth-of-type(1)" not in css


def test_indice_do_proprio_pais_nunca_o_dos_eua():
    """Samsung (won) aparecia contra S&P 500 e Nasdaq (dólar), 29/12/2026."""
    from tela.series import indice_da_bolsa
    assert [indice_da_bolsa(t, {})[1] for t in ("005930.KS", "8035.T", "2330.TW", "9988.HK")] == ["Kospi", "Nikkei", "Taiex", "Hang Seng"]
    assert indice_da_bolsa("PETR4.SA", {})[1] == "Ibovespa" and indice_da_bolsa("MU", {"exchange": "NMS"})[1] == "Nasdaq" and indice_da_bolsa("SAP.DE", {}) is None
    assert all(lista_asia.indice(t) for t in lista_asia.ACOES)
    dias, pedidos = pd.date_range("2021-01-01", "2026-12-29"), []
    f = _carregar_funcao("comparadores")
    f.__globals__.update(utils=utils, pd=pd, retorno_periodo=lambda s, anos: 24.1, baixar_indice=lambda s: pedidos.append(s) or (pd.Series(range(1, len(dias) + 1), dias, dtype=float), s[0]))
    comps, padrao, fixa = f("005930.KS", dias[-1], {"currency": "KRW"})
    assert list(comps) == [padrao] == ["asia"] and fixa == {} and set(pedidos) == {("^KS11",)}
    assert comps["asia"]["v"] == [24.1] * 3 and comps["asia"]["moeda"] == "KRW" and "sem dividendos" in comps["asia"]["nome"]


def test_estudo_da_asia_nao_e_reprovacao():
    from tela import estudo_visual
    p = {"ticker": "005930.KS", "preco": 181100.0, "codMoeda": "KRW", "lpa": -5.0}
    a = tela.estudo.avaliar(p)
    assert a["fora"] and tela.estudo.titulo(a) == "Só preço, sem avaliação" and a["criterios"][0]["passa"] is None
    html = estudo_visual.html(a)
    assert "só informam" in html and "Reprovada" not in html
    assert not tela.estudo.avaliar({**p, "ticker": "MU"})["fora"]


def test_dia_fechado_da_asia_completa_o_indice():
    f = _carregar_funcao("fechar_dia_da_asia")
    dias = pd.DatetimeIndex(["2026-12-28", "2026-12-29"], tz="Asia/Seoul")
    h = pd.DataFrame({"Open": [5100.0, 5150.0], "High": [5150.0, 5240.0], "Low": [5090.0, 5140.0], "Close": [5139.1, float("nan")], "Volume": [1.0, 1.0]}, dias)
    cinco = pd.DataFrame({"High": [5240.0], "Low": [5140.0], "Close": [5225.2]}, pd.DatetimeIndex(["2026-12-29 14:55"], tz="Asia/Seoul"))
    tk = type("T", (), {"history": lambda self, **k: cinco, "history_metadata": {"regularMarketPrice": 5238.4, "exchangeTimezoneName": "Asia/Seoul",
                                                                                "regularMarketTime": int(pd.Timestamp("2026-12-29 15:32", tz="Asia/Seoul").timestamp())}})()
    import calculos
    import utils.fechamentos
    f.__globals__.update(utils=utils, dt=dt, calculos=calculos)
    aberto = type("D", (dt.datetime,), {"now": classmethod(lambda c, tz=None: dt.datetime(2026, 12, 29, 3, 0, tzinfo=dt.timezone.utc))})
    fechou = type("D", (dt.datetime,), {"now": classmethod(lambda c, tz=None: dt.datetime(2026, 12, 29, 9, 0, tzinfo=dt.timezone.utc))})
    f.__globals__["dt"] = type("M", (), {"datetime": aberto, "timezone": dt.timezone})
    assert pd.isna(f("^KS11", h, tk)["Close"].iloc[-1])          # meio-dia em Seul: bolsa aberta
    f.__globals__["dt"] = type("M", (), {"datetime": fechou, "timezone": dt.timezone})
    assert f("^KS11", h, tk)["Close"].iloc[-1] == 5238.4 and pd.isna(f("^GSPC", h, tk)["Close"].iloc[-1])


def test_preco_da_asia_igual_na_lista_e_no_estudo():
    from tela import estudo_visual
    from tela.dados import SIMBOLO
    p = {"ticker": "005930.KS", "preco": 181100.0, "varDia": 1.34, "codMoeda": "KRW", "moeda": SIMBOLO["KRW"]}
    assert lista_asia.preco("005930.KS", 181100.0) in estudo_visual.cotacao(p)
    hk = {"ticker": "9988.HK", "preco": 80.9, "varDia": -0.37, "codMoeda": "HKD", "moeda": SIMBOLO["HKD"]}
    assert lista_asia.preco("9988.HK", 80.9) in estudo_visual.cotacao(hk)
    us = {"ticker": "X", "preco": 1234.5, "varDia": 1.0, "codMoeda": "USD", "moeda": "US$"}
    assert "US$ 1.234,50" in estudo_visual.cotacao(us)          # só as moedas da Ásia perdem os centavos
    assert {n[2] for n in lista_asia.ACOES.values()} <= set(SIMBOLO.values())


def test_limites_da_asia_sem_centavos():
    from utils.formato import num_preco
    from utils.signals import decidir_estado_conservador
    assert num_preco(161071.35, "KRW") == num_preco(161071.35, "₩") == "161.071" and num_preco(80.9, "HKD") == "80,90"
    assert num_preco(1234.5, "USD") == "1.234,50" and num_preco(None, "₩") == "—"
    ok, texto = tela.estudo.conservador({"preco": 181100.0, "codMoeda": "KRW", "conservadorFaixa": {"ancora1a": 230101.92, "oportunidadeAte": 161071.35, "caroAcima": 299132.5}})
    assert ok is False and texto.endswith("vai até 161.071")
    assert "₩ 161.071" in str(decidir_estado_conservador(181100.0, 230101.92, 299132.5, simbolo="₩"))


def test_listas_sao_preparadas_de_novo_quando_a_asia_abre():
    f, chaves = _carregar_funcao("adiantar_listas"), []
    fundo = type("F", (), {"ler": lambda self, chave, *a, **k: chaves.append(chave)})()
    import utils.guardados
    f.__globals__.update(utils=utils, VERSAO_GUARDADOS="v", VERSAO_CALCULO="c", _segundo_plano=lambda v: fundo, preparar_listas_fintai=None)

    def chave(hora, minuto):
        agora = dt.datetime(2026, 12, 29, hora, minuto, tzinfo=dt.timezone.utc)
        f.__globals__["dt"] = type("M", (), {"datetime": type("D", (), {"now": staticmethod(lambda tz: agora)}), "timezone": dt.timezone})
        f()
        return chaves[-1]
    fim_da_tarde = chave(21, 0)                                     # 18:00 em Brasília: EUA e Brasil já fechados
    assert chave(23, 59) == fim_da_tarde
    agora = dt.datetime(2026, 12, 30, 0, 1, tzinfo=dt.timezone.utc)          # 21:01 em Brasília: Tóquio e Seul abriram
    f.__globals__["dt"] = type("M", (), {"datetime": type("D", (), {"now": staticmethod(lambda tz: agora)}), "timezone": dt.timezone})
    f()
    assert chaves[-1] != fim_da_tarde and chaves[-1][:4] == fim_da_tarde[:4]


def test_abas_da_asia_so_informam_nunca_nao_atendida():
    p = {"ticker": "005930.KS", "preco": 181100.0, "codMoeda": "KRW", "conservadorFaixa": {"ancora1a": 230101.92, "oportunidadeAte": 161071.35, "caroAcima": 299132.5}}
    e = tela.estudo.etapas(p)
    assert e["graham"]["n"] is None and e["simons"]["n"] is None and "não avalia" in e["graham"]["parou"]          # sem número, a tela escreve "Só informa"
    assert e["lynch"]["n"] == 1 and e["lynch"]["estado"] == "sem" and e["lynch"]["parou"] is None
    us = tela.estudo.etapas({**p, "ticker": "MU", "codMoeda": "USD"})
    assert us["graham"]["n"] == 2 and "parou na etapa 1" in us["graham"]["parou"]
