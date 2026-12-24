"""Estudo dos 3 módulos (pedido do usuário, 24/12/2026)."""
from tela.estudo import avaliar, conservador, crescimento, linhas_da_tabela, motivos, ordenar, quantitativo


def _p(**k):
    return {"preco": 69.0, "pl": 10.0, "conservadorFaixa": {"ancora1a": 100.0, "oportunidadeAte": 70.0},
            "lynch": {"pegRealizado": {"peg": 0.8, "avisos": []}}, "indiceGrafico": "Nasdaq",
            "tarjas": {"data": "15/12", "acesas": 2, "minima": {"acesa": True}, "contra": {"acesa": False}, "indice": {"acesa": False},
                       "topo": {"acesa": True, "acao": -35.0, "indice": -10.0, "dif": -25.0, "limite": -30.0, "tipica": True}}, **k}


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


def test_quantitativo_exige_as_duas_tarjas_que_contam():
    ok, texto = quantitativo(_p())
    assert ok is True and "queda típica -30,0%" in texto and "na mínima de 10 pregões" in texto and "25,0 pontos pior que o Nasdaq" in texto
    t = _p()["tarjas"]
    for apagada in ("minima", "topo"):
        assert quantitativo(_p(tarjas={**t, apagada: {**t[apagada], "acesa": False}}))[0] is False
    assert "fora da mínima" in quantitativo(_p(tarjas={**t, "minima": {"acesa": False}}))[1]
    assert "ação nova" in quantitativo(_p(tarjas={**t, "topo": {**t["topo"], "tipica": False}}))[1]
    assert quantitativo(_p(tarjas=None))[0] is None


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
