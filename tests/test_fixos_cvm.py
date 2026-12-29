"""Robô dos dados fixos da B3 pelas tabelas ITR/DFP da CVM (23/12/2026)."""
import datetime as dt
import io
import json
import zipfile

import pytest

import utils.dados_fixos as df
import utils.fixos_cvm as fx
from utils.revisao_pr import revisar

HOJE = dt.date(2026, 12, 23)
SEM_SPLIT = {"acoes": 1e9, "desdobramentos": []}
CNPJ = "11.111.111/0001-11"
FINS = ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]


def _emp(**muda):
    """Lucro: 4T25 = 400 - 300 = 100; 1T26 110; 2T26 120; 3T26 130 (milhões). 1 bi de ações, LPA 9m 0,36."""
    M = 1e6
    lucro = {("2025-01-01", "2025-09-30"): 300, ("2025-01-01", "2025-12-31"): 400, ("2026-01-01", "2026-03-31"): 110,
             ("2026-04-01", "2026-06-30"): 120, ("2026-01-01", "2026-06-30"): 230, ("2026-07-01", "2026-09-30"): 130,
             ("2026-01-01", "2026-09-30"): 360}
    dre = {("lucro", *k): (1, v * M) for k, v in lucro.items()}
    e = {"banco": False, "dre": {"con": dict(dre), "ind": dict(dre)},
         "pl": {"con": {**{("total", f): (1, 2100 * M) for f in FINS}, **{("minoria", f): (1, 100 * M) for f in FINS}},
                "ind": {("total", f): (1, 2000 * M) for f in FINS}},
         "lpa": {("2026-01-01", "2026-09-30", "3.99.01.01"): (1, 0.36)}, "acoes": {"2026-09-30": (1, 1e9)},
         "links": {f: (1, (f"https://www.rad.cvm.gov.br/x?d={f}", "2026-11-10")) for f in FINS}}
    return {**e, **muda}


def test_soma_4_trimestres_com_o_4o_por_diferenca():
    r = fx.montar("AAAA3", _emp(), HOJE, yahoo=SEM_SPLIT)
    assert [(q["tri"], q["lucro"] / 1e6) for q in r["trimestres"]] == [("4T25", 100), ("1T26", 110), ("2T26", 120), ("3T26", 130)]
    assert (r["lucro_12m"], r["patrimonio_liquido"], r["acoes_total"]) == (460e6, 2000e6, 1e9)
    assert r["dividendo_12m"] is None and r["dividendo_motivo"] and r["origem"] == fx.ORIGEM
    assert all(q["url"].startswith("https://www.rad.cvm.gov.br/") for q in r["trimestres"]) and len(r["patrimonio_trimestres"]) == 4


def test_linha_da_controladora_zerada_nao_e_lucro_zero():
    """Casos reais: CXSE3 (2T26), SBSP3 (4T25 e 1T26) e AXIA3 (9M25) vêm com zero no consolidado."""
    e = _emp()
    for k in (("lucro", "2026-04-01", "2026-06-30"), ("lucro", "2025-01-01", "2025-09-30")):
        e["dre"]["con"][k] = (1, 0.0)
    assert fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)["lucro_12m"] == 460e6
    e["dre"]["ind"] = {}                                         # sem o individual: não grava, nunca soma zero
    with pytest.raises(fx.Fora):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)


def test_trimestres_tem_que_somar_o_acumulado():
    e = _emp()
    e["dre"]["con"][("lucro", "2026-04-01", "2026-06-30")] = (1, 12e6)
    with pytest.raises(fx.Fora, match="acumulado"):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)


@pytest.mark.parametrize("informado,lpas,yahoo,esperado", [
    (1e9, [0.36], None, 1e9),
    (1e6, [0.36], None, 1e9),              # informado em milhares (ABEV3, VALE3, ITSA4...)
    (1e6, [], 1.1e9, 1e9),                 # empresa que não preenche o LPA
])
def test_escala_das_acoes(informado, lpas, yahoo, esperado):
    assert fx.escala_das_acoes(informado, 360e6, lpas, yahoo)[0] == esperado


@pytest.mark.parametrize("informado,lpas,yahoo", [(1e9, [0.72], 1e9), (1e9, [], None), (0, [0.36], 1e9), (1e9, [], 50e9)])
def test_escala_sem_prova_nao_grava(informado, lpas, yahoo):
    with pytest.raises(fx.Fora):
        fx.escala_das_acoes(informado, 360e6, lpas, yahoo)


@pytest.mark.parametrize("muda,yahoo,motivo", [
    ({"banco": True}, SEM_SPLIT, "banco"),
    ({}, {}, "desdobramento"),
    ({}, {"acoes": 1e9, "desdobramentos": ["2026-11-20"]}, "depois do balanço"),
    ({"links": {}}, SEM_SPLIT, "link"),
])
def test_travas_que_deixam_fora(muda, yahoo, motivo):
    with pytest.raises(fx.Fora, match=motivo):
        fx.montar("AAAA3", _emp(**muda), HOJE, yahoo=yahoo)


def test_descontinuada_patrimonio_divergente_e_contabil_diferente_ficam_fora():
    e = _emp()
    e["dre"]["con"][("desc", "2026-07-01", "2026-09-30")] = (1, 5e6)
    with pytest.raises(fx.Fora, match="descontinuadas"):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)
    e = _emp()
    e["pl"]["ind"][("total", "2026-09-30")] = (1, 900e6)
    with pytest.raises(fx.Fora, match="não batem"):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)
    with pytest.raises(fx.Fora, match="contábil salvo"):
        fx.montar("AAAA3", _emp(), HOJE, yahoo=SEM_SPLIT, contabil={"lucro_12m": 500e6, "acoes": 1e9})
    assert fx.montar("AAAA3", _emp(), HOJE, yahoo=SEM_SPLIT, contabil={"lucro_12m": 460e6, "acoes": 1.02e9})["acoes_total"] == 1.02e9


# ------------------------------------------------------------ leitura dos arquivos e robô
def _zip(**csvs):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for nome, linhas in csvs.items():
            z.writestr(nome + ".csv", "\n".join(";".join(map(str, x)) for x in linhas).encode("latin-1"))
    return b.getvalue()


def _baixar(url):
    cab = ["CNPJ_CIA", "DT_REFER", "VERSAO", "DENOM_CIA", "ESCALA_MOEDA", "ORDEM_EXERC", "DT_INI_EXERC", "DT_FIM_EXERC", "CD_CONTA", "DS_CONTA", "VL_CONTA"]
    def dre(ref, ini, fim, v, versao=1, ordem="ÚLTIMO"):
        return [CNPJ, ref, versao, "AAAA", "MIL", ordem, ini, fim, "3.11.01", "Atribuído a Sócios da Empresa Controladora", v]
    if "fca" in url and "2026" in url:
        return _zip(fca_cia_aberta_valor_mobiliario_2026=[["CNPJ_Companhia", "Codigo_Negociacao"], [CNPJ, "AAAA3"]])
    if "itr" in url and "2026" in url:
        return _zip(
            itr_cia_aberta_2026=[["CNPJ_CIA", "DT_REFER", "VERSAO", "LINK_DOC", "DT_RECEB"]]
            + [[CNPJ, f, 1, "http://www.rad.cvm.gov.br/x", "2026-11-10"] for f in FINS[2:]],
            itr_cia_aberta_composicao_capital_2026=[["CNPJ_CIA", "DT_REFER", "VERSAO", "QT_ACAO_TOTAL_CAP_INTEGR"], [CNPJ, FINS[4], 1, 1000000]],
            itr_cia_aberta_DRE_con_2026=[cab, dre(FINS[2], "2026-01-01", FINS[2], 999999), dre(FINS[2], "2026-01-01", FINS[2], 110000, 2),
                                         dre(FINS[3], "2026-04-01", FINS[3], 120000), dre(FINS[4], "2026-07-01", FINS[4], 130000),
                                         dre(FINS[4], "2026-01-01", FINS[4], 360000), dre(FINS[4], "2025-01-01", FINS[0], 1, 1, "PENÚLTIMO"),
                                         [CNPJ, FINS[4], 1, "AAAA", "MIL", "ÚLTIMO", "2026-01-01", FINS[4], "3.99.01.01", "ON", 0.36]],
            itr_cia_aberta_BPP_con_2026=[cab, [CNPJ, FINS[4], 1, "AAAA", "MIL", "ÚLTIMO", "", FINS[4], "2.03", "Patrimônio Líquido Consolidado", 2100000],
                                         [CNPJ, FINS[4], 1, "AAAA", "MIL", "ÚLTIMO", "", FINS[4], "2.03.09", "Participação dos Acionistas Não Controladores", 100000]])
    if "itr" in url and "2025" in url:
        return _zip(itr_cia_aberta_DRE_con_2025=[cab, dre(FINS[0], "2025-01-01", FINS[0], 300000)])
    if "dfp" in url and "2025" in url:
        return _zip(dfp_cia_aberta_2025=[["CNPJ_CIA", "DT_REFER", "VERSAO", "LINK_DOC", "DT_RECEB"], [CNPJ, FINS[1], 1, "http://www.rad.cvm.gov.br/y", "2026-02-20"]],
                    dfp_cia_aberta_DRE_con_2025=[cab, dre(FINS[1], "2025-01-01", FINS[1], 400000)])
    return None


def _rodar(tabela, tickers=("AAAA3",)):
    return fx.atualizar(list(tickers), HOJE, tabela, baixar=_baixar, yahoo=lambda t: SEM_SPLIT, contabeis={}, usd={})


def test_le_os_arquivos_em_milhares_e_vale_a_ultima_versao():
    nova, rel = _rodar({})
    r = nova["AAAA3"]
    assert rel["gravados"] == ["AAAA3"] and (r["lucro_12m"], r["acoes_total"], r["patrimonio_liquido"]) == (460e6, 1e9, 2000e6)
    assert "AAAA3" in fx.relatorio(rel, nova) and revisar({}, nova, arquivo="dados_fixos.json")["passou"]
    assert _rodar(nova)[1]["gravados"] == []                     # rodar de novo não muda nada


def test_nao_mexe_no_que_foi_preenchido_por_outra_via_nem_grava_unit():
    manual = {"AAAA3": {"lucro_12m": 1.0}}
    nova, rel = _rodar(manual, ("AAAA3", "BBBB11", "CCCC34", "DDDD3"))
    assert nova == manual and rel["gravados"] == [] and set(rel["fora"]) == {"BBBB11", "CCCC34", "DDDD3"}


def test_trimestre_novo_nao_e_regressao_e_mesmo_balanco_continua_travado():
    a = {"X": {"data_ultimo_balanco": "30/06/2026", "lucro_12m": 1.0, "url": "u"}}
    assert revisar(a, {"X": {"data_ultimo_balanco": "30/09/2026", "lucro_12m": 2.0, "url": "u"}})["passou"]
    assert not revisar(a, {"X": {"data_ultimo_balanco": "30/06/2026", "lucro_12m": 2.0, "url": "u"}})["passou"]


# ------------------------------------------------------------ tela
def test_tela_acha_o_ticker_com_sufixo_e_nao_le_pdf_na_hora(tmp_path, monkeypatch):
    monkeypatch.setattr(df, "ARQ", tmp_path / "d.json")
    df.ARQ.write_text(json.dumps({"AAAA3": {"lucro_12m": 1.0, "origem": fx.ORIGEM}, "BBAS3": {"data_ultimo_balanco": "30/06/2026"}}))
    r = df.obter("AAAA3.SA", HOJE, None, buscar_br=df.sem_busca_na_tela, buscar_data_mais_recente=lambda: pytest.fail("não consulta"))
    assert r["status"] == "ok" and r["lucro_12m"] == 1.0
    assert df.obter("ZZZZ3.SA", HOJE, None, buscar_br=df.sem_busca_na_tela)["status"] == "nao_encontrado"
    vistos = []
    monkeypatch.setattr(df, "_data_mais_recente", lambda t, h: vistos.append(t) or "30/09/2026")
    assert "Balanço novo" in df.obter("BBAS3.SA", HOJE, None)["avisoBalancoNovo"] and vistos == ["BBAS3"]


def test_dy_continua_sobre_o_pago_so_para_o_registro_das_tabelas():
    """Sem isto, as empresas preenchidas pelo robô perderiam o DY que já aparecia na tela."""
    from tela.dados import dados_fixos_tela
    from tela.montagem_js import js_da_tela
    reg = fx.montar("AAAA3", _emp(), HOJE, yahoo=SEM_SPLIT)
    d = dados_fixos_tela({"status": "ok", "ticker": "AAAA3", **reg}, 10.0)
    assert d["dividendoForaDaFonte"] is True and d["payout"] is None and d["dy"] is None
    assert (d["vpa"], d["pvp"], round(d["roe"], 2)) == (2.0, 5.0, 0.23)
    outro = {k: v for k, v in reg.items() if k != "origem"}
    assert dados_fixos_tela({"status": "ok", "ticker": "AAAA3", **outro}, 10.0)["dividendoForaDaFonte"] is False
    for tela in ("detalhe", "detalhe_fundo"):
        assert "!d.dadosFixos.dividendoForaDaFonte" in js_da_tela(tela)


# ------------------------------------------------------------ 9 ações que ficavam no Yahoo (24/12/2026)
@pytest.mark.parametrize("texto,esperado", [
    ("1 ação ordinária e 4 ações preferenciais", (1, 4)), ("1 ON E 2 PN", (1, 2)), ("1 ON e 4 PN", (1, 4)), ("1 KLBN3 + 4 KLBN4", (1, 4)),
    ("", None), ("unit", None), ("1 ON", None),
])
def test_composicao_da_unit_do_cadastro_da_cvm(texto, esperado):
    assert fx.composicao_da_unit(texto) == esperado


def _unit(pn, **muda):
    ini, fim = "2026-01-01", FINS[4]
    return _emp(classes={fim: (1, (0.2e9, 0.8e9))}, lpa_classe={(ini, fim, "ON"): (1, 0.36), (ini, fim, "PN"): (1, pn)}, **muda)


def test_unit_fica_na_base_da_cotacao():
    r = fx.montar("AAAA11", _unit(0.36), HOJE, yahoo=SEM_SPLIT, unit=(1, 4))
    assert (r["acoes_total"], r["acoes_emitidas"], r["acoes_por_unit"], r["lucro_por_papel_fator"]) == (0.2e9, 1e9, 5, 1.0)
    assert r["lucro_12m"] == 460e6 and r["unit"] == "AAAA11 é uma unit: 1 ON + 4 PN"
    assert df.calcular_indicadores(r, 23.0)["pl"] == pytest.approx(10.0)          # 460 mi ÷ 200 mi de units = 2,30


def test_unit_com_pn_que_recebe_10_por_cento_a_mais():
    """SAPR11: lucro da unit = 1 ON + 4 PN, e não 5 vezes a média das ações."""
    r = fx.montar("AAAA11", _unit(0.396), HOJE, yahoo=SEM_SPLIT, unit=(1, 4))
    on = 460e6 / (0.2e9 + 1.1 * 0.8e9)
    lucro_unit = df.calcular_indicadores(r, 10.0)["lpa"]
    assert lucro_unit == pytest.approx(on * (1 + 4 * 1.1), rel=1e-5) and "10% a mais" in r["unit"]
    from tela.dados import lucro_12m_cvm
    import pandas as pd
    assert lucro_12m_cvm(r, pd.DataFrame(), HOJE)["lpa_12m"] == pytest.approx(lucro_unit, abs=1e-4)      # a tela e os Indicadores: um LPA só


def test_unit_sem_prova_nao_grava():
    with pytest.raises(fx.Fora, match="proporção"):
        fx.montar("AAAA11", _unit(0.72), HOJE, yahoo=SEM_SPLIT, unit=(1, 4))
    with pytest.raises(fx.Fora, match="ON e PN"):
        fx.montar("AAAA11", {**_unit(0.36), "classes": {}}, HOJE, yahoo=SEM_SPLIT, unit=(1, 4))
    with pytest.raises(fx.Fora, match="escala"):                                  # nas units o Yahoo conta units, não ações
        fx.montar("AAAA11", {**_unit(0.36), "lpa": {}}, HOJE, yahoo=SEM_SPLIT, unit=(1, 4))


def test_operacao_encerrada_antes_dos_4_trimestres_nao_barra():
    """CPLE3: 18,9 mi no 3T25, repetidos no ano; o 4º tri dá zero por diferença."""
    e = _emp()
    e["dre"]["con"].update({("desc", "2025-01-01", FINS[0]): (1, 18.9e6), ("desc", "2025-01-01", FINS[1]): (1, 18.9e6)})
    assert fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)["lucro_12m"] == 460e6
    e["dre"]["con"][("desc", "2025-01-01", FINS[1])] = (1, 30e6)                   # o 4º tri tem valor: continua fora
    with pytest.raises(fx.Fora, match="descontinuadas"):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)


def test_periodo_que_falta_no_consolidado_vem_do_individual_so_se_forem_iguais():
    """TIMS3: o consolidado não traz 2025; ENEV3: consolidado e individual têm lucros diferentes."""
    e = _emp()
    del e["dre"]["con"][("lucro", "2025-01-01", "2025-09-30")]
    assert fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)["lucro_12m"] == 460e6
    e["dre"]["ind"][("lucro", "2026-07-01", "2026-09-30")] = (1, 150e6)
    with pytest.raises(fx.Fora, match="4 trimestres"):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)


# ------------------------------------------------------------ operações que continuam (24/12/2026)
def _com_descontinuada(anual=40e6, nove=30e6, nove_2026=9e6):
    """4T25: 40 - 30 (9 meses reapresentados) = 10; 1T26 a 3T26: 2, 3 e 4."""
    e, a = _emp(), "2025-01-01"
    for base in ("con", "ind"):
        e["dre"][base].update({("desc", a, "2025-12-31"): (1, anual), ("desc", "2026-01-01", "2026-03-31"): (1, 2e6),
                               ("desc", "2026-04-01", "2026-06-30"): (1, 3e6), ("desc", "2026-07-01", "2026-09-30"): (1, 4e6),
                               ("desc", "2026-01-01", "2026-09-30"): (1, nove_2026)})
    e["desc_antes"] = {b: {(a, "2025-09-30"): (1, nove)} for b in ("con", "ind")} if nove is not None else {"con": {}, "ind": {}}
    return e


def test_lucro_so_das_operacoes_que_continuam(monkeypatch):
    monkeypatch.setitem(fx.CONTINUAS, "AAAA3", (2025, "aeroportos"))
    cheio, r = fx.montar("AAAA3", _emp(), HOJE, yahoo=SEM_SPLIT), fx.montar("AAAA3", _com_descontinuada(), HOJE, yahoo=SEM_SPLIT)
    assert (r["lucro_12m"], r["descontinuado_12m"], r["descontinuado_o_que"]) == (cheio["lucro_12m"] - 19e6, 19e6, "aeroportos")
    assert [a["lucro"] - b["lucro"] for a, b in zip(cheio["trimestres"], r["trimestres"])] == [10e6, 2e6, 3e6, 4e6]
    assert "descontinuado_12m" not in cheio


def test_empresa_sem_conferencia_das_notas_continua_fora():
    with pytest.raises(fx.Fora, match="descontinuadas"):
        fx.montar("AAAA3", _com_descontinuada(), HOJE, yahoo=SEM_SPLIT)


@pytest.mark.parametrize("muda,motivo", [({"nove": None}, "4º trimestre"), ({"anual": 0.0}, "4º trimestre"), ({"nove_2026": 90e6}, "não somam")])
def test_separacao_incompleta_nao_grava(monkeypatch, muda, motivo):
    """RADL3 e ENEV3: o anual de 2025 não separa o negócio que só foi posto à venda em 2026."""
    monkeypatch.setitem(fx.CONTINUAS, "AAAA3", (2025, "aeroportos"))
    with pytest.raises(fx.Fora, match=motivo):
        fx.montar("AAAA3", _com_descontinuada(**muda), HOJE, yahoo=SEM_SPLIT)


def test_outro_ano_ou_parte_da_controladora_sem_prova(monkeypatch):
    monkeypatch.setitem(fx.CONTINUAS, "AAAA3", (2024, "aeroportos"))
    with pytest.raises(fx.Fora, match="descontinuadas"):
        fx.montar("AAAA3", _com_descontinuada(), HOJE, yahoo=SEM_SPLIT)
    monkeypatch.setitem(fx.CONTINUAS, "AAAA3", (2025, "aeroportos"))
    e = _com_descontinuada()
    e["dre"]["con"][("desc", "2026-07-01", "2026-09-30")] = e["dre"]["con"][("desc", "2026-01-01", "2026-09-30")] = (1, 50e6)
    e["dre"]["con"][("desc", "2026-01-01", "2026-09-30")] = (1, 55e6)
    e["dre"]["ind"][("desc", "2026-07-01", "2026-09-30")] = (1, 0.0)
    e["dre"]["ind"][("desc", "2026-01-01", "2026-09-30")] = (1, 5e6)
    with pytest.raises(fx.Fora, match="controladora"):
        fx.montar("AAAA3", e, HOJE, yahoo=SEM_SPLIT)


def test_sinal_trocado_no_consolidado_vale_o_individual():
    k = ("lucro", "2026-01-01", "2026-03-31")
    assert fx._completar_com_individual({k: 329.0}, {k: -329.0}) == {k: -329.0}
    assert fx._completar_com_individual({k: 329.0}, {k: -100.0})[k] == 329.0


def _duas_classes(ticker, lpa_classe):
    fim = FINS[4]
    e = _emp(classes={fim: (1, (0.5e9, 0.5e9))}, lpa_classe={(i, f, c): (1, v) for (i, f, c), v in lpa_classe.items()})
    return fx.montar(ticker, e, HOJE, yahoo=SEM_SPLIT)


def test_pn_avulsa_que_recebe_10_por_cento_a_mais():
    """BRAP4 e USIM5 (29/12/2026): o LPA é o do papel; o total de ações não muda."""
    lpa = {("2026-01-01", FINS[4], "ON"): 1.0, ("2026-01-01", FINS[4], "PN"): 1.1}
    pn, on = _duas_classes("AAAA4", lpa), _duas_classes("AAAA3", lpa)
    por_on = 460e6 / (0.5e9 + 1.1 * 0.5e9)
    assert df.calcular_indicadores(pn, 10.0)["lpa"] == pytest.approx(por_on * 1.1, rel=1e-5) and pn["acoes_total"] == 1e9
    assert df.calcular_indicadores(on, 10.0)["lpa"] == pytest.approx(por_on, rel=1e-5) and "10% a mais" in pn["papel"]


def test_proporcao_vale_so_no_ultimo_balanco():
    """AXIA3: as PN de 10% acabaram em 2026; a classe que ficou recebe igual à ON."""
    antigo = {("2025-01-01", "2025-03-31", "ON"): 1.0, ("2025-01-01", "2025-03-31", "PNA"): 1.1, ("2025-01-01", "2025-03-31", "PNB"): 1.1}
    assert "lucro_por_papel_fator" not in _duas_classes("AAAA3", {**antigo, ("2026-01-01", FINS[4], "ON"): 1.0, ("2026-01-01", FINS[4], "PNC"): 1.0})
    assert "lucro_por_papel_fator" not in _duas_classes("AAAA3", antigo)


def test_bradesco_bate_com_o_lucro_por_acao_do_itr():
    """9 meses de 2026, balanço individual: lucro de R$ 19.188.782 mil; a CVM traz ON 1,73 e PN 1,90."""
    cfg = {"BBDC4": {"classes": {"on": 5303870781, "pn": 5288141247, "pn_sobre_on": 1.1}}}
    cfg["BBDC3"] = cfg["BBDC4"]
    media = 19188782e3 / (5303870781 + 5288141247)
    assert round(media * df.fator_do_contabil("BBDC4.SA", cfg), 2) == 1.90 and round(media * df.fator_do_contabil("BBDC3", cfg), 2) == 1.73
    assert df.fator_do_contabil("PETR4", cfg) is None and df.fator_do_contabil(None, cfg) is None
