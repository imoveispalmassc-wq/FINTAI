"""Traço da âncora na régua da Faixa de preço (16/12/2026): referência visual do preço médio de 1 ano,
de onde saem os cortes 0,70× e 1,30×. Não pode mexer nos números/traços que já existiam (no celular a
linha de números já está cheia) e tem de seguir a mesma transformação da bolinha (CLAUDE.md 2.5/3.2)."""
import re

from tela.montagem_js import js_da_tela

JS = js_da_tela("detalhe")
FAIXA = JS[JS.index("function renderFaixa()"):JS.index("renderFaixa();", JS.index("function renderFaixa()"))]


def test_ancora_tem_traco_proprio_com_a_mesma_transformacao_da_bolinha():
    assert "C.ancora1a" in FAIXA
    assert "const aAnc = temAnc ? remapear(aAncBruta) : null;" in FAIXA
    assert 'class="traco ancora"' in FAIXA


def test_ancora_nao_entra_no_afastar_nem_na_escala():
    """Entrar no afastar() empurrava o limite de 5 anos para fora da régua no celular (MU, 16/12/2026)."""
    pontos = FAIXA[FAIXA.index("const pontosAjuste = ["):FAIXA.index("].filter(Boolean).sort")]
    assert "anc" not in pontos
    disponiveis = FAIXA[FAIXA.index("const pontosDisponiveis"):FAIXA.index(".filter(tem)")]
    assert "ancora1a" not in disponiveis


def test_legenda_diz_o_que_e_cada_traco_colorido():
    assert "Âncora (preço médio de 1 ano)" in FAIXA and "Média de 200 dias" in FAIXA
    assert re.search(r"COR_ANCORA = '#[0-9a-f]{6}'", FAIXA)
