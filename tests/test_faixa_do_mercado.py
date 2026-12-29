"""Índice do país e dólar acima da lista, com a mesma atualização dos preços (29/12/2026, pedido do usuário)."""
from tests.test_app import _carregar_funcao


def _funcoes():
    f = {n: _carregar_funcao(n) for n in ("_do_mercado", "_faixa_do_mercado")}
    for funcao in f.values():
        funcao.__globals__.update({**f, "CSS_FAIXA": ""})
    return f


def _cot(preco, antes):
    return {"preco": preco, "bruta": {"regularMarketPreviousClose": antes}}


def test_cada_lista_com_os_indices_dela():
    nomes = lambda t: [n for _, n in _funcoes()["_do_mercado"](t)]      # noqa: E731
    assert nomes(["MU", "HPE"]) == ["S&P 500", "Nasdaq", "Dólar"] and nomes(["PETR4.SA"]) == ["Ibovespa", "Dólar"]
    assert nomes(["MU", "PETR4.SA"]) == ["Ibovespa", "S&P 500", "Nasdaq", "Dólar"] and nomes([]) == []


def test_valor_variacao_e_cor():
    h = _funcoes()["_faixa_do_mercado"](["PETR4.SA"], {"^BVSP": _cot(166830.0, 167000.0), "BRL=X": _cot(5.65, 5.60)})
    assert "<b>166.830</b>" in h and "▼ 0,10%" in h and "<b>R$ 5,65</b>" in h and "▲ 0,89%" in h


def test_sem_cotacao_a_celula_some():
    f = _funcoes()["_faixa_do_mercado"]
    assert f(["PETR4.SA"], {}) == "" and "Ibovespa" not in f(["PETR4.SA"], {"BRL=X": _cot(5.6, None)})


def test_mesma_consulta_dos_precos():
    fonte = open("app.py", encoding="utf-8").read()
    assert "*(s for s, _ in _do_mercado(tickers))" in fonte.split("def get_cotacoes(")[1][:500]
