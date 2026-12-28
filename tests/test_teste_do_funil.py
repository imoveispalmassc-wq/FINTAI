"""Teste do funil no passado (tools/teste_do_funil.py): mesmas regras da tela e nada que ainda não se sabia no dia."""
import numpy as np
import pandas as pd
import pytest

import calculos
from tela import quedas_indice as qi
from tools import teste_do_funil as tf


@pytest.fixture(scope="module")
def serie():
    r = np.random.default_rng(7)
    dias = pd.bdate_range("2022-01-03", "2026-06-30")
    dias = dias[r.random(len(dias)) > .03]                       # feriados
    ind = pd.Series(1000 * np.exp(np.cumsum(r.normal(0, .012, len(dias)))), dias)
    acao = pd.Series(50 * np.exp(np.cumsum(r.normal(-.0006, .035, len(dias)))), dias)
    prov = pd.Series(np.where(r.random(len(dias)) > .99, .5, 0.0), dias)
    return acao, prov, ind

JUROS = {"juro_alta": [True, False], "juro_sem_alta": [False, True], "juro_subindo": [True, False], "juro_sem_subir": [False, True],
         **{k: [True, False] for k in ("fundas", "todas", "ind_fundas", "ind_todas", "ou_fundas", "ou_todas", "zona", "ind_zona", "ou_zona", "faixa",
                                      "entrada", "entrada_so_ind", "entrada_dois", "fundo", "ind_fundo")}, "nem_entrada": [False, True], "nem_fundo": [False, True],
         "novo": [True, False], "novo_nao": [False, True], "livre": [True, False], "livre_nao": [False, True], "sem_prejuizo": [True, True],
         **{f"{nome}_{de}": [True, False] for nome, cortes in tf.FAIXAS.items() for de in cortes}, "cresc_nao": [False, True], "salto": [True, False], "sem_salto": [False, True],
         "nem_fundas": [False, True], "nem_zona": [False, True], "nem_todas": [False, True], "sem_todas": [False, True]}


def test_quantitativo_igual_ao_da_tela(serie):
    c, prov, ind = serie
    meu, vistos = tf.quantitativo(c, prov, ind), set()
    for k in [*range(260, len(c), 23), *np.flatnonzero(meu)[:25]]:
        h = pd.DataFrame({"Close": c, "Dividends": prov}).iloc[:k + 1]
        d, _ = qi._pregoes(h, pd.DataFrame({"Close": ind.iloc[:k + 1]}), lambda _d: True)
        r = qi.media_dos_extremos(d, False)
        if r:
            vistos.add(r["fecha"])
            assert bool(meu.iloc[k]) == r["fecha"], c.index[k]
    assert vistos == {True, False}


def test_conservador_igual_ao_da_tela(serie):
    c, _, _ = serie
    meu, vistos = tf.conservador(c), set()
    for k in [*range(280, len(c), 11), *np.flatnonzero(meu)[:25]]:
        ano = c.iloc[:k + 1]
        semanal = ano.resample("W-FRI").last().dropna().tail(52)          # calculos.calcular
        limite = calculos.teto_valuation_conservador(float(semanal.mean()), None, None)["ancora1a"] * .7
        assert bool(meu.iloc[k]) == bool(c.iloc[k] <= limite), c.index[k]
        vistos.add(bool(meu.iloc[k]))
    assert vistos == {True, False}


def _fatos(lpa_ultimo=1.5):
    """Trimestres de 2018 a 2025, entregues 40 dias depois do fim; lucro e receita crescem sempre."""
    lpa, rec = [], []
    for ano in range(2018, 2026):
        v = [round(1 + (ano - 2018) * .1 + q * .01, 2) for q in range(4)]
        if ano == 2025:
            v[2] = lpa_ultimo
        for q, (ini, fim) in enumerate((("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"))):
            entregue = f"{ano}-{(q + 1) * 3 + 2:02d}-10"
            lpa.append({"start": f"{ano}-{ini}", "end": f"{ano}-{fim}", "val": v[q], "form": "10-Q", "filed": entregue, "accn": "a"})
            rec.append({**lpa[-1], "val": v[q] * 1e9})
        lpa.append({"start": f"{ano}-01-01", "end": f"{ano}-09-30", "val": round(sum(v[:3]), 2), "form": "10-Q", "filed": f"{ano}-11-10", "accn": "a"})
        rec.append({**lpa[-1], "val": sum(v[:3]) * 1e9})
        if ano < 2025:
            lpa.append({"start": f"{ano}-01-01", "end": f"{ano}-12-31", "val": round(sum(v), 2), "form": "10-K", "filed": f"{ano + 1}-02-10", "accn": "a"})
            rec.append({**lpa[-1], "val": sum(v) * 1e9})
    return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": lpa}}, "Revenues": {"units": {"USD": rec}}}}}


def test_balanco_so_conta_no_pregao_seguinte_ao_da_entrega():
    dias = pd.bdate_range("2025-10-01", "2025-12-31")
    c, sem = pd.Series(30.0, dias), pd.Series([], pd.DatetimeIndex([]), dtype=float)
    bom, ruim = tf.crescimento(c, sem, _fatos(2.5)), tf.crescimento(c, sem, _fatos(.5))
    assert bom[:"2025-11-10"].tolist() == ruim[:"2025-11-10"].tolist()      # no dia da entrega ainda não se sabia
    assert bom["2025-11-11"] is True and ruim["2025-11-11"] is False         # lucro do trimestre caiu em um ano


def test_preco_volta_para_a_base_de_acoes_do_dia():
    """Yahoo traz o preço já dividido pelo desdobramento; o LPA do dia estava na base antiga. PEG não pode mudar por isso."""
    dias = pd.bdate_range("2025-10-01", "2025-10-31")
    split = pd.Series([10.0], pd.DatetimeIndex(["2026-01-15"]))
    sem = split[:0]
    for preco in (30.0, 90.0):
        assert tf.crescimento(pd.Series(preco, dias), sem, _fatos()).tolist() == tf.crescimento(pd.Series(preco / 10, dias), split, _fatos()).tolist()


def test_dias_seguidos_sao_um_caso_e_a_compra_e_no_pregao_seguinte():
    assert tf.casos(np.array([True] * 10 + [False] * 60 + [True] * 5)) == [0, 70]
    c = pd.Series(np.arange(100.0, 130.0), pd.bdate_range("2025-01-01", periods=30))
    d = tf.depois(c, pd.Series(100.0, c.index))
    assert d["1 mês"].iloc[0] == pytest.approx((122 / 101 - 1) * 100) and d["1 mês x"].iloc[0] == d["1 mês"].iloc[0]


def test_relatorio_neutro_com_os_limites():
    q = pd.DataFrame({"cresc": [True, None], "cons": [True, False], "quant": [True, False], "fora": [False, True], "queda25": [True, False], "queda20": [True, False], "quant_acao": [True, False], "fora_do_padrao": [True, False], "no_padrao": [False, True], **JUROS, "ticker": "X", "mes": ["2022-01", "2022-02"], "dia": ["2022-01-03", "2022-02-01"],
                      **{k: [1.0, 2.0] for h in tf.HORIZONTES for k in (h, h + " x")}})
    grupos, todos = tf.comparar([q], True)
    assert grupos["As três etapas"]["casos"] == 1 and grupos["Qualquer dia (comparação)"]["casos"] == 1      # dia sem lucro não entra na comparação
    t = tf.texto(grupos, {"acoes": 1, "de": "a", "ate": "b", "falhas": ["Y"]})
    assert "não é recomendação" in t and "Não lidas: Y" in t and "2022: 1" in t
    assert not any(p in t.lower() for p in ("comprar", "vender", "oportunidade"))


def test_quem_subiria_com_o_quantitativo_antes_e_so_quem_esta_fora_da_faixa_inferior():
    """27/12/2026, pedido do usuário: medir Crescimento e Quantitativo sem o Conservador, antes de inverter a ordem."""
    n = 2
    q = pd.DataFrame({"cresc": [True] * n, "cons": [True, False], "quant": [True] * n, "fora": [False, True], "queda25": [True, False], "queda20": [True, False], "quant_acao": [True, False], "fora_do_padrao": [True, False], "no_padrao": [False, True], **JUROS, "ticker": "X", "mes": ["2022-01", "2022-06"],
                      "dia": ["2022-01-03", "2022-06-01"], **{h: [1.0] * n for h in tf.HORIZONTES}, **{h + " x": [1.0, -2.0] for h in tf.HORIZONTES}})
    grupos, casos = tf.comparar([q], True)
    assert list(casos[casos["grupo"] == "Crescimento e Quantitativo, fora da Faixa inferior"]["dia"]) == ["2022-06-01"]
    assert grupos["Crescimento e Quantitativo, fora da Faixa inferior"]["1 ano"]["contra_indice"] == -2.0


def test_regras_mais_leves_sempre_com_crescimento_e_sem_mudar_a_da_tela():
    assert all(e[0] in tf.DO_LUCRO for nome, e in tf.GRUPOS.items() if not nome.startswith("Só preço"))
    dias = pd.bdate_range("2020-01-01", periods=600)
    c = pd.Series(100.0, dias)
    c.iloc[-1] = 76.0                                                # 24% abaixo da média de 1 ano
    assert [bool(tf.conservador(c, x).iloc[-1]) for x in (0.70, 0.75, 0.80)] == [False, False, True]
    ind = pd.Series(np.linspace(100, 200, 600), dias)                # índice só sobe: na regra da tela, ninguém passa
    sem = pd.Series(0.0, dias)
    assert not tf.quantitativo(c, sem, ind).any() and bool(tf.quantitativo(c, sem, ind, com_indice=False).iloc[-1])


def test_media_de_pontos_so_passa_pior_que_o_indice_e_fora_do_padrao():
    dias = pd.bdate_range("2022-01-03", periods=800)
    ind, sem = pd.Series(100 + np.sin(np.arange(800) / 9), dias), pd.Series(0.0, dias)
    normal = pd.Series(100 + np.sin(np.arange(800) / 9), dias)
    caiu = normal.copy()
    caiu.iloc[-5:] *= 0.7                                            # queda nova, só da ação
    p = tf.pontos(caiu, sem, ind)
    assert p["passa"].iloc[-1] == True and p["pontos"].iloc[-1] < p["media"].iloc[-1] < 0      # noqa: E712
    assert not tf.pontos(normal, sem, ind)["passa"].eq(True).any()    # anda junto com o índice
    subiu = normal * np.linspace(1, 6, 800)
    subiu.iloc[-5:] *= 0.9                                           # abaixo da média dela, mas ainda melhor que o índice
    q = tf.pontos(subiu, sem, ind)
    assert q["pontos"].iloc[-1] > 0 and q["passa"].iloc[-1] == False  # noqa: E712
    # sem espiar o futuro: cortar os dias seguintes não muda o que se via antes
    pd.testing.assert_frame_equal(tf.pontos(caiu.iloc[:700], sem.iloc[:700], ind.iloc[:700]), p.iloc[:700])


def test_expectativa_de_juros_usa_a_vespera_e_separa_quem_nao_tem_dado():
    dias = pd.bdate_range("2022-01-03", periods=150)
    dois = pd.Series(1.0, dias)
    dois.iloc[100:] = 1.5
    fed = pd.Series(1.1, dias[::5])
    e = tf.expectativa(dois, fed, dias)
    assert not e["juro_alta"].iloc[100] and e["juro_alta"].iloc[101]          # o juro do próprio dia só conta no pregão seguinte
    assert not e["juro_subindo"].iloc[100] and e["juro_subindo"].iloc[101]
    assert not e.iloc[0].any() and not e[["juro_subindo", "juro_sem_subir"]].iloc[50].any()      # sem dado: em nenhum dos lados
    assert (e["juro_alta"] ^ e["juro_sem_alta"]).iloc[1:].all()


def test_csv_do_fed_pula_a_descricao_e_os_dias_sem_dado():
    csv = '"a","b"\n"Unit:","x"\n"Multiplier:","1"\n"Currency:","NA"\n"Unique Identifier: ","y"\n"Time Period","RIFLGFCY02_N.B"\n2026-12-21,4.86\n2026-12-22,ND\n'
    assert tf.serie_fed(csv, "RIFLGFCY02_N.B").to_dict() == {pd.Timestamp("2026-12-21"): 4.86}


def test_relatorio_por_ano_com_mais_de_uma_acao():
    """27/12/2026: casos de ações diferentes repetem o número da linha e a conta por ano derrubou a rodada."""
    base = {k: [True] for e in tf.GRUPOS.values() for k in e}
    qs = [pd.DataFrame({**base, "ticker": t, "mes": ["2022-01"], "dia": ["2022-01-03"], **{h: [1.0] for h in tf.HORIZONTES}, **{h + " x": [x] for h in tf.HORIZONTES}})
          for t, x in (("X", 1.0), ("Y", -1.0), ("Z", None))]
    grupos, _ = tf.comparar(qs, True)
    r = grupos["As três etapas"]
    assert r["por_ano"] == {"2022": 3} and r["bateu_ano"] == {"2022": 50}
    assert "2022: 3 (50%)" in tf.texto(grupos, {"acoes": 3, "de": "a", "ate": "b", "falhas": []})


def test_quedas_marcadas_sao_as_mesmas_da_media_das_minimas():
    dias = pd.bdate_range("2023-01-02", periods=500)
    sorte = np.random.default_rng(7)
    c = pd.Series(100 * np.exp(np.cumsum(sorte.normal(0, 0.03, 500))), dias)
    ind = pd.Series(100 * np.exp(np.cumsum(sorte.normal(0, 0.01, 500))), dias)
    d, mes = tf._com_medias(c, pd.Series(0.0, dias), ind)
    dif = ((d["a"] * 100).round(2) - (d["i"] * 100).round(2)).round(2).to_numpy()
    pos = tf.marcas(d["c"].to_numpy(), dif, mes, tf.DEGRAUS)
    cheio = pos[:, 0] >= 0
    assert cheio.any() and np.allclose(d["c"].to_numpy()[pos[cheio]].mean(axis=1), d["ma"].to_numpy()[cheio])


def test_linha_e_a_media_so_das_quedas_mais_fundas_que_a_media():
    assert tf._media_das_fundas(np.array([-40.0, -20.0, 0.0, 20.0])) == -30.0          # média -10: só -40 e -20 entram
    assert tf._media_das_fundas(np.array([-5.0, -5.0])) == -5.0


def _serra(fase, dente, onda):
    x = np.arange(800)
    return pd.Series(100 + onda * np.sin(x / 13) + np.where(x % 10 == fase, -dente, 0), pd.bdate_range("2022-01-03", periods=800))


def test_quedas_fundas_aprova_ao_tocar_a_linha_sem_espiar_o_futuro():
    ind, acao = _serra(0, 2, 3), _serra(5, 5, 5)
    sem = pd.Series(0.0, ind.index)
    caiu = acao.copy()
    caiu.iloc[-1] *= 0.6                                              # só a ação cai
    q = tf.quedas_fundas(caiu, sem, ind)
    fim = q.iloc[-1]
    assert fim["fundas"] and fim["todas"] and not fim["ind_fundas"] and not fim["ind_todas"]
    d, mes = tf._com_medias(caiu, sem, ind)
    dif = ((d["a"] * 100).round(2) - (d["i"] * 100).round(2)).round(2).to_numpy()
    vespera = tf.marcas(d["c"].to_numpy(), dif, mes, tf.DEGRAUS)[-2]          # a linha não usa a queda de hoje
    v = (d["c"].to_numpy()[vespera] / d["ma"].iloc[-1] - d["ci"].to_numpy()[vespera] / d["mi"].iloc[-1]) * 100
    assert np.isclose(fim["linha_fundas"], v[v <= v.mean()].mean()) and np.isclose(fim["linha_zona"], v.mean()) and fim["zona"]
    meio = (fim["linha_fundas"] + fim["linha_zona"]) / 2 - fim["hoje"]          # sobe o preço de hoje até o meio da faixa
    entre = caiu.copy()
    entre.iloc[-1] += meio / 100 * d["ma"].iloc[-1]
    faixa = tf.quedas_fundas(entre, sem, ind).iloc[-1]
    assert faixa["zona"] and not faixa["fundas"]
    pd.testing.assert_frame_equal(tf.quedas_fundas(caiu.iloc[:700], sem.iloc[:700], ind.iloc[:700]), q.iloc[:700], check_dtype=False)
    subiu = tf.quedas_fundas(acao * np.linspace(1, 6, 800), sem, ind).iloc[-1]          # longe do fundo
    assert not subiu["fundas"] and not subiu["todas"]


def test_linha_do_indice_toca_so_com_a_queda_dele():
    ind, acao = _serra(0, 2, 3), _serra(5, 5, 5)
    ind.iloc[-1] *= 0.85
    fim = tf.quedas_fundas(acao, pd.Series(0.0, ind.index), ind).iloc[-1]
    assert fim["ind_fundas"] and fim["ind_todas"] and not fim["fundas"] and not fim["todas"]


def test_fundo_e_o_menor_fechamento_ate_a_vespera():
    c = pd.Series(np.arange(200.0, 100.0, -1), pd.bdate_range("2024-01-01", periods=100))
    f = tf.fundo(c)
    assert np.isnan(f.iloc[62]) and f.iloc[63] == c.iloc[62]
    assert (c <= f).iloc[63:].all()


def test_em_partes_o_que_nao_foi_usado_fica_parado():
    dias = pd.bdate_range("2023-01-02", periods=400)
    ind, sinal = pd.Series(100.0, dias), pd.Series(False, dias)
    sinal.iloc[100] = True
    c = pd.Series(100.0, dias)
    c.iloc[50] = 80.0                                                # fundo de 3 meses no dia da entrada
    c.iloc[120:130], c.iloc[130:] = 80.0, 120.0
    q = tf.em_partes(c, ind, sinal)
    assert q.drop(q.index[100]).isna().all().all()                    # só onde houve entrada
    x = q.iloc[100]
    assert x["dias_fixo"] == 20 and x["p_entrada"] == pytest.approx(20) and x["p_fundo_fixo"] == pytest.approx(50) and x["p_metade_fixo"] == pytest.approx(35)
    c.iloc[120:130] = 95.0                                           # não volta ao fundo daquele dia; o de cada dia, sim
    y = tf.em_partes(c, ind, sinal).iloc[100]
    assert np.isnan(y["dias_fixo"]) and y["p_fundo_fixo"] == 0 and y["p_metade_fixo"] == pytest.approx(10)
    assert y["dias_movel"] == 14                                     # a mínima antiga saiu da janela de 3 meses
    curto = tf.em_partes(c.iloc[:300], ind.iloc[:300], sinal.iloc[:300])
    assert curto.isna().all().all()                                  # sem 1 ano completo, não entra


def test_quadro_de_entrada_e_fundo_neutro_e_some_sem_casos():
    n = "As três etapas, entrada pela ação ou pelo índice"
    assert tf.texto_partes(pd.DataFrame({"grupo": [n]})) == []
    t = pd.DataFrame({"grupo": [n, n, "Outro"], "ano_cheio": [1.0, 1.0, 1.0], "dias_fixo": [0.0, 30.0, 1.0], "dias_movel": [0.0, np.nan, 1.0],
                      **{k: [10.0, -4.0, 99.0] for k in ("p_entrada", "p_metade_fixo", "p_metade_movel", "p_fundo_fixo", "p_fundo_movel")}})
    x = "\n".join(tf.texto_partes(t))
    assert "2 entradas" in x and "| +3,0 | +3,0 | 50% |" in x and "já na entrada 50%" in x and "em 1 mês 50%, em 3 meses 100%" in x
    assert not any(p in x.lower() for p in ("comprar", "vender", "oportunidade"))


def test_entrada_da_tela_igual_a_do_teste(serie):
    """28/12/2026: a etapa da tela nos EUA é a mesma medida em 10 anos (linha das fundas da ação e média das mínimas do índice)."""
    c, prov, ind = serie
    q, vistos = tf.quedas_fundas(c, prov, ind), set()
    for k in [*range(300, len(c), 23), *np.flatnonzero(q["fundas"].eq(True))[::9]]:
        h = pd.DataFrame({"Close": c, "Dividends": prov}).iloc[:k + 1]
        m = qi.blocos_do_indice(h, pd.DataFrame({"Close": ind.iloc[:k + 1]}), lambda _d: True)["minimas"]
        if m:
            e, linha = m["entrada"], q.iloc[k]
            assert (m["acao"]["hoje"] <= e["acao"]["entrada"]) == bool(linha["fundas"]), c.index[k]
            alvo = min(linha["linha_fundas"], 0) - linha["hoje"]              # pontos que faltam, em preço
            assert e["acao"]["entrada"] == pytest.approx(m["acao"]["hoje"] + alvo / 100 * m["acao"]["media"], rel=1e-4)
            assert e["acao"]["antes"] == pytest.approx(c.iloc[k - 7], abs=1e-4) and e["indice"]["entrada"] == m["indice"]["media"]
            vistos.add(bool(linha["fundas"]))
    assert vistos == {True, False}


def test_crescimento_novo_nao_usa_o_peg_e_pede_lucro_e_receita():
    """28/12/2026, em estudo a pedido do usuário; a tela segue com a regra dela."""
    novo = lambda lucro, receita, lpa=5.0, **k: tf.crescimento_novo(lpa, {"lucroTrimestre": lucro, "receitaTrimestre": receita, **k})      # noqa: E731
    assert novo(10, 5) is True and novo(795, 366) is True
    assert novo(9.9, 50) is False and novo(50, 4.9) is False and novo(50, 50, lpa=-1) is False
    assert novo(None, 20, saiuDePrejuizo=True) is True and novo(None, 20) is None and novo(50, None) is None
    assert novo(None, 20, trimestrePrejuizo=True) is False


def test_os_dois_crescimentos_saem_do_mesmo_balanco():
    dias = pd.bdate_range("2025-10-01", "2025-12-31")
    c, sem = pd.Series(30.0, dias), pd.Series([], pd.DatetimeIndex([]), dtype=float)
    d = tf.crescimentos(c, sem, _fatos(2.5))
    assert d["cresc"].tolist() == tf.crescimento(c, sem, _fatos(2.5)).tolist()
    ultimo = d.iloc[-1]
    assert ultimo["novo"] is True and ultimo["lucro"] > 10 and ultimo["receita"] > 5 and ultimo["pl"] == pytest.approx(30 / (2.5 + 1.7 + 1.71 + 1.63), rel=.02)


def test_preco_de_entrada_e_onde_a_acao_toca_a_linha(serie):
    c, prov, ind = serie
    q = tf.quedas_fundas(c, prov, ind)
    v = q["preco_entrada"].notna() & (q["hoje"] < 0)
    assert v.any() and ((c <= q["preco_entrada"]) == q["fundas"])[v].mean() > .99


def test_classificacao_separa_quem_a_ordem_poe_em_cima():
    """30 ações: quanto maior a receita ÷ P/L, melhor o ano seguinte; o preço não diz nada."""
    r = np.random.default_rng(3)
    quadros = [pd.DataFrame({"novo": [True, False], "pl": 10.0, "receita": 6.0 + k, "lucro": np.nan if k == 0 else 50.0 - k, "salto": k == 29, "preco_media": r.random(2), "preco_entrada": r.random(2), "cons": False,
                             "entrada_dois": False, "1 ano x": k - 14.5, "ticker": f"T{k:02d}", "mes": ["2022-01", "2022-02"]}) for k in range(30)]
    linhas = tf.classificacao(quadros)
    por = {(x["ordem"], x["corte"]): x for x in linhas}
    so = por["Só Crescimento (receita ÷ P/L)", "metade"]
    assert so["meses"] == 1 and so["cima"] == {"n": 15, "bateu": 100, "mediana": 7.5, "media": 7.5} and so["baixo"]["bateu"] == 0
    assert por["Só Crescimento (receita ÷ P/L)", "20 primeiras"]["cima"]["n"] == 20
    receita, lucro = por["Só receita (a que mais cresceu)", "metade"], por["Só lucro (o que mais cresceu)", "metade"]
    assert receita["cima"]["bateu"] == 100 and (receita["anos_cima"], receita["anos"], receita["acoes"]) == (1, 1, 15)
    assert lucro["cima"] == {"n": 15, "bateu": 0, "mediana": -7.5, "media": -7.5} and lucro["anos_cima"] == 0      # sem % (saiu de prejuízo) vem na frente
    texto = "\n".join(tf.texto_classificacao(linhas))
    assert "não são provas separadas" in texto and tf.classificacao(quadros[:5]) == [] and tf.texto_classificacao([]) == []


def test_crescimento_livre_aceita_qualquer_alta_e_as_faixas_nao_se_repetem():
    livre = lambda lucro, receita: tf.crescimento_novo(5.0, {"lucroTrimestre": lucro, "receitaTrimestre": receita}, 0, 0)      # noqa: E731
    assert livre(0.1, 0.1) is True and livre(0, 5) is False and livre(5, 0) is False and livre(-1, 5) is False
    dias = pd.bdate_range("2025-10-01", "2025-12-31")
    d = tf.crescimentos(pd.Series(30.0, dias), pd.Series([], pd.DatetimeIndex([]), dtype=float), _fatos(1.75))      # lucro +1 a 4%
    assert d["livre"].iloc[-1] is True and d["novo"].iloc[-1] is False and d["sem_prejuizo"].iloc[-1] is True
    nomes = [n for n in tf.GRUPOS if n.startswith("Crescimento livre, ")]
    assert "Crescimento livre, lucro 0% a 10%" in nomes and "Crescimento livre, receita acima de 60%" in nomes and len(nomes) == 11
