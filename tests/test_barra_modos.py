"""Barra de baixo com os 3 módulos (26/12/2026, pedido do usuário)."""
import re
from pathlib import Path

from tela.montagem_js import js_da_tela

TELA = Path(__file__).resolve().parent.parent / "tela"


def test_barra_tem_os_mesmos_modulos_na_mesma_ordem_e_comeca_escondida():
    html = (TELA / "detalhe.html").read_text(encoding="utf-8")
    topo, barra = html.split('<nav class="barra-modos"')
    assert re.findall(r'data-modo="(\w+)"', barra) == re.findall(r'data-modo="(\w+)"', topo) == ["lynch", "graham", "simons"]
    assert "hidden>" in barra.split("\n")[0] and re.search(r'id="barra-lista"[^>]* hidden>', barra) and re.search(r'id="menu-lista" hidden>', barra)


def test_os_dois_grupos_de_botoes_trocam_e_travam_juntos():
    js = js_da_tela("detalhe")
    assert ".modos button'" not in js and "querySelector('.modos button" not in js      # só o grupo de cima ficaria marcado ou travado
    assert js.count("root.querySelectorAll('button[data-modo]')") == 2
    assert "root.querySelectorAll('button[data-modo=\"lynch\"]')" in js


def test_lista_so_aparece_com_o_comparativo_na_pagina():
    js, app = js_da_tela("detalhe"), (TELA.parent / "app.py").read_text(encoding="utf-8")
    assert "$('barra-lista').hidden = !abasDaLista()" in js
    assert ".st-key-abas_lista" in js and 'key="abas_lista"' in app
    html = (TELA / "detalhe.html").read_text(encoding="utf-8")
    nomes = re.findall(r'data-aba="(\w+)"', html)       # o toque acha a aba pelo nome: tem que ser o mesmo do app.py
    assert nomes == ["Comparativo", "Estudo"] and 'st.tabs(["Comparativo", "Estudo"])' in app
