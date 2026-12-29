"""P/L de 12 meses sem os itens pontuais conferidos (29/12/2026, pedido do usuário): só informa."""
import json
from pathlib import Path

import pytest

from tela.dados import avisos_lucro, pl_limpo
from tela.montagem_js import js_da_tela

SEC = {"lucro_12m": 1000.0, "trimestres": [{"fim": "30/09/2026"}]}
AVISO = {"trimestre": "30/09/2026", "texto": "x", "fonte": "CVM", "pagina": 1, "link": "https://www.rad.cvm.gov.br/x", "valor": 500.0, "o_que": "venda"}


def _limpo(sec=SEC, lpa=2.0, preco=20.0, **k):
    return pl_limpo(avisos_lucro("A", sec, {"A": [{**AVISO, **k}]}), sec, lpa, preco)


def test_tira_o_item_com_ou_sem_desconto_de_imposto():
    assert _limpo(tirar_do_ano="depois do imposto") == {"lpa": 1.0, "pl": 20.0, "tirado": 500, "parte": 50, "oQue": "venda",
                                                          "itens": [{"oQue": "venda", "valor": 500, "parte": 50}], "semImposto": False}
    r = _limpo(tirar_do_ano="antes do imposto")                                # 500 x 0,66 = 330
    assert r["lpa"] == pytest.approx(1.34) and r["tirado"] == 330
    assert _limpo(tirar_do_ano="depois do imposto", valor=1200.0)["pl"] is None                    # sem o item, prejuízo


def test_sem_item_marcado_ou_sem_lucro_nao_aparece():
    assert _limpo() is None and _limpo(tirar_do_ano="depois do imposto", valor=5.0) is None         # menos de 1%
    for k in ({"sec": {**SEC, "lucro_12m": None}}, {"sec": {**SEC, "lucro_12m": -1.0}}, {"lpa": -1.0}, {"preco": None},
              {"sec": {**SEC, "trimestres": [{"fim": "31/12/2027"}]}}):
        assert _limpo(tirar_do_ano="depois do imposto", **k) is None


def test_marcas_gravadas_combinam_com_o_texto():
    tabela = json.loads((Path(__file__).parent.parent / "utils" / "avisos_lucro.json").read_text(encoding="utf-8"))
    for ticker, itens in tabela.items():
        for a in itens:
            marca = a.get("tirar_do_ano")
            assert not marca or a.get("o_que"), ticker
            # o_que sem marca: só nos EUA, onde a linha do topo mostra o valor e o P/L real não existe
            assert marca or not a.get("o_que") or a["link"].startswith("https://www.sec.gov/"), ticker
            assert marca in (None, "antes do imposto", "depois do imposto"), ticker
            assert marca is None or (marca == "antes do imposto") == ("antes do imposto" in a["texto"]), ticker


def test_fica_no_mesmo_quadro_do_oficial():
    js = js_da_tela("detalhe")
    assert "mini('P/L', f(d.pl), real('P/L'" in js and "Real: sem ${PLL.oQue}" in js and "${notaExtra}" in js


def test_comparativo_mostra_os_dois_e_ordena_pelo_oficial():
    import pandas as pd

    import tela.estudo
    from tests.test_app import _carregar_funcao
    f = _carregar_funcao("_tabela_comparativo")
    f.__globals__.update(pd=pd, tela=tela)
    linhas = [{"Ticker": "A.SA", "P/L": 7.58, "_pl_extra": 23.05}, {"Ticker": "B.SA", "P/L": 100.0, "_pl_extra": None},
              {"Ticker": "C.SA", "P/L": None, "_prejuizo": True}, {"Ticker": "D.SA", "P/L": None}]
    t = f(linhas)
    assert list(t.data.columns)[1:3] == ["P/L", "P/L real"]
    assert list(t.data["P/L"].dropna().sort_values().index) == ["A.SA", "B.SA", "C.SA"]
    assert t.data["P/L real"].sort_values().index[0] == "A.SA"                                       # quem não tem fica no fim
    html = t.to_html()
    assert all(x in html for x in ("7,58", "23,05", "100,00", "prejuízo")) and "inf" not in html
    assert f([{**x, "_pl_extra": None} for x in linhas]).data.columns.tolist() == ["Ticker", "P/L"]      # sem ganho extra na lista, a coluna some


def test_desempate_do_brasil_usa_o_pl_real(monkeypatch):
    from tela import estudo
    monkeypatch.setattr(estudo, "dividendo_ano", lambda p: None)
    a = {"passa": 1, "ressalva": None, "alerta": None, "falta": ""}
    p = {"ticker": "A3", "codMoeda": "BRL", "pl": 7.58, "lynch": {"receitaTrimestre": 10.0}}
    assert estudo.dados_de_ordem(p, a)["pl"] == 7.58
    assert estudo.dados_de_ordem({**p, "plLimpo": {"pl": 23.05}}, a)["pl"] == 23.05
    assert estudo.dados_de_ordem({**p, "plLimpo": {"pl": None}}, a)["pl"] is None
