"""Regressão de layout (04/12/2026, unificação do Selo no topo + remoção da aba "Banco -
Biblioteca"): como o projeto não roda JS em teste, isto só confere o CÓDIGO-FONTE de
tela/detalhe.js, tela/detalhe_fundo.js e tela/detalhe_fundo.html - não substitui conferir a tela
de verdade (Playwright/print), só evita que a mudança seja apagada por engano depois."""
from pathlib import Path

DETALHE_JS = (Path(__file__).parent.parent / "tela" / "detalhe.js").read_text(encoding="utf-8")
DETALHE_FUNDO_JS = (Path(__file__).parent.parent / "tela" / "detalhe_fundo.js").read_text(encoding="utf-8")
DETALHE_FUNDO_HTML = (Path(__file__).parent.parent / "tela" / "detalhe_fundo.html").read_text(encoding="utf-8")


def test_selo_topo_cai_para_banco_alerta_quando_nao_tem_selo_de_fundamentos():
    """Unificação (04/12/2026): sem d.seloFundamentos, o badge do topo usa d.bancoAlerta (mesma
    posição/visual) - nunca esconde o banco que só tem o bloco "Alerta" (ex. BBDC4)."""
    assert "const A = d.bancoAlerta;" in DETALHE_JS
    assert "Atenção aos fundamentos" in DETALHE_JS


def test_aba_banco_biblioteca_nao_existe_mais_no_layout():
    assert "banco-biblioteca" not in DETALHE_FUNDO_HTML
    assert "bancoBiblioteca" not in DETALHE_FUNDO_JS
    assert "BancoBiblioteca" not in DETALHE_FUNDO_JS
    # a aba "Banco" (utils/banco.py) continua
    assert 'id="banco"' in DETALHE_FUNDO_HTML
