"""Dados da regra 2 do card de futuro (pedido do usuário, 19/12/2026): `trimestres_anteriores` em
contabil_sec.json = os 4 trimestres GAAP da SEC imediatamente anteriores aos 4 do TTM. Junto com o TTM
formam 8 trimestres consecutivos; a soma é o TTM de 12 meses atrás (nunca o LPA do ano fiscal)."""
import datetime as dt
import json
from pathlib import Path

import pytest

import utils.fetch_guidance as fg
from tela.modos import _data_br, _ttm_ano_antes, card_futuro
from utils import base_acoes

CONTABIL = json.loads((Path(__file__).resolve().parent.parent / "utils" / "contabil_sec.json").read_text(encoding="utf-8"))
COM_ANT = sorted(t for t, v in CONTABIL.items() if isinstance(v, dict) and v.get("trimestres_anteriores"))
CONGELADO = json.loads((Path(__file__).resolve().parent / "congelado" / "contabil_sec.json").read_text(encoding="utf-8"))
FONTE = "SEC 10-Q/10-K, lucro por ação diluído (GAAP)"


# ------------------------------------------------------------ robô (função pura)
def _lpa(pares):
    return {dt.date(*f): {"val": v, "form": "10-Q", "accn": f"0000000001-26-{i:06d}", "filed": "2026-01-01"}
            for i, (f, v) in enumerate(pares)}


GAAP = {"status": "ok", "trimestres": [{"fim": "31/12/2025"}, {"fim": "31/03/2026"}, {"fim": "30/06/2026"}, {"fim": "30/09/2026"}]}


def test_robo_pega_os_4_anteriores_com_link_e_accn():
    lpa = _lpa([((2024, 9, 30), 0.5), ((2024, 12, 31), 1.0), ((2025, 3, 31), 1.1), ((2025, 6, 30), 1.2),
                ((2025, 9, 30), 1.3), ((2025, 12, 31), 2.0)])
    ant = fg.trimestres_anteriores_sec(lpa, GAAP, "0000000001")
    assert [a["fim"] for a in ant] == ["31/12/2024", "31/03/2025", "30/06/2025", "30/09/2025"]
    assert [a["lpa"] for a in ant] == [1.0, 1.1, 1.2, 1.3]
    assert all(a["tipo"] == "GAAP" and a["url"].startswith("https://www.sec.gov/Archives/") and a["accn"] for a in ant)


def test_robo_nao_completa_trimestre_que_falta():
    lpa = _lpa([((2024, 12, 31), 1.0), ((2025, 6, 30), 1.2), ((2025, 9, 30), 1.3)])    # falta 31/03/2025
    assert fg.trimestres_anteriores_sec(lpa, GAAP, "1") == []


def test_trimestre_de_16_semanas_entra_e_trimestre_que_falta_nao():
    """Calendário da Costco: 3 trimestres de 12 semanas e 1 de 16 (112 dias). Faltar um continua reprovado."""
    fins = [(2024, 11, 24), (2025, 2, 16), (2025, 5, 11), (2025, 8, 31), (2025, 11, 23), (2026, 2, 15), (2026, 5, 10), (2026, 8, 30)]
    datas = [dt.date(*f) for f in fins]
    assert max((b - a).days for a, b in zip(datas, datas[1:])) == 112
    ttm = {"status": "ok", "trimestres": [{"fim": f"{d:%d/%m/%Y}", "lpa": 5.0} for d in datas[4:]]}
    ant = fg.trimestres_anteriores_sec(_lpa([(f, 4.0) for f in fins]), ttm, "0000000001")
    assert [a["fim"] for a in ant] == [f"{d:%d/%m/%Y}" for d in datas[:4]]
    assert _ttm_ano_antes({**ttm, "trimestres_anteriores": ant})[0]["lpa"] == 16.0
    for i in range(1, 7):
        assert not base_acoes.consecutivos(datas[:i] + datas[i + 1:])


# ------------------------------------------------------------ dados gravados
def test_dados_gravados():
    assert len(COM_ANT) >= 15


@pytest.mark.usefixtures("congelado")
def test_mu_com_trimestres_anteriores_continua_na_regra_1():
    """O robô grava os 4 anteriores para qualquer empresa da SEC, a MU inclusive: guidance GAAP válido ganha."""
    from tela.dados import outlook_trimestral_eua
    rec = {**CONGELADO["MU"], "trimestres_anteriores": CONGELADO["AAPL"]["trimestres_anteriores"]}
    sem = card_futuro(outlook_trimestral_eua("MU"), CONGELADO["MU"], 803.21, 803.21 / 110.8, FONTE)
    com = card_futuro(outlook_trimestral_eua("MU"), rec, 803.21, 803.21 / 110.8, FONTE)
    assert com["regra"] == 1 and com == sem


@pytest.mark.parametrize("t", COM_ANT)
def test_8_trimestres_consecutivos_oficiais_e_coerentes(t):
    rec = CONTABIL[t]
    ant, tri = rec["trimestres_anteriores"], rec["trimestres"]
    assert len(ant) == 4 and all(a["tipo"] == "GAAP" and a["url"].startswith("https://www.sec.gov/") and a["accn"] for a in ant)
    fins = [_data_br(x["fim"]) for x in ant + tri]
    assert base_acoes.consecutivos(fins)      # mesma regra do robô e da tela: COST e PEP têm um trimestre de 16 semanas
    antes, motivo = _ttm_ano_antes(rec)
    assert antes is not None, motivo
    if rec.get("trimestre_ano_antes"):
        assert (ant[-1]["fim"], ant[-1]["lpa"]) == (rec["trimestre_ano_antes"]["fim"], rec["trimestre_ano_antes"]["lpa"])


# ------------------------------------------------------------ tickers reais na regra 2
def _card(t):
    rec = CONGELADO[t]
    return card_futuro(None, rec, 100.0, 100.0 / rec["lpa_12m"], FONTE)


def test_aapl_regra2_com_peg_realizado():
    # TTM 8,98 (anual FY2026) x TTM até 27/09/2025 = 2,40 + 1,65 + 1,57 + 1,84 = 7,46 -> +20,38%
    c = _card("AAPL")
    assert c["regra"] == 2 and c["lpaTtmAntes"] == 7.46 and c["fimTtmAntes"] == "27/09/2025"
    assert c["crescimento"] == pytest.approx(20.38, abs=0.01) and c["peg"] is not None


def test_adm_regra2_base_muito_baixa_sem_peg():
    c = _card("ADM")       # 5,13 x 2,45 -> +109,4%
    assert c["regra"] == 2 and c["crescimento"] > 100 and c["peg"] is None and c["pegMotivo"] == "Base muito baixa"


def test_acm_regra2_queda_sem_peg():
    c = _card("ACM")       # 2,84 x 4,79 -> -40,7%
    assert c["regra"] == 2 and c["crescimento"] < 0 and c["peg"] is None and c["pegMotivo"] == "Lucro não cresceu"


def test_crwv_regra3_ttm_antigo_com_prejuizo():
    c = _card("CRWV")
    assert c["regra"] == 3 and c["motivo"] == "Sem guidance GAAP e TTM de 12 meses atrás com prejuízo"
