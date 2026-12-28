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


# MU, LPA diluído GAAP anual da SEC (Exhibit 99.1 dos 8-K de resultado anual):
#   FY2022 7,75 e FY2023 -5,34 (8-K de 27/09/2023); FY2024 0,70 (8-K de 25/09/2024);
#   FY2025 7,59 e FY2026 74,33 (8-K de 30/09/2026). Sem guidance ANUAL de FY2027 (só do 1º tri).
MU_SEC = [(2022, 7.75), (2023, -5.34), (2024, 0.70), (2025, 7.59), (2026, 74.33)]


def test_mu_um_ano_de_prejuizo_sai_da_conta():
    r = peg_realizado(10.47, MU_SEC)
    assert r["excluidos"] == [2023] and (r["anoIni"], r["anoFim"], r["anos"]) == (2022, 2026, 4)
    # 7,75 -> 74,33 em 4 anos = 75,98% a.a.; P/L 10,47 ÷ 75,98 = 0,14
    assert round(r["crescimento"], 2) == 75.98 and round(r["peg"], 2) == 0.14
    assert r["ciclica"] and r["avisos"][0] == "Prejuízo em 2023 excluído da conta"
    assert "Lucro caiu 91% em 2024" in r["avisos"] and any("acima de 50%" in a for a in r["avisos"])
    assert veredito(r["peg"], 30.0, "ok", ciclica=r["ciclica"])["cor"] != "verde"


def test_dois_anos_de_prejuizo_nao_calcula():
    r = peg_realizado(10.0, [(2021, 2.0), (2022, -1.0), (2023, 1.5), (2024, -0.5), (2025, 3.0)])
    assert r["peg"] is None and r["excluidos"] == [2022, 2024]
    assert r["motivo"] == "Prejuízo em 2022 e 2024 no período (mais de 1 ano): crescimento do lucro não se calcula"


def test_prejuizo_excluido_deixando_menos_de_3_anos():
    r = peg_realizado(10.0, [(2024, -1.0), (2025, 2.0), (2026, 2.4)])
    assert r["peg"] is None and r["motivo"] == "Menos de 3 anos com lucro no período"


def test_queda_forte_gera_aviso_de_ciclica_mas_calcula():
    r = peg_realizado(8.0, [(2021, 2.0), (2022, 3.0), (2023, 1.8), (2024, 2.6), (2025, 3.2)])
    assert r["peg"] is not None and r["ciclica"]
    assert r["avisos"] == ["Lucro caiu 40% em 2023"]


def test_base_quase_zero_nao_vira_peg():
    r = peg_realizado(10.47, [(2024, 0.70), (2025, 7.59), (2026, 74.33)])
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
    for trecho in ("PEG (lucro realizado)", "Crescimento passado não garante crescimento futuro."):
        assert trecho in js
    assert "pegYahoo" not in js and "PEG (Yahoo)" not in js and "PEG do Futuro" not in js
    assert "L.pegFuturo)" not in js and "d.lynch.pegFuturo)" not in js   # o antigo, do consenso do Yahoo


def test_aba_crescimento_abre_sem_peg_e_so_fecha_sem_lucro():
    # pedido do usuário (24/12/2026, SNDK): sem PEG a aba abre com o motivo; só fecha sem P/L e sem LPA
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "if (modo === 'lynch' && !crescimentoOk) modo = 'graham';" in js
    assert "const crescimentoOk = temNum(d.pl) || temNum(d.lpa);" in js
    assert "b.disabled = true" in js and "if (b.disabled) return;" in js
    assert "Sem PEG${P.motivo ? `: ${P.motivo}` : ''}." in js
    # a escolha salva não é apagada (o próximo ticker com PEG abre em Crescimento)
    trecho = js.split("const crescimentoOk")[1].split("let aoMudarModo")[0]
    assert "sessionStorage.setItem" not in trecho
    # 2ª metade segue a mesma regra, com o mesmo dado
    from pathlib import Path
    fundo = (Path(__file__).resolve().parents[1] / "tela" / "detalhe_fundo.js").read_text(encoding="utf-8")
    assert "modoInicial === 'lynch' && !crescimentoOk" in fundo
    html = (Path(__file__).resolve().parents[1] / "tela" / "detalhe.html").read_text(encoding="utf-8")
    assert 'id="modo-aviso" hidden' in html


# ------------------------------------------------------------ guidance oficial do próximo ano
from tela.modos import guidance_proximo_ano  # noqa: E402

G_GAAP = {"lpa": 6.6, "lucroTipo": "LPA contábil (GAAP)", "periodo": "FY2026", "porLpa": True,
          "fonte": "Empresa X, 8-K", "data": "01/02/2026"}
REAL = [(2021, 4.0), (2022, 4.4), (2023, 4.9), (2024, 5.4), (2025, 5.86)]


def test_guidance_contabil_do_proximo_ano_entra_como_ultimo_ponto():
    ponto, info, motivo = guidance_proximo_ano(G_GAAP, 2025)
    assert ponto == (2026, 6.6) and motivo == "" and info["fonte"] == "Empresa X, 8-K, 01/02/2026"
    r = peg_realizado(20.0, REAL, ponto)
    # janela continua com 5 pontos: 2022 -> 2026 (guidance); 4,4 -> 6,6 em 4 anos = 10,67% a.a.
    assert (r["anoIni"], r["anoFim"], r["comGuidance"]) == (2022, 2026, True)
    assert round(r["crescimento"], 2) == 10.67 and round(r["peg"], 2) == 1.87


@pytest.mark.parametrize("muda, trecho", [
    ({"lucroTipo": "LPA ajustado"}, "só guidance contábil/GAAP"),
    ({"lucroTipo": "LPA ajustado (não-GAAP)"}, "só guidance contábil/GAAP"),
    ({"lucroTipo": "lucro líquido"}, "só guidance contábil/GAAP"),        # tipo não dito: trava
    ({"periodo": ""}, "sem ano fiscal"),
    ({"periodo": "FY2027"}, "não do próximo ano fiscal (2026)"),
    ({"porLpa": False, "acoesFonte": "Yahoo Finance", "lucroTipo": "lucro líquido contábil"}, "ações do Yahoo"),
    ({"lpa": -1.0}, "sem lucro por ação positivo"),
])
def test_guidance_que_nao_entra_diz_o_motivo(muda, trecho):
    ponto, info, motivo = guidance_proximo_ano({**G_GAAP, **muda}, 2025)
    assert ponto is None and info is None and trecho in motivo


def test_guidance_nao_entra_quando_nao_e_o_ano_seguinte_mesmo_se_passado_direto():
    r = peg_realizado(20.0, REAL, (2027, 9.0))
    assert r["comGuidance"] is False and r["anoFim"] == 2025


def test_modo_lynch_usa_guidance_e_mostra_fonte():
    d = _d(REAL)
    L = modo_lynch(d, 20.0, {"status": "ok"}, lpa_fonte=PL_SEC, guidance=G_GAAP)
    P = L["pegRealizado"]
    assert P["comGuidance"] and P["guidance"]["ano"] == 2026 and P["guidanceMotivo"] == ""
    L2 = modo_lynch(d, 20.0, {"status": "ok"}, lpa_fonte=PL_SEC, guidance={**G_GAAP, "lucroTipo": "LPA ajustado"})
    assert L2["pegRealizado"]["guidance"] is None and L2["pegRealizado"]["anoFim"] == 2025
    assert "não entra" in L2["pegRealizado"]["guidanceMotivo"]


def test_b3_sem_historico_cvm_fica_sem_peg_mesmo_com_guidance():
    # B3 (ex. BBAS3): guidance oficial existe, mas o app não tem LPA anual oficial da CVM
    d = {"info": {}, "lpa_anual": _serie([(2023, 5.0), (2024, 6.0), (2025, 6.5)]), "receita_anual": None,
         "est_lucro": None, "est_receita": None, "est_cresc": None}          # série do Yahoo, sem fonte oficial
    g_bb = {"lpa": 1.75, "lucroTipo": "lucro líquido ajustado", "periodo": "", "porLpa": False,
            "acoesFonte": "Yahoo Finance", "fonte": "Banco do Brasil, Fato Relevante", "data": "11/11/2026"}
    L = modo_lynch(d, 8.0, {"status": "ok"}, lpa_fonte="BB, Análise do Desempenho", guidance=g_bb)
    assert L["pegRealizado"]["peg"] is None and "CVM" in L["pegRealizado"]["motivo"]
    assert L["veredito"]["titulo"] == "Sem PEG"   # a aba abre com o motivo


def test_peg_de_lucro_oscilante_tem_aviso_curto_e_sem_cor():
    """27/12/2026 (print da MU: PEG 0,09 em verde com prejuízo em 2023): o aviso existia no Python e não chegava à tela."""
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert peg_realizado(10.47, MU_SEC)["oscilou"] == "prejuízo em 2023"
    assert "', fora da conta' : ''}: o PEG muda conforme o ano em que a conta começa." in js and "${notaOscilou}" in js
    assert "P.oscilou ? 'inherit' : corPeg(P.peg)" in js


def test_aba_crescimento_so_informa_sem_juizo():
    """Pedido do usuário (16/12/2026): a aba Crescimento não dá indicação de compra ou não compra."""
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    for proibido in ("Lynch aprova", "Lynch não compra", "Lynch fica de olho", "não compra",
                     "Crescimento aprovado", "Fica de olho", "L.veredito", "d.lynch.veredito"):
        assert proibido not in js, proibido
    # pedido do usuário (16/12/2026): crescimento no topo (Nx e % ao ano) com a explicação logo abaixo
    assert "Crescimento do lucro" in js and "'Crescimento ao ano'" in js
    # pedido do usuário: sem o texto de explicação, só os dados; sem PEG, só o motivo
    assert "Como é calculado" not in js and "Sem PEG${P.motivo ? `: ${P.motivo}` : ''}." in js


def test_serie_do_peg_vai_inteira_para_a_tela():
    r = peg_realizado(10.47, MU_SEC)
    assert [x["ano"] for x in r["serie"]] == [2022, 2023, 2024, 2025, 2026]
    assert [x["ano"] for x in r["serie"] if x["excluido"]] == [2023]
    r2 = peg_realizado(20.0, REAL, (2026, 6.6))
    assert r2["serie"][-1] == {"ano": 2026, "lpa": 6.6, "guidance": True, "excluido": False}


def test_cor_do_peg_e_lista_de_anos_na_tela():
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "x < 1 ? 'var(--verde)' : x > 1 ? 'var(--vermelho)' : 'inherit'" in js
    # os anos viraram o gráfico nativo "Ano a ano" (27/12/2026); o card grande do PEG saiu
    assert ">Passado<" not in js and "Média dos últimos" not in js
    assert "PEG (lucro realizado)</span>${tem(P.peg)" not in js


def test_indicadores_dizem_sec_para_empresa_dos_eua():
    """Achado do usuário (NVDA, 16/12/2026): "Lucro líquido (12 meses) - declarado na CVM" e
    "LPA básico" numa empresa dos EUA, com dado da SEC e LPA diluído."""
    from pathlib import Path
    js = (Path(__file__).resolve().parents[1] / "tela" / "detalhe_fundo.js").read_text(encoding="utf-8")
    assert "const orgao = temFixosOficiais && /SEC/.test(d.dadosFixos.fonteOficial || '') ? 'SEC' : 'CVM';" in js
    assert "'declarado na CVM'" not in js and "'Declarado (CVM)'" not in js and "LPA básico" not in js
    assert "Cotação: ${d.fonte}" in js
