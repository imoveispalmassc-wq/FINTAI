"""Primeira abertura (24/12/2026): consultas independentes saem juntas, numa fila limitada, e só o que a tela usa é pedido."""
import ast
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import utils.lista_asia
import utils.benchmarks as b

FONTE = Path(__file__).parents[1].joinpath("app.py").read_text(encoding="utf-8")
FUNCOES = {n.name: ast.get_source_segment(FONTE, n) for n in ast.parse(FONTE).body if isinstance(n, ast.FunctionDef)}
FIM = pd.Timestamp("2026-11-13")


def _comparadores(ticker, info, usado=lambda simbolos: simbolos[0]):
    pedidos = {"indices": set(), "bc": 0}
    def baixar_indice(simbolos):
        pedidos["indices"].add(simbolos[0])
        return pd.Series(range(1, 3001), index=pd.bdate_range(end=FIM, periods=3000), dtype=float), usado(simbolos)
    def brasil(dia):
        pedidos["bc"] += 1
        return {k: [1.0, 2.0, 3.0] for k in ("cdi", "selic", "ipca", "poupanca")}
    ns = {"pd": pd, "baixar_indice": baixar_indice, "brasil_ou_parcial": brasil, "retorno_periodo": lambda s, a: 10.0 * a}
    ns["utils"] = utils
    exec(FUNCOES["comparadores"], ns)
    return ns["comparadores"](ticker, FIM, info), pedidos


def test_acao_americana_nao_consulta_banco_central_nem_ibovespa():
    (comps, padrao, renda_fixa), pedidos = _comparadores("MU", {"exchange": "NMS"})
    assert pedidos == {"indices": {"^XCMP", "^SP500TR"}, "bc": 0}
    assert list(comps) == ["nasdaq", "sp500"] and padrao == "nasdaq" and renda_fixa == {}
    assert all(c["v"] == [10, 30, 50] and None not in c["conta"] for c in comps.values())


def test_indice_do_retorno_vem_com_dividendos_e_avisa_quando_nao_vem():
    """26/12/2026: a ação entra com dividendos; o Nasdaq entrava só com preço (5 anos: 60,9% em vez de 66,9%)."""
    (comps, _, _), _ = _comparadores("MU", {"exchange": "NMS"})
    assert {k: (c["nome"], c.get("comDividendos")) for k, c in comps.items()} == {"nasdaq": ("Nasdaq", True), "sp500": ("S&P 500", True)}
    (comps, _, _), _ = _comparadores("MU", {"exchange": "NMS"}, lambda simbolos: simbolos[-1])
    assert [c["nome"] for c in comps.values()] == ["Nasdaq (sem dividendos)", "S&P 500 (sem dividendos)"]
    assert not any(c.get("comDividendos") for c in comps.values())
    (comps, _, _), _ = _comparadores("PETR4.SA", {})
    assert comps["ibov"]["comDividendos"] and not comps["ipca"].get("comDividendos")


def test_acao_brasileira_so_consulta_o_ibovespa_e_o_banco_central():
    (comps, padrao, renda_fixa), pedidos = _comparadores("PETR4.SA", {})
    assert pedidos == {"indices": {"^BVSP"}, "bc": 1}
    assert list(comps) == ["ibov", "ipca", "poupanca"] and padrao == "ibov" and set(renda_fixa) == {"cdi", "selic"}
    assert all(c["v"] == [10, 30, 50] for k, c in comps.items() if k == "ibov") and comps["ipca"]["v"] == [1, 2, 3]


def test_series_do_banco_central_saem_juntas(monkeypatch):
    juntas = threading.Barrier(6, timeout=5)        # só passa se as 6 estiverem em andamento ao mesmo tempo
    def buscar(codigo, inicio, fim):
        juntas.wait()
        if codigo == 433:
            raise ConnectionError
        return pd.Series(0.05, index=pd.date_range(inicio, fim))
    monkeypatch.setattr(b, "buscar_sgs", buscar)
    r = b.retornos_brasil(FIM)
    assert r["falhas"] == ["ipca"] and r["ipca"] == [None] * 3      # uma que falha não leva as outras
    assert r["cdi"][0] > 0 and r["taxas"] == {"selic": 0.05, "cdi": 0.05}


def test_no_maximo_8_consultas_ao_mesmo_tempo():
    import concurrent.futures as cf
    ns = {"cf": cf}
    exec(FUNCOES["_fila_de_consultas"], ns)
    fila, agora, pico, trava = ns["_fila_de_consultas"](), [0], [0], threading.Lock()
    def consulta():
        with trava:
            agora[0] += 1
            pico[0] = max(pico[0], agora[0])
        time.sleep(0.02)
        with trava:
            agora[0] -= 1
    for f in [fila.submit(consulta) for _ in range(40)]:
        f.result()
    assert pico[0] <= 8
    i = FONTE.index("def _fila_de_consultas(")
    assert FONTE[:i].endswith("@st.cache_resource\n")               # uma fila para o app, não uma por pessoa


def test_consulta_da_fila_nunca_espera_a_propria_fila():
    """Quem ocupa uma vaga e espera outra trava o app quando a fila enche."""
    quem_pede = {n for n, c in FUNCOES.items() if "em_paralelo(" in c and n != "em_paralelo"}
    assert quem_pede == {"_dados_lentos", "baixar", "com_indice_no_grafico", "pacote", "preco_com_o_setor", "_com_juros", "_series_do_mercado"}
    depende = {n: {m for m in FUNCOES if m != n and f"{m}(" in FUNCOES[n]} for n in FUNCOES}
    def alcanca(n, vistos):
        for m in depende.get(n, ()):
            if m not in vistos:
                vistos.add(m)
                alcanca(m, vistos)
        return vistos
    for direta in ("lpa_anual_eua", "dados_fixos_fonte", "_indice_hoje", "_indice_intraday", "_juros_eua", "_juros_br_do_dia"):
        assert direta in FUNCOES and not (alcanca(direta, set()) & quem_pede)


def test_erro_da_fila_chega_a_quem_pediu():
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as fila:
        ns = {"_fila_de_consultas": lambda: fila, "cf": SimpleNamespace(Future=object)}
        exec(FUNCOES["em_paralelo"], ns)
        with pytest.raises(ValueError):
            ns["em_paralelo"](lambda: int("x")).result()
