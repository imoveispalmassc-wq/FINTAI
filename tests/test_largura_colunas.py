"""Número grande (won) cabe inteiro na tabela; as outras listas não mudam de largura (30/12/2026)."""
from tests.test_app import _carregar_funcao

BASE = {"Preço": 58}
texto, numero = _carregar_funcao("_largura_do_texto"), _carregar_funcao("_largura_do_numero")
numero.__globals__.update(LARGURA_COLUNA=BASE, _largura_do_texto=texto)


def test_largura_so_cresce_quando_precisa():
    assert numero("Preço", [712.35, 9999.0, None, float("nan"), float("inf")]) == 58
    assert numero("Preço", []) == 58
    assert numero("Preço", [41.8, 1_124_000.0]) >= 98          # 98: a largura que já cabia na FINTAI Ásia


def test_after_mais_longo_ocupa_mais():
    assert texto("After 1.234,56 (+10,44%)") > texto("Pré 717,98 (+0,79%)") > 132
