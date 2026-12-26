"""Texto dos dividendos no Retorno acumulado (26/12/2026, pedido do usuário): reinvestir contra guardar o dinheiro."""
import ast
from pathlib import Path

import pytest

import utils.formato
from calculos import retorno_em_dinheiro

FONTE = Path(__file__).parents[1].joinpath("app.py").read_text(encoding="utf-8")
FUNCOES = {n.name: ast.get_source_segment(FONTE, n) for n in ast.parse(FONTE).body if isinstance(n, ast.FunctionDef)}


def _texto(reinveste, per=2, **campos):
    ns = {"utils": utils}
    exec(FUNCOES["_ret_fmt"], ns)
    exec(FUNCOES["texto_dividendos"], ns)
    retorno = {"periodos": ["1 ano", "3 anos", "5 anos"], "total": [None, None, 362.14], "preco": [None, None, 44.86],
               "dinheiro": [None, None, 181.92], "dividendos": [None, None, 38.83], **campos}
    return ns["texto_dividendos"](retorno, per, "R$", reinveste)


def test_dinheiro_recebido_entra_na_conta():
    # PETR4 em 5 anos: 28,33 -> 41,04, com 38,83 de proventos
    assert retorno_em_dinheiro((41.04 / 28.33 - 1) * 100, 41.04, 38.83) == pytest.approx(((41.04 + 38.83) / 28.33 - 1) * 100)
    assert retorno_em_dinheiro(None, 10, 1) is None and retorno_em_dinheiro(10, 0, 1) is None


def test_efeito_de_reinvestir_nao_conta_o_dividendo_recebido():
    t = _texto(False)
    assert "R$ 38,83 em dividendos" in t and "180,2 pontos a mais" in t and "317" not in t and "bola de neve" not in t
    assert "182%" in _texto(True) and "362%" in _texto(True)


def test_reinvestir_que_rendeu_menos_e_dito_assim():
    assert "3,0 pontos a menos" in _texto(False, total=[None, None, 7.0], dinheiro=[None, None, 10.0])
    assert "pontos" not in _texto(False, total=[None, None, 10.0], dinheiro=[None, None, 10.04])


def test_sem_dividendo_ou_sem_dado():
    assert _texto(False, dividendos=[None, None, 0.0]) == "Sem dividendos em 5 anos."
    assert "None" not in _texto(True, per=0) and "None" not in _texto(False, per=0)
    assert "None" not in _texto(True, dinheiro=None)      # tela guardada antes desta versão
