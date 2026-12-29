"""TSM e NU (29/12/2026): balanço em 6-K sem os dados digitais da SEC, gravado à mão; TSMC34 e ROXO34 usam o crescimento da mesma empresa."""
import json

import pytest

from tela.alerta_fundamentos import _inadimplencia_pontos_serie
from tela.dados import _registro_da_empresa
from tela.estudo import crescimento
from tela.modos import trimestre_da_empresa, trimestre_oficial
from utils.fetch_guidance import RAIZ


@pytest.mark.parametrize("papel, empresa", [("TSMC34", "TSM"), ("ROXO34", "NU")])
def test_registro_completo_e_o_papel_da_b3_nao_mistura_moeda(papel, empresa):
    r = json.loads((RAIZ / "utils" / "contabil_sec.json").read_text(encoding="utf-8"))[empresa]
    assert abs(sum(t["lpa"] for t in r["trimestres"]) - r["lpa_12m"]) < 1e-6
    assert all(t["url"].startswith("https://www.sec.gov/") for t in [*r["trimestres"], *r["trimestres_anteriores"], *r["receita_trimestres"]])
    assert r["trimestres_anteriores"][-1]["fim"] == r["trimestre_ano_antes"]["fim"] == r["receita_trimestres"][0]["fim"]
    assert _registro_da_empresa(papel) == r and _registro_da_empresa("PETR4") is None
    eua, b3 = trimestre_oficial(r), trimestre_da_empresa(r)
    assert b3["lucroTrimestre"] == eua["lucroTrimestre"] is not None and b3["receitaTrimestre"] == eua["receitaTrimestre"] is not None
    assert eua["trimestres5"] and not b3["trimestres5"]                       # valores em dólar não vão para a tela em reais


def test_sem_lucro_por_acao_em_reais_vale_o_sinal_do_lucro_da_empresa():
    lynch = {"lucroTrimestre": 40.0, "receitaTrimestre": 39.0}
    p = {"lpa": None, "pl": None, "lynch": lynch}
    assert crescimento(p)[0] is None                                          # sem saber dos 12 meses, não aprova (HAPV3)
    assert crescimento({**p, "lynch": {**lynch, "lucro12mEmpresa": 0.8}})[0] is True
    assert crescimento({**p, "lynch": {**lynch, "lucro12mEmpresa": -0.8}})[0] is None


def test_nu_usa_a_inadimplencia_gravada_no_roxo34():
    p = _inadimplencia_pontos_serie("NU")
    assert len(p) == 4 and p == _inadimplencia_pontos_serie("ROXO34") and all(x["link"] and x["pagina"] for x in p)
