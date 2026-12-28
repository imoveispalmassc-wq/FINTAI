"""Lucro limpo: antes do imposto e sem itens pontuais (28/12/2026, pedido do usuário)."""
import datetime as dt

from tela.estudo import avaliar
from tela.estudo_visual import html, notas, quadros
from tests.test_estudo import _p
from utils.trimestre_cvm import _numeros, lucro_limpo, para_tela

R = {"fim": "30/09/2026", "fim_antes": "30/09/2025", "fonte": "x", "url": "x", "receita": 120.0, "receita_antes": 100.0,
     "lucro": 150.0, "lucro_antes": 100.0, "antes_imposto": 150.0, "antes_imposto_antes": 100.0}
ITEM = {"trimestre": "30/09/2026", "no_trimestre": "R$ 30 de crédito", "valor": 30.0, "fonte": "CVM", "pagina": 1, "link": "https://www.rad.cvm.gov.br/x"}


def _tela(limpo, **k):
    p = _p(lynch={"lucroTrimestre": 50.0, "receitaTrimestre": 20.0, "lucroLimpo": limpo}, **k)
    a = avaliar(p)
    return a, html({**a, "quadros": quadros(p, a["criterios"]), "notas": notas(p, a["criterios"])})


def _limpo(pct, atual=1.0, fora=()):
    return {"pct": pct, "atual": atual, "antes": 1.0, "fora": list(fora)}


def test_tira_o_item_dos_dois_anos_e_so_com_fonte():
    assert lucro_limpo("A", R, {})["pct"] == 50.0
    assert lucro_limpo("A", R, {"A": [ITEM]}) == {"pct": 20.0, "atual": 120.0, "antes": 100.0, "fora": ["R$ 30 de crédito"]}
    assert lucro_limpo("A", R, {"A": [{**ITEM, "valor": 0, "valor_antes": -50.0}]})["pct"] == 0.0          # perda um ano antes (RENT3)
    for sem in ({"pagina": None}, {"link": "https://x.com"}, {"no_trimestre": ""}, {"trimestre": "30/06/2026"}):
        assert lucro_limpo("A", R, {"A": [{**ITEM, **sem}]})["pct"] == 50.0
    assert lucro_limpo("A", {**R, "antes_imposto": None}, {}) is None
    assert lucro_limpo("A", {**R, "antes_imposto_antes": -5.0}, {})["pct"] is None
    assert para_tela("ZZZZ9", dt.date(2026, 12, 28), {"ZZZZ9": R})["lucroLimpo"]["pct"] == 50.0


def test_le_a_linha_antes_do_imposto_e_nao_a_antes_do_resultado_financeiro():
    linhas = {"3.01": ("receita de venda", 9.0), "3.05": ("resultado antes do resultado financeiro e dos tributos", 8.0),
              "3.07": ("resultado antes dos tributos sobre o lucro", 7.0), "3.11.01": ("atribuído a sócios da empresa controladora", 5.0)}
    assert _numeros({"con": {c: (*v, "2026-09-30") for c, v in linhas.items()}, "ind": {}})["antes_imposto"] == 7.0


def test_quem_so_cresce_com_imposto_ou_ganho_pontual_reprova():
    a, tela = _tela(_limpo(4.2))
    assert a["passa"] == 0 and a["falta"] == "lucro limpo +4,2% → 10%" and "Lucro limpo" in tela and "Reprovada" in tela
    assert _tela(_limpo(-30.0, atual=-1.0))[0]["falta"] == "prejuízo sem extras"
    assert _tela(_limpo(10.0))[0]["passa"] == 3 and _tela(_limpo(None))[0]["passa"] == 3                   # saiu do prejuízo
    assert _tela(None)[0]["passa"] == 3 and "Lucro limpo" not in _tela(None)[1]                            # sem o dado, some
    assert "Fora da conta: R$ 30 de crédito." in _tela(_limpo(20.0, fora=["R$ 30 de crédito"]))[1]


def test_banco_passa_com_ressalva():
    a, tela = _tela(_limpo(4.2), semReceita=True)
    assert a["passa"] == 3 and a["ressalva"] and "Só passa com imposto menor: sem ele, lucro +4,2%." in tela
    assert not _tela(_limpo(5.0), semReceita=True)[0]["ressalva"]


def test_base_fraca_nao_e_salto():
    p = _p(lynch={"lucroTrimestre": 333.9, "receitaTrimestre": 14.4, "lucroLimpo": _limpo(21.7)})
    assert not avaliar(p)["salto"] and avaliar(_p(lynch={**p["lynch"], "lucroLimpo": _limpo(320.0)}))["salto"]
