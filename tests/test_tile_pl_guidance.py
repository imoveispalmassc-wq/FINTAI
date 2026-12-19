"""Tile "P/L guidance (trimestre)" na grade do Crescimento (pedido do usuário, 19/12/2026).

O P/L Futuro pro-forma da regra 1 de `tela.modos.card_futuro` (PR #237) sai do card avulso e vive só num
tile da grade "Crescimento - passado x futuro". Sem guidance GAAP válido, o tile não aparece. A conta
continua só em `card_futuro` (nada de fórmula duplicada no JS)."""
import json
import pathlib
import re

import pytest

from tela import dados as td
from tela.montagem_js import js_da_tela

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PRECO_REF = 806.37      # cotação de referência do pedido do usuário


def _mu(preco=PRECO_REF):
    lpa, fonte, sec = td.contabil_12m("MU", None)
    return td.card_futuro(td.outlook_trimestral_eua("MU"), sec, preco, preco / lpa, fonte)


def test_mu_valor_do_tile_vem_da_cascata():
    # 806,37 ÷ (110,80 − 12,07 + 43,15 = 141,88) = 5,68
    c = _mu()
    assert c["regra"] == 1 and c["periodo"] == "2T FY2027" and c["lpaProForma"] == 141.88
    assert f"{c['plFuturo']:.2f}" == "5.68"


def test_js_tile_so_na_regra_1_e_sem_card_avulso():
    js = js_da_tela("detalhe")
    trecho = js[js.index("const tilePlGuia"):js.index("const tilePlGuia") + 400]
    assert trecho.startswith("const tilePlGuia = C.regra === 1 && tem(C.plFuturo)")
    assert "mini(`P/L guidance (${C.periodo" in trecho and "mini('LPA 12 meses', din(C.lpaTtm))" in trecho
    assert ": '';" in trecho          # sem guidance: nem P/L guidance nem LPA 12 meses
    assert "${tilePlGuia}" in js[js.index("Crescimento <small>passado x futuro</small>"):]
    # card avulso da regra 1 removido; conta não duplicada no JS (só lê C.plFuturo)
    assert "P/L Futuro (pro-forma)</span>" not in js and "Trimestre que sai" not in js
    assert "C.lpaTtm - " not in js and "lpaSai +" not in js


def _browser(pw):
    try:
        return pw.chromium.launch()
    except Exception:  # noqa: BLE001
        for cam in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser"):
            if pathlib.Path(cam).exists():
                return pw.chromium.launch(executable_path=cam)
    pytest.skip("Sem navegador para renderizar a tela")


def _pagina_com(card, tmp_path):
    import subprocess
    import sys
    subprocess.run([sys.executable, str(RAIZ / "tools" / "gerar_demo.py")], check=True, capture_output=True)
    html = (RAIZ / "docs" / "index.html").read_text(encoding="utf-8")
    k = html.index('"cardFuturo":') + len('"cardFuturo":')
    dep, i = 0, k
    while True:
        dep += html[i] == "{"
        dep -= html[i] == "}"
        i += 1
        if dep == 0:
            break
    arq = tmp_path / "tela.html"
    arq.write_text(html[:k] + json.dumps(card, ensure_ascii=False) + html[i:], encoding="utf-8")
    return arq.as_uri()


def test_js_linha_curta_do_pegfuturo_so_quando_barrado():
    js = js_da_tela("detalhe")
    assert "const linhaPegFuturo = C.regra === 1 && !tem(C.peg) && C.pegMotivo" in js
    assert "${linhaPegFuturo}" in js[js.index("Crescimento <small>passado x futuro</small>"):]


@pytest.mark.parametrize("caso", ["mu", "sem_guidance"])
def test_tela_renderiza_tile_ou_grade_sem_ele(caso, tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    if caso == "mu":
        card = _mu()
    else:
        sec = {"status": "ok", "lpa_12m": 8.6, "trimestres": [
            {"fim": f, "lpa": v, "tipo": "GAAP"} for f, v in
            zip(("30/11/2025", "28/02/2026", "31/05/2026", "31/08/2026"), (2.0, 2.1, 2.2, 2.3))]}
        card = td.card_futuro(None, sec, 172.0, 20.0, "SEC 10-Q")
    url = _pagina_com(card, tmp_path)
    with sync_api.sync_playwright() as pw:
        nav = _browser(pw)
        p = nav.new_page()
        erros = []
        p.on("pageerror", lambda e: erros.append(str(e)))
        p.add_init_script("try { sessionStorage.setItem('fintai-modo', 'lynch'); } catch (e) {}")
        p.goto(url)
        p.wait_for_timeout(500)
        texto = p.inner_text("body")
        nav.close()
    assert not erros
    grade = texto[texto.index("passado x futuro"):]
    if caso == "mu":
        assert re.search(r"P/L GUIDANCE \(2T FY2027\)\s*5,68", grade, re.I)
        assert "PRO-FORMA" not in texto.upper() and "Trimestre que sai" not in texto
        assert "Sem PEG futuro: Base muito baixa" in grade
        # par lado a lado: P/L guidance e, na célula seguinte, LPA 12 meses = LPA TTM GAAP gravado (110,80)
        assert re.search(r"P/L GUIDANCE \(2T FY2027\)\s*5,68\s*LPA 12 MESES\s*US\$\s*110,80\s*Sem PEG futuro", grade, re.I)
    else:
        # regra 3: nenhum card de futuro, nenhuma linha de PEG futuro, P/L só no tile da grade
        assert card["regra"] == 3
        assert "GUIDANCE (" not in grade.upper() and "Sem PEG futuro" not in grade
        assert "LPA 12 MESES" not in grade.upper()
        assert "P/L (12 MESES)" not in texto.upper()
        assert "20,00" not in grade      # o P/L do card da regra 3 (20,00) não aparece; só o tile P/L da grade
        assert "PEG (LUCRO REALIZADO)" in grade.upper() and "CRESCIMENTO AO ANO" in grade.upper()
