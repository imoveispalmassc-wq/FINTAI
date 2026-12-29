"""Quadro de fundamentos antes do gráfico (tela/saude.py)."""
import datetime as dt

import pandas as pd

from tela.estudo import crescimento
from tela.saude import CAIXA_E_APLICACOES, divida_dos_balancos, divida_mais_nova, montar, prejuizo


def _p(**k):
    lynch = {"lucroTrimestre": 10.0, "receitaTrimestre": 5.0, "trimestres5": [], **k.pop("lynch", {})}
    return {"lpa": 2.0, "dividendo": 1.0, "dividendo12Atras": 1.0, "banco": None, "alertaBancario": None, "alertaRisco": None, "lynch": lynch, **k}


def _estados(s):
    return [i["estado"] for i in s["itens"]]


def test_itens_sempre_a_vista():
    s = montar(_p(), False)
    assert _estados(s) == ["sem"] + ["ok"] * 4 and s["nivel"] is None and s["titulo"] == "Fundamentos: nenhum em queda"
    s = montar(_p(lpa=None, dividendo=None, lynch={"lucroTrimestre": None, "receitaTrimestre": None}), False)
    assert _estados(s) == ["sem"] * 5 and s["titulo"] == "Fundamentos: sem dado" and s["subtexto"] == "5 sem dado"


def test_escada_de_cor():
    assert montar(_p(lynch={"lucroTrimestre": -0.02}), False)["itens"][1] == {"nome": "Lucro no trimestre", "estado": "ok", "texto": "igual a um ano antes"}
    s = montar(_p(lynch={"receitaTrimestre": -3.0}), False)
    assert s["nivel"] == 1 and s["titulo"] == "Observar: receita no trimestre" and s["itens"][2]["texto"] == "-3,0% em um ano"
    assert montar(_p(lpa=-1.0, lynch={"trimestrePrejuizo": True}), False)["nivel"] == 2
    s = montar(_p(lpa=-1.0, dividendo=0.5, lynch={"trimestrePrejuizo": True, "receitaTrimestre": -1.0}), False)
    assert s["nivel"] == 3 and s["itens"][4] == {"nome": "Dividendo em 12 meses", "estado": "neutro", "texto": "-50,0% em um ano"}   # não conta


def test_prejuizo_sempre_dito_e_nunca_inventado():
    assert prejuizo(_p()) is None and prejuizo(_p(lpa=None)) is None
    x = prejuizo(_p(lpa=-0.33, moeda="R$", lpaAnos=[{"ano": 2023, "lpa": 1.0}, {"ano": 2024, "lpa": -0.2}, {"ano": 2025, "lpa": -0.5}]))
    assert x["doze"] and x["titulo"] == "Empresa com prejuízo em 12 meses"
    assert x["texto"] == "Lucro por ação de R$ -0,33 nos últimos 12 meses. O último trimestre foi de lucro. Anos com prejuízo: 2024, 2025."
    x = prejuizo(_p(lynch={"trimestrePrejuizo": True}))
    assert not x["doze"] and x["titulo"] == "Prejuízo no último trimestre" and "ainda é positivo" in x["texto"]


def test_lucro_dos_dois_trimestres_nunca_contradiz_o_aviso_que_ja_existia():
    s = montar(_p(alertaBancario={"motivos": [{"chave": "lucro", "anoAnterior": True}], "cards": []}), False)
    assert s["itens"][1] == {"nome": "Lucro, 2 trimestres", "estado": "queda", "texto": "menor que um ano antes"}


def test_saiu_do_prejuizo_nao_e_sem_dado():
    s = montar(_p(lynch={"lucroTrimestre": None, "trimestrePrejuizo": False, "trimestreMotivo": "prejuízo no mesmo trimestre do ano anterior"}), True)
    assert s["itens"][1]["estado"] == "ok" and "um ano antes, prejuízo" in s["itens"][1]["texto"]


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
    assert ok is True and "nenhum fundamento em alerta" in texto and "nadimplência" not in texto
    assert crescimento({**p, "saude": {"nivel": 1}})[0] is False and crescimento({**p, "lpa": None, "saude": None})[0] is None
    assert crescimento({**p, "semReceita": False})[0] is None


FINS = pd.to_datetime(["2026-09-30", "2026-06-30", "2026-03-31", "2025-12-31"])


def _balancos(divida=300.0, caixa=100.0, operacional=20.0, fins=FINS):
    b = pd.DataFrame({f: {"Total Debt": divida, "Cash And Cash Equivalents": caixa} for f in fins})
    return b, pd.DataFrame({f: {"Operating Income": operacional, "Reconciled Depreciation": 5.0} for f in fins})


def test_divida_dos_balancos_quatro_trimestres_seguidos():
    hoje = dt.date(2026, 12, 24)
    r = divida_dos_balancos(*_balancos(), hoje)
    assert (r["liquida"], r["ebitda"], r["vezes"], r["ate"]) == (200.0, 100.0, 2.0, "30/09/2026")
    furo = pd.to_datetime(["2026-09-30", "2026-06-30", "2026-03-31", "2025-06-30"])
    assert divida_dos_balancos(*_balancos(fins=furo), hoje) is None                      # falta um trimestre
    assert divida_dos_balancos(*_balancos(), dt.date(2027, 9, 1)) is None                # balanço velho
    b, i = _balancos()
    assert divida_dos_balancos(b, i.drop("Operating Income"), hoje) is None              # banco e seguradora


def test_divida_e_o_primeiro_item_so_de_quem_nao_e_banco_e_nao_muda_a_cor():
    y = {"liquida": 900.0, "ebitda": 100.0, "vezes": 9.0, "ate": "30/09/2026", "fonte": "Yahoo Finance"}
    s = montar(_p(), False, y)
    assert s["itens"][0]["nome"] == "Dívida" and s["itens"][0]["texto"] == "9,0 vezes o resultado do ano" and s["nivel"] is None
    assert s["subtexto"] == "" and s["fontes"][0].endswith("Fonte: Yahoo Finance, 30/09/2026")
    cvm = {"dividaEbitda": 1.5, "dividaLiquida": 3.0, "ebitda": 2.0, "ate": "30/09/2026"}
    assert "CVM" in montar(_p(balanco12m=cvm), True, y)["fontes"][0]                       # a CVM vem antes do Yahoo
    assert montar(_p(), False, {**y, "liquida": -5.0, "vezes": -0.05})["itens"][0]["texto"] == "caixa maior que a dívida"
    assert montar(_p(), False, {**y, "ebitda": -5.0, "vezes": None})["itens"][0]["texto"] == "operação no prejuízo"
    for banco in ({"banco": {}}, {"semReceita": True}):
        assert all("Dívida" not in i["nome"] for i in montar(_p(**banco), False, y)["itens"])


def test_fora_da_b3_o_caixa_inclui_aplicacoes():
    """NVDA (26/12/2026): US$ 38 bi de dívida, 22 bi de caixa e 40 bi aplicados apareciam como dívida líquida de 0,1 vez o EBITDA."""
    hoje, (b, i) = dt.date(2026, 12, 24), _balancos()
    b.loc[CAIXA_E_APLICACOES] = b.loc["Cash And Cash Equivalents"] + 500.0
    r = divida_dos_balancos(b, i, hoje, aplicacoes=True)
    assert r["liquida"] == -300.0 and montar(_p(), False, r)["itens"][0]["texto"] == "caixa maior que a dívida"
    assert divida_dos_balancos(b, i, hoje)["liquida"] == 200.0                                # B3: a mesma conta da CVM
    b.loc[CAIXA_E_APLICACOES] = float("nan")
    assert divida_dos_balancos(b, i, hoje, aplicacoes=True)["liquida"] == 200.0               # sem a linha, só o caixa


def test_resumo_do_yahoo_so_quando_e_de_trimestre_mais_novo():
    velho = {"liquida": 200.0, "ebitda": 100.0, "vezes": 2.0, "ate": "31/07/2026", "fonte": "Yahoo Finance"}
    def info(ano, mes, dia, **k):
        return {"totalDebt": 40.0, "totalCash": 80.0, "ebitda": 100.0, "mostRecentQuarter": int(dt.datetime(ano, mes, dia, tzinfo=dt.timezone.utc).timestamp()), **k}
    r = divida_mais_nova(velho, info(2026, 10, 25))
    assert (r["liquida"], r["vezes"], r["ate"]) == (-40.0, -0.4, "25/10/2026")
    assert divida_mais_nova(velho, info(2026, 7, 26)) is velho and divida_mais_nova(velho, info(2026, 10, 25, ebitda=None)) is velho
    assert divida_mais_nova(velho, {}) is velho and divida_mais_nova(None, info(2026, 10, 25)) is None      # banco segue sem dado
    assert divida_mais_nova(velho, info(2026, 10, 25, ebitda=-5.0))["vezes"] is None


def test_ano_positivo_so_pelo_item_pontual_diz_isso():
    p = {"lpa": 6.65, "moeda": "R$", "lynch": {"trimestrePrejuizo": True}}
    assert "ainda é positivo" in prejuizo(p)["texto"] and "ainda é positivo" in prejuizo({**p, "plLimpo": {"lpa": 1.0, "oQue": "x"}})["texto"]
    assert prejuizo({**p, "plLimpo": {"lpa": -13.7, "oQue": "crédito de imposto"}})["texto"] == "Nos últimos 12 meses, só há lucro por causa de crédito de imposto."


def test_ganho_pontual_aparece_no_quadro_com_valor_e_parte_sem_contar_como_queda():
    """29/12/2026, pedido do usuário (AXIA3): a linha fica logo abaixo do lucro em 12 meses."""
    from tela.dados import pl_limpo
    avisos = [{"valor": 100e6, "tirarDoAno": "antes do imposto", "oQue": "seguro recebido"}, {"valor": 1.5e9, "tirarDoAno": "depois do imposto", "oQue": "crédito de imposto"}]
    limpo = pl_limpo(avisos, {"lucro_12m": 3e9}, 3.0, 30.0)
    s, sem = montar(_p(plLimpo=limpo, avisosLucro=avisos), True), montar(_p(), True)
    k = next(n for n, i in enumerate(s["itens"]) if i["nome"] == "Lucro em 12 meses")
    assert s["itens"][k + 1] == {"nome": "Ganhos que não se repetem", "estado": "atencao", "texto": "R$ 1,57 bi · 52% do lucro"}
    um = montar(_p(plLimpo=pl_limpo(avisos[1:], {"lucro_12m": 3e9}, 3.0, 30.0)), True)["itens"][k + 1]
    assert um == {"nome": "Crédito de imposto", "estado": "atencao", "texto": "R$ 1,50 bi · 50% do lucro"}
    assert limpo["semImposto"] and s["nivel"] == sem["nivel"] and s["subtexto"] == sem["subtexto"] and s["titulo"].startswith("Atenção")
    ruim = montar(_p(plLimpo=limpo, lynch={"lucroTrimestre": -20.0}), True)
    assert not ruim["titulo"].startswith("Atenção") and "atencao" in _estados(ruim)


def test_ganho_pontual_dos_eua_mostra_so_o_valor_do_balanco():
    s = montar(_p(avisosLucro=[{"valor": 2613e6, "oQue": "ganho com participações em empresas"}, {"texto": "sem valor"}]), False)
    assert [i for i in s["itens"] if i["estado"] == "atencao"] == [{"nome": "Ganho com participações em empresas", "estado": "atencao", "texto": "US$ 2,61 bi"}]
    assert "€ 510 mi" in str(montar(_p(avisosLucro=[{"valor": 509.7e6, "moeda": "EUR", "oQue": "x"}]), False)["itens"])
