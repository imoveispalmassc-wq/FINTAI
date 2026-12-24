"""Lucro por ação de 12 meses da B3 pelas tabelas da CVM (24/12/2026): antes vinha do Yahoo e sumia quando ele falhava."""
import datetime as dt

import pandas as pd

from tela.dados import lucro_12m_cvm
from tela.modos import _pl_oficial
from utils.fixos_cvm import ORIGEM

HOJE = dt.date(2026, 12, 24)
FIXOS = {"origem": ORIGEM, "data_ultimo_balanco": "30/09/2026", "lucro_12m": 200.0, "acoes_total": 80.0,
         "trimestres": [{"tri": "3T26", "fim": "30/09/2026", "lucro": 50.0, "data": "29/10/2026"}]}


def _hist(split_em=None, fator=2.0):
    h = pd.DataFrame({"Close": 10.0, "Stock Splits": 0.0}, index=pd.date_range("2026-08-03", "2026-12-23", freq="B"))
    if split_em:
        h.loc[split_em, "Stock Splits"] = fator
    return h


def test_lucro_dividido_pelas_acoes_da_cvm():
    c = lucro_12m_cvm(FIXOS, _hist(), HOJE)
    assert c["lpa_12m"] == 2.5 and c["status"] == "ok" and c["data"] == "29/10/2026" and c["fonte"].startswith("CVM")
    assert _pl_oficial(4.0, c["fonte"]) == 4.0
    assert lucro_12m_cvm({**FIXOS, "lucro_12m": -8.0}, _hist(), HOJE)["lpa_12m"] == -0.1      # prejuízo também aparece


def test_na_duvida_segue_no_yahoo():
    assert lucro_12m_cvm(None, _hist(), HOJE) is None
    for muda in ({"origem": None}, {"acoes_total": None}, {"lucro_12m": None}, {"data_ultimo_balanco": "31/03/2026"}):
        assert lucro_12m_cvm({**FIXOS, **muda}, _hist(), HOJE) is None


def test_desdobramento_ou_bonificacao_depois_do_balanco():
    assert lucro_12m_cvm(FIXOS, _hist("2026-11-03"), HOJE) is None
    assert lucro_12m_cvm(FIXOS, _hist("2026-11-03", 1.1), HOJE) is None                        # bonificação de 10%
    assert lucro_12m_cvm(FIXOS, _hist("2026-09-01"), HOJE)["lpa_12m"] == 2.5                   # antes do balanço: já está nas ações
