"""Guidance trimestral da SanDisk (8-K de 29/10/2026): título de tabela, valores em milhões e coluna GAAP do LPA vazia."""
import datetime as dt

from utils.base_acoes import na_base_de_hoje
from utils.outlook_trimestral_eua import base_lpa_outlook, extrair_outlook_trimestral_eua

TABELA = ("Business Outlook for Fiscal Second Quarter of 2027 (in millions, except per share amounts) GAAP Non-GAAP(1) "
          "Revenue $12,200 - $12,600 $12,200 - $12,600 Gross Margin 84.4% - 85.4% 84.5% - 85.5% "
          "Operating Expenses $677 - $745 $540 - $560 Tax Expense (2) N/A 14.3% "
          "Diluted Net Income Per Share N/A $55.00 - $57.00 Diluted Shares Outstanding ~ 151 ~ 151")


def test_le_titulo_unidade_margem_e_base():
    r = extrair_outlook_trimestral_eua(TABELA)
    assert r["periodo"] == "2T FY2027"
    assert (r["receita_min"], r["receita_max"]) == (12.2e9, 12.6e9)
    assert r["margem_bruta"] == 84.9
    assert (r["lpa_min"], r["lpa_max"], r["lpa_base"]) == (55.0, 57.0, "não-GAAP")
    assert extrair_outlook_trimestral_eua(TABELA.replace(" - ", " – "))["receita_max"] == 12.6e9


def test_gaap_vazio_nunca_vira_contabil():
    from tela.modos import peg_futuro_trimestre
    assert base_lpa_outlook("Diluted Net Income Per Share N/A $55.00 - $57.00") is None
    cheia = TABELA.replace("Per Share N/A", "Per Share $53.00 - $55.00")
    assert extrair_outlook_trimestral_eua(cheia)["lpa_base"] == "GAAP"
    r = peg_futuro_trimestre({"lpaMin": 6.875, "lpaMax": 7.125, "lpaBase": "não-GAAP"}, None, 5.6, "SEC")
    assert r["peg"] is None and "ajustado" in r["motivo"]


def test_faixa_dividida_pelo_desdobramento():
    r = na_base_de_hoje({**extrair_outlook_trimestral_eua(TABELA), "fonte": "8-K"}, "29/10/2026", [(dt.date(2026, 11, 20), 8.0)])
    assert (r["lpa_min"], r["lpa_max"], r["receita_max"]) == (6.875, 7.125, 12.6e9)


def test_unidade_no_titulo_da_tabela_ou_da_linha():
    ai = extrair_outlook_trimestral_eua("guidance for the third quarter of fiscal 2027: (in millions) Third Quarter Fiscal 2027 "
                                        "Guidance Total revenue $47.0 - $57.0 Non-GAAP loss from operations $(32.0) - $(42.0)")
    assert (ai["receita_min"], ai["receita_max"]) == (47e6, 57e6)
    intc = extrair_outlook_trimestral_eua("guidance for the fourth quarter of 2026 includes both GAAP and non-GAAP estimates as follows: "
                                          "Q4 2026 GAAP Non-GAAP Revenue ($B) $15.0 - $16.0 Gross margin 37.1% 38.0%")
    assert (intc["receita_min"], intc["receita_max"], intc["margem_bruta"]) == (15e9, 16e9, 37.1)


NOTA = (" (1) Non-GAAP gross margins guidance excludes stock-based compensation. Non-GAAP diluted net income per share guidance "
        "excludes these items totaling $146 million to $197 million. The timing cannot be predicted.")
SEC_SNDK = {"status": "ok", "lpa_12m": 15.64, "trimestres": [
    {"fim": "02/01/2026", "lpa": 0.6438, "tipo": "GAAP"}, {"fim": "03/04/2026", "lpa": 2.8788, "tipo": "GAAP"},
    {"fim": "03/07/2026", "lpa": 5.5425, "tipo": "GAAP"}, {"fim": "02/10/2026", "lpa": 6.575, "tipo": "GAAP"}]}


def _ot(texto):
    r = na_base_de_hoje({**extrair_outlook_trimestral_eua(texto), "fonte": "8-K"}, "29/10/2026", [(dt.date(2026, 11, 20), 8.0)])
    return {"periodo": r["periodo"], "lpaMin": r["lpa_min"], "lpaMax": r["lpa_max"], "lpaBase": r["lpa_base"], "fonte": r["fonte"],
            "data": "29/10/2026", "url": "https://www.sec.gov/x", "lpaAjusteMin": r.get("lpa_ajuste_min"),
            "lpaAjusteMax": r.get("lpa_ajuste_max")}


def test_desconta_so_o_que_a_empresa_informou():
    from tela.modos import card_futuro
    # (146 + 197) / 2 = 171,5 mi / 151 mi de ações / 8 = 0,142; 7,00 - 0,142 = 6,858; 15,64 - 0,6438 + 6,858 = 21,854
    c = card_futuro(_ot(TABELA + NOTA), SEC_SNDK, 87.31, 87.31 / 15.64, "SEC 10-Q")
    a = c["ajustado"]
    assert c["regra"] != 1 and c["peg"] is None and c["plFuturo"] is None      # P/L principal e PEG intocados
    assert a["descontado"] and round(a["desconto"], 3) == 0.142 and round(a["lpaGuia"], 3) == 6.858
    assert round(a["plFuturo"], 2) == 4.0 and round(a["plGuiaAnual"], 2) == 3.18


def test_sem_o_valor_da_empresa_fica_o_numero_ajustado():
    from tela.modos import card_futuro
    a = card_futuro(_ot(TABELA), SEC_SNDK, 87.31, 5.58, "SEC 10-Q")["ajustado"]
    assert not a["descontado"] and a["desconto"] is None and a["lpaGuia"] == 7.0 and round(a["plFuturo"], 2) == 3.97
    velho = {**_ot(TABELA), "data": "29/03/2026"}                              # guidance de outro trimestre: fora
    assert card_futuro(velho, SEC_SNDK, 87.31, 5.58, "SEC 10-Q")["ajustado"] is None
    assert card_futuro(None, SEC_SNDK, 87.31, 5.58, "SEC 10-Q")["ajustado"] is None
