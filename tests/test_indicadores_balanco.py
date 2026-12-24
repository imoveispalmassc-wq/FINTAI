"""Cards Margem líquida, Dívida líquida ÷ EBITDA e Valor patrimonial por ação (23/12/2026)."""
import pytest

from tela.montagem_js import js_da_tela
from utils.balanco_cvm import indicadores_12m

FINS = ["2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def _base(fins=FINS, **ultimo):
    tri = [{"tri": f, "fim": f, "receita_liquida": 250.0, "lucro_operacional": 40.0, "depreciacao_amortizacao": 10.0,
            "divida_bruta": 500.0, "caixa_equivalentes": 100.0, "fonte": "CVM", "link": "http://www.rad.cvm.gov.br/x"} for f in fins]
    tri[-1].update(ultimo)
    return {"AAAA3": {"trimestres": tri}}


def test_margem_e_divida_com_as_entradas():
    r = indicadores_12m("AAAA3", 150.0, "30/09/2026", _base())
    assert (r["margem"], r["receita"], r["dividaEbitda"], r["dividaLiquida"], r["ebitda"]) == (15.0, 1000.0, 2.0, 400.0, 200.0)
    assert r["ate"] == "30/09/2026" and r["link"].startswith("https://")


def test_prejuizo_e_caixa_maior_que_a_divida_aparecem():
    r = indicadores_12m("AAAA3", -50.0, "30/09/2026", _base(caixa_equivalentes=600.0))
    assert r["margem"] == -5.0 and r["dividaEbitda"] == -0.5


@pytest.mark.parametrize("lucro,ate", [(None, "30/09/2026"), (150.0, "30/06/2026"), (150.0, None)])
def test_margem_so_com_lucro_do_mesmo_periodo(lucro, ate):
    r = indicadores_12m("AAAA3", lucro, ate, _base())
    assert r["margem"] is None and r["dividaEbitda"] == 2.0


def test_sem_4_trimestres_seguidos_ou_sem_registro_nao_calcula():
    assert indicadores_12m("AAAA3", 150.0, "30/09/2026", _base(["2025-09-30", *FINS[1:]])) is None
    assert indicadores_12m("AAAA3", 150.0, "30/09/2026", _base(FINS[1:])) is None
    assert indicadores_12m("ZZZZ3", 150.0, "30/09/2026", _base()) is None


def test_ebitda_negativo_nao_vira_multiplo():
    assert indicadores_12m("AAAA3", 150.0, "30/09/2026", _base(lucro_operacional=-900.0))["dividaEbitda"] is None


def test_cartoes_na_tela():
    js = js_da_tela("detalhe_fundo")
    assert "c(`Valor patrimonial por ${DF.unit ? 'unit' : 'ação'}`" in js
    for rotulo in ("Margem líquida", "Dívida líquida ÷ EBITDA"):
        assert f"c('{rotulo}'" in js
