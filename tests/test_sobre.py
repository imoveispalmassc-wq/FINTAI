"""Frase da empresa e valor de mercado no cartão do preço (utils/sobre.py)."""
import json
import re
from pathlib import Path

import pandas as pd
import pytest

import utils.sobre as sobre


def test_on_e_pn_entram_cada_uma_com_o_seu_preco():
    c = sobre._ler()["classes"]["PETR"]
    esperado = c["PETR3"] * 47.13 + c["PETR4"] * 41.80
    assert sobre.outra_classe("PETR4.SA") == "PETR3.SA" and sobre.outra_classe("PETR3.SA") == "PETR4.SA"
    # o mesmo valor, qualquer que seja o papel aberto
    assert sobre.valor("PETR4.SA", 41.80, {}, {}, 47.13) == pytest.approx(esperado) == sobre.valor("PETR3.SA", 47.13, {}, {}, 41.80)
    assert sobre.valor("PETR4.SA", 41.80, {"impliedSharesOutstanding": 9e9}, {}) is None      # sem o preço da outra, não chuta


def test_acao_comum_unit_bdr_e_eua():
    assert sobre.valor("WEGE3.SA", 50, {"impliedSharesOutstanding": 1}, {"acoes_total": 4e9}) == 200e9
    assert sobre.valor("SANB11.SA", 27, {}, {"acoes_total": 7.4e9}) == pytest.approx(99.9e9)
    assert sobre.valor("WEGE3.SA", 50, {"sharesOutstanding": 4e9}, {}) is None                # B3 só com o número do balanço
    assert sobre.valor("ROXO34.SA", 12, {"impliedSharesOutstanding": 29e9}, {}) == 348e9
    assert sobre.valor("MU", 680, {"impliedSharesOutstanding": 1e9, "sharesOutstanding": 5e8}, None) == 680e9
    assert sobre.valor("VOD.L", 75, {"impliedSharesOutstanding": 1e9}, None) is None          # Londres cota em centavos
    assert sobre.valor("MU", None, {"impliedSharesOutstanding": 1e9}, None) is None and sobre.valor("MU", 1, {}, None) is None


def test_a_tela_diz_de_onde_vem_a_quantidade():
    assert sobre.montar("WEGE3.SA", "R$", 50, {}, {"acoes_total": 4e9})["fonte"] == "CVM"
    assert sobre.montar("ROXO34.SA", "R$", 12, {"impliedSharesOutstanding": 29e9}, {})["fonte"] == "Yahoo" == sobre.montar("MU", "US$", 1, {}, None)["fonte"]


def test_desdobramento_depois_do_balanco():
    s = pd.Series([2.0, 0.0, 10.0], index=pd.to_datetime(["2026-05-01", "2026-09-30", "2026-11-03"]).tz_localize("America/Sao_Paulo"))
    fixos = {"acoes_total": 1e9, "data_ultimo_balanco": "30/09/2026"}
    assert sobre.valor("WEGE3.SA", 5, {}, fixos, splits=s) == 50e9 and sobre.valor("WEGE3.SA", 5, {}, fixos) == 5e9


@pytest.mark.parametrize("v,texto", [(578.4e9, "R$ 578 bilhões"), (4.9021e12, "R$ 4,9 trilhões"), (1.24e9, "R$ 1,2 bilhão"), (3e9, "R$ 3 bilhões"),
                                     (999.9e9, "R$ 1 trilhão"), (824e6, "R$ 824 milhões"), (1786e12, "R$ 1.786 trilhões")])
def test_por_extenso(v, texto):
    assert sobre.por_extenso(v, "R$") == texto


def test_frases_curtas_neutras_e_com_dono():
    d = json.loads(Path("utils/sobre.json").read_text(encoding="utf-8"))
    for t, f in d["frases"].items():
        assert 15 <= len(f) <= 95 and f.endswith(".") and "<" not in f, t
        assert not re.search(r"\b(melhor|oportunidade|comprar|barat|car[oa]\b|recomend|líder)", f, re.IGNORECASE), t
    assert sobre.frase("PETR3.SA") == sobre.frase("PETR4.SA") and sobre.frase("BPAC3.SA") and sobre.frase("MU") and sobre.frase("SPCX34.SA")
    assert sobre.frase("XXXX3.SA") is None and sobre.montar("XXXX3.SA", "R$", 1, {}, {}) is None
