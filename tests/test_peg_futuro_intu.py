"""INTU (18/12/2026): 4 trimestres GAAP no contabil_sec.json para o guidance GAAP 2,55-2,60 do 2T FY2027 entrar no PEG futuro."""
import json
from pathlib import Path

import pytest

from tela import dados as td

CONGELADO = Path(__file__).resolve().parent / "congelado"      # cópia fixa: ver tests/conftest.py
pytestmark = pytest.mark.usefixtures("congelado")


def test_intu_ttm_soma_dos_4_trimestres_com_4o_tri_do_release():
    c = json.loads((CONGELADO / "contabil_sec.json").read_text(encoding="utf-8"))["INTU"]
    assert c["base"] == "GAAP" and c["status"] == "ok"
    assert round(sum(t["lpa"] for t in c["trimestres"]), 2) == c["lpa_12m"] == 17.50
    assert (c["q4_calculado"], c["q4_release"], c["q4_usado"]) == (1.41, 1.34, 1.34)
    assert all(t["url"].startswith("https://www.sec.gov/") for t in c["trimestres"])


def test_intu_peg_futuro_usa_guidance_gaap_contra_mesmo_trimestre_do_ano_anterior():
    lpa, fonte, sec = td.contabil_12m("INTU", None)
    pl = 300 / lpa                                  # cotação ilustrativa: o PEG só depende de P/L ÷ crescimento
    r = td._peg_tri_tela(td.outlook_trimestral_eua("INTU"), sec, pl, fonte)
    assert r["motivo"] == ""
    assert (r["lpaGuiaMin"], r["lpaGuiaMax"], r["lpaAnoAntes"], r["fimAnoAntes"]) == (2.55, 2.6, 2.48, "31/01/2026")
    assert r["crescimento"] == 3.83
    assert abs(r["peg"] - pl / (2.575 / 2.48 * 100 - 100)) < 1e-3


def test_intu_ttm_diario_sem_pl_com_cotacao_pendente():
    r = [x for x in json.loads((CONGELADO / "ttm_diario.json").read_text(encoding="utf-8")) if x["ticker"] == "INTU"][-1]
    assert r["lpa_ttm"] == 17.50 and r["pl"] is None and r["pl_status"] == "cotação pendente"
