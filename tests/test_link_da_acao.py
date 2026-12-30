"""Link de ação (?t=MU): a caixa de busca já nasce com a ação (30/12/2026, achado da auditoria: às vezes o app voltava sozinho à tela inicial)."""
import ast
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = Path(__file__).resolve().parent.parent / "app.py"


def _caixa():
    for no in ast.walk(ast.parse(APP.read_text(encoding="utf-8"))):
        if isinstance(no, ast.Call) and any(k.arg == "key" and getattr(k.value, "value", None) == "tickers" for k in no.keywords):
            return {k.arg: ast.unparse(k.value) for k in no.keywords}
    raise AssertionError("caixa de busca não encontrada")


def test_caixa_nasce_com_o_texto_do_link():
    assert "_ao_abrir" in _caixa()["value"]


def test_toda_abertura_guarda_o_texto_com_que_a_caixa_nasce():
    linhas = [linha for linha in APP.read_text(encoding="utf-8").splitlines() if "= texto_ao_abrir(" in linha]
    assert len(linhas) == 2 and all('st.session_state["_ao_abrir"]' in linha for linha in linhas)


def test_valor_de_nascimento_nao_prende_a_caixa():
    def tela():
        import streamlit as st
        if "tickers" not in st.session_state:
            st.session_state["tickers"] = st.session_state["_ao_abrir"] = "MU"
        st.button("Início", on_click=lambda: st.session_state.update(tickers=""))
        st.text_input("Ticker", key="tickers", value=st.session_state.get("_ao_abrir", ""), live="0.8s")

    at = AppTest.from_function(tela).run()
    assert at.text_input[0].value == "MU" and at.text_input[0].proto.default == "MU"
    assert at.text_input[0].set_value("KO").run().text_input[0].value == "KO"
    assert at.button[0].click().run().text_input[0].value == ""
    assert at.run().text_input[0].value == "" and not at.exception
