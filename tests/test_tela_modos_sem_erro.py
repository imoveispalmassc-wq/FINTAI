"""Regressão (16/12/2026, print do usuário na NVDA): "Can't find variable: rg" derrubou a tela
inteira - a variável `rg` do modo Conservador foi apagada junto com a do Crescimento."""
import pathlib

import pytest

RAIZ = pathlib.Path(__file__).resolve().parents[1]


def test_conservador_define_rg_antes_de_usar():
    js = (RAIZ / "tela" / "detalhe" / "bloco_modo.js").read_text(encoding="utf-8")   # bloco de cada modo
    graham = js[js.index("if (modo === 'graham') {"):js.index("} else if (modo === 'lynch') {")]
    assert "const rg = d.regra" in graham and graham.index("const rg = d.regra") < graham.index("rg.status")


def test_os_3_modos_abrem_sem_erro_de_js(tmp_path):
    """Abre a página de exemplo em cada modo e clica nos 3 botões: nenhum erro de JavaScript."""
    sync_api = pytest.importorskip("playwright.sync_api")
    import subprocess
    import sys
    subprocess.run([sys.executable, str(RAIZ / "tools" / "gerar_demo.py")], check=True, capture_output=True)
    pagina = (RAIZ / "docs" / "index.html").as_uri()
    try:
        with sync_api.sync_playwright() as pw:
            nav = pw.chromium.launch()
            for modo in ("graham", "lynch", "simons"):
                p = nav.new_page()
                erros = []
                p.on("pageerror", lambda e: erros.append(str(e)))
                p.add_init_script(f"try {{ sessionStorage.setItem('fintai-modo', '{modo}'); }} catch (e) {{}}")
                p.goto(pagina)
                p.wait_for_timeout(500)
                for m in ("graham", "lynch", "simons"):
                    bt = p.locator(f'.modos button[data-modo="{m}"]')
                    if bt.is_enabled():
                        bt.click()
                        p.wait_for_timeout(100)
                assert not erros, (modo, erros)
                p.close()
            nav.close()
    except Exception as e:  # noqa: BLE001 - navegador indisponível no ambiente: não é o erro testado
        if "Executable doesn't exist" in str(e) or "BrowserType.launch" in str(e):
            pytest.skip(f"Chromium indisponível: {e}")
        raise


def test_ultimos_trimestres_so_diz_receita_quando_tem_receita():
    """Print do usuário (NVDA, 16/12/2026): cabeçalho "LPA · Receita" sem nenhuma receita na lista.
    O rótulo acompanha o dado: sem receita gravada, só "LPA"."""
    js = (RAIZ / "tela" / "detalhe" / "bloco_modo.js").read_text(encoding="utf-8")
    card = js[js.index("Últimos trimestres"):]
    card = card[:card.index("</div>`).join('')")]
    assert "<b class=\"nota\">LPA · Receita</b>" not in card
    assert "L.trimestres5.some(t => tem(t.receita)) ? 'LPA · Receita' : 'LPA'" in card


def test_crescimento_usa_a_faixa_do_conservador():
    """Pedido do usuário (16/12/2026, print da NVDA): o gráfico do Crescimento com as zonas pela MM200
    ficava espremido e confuso; o Crescimento passa a usar a MESMA faixa do Conservador."""
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "d.lynch.preco" not in js and "d.lynch && d.lynch.preco" not in js
    assert "faixa: ['graham', 'lynch']" in js
    assert js.count("(modo === 'graham' || modo === 'lynch') && d.conservadorFaixa") >= 3
