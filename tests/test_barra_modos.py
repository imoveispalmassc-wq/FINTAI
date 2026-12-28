"""Barra de baixo: único lugar dos 3 módulos e do Comparativo/Estudo (26/12/2026, pedido do usuário)."""
import re
from pathlib import Path

from tela.montagem_js import js_da_tela

TELA = Path(__file__).resolve().parent.parent / "tela"
HTML = (TELA / "detalhe.html").read_text(encoding="utf-8")
CSS = (TELA / "detalhe.css").read_text(encoding="utf-8")
APP = (TELA.parent / "app.py").read_text(encoding="utf-8")


def test_modulos_so_na_barra_e_na_ordem():
    antes, barra = HTML.split('<nav class="barra-modos"')
    assert "data-modo" not in antes and "hidden" not in barra.split("\n")[0]
    assert re.findall(r'data-modo="(\w+)"', barra) == ["lynch", "simons", "graham"]      # pedido do usuário, 28/12/2026


def test_comparativo_e_estudo_pelo_nome_da_aba_e_escondidos_sem_lista():
    assert re.findall(r'data-aba="(\w+)"', HTML) == ["Comparativo", "Estudo"] and 'st.tabs(["Comparativo", "Estudo"])' in APP
    assert re.search(r'id="barra-listas"[^>]* hidden>', HTML)
    js = js_da_tela("detalhe")
    assert "$('barra-listas').hidden = !lista()" in js and 'key="abas_lista"' in APP


def test_abas_de_cima_voltam_quando_nao_ha_barra():
    assert 'html[data-fintai-barra] .st-key-abas_lista [role="tablist"] { display:none; }' in APP
    assert "toggleAttribute('data-fintai-barra', visiveis.size > 0)" in js_da_tela("detalhe")


def test_barra_desvia_dos_logos_do_streamlit_sem_esconder():
    assert ".barra-modos.com-logos .listas { padding-right: 117px; }" in CSS
    assert "viewerBadge" not in APP + CSS + js_da_tela("detalhe")


def test_lista_e_acao_em_telas_separadas():
    assert 'html[data-fintai-barra][data-fintai-tela="acao"] .st-key-lista_bloco { display:none; }' in APP
    # a barra fica dentro dos painéis: com display:none ela sumiria junto
    regra = re.search(r'html\[data-fintai-tela="lista"\] \.st-key-acoes_bloco \{([^}]*)\}', APP).group(1)
    assert "visibility:hidden" in regra and "display" not in regra and "visibility: visible" in CSS
    assert "fintaiTela = 'acao'" in (TELA / "abrir_aba.js").read_text(encoding="utf-8")
    assert "fintaiTela = tela" in (TELA / "manter_aba.js").read_text(encoding="utf-8")
