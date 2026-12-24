"""Aba Crescimento (24/12/2026): os números de crescimento vêm logo abaixo do preço."""
import re

from tela.montagem_js import js_da_tela


def test_faixa_e_tendencia_so_no_conservador():
    secoes = re.search(r"const SECOES = \{(.+?)\};", js_da_tela("detalhe")).group(1)
    modos = {k.strip("'"): re.findall(r"'(\w+)'", v) for k, v in re.findall(r"('?[\w-]+'?): \[(.*?)\]", secoes)}
    assert modos["faixa"] == modos["tendencia"] == ["graham"] and modos["modo-bloco"] == ["graham", "lynch"]
