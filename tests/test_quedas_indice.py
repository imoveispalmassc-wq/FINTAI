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
    assert r["porAno"][0] == {"ano": 2026, "dias": 2} and [x["dif"] for x in r["dias"][0]] == [-6.0, -4.0]
    assert [x["valorIndice"] for x in r["dias"][0]] == [1000.0, 1000.0]             # fechamento do índice no mesmo dia


def test_vale_a_diferenca_e_nao_a_queda_da_acao():
    h, i = _par(quedas=[(797, -6.0)])
    i.iloc[797:] *= 0.95                                         # o índice caiu junto: diferença de 1 ponto
    assert quedas_contra_indice(h, i, FECHADO)["dias"][0] == []
    i.iloc[790:] *= 1.05                                         # índice subiu e a ação ficou parada: conta
    assert quedas_contra_indice(h, i, FECHADO)["dias"][0][0]["acao"] == 0


def test_data_ex_de_provento_grande_nao_conta():
    h, i = _par(quedas=[(797, -5.0)], prov={797: 5.0})
    assert quedas_contra_indice(h, i, FECHADO)["dias"][0] == []


def test_pregao_aberto_e_dia_sem_indice_ficam_fora():
    h, i = _par(quedas=[(799, -9.0)])
    assert quedas_contra_indice(h, i, lambda dia: dia < h.index[-1].date())["dias"][0] == []
    h, i = _par(quedas=[(790, -9.0)])
    assert quedas_contra_indice(h, i.drop(index=i.index[789]), FECHADO)["dias"][0] == []       # variação do índice seria de 2 dias
    assert quedas_contra_indice(h, None, FECHADO) is None


def test_ano_pela_metade_fica_fora_da_media():
    h, i = _par(n=400)                                           # começa em junho de 2025
    r = quedas_contra_indice(h, i, FECHADO)
    assert [x["ano"] for x in r["porAno"]] == [2026] and r["media"] is None and r["inicio"] is None
    assert quedas_contra_indice(*_par(n=100), FECHADO)["inicio"]


def test_depois_compara_com_dia_qualquer_e_some_com_poucos_casos():
    h, i = _par(quedas=[(200 + 40 * k, -5.0) for k in range(9)])
    assert quedas_contra_indice(h, i, FECHADO)["depois"] == []
    h, i = _par(quedas=[(200 + 40 * k, -5.0) for k in range(12)] + [(203 + 40 * k, 2.0) for k in range(12)])
    d5 = quedas_contra_indice(h, i, FECHADO)["depois"][0]
    assert (d5["pregoes"], d5["casos"], d5["pct"]) == (5, 12, 100) and d5["geral"] < 20


def test_so_no_quantitativo():
    assert "if (modo !== 'simons' || !B) { cx.innerHTML = ''; return; }" in js_da_tela("detalhe")


def test_quantitativo_nao_repete_blocos_das_outras_abas():
    js = js_da_tela("detalhe")
    assert "tendencia: ['graham', 'lynch'], minmax: ['graham'], 'modo-bloco': ['graham', 'lynch'] };" in js
    assert "régua fixa" not in js.lower() and "Média de 200 dias e classificação" not in js
    assert "da média de 200 dias (${din(sm.mm200)})" in js                 # continua no texto do topo


def test_dias_em_que_o_indice_caiu_um_por_cento():
    h, i = _par(quedas=[(790, -3.0), (795, 2.0), (797, -9.0)])
    for pos, pct in ((790, -1.0), (793, -0.98), (795, -2.0)):     # 797: só a ação caiu, não entra
        i.iloc[pos:] *= 1 + pct / 100
    r = dias_de_queda_do_indice(h, i, FECHADO)
    assert r["porAno"][0] == {"ano": 2026, "dias": 2, "acao": -0.5, "indice": -1.5, "alem": 1, "contra": 1}
    assert [(x["indice"], x["acao"], x["dif"]) for x in r["dias"][0]] == [(-2.0, 2.0, 4.0), (-1.0, -3.0, -2.0)]
    assert r["media"] == 0.0                                     # dias por ano nos anos anteriores
    assert r["porAno"][1]["dias"] == 0 and r["porAno"][1]["acao"] is None      # sem dia assim: sem média, nunca 0
    assert dias_de_queda_do_indice(h, None, FECHADO) is None


def test_quantitativo_esconde_os_graficos_das_outras_abas():
    app = open("app.py", encoding="utf-8").read()
    for bloco in ("lpa_evolucao_bloco_", "retorno_bloco_"):
        assert f'html[data-fintai-modo="simons"] [class*="st-key-{bloco}"]' in app and f'key=f"{bloco}' in app
    assert "setAttribute('data-fintai-modo', modo)" in js_da_tela("detalhe_fundo")


def test_preco_e_classificacao_no_topo_so_no_quantitativo():
    assert "$('grafico')[modo === 'simons' ? 'before' : 'after']($('decisao'));" in js_da_tela("detalhe")


def test_altas_sao_o_espelho_das_quedas():
    h, i = _par(quedas=[(790, 4.0), (793, 3.9), (795, 7.0), (797, -5.0)])
    r = altas_contra_indice(h, i, FECHADO)
    assert r["porAno"][0]["dias"] == 2 and [x["dif"] for x in r["dias"][0]] == [7.0, 4.0]
    for pos, pct in ((790, 1.0), (795, 2.0), (797, 3.0)):
        i.iloc[pos:] *= 1 + pct / 100
    assert dias_de_alta_do_indice(h, i, FECHADO)["porAno"][0] == {"ano": 2026, "dias": 3, "acao": 2.0, "indice": 2.0, "alem": 2, "contra": 1}


def test_quadro_do_dia_seguinte_saiu():
    assert "O que aconteceu no dia seguinte" not in js_da_tela("detalhe")


def test_queda_do_topo_hoje_e_por_ano():
    h, i = _par(quedas=[(560, -20.0), (570, -10.0), (580, 60.0), (790, -10.0), (795, 5.0)])       # 2026 começa perto da posição 545
    r = blocos_do_indice(h, i, FECHADO)["topo"]
    assert r["hoje"]["acao"]["pct"] == -5.5 and r["hoje"]["indice"]["pct"] == 0
    a = r["porAno"][0]
    assert (a["ano"], a["acao"]["pct"], a["acao"]["pregoes"], a["indice"]) == (2026, -28.0, 10, None)
    assert a["acao"]["fundo"] == f"{h.index[570]:%d/%m}"


def test_queda_que_ainda_nao_voltou_e_volta_no_ano_seguinte():
    h, i = _par(quedas=[(790, -10.0)])
    assert blocos_do_indice(h, i, FECHADO)["topo"]["porAno"][0]["acao"]["pregoes"] is None
    h, i = _par(quedas=[(500, -10.0), (600, 12.0)])                      # caiu em 2025, voltou em 2026
    r = {x["ano"]: x["acao"] for x in blocos_do_indice(h, i, FECHADO)["topo"]["porAno"]}
    assert r[2025]["pct"] == -10.0 and r[2025]["pregoes"] == 100 and r[2026] is None


def test_movimento_curto_saiu_da_tela():
    js = js_da_tela("detalhe")
    assert "<h2>Movimento curto" not in js and "sm.entrada" not in js


def test_dias_de_cada_ano_na_ordem_dos_anos():
    h, i = _par(quedas=[(790, -5.0), (500, -6.0)])
    r = blocos_do_indice(h, i, FECHADO)["contra"]["queda"]
    assert [len(x) for x in r["dias"]] == [x["dias"] for x in r["porAno"]] and sum(map(len, r["dias"])) == 2


def _tarjas(**k):
    return blocos_do_indice(*_par(**k), FECHADO)["tarjas"]


def test_tarjas_do_ultimo_pregao_fechado():
    r = _tarjas(quedas=[(100, -10.0), (300, -20.0), (790, -30.0), (799, -5.0)])
    assert r["minima"]["acesa"] and r["minima"]["indice"] and r["topo"]["acesa"] and r["contra"]["acesa"] and not r["indice"]["acesa"]
    assert r["acesas"] == 3 and r["topo"]["acao"] == -33.5 and r["topo"]["dif"] == -33.5
    h, i = _par(quedas=[(790, -30.0), (799, -5.0)])                       # o pregão de hoje, aberto, não acende nada
    aberto = blocos_do_indice(h, i, lambda dia: dia < h.index[-1].date())["tarjas"]
    assert not aberto["contra"]["acesa"] and aberto["topo"]["acao"] == -30.0
    assert not _tarjas(quedas=[(790, -40.0), (795, 5.0)])["minima"]["acesa"]


def test_tarja_da_queda_compara_com_o_indice_e_com_a_queda_tipica():
    h, i = _par(quedas=[(790, -35.0)])
    assert blocos_do_indice(h, i, FECHADO)["tarjas"]["topo"]["acesa"]     # ação nova (menos de 3 anos fechados): 30% ou mais
    i.iloc[790:] *= 0.80                                                  # índice caiu 20%: só 15 pontos de diferença
    assert not blocos_do_indice(h, i, FECHADO)["tarjas"]["topo"]["acesa"]
    ano = [(200, -50.0), (300, 100.0), (460, -50.0), (560, 100.0), (720, -50.0), (820, 100.0), (980, -50.0), (1040, 100.0)]
    t = _tarjas(n=1300, quedas=ano + [(1290, -35.0)])["topo"]             # queda típica maior que 35%
    assert t["tipica"] and t["limite"] < -35 and not t["acesa"]
    assert _tarjas(n=200, quedas=[(190, -40.0)]) is None                  # menos de 1 ano de pregões


def test_tarja_do_indice_e_textos_so_quando_acesa():
    h, i = _par()
    i.iloc[799:] *= 0.985
    t = blocos_do_indice(h, i, FECHADO)["tarjas"]
    assert t["indice"]["acesa"] and t["indice"]["indice"] == -1.5 and not t["contra"]["acesa"]
    js = js_da_tela("detalhe")
    assert "d.tarjas && d.tarjas[k].acesa ?" in js and "Tarjas: ${T.acesas} de 4" in js
