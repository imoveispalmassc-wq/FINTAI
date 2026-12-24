"""Quadro de fundamentos antes do gráfico (tela/saude.py)."""
from tela.estudo import crescimento
from tela.saude import montar, prejuizo


def _p(**k):
    lynch = {"lucroTrimestre": 10.0, "receitaTrimestre": 5.0, "trimestres5": [], **k.pop("lynch", {})}
    return {"lpa": 2.0, "dividendo": 1.0, "dividendo12Atras": 1.0, "banco": None, "alertaBancario": None, "alertaRisco": None, "lynch": lynch, **k}


def _estados(s):
    return [i["estado"] for i in s["itens"]]


def test_quatro_itens_sempre_a_vista():
    s = montar(_p(), False)
    assert _estados(s) == ["ok"] * 4 and s["nivel"] is None and s["titulo"] == "Fundamentos: nenhum em queda"
    s = montar(_p(lpa=None, dividendo=None, lynch={"lucroTrimestre": None, "receitaTrimestre": None}), False)
    assert _estados(s) == ["sem"] * 4 and s["titulo"] == "Fundamentos: sem dado" and s["subtexto"] == "4 sem dado"


def test_escada_de_cor():
    s = montar(_p(lynch={"receitaTrimestre": -3.0}), False)
    assert s["nivel"] == 1 and s["titulo"] == "Observar: receita no trimestre" and s["itens"][1]["texto"] == "-3,0% em um ano"
    assert montar(_p(lpa=-1.0, lynch={"trimestrePrejuizo": True}), False)["nivel"] == 2
    s = montar(_p(lpa=-1.0, dividendo=0.5, lynch={"trimestrePrejuizo": True, "receitaTrimestre": -1.0}), False)
    assert s["nivel"] == 3 and s["itens"][3] == {"nome": "Dividendo em 12 meses", "estado": "neutro", "texto": "-50,0% em um ano"}   # não conta


def test_prejuizo_sempre_dito_e_nunca_inventado():
    assert prejuizo(_p()) is None and prejuizo(_p(lpa=None)) is None
    x = prejuizo(_p(lpa=-0.33, moeda="R$", lpaAnos=[{"ano": 2023, "lpa": 1.0}, {"ano": 2024, "lpa": -0.2}, {"ano": 2025, "lpa": -0.5}]))
    assert x["doze"] and x["titulo"] == "Empresa com prejuízo em 12 meses"
    assert x["texto"] == "Lucro por ação de R$ -0,33 nos últimos 12 meses. O último trimestre foi de lucro. Anos com prejuízo: 2024, 2025."
    x = prejuizo(_p(lynch={"trimestrePrejuizo": True}))
    assert not x["doze"] and x["titulo"] == "Prejuízo no último trimestre" and "ainda é positivo" in x["texto"]


def test_lucro_dos_dois_trimestres_nunca_contradiz_o_aviso_que_ja_existia():
    s = montar(_p(alertaBancario={"motivos": [{"chave": "lucro", "anoAnterior": True}], "cards": []}), False)
    assert s["itens"][0] == {"nome": "Lucro, 2 trimestres", "estado": "queda", "texto": "menor que um ano antes"}


def test_saiu_do_prejuizo_nao_e_sem_dado():
    s = montar(_p(lynch={"lucroTrimestre": None, "trimestrePrejuizo": False, "trimestreMotivo": "prejuízo no mesmo trimestre do ano anterior"}), True)
    assert s["itens"][0]["estado"] == "ok" and "um ano antes, prejuízo" in s["itens"][0]["texto"]


def test_balanco_so_na_b3_e_banco_brasileiro_fica_no_alerta_proprio():
    assert _estados(montar(_p(alertaRisco={"nivel": "cinza", "motivos": []}), True))[-1] == "sem"
    s = montar(_p(alertaRisco={"nivel": "amarelo", "motivos": [{}]}), True)
    assert s["itens"][-1]["texto"] == "1 de 4 fora do padrão" and s["nivel"] == 1
    assert montar(_p(banco={}), True) is None
    s = montar(_p(banco={}, lynch={"receitaTrimestre": None}), False)
    assert s["itens"][0]["nome"].startswith("Inadimplência") and all("Receita" not in i["nome"] for i in s["itens"])


def test_estudo_de_banco_usa_lucro_e_alerta():
    p = _p(semReceita=True, banco={}, lynch={"receitaTrimestre": None})
    p["saude"] = montar(p, False)
    ok, texto = crescimento(p)
    assert ok is True and "nenhum fundamento em alerta" in texto and "inadimplência não entra" in texto
    assert crescimento({**p, "saude": {"nivel": 1}})[0] is False and crescimento({**p, "lpa": None, "saude": None})[0] is None
    assert crescimento({**p, "semReceita": False})[0] is None
