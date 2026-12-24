"""PEG futuro do próximo trimestre (pedido do usuário, 16/12/2026): só dado oficial.

P/L contábil ÷ crescimento do LPA GAAP guiado pela empresa para o próximo trimestre (ponto médio) contra
o MESMO trimestre do ano anterior realizado (SEC). Sem anualizar, sem Yahoo, sem analista."""
import pytest

from tela.modos import peg_futuro_trimestre
from utils.lynch import peg_trimestre
from utils.outlook_trimestral_eua import base_lpa_outlook, extrair_outlook_trimestral_eua

PL_SEC = "SEC 10-Q/10-K, lucro por ação diluído (GAAP)"

# trecho real do 8-K da MU de 30/09/2026 (Exhibit 99.1), como gravado em guidance_trimestral_eua.json
TRECHO_MU = ("guidance for the first quarter of 2027: FQ1-27 GAAP (1) Outlook Non-GAAP (2) Outlook Revenue "
             "$61.5 billion ± $1.5 billion $61.5 billion ± $1.5 billion Gross margin Approximately 85.95% "
             "Approximately 86.25% Operating expenses Approximately $2.31 billion Approximately $2.06 billion "
             "Diluted earnings per share $37.84 ± $1.00 $38.15 ± $1.00")


def _sec(lpas, fins=("30/11/2025", "28/02/2026", "31/05/2026", "31/08/2026")):
    return {"status": "ok", "trimestres": [{"fim": f, "lpa": v, "tipo": "GAAP", "fonte": "SEC 10-Q (GAAP)"}
                                           for f, v in zip(fins, lpas)]}


def _ot(lmin, lmax, base="GAAP", data="25/09/2026", **extra):
    return {"periodo": "1T FY2027", "lpaMin": lmin, "lpaMax": lmax, "lpaBase": base, "fonte": "Empresa, 8-K",
            "data": data, "url": "https://www.sec.gov/x", "moedaOriginal": "", **extra}


# ------------------------------------------------------------ base do LPA guiado
def test_mu_tabela_gaap_antes_de_non_gaap_e_gaap():
    assert base_lpa_outlook(TRECHO_MU) == "GAAP"
    r = extrair_outlook_trimestral_eua(TRECHO_MU)
    assert (r["lpa_min"], r["lpa_max"], r["lpa_base"]) == (36.84, 38.84, "GAAP")


def test_rotulo_non_gaap_e_nao_gaap():
    texto = ("For the fiscal second quarter 2027, we expect: • Diluted non-GAAP net income per share "
             "in the range of $1.01 to $1.03")
    assert base_lpa_outlook(texto) == "não-GAAP"


def test_sem_cabecalho_nem_rotulo_nao_confirma():
    assert base_lpa_outlook("For the first quarter of 2027 we expect diluted earnings per share of $1.00 to $1.10") is None
    assert base_lpa_outlook(None) is None


# ------------------------------------------------------------ conta
def test_conta_bate_com_a_mao():
    # guidance 2,40 a 2,60 (meio 2,50) contra 2,00 um ano antes: +25%; P/L 20 ÷ 25 = 0,80
    r = peg_futuro_trimestre(_ot(2.40, 2.60), _sec([2.00, 2.10, 2.20, 2.30]), 20.0, PL_SEC)
    assert r["lpaGuia"] == pytest.approx(2.50) and r["lpaAnoAntes"] == 2.00 and r["fimAnoAntes"] == "30/11/2025"
    assert r["crescimento"] == pytest.approx(25.0) and r["peg"] == pytest.approx(0.80) and r["motivo"] == ""


def test_mu_guidance_real_base_muito_baixa():
    # MU: FQ1-27 GAAP 37,84 ± 1,00 (8-K de 30/09/2026) contra o 1º tri do ano fiscal 2026 (fim
    # 27/11/2025), LPA diluído GAAP 4,60 (release de 17/12/2025): lucro previsto 8,2x - crescimento
    # acima de 100% não vira PEG (mesma regra do PEG realizado)
    r = peg_trimestre(10.47, 37.84, 4.60)
    assert r["peg"] is None and "8,2x" in r["motivo"]


@pytest.mark.parametrize("ot, motivo", [
    (None, "Sem guidance trimestral"),
    (_ot(None, None), "Sem guidance trimestral"),
    (_ot(1.0, 1.1, base="não-GAAP"), "não-GAAP (ajustado)"),
    (_ot(1.0, 1.1, base=None), "sem base contábil confirmada"),
    (_ot(1.0, 1.1, moedaOriginal="EUR"), "outra moeda"),
    (_ot(1.0, 1.1, data="20/02/2027"), "não é do trimestre seguinte"),
])
def test_casos_que_nao_calculam_dizem_o_motivo(ot, motivo):
    r = peg_futuro_trimestre(ot, _sec([2.0, 2.1, 2.2, 2.3]), 20.0, PL_SEC)
    assert r["peg"] is None and motivo in r["motivo"]


def test_sem_trimestres_da_sec_no_app():
    r = peg_futuro_trimestre(_ot(2.4, 2.6), None, 20.0, PL_SEC)
    assert r["peg"] is None and "4 trimestres contábeis da SEC" in r["motivo"]


def test_trimestres_fora_de_ordem_nao_adivinham():
    r = peg_futuro_trimestre(_ot(2.4, 2.6), _sec([2.0, 2.1, 2.2, 2.3], fins=("30/11/2024", "28/02/2026", "31/05/2026", "31/08/2026")), 20.0, PL_SEC)
    assert r["peg"] is None and "datas consecutivas" in r["motivo"]


@pytest.mark.parametrize("guia, antes, trecho", [
    (2.0, -0.5, "prejuízo"), (-1.0, 2.0, "Guidance com prejuízo"), (1.8, 2.0, "menor que no mesmo trimestre"),
])
def test_queda_ou_prejuizo_sem_peg(guia, antes, trecho):
    r = peg_trimestre(20.0, guia, antes)
    assert r["peg"] is None and trecho in r["motivo"]


@pytest.mark.parametrize("fonte", [None, "Yahoo Finance", "Yahoo - SEC ainda não lida pelo robô"])
def test_pl_do_yahoo_nao_vira_peg(fonte):
    r = peg_futuro_trimestre(_ot(2.4, 2.6), _sec([2.0, 2.1, 2.2, 2.3]), 20.0, fonte)
    assert r["peg"] is None and r["motivo"] == "Sem P/L contábil de fonte oficial" and r["crescimento"] == pytest.approx(25.0)


def test_b3_sem_guidance_trimestral():
    from tela.dados import outlook_trimestral_eua
    assert outlook_trimestral_eua("BBAS3.SA") is None
    assert "Sem guidance trimestral" in peg_futuro_trimestre(None, None, 8.0, "BB, Análise do Desempenho")["motivo"]


def test_mu_gravado_no_repo_le_base_gaap_pelo_trecho():
    from tela.dados import outlook_trimestral_eua
    ot = outlook_trimestral_eua("MU")
    assert ot is None or ot["lpaBase"] == "GAAP"   # MU: tabela GAAP antes da Non-GAAP no 8-K


def test_tela_mostra_card_e_aba_abre_com_qualquer_peg():
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    # 19/12/2026: regra 1 da cascata vira o tile "P/L guidance (trimestre)" na grade; sem card avulso
    assert "mini(`P/L guidance${marca} (${per})`, f(V.plFuturo))" in js and "${fileira1}${fileira2}" in js
    assert "<span class=\"rot\">P/L Futuro (pro-forma)</span>" not in js and "Trimestre que sai" not in js
    assert "const crescimentoOk = temNum(d.pl) || temNum(d.lpa);" in js   # 24/12/2026: abre também sem PEG


def test_rotulo_adjusted_e_nao_gaap_lin():
    """LIN (8-K de 29/10/2026): "adjusted diluted earnings per share" é ajustado - o motivo na tela diz não-GAAP."""
    texto = ("For the fourth quarter of 2026, Linde expects adjusted diluted earnings per share in the range of "
             "$4.40 to $4.50, up 5% to 7% versus prior-year quarter")
    assert base_lpa_outlook(texto) == "não-GAAP"


def test_lin_e_panw_ficam_sem_peg_futuro_com_motivo_nao_gaap():
    from tela import dados as td
    for t in ("LIN", "PANW"):
        lpa, fonte, sec = td.contabil_12m(t, None)
        r = td._peg_tri_tela(td.outlook_trimestral_eua(t), sec, 30.0, fonte)
        assert r["peg"] is None
        assert r["motivo"] == "Guidance trimestral não-GAAP (ajustado): só entra guidance contábil (GAAP)"
