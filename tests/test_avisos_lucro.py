"""Aviso de valor extraordinário dentro do lucro oficial (24/12/2026, UGPA3)."""
import json
from pathlib import Path

import pytest

from tela.dados import avisos_lucro
from tela.montagem_js import js_da_tela

AVISO = {"trimestre": "30/09/2026", "texto": "Inclui R$ 1 bi.", "fonte": "CVM, ITR", "pagina": 49, "link": "https://www.rad.cvm.gov.br/x"}
NA_CONTA = {"trimestres": [{"fim": "30/06/2026"}, {"fim": "30/09/2026"}]}


def test_aparece_so_enquanto_o_trimestre_esta_nos_12_meses():
    assert avisos_lucro("AAAA3.SA", NA_CONTA, {"AAAA3": [AVISO]})[0]["texto"] == "Inclui R$ 1 bi."
    assert avisos_lucro("AAAA3", {"trimestres": [{"fim": "31/12/2027"}]}, {"AAAA3": [AVISO]}) == []
    assert avisos_lucro("AAAA3", None, {"AAAA3": [AVISO]}) == [] == avisos_lucro("BBBB3", NA_CONTA, {"AAAA3": [AVISO]})


def test_soma_de_varios_trimestres_da_lugar_a_parte_que_sobra():
    tabela = {"AAAA3": [{**AVISO, "trimestre": "30/06/2026", "texto": "Soma."}, {**AVISO, "depois_de": "30/06/2026", "texto": "Resto."}]}
    so_o_novo = {"trimestres": [{"fim": "30/09/2026"}]}
    assert [a["texto"] for a in avisos_lucro("AAAA3", NA_CONTA, tabela)] == ["Soma."]
    assert [a["texto"] for a in avisos_lucro("AAAA3", so_o_novo, tabela)] == ["Resto."]


@pytest.mark.parametrize("campo,valor", [("fonte", ""), ("pagina", None), ("link", "https://br.investing.com/x"), ("texto", "")])
def test_sem_fonte_oficial_completa_nao_aparece(campo, valor):
    assert avisos_lucro("AAAA3", NA_CONTA, {"AAAA3": [{**AVISO, campo: valor}]}) == []


def test_arquivo_gravado_esta_completo_e_em_linguagem_neutra():
    tabela = json.loads((Path(__file__).parent.parent / "utils" / "avisos_lucro.json").read_text(encoding="utf-8"))
    for ticker, avisos in tabela.items():
        for a in avisos:
            assert avisos_lucro(ticker, {"trimestres": [{"fim": a["trimestre"]}]}, {ticker: [a]}), ticker
            assert not any(p in a["texto"].lower() for p in ("compre", "recomend", "barat", "caro", "oportunidade"))


def test_tela_mostra_no_topo():
    assert "d.avisosLucro" in js_da_tela("detalhe")


def test_variacao_sem_ganho_so_vale_no_ultimo_trimestre():
    tabela = {"AAAA3": [{**AVISO, "variacao_sem_ganho": -14}]}
    assert avisos_lucro("AAAA3", NA_CONTA, tabela)[0]["variacaoSemGanho"] == -14
    depois = {"trimestres": [{"fim": "30/09/2026"}, {"fim": "31/12/2026"}]}
    assert "variacaoSemGanho" not in avisos_lucro("AAAA3", depois, tabela)[0]


def test_documento_no_ri_vale_como_fonte_e_patrimonio_negativo_fica_sem_pvp_e_roe():
    """29/12/2026, AZUL3: crédito de imposto do 1T26 está no balanço publicado no RI (mziq); com patrimônio negativo, lucro não vira ROE negativo."""
    from tela.dados import pl_limpo
    from utils.dados_fixos import calcular_indicadores
    mziq = "https://api.mziq.com/mzfilemanager/v2/d/x"
    assert avisos_lucro("AAAA3", NA_CONTA, {"AAAA3": [{**AVISO, "link": mziq}]})[0]["link"] == mziq
    fixos = {"acoes_total": 100.0, "lucro_12m": 200.0, "dividendo_12m": None, "patrimonio_liquido": -500.0}
    ind = calcular_indicadores(fixos, 10.0)
    assert ind["pvp"] is None and ind["roe"] is None and ind["vpa"] == -5
    assert calcular_indicadores({**fixos, "patrimonio_liquido": 500.0}, 10.0)["roe"] == pytest.approx(0.4)
    item = [{"valor": 700.0, "tirarDoAno": "depois do imposto", "oQue": "crédito de imposto"}]
    limpo = pl_limpo(item, {"lucro_12m": 200.0}, 2.0, 10.0)
    assert limpo["pl"] is None and limpo["lpa"] == -5
