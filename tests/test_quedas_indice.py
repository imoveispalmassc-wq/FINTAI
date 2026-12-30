"""Quedas de 4% contra o índice (regra do usuário, 23/12/2026)."""
import pandas as pd
import pytest

from tela.montagem_js import js_da_tela
from tela.quedas_indice import blocos_do_indice

FECHADO = lambda dia: True


def _lado(nome, lado):
    def conta(h, i, fechado):
        r = blocos_do_indice(h, i, fechado)
        return r and {**r[nome], **r[nome][lado]}
    return conta


quedas_contra_indice, altas_contra_indice = _lado("contra", "queda"), _lado("contra", "alta")
dias_de_queda_do_indice, dias_de_alta_do_indice = _lado("indice", "queda"), _lado("indice", "alta")


def _par(n=800, fim="2026-12-22", quedas=(), **prov):
    """Índice parado e ação parada, menos nos dias de `quedas` {posição: % da ação}."""
    idx = pd.bdate_range(end=fim, periods=n, tz="America/New_York")
    c, v = [], 100.0
    for i in range(n):
        v *= 1 + dict(quedas).get(i, 0) / 100
        c.append(v)
    h = pd.DataFrame({"Close": c, "Dividends": 0.0}, idx)
    for pos, valor in prov.get("prov", {}).items():
        h.iloc[pos, 1] = valor
    return h, pd.DataFrame({"Close": 1000.0}, idx)


def test_conta_so_quatro_pontos_ou_mais_e_lista_do_mais_novo():
    h, i = _par(quedas=[(790, -4.0), (795, -3.9), (797, -6.0)])
    r = quedas_contra_indice(h, i, FECHADO)
    assert r["dias"] == 2 and [x["dif"] for x in r["lista"]] == [-6.0, -4.0]
    assert [x["valorIndice"] for x in r["lista"]] == [1000.0, 1000.0]             # fechamento do índice no mesmo dia


def test_vale_a_diferenca_e_nao_a_queda_da_acao():
    h, i = _par(quedas=[(797, -6.0)])
    i.iloc[797:] *= 0.95                                         # o índice caiu junto: diferença de 1 ponto
    assert quedas_contra_indice(h, i, FECHADO)["lista"] == []
    i.iloc[790:] *= 1.05                                         # índice subiu e a ação ficou parada: conta
    assert quedas_contra_indice(h, i, FECHADO)["lista"][0]["acao"] == 0


def test_data_ex_de_provento_grande_nao_conta():
    h, i = _par(quedas=[(797, -5.0)], prov={797: 5.0})
    assert quedas_contra_indice(h, i, FECHADO)["lista"] == []


def test_pregao_aberto_e_dia_sem_indice_ficam_fora():
    h, i = _par(quedas=[(799, -9.0)])
    assert quedas_contra_indice(h, i, lambda dia: dia < h.index[-1].date())["lista"] == []
    h, i = _par(quedas=[(790, -9.0)])
    assert quedas_contra_indice(h, i.drop(index=i.index[789]), FECHADO)["lista"] == []       # variação do índice seria de 2 dias
    assert quedas_contra_indice(h, None, FECHADO) is None


def test_so_os_ultimos_12_meses():
    """Pedido do usuário (24/12/2026): sem anos antigos. Vale o mês atual e os 11 anteriores."""
    h, i = _par(quedas=[(300, -9.0), (790, -5.0)])               # a primeira é de 2025
    r = quedas_contra_indice(h, i, FECHADO)
    assert r["dias"] == 1 and r["inicio"] == "01/01/2026" and r["ate"] == "22/12/2026"
    js = js_da_tela("detalhe")
    assert "porAno" not in js and "data-ano" not in js


def test_depois_compara_com_dia_qualquer_e_some_com_poucos_casos():
    h, i = _par(quedas=[(560 + 18 * k, -5.0) for k in range(9)])
    assert quedas_contra_indice(h, i, FECHADO)["depois"] == []
    h, i = _par(quedas=[(560 + 18 * k, -5.0) for k in range(12)] + [(563 + 18 * k, 2.0) for k in range(12)])
    d5 = quedas_contra_indice(h, i, FECHADO)["depois"][0]
    assert (d5["pregoes"], d5["casos"], d5["pct"]) == (5, 12, 100) and d5["geral"] < 50


def test_so_no_quantitativo():
    assert "if (modo !== 'simons' || !B) { cx.innerHTML = ''; return; }" in js_da_tela("detalhe")


def test_quantitativo_nao_repete_blocos_das_outras_abas():
    js = js_da_tela("detalhe")
    assert "tendencia: ['graham'], minmax: ['graham'], 'modo-bloco': ['graham', 'lynch']," in js
    assert "régua fixa" not in js.lower() and "Média de 200 dias e classificação" not in js
    assert "da média de 200 dias (${din(sm.mm200)})" in js                 # continua no texto do topo


def test_dias_em_que_o_indice_caiu_um_por_cento():
    h, i = _par(quedas=[(790, -3.0), (795, 2.0), (797, -9.0)])
    for pos, pct in ((790, -1.0), (793, -0.98), (795, -2.0)):     # 797: só a ação caiu, não entra
        i.iloc[pos:] *= 1 + pct / 100
    r = dias_de_queda_do_indice(h, i, FECHADO)
    assert {k: r[k] for k in ("dias", "acao", "indice", "alem", "contra")} == {"dias": 2, "acao": -0.5, "indice": -1.5, "alem": 1, "contra": 1}
    assert [(x["indice"], x["acao"], x["dif"]) for x in r["lista"]] == [(-2.0, 2.0, 4.0), (-1.0, -3.0, -2.0)]
    vazio = dias_de_queda_do_indice(*_par(), FECHADO)
    assert vazio["dias"] == 0 and vazio["acao"] is None          # sem dia assim: sem média, nunca 0
    assert dias_de_queda_do_indice(h, None, FECHADO) is None


def test_quantitativo_esconde_os_graficos_das_outras_abas():
    app = open("app.py", encoding="utf-8").read()
    for bloco in ("lpa_evolucao_bloco_", "trimestres_bloco_", "retorno_bloco_"):
        assert f'html[data-fintai-modo="simons"] [class*="st-key-{bloco}"]' in app and f'key=f"{bloco}' in app
    assert "setAttribute('data-fintai-modo', modo)" in js_da_tela("detalhe_fundo")


def test_preco_e_classificacao_no_topo_so_no_quantitativo():
    assert "$('grafico')[modo === 'simons' ? 'before' : 'after']($('decisao'));" in js_da_tela("detalhe")


def test_altas_sao_o_espelho_das_quedas():
    h, i = _par(quedas=[(790, 4.0), (793, 3.9), (795, 7.0), (797, -5.0)])
    r = altas_contra_indice(h, i, FECHADO)
    assert r["dias"] == 2 and [x["dif"] for x in r["lista"]] == [7.0, 4.0]
    for pos, pct in ((790, 1.0), (795, 2.0), (797, 3.0)):
        i.iloc[pos:] *= 1 + pct / 100
    a = dias_de_alta_do_indice(h, i, FECHADO)
    assert (a["dias"], a["acao"], a["indice"], a["alem"], a["contra"]) == (3, 2.0, 2.0, 2, 1)


def test_quadro_do_dia_seguinte_saiu():
    assert "O que aconteceu no dia seguinte" not in js_da_tela("detalhe")


def test_queda_do_topo_hoje():
    h, i = _par(quedas=[(560, -20.0), (580, 60.0), (790, -10.0), (795, 5.0)])
    r = blocos_do_indice(h, i, FECHADO)["topo"]
    assert r["hoje"]["acao"]["pct"] == -5.5 and r["hoje"]["indice"]["pct"] == 0


def test_movimento_curto_saiu_da_tela():
    js = js_da_tela("detalhe")
    assert "<h2>Movimento curto" not in js and "sm.entrada" not in js


def _minimas(h, i, fechado=FECHADO):
    return blocos_do_indice(h, i, fechado)["minimas"]


def test_media_das_minimas_tem_sempre_12_numeros():
    h, i = _par(quedas=[(795, -5.0)])
    m = _minimas(h, i)
    assert [x["mes"] for x in m["meses"]][0::11] == ["jan/26", "dez/26"] and len(m["meses"]) == 12
    assert m["meses"][-1]["acao"]["grau"] == 4 and m["meses"][-1]["acao"]["valor"] == 95.0
    assert m["meses"][0]["acao"]["grau"] is None and m["meses"][0]["acao"]["valor"] == 100.0       # sem queda: menor fechamento do mês
    assert m["acao"]["media"] == round((100 * 11 + 95) / 12, 4) and m["acao"]["abaixo"] and not m["indice"]["abaixo"] and not m["fecha"]


def test_mes_sem_queda_de_4_usa_a_de_3_2_ou_1():
    for pct, grau in ((-4.0, 4), (-3.2, 3), (-2.0, 2), (-1.5, 1), (-0.5, None)):
        assert _minimas(*_par(quedas=[(795, pct)]))["meses"][-1]["acao"]["grau"] == grau
    # com queda de 4 no mês, vale o menor fechamento só entre os dias de queda de 4, mesmo com outro dia mais baixo
    m = _minimas(*_par(quedas=[(790, -5.0), (793, -3.0)]))["meses"][-1]["acao"]
    assert m["grau"] == 4 and m["valor"] == 95.0


def test_fecha_so_com_acao_e_indice_abaixo_da_media():
    h, i = _par(quedas=[(795, -5.0)])
    i.iloc[797:] *= 0.98
    m = _minimas(h, i)
    assert m["fecha"] and m["meses"][-1]["indice"] == {"dia": h.index[797].strftime("%d/%m"), "valor": 980.0, "grau": 1.0, "i": m["meses"][-1]["indice"]["i"]}
    assert round(m["serie"]["indice"][m["meses"][-1]["indice"]["i"]], 1) == m["indice"]["dist"]                 # o ponto do gráfico é o do dia
    h.iloc[799, 0] = 200.0                                                # o pregão de hoje, aberto, não muda nada
    assert _minimas(h, i, lambda dia: dia < h.index[-1].date())["acao"]["hoje"] == 95.0


def test_menos_de_12_meses_nao_tem_media():
    assert _minimas(*_par(n=200)) is None


def test_quadro_das_minimas_na_tela():
    js = js_da_tela("detalhe")
    assert "${extremosTabela(alta)}" in js and "cx.innerHTML = extremosGrafico(abaExtra === 'alta'); return;" in js
    assert "Tarjas: ${" not in js


def test_maximas_sao_o_espelho_das_minimas():
    h, i = _par(quedas=[(790, 5.0), (793, 3.0), (796, -10.0)])
    i.iloc[797:] *= 1.02
    m = blocos_do_indice(h, i, FECHADO)["maximas"]
    ult = m["meses"][-1]
    assert ult["acao"]["grau"] == 4 and ult["acao"]["valor"] == 105.0          # só os dias de alta de 4, mesmo com outro dia mais alto
    assert ult["indice"]["grau"] == 1.0 and ult["indice"]["valor"] == 1020.0
    assert len(m["meses"]) == 12 and m["meses"][0]["acao"]["grau"] is None and "fecha" not in m
    assert m["acao"]["media"] == round((100 * 11 + 105) / 12, 4)


def test_uma_janela_so_e_ordem_das_abas():
    """Pedidos do usuário (24/12/2026): o bloco de 1% virou uma linha no de 4%; Mín. antes do 10D e Alta depois da Máx."""
    js = js_da_tela("detalhe")
    assert "gqindice" not in js and "listaDias" not in js and "ou mais (${I.dias}" in js
    assert js.index('data-e="min"') < js.index("${ESCALAS.map(([k, r])") < js.index('data-e="alta"')


def test_entrada_no_brasil_conta_os_dividendos_no_preco_da_tela():
    """28/12/2026: o Ibovespa já inclui dividendos, então a entrada da ação usa o preço ajustado; fundo e dia anterior são fechamentos reais."""
    h, i = _par(quedas=[(795, -20.0)], prov={795: 20.0})
    sem = blocos_do_indice(h.assign(**{"Adj Close": h["Close"]}), i, FECHADO, True)["minimas"]
    h["Adj Close"] = 80.0                                          # o ajustado fica parado: só caiu pelo dividendo
    m = blocos_do_indice(h, i, FECHADO, True)["minimas"]
    assert m["semLimite"] and m["acao"] == sem["acao"] and m["acao"]["hoje"] == 80.0
    assert m["entrada"]["acao"] == {"entrada": 80.0, "fundo": 80.0, "antes": sem["entrada"]["acao"]["antes"]}
    assert m["entrada"]["indice"] == sem["entrada"]["indice"]
    assert blocos_do_indice(h.drop(columns="Adj Close"), i, FECHADO, True)["minimas"]["entrada"]["acao"]["fundo"] == 80.0


def test_entrada_e_fundo_nos_eua():
    h, i = _par(quedas=[(795, -6.0)])
    m = blocos_do_indice(h, i, FECHADO)["minimas"]
    e = m["entrada"]
    assert "semLimite" not in m
    assert e["acao"]["fundo"] == 94.0 and e["acao"]["antes"] == 100.0 and e["indice"] == {"entrada": 1000.0, "fundo": 1000.0, "antes": 1000.0}
    assert e["acao"]["entrada"] == pytest.approx(94.0)            # só uma queda mais funda que a média: a linha é ela


def test_fundo_olha_os_12_meses_da_entrada():
    """30/12/2026, pedido do usuário (SK Hynix): com 3 meses, o preço batia no fundo e a entrada ainda estava longe."""
    h, i = _par(quedas=[(650, -30.0)])                             # queda de mais de 3 meses atrás, já recuperada
    h.iloc[660:, h.columns.get_loc("Close")] = 100.0
    assert blocos_do_indice(h, i, FECHADO)["minimas"]["entrada"]["acao"]["fundo"] == h["Close"].iloc[-245:].min() < h["Close"].iloc[-60:].min()


def test_entrada_no_primeiro_pregao_do_mes_e_com_12_meses_exatos():
    h, i = _par(fim="2026-12-01", quedas=[(700, -6.0)])
    assert blocos_do_indice(h, i, FECHADO)["minimas"]["entrada"]["acao"]["entrada"] > 0
    curta = h[h.index >= "2026-01-05"]
    assert blocos_do_indice(curta, i, FECHADO)["minimas"]["entrada"]["acao"]["entrada"] > 0


def test_minimas_de_agora_com_o_pregao_aberto():
    from tela.quedas_indice import minimas_agora
    h, i = _par(quedas={797: -6.0, 799: -3.0})
    dia = h.index[-1]
    aberto, hoje = (lambda d: d < dia.date()), pd.DataFrame({"Close": [99.0, 98.0]}, [dia + pd.Timedelta(hours=10), dia + pd.Timedelta(hours=11)])
    ontem, agora = blocos_do_indice(h, i, aberto)["minimas"], minimas_agora(h, i, hoje, aberto)
    assert agora["acao"]["hoje"] == pytest.approx(h["Close"].iloc[-1], abs=1e-4) and agora["indice"]["hoje"] == 98.0      # o de agora, não o da série diária
    assert ontem["acao"]["hoje"] == pytest.approx(h["Close"].iloc[-2], abs=1e-4) and "meses" not in agora
    # é a conta do fechamento, com o preço de agora no lugar dele
    fim = i.copy()
    fim.iloc[-1] = 98.0
    assert agora["entrada"] == blocos_do_indice(h, fim, FECHADO)["minimas"]["entrada"]
    assert minimas_agora(h, i, hoje, FECHADO) is None and minimas_agora(h, i, None, aberto) is None
    assert minimas_agora(h.iloc[:-1], i, hoje, aberto) is None            # ação sem negócio hoje


def test_acao_parada_ha_mais_de_um_ano_usa_o_historico_todo():
    """A conta corta o histórico antes de começar; se o último pregão em comum é antigo, não pode perder meses."""
    h, i = _par(quedas=[(395, -5.0)])
    curto = h.iloc[:400]
    assert blocos_do_indice(curto, i, FECHADO) == blocos_do_indice(curto, i.iloc[:400], FECHADO)
    a, b = h.drop(h.index[400:796]), i.iloc[:796].drop(i.index[400:500])      # os dois têm dias recentes, mas não os mesmos
    r = blocos_do_indice(a, b, FECHADO)
    assert r["contra"]["queda"]["dias"] == 1 and r["contra"]["ate"] == f"{h.index[399]:%d/%m/%Y}"
