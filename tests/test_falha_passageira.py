"""Falha momentânea da SEC não pode valer por 24 h (23/12/2026)."""
import ast
import datetime as dt
import functools
import types
from pathlib import Path

import pytest

import utils.dados_fixos as df
import utils.falha_passageira as fp
import utils.fetch_guidance as fg

APP = Path(__file__).parent.parent / "app.py"


class Erro(Exception):
    def __init__(self, codigo=None):
        super().__init__(f"HTTP {codigo}")
        self.response = types.SimpleNamespace(status_code=codigo) if codigo else None


@pytest.mark.parametrize("codigo,volta", [(None, True), (500, True), (503, True), (403, True), (429, True), (404, False), (400, False)])
def test_o_que_e_passageiro(codigo, volta):
    assert fp.passageira(Erro(codigo)) is volta


def test_erro_de_programa_nao_e_engolido():
    with pytest.raises(KeyError):
        fp.com_pausa(("x",), lambda: {}["falta"], {})


@pytest.fixture
def app():
    """As funções de verdade de app.py, com um st.cache_data de teste: guarda o resultado e, como o real, nunca a exceção."""
    def cache_data(**_k):
        def deco(f):
            guardado = {}

            @functools.wraps(f)
            def g(*a):
                ch = repr(a)
                if ch not in guardado:
                    guardado[ch] = f(*a)
                return guardado[ch]
            return g
        return deco
    memoria = {}
    st = types.SimpleNamespace(cache_data=cache_data, cache_resource=lambda f: lambda: memoria, secrets={"SEC_CONTACT_EMAIL": "teste@example.com"})
    relogio = types.SimpleNamespace(t=1000.0)
    falha = types.SimpleNamespace(FalhaPassageira=fp.FalhaPassageira, passageira=fp.passageira,
                                  com_pausa=lambda *a: fp.com_pausa(*a, agora=lambda: relogio.t))
    ns = {"st": st, "dt": dt, "utils": types.SimpleNamespace(falha_passageira=falha, dados_fixos=df)}
    nomes = {"_tickers_sec_cache", "_falhas_recentes", "lpa_anual_eua", "_lpa_anual_eua", "outlook_trimestral_eua",
             "_outlook_trimestral_eua", "dados_fixos_fonte", "_dados_fixos_fonte"}
    corpo = [n for n in ast.parse(APP.read_text(encoding="utf-8")).body if isinstance(n, ast.FunctionDef) and n.name in nomes]
    assert {n.name for n in corpo} == nomes
    exec(compile(ast.Module(body=corpo, type_ignores=[]), str(APP), "exec"), ns)
    return types.SimpleNamespace(relogio=relogio, **{n: ns[n] for n in nomes})


def _sec(monkeypatch, estado):
    def get(url, cab):
        estado["n"] += 1
        if estado["erro"]:
            raise estado["erro"]
        dados = {"0": {"ticker": "AAA", "cik_str": 1, "title": "A"}} if "company_tickers" in url else {}
        return types.SimpleNamespace(json=lambda: dados)
    monkeypatch.setattr(fg, "_get_sec", get)
    monkeypatch.setattr(fg, "lpa_anual_sec", lambda f: [{"fim": "31/12/2025", "lpa": 1.0}])
    monkeypatch.setattr(fg, "converter_lpa_anual_para_usd", lambda a: a)


def test_lpa_volta_sozinho_depois_da_falha_e_sucesso_fica_guardado(monkeypatch, app):
    estado = {"n": 0, "erro": Erro(503)}
    _sec(monkeypatch, estado)
    assert app.lpa_anual_eua("AAA")[0] == [] and "SEC falhou" in app.lpa_anual_eua("AAA")[1]
    assert estado["n"] == 1                                  # dentro da pausa não insiste
    estado["erro"] = None
    app.relogio.t += fp.PAUSA_SEGUNDOS + 1
    assert app.lpa_anual_eua("AAA") == ([{"fim": "31/12/2025", "lpa": 1.0}], "SEC OK")
    n = estado["n"]
    app.relogio.t += 3600
    app.lpa_anual_eua("AAA")
    assert estado["n"] == n


def test_documento_que_nao_existe_fica_guardado(monkeypatch, app):
    estado = {"n": 0, "erro": Erro(404)}
    _sec(monkeypatch, estado)
    app.lpa_anual_eua("AAA")
    app.relogio.t += 3600
    app.lpa_anual_eua("AAA")
    assert estado["n"] == 1


def test_guidance_do_trimestre_tambem_tenta_de_novo(monkeypatch, app):
    estado = {"n": 0, "erro": Erro()}
    _sec(monkeypatch, estado)
    assert app.outlook_trimestral_eua("AAA") is None and app.outlook_trimestral_eua("AAA") is None and estado["n"] == 1
    app.relogio.t += fp.PAUSA_SEGUNDOS + 1
    app.outlook_trimestral_eua("AAA")
    assert estado["n"] == 2


def test_dados_fixos_mostra_o_salvo_e_confere_de_novo(monkeypatch, app):
    chamadas = []

    def recente(ch, hoje):
        chamadas.append(ch)
        if len(chamadas) == 1:
            raise Erro(503)
        return "03/12/2026"
    monkeypatch.setattr(df, "_ler", lambda: {"MU": {"lucro_12m": 1.0, "data_ultimo_balanco": "03/12/2026"}})
    monkeypatch.setattr(df, "_data_mais_recente", recente)
    r = app.dados_fixos_fonte("MU")
    assert r["status"] == "ok" and r["lucro_12m"] == 1.0 and r["checagemFalhou"] is True
    app.relogio.t += fp.PAUSA_SEGUNDOS + 1
    assert "checagemFalhou" not in app.dados_fixos_fonte("MU") and len(chamadas) == 2
    app.dados_fixos_fonte("MU")
    assert len(chamadas) == 2
