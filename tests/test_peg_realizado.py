"""PEG realizado (aba Crescimento): só dado oficial, P/L contábil ÷ crescimento do LPA anual já realizado.

Pedido do usuário em 16/12/2026: sem Yahoo e sem estimativa de analista; período e fonte na tela;
aviso quando o lucro é cíclico."""
import pandas as pd
import pytest

from tela.modos import modo_lynch, peg_oficial
from utils.lynch import peg_realizado, veredito

SEC = "SEC 10-K, lucro por ação diluído (GAAP)"
PL_SEC = "SEC 10-Q/10-K, lucro por ação diluído (GAAP)"


def _serie(pontos):
    return pd.Series({pd.Timestamp(f"{a}-09-30"): v for a, v in pontos})


def _d(pontos, fonte=SEC, **extra):
    return {"info": {"trailingPegRatio": 0.15, "pegRatio": 0.2}, "lpa_anual": _serie(pontos),
            "lpa_anual_fonte": fonte, "receita_anual": None, "est_lucro": None, "est_receita": None,
            "est_cresc": pd.DataFrame({"stockTrend": [0.9]}, index=["LTG"]), **extra}


def test_conta_bate_com_a_mao():
    # 4,00 -> 5,86 em 4 anos: (5,86/4)^(1/4) - 1 = 10,02% a.a.; P/L 20 ÷ 10,02 = 2,00
    r = peg_realizado(20.0, [(2021, 4.0), (2022, 4.4), (2023, 4.9), (2024, 5.4), (2025, 5.86)])
    assert r["anoIni"] == 2021 and r["anoFim"] == 2025 and r["anos"] == 4
    assert r["crescimento"] == pytest.approx(((5.86 / 4.0) ** 0.25 - 1) * 100)
    assert r["peg"] == pytest.approx(20.0 / r["crescimento"])
    assert round(r["peg"], 2) == 2.00 and not r["ciclica"] and r["motivo"] == ""


def test_janela_e_dos_ultimos_5_anos_fiscais():
    pontos = [(a, 1.0 + 0.1 * i) for i, a in enumerate(range(2015, 2026))]
    r = peg_realizado(15.0, pontos)
    assert (r["anoIni"], r["anoFim"], r["lpaIni"]) == (2021, 2025, pontos[-5][1])


def test_menos_de_3_anos_nao_calcula():
    r = peg_realizado(15.0, [(2024, 1.0), (2025, 1.2)])
    assert r["peg"] is None and "Menos de 3 anos" in r["motivo"]


def test_prejuizo_na_janela_nao_calcula_e_marca_ciclica():
    # forma do caso MU: lucro, prejuízo, lucro baixo, recuperação
    r = peg_realizado(10.47, [(2022, 8.35), (2023, -5.34), (2024, 0.70), (2025, 8.29), (2026, 74.33)])
    assert r["peg"] is None and r["ciclica"]
    assert r["motivo"] == "Prejuízo em 2023 no período: crescimento do lucro não se calcula"


def test_queda_forte_gera_aviso_de_ciclica_mas_calcula():
    r = peg_realizado(8.0, [(2021, 2.0), (2022, 3.0), (2023, 1.8), (2024, 2.6), (2025, 3.2)])
    assert r["peg"] is not None and r["ciclica"]
    assert r["avisos"] == ["Lucro caiu 40% em 2023"]


def test_base_quase_zero_nao_vira_peg():
    r = peg_realizado(10.47, [(2024, 0.70), (2025, 8.29), (2026, 74.33)])
    assert r["peg"] is None and r["ciclica"] and "multiplicou 106,2x" in r["motivo"]


def test_crescimento_alto_avisa():
    r = peg_realizado(10.0, [(2023, 1.0), (2024, 1.6), (2025, 2.5)])   # 58% a.a.
    assert r["peg"] is not None and any("acima de 50%" in a for a in r["avisos"])


def test_lucro_caindo_nao_tem_peg():
    r = peg_realizado(10.0, [(2023, 3.0), (2024, 2.9), (2025, 2.8)])
    assert r["peg"] is None and "não cresceu" in r["motivo"]


def test_nunca_usa_yahoo_nem_analista():
    # Yahoo tem PEG pronto e crescimento de longo prazo (LTG); nada disso entra
    d = _d([(2021, 4.0), (2022, 4.4), (2023, 4.9), (2024, 5.4), (2025, 5.86)])
    L = modo_lynch(d, 20.0, {"status": "ok"}, lpa_fonte=PL_SEC)
    assert "pegYahoo" not in L and "pegFuturo" not in L
    assert round(L["pegRealizado"]["peg"], 2) == 2.00
    assert L["pegRealizado"]["fonteCrescimento"] == SEC and L["pegRealizado"]["fontePL"] == PL_SEC


def test_lpa_anual_do_yahoo_nao_conta():
    # sem lpa_anual_fonte (B3 hoje, ou SEC fora do ar): a série anual é do Yahoo -> sem PEG
    d = _d([(2021, 4.0), (2022, 4.4), (2023, 4.9), (2024, 5.4), (2025, 5.86)], fonte="")
    r = peg_oficial(d, 20.0, "Divulgação de Resultados")
    assert r["peg"] is None and "CVM" in r["motivo"]


@pytest.mark.parametrize("fonte", [None, "Yahoo Finance", "Yahoo - SEC incompleto",
                                   "LPA em US$, cotação em R$ - sem conversão cambial"])
def test_pl_que_nao_e_oficial_nao_vira_peg(fonte):
    d = _d([(2021, 4.0), (2022, 4.4), (2023, 4.9), (2024, 5.4), (2025, 5.86)])
    r = peg_oficial(d, 20.0, fonte)
    assert r["peg"] is None and r["motivo"] == "Sem P/L contábil de fonte oficial"
    assert r["anoIni"] == 2021   # o período continua aparecendo


def test_ciclica_nunca_fica_verde():
    assert veredito(0.5, 25.0, "ok")["cor"] == "verde"
    v = veredito(0.5, 25.0, "ok", ciclica=True)
    assert v["cor"] == "amarelo" and "cíclico" in v["motivo"]


def test_prejuizo_recorrente_continua_sem_peg():
    d = _d([(2021, 4.0), (2022, 4.4), (2023, 4.9), (2024, 5.4), (2025, 5.86)])
    L = modo_lynch(d, 20.0, {"status": "recorrente"}, lpa_fonte=PL_SEC)
    assert L["pegRealizado"]["peg"] is None and L["veredito"]["cor"] == "vermelho"


def test_tela_mostra_periodo_fonte_e_aviso():
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    for trecho in ("PEG (lucro realizado)", "Anos fiscais ${P.anoIni} → ${P.anoFim}", "Crescimento: ${P.fonteCrescimento}",
                   "Lucro cíclico:", "Crescimento passado não garante crescimento futuro."):
        assert trecho in js
    assert "pegYahoo" not in js and "pegFuturo" not in js and "PEG (Yahoo)" not in js


def test_sem_peg_desabilita_a_aba_crescimento():
    # pedido do usuário (16/12/2026): sem PEG oficial, botão Crescimento desabilitado + motivo
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "if (modo === 'lynch' && !crescimentoOk) modo = 'graham';" in js
    assert "bCresc.disabled = true" in js and "if (b.disabled) return;" in js
    assert "Crescimento indisponível: sem PEG com dado oficial" in js
    # a escolha salva não é apagada (o próximo ticker com PEG abre em Crescimento)
    trecho = js.split("const crescimentoOk")[1].split("let aoMudarModo")[0]
    assert "sessionStorage.setItem" not in trecho
    # 2ª metade segue a mesma regra, com o mesmo dado
    from pathlib import Path
    fundo = (Path(__file__).resolve().parents[1] / "tela" / "detalhe_fundo.js").read_text(encoding="utf-8")
    assert "modoInicial === 'lynch' && (pegR.peg === null || pegR.peg === undefined)" in fundo
    html = (Path(__file__).resolve().parents[1] / "tela" / "detalhe.html").read_text(encoding="utf-8")
    assert 'id="modo-aviso" hidden' in html
