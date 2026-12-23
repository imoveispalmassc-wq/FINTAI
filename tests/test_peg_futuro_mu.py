"""MU (18/12/2026): 4 trimestres GAAP no contabil_sec.json e guidance GAAP do 2T FY2027 (8-K de 17/12/2026).

O PEG futuro do MU fica de fora pela trava de crescimento > 100% (base muito baixa), com o motivo na tela."""
import json
from pathlib import Path

import pytest

from tela import dados as td

CONGELADO = Path(__file__).resolve().parent / "congelado"      # cópia fixa: ver tests/conftest.py
pytestmark = pytest.mark.usefixtures("congelado")


def test_mu_ttm_soma_dos_4_trimestres_e_bate_com_ttm_diario():
    c = json.loads((CONGELADO / "contabil_sec.json").read_text(encoding="utf-8"))["MU"]
    assert c["base"] == "GAAP" and c["status"] == "ok"
    assert [t["fim"] for t in c["trimestres"]] == ["26/02/2026", "28/05/2026", "03/09/2026", "03/12/2026"]
    assert round(sum(t["lpa"] for t in c["trimestres"]), 2) == c["lpa_12m"] == 110.80
    assert all(t["url"].startswith("https://www.sec.gov/") for t in c["trimestres"])
    diario = [r for r in json.loads((CONGELADO / "ttm_diario.json").read_text(encoding="utf-8")) if r["ticker"] == "MU"]
    assert diario[-1]["lpa_ttm"] == c["lpa_12m"]


def test_mu_peg_futuro_trava_por_base_baixa_com_entradas_visiveis():
    lpa, fonte, sec = td.contabil_12m("MU", None)
    r = td._peg_tri_tela(td.outlook_trimestral_eua("MU"), sec, 859.81 / lpa, fonte)
    assert r["peg"] is None and r["motivo"].startswith("Base muito baixa")
    assert (r["lpaGuiaMin"], r["lpaGuiaMax"], r["lpaAnoAntes"], r["fimAnoAntes"]) == (42.15, 44.15, 12.07, "26/02/2026")
    assert r["periodo"] == "2T FY2027" and "17/12/2026" in r["fonteGuia"]


def test_mu_card_futuro_regra1_pl_futuro_pro_forma_sem_peg():
    """Card de futuro em cascata (19/12/2026): a MU tem guidance GAAP oficial do 2T FY2027, então cai na
    regra 1. LPA 12m 110,80 − 12,07 (trimestre que sai, fim 26/02/2026) + 43,15 (meio de 42,15 a 44,15)
    = 141,88; a US$ 803,21, P/L Futuro ≈ 5,66. Crescimento implícito +257,5% (> 100%): sem PEG futuro."""
    lpa, fonte, sec = td.contabil_12m("MU", None)
    c = td.card_futuro(td.outlook_trimestral_eua("MU"), sec, 803.21, 803.21 / lpa, fonte)
    assert c["regra"] == 1 and c["aviso"] == "usa previsão da empresa"
    assert (c["lpaTtm"], c["lpaSai"], c["fimSai"], c["lpaGuia"]) == (110.80, 12.07, "26/02/2026", 43.15)
    assert c["lpaProForma"] == 141.88 and round(c["plFuturo"], 2) == 5.66
    assert c["peg"] is None and c["pegMotivo"] == "Base muito baixa" and c["crescimento"] == 257.5
    assert c["urlGuia"].startswith("https://www.sec.gov/") and c["periodo"] == "2T FY2027"
