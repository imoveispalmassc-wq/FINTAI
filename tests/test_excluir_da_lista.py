"""Botão "Organizar lista": excluir (23/12/2026) e mudar a ordem (27/12/2026)."""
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


def test_ao_carregar_nenhuma_lista_abre_sozinha():
    f = _carregar_funcao("texto_ao_abrir")
    f.__globals__.update(normalizar_ticker=normalizar_ticker, LISTA_FINTAI="LISTA-FINTAI")
    lista = ["PETR4.SA", "MU"]
    assert f("", lista) == f("PETR4,MU", lista) == f("LISTA-FINTAI", lista) == f("LISTA-FINTAI", []) == ""
    assert f("PETR4,MU,TSLA", lista) == "TSLA"
    assert f("MU", lista) == "MU" and f("MU", ["MU"]) == "MU"             # link de uma ação só
    assert f("AAPL", []) == "AAPL" and f("", []) == ""


def test_ticker_digitado_abre_na_frente_da_lista_sem_entrar_nela():
    f, abertos = _carregar_funcao("ordem_das_abas"), ["PETR4.SA", "ITUB4.SA"]
    assert f(["MU"], abertos) == (["MU", "PETR4.SA", "ITUB4.SA"], "MU") and abertos == ["PETR4.SA", "ITUB4.SA"]
    assert f(["MU", "AAPL"], abertos)[1] == "AAPL"                   # o último digitado é o que abre
    assert f(["ITUB4.SA"], abertos) == (["ITUB4.SA", "PETR4.SA"], "ITUB4.SA")
    assert f([], abertos) == (abertos, None) and f(["MU", "AAPL"], []) == (["MU", "AAPL"], None)


def test_acao_nao_salva_abre_sozinha_sem_a_lista():
    """27/12/2026 (pedido do usuário): BBAS3 digitada, sem salvar, aparecia no meio da lista no Estudo."""
    f, lista = _carregar_funcao("lista_junto"), ["PETR4.SA", "MU"]
    assert f(["BBAS3.SA"], lista, lista) == [] and f(["BBAS3.SA", "MU"], lista, lista) == []
    assert f(["MU"], lista, lista) == lista and f([], lista, lista) == lista
    assert f(["BBAS3.SA"], lista, lista + ["BBAS3.SA"]) == lista        # salvou: entra junto da lista


def test_salvar_com_a_lista_aberta_poe_a_acao_nela():
    """Sem isto, "Voltar para minha lista" trazia a lista sem a ação recém-salva."""
    st, excluir = _estado("PETR4.SA", "MU")
    st.session_state["_abertos"] = ["PETR4.SA", "MU"]
    alternar = excluir.__globals__["alternar_lista"]
    alternar("BBAS3.SA")
    assert st.session_state["_abertos"] == st.session_state["lista"] == ["PETR4.SA", "MU", "BBAS3.SA"]
    alternar("BBAS3.SA")
    assert st.session_state["_abertos"] == ["PETR4.SA", "MU"]
    st.session_state["_abertos"] = []                     # lista fechada continua fechada
    alternar("AAPL")
    assert st.session_state["_abertos"] == []


def test_mudar_a_ordem_so_troca_a_posicao():
    st, _ = _estado("PETR4.SA", "MU", "AAPL")
    st.session_state["_abertos"] = ["PETR4.SA", "AAPL"]
    aplicar, marcar = _carregar_funcao("aplicar_ordem"), _carregar_funcao("marcar_lista")
    marcar.__globals__.update(st=st, curto=lambda t: t.removesuffix(".SA"))
    aplicar.__globals__.update(st=st, normalizar_ticker=normalizar_ticker, marcar_lista=marcar)
    aplicar(["AAPL", "MU", "PETR4"])
    assert st.session_state == {"lista": ["AAPL", "MU", "PETR4.SA"], "_abertos": ["AAPL", "PETR4.SA"], "_cookie_pendente": "AAPL,MU,PETR4"}
    aplicar(["PETR4", "TSLA", "AAPL"])                    # aviso atrasado: TSLA já saiu e MU entrou depois
    assert st.session_state["lista"] == ["PETR4.SA", "AAPL", "MU"] and st.session_state["_abertos"] == ["PETR4.SA", "AAPL"]


def test_excluir_leva_junto_a_ordem_que_ainda_nao_tinha_ido():
    st, excluir = _estado("PETR4.SA", "MU", "AAPL")
    aplicar, tocado = _carregar_funcao("aplicar_ordem"), _carregar_funcao("excluir_tocado")
    aplicar.__globals__.update(st=st, normalizar_ticker=normalizar_ticker, marcar_lista=lambda lista: None)
    tocado.__globals__.update(st=st, normalizar_ticker=normalizar_ticker, aplicar_ordem=aplicar, excluir_da_lista=excluir)
    st.session_state["ordenar_lista"] = {"excluir": {"ticker": "PETR4", "ordem": ["AAPL", "MU"]}}
    tocado()
    assert st.session_state["lista"] == ["AAPL", "MU"] and st.session_state["_cookie_pendente"] == "AAPL,MU"
    st.session_state["ordenar_lista"] = {"excluir": None}
    tocado()
    assert st.session_state["lista"] == ["AAPL", "MU"]


def test_arrastar_na_fila_do_estudo_usa_a_mesma_regra():
    st, _ = _estado("PETR4.SA", "MU", "AAPL")
    aplicar, mudou = _carregar_funcao("aplicar_ordem"), _carregar_funcao("fila_mudou")
    aplicar.__globals__.update(st=st, normalizar_ticker=normalizar_ticker, marcar_lista=lambda lista: None)
    mudou.__globals__.update(st=st, aplicar_ordem=aplicar)
    st.session_state["arrastar_fila"] = {"ordem": ["AAPL", "PETR4", "MU"]}
    mudou()
    assert st.session_state["lista"] == ["AAPL", "PETR4.SA", "MU"]
    st.session_state["arrastar_fila"] = {"ordem": None}
    mudou()
    assert st.session_state["lista"] == ["AAPL", "PETR4.SA", "MU"]


def test_toque_na_logo_volta_ao_inicio_sem_mexer_na_lista_salva():
    """30/12/2026, pedido do usuário ("Como voltar ao início?")."""
    st = SimpleNamespace(session_state={"lista": ["PETR4.SA", "MU"], "_abertos": ["PETR4.SA", "MU"], "_pronta": "eua", "tickers": "NVDA"},
                               query_params={"t": "NVDA", "w": "PETR4,MU"})
    inicio, fechar = _carregar_funcao("ir_ao_inicio"), _carregar_funcao("fechar_lista")
    fechar.__globals__.update(st=st)
    inicio.__globals__.update(st=st, fechar_lista=fechar)
    inicio()
    assert st.session_state == {"lista": ["PETR4.SA", "MU"], "_abertos": [], "_pronta": False, "tickers": ""} and st.query_params == {"w": "PETR4,MU"}


def test_botao_inicio_so_aparece_com_algo_aberto():
    """O leigo não sabe que a logo é um botão (30/12/2026): escrito "Início" quando há lista ou ação aberta, também pelo link."""
    aberto = _carregar_funcao("algo_aberto")
    def ver(sessao, **url):
        aberto.__globals__.update(st=SimpleNamespace(session_state=sessao, query_params=url), normalizar_ticker=normalizar_ticker,
                                  texto_ao_abrir=lambda texto, lista: "" if texto == "PETR4,MU" and lista else texto)
        return aberto()
    assert ver({"tickers": "MU"}) and ver({"tickers": "", "_pronta": "eua"}) and ver({"tickers": "", "_abertos": ["MU"]}) and ver({}, t="MU")
    assert not ver({"tickers": " ,", "_abertos": [], "_pronta": False}) and not ver({}) and not ver({}, t="PETR4,MU", w="PETR4,MU")
