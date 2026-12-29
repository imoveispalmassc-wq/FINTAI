"""Falta de balanço não é reprovação (29/12/2026): RADL3 e SHEL apareciam com "0 de 3", igual a quem foi reprovada."""
import pandas as pd

import tela.estudo
from tela.estudo import avaliar, titulo
from tests.test_app import _carregar_funcao


def test_titulo_sem_dado_nao_diz_zero_de_tres():
    sem = avaliar({"ticker": "SHEL", "preco": 99.5, "codMoeda": "USD", "lpa": 3.0})
    assert sem["criterios"][0]["passa"] is None and sem["sem_dado"] and titulo(sem) == "Sem dado para avaliar"
    reprovada = avaliar({"ticker": "XYZ", "preco": 99.5, "codMoeda": "USD", "lpa": -3.0})
    assert reprovada["criterios"][0]["passa"] is False and not reprovada["sem_dado"] and titulo(reprovada).startswith("0 de 3 etapas")


def test_tabela_mostra_traco_so_para_quem_nao_tem_dado():
    f = _carregar_funcao("_tabela_comparativo")
    f.__globals__.update(tela=tela, curto=_carregar_funcao("curto"), _quantidade=_carregar_funcao("_quantidade"))
    linha = lambda t, etapas, sem: {"Ticker": t, "Etapas": etapas, "_sem_dado": sem, "Preço": 10.0, "P/L": 9.0}      # noqa: E731
    tab = f([linha("RADL3.SA", 0, True), linha("AXIA3.SA", 0, False), linha("RENT3.SA", 3, False)])
    html = tab.to_html()
    assert html.count("0 de 3") == 1 and "3 de 3" in html and "—" in html
    assert "_sem_dado" not in tab.data and pd.api.types.is_numeric_dtype(tab.data["Etapas"])
