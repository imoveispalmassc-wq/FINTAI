"""Botão "Excluir da lista" (23/12/2026)."""
from types import SimpleNamespace

from calculos import normalizar_ticker
from tests.test_app import _carregar_funcao


def _estado(*tickers):
    st = SimpleNamespace(session_state={"lista": list(tickers)}, query_params={"w": "x"})
    alternar, excluir = _carregar_funcao("alternar_lista"), _carregar_funcao("excluir_da_lista")
    marcar = _carregar_funcao("marcar_lista")
    marcar.__globals__.update(st=st, curto=lambda t: t.removesuffix(".SA"))
    alternar.__globals__.update(st=st, marcar_lista=marcar)
    excluir.__globals__.update(st=st, alternar_lista=alternar)
    return st, excluir


def test_exclui_so_o_ticker_escolhido_e_marca_o_cookie():
    st, excluir = _estado("PETR4.SA", "MU", "AAPL")
    excluir("MU")
    assert st.session_state == {"lista": ["PETR4.SA", "AAPL"], "_cookie_pendente": "PETR4,AAPL", "_abertos": []}
    assert st.query_params == {"w": "PETR4,AAPL"}


def test_toque_repetido_nao_salva_de_novo():
    st, excluir = _estado("PETR4.SA", "MU")
    excluir("MU")
    excluir("MU")
    assert st.session_state["lista"] == ["PETR4.SA"]


def test_excluir_o_ultimo_apaga_a_lista():
    st, excluir = _estado("MU")
    excluir("MU")
    assert st.session_state == {"lista": [], "_cookie_pendente": "", "_abertos": []} and st.query_params == {}


def test_excluir_tambem_fecha_a_aberta_pela_lista():
    st, excluir = _estado("PETR4.SA", "MU")
    st.session_state["_abertos"] = ["PETR4.SA", "MU"]
    excluir("MU")
    assert st.session_state["_abertos"] == ["PETR4.SA"]


def test_codigo_que_mudou_troca_no_mesmo_lugar_da_lista_e_das_abas():
    st, _ = _estado("PETR4.SA", "TRPL4.SA", "MU")
    st.session_state["_abertos"] = ["TRPL4.SA", "MU"]
    trocar, marcar = _carregar_funcao("trocar_na_lista"), _carregar_funcao("marcar_lista")
    marcar.__globals__.update(st=st, curto=lambda t: t.removesuffix(".SA"))
    trocar.__globals__.update(st=st, normalizar_ticker=normalizar_ticker, marcar_lista=marcar)
    trocar("TRPL4.SA", "ISAE4")
    assert st.session_state == {"lista": ["PETR4.SA", "ISAE4.SA", "MU"], "_abertos": ["ISAE4.SA", "MU"],
                                "_cookie_pendente": "PETR4,ISAE4,MU"}
    trocar("MU", "ISAE4")                                             # o novo já estava na lista: não repete
    assert st.session_state["lista"] == ["PETR4.SA", "ISAE4.SA"]


def test_ao_carregar_a_lista_abre_com_a_caixa_vazia():
    f = _carregar_funcao("separar_lista")
    f.__globals__["normalizar_ticker"] = normalizar_ticker
    lista = ["PETR4.SA", "MU"]
    assert f("", lista) == (lista, "")
    assert f("PETR4,MU", lista) == (lista, "")
    assert f("PETR4,MU,TSLA", lista) == (lista, "TSLA")
    assert f("MU", lista) == ([], "MU")             # link de uma ação só
    assert f("AAPL", []) == ([], "AAPL") and f("", []) == ([], "")


def test_ticker_digitado_abre_na_frente_da_lista_sem_entrar_nela():
    f, abertos = _carregar_funcao("ordem_das_abas"), ["PETR4.SA", "ITUB4.SA"]
    assert f(["MU"], abertos) == (["MU", "PETR4.SA", "ITUB4.SA"], "MU") and abertos == ["PETR4.SA", "ITUB4.SA"]
    assert f(["MU", "AAPL"], abertos)[1] == "AAPL"                   # o último digitado é o que abre
    assert f(["ITUB4.SA"], abertos) == (["ITUB4.SA", "PETR4.SA"], "ITUB4.SA")
    assert f([], abertos) == (abertos, None) and f(["MU", "AAPL"], []) == (["MU", "AAPL"], None)
