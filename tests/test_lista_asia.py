"""Lista da Ásia (29/12/2026, pedido do usuário): índices e ações de lá, só para acompanhar."""
import datetime as dt

import pandas as pd

import tela.estudo
import utils.lista_asia
from tests.test_app import _carregar_funcao
from utils import guardados, lista_asia


def test_faixa_da_asia_so_na_lista_da_asia():
    f = _carregar_funcao("_do_mercado")
    f.__globals__.update(utils=utils)
    assert [n for _, n in f(list(lista_asia.ACOES))] == ["Japão", "Coreia", "Taiwan", "China", "Hong Kong"]
    assert [n for _, n in f(["2330.TW", "PETR4.SA"])] == ["Ibovespa", "Dólar"]          # na lista da pessoa, uma da Ásia não traz os índices dos EUA


def test_preco_na_moeda_da_bolsa():
    assert lista_asia.preco("000660.KS", 1157000.0) == "₩ 1.157.000" and lista_asia.preco("0700.HK", 348.2) == "HK$ 348,20"
    assert lista_asia.nome("2330.TW") == "TSMC" and lista_asia.nome("PETR4.SA") == "PETR4" and not lista_asia.so_asia([])


def test_tabela_sem_pl_nem_dividendo():
    linha = lambda t, v: {"Ticker": t, "Etapas": 0, "Preço": 2140.0, "No dia": v, "Zona": "Zona neutra", "P/L": 21.9, "DY %": 1.2, "Ret. 1a %": 41.6}      # noqa: E731
    f = _carregar_funcao("_tabela_comparativo")
    f.__globals__.update(pd=pd, tela=tela, curto=_carregar_funcao("curto"), _quantidade=_carregar_funcao("_quantidade"))
    tab = f([linha("005930.KS", 1.3), linha("2330.TW", 0.9)])
    assert list(tab.data.columns) == ["Ticker", "País", "Preço", "No dia", "Zona", "Ret. 1a %"]
    assert tab.data["Ticker"].to_dict() == {"005930.KS": 2, "2330.TW": 1}          # tocar no título volta à ordem da lista
    html = tab.to_html()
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
