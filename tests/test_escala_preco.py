"""Preços antigos convertidos com o documento oficial (29/12/2026, AZUL3 e RAIZ55)."""
import pandas as pd
import pytest

from utils import escala_preco as ep


def _hist(pares, **extra):
    h = pd.DataFrame({"Open": [v for _, v in pares], "Close": [v for _, v in pares]}, index=pd.to_datetime([d for d, _ in pares]).tz_localize("America/Sao_Paulo"))
    return h.assign(**extra)


def test_raizen_vai_para_o_preco_de_100_acoes_e_perde_os_dias_errados():
    h = ep.corrigir(_hist([("2026-10-29", 0.28), ("2026-10-30", 0.30), ("2026-11-03", 10.83), ("2026-11-06", 11.19), ("2026-11-09", 24.4)], Dividends=[0.01, 0, 0, 0, 0]), "RAIZ55.SA")
    assert h["Close"].tolist() == pytest.approx([28, 30, 24.4]) and h["Open"].iloc[0] == pytest.approx(28)
    assert h["Dividends"].iloc[0] == pytest.approx(1.0) and ep.acoes_por_cotacao("RAIZ55") == 100


def test_azul_com_os_dois_trechos():
    h = ep.corrigir(_hist([("2026-02-09", 7.42), ("2026-02-10", 341.25), ("2026-04-08", 217.0), ("2026-04-09", 30599848.0), ("2026-04-17", 32249838.0),
                           ("2026-04-20", 30.54)]), "AZUL3.SA")
    assert h["Close"].tolist() == pytest.approx([51.1875, 32.55, 30.599848, 32.249838, 30.54])


def test_se_a_fonte_corrigir_nada_e_multiplicado_de_novo():
    certo = [("2026-04-08", 32.55), ("2026-04-09", 30.6), ("2026-04-17", 32.25), ("2026-04-20", 30.54)]
    assert ep.corrigir(_hist(certo), "AZUL3.SA")["Close"].tolist() == pytest.approx([v for _, v in certo])


def test_as_outras_ficam_iguais():
    h = _hist([("2026-10-30", 0.30), ("2026-11-03", 10.83)])
    assert ep.corrigir(h, "PETR4.SA") is h and ep.acoes_por_cotacao("MU") == 1 and ep.acoes_por_cotacao(None) == 1


def test_todo_registro_tem_fonte_oficial():
    for t, r in ep.registros().items():
        assert r["fonte"] and r["o_que"] and r["link"].startswith(("https://b3.com.br/", "https://api.mziq.com/")), t
        assert all(x["de"] <= x["ate"] and x["vezes"] > 0 and x["conta"] for x in r["trechos"]), t
