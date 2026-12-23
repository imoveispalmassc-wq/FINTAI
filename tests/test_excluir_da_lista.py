"""Botão "Excluir da lista" (23/12/2026)."""
from types import SimpleNamespace

from tests.test_app import _carregar_funcao


def _estado(*tickers):
    st = SimpleNamespace(session_state={"lista": list(tickers)}, query_params={"w": "x"})
    alternar, excluir = _carregar_funcao("alternar_lista"), _carregar_funcao("excluir_da_lista")
    alternar.__globals__.update(st=st, curto=lambda t: t.removesuffix(".SA"))
    excluir.__globals__.update(st=st, alternar_lista=alternar)
    return st, excluir


def test_exclui_so_o_ticker_escolhido_e_marca_o_cookie():
    st, excluir = _estado("PETR4.SA", "MU", "AAPL")
    excluir("MU")
    assert st.session_state == {"lista": ["PETR4.SA", "AAPL"], "_cookie_pendente": "PETR4,AAPL"}
    assert st.query_params == {"w": "PETR4,AAPL"}


def test_toque_repetido_nao_salva_de_novo():
    st, excluir = _estado("PETR4.SA", "MU")
    excluir("MU")
    excluir("MU")
    assert st.session_state["lista"] == ["PETR4.SA"]


def test_excluir_o_ultimo_apaga_a_lista():
    st, excluir = _estado("MU")
    excluir("MU")
    assert st.session_state == {"lista": [], "_cookie_pendente": ""} and st.query_params == {}
