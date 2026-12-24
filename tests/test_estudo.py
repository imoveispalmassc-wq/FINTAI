"""Estudo dos 3 módulos (pedido do usuário, 24/12/2026)."""
from tela.estudo import avaliar, conservador, crescimento, linhas_da_tabela, motivos, ordenar, quantitativo


def _p(**k):
    anos = [{"ano": 2026, "acao": {"pct": -60.0}}] + [{"ano": a, "acao": {"pct": q}} for a, q in ((2025, -30.0), (2024, -20.0), (2023, -40.0))]
    return {"preco": 69.0, "pl": 10.0, "conservadorFaixa": {"ancora1a": 100.0, "oportunidadeAte": 70.0},
            "lynch": {"pegRealizado": {"peg": 0.8, "avisos": []}}, "indiceGrafico": "Nasdaq",
            "quedaDoTopo": {"hoje": {"acao": {"pct": -35.0}}, "porAno": anos},
            "series": {"1m": {"c": [100.0, 104.0], "indice": [0.0, 3.0]}}, **k}


def test_passa_nos_tres_e_limites():
    a = avaliar(_p())
    assert a["passa"] == 3 and a["alerta"] is None
    assert conservador(_p(preco=70.0))[0] is True and conservador(_p(preco=70.01))[0] is False
    assert crescimento(_p(lynch={"pegRealizado": {"peg": 1.0}}))[0] is False


def test_sem_peg_usa_lucro_e_receita_e_nunca_o_pl_sozinho():
    sem = {"pegRealizado": {"peg": None, "motivo": "x"}}
    assert crescimento(_p(pl=2.0, lynch=sem))[0] is None                                   # P/L baixo não basta
    sobe = {**sem, "lucroTrimestre": 20.0, "receitaTrimestre": 5.0}
    assert crescimento(_p(lynch=sobe))[0] is True
    assert crescimento(_p(lynch={**sobe, "receitaTrimestre": -1.0}))[0] is False
    assert crescimento(_p(lynch={**sobe, "cardFuturo": {"plFuturo": 12.0}}))[0] is False    # guidance menor que o lucro atual
    ok, texto = crescimento(_p(lynch={**sobe, "cardFuturo": {"plFuturo": None, "ajustado": {"plFuturo": 4.0, "descontado": True}}}))
    assert ok is True and "P/L guidance sem o ajuste 4,00" in texto
    assert crescimento(_p(pl=-3.0, lynch=sobe))[0] is False


def test_quantitativo_exige_queda_tipica_indice_e_historico():
    ok, texto = quantitativo(_p())                       # mediana de -30, -20, -40 = -30; o ano atual não entra
    assert ok is True and "queda típica -30,0%" in texto and "+4,0% x +3,0% do Nasdaq" in texto
    assert quantitativo(_p(series={"1m": {"c": [100.0, 102.0], "indice": [0.0, 3.0]}}))[0] is False
    assert quantitativo(_p(quedaDoTopo={**_p()["quedaDoTopo"], "hoje": {"acao": {"pct": -29.0}}}))[0] is False
    curto = {"hoje": {"acao": {"pct": -70.0}}, "porAno": _p()["quedaDoTopo"]["porAno"][:3]}
    assert quantitativo(_p(quedaDoTopo=curto))[0] is None
    assert quantitativo(_p(quedaDoTopo=None))[0] is None


def test_sem_dado_nao_conta_alerta_aparece_e_texto_neutro():
    a = avaliar({"preco": 10.0, "seloFundamentos": {"nivel": 2, "titulo": "Fundamentos em alerta"}})
    assert a["passa"] == 0 and all(c["passa"] is None for c in a["criterios"])
    lista = ordenar([("AAA.SA", a), ("BBB", avaliar(_p()))])
    blocos = motivos(lista)
    assert blocos[0][0] == "BBB · 3 de 3" and blocos[1][0] == "AAA · 0 de 3 · Fundamentos em alerta"
    tab = linhas_da_tabela(lista)
    assert tab[0]["Conservador"] == 1 and tab[1]["Quantitativo"] == -1 and tab[1]["_alerta"] and not tab[0]["_alerta"]
    junto = " ".join(t + x for t, x in blocos).lower()
    assert not any(x in junto for x in ("compr", "vend", "oportunidade", "barat"))
