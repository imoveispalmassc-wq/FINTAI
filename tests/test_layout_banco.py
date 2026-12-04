"""Regressão de layout (04/12/2026: unificação do Selo no topo + remoção da aba "Banco -
Biblioteca"; depois, padronização do alerta bancário - PR #115 tinha criado 2 visuais diferentes
pra BBAS3 e BBDC4): como o projeto não roda JS em teste, isto só confere o CÓDIGO-FONTE de
tela/detalhe.html, tela/detalhe.js, tela/detalhe_fundo.js e tela/detalhe_fundo.html - não substitui
conferir a tela de verdade (Playwright/print), só evita que a mudança seja apagada por engano
depois ou que volte a duplicar selo/barra/card."""
import re
from pathlib import Path

DETALHE_HTML = (Path(__file__).parent.parent / "tela" / "detalhe.html").read_text(encoding="utf-8")
DETALHE_JS = (Path(__file__).parent.parent / "tela" / "detalhe.js").read_text(encoding="utf-8")
DETALHE_FUNDO_JS = (Path(__file__).parent.parent / "tela" / "detalhe_fundo.js").read_text(encoding="utf-8")
DETALHE_FUNDO_HTML = (Path(__file__).parent.parent / "tela" / "detalhe_fundo.html").read_text(encoding="utf-8")


def test_aba_banco_biblioteca_nao_existe_mais_no_layout():
    assert "banco-biblioteca" not in DETALHE_FUNDO_HTML
    assert "bancoBiblioteca" not in DETALHE_FUNDO_JS
    assert "BancoBiblioteca" not in DETALHE_FUNDO_JS
    # a aba "Banco" (utils/banco.py) continua
    assert 'id="banco"' in DETALHE_FUNDO_HTML


# ---------------- padrão único de alerta (04/12/2026) ----------------

def test_selo_e_barras_leem_so_d_alertabancario_nunca_seloFundamentos_ou_bancoAlerta_direto():
    """1 fonte única de dado (tela.dados._alerta_bancario) - tela/detalhe.js não decide mais
    sozinho se olha d.seloFundamentos ou d.bancoAlerta pra desenhar selo/barras (isso já foi
    decidido 1 vez só, no Python)."""
    assert "d.seloFundamentos" not in DETALHE_JS
    assert "d.bancoAlerta" not in DETALHE_JS
    assert "d.alertaBancario" in DETALHE_JS


def test_bloco_alerta_de_baixo_le_so_d_alertabancario():
    assert "d.bancoAlerta" not in DETALHE_FUNDO_JS
    assert "d.alertaBancario" in DETALHE_FUNDO_JS


def test_selo_duplicado_dentro_das_faixas_foi_removido():
    """BBAS3 tinha o selo repetido dentro da zona "Faixa inferior" (classe .selo-fund, diferente do
    .selo-fund-topo) - removido de propósito; só sobra o badge do topo."""
    assert "seloFundamentosHtml" not in DETALHE_JS
    assert 'class="selo-fund ' not in DETALHE_JS


def test_grafico_duplicado_dentro_do_bloco_alerta_foi_removido():
    """O bloco "Alerta - [Nome]" (tela/detalhe_fundo.js) não desenha mais barra nenhuma (.pf-barra) -
    só cards de texto; as barras existem 1x só, em "Por que está em alerta?" (tela/detalhe.js)."""
    assert "pf-barra" not in DETALHE_FUNDO_JS
    assert "Atenção aos fundamentos" not in DETALHE_FUNDO_JS   # badge não duplica aqui


def test_prova_fundamento_topo_existe_logo_abaixo_do_selo_do_topo():
    """"Por que está em alerta?" (provaFundamentosHtml) fica no elemento #prova-fundamento-topo,
    declarado no HTML logo depois de #selo-fund-topo e antes do gráfico/abas de modo - nunca
    dentro da Faixa de preço (onde morava antes desta mudança)."""
    m = re.search(r'<div id="selo-fund-topo"></div>\s*<div id="prova-fundamento-topo">', DETALHE_HTML)
    assert m is not None
    assert "$('prova-fundamento-topo').innerHTML = provaFundamentosHtml();" in DETALHE_JS
    # garante que não ficou nenhuma chamada perdida dentro de renderFaixa (posição antiga)
    assert DETALHE_JS.count("provaFundamentosHtml()") == 1


def test_selo_topo_aparece_so_1_vez_no_codigo():
    assert DETALHE_JS.count("seloFundamentosTopoHtml()") == 1
    assert DETALHE_JS.count("<div class=\"selo-fund-topo") == 1
