"""Preço em 12 meses com outras do setor (utils/preco_setor.py)."""
import pandas as pd
import pytest

import components.preco_chart as grafico
import utils.preco_setor as ps

DIAS = pd.bdate_range("2026-01-05", periods=200)
SERIE = {"t": [int(d.timestamp() * 1000) for d in DIAS], "c": [30 + i * 10 / 199 for i in range(200)]}


def _df(de, ate, fuso="America/New_York"):
    return pd.DataFrame({"Close": [de + i * (ate - de) / 199 for i in range(200)]}, index=DIAS.tz_localize(fuso))


def test_opcoes_sao_as_do_setor_e_o_brent_so_no_petroleo():
    assert ps.opcoes("PETR4.SA")[0] == ps.BRENT == ps.opcoes("XOM")[0] and "PRIO3.SA" in ps.opcoes("PETR4.SA")
    assert ps.opcoes("PETR3.SA") == ps.opcoes("PETR4.SA") and not any(o.startswith("PETR") for o in ps.opcoes("PETR3.SA"))
    bancos = ps.opcoes("BBDC3.SA")
    assert "ITUB4.SA" in bancos and ps.BRENT not in bancos and not any(o.startswith("BBDC") for o in bancos)
    assert "SNDK" in ps.opcoes("MU") and ps.opcoes("WEGE3.SA") == [] == ps.opcoes("2330.TW")


def test_variacao_desde_o_mesmo_dia():
    c = ps.comparar(SERIE, "PETR4", "R$", {ps.BRENT: _df(60, 90), "PRIO3": _df(50, 40, "America/Sao_Paulo")})
    assert [x["nome"] for x in c["linhas"]] == ["PETR4", ps.BRENT, "PRIO3"] and [x["pct"] for x in c["linhas"]] == pytest.approx([100 / 3, 50, -20])
    assert len(c["pontos"]) == 600 and c["desde"] == "05/01/2026" and c["sem"] == []
    html = ps.quadros_em_html(c, grafico.cores("PETR4", [ps.BRENT, "PRIO3"], ps.BRENT))
    assert "+33,3%" in html and "R$ 30,00 → 40,00" in html and "US$ 60,00 → 90,00" in html and "-20,0%" in html
    assert "sem dividendos" in ps.nota(c) and "sua moeda" in ps.nota(c) and "moeda" not in ps.nota(ps.comparar(SERIE, "X", "R$", {}))


def test_quem_nao_tem_o_ano_inteiro_nao_vira_linha():
    c = ps.comparar(SERIE, "X", "R$", {"NOVA3": _df(10, 20).iloc[40:], "FORA3": None, "VAZIA3": _df(1, 2).iloc[:0], "OK3": _df(1, 2).drop(DIAS.tz_localize("America/New_York")[50])})
    assert c["sem"] == ["NOVA3", "FORA3", "VAZIA3"] and [x["nome"] for x in c["linhas"]] == ["X", "OK3"]
    assert ps.comparar(None, "X", "R$", {}) is None and ps.comparar({"t": SERIE["t"][:60], "c": SERIE["c"][:60]}, "X", "R$", {}) is None


def test_cor_de_cada_empresa_nao_muda_e_nao_repete():
    for t in ("PETR4.SA", "ITUB4.SA", "NVDA", "TAEE11.SA"):
        o = ps.opcoes(t)
        cor = grafico.cores(t, o, ps.BRENT)
        assert len({cor[x] for x in [t, *o]}) == len(o) + 1


def test_com_dividendos_usa_a_conta_do_retorno():
    df = _df(50, 60).assign(**{"Adj Close": [45 + i * 15 / 199 for i in range(200)]})
    serie = {**SERIE, "acao": [i * 52.9 / 199 for i in range(200)]}
    c = ps.comparar(serie, "PETR4", "R$", {ps.BRENT: _df(60, 90), "PRIO3": df, "SEMAJ3": _df(1, 2)}, True)
    assert [(x["nome"], round(x["pct"], 1), round(x["soPreco"], 1)) for x in c["linhas"]] == [("PETR4", 52.9, 33.3), (ps.BRENT, 50.0, 50.0), ("PRIO3", 33.3, 20.0)]
    assert c["sem"] == ["SEMAJ3"]      # sem o ajustado, não finge que não pagou
    html = ps.quadros_em_html(c, grafico.cores("PETR4", [ps.BRENT, "PRIO3"], ps.BRENT))
    assert "só o preço +33,3%" in html and "não paga dividendo" in html and "reinvestidos" in ps.nota(c) and "antes do imposto" in ps.nota(c)


def test_dividendos_da_acao_dos_eua_vem_do_proprio_historico():
    df = _df(30, 40).assign(**{"Adj Close": [28 + i * 12 / 199 for i in range(200)]})
    assert round(ps.comparar(SERIE, "KO", "US$", {}, True, df)["linhas"][0]["pct"], 1) == 42.9
    assert ps.comparar(SERIE, "KO", "US$", {}, True) is None      # não veio: a tela volta para o preço


def test_botoes_de_tempo_recortam_e_recomecam_do_zero():
    serie = {**SERIE, "acao": [i * 50 / 199 for i in range(200)]}
    um = ps.no_periodo(serie, "1M")
    fim = pd.Timestamp(um["t"][-1], unit="ms")
    assert pd.Timestamp(um["t"][0], unit="ms") <= fim - pd.DateOffset(months=1) < pd.Timestamp(um["t"][1], unit="ms")
    assert um["acao"][0] == 0 and um["acao"][-1] == pytest.approx((150 / (100 + serie["acao"][200 - len(um["t"])]) - 1) * 100)
    c = ps.comparar(um, "X", "R$", {"Y": _df(50, 60)}, minimo=5)
    assert len(c["linhas"]) == 2 and c["linhas"][0]["ate"] == 40 and ps.no_periodo(serie, "1A") is serie


def test_cinco_anos_vem_do_historico_e_desenha_um_ponto_por_semana():
    dias = pd.bdate_range("2020-01-01", "2026-12-30")
    df = pd.DataFrame({"Close": range(100, 100 + len(dias)), "Adj Close": range(50, 50 + len(dias))}, index=dias)
    s = ps.no_periodo(SERIE, "5A", df)
    c = ps.comparar(s, "X", "R$", {"NOVA3": df.iloc[-300:]}, True, df, minimo=5)
    assert c["desde"] == "30/12/2021" and c["fim"] == "30/12/2026" and c["sem"] == ["NOVA3"]
    assert c["pontos"][0]["valor"] == 0 and c["pontos"][-1]["valor"] == c["linhas"][0]["pct"] and len(c["pontos"]) < 300
    assert ps.no_periodo(SERIE, "5A", None) is None
    assert len(ps.no_periodo(SERIE, "5A", df.iloc[-300:])["t"]) == 300      # pouco tempo de bolsa: começa no primeiro preço
