"""Lucro por ação de cada ano da B3 pelas DFPs da CVM (23/12/2026). Casos reais citados em cada teste."""
import datetime as dt

import pytest

import utils.lucro_anual_cvm as la
from utils.fixos_cvm import Fora
from utils.revisao_pr import revisar

HOJE = dt.date(2026, 12, 23)
MI = 1e6


def _p(ano, lpa, lucro, fim="12-31", classe="ON"):
    return {"ini": f"{ano}-01-01", "fim": f"{ano}-{fim}", "lpa": {("con", classe): lpa} if lpa is not None else {},
            "lucro": {"con": lucro * MI}, "desc": 0.0}


def _dfp(serie, classe="ON"):
    """serie = {ano: (LPA no próprio documento, LPA do ano anterior repetido, lucro, lucro anterior)}"""
    return {f"{a}-12-31": {"versao": 1, "link": f"https://www.rad.cvm.gov.br/x?d={a}", "ult": _p(a, u, lu, classe=classe),
                           "pen": _p(a - 1, p, lp, classe=classe)} for a, (u, p, lu, lp) in serie.items()}


def _itr(lpa25=0.75, lucro25=750, lpa25_novo=None, classe="ON"):
    """9 meses de 2025, no ITR de 2025 e repetido no de 2026."""
    novo = lpa25 if lpa25_novo is None else lpa25_novo
    return {"2025-09-30": {"ult": _p(2025, lpa25, lucro25, "09-30", classe), "pen": {}},
            "2026-09-30": {"ult": _p(2026, 1.0, 1000, "09-30", classe), "pen": _p(2025, novo, lucro25, "09-30", classe)}}


# 1 bilhão de ações; lucro 800, 900, 1.000 milhões
BASE = {2023: (0.80, 0.70, 800, 700), 2024: (0.90, 0.80, 900, 800), 2025: (1.00, 0.90, 1000, 900)}
YAHOO = {"acoes": 1e9, "desdobramentos": {}}


def _anos(r):
    return {a["ano"]: round(a["lpa"], 4) for a in r["anos"]}


def test_serie_simples_com_documento_e_link_de_cada_ano():
    r = la.montar("AAAA3", _dfp(BASE), _itr(), HOJE, yahoo=YAHOO)
    assert _anos(r) == {2023: 0.8, 2024: 0.9, 2025: 1.0}
    assert [(a["documento"], a["url"][-4:]) for a in r["anos"]] == [("DFP 2024", "2024"), ("DFP 2025", "2025"), ("DFP 2025", "2025")]


def test_desdobramento_so_entra_com_as_duas_provas():
    """BBAS3 2024: 10,50 no documento de 2023 e 5,23 no de 2024, com desdobramento 1:2."""
    s = {**BASE, 2023: (1.60, 1.40, 800, 700)}
    r = la.montar("AAAA3", _dfp({2022: (1.40, 1.2, 700, 600), **s}), _itr(), HOJE, yahoo={**YAHOO, "desdobramentos": {"2024-04-16": 2.0}})
    assert _anos(r) == {2022: 0.7, 2023: 0.8, 2024: 0.9, 2025: 1.0}
    # mesma mudança sem evento conhecido: 2023 e antes ficam de fora
    with pytest.raises(Fora, match="só 2 ano"):
        la.montar("AAAA3", _dfp({2022: (1.40, 1.2, 700, 600), **s}), _itr(), HOJE, yahoo=YAHOO)


def test_dois_documentos_que_se_contradizem_tiram_o_ano():
    """BBDC4 2021: 2,50 num documento e 1,69 no outro, com o mesmo lucro."""
    s = {2021: (0.60, 0.5, 600, 500), 2022: (0.70, 0.40, 700, 600), **BASE}
    r = la.montar("AAAA3", _dfp(s), _itr(), HOJE, yahoo=YAHOO)
    assert min(_anos(r)) == 2022 and "2021" in r["parou_em"]


def test_valor_em_milhares_e_reconhecido():
    """ITUB4 2019 veio como 2780 em vez de 2,78."""
    s = {**BASE, 2024: (900.0, 0.80, 900, 800)}
    assert _anos(la.montar("AAAA3", _dfp(s), _itr(), HOJE, yahoo=YAHOO))[2024] == 0.9


def test_ultimo_ano_precisa_de_segunda_prova():
    """ENEV3 2025 informou 1,00; lucro ÷ ações dá 0,60, e o ITR seguinte confirma 0,60."""
    s = {**BASE, 2025: (1.00, 0.90, 600, 900)}
    with pytest.raises(Fora, match="não bate com o ITR"):
        la.montar("AAAA3", _dfp(s), _itr(0.45, 450), HOJE, yahoo=YAHOO)
    with pytest.raises(Fora, match="segunda prova"):
        la.montar("AAAA3", _dfp(s), {}, HOJE, yahoo=YAHOO)


def test_bonificacao_que_a_empresa_nao_levou_para_a_dfp():
    """CYRE3: o ITR de 2026 refez as ações de 2025 em 17%, sem desdobramento no Yahoo."""
    s = {**BASE, 2025: (0.85, 0.90, 1000, 900)}
    with pytest.raises(Fora, match="sem desdobramento que explique"):
        la.montar("AAAA3", _dfp(s), _itr(0.75, 750, 0.64), HOJE, yahoo={**YAHOO, "acoes": 1.17e9})


def test_desdobramento_depois_da_ultima_dfp():
    y = {"acoes": 2e9, "desdobramentos": {"2026-05-10": 2.0}}
    assert _anos(la.montar("AAAA3", _dfp(BASE), _itr(0.75, 750, 0.375), HOJE, yahoo=y)) == {2023: 0.4, 2024: 0.45, 2025: 0.5}
    with pytest.raises(Fora, match="sem balanço posterior"):
        la.montar("AAAA3", _dfp(BASE), _itr(), HOJE, yahoo={"acoes": 2e9, "desdobramentos": {"2026-11-20": 2.0}})


def test_classe_do_ticker_prejuizo_e_fora():
    dfp = _dfp({2023: (-0.80, 0.70, -800, 700), 2024: (0.90, -0.80, 900, -800), 2025: (1.00, 0.90, 1000, 900)}, "PN")
    assert _anos(la.montar("AAAA4", dfp, _itr(classe="PN"), HOJE, yahoo=YAHOO))[2023] == -0.8
    with pytest.raises(Fora):
        la.montar("AAAA3", dfp, _itr(), HOJE, yahoo=YAHOO)                 # só tem PN: nunca usa a outra classe
    with pytest.raises(Fora, match="unit"):
        la.montar("AAAA11", dfp, _itr(), HOJE, yahoo=YAHOO)
    with pytest.raises(Fora, match="conferir"):
        la.montar("AAAA4", dfp, _itr(), HOJE, yahoo={})


def test_tela_esconde_a_serie_se_houve_desdobramento_depois_de_gravar():
    tab = {"AAAA3": {**la.montar("AAAA3", _dfp(BASE), _itr(), HOJE, yahoo=YAHOO)}}
    anos, fonte = la.anos_para_tela("AAAA3.SA", ["2020-01-01"], tab)
    assert anos == {"2023-12-31": 0.8, "2024-12-31": 0.9, "2025-12-31": 1.0} and "CVM" in fonte
    assert la.anos_para_tela("AAAA3.SA", ["2027-02-01"], tab) == ({}, "")
    assert la.anos_para_tela("ZZZZ3.SA", [], tab) == ({}, "")


def test_arquivo_gravado_passa_nas_travas_e_tem_link_em_cada_ano():
    tab = la.ler()
    assert tab and revisar({}, tab, arquivo="lucro_anual_br.json")["passou"]
    for t, r in tab.items():
        anos = [a["ano"] for a in r["anos"]]
        assert len(anos) >= la.MIN_ANOS and anos == list(range(anos[0], anos[-1] + 1)), t
        assert all(a["url"].startswith("https://www.rad.cvm.gov.br/") for a in r["anos"]), t


def test_trava_pega_ano_alterado_no_mesmo_documento():
    antes = {"AAAA3": la.montar("AAAA3", _dfp(BASE), _itr(), HOJE, yahoo=YAHOO)}
    depois = {"AAAA3": {**antes["AAAA3"], "anos": [{**a, "lpa": 9.0} if a["ano"] == 2024 else a for a in antes["AAAA3"]["anos"]]}}
    v = revisar(antes, depois, arquivo="lucro_anual_br.json")
    assert [x["campo"] for x in v["falhas"]["TRAVA 2 - valor regredido"]] == ["anos.2024.lpa"]
    depois["AAAA3"]["anos"] = [{**a, "documento": "DFP 2026"} for a in depois["AAAA3"]["anos"]]      # documento mais novo
    assert revisar(antes, depois, arquivo="lucro_anual_br.json")["passou"]


def _com_acoes(dfp, acoes):
    for a, q in acoes.items():
        dfp[f"{a}-12-31"]["acoes"] = q
    return dfp


def test_bonificacao_que_a_empresa_nao_levou_para_os_anos_antigos():
    """BRAP4 e KLBN4 (29/12/2026): as ações subiram 10% em 2025 e os anos anteriores ficaram na quantidade velha."""
    s = {2023: (0.80, 0.70, 800, 700), 2024: (0.90, 0.80, 900, 800), 2025: (0.90, 0.90, 990, 900)}
    y = {"acoes": 1.1e9, "desdobramentos": {"2025-06-10": 1.1}}
    acoes = {a: {"ON": q * MI, "PN": 0.0} for a, q in {2023: 1000, 2024: 1000, 2025: 1100}.items()}
    r = la.montar("AAAA3", _com_acoes(_dfp(s), acoes), _itr(0.675, 742.5), HOJE, yahoo=y)
    assert _anos(r) == {2023: 0.7273, 2024: 0.8182, 2025: 0.9}
    assert [a.get("bonificacao") for a in r["anos"]] == [1.1, 1.1, None] and r["anos"][0]["ajuste_acoes"] == 1.1
    anos, fonte = la.anos_para_tela("AAAA3", ["2025-06-10"], {"AAAA3": r})
    assert anos["2024-12-31"] == pytest.approx(0.9 / 1.1, abs=1e-5) and "bonificação" in fonte
    # as mesmas ações sem evento conhecido (emissão nova): nada muda
    r = la.montar("AAAA3", _com_acoes(_dfp(s), acoes), _itr(0.675, 742.5), HOJE, yahoo={**y, "desdobramentos": {}})
    assert _anos(r) == {2023: 0.8, 2024: 0.9, 2025: 0.9} and "bonificacao" not in r["anos"][0]


def test_ano_sem_medida_limpa_segue_o_vizinho_da_mesma_base():
    ev = [("2023-06-13", 1.05)]
    # FLRY3: 2022 teve emissão no fim do ano (0,90) e fica com a base de 2021, porque o evento foi em 2023
    assert la._bonificacao({2021: 0.952, 2022: 0.90, 2023: 1.04, 2024: 1.0}, [2020, 2021, 2022, 2023, 2024], ev) == {
        2020: 1.05, 2021: 1.05, 2022: 1.05, 2023: 1.0, 2024: 1.0}
    # já descontada, ou razão que o evento não explica (CPLE3 0,887): nada muda
    assert set(la._bonificacao({2021: 1.0, 2022: 0.887, 2023: 1.0}, [2021, 2022, 2023], ev).values()) == {1.0}


def test_quantidade_na_classe_do_ticker():
    """BRAP4: a PN ganha 10% a mais, então 1 ON vale 1/1,1 PN; quantidade em milhares também serve."""
    p = {"lpa": {("con", "ON"): 1.0, ("con", "PN"): 1.1}, "lucro": {"con": 320 * MI}}
    assert la._na_classe(p, {"ON": 100.0, "PN": 200.0}, "AAAA4") == pytest.approx(100 / 1.1 + 200)
    docs = {2025: {"ult": p, "acoes": {"ON": 1e5, "PN": 2e5}}}
    assert la._razoes("AAAA4", [{"ano": 2025, "lpa": 1.1}], docs, []) == {2025: pytest.approx(1.0)}


def test_so_o_que_continua_na_empresa(monkeypatch):
    """CPLE3 2021: 1,61 com a Copel Telecom vendida; 1,23 só do que continua. O total fica guardado."""
    dfp = _dfp(BASE)
    p = dfp["2025-12-31"]["pen"]                       # 2024, lido na DFP de 2025
    p["lucro"]["ind"], p["desc_base"] = p["lucro"]["con"], {"con": 300 * MI, "ind": 225 * MI}
    antes = {"AAAA3": la.montar("AAAA3", dfp, _itr(), HOJE, yahoo=YAHOO)}
    assert _anos(antes["AAAA3"])[2024] == 0.9           # fora da lista: nada muda
    monkeypatch.setattr(la, "SO_CONTINUAS", {"AAAA3"})
    r = la.montar("AAAA3", dfp, _itr(), HOJE, yahoo=YAHOO)
    assert _anos(r) == {2023: 0.8, 2024: 0.675, 2025: 1.0}
    assert [a.get("lpa_total") for a in r["anos"]] == [None, 0.9, None]
    assert "do que continua" in la.anos_para_tela("AAAA3", [], {"AAAA3": r})[1]
    # a trava aceita só se o total guardado for o número que já estava aprovado
    assert revisar(antes, {"AAAA3": r}, arquivo="lucro_anual_br.json")["passou"]
    r["anos"][1]["lpa_total"] = 0.95
    assert not revisar(antes, {"AAAA3": r}, arquivo="lucro_anual_br.json")["passou"]


@pytest.mark.parametrize("desc,ind", [({"con": 300 * MI}, 900), ({"con": 300 * MI, "ind": -200 * MI}, 900), ({"con": 300 * MI, "ind": 225 * MI}, 700)])
def test_sem_prova_da_parte_da_controladora_nao_mexe(desc, ind):
    """VALE3 2021 (individual não separa), VALE3 2016 (sinal contrário) e lucro que não é o mesmo nas duas demonstrações."""
    assert la._parte_que_continua({"lucro": {"con": 900 * MI, "ind": ind * MI}, "desc_base": desc}) == 1.0
