import numpy as np
import pandas as pd
import pytest

from calculos import calcular
from tela.dados import _alerta_bancario, _fundamentos_selo, _tendencia_detalhe, series_do_grafico


def _hist():
    idx = pd.bdate_range("2019-01-01", "2026-11-13", tz="America/New_York")
    c = pd.Series(50 * np.exp(np.cumsum(np.random.default_rng(4).normal(0.0006, 0.02, len(idx)))), idx)
    return pd.DataFrame({"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Adj Close": c,
                         "Volume": 1000, "Dividends": 0.0, "Stock Splits": 0.0})


def test_grafico_1a_e_retorno_usam_a_mesma_base():
    """A variação do gráfico em 1A tem de ser igual ao retorno só preço de 1 ano."""
    h = _hist()
    r = calcular(h, None)
    s = series_do_grafico(h, {})["1a"]
    variacao = (s["c"][-1] / s["c"][0] - 1) * 100
    assert variacao == pytest.approx(r.retorno_preco_1a, abs=0.01)


def test_grafico_5a_usa_a_base_do_retorno_de_5_anos():
    h = _hist()
    r = calcular(h, None)
    s = series_do_grafico(h, {})["5a"]
    assert (s["c"][-1] / s["base"] - 1) * 100 == pytest.approx(r.retorno_preco_5a, abs=0.01)


def test_series_sem_intraday_ficam_nulas():
    s = series_do_grafico(_hist(), {"hoje": pd.DataFrame(), "1s": None})
    assert s["hoje"] is None and s["1s"] is None and s["1m"] is None and s["1a"] is not None


def test_consenso_traz_numero_de_analistas_e_faixa():
    from tela.dados import modo_lynch
    est = pd.DataFrame({"avg": [2.0, 176.5], "low": [1.8, 150.0], "high": [2.3, 210.0],
                        "numberOfAnalysts": [20, 28], "growth": [0.1, 1.34]}, index=["0q", "0y"])
    rec = pd.DataFrame({"growth": [0.3], "numberOfAnalysts": [25]}, index=["+1y"])
    d = {"info": {}, "lpa_anual": None, "receita_anual": None, "est_lucro": est,
         "est_receita": rec, "est_cresc": None}
    L = modo_lynch(d, 10.0, {"status": "ok"})
    f = L["futuro"]
    assert (f["lpaEsteAno"], f["lpaBaixa"], f["lpaAlta"], f["analistas"]) == (176.5, 150.0, 210.0, 28)
    assert f["analistasReceita"] == 25 and f["lucroLongo"] is None
    # estimativa de analista nunca vira PEG: sem lucro anual oficial, sem PEG, com o motivo
    assert L["veredito"]["titulo"] == "Sem PEG"
    assert L["pegRealizado"]["peg"] is None and "CVM" in L["veredito"]["motivo"]


def test_consenso_em_outra_moeda_ou_sem_analista_fica_fora():
    """24/12/2026: XP (reais numa cotação em dólar), BABA (yuan) e AVGO (nenhum analista) apareciam como previsão."""
    from tela.dados import modo_lynch
    base = {"info": {}, "lpa_anual": None, "receita_anual": None, "est_receita": None, "est_cresc": None}
    est = lambda moeda, n: pd.DataFrame({"avg": [10.83], "low": [9.0], "high": [12.0], "numberOfAnalysts": [n],     # noqa: E731
                                         "currency": [moeda]}, index=["0y"])
    ler = lambda e, m: modo_lynch({**base, "est_lucro": e}, 10.0, {"status": "ok"}, moeda=m)["futuro"]     # noqa: E731
    assert ler(est("BRL", 8), "USD")["lpaEsteAno"] is None and ler(est("BRL", 8), "USD")["analistas"] is None
    assert ler(est("USD", 0), "USD")["lpaEsteAno"] is None
    assert ler(est("USD", 8), "USD")["lpaEsteAno"] == 10.83 == ler(est("BRL", 1), "BRL")["lpaEsteAno"]


def test_sem_lucro_anual_oficial_diz_o_que_falta():
    from tela.dados import modo_lynch
    d = {"info": {}, "lpa_anual": None, "receita_anual": None, "est_lucro": None,
         "est_receita": None, "est_cresc": None, "lpa_anual_sec_motivo": "SEC sem e-mail configurado"}
    v = modo_lynch(d, 10.0, {"status": "ok"})["veredito"]
    assert v["titulo"] == "Sem PEG" and v["motivo"] == "Sem lucro anual oficial da SEC (SEC sem e-mail configurado)"


def test_faixa_acompanha_o_periodo_do_grafico():
    from tela.dados import faixas_por_periodo
    h = _hist()
    fx = faixas_por_periodo(h, float(h["Close"].iloc[-1]), compra_validada_52=True, quebrou=False,
                            motivo="", simbolo="R$", tendencia="Alta")
    assert set(fx) == {"1a", "5a", "max"}
    hh = h.copy(); hh.index = hh.index.tz_localize(None)
    fim = hh.index[-1]
    for chave, anos in (("1a", 1), ("5a", 5)):
        jan = hh[hh.index > fim - pd.DateOffset(years=anos)]
        assert fx[chave]["min"] == pytest.approx(jan["Low"].min(), abs=1e-3)
        assert fx[chave]["max"] == pytest.approx(jan["High"].max(), abs=1e-3)
        amp = fx[chave]["max"] - fx[chave]["min"]
        assert fx[chave]["zOport"] == pytest.approx(fx[chave]["min"] + 0.3 * amp, abs=1e-3)
        assert fx[chave]["zCara"] == pytest.approx(fx[chave]["min"] + 0.7 * amp, abs=1e-3)
    assert fx["max"]["min"] <= fx["5a"]["min"] <= fx["1a"]["min"]
    assert fx["1a"]["rotulo"] == "Últimas 52 semanas" and fx["5a"]["rotulo"] == "Últimas 260 semanas (5 anos)"
    # só a faixa de 52 semanas tem teste histórico
    assert fx["1a"]["testada"] and not fx["5a"]["testada"] and not fx["max"]["testada"]
    assert "Faixa neutra a partir de R$" in fx["5a"]["decisao"]["texto"]


def test_faixa_de_5_anos_com_historico_curto_diz_quanto_cobre():
    from tela.dados import faixas_por_periodo
    h = _hist().tail(600)          # pouco mais de 2 anos de pregões
    fx = faixas_por_periodo(h, float(h["Close"].iloc[-1]), compra_validada_52=False, quebrou=False,
                            motivo="", simbolo="R$", tendencia="Alta")
    assert fx["5a"]["rotulo"].startswith("Últimos 2,") and "histórico disponível" in fx["5a"]["rotulo"]


# ------------------------------------------------------------ Graham em duas versões
from calculos import graham_duas_versoes


def test_graham_usa_o_menor_dos_dois():
    g = graham_duas_versoes(74.33, 27.91, 122.35)          # lucro atual acima da média
    assert g["atual"] == pytest.approx(452.35, abs=0.01)
    assert g["media"] == pytest.approx(277.19, abs=0.01)
    assert g["usado"] == g["media"] and g["base"] == "media" and not g["aviso"]


def test_graham_com_lucro_caindo_usa_o_atual_e_avisa():
    g = graham_duas_versoes(2.40, 4.08, 30.0)
    assert g["base"] == "atual" and g["usado"] == g["atual"]
    assert g["aviso"]                                        # 2,40 < 60% de 4,08 (2,448)


def test_graham_sem_lucro_atual_usa_so_a_media():
    g = graham_duas_versoes(-1.0, 4.08, 30.0)
    assert g["atual"] is None and g["base"] == "media" and g["usado"] == g["media"]


def test_graham_sem_media_usa_so_o_atual_e_sem_nada_nao_calcula():
    g = graham_duas_versoes(2.40, None, 30.0)
    assert g["media"] is None and g["base"] == "atual" and not g["aviso"]
    vazio = graham_duas_versoes(None, None, 30.0)
    assert vazio["usado"] is None and vazio["base"] is None


def test_aviso_no_limite_de_60_por_cento():
    assert not graham_duas_versoes(6.0, 10.0, 30.0)["aviso"]
    assert graham_duas_versoes(5.99, 10.0, 30.0)["aviso"]


# ------------------------------------------------------------ P/L médio na mesma base do P/L atual
from calculos import pl_medio_12m


def _fech_ano(preco=15.10):
    idx = pd.bdate_range("2025-11-17", "2026-11-13")
    return pd.Series(np.linspace(24.0, preco, len(idx)), idx)


def _lpa_trimestral(valores):
    datas = pd.to_datetime(["2024-11-13", "2025-02-19", "2025-05-15", "2025-08-14", "2025-11-12",
                            "2026-02-11", "2026-05-13", "2026-08-11", "2026-11-11"])
    return pd.Series(valores, datas)


def test_serie_ajustada_com_lpa_contabil_nao_mistura_bases():
    # caso real BBAS3: LPA trimestral do Yahoo é o AJUSTADO (soma 2,56) e o LPA de 12 meses é o CONTÁBIL (1,93)
    serie = _lpa_trimestral([1.66, 1.67, 1.29, 0.67, 0.66, 1.06, 0.60, 0.68, 0.22])
    valor, metodo = pl_medio_12m(_fech_ano(), serie, 1.93)
    assert metodo == "simplificado"                      # preço médio do ano ÷ LPA atual, mesma base
    assert valor == pytest.approx(_fech_ano().mean() / 1.93)


def test_serie_na_mesma_base_usa_o_lpa_de_cada_trimestre():
    serie = _lpa_trimestral([1.66, 1.67, 1.29, 0.67, 0.66, 1.06, 0.60, 0.68, 0.22])
    _, metodo = pl_medio_12m(_fech_ano(), serie, 2.56)
    assert metodo == "trimestral"


def test_ultimo_balanco_data_de_divulgacao():
    import pandas as pd
    from tela.dados import ultimo_balanco
    datas = pd.to_datetime(["2026-08-12", "2026-11-11"]).tz_localize("America/Sao_Paulo")
    assert ultimo_balanco(pd.Series([0.4, 0.2], index=datas)) == {"data": "11/11/2026"}
    assert ultimo_balanco(None) is None


def _bb_contabil():
    import pandas as pd
    acoes = 5.709e9
    tri = {"2025-06-30": 0.49, "2025-09-30": 0.39, "2025-12-31": 0.92, "2026-03-31": 0.42, "2026-06-30": 0.42}
    lucro = pd.Series({pd.Timestamp(k): v * acoes for k, v in tri.items()})
    anual = pd.Series({pd.Timestamp("2025-12-31"): 2.40, pd.Timestamp("2024-12-31"): 2.9})
    datas = pd.to_datetime(["2025-08-13", "2025-11-12", "2026-02-11", "2026-05-13", "2026-08-12", "2026-11-11"]).tz_localize("America/Sao_Paulo")
    return lucro, anual, acoes, datas


def test_lpa_contabil_de_cada_balanco_completa_trimestres_pelo_anual_e_pelo_ttm():
    import pandas as pd
    from calculos import lpa_contabil_ttm
    lucro, anual, acoes, datas = _bb_contabil()
    s = lpa_contabil_ttm(lucro, anual, acoes, 1.93, datas)
    assert [f"{t:%d/%m/%Y}" for t in s.index] == ["11/02/2026", "13/05/2026", "12/08/2026", "11/11/2026"]
    assert [round(v, 2) for v in s] == [2.40, 2.22, 2.15, 1.93]


def test_lpa_contabil_recusa_base_diferente_do_lpa_atual():
    from calculos import lpa_contabil_ttm
    lucro, anual, acoes, datas = _bb_contabil()
    # sem o 3T26 derivável (sem data de divulgação), o último TTM (2,15) não bate com 1,93 em 10%
    assert lpa_contabil_ttm(lucro, anual, acoes, 1.93, datas[:-1]) is None


def test_pl_medio_contabil_usa_o_lucro_de_cada_epoca():
    import pandas as pd
    from calculos import lpa_contabil_ttm, pl_medio_contabil
    lucro, anual, acoes, datas = _bb_contabil()
    s = lpa_contabil_ttm(lucro, anual, acoes, 1.93, datas)
    dias = pd.bdate_range("2025-11-14", "2026-11-13")
    r = pl_medio_contabil(pd.Series(20.0, index=dias), s)
    assert r["desde"] == pd.Timestamp("2026-02-11") and 8.5 < r["meses"] < 9.5
    # P/L entre 20/2,40 = 8,33 e 20/1,93 = 10,36, menor que o simplificado (10,36)
    assert 8.33 < r["pl"] < 10.36 and r["preco_medio"] == 20.0
    assert pl_medio_contabil(pd.Series(20.0, index=dias), s, minimo=0.9) is None


def test_receita_media_no_ultimo_ano_com_cada_balanco():
    import pandas as pd
    from calculos import lpa_contabil_ttm, media_no_periodo
    lucro, anual, acoes, datas = _bb_contabil()
    receita_tri = lucro / acoes * 1e10          # mesma forma, em "receita"
    receita_anual = anual * 1e10
    s = lpa_contabil_ttm(receita_tri, receita_anual, 1.0, 1.93e10, datas)
    dias = pd.bdate_range("2025-11-14", "2026-11-13")
    m = media_no_periodo(pd.Series(1.0, index=dias), s)
    assert 1.93e10 < m < 2.40e10
    assert media_no_periodo(pd.Series(1.0, index=dias), None) is None


def test_contabil_muda_quando_chega_balanco_novo():
    import pandas as pd
    from calculos import lpa_contabil_ttm
    lucro, anual, acoes, datas = _bb_contabil()
    antes = lpa_contabil_ttm(lucro, anual, acoes, 1.93, datas)
    # sai o balanço do 4T26 (lucro 0,30/ação): o 4T25 (0,92) sai da soma de 12 meses
    lucro2 = pd.concat([lucro, pd.Series({pd.Timestamp("2026-09-30"): 0.17 * acoes, pd.Timestamp("2026-12-31"): 0.30 * acoes})])
    datas2 = datas.append(pd.DatetimeIndex([pd.Timestamp("2027-02-10")]).tz_localize("America/Sao_Paulo"))
    depois = lpa_contabil_ttm(lucro2, anual, acoes, 1.31, datas2)
    assert round(antes.iloc[-1], 2) == 1.93 and round(depois.iloc[-1], 2) == 1.31
    assert f"{depois.index[-1]:%d/%m/%Y}" == "10/02/2027"


def test_contabil_volta_para_o_yahoo_se_a_sec_estiver_incompleta():
    from tela.dados import contabil_12m
    ok = {"ADM": {"status": "ok", "lpa_12m": 5.12, "fonte": "SEC 10-Q/10-K, lucro por ação diluído (GAAP)"}}
    assert contabil_12m("ADM", 5.10, ok)[:2] == (5.12, "SEC 10-Q/10-K, lucro por ação diluído (GAAP)")
    inc = {"ADM": {"status": "incompleto", "motivo": "só 3 trimestre(s) na SEC"}}
    assert contabil_12m("ADM", 5.10, inc)[:2] == (5.10, "Yahoo - SEC incompleto")
    assert contabil_12m("ADM", 5.10, {})[:2] == (5.10, "Yahoo - SEC ainda não lida pelo robô")
    assert contabil_12m("VALE3.SA", 6.1, ok)[:2] == (6.1, "Yahoo Finance")          # B3 fora da lista: Yahoo


def test_conservador_sem_lucro_repetido():
    """27/12/2026 (pedido do usuário): saem "Preço pelo lucro" e "Lucro e Preço vs Lucro"; ficam Dividendos e Indicadores, abertos.
    A fonte do lucro vai para o Crescimento, e com prejuízo o P/L diz por que não existe."""
    from tela.montagem_js import js_da_tela
    um, dois = js_da_tela("detalhe"), js_da_tela("detalhe_fundo")
    assert "<h2>Preço pelo lucro" not in um and "Preço teto conservador" not in um and "<h2>Lucro e Preço vs Lucro" not in dois
    assert "<h2>Dividendos</h2>" in dois and "c('P/L médio 12 meses'" in dois
    assert "|| id === 'fundamentos' || id === 'indicadores'" in dois
    assert "Fonte do lucro: ${d.lpaFonte}" in um and "${notaLucro12}" in um
    assert "e teve prejuízo no período." in dois          # com prejuízo, nunca "reinveste o lucro"
    sem_lucro = dois.index("naoPagadora && (d.prejuizo || !tem(d.lpa))")          # 29/12/2026, AZUL3: nem com prejuízo no trimestre ou sem dado
    assert sem_lucro < dois.index("É o perfil de quem reinveste o lucro") and "e teve prejuízo no último trimestre" in dois
    assert "mini('P/L', 'Não se aplica'" in um and "'Não se aplica' : null" in dois


# ------------------------------------------------------------ contábil da B3 pelo release (BBAS3)
def test_bbas3_contabil_do_release_e_pendente_sem_documento():
    from tela.dados import contabil_12m
    br = {"BBAS3": {"status": "ok", "lpa_12m": 2.5015, "lucro_12m": 14.28e9, "acoes": 5.7089e9,
                    "fonte": "BB, Divulgação de Resultados, Lucro Líquido Ajustado"}}
    assert contabil_12m("BBAS3.SA", 1.93, {}, br)[:2] == (2.5015, "BB, Divulgação de Resultados, Lucro Líquido Ajustado")
    pend = {"BBAS3": {"status": "pendente", "motivo": "só 2 trimestre(s) lidos dos releases"}}
    lpa, fonte, _ = contabil_12m("BBAS3.SA", 1.93, {}, pend)
    assert lpa == 1.93 and fonte.startswith("Yahoo - pendente")              # não inventa número


def test_indicador_de_atualizacao_do_contabil_b3():
    import datetime as dt
    from tela.dados import atualizacao_contabil
    br = dt.timezone(dt.timedelta(hours=-3))
    c = {"status": "ok", "atualizado_em": "17/11 18:32", "trimestre_ref": "3T26", "trimestre_data": "set/26"}
    a = atualizacao_contabil(c, dt.datetime(2026, 11, 17, 19, 0, tzinfo=br))
    assert a == {"em": "17/11 18:32", "iso": "2026-11-17T18:32:00-03:00", "tri": "3T26", "triData": "set/26",
                 "bola": None}                      # sem data do balanço: não afirma cor nenhuma
    # gravado em dezembro e lido em janeiro: ano anterior
    c2 = {**c, "atualizado_em": "31/12 08:05"}
    assert atualizacao_contabil(c2, dt.datetime(2027, 1, 1, 9, 0, tzinfo=br))["iso"].startswith("2026-12-31")
    assert atualizacao_contabil({"status": "ok"}) is None and atualizacao_contabil(None) is None


def test_media_n_anos_so_calcula_com_anos_suficientes():
    from tela.dados import _media_n_anos
    pontos = [(2021, 1.0), (2022, 2.0), (2023, 3.0), (2024, 4.0)]   # só 4 anos (limite comum do Yahoo)
    assert _media_n_anos(pontos, 3) == pytest.approx(3.0)           # (2+3+4)/3
    assert _media_n_anos(pontos, 4) == pytest.approx(2.5)
    assert _media_n_anos(pontos, 5) is None                         # não tem 5 anos: nunca estende
    assert _media_n_anos(pontos, 10) is None
    assert _media_n_anos([], 3) is None


def test_decidir_estado_conservador_zonas_com_margem_de_30_por_cento():
    from utils.signals import decidir_estado_conservador
    teto = 100.0   # oportunidade até 70; neutra alargada até 130 (30% acima); cara daí pra cima
    assert decidir_estado_conservador(69.0, teto).codigo == "COMPRAR"
    assert decidir_estado_conservador(70.0, teto).codigo == "COMPRAR"
    assert decidir_estado_conservador(85.0, teto).codigo == "AGUARDAR"
    assert decidir_estado_conservador(100.0, teto).codigo == "AGUARDAR"
    assert decidir_estado_conservador(130.0, teto).codigo == "AGUARDAR"
    assert decidir_estado_conservador(130.01, teto).codigo == "CARO"
    e = decidir_estado_conservador(50.0, teto, simbolo="R$")
    assert "R$" in e.texto and "70" in e.texto
    assert decidir_estado_conservador(50.0, teto).validado is False   # nunca tem teste histórico


def test_decidir_estado_conservador_caro_acima_explicito_sobrescreve_padrao():
    from utils.signals import decidir_estado_conservador
    # caro_acima explícito (ex. vindo da Faixa, já calculado como teto × 1,30) vence o padrão
    assert decidir_estado_conservador(105.0, 100.0, 110.0).codigo == "AGUARDAR"
    assert decidir_estado_conservador(110.01, 100.0, 110.0).codigo == "CARO"


def test_decidir_estado_conservador_texto_descreve_o_limite_da_propria_zona_do_preco():
    # bug reportado pelo usuário com BBAS3 (25/11/2026): preço R$ 14,69 na Faixa inferior (teto
    # 21,59, alvo 70% = 15,11) mostrava "Faixa neutra a partir de R$ 15,11" - o texto tem que
    # descrever o limite da zona em que o PREÇO está, não de uma zona diferente.
    from utils.signals import decidir_estado_conservador
    bbas3 = decidir_estado_conservador(14.69, 21.59, simbolo="R$")
    assert bbas3.codigo == "COMPRAR" and bbas3.texto == "Faixa inferior até R$ 15,11"
    aguardar = decidir_estado_conservador(90.0, 100.0, simbolo="R$")
    assert aguardar.codigo == "AGUARDAR" and aguardar.texto == "Faixa neutra a partir de R$ 70,00"
    caro = decidir_estado_conservador(131.0, 100.0, simbolo="R$")
    assert caro.codigo == "CARO" and caro.texto == "Faixa superior acima de R$ 130,00"

# ------------------------------------------------------------ Faixa de preço do Conservador (ponta a ponta)
def _faixa_conservador(media_1a, media_3a, media_5a, mm200, preco):
    """Simula o trecho de montar() que monta conservadorFaixa, sem precisar da rede."""
    from calculos import teto_valuation_conservador
    from utils.signals import decidir_estado_conservador
    teto_v = teto_valuation_conservador(media_1a, media_3a, media_5a)
    if teto_v["teto"] is None:
        return None
    caro_acima = teto_v["teto"] * 1.30
    oportunidade_ate = teto_v["teto"] * 0.70
    estado_c = decidir_estado_conservador(preco, teto_v["teto"], caro_acima, simbolo="R$")
    return {"ancora1a": teto_v["ancora1a"], "teto": teto_v["teto"], "oportunidadeAte": oportunidade_ate,
           "caroAcima": caro_acima,
           "limite3a": teto_v["limite3a"], "limite5a": teto_v["limite5a"], "mm200": mm200,
           "decisao": {"codigo": estado_c.codigo, "rotulo": estado_c.rotulo, "texto": estado_c.texto,
                      "zona": estado_c.zona, "validado": estado_c.validado, "alerta": estado_c.alerta}}


def test_faixa_conservador_ancora_1a_com_limites_3a_5a_como_referencia():
    fx = _faixa_conservador(100.0, 80.0, 60.0, mm200=90.0, preco=90.0)
    assert fx["teto"] == pytest.approx(100.0) and fx["ancora1a"] == pytest.approx(100.0)
    assert fx["caroAcima"] == pytest.approx(130.0)
    assert fx["limite3a"] == pytest.approx(48.0) and fx["limite5a"] == pytest.approx(30.0)
    assert fx["mm200"] == pytest.approx(90.0)
    assert fx["decisao"]["codigo"] == "AGUARDAR"   # 90 está entre 70 (oportunidade) e 130 (cara)


def test_faixa_conservador_sem_media_1a_fica_none():
    # ticker recém-listado (menos de 1 ano de pregão): sem teto, a tela cai pra faixa de 52 semanas
    assert _faixa_conservador(None, 80.0, 60.0, mm200=None, preco=20.0) is None


def test_faixa_conservador_caso_real_bbas3_ponto_de_entrada_fixo_em_30_por_cento():
    # caso real: âncora (preço médio 1a) 21,73 -> oportunidade 15,21, limite 3a 14,65, limite 5a
    # 11,28 (só referências visuais); preço 14,30 já bateu a oportunidade - COMPRAR, e o texto
    # "Ponto de oportunidade em" continua mostrando o alvo fixo de 30% (15,21), não os de 3/5 anos
    media_3a, media_5a = 14.646974525937608 / 0.60, 11.275316084938488 / 0.50
    fx = _faixa_conservador(21.73115379993732, media_3a, media_5a, mm200=21.65, preco=14.30)
    assert fx["oportunidadeAte"] == pytest.approx(15.21, abs=0.01)
    assert fx["limite3a"] == pytest.approx(14.65, abs=0.01)
    assert fx["limite5a"] == pytest.approx(11.28, abs=0.01)
    assert fx["decisao"]["codigo"] == "COMPRAR"
    assert "15,21" in fx["decisao"]["texto"]


def test_faixa_conservador_limites_exatos_70_e_130_por_cento():
    ancora = 100.0   # oportunidade até 70; zona neutra alargada até 130 (30% acima da âncora)
    fx_70 = _faixa_conservador(ancora, None, None, mm200=None, preco=70.0)   # 70% da âncora: ainda oportunidade
    assert fx_70["decisao"]["codigo"] == "COMPRAR"
    fx_100 = _faixa_conservador(ancora, None, None, mm200=None, preco=100.0)  # exatamente a âncora: ainda neutra
    assert fx_100["decisao"]["codigo"] == "AGUARDAR"
    fx_130 = _faixa_conservador(ancora, None, None, mm200=None, preco=130.0)  # 30% acima: ainda neutra
    assert fx_130["decisao"]["codigo"] == "AGUARDAR"
    fx_131 = _faixa_conservador(ancora, None, None, mm200=None, preco=130.01)  # passou dos 30%: cara
    assert fx_131["decisao"]["codigo"] == "CARO"
    assert fx_70["decisao"]["validado"] is False and fx_100["decisao"]["validado"] is False


def test_faixa_conservador_sem_3a_5a_nao_trava_o_teto():
    # sem histórico de 3/5 anos (ticker mais novo): o teto (âncora de 1 ano) continua valendo
    fx = _faixa_conservador(100.0, None, None, mm200=None, preco=20.0)
    assert fx is not None and fx["teto"] == pytest.approx(100.0)
    assert fx["limite3a"] is None and fx["limite5a"] is None


def test_outlook_trimestral_eua_le_do_arquivo_gravado_pelo_robo(tmp_path, monkeypatch):
    import json

    from tela.dados import ARQ_OUTLOOK_TRI, outlook_trimestral_eua

    arq = tmp_path / "guidance_trimestral_eua.json"
    arq.write_text(json.dumps({"MU": {"periodo": "1T FY2027", "receita_min": 6e10, "receita_max": 6.3e10,
                                      "margem_bruta": 85.95, "lpa_min": 36.84, "lpa_max": 38.84,
                                      "fonte": "MICRON TECHNOLOGY INC, Form 8-K (SEC)", "data": "30/09/2026"}}),
                   encoding="utf-8")
    monkeypatch.setattr("tela.dados.ARQ_OUTLOOK_TRI", arq)
    r = outlook_trimestral_eua("MU")
    assert r["periodo"] == "1T FY2027" and r["lpaMin"] == 36.84 and r["lpaMax"] == 38.84


def test_outlook_trimestral_eua_traz_atualizacao_sem_data_ao_vivo(tmp_path, monkeypatch):
    import json

    from tela.dados import ARQ_OUTLOOK_TRI, outlook_trimestral_eua

    arq = tmp_path / "guidance_trimestral_eua.json"
    arq.write_text(json.dumps({"MU": {"periodo": "1T FY2027", "receita_min": 6e10, "receita_max": 6.3e10,
                                      "fonte": "MICRON TECHNOLOGY INC, Form 8-K (SEC)", "data": "30/09/2026",
                                      "atualizado_em": "17/11 18:32"}}),
                   encoding="utf-8")
    monkeypatch.setattr("tela.dados.ARQ_OUTLOOK_TRI", arq)
    r = outlook_trimestral_eua("MU")
    assert "proximoAnuncio" not in r      # a data do próximo resultado vem só da biblioteca gravada
    assert r["atualizacao"]["em"] == "17/11 18:32" and r["atualizacao"]["iso"].startswith("2026-11-17")


def test_outlook_trimestral_eua_b3_e_ticker_sem_dado_devolvem_none(tmp_path, monkeypatch):
    from tela.dados import outlook_trimestral_eua

    monkeypatch.setattr("tela.dados.ARQ_OUTLOOK_TRI", tmp_path / "nao_existe.json")
    assert outlook_trimestral_eua("PETR4.SA") is None
    assert outlook_trimestral_eua("ZZZZ") is None


def test_acoes_eua_total_de_todas_as_classes():
    from tela.dados import acoes_oficiais
    dell = {"sharesOutstanding": 305.58e6, "impliedSharesOutstanding": 623.5e6}
    sec, lpa = {"status": "ok", "acoes_total": 631e6, "lucro_12m": 15e9}, {"status": "ok", "lpa_12m": 23.74}
    assert acoes_oficiais(dell, lpa, "DELL", sec) == (631e6, "SEC")
    assert acoes_oficiais({}, lpa, "DELL", sec) == (631e6, "SEC")            # Yahoo fora: o mesmo número
    assert acoes_oficiais(dell, lpa, "DELL", None) == (623.5e6, "Yahoo")     # sem SEC: total, nunca só a classe
    uma_classe = {**sec, "acoes_total": 305.58e6}
    assert acoes_oficiais(dell, lpa, "DELL", uma_classe) == (623.5e6, "Yahoo")
    assert acoes_oficiais({}, lpa, "DELL", uma_classe)[0] is None            # não bate com o lucro: não mostra
    assert acoes_oficiais({"sharesOutstanding": 5e9}, None, "PETR4.SA", sec) == (5e9, "Yahoo")
    from tela.dados import _sem_acoes_reprovadas as f
    from tela.dados import dados_fixos_tela
    assert f("DELL", sec, 631e6) is sec and f("PETR4.SA", sec, 5e9) is sec
    tela = dados_fixos_tela(f("DELL", {**uma_classe, "moeda_resultado": "USD", "patrimonio_liquido": 1e9}, None), 360.0, "USD")
    assert tela["acoesTotal"] is None and tela["pvp"] is None


def test_issue25_petr4_lucro_total_usa_acoes_oficiais_e_nao_as_do_yahoo():
    """PETR4: LPA contábil 10,89 × 12,89 bi (ON+PN oficial) = R$ 140,4 bi; nunca × 5,45 bi (só PN, Yahoo) = 59,3 bi."""
    from tela.dados import acoes_oficiais
    info = {"sharesOutstanding": 5446501379}
    sec = {"status": "ok", "lpa_12m": 10.8949, "acoes": 12888732761.0, "lucro_12m": 140421e6,
           "fonte_acoes": "Petrobras 6-K 3T26, nota 26"}
    acoes, fonte = acoes_oficiais(info, sec)
    assert acoes == 12888732761 and "6-K" in fonte
    assert round(sec["lpa_12m"] * acoes / 1e9, 1) == 140.4
    # BBAS3 (ações do contábil = as do Yahoo) não muda; sem contábil do robô, Yahoo
    assert acoes_oficiais({"sharesOutstanding": 5708922664}, {"status": "ok", "acoes": 5708922664.0})[0] == 5708922664
    assert acoes_oficiais(info, None) == (5446501379, "Yahoo")
    assert acoes_oficiais(info, {"status": "pendente"}) == (5446501379, "Yahoo")


# ------------------------------------------------------------ card "Dados fixos (fonte oficial)" (Issue #29)
def test_dados_fixos_tela_nao_encontrado():
    from tela.dados import dados_fixos_tela

    r = dados_fixos_tela({"status": "nao_encontrado", "mensagem": "Ticker não encontrado na fonte oficial.",
                          "ticker": "ZZZZ9"}, 10.0)
    assert r == {"status": "nao_encontrado", "ticker": "ZZZZ9", "mensagem": "Ticker não encontrado na fonte oficial."}


def test_dados_fixos_tela_none_sem_busca():
    from tela.dados import dados_fixos_tela

    assert dados_fixos_tela(None, 10.0) is None


def test_dados_fixos_tela_calcula_com_a_cotacao_do_dia():
    from tela.dados import dados_fixos_tela

    fixos = {"status": "ok", "ticker": "PETR4", "acoes_total": 12.89e9, "lucro_12m": 140.4e9,
             "dividendo_12m": None, "fator_adr": 1, "moeda_resultado": "BRL",
             "fonte_oficial": "PDF RI (CVM/IPE)", "data_ultimo_balanco": "30/09/2026", "avisoBalancoNovo": None}
    r = dados_fixos_tela(fixos, 42.67)
    assert r["status"] == "ok" and round(r["lpa"], 2) == 10.89 and round(r["pl"], 2) == 3.92
    assert r["fonteOficial"] == "PDF RI (CVM/IPE)" and r["dataUltimoBalanco"] == "30/09/2026"
    assert "LPA:" in r["contas"]["lpa"]


# ---------------- Selo de Fundamentos com dado real, sem fetch novo (28/11/2026) ----------------

def _lpa_sec_br(valores):
    """Trimestres no formato real de contabil_br.json (campo "lucro")."""
    fins = ["31/12/2025", "31/03/2026", "30/06/2026", "30/09/2026"]
    tris = ["4T25", "1T26", "2T26", "3T26"]
    return {"status": "ok", "trimestres": [{"tri": t, "fim": f, "lucro": v} for t, f, v in zip(tris, fins, valores)]}


def test_fundamentos_selo_bbas3_real_lucro_e_dividendo_caindo_vira_alerta():
    """Valores reais do BBAS3 (utils/contabil_br.json e utils/dados_fixos.json, 28/11/2026):
    lucro 4T25=4.972bi 1T26=3.090bi 2T26=3.175bi 3T26=1.216bi (últimos 2 bem abaixo dos 2
    anteriores) e dividendo por trimestre 0.26/0.15/0.16/0.04 (mesma queda) - nivel 2, sem precisar
    de nenhum dado inventado ou de ROE."""
    lpa_sec = _lpa_sec_br([4_972_000_000.0, 3_090_000_000.0, 3_175_000_000.0, 1_216_000_000.0])
    dados_fixos = {"trimestres": [{"dividendo": 0.26}, {"dividendo": 0.15}, {"dividendo": 0.16}, {"dividendo": 0.04}]}
    s = _fundamentos_selo(lpa_sec, dados_fixos)
    assert s is not None and s["nivel"] == 2 and s["titulo"] == "Fundamentos em alerta"


def test_fundamentos_selo_bbas3_com_patrimonio_trimestral_mostra_roe_real():
    """Item 11 (28/11/2026, follow-up): com utils/dados_fixos.patrimonio_trimestres preenchido
    (ver utils/dados_fixos.buscar_fixos_br), o ROE deixa de ser "sem dado" - mostra a tendência
    real (lucro/patrimônio por trimestre) e o valor atual (lucro_12m/patrimonio_liquido, MESMA
    fórmula do card Indicadores)."""
    lpa_sec = _lpa_sec_br([4_972_000_000.0, 3_090_000_000.0, 3_175_000_000.0, 1_216_000_000.0])
    dados_fixos = {
        "trimestres": [{"tri": "4T25", "dividendo": 0.26}, {"tri": "1T26", "dividendo": 0.15},
                      {"tri": "2T26", "dividendo": 0.16}, {"tri": "3T26", "dividendo": 0.04}],
        "lucro_12m": 12_453_000_000.0, "patrimonio_liquido": 190_121_000_000.0,
        "patrimonio_trimestres": [
            {"trimestre": "4T25", "valor": 180_000_000_000.0},
            {"trimestre": "1T26", "valor": 183_000_000_000.0},
            {"trimestre": "2T26", "valor": 186_000_000_000.0},
            {"trimestre": "3T26", "valor": 190_121_000_000.0},
        ],
    }
    s = _fundamentos_selo(lpa_sec, dados_fixos)
    # nível 3 exige dívida subindo (não wired por _fundamentos_selo ainda) - fica nível 2, mas com
    # os 3 motivos (lucro + ROE + dividendo), ROE com o valor real, não mais "sem dado"
    assert s["nivel"] == 2
    assert "ROE em queda (6,6%)" in s["motivos"]
    # prova visual ("Por que está em alerta?") - os mesmos pontos/somas usados pra decidir
    prova = s["prova"]
    assert [p["label"] for p in prova["lucro"]["pontos"]] == ["4T25", "1T26", "2T26", "3T26"]
    assert prova["lucro"]["somaAntes"] == pytest.approx(4_972_000_000.0 + 3_090_000_000.0)
    assert prova["lucro"]["somaDepois"] == pytest.approx(3_175_000_000.0 + 1_216_000_000.0)
    assert prova["lucro"]["caindo"] is True
    assert [p["label"] for p in prova["roe"]["pontos"]] == ["4T25", "1T26", "2T26", "3T26"]
    assert prova["roe"]["atual"] == pytest.approx(12_453_000_000.0 / 190_121_000_000.0)
    assert prova["roe"]["caindo"] is True
    assert [p["label"] for p in prova["dividendo"]["pontos"]] == ["4T25", "1T26", "2T26", "3T26"]
    assert prova["dividendo"]["somaAntes"] == pytest.approx(0.26 + 0.15)
    assert prova["dividendo"]["somaDepois"] == pytest.approx(0.16 + 0.04)
    assert prova["dividendo"]["caindo"] is True


def test_fundamentos_selo_roe_estavel_mostra_valor_mesmo_sem_cair():
    """ROE disponível mas estável (não caindo) - ainda mostra o valor real, nunca "sem dado".
    Patrimônio encolhe na MESMA proporção do lucro (8,8,2,2 / 80,80,20,20) pra manter o ROE
    trimestral constante em 10% apesar do lucro estar caindo (fundamento "Lucro" fica ruim
    independente - o que se testa aqui é só o ROE, que é uma conta separada)."""
    lpa_sec_caindo = _lpa_sec_br([8.0, 8.0, 2.0, 2.0])
    dados_fixos = {
        "trimestres": [{"dividendo": 0.26}, {"dividendo": 0.15}, {"dividendo": 0.16}, {"dividendo": 0.04}],
        "lucro_12m": 4.0, "patrimonio_liquido": 100.0,   # só pro texto "ROE atual" (4,0%), independente da tendência
        "patrimonio_trimestres": [
            {"trimestre": "4T25", "valor": 80.0}, {"trimestre": "1T26", "valor": 80.0},
            {"trimestre": "2T26", "valor": 20.0}, {"trimestre": "3T26", "valor": 20.0},
        ],
    }
    s = _fundamentos_selo(lpa_sec_caindo, dados_fixos)
    assert s is not None
    assert any(m.startswith("ROE estável (4,0%)") for m in s["motivos"])


def test_tendencia_detalhe_tolerancia_ignora_ruido_de_ponto_flutuante():
    """Bug achado com BPAC11 (05/12/2026): ROE 12,44%/12,38% vs 12,40%/12,41% - os 2 pares
    arredondam pra "12,4%" na tela (1 casa), mas sem tolerância a soma crua já marca "caindo" por
    uma diferença bem menor que a própria casa decimal exibida. Com a tolerância usada pro ROE
    (0,006 na soma de 2 = 0,3pp de média), o ruído some; uma queda real de mais de 0,3pp continua
    disparando "caindo"."""
    pontos_ruido = [{"label": "4T25", "valor": 0.1244}, {"label": "1T26", "valor": 0.1238},
                    {"label": "2T26", "valor": 0.1240}, {"label": "3T26", "valor": 0.1241}]
    assert _tendencia_detalhe(pontos_ruido)["caindo"] is True          # comportamento antigo (sem tolerância)
    assert _tendencia_detalhe(pontos_ruido, tolerancia=0.006)["caindo"] is False

    pontos_queda_real = [{"label": "4T25", "valor": 0.130}, {"label": "1T26", "valor": 0.128},
                         {"label": "2T26", "valor": 0.120}, {"label": "3T26", "valor": 0.118}]
    assert _tendencia_detalhe(pontos_queda_real, tolerancia=0.006)["caindo"] is True


def test_fundamentos_selo_roe_ruido_de_ponto_flutuante_nao_dispara_queda():
    """Mesmo cenário do BPAC11 (ROE oscila dentro da margem de ruído, igual pra quem olha a tela -
    "12,4% -> 12,4%") passado por `_fundamentos_selo` de ponta a ponta: não pode virar "ROE em
    queda" com os 2 lados mostrando o mesmo valor arredondado."""
    lpa_sec = _lpa_sec_br([12.44, 12.38, 12.40, 12.41])
    dados_fixos = {
        "trimestres": [{"dividendo": None}, {"dividendo": None}, {"dividendo": None}, {"dividendo": None}],
        "lucro_12m": 12.41, "patrimonio_liquido": 100.0,
        "patrimonio_trimestres": [
            {"trimestre": "4T25", "valor": 100.0}, {"trimestre": "1T26", "valor": 100.0},
            {"trimestre": "2T26", "valor": 100.0}, {"trimestre": "3T26", "valor": 100.0},
        ],
    }
    s = _fundamentos_selo(lpa_sec, dados_fixos)
    assert s is None or not any(m.startswith("ROE em queda") for m in (s.get("motivos") or []))


def test_fundamentos_selo_petr4_real_lucro_subindo_sem_dados_fixos_fica_sem_selo():
    """Valores reais do PETR4 (utils/contabil_br.json, 28/11/2026): lucro 4T25=15.563bi
    1T26=32.663bi 2T26=52.445bi 3T26=39.750bi (últimos 2 bem ACIMA dos 2 anteriores - lucro
    melhorando). PETR4 não está em dados_fixos.json (sem dividendo por trimestre) - sem nenhum
    fundamento ruim, sem selo."""
    lpa_sec = _lpa_sec_br([15_563_000_000.0, 32_663_000_000.0, 52_445_000_000.0, 39_750_000_000.0])
    assert _fundamentos_selo(lpa_sec, None) is None


def test_fundamentos_selo_sem_4_trimestres_de_lucro_nao_aparece():
    lpa_sec = {"status": "ok", "trimestres": [{"fim": "30/09/2026", "lucro": 1.0}]}
    assert _fundamentos_selo(lpa_sec, None) is None
    assert _fundamentos_selo(None, None) is None
    assert _fundamentos_selo({"status": "incompleto"}, None) is None


def test_fundamentos_selo_eua_usa_lpa_direto_do_trimestre():
    """contabil_sec.json (EUA) guarda "lpa" por trimestre, não "lucro" - mesma conta, campo
    diferente."""
    trimestres = [{"fim": f, "lpa": v} for f, v in zip(
        ["30/09/2025", "31/12/2025", "31/03/2026", "30/06/2026"], [3.0, 2.8, 1.5, 1.2])]
    antes = [{"fim": f, "lpa": v} for f, v in zip(
        ["30/09/2024", "31/12/2024", "31/03/2025", "30/06/2025"], [3.1, 2.9, 2.0, 1.9])]
    lpa_sec = {"status": "ok", "trimestres": trimestres, "trimestres_anteriores": antes}
    s = _fundamentos_selo(lpa_sec, None)
    assert s is not None and s["nivel"] == 1 and s["titulo"] == "Observar: Lucro em queda"
    # 28/11/2026 (bug achado com AAPL real): EUA é LPA por ação, não lucro total - a prova precisa
    # saber disso pra não formatar como bilhões nem mostrar fonte CVM (empresa dos EUA = SEC)
    assert s["prova"]["lucroPorAcao"] is True


def test_fundamentos_selo_bbas3_prova_lucro_nao_e_por_acao():
    lpa_sec = _lpa_sec_br([4_972_000_000.0, 3_090_000_000.0, 3_175_000_000.0, 1_216_000_000.0])
    dados_fixos = {"trimestres": [{"tri": "4T25", "dividendo": 0.26}, {"tri": "1T26", "dividendo": 0.15},
                                  {"tri": "2T26", "dividendo": 0.16}, {"tri": "3T26", "dividendo": 0.04}]}
    s = _fundamentos_selo(lpa_sec, dados_fixos)
    assert s["prova"]["lucroPorAcao"] is False


# ---------------- Selo de Fundamentos: Inadimplência (05/12/2026, decisão travada do usuário:
# "apagar de vez" a lógica antiga de limite fixo/tendência - o valor SEMPRE aparece em
# `selo["inadimplencia"]`, nunca em `motivos`; o que muda é só a cor/nível da escada, contando
# quantos dos 3 fundamentos reais (Lucro/ROE/Dividendo) estão em queda ao mesmo tempo) ----------------

INFO_BANCO = {"sector": "Financial Services", "industry": "Banks - Regional"}
INFO_PETR4 = {"sector": "Energy", "industry": "Oil & Gas Integrated"}
_LPA_SEC_BBAS3 = _lpa_sec_br([4_972_000_000.0, 3_090_000_000.0, 3_175_000_000.0, 1_216_000_000.0])
_DIV_BBAS3 = {"trimestres": [{"dividendo": 0.26}, {"dividendo": 0.15}, {"dividendo": 0.16}, {"dividendo": 0.04}]}


def _biblioteca_inadimplencia(valor=6.08, *, fonte="ok"):
    reg = {"valor": {"periodo": "3T26", "unidade": "%", "valor": valor}, "data_hora": "04/12/2026 02:22"}
    if fonte == "ok":
        reg.update(fonte="BB, Análise do Desempenho 3T26, Tabela 1 (INAD+90d)",
                   link="https://www.rad.cvm.gov.br/doc.pdf", pagina="p. 13")
    elif fonte == "incompleta":
        reg.update(fonte="BB, Análise do Desempenho 3T26")  # sem link/página
    return {"BBAS3": {"banco_inadimplencia_90d": reg}}


def test_fundamentos_selo_banco_com_inadimplencia_valor_cru_sem_afetados_titulo_ou_cor():
    """BBAS3: Lucro e Dividendo caindo, ROE sem dado -> 2 fundamentos afetados, NÍVEL 2 laranja.
    `selo["inadimplencia"]` (05/12/2026, 3ª revisão) é só o valor CRU (fonte/link/página/pontos) -
    `afetados`/`titulo`/`cor` da escada NÃO são decididos aqui (saíram pra `_alerta_bancario`, que
    conta Selo + bancoAlerta já fundidos). `motivos`/nível/título continuam só do Selo tradicional
    (Lucro/ROE/Dividendo), sem a inadimplência misturada aqui dentro."""
    s = _fundamentos_selo(_LPA_SEC_BBAS3, _DIV_BBAS3, ticker_curto="BBAS3", info=INFO_BANCO,
                          dados_biblioteca=_biblioteca_inadimplencia())
    assert s is not None
    assert s["inadimplencia"] == {
        "valor": 6.08, "periodo": "3T26",
        "fonte": "BB, Análise do Desempenho 3T26, Tabela 1 (INAD+90d)",
        "link": "https://www.rad.cvm.gov.br/doc.pdf", "pagina": "p. 13", "pontos": None,
    }
    assert "afetados" not in s["inadimplencia"] and "titulo" not in s["inadimplencia"] and "cor" not in s["inadimplencia"]
    assert "Inadimplência alta (6,08%)" not in s["motivos"]
    assert s["motivos"] == ["Lucro em queda", "ROE: sem dado", "Dividendo reduzido"]
    # não muda nível/título/subtexto - decisão do usuário, inadimplência é campo à parte
    assert s["nivel"] == 2 and s["titulo"] == "Fundamentos em alerta"


def test_fundamentos_selo_sem_fundamento_em_queda_ainda_carrega_a_inadimplencia():
    """ITUB4-like: quando nenhum dos 3 fundamentos normais está em queda, a inadimplência ainda
    aparece (valor sempre visível - nunca esconde). Os 3 fundamentos OK dariam selo None -
    `_fundamentos_selo` devolve um selo "vazio" só pra carregar essa inadimplência; a escada
    (afetados/titulo/cor) é decidida só depois, em `_alerta_bancario`."""
    lpa_subindo = _lpa_sec_br([1.0, 1.1, 1.2, 1.3])
    s = _fundamentos_selo(lpa_subindo, None, ticker_curto="BBAS3", info=INFO_BANCO,
                          dados_biblioteca=_biblioteca_inadimplencia(valor=2.0))
    assert s is not None
    assert s["inadimplencia"]["valor"] == 2.0
    assert "afetados" not in s["inadimplencia"]
    assert s["nivel"] is None and s["motivos"] == []


def test_fundamentos_selo_nao_banco_sem_registro_na_biblioteca_nunca_mostra_inadimplencia():
    """PETR4 não é banco e não tem nenhum registro de banco_inadimplencia_90d na biblioteca (caso
    real) - nem eh_banco(info) nem o fallback de _eh_banco_ou_tem_inadimplencia encontram motivo
    pra considerar banco."""
    s = _fundamentos_selo(_LPA_SEC_BBAS3, _DIV_BBAS3, ticker_curto="PETR4", info=INFO_PETR4,
                          dados_biblioteca={})
    assert s is not None
    assert s["inadimplencia"] is None


def test_fundamentos_selo_info_do_yahoo_vazio_mas_biblioteca_tem_registro_mostra_inadimplencia():
    """Bug achado em produção (04/12/2026, Streamlit Cloud): tk.info pode vir vazio (rate-limit/
    timeout do Yahoo, não é só cache de 60s - confirmado com 3 recargas reais) - eh_banco({}) é
    False, mas o registro completo em biblioteca.json já prova que BBAS3 é banco
    (_eh_banco_ou_tem_inadimplencia), então o valor continua aparecendo mesmo sem info do Yahoo."""
    s = _fundamentos_selo(_LPA_SEC_BBAS3, _DIV_BBAS3, ticker_curto="BBAS3", info={},
                          dados_biblioteca=_biblioteca_inadimplencia())
    assert s is not None
    assert s["inadimplencia"]["valor"] == 6.08


def test_fundamentos_selo_banco_sem_fonte_completa_na_biblioteca_mostra_sentinela_sem_dado():
    """Bug real do BPAC11 (05/12/2026, 2ª revisão): banco de verdade sem fonte completa ainda
    nunca vira `None` (não apaga a linha) - vira a sentinela "sem dado"."""
    s = _fundamentos_selo(_LPA_SEC_BBAS3, _DIV_BBAS3, ticker_curto="BBAS3", info=INFO_BANCO,
                          dados_biblioteca=_biblioteca_inadimplencia(fonte="incompleta"))
    assert s is not None
    assert s["inadimplencia"] == {"valor": None, "periodo": None, "fonte": None, "link": None,
                                  "pagina": None, "pontos": None}


def test_fundamentos_selo_banco_sem_dado_na_biblioteca_mostra_sentinela_sem_dado():
    """Mesmo bug do BPAC11: banco sem NENHUM registro ainda na biblioteca também vira sentinela
    "sem dado", nunca `None` - a linha de Inadimplência não pode desaparecer."""
    s = _fundamentos_selo(_LPA_SEC_BBAS3, _DIV_BBAS3, ticker_curto="BBAS3", info=INFO_BANCO,
                          dados_biblioteca={})
    assert s is not None
    assert s["motivos"] == ["Lucro em queda", "ROE: sem dado", "Dividendo reduzido"]
    assert s["inadimplencia"] == {"valor": None, "periodo": None, "fonte": None, "link": None,
                                  "pagina": None, "pontos": None}


def test_fundamentos_selo_sem_ticker_curto_nem_info_fica_igual_a_antes():
    """Compatibilidade com quem chama sem os novos parâmetros (uso antigo, testes acima) -
    eh_banco(None) é False, então o comportamento não muda nada."""
    s = _fundamentos_selo(_LPA_SEC_BBAS3, _DIV_BBAS3)
    assert s is not None
    assert s["motivos"] == ["Lucro em queda", "ROE: sem dado", "Dividendo reduzido"]
    assert s["inadimplencia"] is None


# ---------------- _inadimplencia_valor_atual: valor mais recente, nos 2 formatos já salvos em
# utils/biblioteca.json (05/12/2026) ----------------

def _biblioteca_inadimplencia_serie(*, omitir_tri=None, tri_sem_link=None):
    """4 trimestres completos (4T25/1T26/2T26/3T26) na janela travada - mesmos valores oficiais
    usados em utils/biblioteca.json (BBAS3): 5,17% / 5,05% / 5,61% / 6,08%, cada um com sua própria
    fonte/link/página. `omitir_tri` tira um trimestre inteiro da série; `tri_sem_link` deixa um
    trimestre sem link (fonte incompleta) - os 2 simulam "sem fonte própria nesse ponto"."""
    serie = {
        "4T25": {"fonte": "BB, Análise do Desempenho 4T25, Tabela 1 (INAD+90d)",
                 "link": "https://www.rad.cvm.gov.br/4t25.pdf", "pagina": "p. 14", "valor": 5.17},
        "1T26": {"fonte": "BB, Análise do Desempenho 1T26, Tabela 1 (INAD+90d)",
                 "link": "https://www.rad.cvm.gov.br/1t26.pdf", "pagina": "p. 13", "valor": 5.05},
        "2T26": {"fonte": "BB, Análise do Desempenho 2T26, Tabela 1 (INAD+90d)",
                 "link": "https://www.rad.cvm.gov.br/2t26.pdf", "pagina": "p. 13", "valor": 5.61},
        "3T26": {"fonte": "BB, Análise do Desempenho 3T26, Tabela 1 (INAD+90d)",
                 "link": "https://www.rad.cvm.gov.br/doc.pdf", "pagina": "p. 13", "valor": 6.08},
    }
    if omitir_tri:
        serie.pop(omitir_tri, None)
    if tri_sem_link:
        serie[tri_sem_link] = {**serie[tri_sem_link], "link": ""}
    reg = {"valor": {"periodo": "3T26", "unidade": "%", "serie": serie}, "data_hora": "04/12/2026 02:22"}
    return {"BBAS3": {"banco_inadimplencia_90d": reg}}


def test_inadimplencia_valor_atual_sem_campo_plano_usa_o_trimestre_mais_recente_da_serie():
    """Formato do ITUB4/SANB11 (sem valor.valor): usa o trimestre mais recente de valor.serie que
    tem fonte própria completa."""
    from tela.dados import _inadimplencia_valor_atual
    s = _inadimplencia_valor_atual("BBAS3", INFO_BANCO, dados=_biblioteca_inadimplencia_serie())
    assert s == {"valor": 6.08, "periodo": "3T26",
                "fonte": "BB, Análise do Desempenho 3T26, Tabela 1 (INAD+90d)",
                "link": "https://www.rad.cvm.gov.br/doc.pdf", "pagina": "p. 13"}


def test_inadimplencia_valor_atual_prioriza_campo_plano_sobre_a_serie():
    """Formato do BBAS3/BBDC4 (valor.valor plano) tem prioridade sobre valor.serie, mesmo quando
    os 2 existem no mesmo registro - nunca mistura trimestre de um formato com valor do outro."""
    from tela.dados import _inadimplencia_valor_atual
    dados = _biblioteca_inadimplencia_serie()
    dados["BBAS3"]["banco_inadimplencia_90d"]["valor"]["valor"] = 99.9
    dados["BBAS3"]["banco_inadimplencia_90d"].update(
        fonte="BB, Análise do Desempenho 3T26, Tabela 1 (INAD+90d)",
        link="https://www.rad.cvm.gov.br/doc.pdf", pagina="p. 13")
    s = _inadimplencia_valor_atual("BBAS3", INFO_BANCO, dados=dados)
    assert s["valor"] == 99.9


def test_inadimplencia_valor_atual_pula_trimestre_mais_recente_sem_fonte_propria():
    """Trimestre mais recente sem fonte própria completa é descartado - nunca usa a fonte de
    outro trimestre como fallback; cai pro trimestre anterior válido."""
    from tela.dados import _inadimplencia_valor_atual
    s = _inadimplencia_valor_atual("BBAS3", INFO_BANCO,
                                   dados=_biblioteca_inadimplencia_serie(tri_sem_link="3T26"))
    assert s["valor"] == 5.61 and s["periodo"] == "2T26"


def test_inadimplencia_valor_atual_trimestre_faltando_cai_pro_anterior():
    from tela.dados import _inadimplencia_valor_atual
    s = _inadimplencia_valor_atual("BBAS3", INFO_BANCO,
                                   dados=_biblioteca_inadimplencia_serie(omitir_tri="3T26"))
    assert s["valor"] == 5.61 and s["periodo"] == "2T26"


def test_inadimplencia_valor_atual_nao_banco_sem_registro_e_none():
    """PETR4 sem registro de banco_inadimplencia_90d na biblioteca (caso real) - nem eh_banco(info)
    nem o fallback de _eh_banco_ou_tem_inadimplencia encontram motivo pra considerar banco."""
    from tela.dados import _inadimplencia_valor_atual
    assert _inadimplencia_valor_atual("PETR4", INFO_PETR4, dados={}) is None


def test_inadimplencia_valor_atual_info_vazio_mas_biblioteca_tem_registro_funciona():
    """Mesmo bug de produção do teste acima (info vazio do Yahoo) - com registro completo na
    biblioteca, o valor aparece mesmo sem info."""
    from tela.dados import _inadimplencia_valor_atual
    s = _inadimplencia_valor_atual("BBAS3", {}, dados=_biblioteca_inadimplencia())
    assert s is not None and s["valor"] == 6.08


_SEM_DADO_INAD = {"valor": None, "periodo": None, "fonte": None, "link": None, "pagina": None}


def test_inadimplencia_valor_atual_sem_fonte_completa_mostra_sentinela_sem_dado():
    """Bug real do BPAC11 (05/12/2026, 2ª revisão): banco de verdade, registro sem fonte completa
    -> sentinela "sem dado", nunca `None` (que apagaria a linha inteira)."""
    from tela.dados import _inadimplencia_valor_atual
    assert _inadimplencia_valor_atual("BBAS3", INFO_BANCO, dados=_biblioteca_inadimplencia(fonte="incompleta")) == _SEM_DADO_INAD


def test_inadimplencia_valor_atual_sem_dado_na_biblioteca_mostra_sentinela_sem_dado():
    """Mesmo bug: banco de verdade sem NENHUM registro ainda -> sentinela "sem dado", nunca `None`."""
    from tela.dados import _inadimplencia_valor_atual
    assert _inadimplencia_valor_atual("BBAS3", INFO_BANCO, dados={}) == _SEM_DADO_INAD


def test_inadimplencia_valor_atual_bbdc4_real_pega_campo_plano_com_info_vazio():
    """BBDC4 (04/12/2026, PR de layout): lê o utils/biblioteca.json REAL (não mockado) - prova que
    o trimestre mais recente salvo aparece (sem número fixo: o robô traz um novo por trimestre), e que info={} (bug de produção do Yahoo) não
    derruba a detecção de banco."""
    import json as _json
    from pathlib import Path as _Path
    from tela.dados import _inadimplencia_valor_atual
    biblioteca = _json.loads((_Path(__file__).parent.parent / "utils" / "biblioteca.json").read_text(encoding="utf-8"))
    reg = biblioteca["BBDC4"]["banco_inadimplencia_90d"]
    import datetime as dt
    reg["data_hora"] = f"{dt.date.today():%d/%m/%Y} 00:00"
    from utils.biblioteca import janela_4_trimestres
    ultimo = janela_4_trimestres(reg["valor"]["serie"])[-1]
    s = _inadimplencia_valor_atual("BBDC4", {}, dados=biblioteca)
    assert s is not None and (s["valor"], s["periodo"]) == (reg["valor"]["serie"][ultimo]["valor"], ultimo)


# ---------------- _alerta_bancario (04/12/2026, padronização do alerta - pedido do usuário:
# PR #115 tinha criado 2 visuais diferentes pra BBAS3 e BBDC4; fonte ÚNICA de dado pros 2) ----------

def _card(chave, titulo_curto, linha, texto, fontes, **extra):
    base = {"chave": chave, "tituloCurto": titulo_curto, "linhaAlerta": linha, "titulo": titulo_curto,
           "texto": texto, "fontes": fontes, "pontos": None, "somaAntes": None, "somaDepois": None,
           "unidadePontos": None, "valorUnico": None, "triUnico": None}
    base.update(extra)
    return base


FONTE_CARD = [{"trimestre": "3T26", "fonte": "Bradesco", "link": "https://www.rad.cvm.gov.br/x", "pagina": "p. 41"}]


def test_alerta_bancario_nenhum_dos_2_e_none():
    assert _alerta_bancario(None, None) is None


def test_alerta_bancario_so_bancoalerta_bbdc4_like():
    """BBDC4 real: `selo` sem motivos de Lucro/ROE/Dividendo (só a Inadimplência, "sem dado" nesse
    cenário) e bancoAlerta com 1 card (Lucro) -> 1 de 3 fundamentos -> escada por dados (05/12/2026,
    7ª revisão): nivel 1, titulo "Observar: <linha>", nunca o texto fixo antigo "Atenção aos
    fundamentos" (título/cor/texto sempre calculados juntos a partir da contagem final)."""
    banco_alerta = {"nomeBanco": "Bradesco", "cards": [
        _card("lucro", "Lucro", "Lucro em queda (R$ 1,22 bi)", "Lucro em queda: mais...", FONTE_CARD,
             pontos=[{"label": "4T25", "valor": 4.1}, {"label": "1T26", "valor": 4.2},
                    {"label": "2T26", "valor": 1.3}, {"label": "3T26", "valor": 1.2}],
             somaAntes=8.3, somaDepois=2.5, unidadePontos="bi"),
    ]}
    selo = {"nivel": None, "titulo": None, "subtexto": None, "motivos": [],
           "inadimplencia": {"valor": None, "periodo": None, "fonte": None, "link": None, "pagina": None}}
    A = _alerta_bancario(selo, banco_alerta)
    assert A is not None
    assert A["nivel"] == 1 and A["titulo"] == "Observar: Lucro em queda (R$ 1,22 bi)" and A["nomeBanco"] == "Bradesco"
    assert A["subtexto"] == "Lucro, ROE e dividendo: 1 de 3 em alerta. A inadimplência ainda não tem 4 trimestres para comparar."
    chaves = [m["chave"] for m in A["motivos"]]
    assert chaves == ["inadimplencia", "lucro"]
    cards_chaves = [c["chave"] for c in A["cards"]]
    assert cards_chaves == ["inadimplencia", "lucro"] and A["cards"][1]["titulo"] == "Lucro"
    assert A["cards"][1]["cor"] == "amarelo"


def test_alerta_bancario_funde_selo_e_bancoalerta_sem_duplicar_metrica():
    """BBAS3 real: Selo E bancoAlerta têm Lucro/ROE/Dividendo - cada métrica aparece só 1 vez em
    "motivos", mas o card detalhado (titulo/texto/fonte por trimestre) continua vindo de
    bancoAlerta mesmo quando o Selo também cobre a métrica - nunca descarta a fonte detalhada só
    porque o Selo decidiu primeiro. A Inadimplência (05/12/2026, 3ª revisão - decisão travada do
    usuário: "bloco único, sem duplicar") agora entra como PRIMEIRO item de motivos/cards.
    Escada por dados (05/12/2026, 6ª revisão): nivel/titulo/subtexto SEMPRE da contagem final
    `afetados` (Selo + bancoAlerta fundidos: aqui só "lucro" -> 1 fundamento -> nivel 1, "Observar:
    Lucro em queda", amarelo), nunca o nivel/titulo que o Selo tinha isolado (3, "Fundamentos em
    alerta" - só pra provar que esse valor antigo é ignorado)."""
    lucro_prova = _tendencia_detalhe([{"label": "4T25", "valor": 4}, {"label": "1T26", "valor": 3},
                                      {"label": "2T26", "valor": 3}, {"label": "3T26", "valor": 1}])
    inad_cru = {"valor": 6.08, "periodo": "3T26", "fonte": "f", "link": "https://x", "pagina": "p", "pontos": None}
    selo = {"nivel": 3, "titulo": "Fundamentos em alerta", "subtexto": "sub",
           "motivos": ["Lucro em queda"],
           "prova": {"lucro": lucro_prova, "roe": None, "dividendo": None, "lucroPorAcao": False},
           "inadimplencia": inad_cru}
    banco_alerta = {"nomeBanco": "Banco do Brasil", "cards": [
        _card("lucro", "Lucro", "Lucro em queda (R$ 1,22 bi)", "texto lucro", FONTE_CARD),
    ]}
    A = _alerta_bancario(selo, banco_alerta)
    assert A["nivel"] == 1 and A["titulo"] == "Observar: Lucro em queda" and A["nomeBanco"] == "Banco do Brasil"
    assert A["subtexto"] == "Lucro, ROE e dividendo: 1 de 3 em alerta. A inadimplência ainda não tem 4 trimestres para comparar."
    chaves = [m["chave"] for m in A["motivos"]]
    assert chaves == ["inadimplencia", "lucro"]
    assert chaves.count("lucro") == 1   # nunca duplica a métrica, mesmo cobrindo os 2 sistemas
    cards_chaves = [c["chave"] for c in A["cards"]]
    assert cards_chaves == ["inadimplencia", "lucro"]   # card detalhado continua vindo de bancoAlerta
    assert A["cards"][1]["texto"] == "texto lucro"
    # cor ÚNICA pro bloco inteiro: a escada de afetados finais (Selo + bancoAlerta fundidos = só
    # "lucro" -> 1 fundamento -> amarelo), nunca o nível 3 do Selo isolado (que daria vermelho).
    assert A["cards"][1]["cor"] == "amarelo"
    assert A["inadimplencia"]["chave"] == "inadimplencia" and A["inadimplencia"]["cor"] == "amarelo"


def test_alerta_bancario_inadimplencia_real_sem_fundamento_ganha_card_neutro_bbdc4_like():
    """BBDC4/BBDC3 real (05/12/2026, 7ª revisão, bug reportado pelo usuário - trava final): 0 dos 3
    fundamentos (Lucro/ROE/Dividendo) em queda, mas a Inadimplência do próprio banco tem valor real
    - tinha alerta no bloco detalhado de baixo e NENHUM card no topo. Agora ganha card NEUTRO (nivel
    None, sem cor de escada - Inadimplência nunca entra na escada): titulo é só o da Inadimplência
    (`resumoLinha`), NUNCA com o prefixo "Observar:" (isso sugeriria que ela conta pra escada, o
    que é expressamente proibido)."""
    inad_cru = {"valor": 4.60, "periodo": "3T26", "fonte": "f", "link": "https://x", "pagina": "p", "pontos": None}
    selo = {"inadimplencia": inad_cru}
    A = _alerta_bancario(selo, None)
    assert A is not None
    assert A["nivel"] is None
    assert A["titulo"] == "Inadimplência >90 dias: 4,60%"
    assert A["subtexto"] == "Lucro, ROE e Dividendo não estão em queda."
    assert len(A["cards"]) == 1 and A["cards"][0]["chave"] == "inadimplencia" and A["cards"][0]["cor"] is None
    assert A["inadimplencia"]["cor"] is None


def test_alerta_bancario_banco_confirmado_sem_dado_de_inadimplencia_mostra_sem_dado():
    """Banco confirmado (gate `_eh_banco_ou_tem_inadimplencia`), 0 de 3 fundamentos, mas ainda SEM
    registro de Inadimplência em biblioteca.json - a sentinela "sem dado" (nunca None, nunca
    escondida: regra travada do usuário, "se não tiver dado, mostra 'sem dado', não esconde e não
    inventa") também ganha card no topo, igual o valor real, só que com o texto neutro."""
    inad_sentinela = {"valor": None, "periodo": None, "fonte": None, "link": None, "pagina": None}
    selo = {"inadimplencia": inad_sentinela}
    A = _alerta_bancario(selo, None)
    assert A is not None
    assert A["nivel"] is None
    assert A["titulo"] == "Inadimplência >90 dias: sem dado"
    assert A["subtexto"] == "Lucro, ROE e Dividendo não estão em queda."
    assert A["cards"][0]["cor"] is None


def test_alerta_bancario_contagem_final_corrige_nivel_do_selo_isolado_sanb11_like():
    """SANB11 real (05/12/2026, 7ª revisão, bug reportado pelo usuário): o Selo via sozinho só
    "Lucro em queda" (1 fundamento, nivel 1), mas bancoAlerta acrescenta o ROE depois (só em
    biblioteca.json) - a contagem final é 2 de 3, então nivel/titulo/subtexto/cor TODOS têm que
    virar o nível 2 (laranja, "Fundamentos em alerta", subtexto "2 fundamentos em alerta" - sem
    frase de marketing), nunca o nivel 1 do Selo isolado (bug real: título dizia 1 fundamento,
    subtexto dizia 2, numa mistura que não batia em lugar nenhum)."""
    lucro_prova = _tendencia_detalhe([{"label": "4T25", "valor": 4}, {"label": "1T26", "valor": 3},
                                      {"label": "2T26", "valor": 3}, {"label": "3T26", "valor": 1}])
    selo = {"nivel": 1, "titulo": "Observar: Lucro em queda", "subtexto": "1 fundamento em alerta.",
           "motivos": ["Lucro em queda"],
           "prova": {"lucro": lucro_prova, "roe": None, "dividendo": None, "lucroPorAcao": False},
           "inadimplencia": {"valor": 3.40, "periodo": "3T26", "fonte": "f", "link": "https://x",
                             "pagina": "p", "pontos": None}}
    banco_alerta = {"nomeBanco": "Santander", "cards": [
        _card("roe", "ROE", "ROE em queda (11,9%)", "texto roe", FONTE_CARD),
    ]}
    A = _alerta_bancario(selo, banco_alerta)
    assert A["nivel"] == 2
    assert A["titulo"] == "Fundamentos em alerta"
    assert A["subtexto"] == "Lucro, ROE e dividendo: 2 de 3 em alerta. A inadimplência ainda não tem 4 trimestres para comparar."
    chaves = [m["chave"] for m in A["motivos"]]
    assert chaves == ["inadimplencia", "lucro", "roe"]
    assert all(c["cor"] == "laranja" for c in A["cards"])


def test_alerta_bancario_nao_banco_sem_inadimplencia_nunca_ganha_card_de_fundamento():
    """Selo de uma empresa que NÃO é banco (sem `selo["inadimplencia"]` - nunca passou pelo gate
    de `_eh_banco_ou_tem_inadimplencia`): motivo aparece na evolução/barras, mas SEM card no bloco
    "Alerta - [Nome]" - senão PETR4 com Lucro em queda ganharia um bloco que não deveria existir
    (card genérico do Selo, `_card_generico_selo`, é SÓ pra banco - ver `test_alerta_bancario_
    banco_sem_bancoalerta_ganha_card_generico_do_selo` abaixo, modelo BRSR6)."""
    lucro_prova = _tendencia_detalhe([{"label": "4T25", "valor": 4}, {"label": "1T26", "valor": 3},
                                      {"label": "2T26", "valor": 3}, {"label": "3T26", "valor": 1}])
    selo = {"nivel": 2, "titulo": "Fundamentos em alerta", "subtexto": "sub",
           "motivos": ["Lucro em queda"],
           "prova": {"lucro": lucro_prova, "roe": None, "dividendo": None, "lucroPorAcao": False,
                     "inadimplencia": None}}
    A = _alerta_bancario(selo, None)
    assert A is not None and A["nomeBanco"] is None
    assert len(A["motivos"]) == 1 and A["motivos"][0]["chave"] == "lucro"
    assert A["cards"] == []


def test_alerta_bancario_banco_sem_bancoalerta_ganha_card_generico_do_selo():
    """Modelo BRSR6 (05/12/2026, 3ª revisão - bug real: biblioteca.json só tem banco_roe (1
    trimestre) e banco_inadimplencia_90d pra esse banco, sem banco_lucro_trimestral nem
    banco_dividendo_por_acao - `bancoAlerta` (bb.montar_alerta) devolve None, mas o Selo (contabil_
    br.json/dados_fixos.json) já tem os 4 trimestres de Lucro/ROE/Dividendo). Sendo BANCO (`selo
    ["inadimplencia"]` não-None), o card de fundamentos aparece mesmo sem bancoAlerta - com fonte
    genérica "CVM" (B3) / "SEC EDGAR" (EUA), sem link por trimestre (decisão travada do usuário)."""
    lucro_prova = _tendencia_detalhe([{"label": "4T25", "valor": 4e9}, {"label": "1T26", "valor": 3e9},
                                      {"label": "2T26", "valor": 3e9}, {"label": "3T26", "valor": 1e9}])
    roe_prova = {**_tendencia_detalhe([{"label": "4T25", "valor": 0.1}, {"label": "1T26", "valor": 0.09},
                                       {"label": "2T26", "valor": 0.08}, {"label": "3T26", "valor": 0.02}]),
                "atual": 0.02}
    dividendo_prova = _tendencia_detalhe([{"label": "4T25", "valor": 0.3}, {"label": "1T26", "valor": 0.2},
                                          {"label": "2T26", "valor": 0.2}, {"label": "3T26", "valor": 0.1}])
    selo = {"nivel": 2, "titulo": "Fundamentos em alerta", "subtexto": "sub",
           "motivos": ["Lucro em queda", "ROE em queda (2,0%)", "Dividendo reduzido"],
           "prova": {"lucro": lucro_prova, "roe": roe_prova, "dividendo": dividendo_prova, "lucroPorAcao": False},
           "inadimplencia": {"valor": 4.74, "periodo": "3T26", "fonte": "f", "link": "https://x",
                             "pagina": "p", "pontos": None}}
    A = _alerta_bancario(selo, None, nome_banco="Banrisul")
    assert A is not None and A["nomeBanco"] == "Banrisul"
    cards_chaves = [c["chave"] for c in A["cards"]]
    assert cards_chaves == ["inadimplencia", "lucro", "roe", "dividendo"]
    for c in A["cards"][1:]:
        assert c["titulo"] and c["texto"]
        assert c["fontes"] == [{"trimestre": None, "fonte": "CVM", "link": None, "pagina": None}]
    assert "R$ 1,00 bi" in A["cards"][1]["titulo"]  # lucro em reais totais (B3, lucroPorAcao=False)


def test_dividendos_por_ano():
    """27/12/2026 (pedido do usuário): barras de dividendos por ano no Conservador."""
    import pandas as pd
    from calculos import dividendos_por_ano
    dias = pd.bdate_range("2021-06-01", "2026-12-24", tz="America/New_York")
    h = pd.DataFrame({"Close": 10.0, "Dividends": 0.0}, index=dias)
    assert dividendos_por_ano(h) == [] and dividendos_por_ano(h[["Close"]]) == [] and dividendos_por_ano(None) == []
    for dia, v in (("2021-07-01", 9), ("2022-03-01", 1), ("2022-09-01", .5), ("2024-03-01", 2), ("2026-03-02", .25)):
        h.loc[pd.Timestamp(dia, tz="America/New_York"), "Dividends"] = v
    p = dividendos_por_ano(h)
    assert [(x["ano"], x["valor"]) for x in p] == [(2022, 1.5), (2023, 0), (2024, 2), (2025, 0), (2026, .25)]
    assert [x["emCurso"] for x in p] == [False] * 4 + [True]
    assert [x["ano"] for x in dividendos_por_ano(h[h.index.year >= 2025].iloc[60:])] == []      # ano pela metade não entra
