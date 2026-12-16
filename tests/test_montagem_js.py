"""Quebra do tela/detalhe.js em fragmentos (15/12/2026): o JS entregue à tela tem que ser a entrada
com cada `//@incluir` trocado pelo fragmento - nada a mais, nada a menos, e ninguém pode ler o
arquivo de entrada cru (sem as seções)."""
import re
from pathlib import Path

import pytest

from tela.montagem_js import MARCA, expandir, js_da_tela

RAIZ = Path(__file__).resolve().parent.parent
ENTRADA = RAIZ / "tela" / "detalhe.js"


def _marcas():
    return [l.strip()[len(MARCA):].strip() for l in ENTRADA.read_text(encoding="utf-8").splitlines()
            if l.strip().startswith(MARCA)]


def test_js_montado_nao_tem_marca_e_tem_um_export_default():
    js = js_da_tela("detalhe")
    assert MARCA not in js
    assert js.count("export default function") == 1
    assert "function montar(root, d) {" in js


def test_toda_marca_aponta_pra_fragmento_existente_e_entra_inteiro():
    js = js_da_tela("detalhe")
    for rel in _marcas():
        frag = (RAIZ / "tela" / rel).read_text(encoding="utf-8")
        assert frag.endswith("\n") and frag in js, rel


def test_montagem_e_so_concatenacao():
    entrada = ENTRADA.read_text(encoding="utf-8").splitlines(keepends=True)
    esperado = sum(len((RAIZ / "tela" / rel).read_text(encoding="utf-8").splitlines(keepends=True))
                   for rel in _marcas()) + len(entrada) - len(_marcas())
    assert len(js_da_tela("detalhe").splitlines(keepends=True)) == esperado


def test_fragmento_nao_pode_incluir_fragmento(tmp_path):
    (tmp_path / "a.js").write_text(f"{MARCA}b.js\n", encoding="utf-8")
    with pytest.raises(ValueError):
        expandir(f"{MARCA}a.js\n", tmp_path)


def test_ninguem_le_detalhe_js_cru():
    """app.py, tools/ e testes leem por js_da_tela()/expandir(); ler tela/detalhe.js direto
    perderia as seções que estão em tela/detalhe/."""
    cru = re.compile(r"""["']detalhe\.js["']\)\.read_text|tela/detalhe\.js["']\)?\.read_text""")
    for arq in [RAIZ / "app.py", *RAIZ.glob("tools/*.py"), *RAIZ.glob("tests/*.py")]:
        assert not cru.search(arq.read_text(encoding="utf-8")), arq.name
