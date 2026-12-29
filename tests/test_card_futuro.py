"""Card de futuro compacto em cascata (pedido do usuário, 19/12/2026, `tela.modos.card_futuro`).

1. Guidance GAAP oficial: P/L Futuro (pro-forma) = cotação ÷ (LPA 12m − trimestre que sai + meio do guidance).
2. Sem guidance GAAP: crescimento realizado LPA 12m x LPA 12m de 12 meses atrás (8 trimestres GAAP);
   PEG realizado só com crescimento positivo até 100%.
3. Nem isso: só o P/L 12m, com o motivo curto. Nunca em branco."""
import pytest

from tela.modos import card_futuro

PL_SEC = "SEC 10-Q/10-K, lucro por ação diluído (GAAP)"
FINS_TTM = ("30/11/2025", "28/02/2026", "31/05/2026", "31/08/2026")
FINS_ANT = ("30/11/2024", "28/02/2025", "31/05/2025", "31/08/2025")


def _tri(fins, lpas):
    return [{"fim": f, "lpa": v, "tipo": "GAAP", "fonte": "SEC 10-Q (GAAP)", "url": "https://www.sec.gov/x"}
            for f, v in zip(fins, lpas)]


def _sec(lpas, anteriores=None):
    s = {"status": "ok", "trimestres": _tri(FINS_TTM, lpas), "lpa_12m": round(sum(lpas), 4)}
    if anteriores is not None:
        s["trimestres_anteriores"] = _tri(FINS_ANT, anteriores)
    return s


def _ot(lmin, lmax, base="GAAP"):
    return {"periodo": "1T FY2027", "lpaMin": lmin, "lpaMax": lmax, "lpaBase": base, "fonte": "Empresa, 8-K",
            "data": "25/09/2026", "url": "https://www.sec.gov/g", "moedaOriginal": ""}


# ------------------------------------------------------------ regra 1
def test_regra1_conta_a_mao_sem_anualizar():
    # 12m = 8,60; sai 2,00 (30/11/2025); entra 2,50 (meio de 2,40-2,60) -> 9,10; 182 ÷ 9,10 = 20
    c = card_futuro(_ot(2.40, 2.60), _sec([2.0, 2.1, 2.2, 2.3]), 182.0, 182.0 / 8.6, PL_SEC)
    assert c["regra"] == 1 and c["lpaProForma"] == pytest.approx(9.10) and c["plFuturo"] == pytest.approx(20.0)
    assert c["lpaSai"] == 2.0 and c["fimSai"] == "30/11/2025" and c["aviso"] == "usa previsão da empresa"
    # crescimento implícito 2,50 ÷ 2,00 = +25% (até 100%): PEG futuro = P/L 12m ÷ 25
    assert c["crescimento"] == pytest.approx(25.0) and c["peg"] == pytest.approx(182.0 / 8.6 / 25, abs=1e-4)


def test_regra1_trava_peg_acima_de_100():
    c = card_futuro(_ot(4.90, 5.10), _sec([2.0, 2.1, 2.2, 2.3]), 100.0, 10.0, PL_SEC)
    assert c["regra"] == 1 and c["plFuturo"] is not None
    assert c["peg"] is None and c["pegMotivo"] == "Base muito baixa"


def test_regra1_lucro_pro_forma_negativo_cai_para_as_outras_regras():
    c = card_futuro(_ot(-9.0, -8.0), _sec([2.0, 2.1, 2.2, 2.3]), 100.0, 10.0, PL_SEC)
    assert c["regra"] == 3 and c["plFuturo"] is None and "Lucro pro-forma negativo" in c["motivo"]


# ------------------------------------------------------------ regra 2
def test_regra2_sem_guidance_gaap_crescimento_e_peg_realizado():
    # 12m atual 8,60 x 12m até 31/08/2025 = 6,88 -> +25%; P/L 20 ÷ 25 = 0,80
    c = card_futuro(_ot(2.4, 2.6, base="não-GAAP"), _sec([2.0, 2.1, 2.2, 2.3], [1.6, 1.68, 1.76, 1.84]),
                    172.0, 20.0, PL_SEC)
    assert c["regra"] == 2 and c["plFuturo"] is None
    assert c["lpaTtmAntes"] == pytest.approx(6.88) and c["fimTtmAntes"] == "31/08/2025"
    assert c["crescimento"] == pytest.approx(25.0) and c["peg"] == pytest.approx(0.80)


def test_regra2_crescimento_acima_de_100_mostra_crescimento_sem_peg():
    c = card_futuro(None, _sec([2.0, 2.1, 2.2, 2.3], [0.5, 0.5, 0.5, 0.5]), 172.0, 20.0, PL_SEC)
    assert c["regra"] == 2 and c["crescimento"] == pytest.approx(330.0)
    assert c["peg"] is None and c["pegMotivo"] == "Base muito baixa"


def test_regra2_queda_mostra_crescimento_sem_peg():
    c = card_futuro(None, _sec([2.0, 2.1, 2.2, 2.3], [3.0, 3.0, 3.0, 3.0]), 172.0, 20.0, PL_SEC)
    assert c["regra"] == 2 and c["crescimento"] < 0 and c["peg"] is None and c["pegMotivo"] == "Lucro não cresceu"


def test_regra2_nunca_usa_ano_fiscal_no_lugar_do_ttm_antigo():
    # trimestres anteriores incoerentes com o `trimestre_ano_antes` gravado (ex.: alguém pôs o LPA do ano
    # fiscal): não calcula, cai na regra 3
    sec = _sec([2.0, 2.1, 2.2, 2.3], [1.6, 1.68, 1.76, 1.84])
    sec["trimestre_ano_antes"] = {"fim": "31/08/2025", "lpa": 74.33}
    c = card_futuro(None, sec, 172.0, 20.0, PL_SEC)
    assert c["regra"] == 3 and c["crescimento"] is None


# ------------------------------------------------------------ regra 3
def test_regra3_so_pl_com_motivo_curto():
    c = card_futuro(None, _sec([2.0, 2.1, 2.2, 2.3]), 172.0, 20.0, PL_SEC)
    assert c["regra"] == 3 and c["pl"] == 20.0 and c["plFuturo"] is None and c["peg"] is None
    assert c["motivo"] == "Sem guidance GAAP e sem 8 trimestres GAAP da SEC"


def test_regra3_sem_nada_da_sec_continua_com_motivo():
    c = card_futuro(None, None, 30.0, 8.0, "BB, Análise do Desempenho")
    assert c["regra"] == 3 and c["motivo"] and c["pl"] == 8.0


def test_js_regra1_vira_tile_e_linha_regra2_card_regra3_nada():
    """19/12/2026 (pedido do usuário): regra 1 = tile "P/L guidance" + linha curta do motivo do PEG futuro;
    regra 2 = card do crescimento de 12 meses; regra 3 = nenhum card (o P/L já está no tile P/L da grade)."""
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "P/L guidance${marca} (" in js and "Crescimento do lucro (12 meses)" in js
    assert "Sem PEG" not in js            # 29/12/2026, pedido do usuário: sem PEG, a tela não diz nada
    assert "P/L (12 meses)" not in js
