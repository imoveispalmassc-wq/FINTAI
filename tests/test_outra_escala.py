"""Preço em outra escala (grupamento que o Yahoo não registrou) sai do histórico (29/12/2026, AZUL3)."""
from pathlib import Path

import pandas as pd

from calculos import cortar_outra_escala


def _hist(precos):
    return pd.DataFrame({"Close": precos}, index=pd.bdate_range("2026-04-01", periods=len(precos)))


def test_corta_ate_o_ultimo_salto_impossivel():
    h = cortar_outra_escala(_hist([7.42, 341.25, 217.0, 30599848.0, 32249838.0, 30.54, 27.42]))
    assert list(h["Close"]) == [30.54, 27.42]


def test_queda_e_alta_fortes_de_verdade_ficam():
    precos = [1200.0, 272.0, 300.0, 830.0, None, 800.0]      # AMER3 caiu 77% num dia; MRNA subiu 177%
    assert len(cortar_outra_escala(_hist(precos))) == len(precos)


def test_sem_fechamento_antes_do_salto_ou_vazio():
    assert list(cortar_outra_escala(_hist([0.3, None, 10.8, 11.0]))["Close"]) == [10.8, 11.0]
    assert cortar_outra_escala(None) is None and cortar_outra_escala(_hist([])).empty


def test_app_corta_depois_de_completar_o_historico():
    fonte = Path("app.py").read_text(encoding="utf-8")
    corpo = fonte[fonte.index("def baixar("):fonte.index("def baixar_indice(")]
    assert corpo.index("cortar_outra_escala(") > corpo.index("fechamentos.completar(")
