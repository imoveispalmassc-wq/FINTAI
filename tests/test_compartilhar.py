"""Botão de compartilhar da tela inicial (29/12/2026): o link nunca leva a lista de quem envia."""
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def test_link_e_so_a_entrada_do_app():
    js = (RAIZ / "tela" / "compartilhar.js").read_text(encoding="utf-8")
    codigo = js.split("*/", 1)[1]
    assert "const link = window.location.origin + '/';" in codigo
    assert "location.href" not in codigo and "location.search" not in codigo and "?w=" not in codigo
    assert codigo.count("url:") == 1 and "url: link" in codigo


def test_botao_so_na_tela_inicial():
    app = (RAIZ / "app.py").read_text(encoding="utf-8")
    assert app.count("compartilhar(data=") == 1
    assert app.index("if not tickers:\n    adiantar_minha_lista()") < app.index("compartilhar(data=") < app.index("_prontos, _refazendo, _hora = ler_guardados(tickers)")
