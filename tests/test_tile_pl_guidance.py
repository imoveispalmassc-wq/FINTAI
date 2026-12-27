"""Tile "P/L guidance (trimestre)" na grade do Crescimento (pedido do usuário, 19/12/2026).

O P/L Futuro pro-forma da regra 1 de `tela.modos.card_futuro` (PR #237) sai do card avulso e vive só num
tile da grade "Crescimento - passado x futuro". Sem guidance GAAP válido, o tile não aparece. A conta
continua só em `card_futuro` (nada de fórmula duplicada no JS)."""
import datetime as dt
import json
import pathlib
import re

import pytest

from tela import dados as td
from tela.montagem_js import js_da_tela

HOJE = dt.date(2026, 12, 19)      # data fixa: as datas de teste não podem virar "passadas" com o tempo
FONTE = "Yahoo Finance (calendário de resultados), coletado em 19/12/2026"
RAIZ = pathlib.Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.usefixtures("congelado")      # números da MU de 22/12/2026: ver tests/conftest.py
PRECO_REF = 806.37      # cotação de referência do pedido do usuário


def _mu(preco=PRECO_REF):
    lpa, fonte, sec = td.contabil_12m("MU", None)
    return td.card_futuro(td.outlook_trimestral_eua("MU"), sec, preco, preco / lpa, fonte)


def test_mu_valor_do_tile_vem_da_cascata():
    # 806,37 ÷ (110,80 − 12,07 + 43,15 = 141,88) = 5,68
    c = _mu()
    assert c["regra"] == 1 and c["periodo"] == "2T FY2027" and c["lpaProForma"] == 141.88
    assert f"{c['plFuturo']:.2f}" == "5.68"


def test_mu_guidance_anualizado_e_referencia_separada():
    # 43,15 × 4 = 172,60; 806,37 ÷ 172,60 = 4,67. Não mexe na regra 1 nem no P/L pro-forma (sem anualizar).
    c = _mu()
    assert c["lpaGuia"] == 43.15 and c["lpaGuiaAnual"] == 172.6
    assert f"{c['plGuiaAnual']:.2f}" == "4.67"
    assert c["regra"] == 1 and c["lpaProForma"] == 141.88 and f"{c['plFuturo']:.2f}" == "5.68"


def test_sem_guidance_nao_tem_anualizado():
    sec = {"status": "ok", "lpa_12m": 8.6, "trimestres": [
        {"fim": f, "lpa": v, "tipo": "GAAP"} for f, v in
        zip(("30/11/2025", "28/02/2026", "31/05/2026", "31/08/2026"), (2.0, 2.1, 2.2, 2.3))]}
    c = td.card_futuro(None, sec, 172.0, 20.0, "SEC 10-Q")
    assert c["lpaGuiaAnual"] is None and c["plGuiaAnual"] is None


def test_js_fileira3_anualizada_so_junto_da_fileira2():
    js = js_da_tela("detalhe")
    assert "const fileira3 = fileira2 && tem(V.lpaGuiaAnual) && tem(V.plGuiaAnual)" in js
    assert "mini(`LPA guidance anualizado${marca} (${per})`, din(V.lpaGuiaAnual))}${mini(`P/L guidance anualizado${marca}`, f(V.plGuiaAnual))" in js
    corpo = js[js.index("Crescimento <small>passado x futuro</small>"):]
    assert corpo.index("${fileira1}${fileira2}${fileira3}") < corpo.index("${linhaPegFuturo}")
    assert "* 4" not in js and "*4" not in js      # o × 4 fica só em card_futuro


def test_js_fileiras_lpa_antes_do_pl_e_futuro_so_com_guidance():
    """19/12/2026 (pedido do usuário): fileira 1 = LPA 12 meses | P/L; fileira 2 (só regra 1) = LPA c/ guidance
    (LPA pro-forma de card_futuro) | P/L guidance; depois a linha do motivo e os demais tiles."""
    js = js_da_tela("detalhe")
    assert "const fileira1 = tem(lpa12) ? `<div class=\"grade2\">${mini('LPA 12 meses', din(lpa12), bolaAtualizacao(d.atualizacao))}${tileP}</div>` : '';" in js
    assert "const fileira2 = (C.regra === 1 || J) && tem(V.plFuturo) && tem(V.lpaProForma)" in js
    assert "mini(`LPA c/ guidance${marca} (${per})`, din(V.lpaProForma), proxResultado)}${mini(`P/L guidance${marca} (${per})`, f(V.plFuturo))" in js
    corpo = js[js.index("Crescimento <small>passado x futuro</small>"):]
    assert corpo.index("${fileira1}${fileira2}${fileira3}") < corpo.index("${linhaPegFuturo}") < corpo.index("${tilesCresc}") < corpo.index("Receita no trimestre") < corpo.index("PEG (lucro realizado)")
    # card avulso da regra 1 removido; conta não duplicada no JS (só lê valores prontos)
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


def _pagina_com(card, tmp_path, pl=None, lpa=None):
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
    html = html[:k] + json.dumps(card, ensure_ascii=False) + html[i:]
    if pl is not None:
        html = re.sub(r'"pl":[-0-9.]+,"plMedio12"', f'"pl":{pl},"plMedio12"', html, count=1)
    if lpa is not None:
        html = re.sub(r'"lpa":[-0-9.]+,"lpaAgora"', f'"lpa":{lpa},"lpaAgora"', html, count=1)
    arq = tmp_path / "tela.html"
    arq.write_text(html, encoding="utf-8")
    return arq.as_uri()


def test_js_linha_curta_do_pegfuturo_so_quando_barrado():
    js = js_da_tela("detalhe")
    assert "const linhaPegFuturo = C.regra === 1 && !tem(C.peg) && C.pegMotivo" in js
    assert "${linhaPegFuturo}" in js[js.index("Crescimento <small>passado x futuro</small>"):]


@pytest.mark.parametrize("caso", ["mu", "sem_guidance"])
def test_tela_renderiza_tile_ou_grade_sem_ele(caso, tmp_path):
    sync_api = pytest.importorskip("playwright.sync_api")
    pl = lpa = None
    if caso == "mu":
        card = _mu()
        lpa = card["lpaTtm"]
        pl = round(PRECO_REF / lpa, 4)
    else:
        sec = {"status": "ok", "lpa_12m": 8.6, "trimestres": [
            {"fim": f, "lpa": v, "tipo": "GAAP"} for f, v in
            zip(("30/11/2025", "28/02/2026", "31/05/2026", "31/08/2026"), (2.0, 2.1, 2.2, 2.3))]}
        card = td.card_futuro(None, sec, 172.0, 20.0, "SEC 10-Q")
    url = _pagina_com(card, tmp_path, pl, lpa)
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
        # ordem: LPA 12 meses | P/L, LPA c/ guidance | P/L guidance, anualizados, linha do motivo, depois o PEG realizado
        assert re.search(r"LPA 12 MESES\s*US\$\s*110,80\s*P/L\s*7,28\s*LPA C/ GUIDANCE \(2T FY2027\)\s*US\$\s*141,88\s*"
                         r"P/L GUIDANCE \(2T FY2027\)\s*5,68\s*LPA GUIDANCE ANUALIZADO \(2T FY2027\)\s*US\$\s*172,60\s*"
                         r"P/L GUIDANCE ANUALIZADO\s*4,67\s*Sem PEG futuro: Base muito baixa\s*CRESCIMENTO DO LUCRO.*CRESCIMENTO AO ANO.*PEG \(LUCRO REALIZADO\)",
                         grade, re.I | re.S)
    else:
        # regra 3: nenhum card de futuro, nenhuma linha de PEG futuro, P/L só no tile da grade
        assert card["regra"] == 3
        assert "GUIDANCE (" not in grade.upper() and "Sem PEG futuro" not in grade
        # fileira 1 continua (LPA 12 meses | P/L, sem depender do guidance); a fileira 2 some sem deixar célula
        assert re.search(r"LPA 12 MESES\s*US\$\s*[0-9.,]+\s*P/L\s*[0-9.,]+\s*CRESCIMENTO DO LUCRO.*CRESCIMENTO AO ANO.*PEG \(LUCRO REALIZADO\)", grade, re.I | re.S)
        assert "C/ GUIDANCE" not in grade.upper() and "ANUALIZADO" not in grade.upper()
        assert "P/L (12 MESES)" not in texto.upper()
        assert "20,00" not in grade      # o P/L do card da regra 3 (20,00) não aparece; só o tile P/L da grade
        assert "PEG (LUCRO REALIZADO)" in grade.upper() and "CRESCIMENTO AO ANO" in grade.upper()


def test_card_futuro_yahoo_e_proximo_anuncio_removidos():
    """19/12/2026: sem o card 'Futuro' do Yahoo nem 'Próximo anúncio previsto'."""
    js = js_da_tela("detalhe")
    assert "O que o Yahoo fornece de estimativa" not in js and "Próximo anúncio previsto" not in js
    assert '<span class="rot">Futuro</span>' not in js


def test_crescimento_sem_card_de_guidance_e_bolinha_no_tile_2t():
    """19/12/2026 (pedido do usuário): no Crescimento o guidance já está nos tiles do 2T; o card separado sai e a
    bolinha com data fica dentro do tile 'LPA c/ guidance'. Os outros modos mantêm o card."""
    js = js_da_tela("detalhe")
    cresc = js[(i := js.index("const L = d.lynch, F = L.futuro;")):js.index("// Quantitativo: os blocos dele", i)]
    assert "outlookHtml" not in cresc
    assert "bolaAtualizacao(OT" not in cresc
    assert js.count("${outlookHtml}") == 1      # só no Conservador (Quantitativo sem ele desde 23/12/2026)
    assert "PEG usa só lucro já realizado" in js


def test_sexta_linha_previsao_no_card_ultimos_trimestres():
    """19/12/2026 (pedido do usuário): guidance do 2T (LPA e receita, ponto médio) como 6ª linha do card
    'Últimos trimestres', só previsão; não entra no TTM."""
    c = _mu()
    assert c["regra"] == 1 and c["lpaGuia"] == 43.15 and c["receitaGuia"] is not None
    from components.lpa_chart import pontos_por_trimestre
    lpa, receita, _ = pontos_por_trimestre({"lynch": {"cardFuturo": c, "trimestres5": [{"fim": "31/08/2026", "lpa": 20.0, "receita": 30e9}]}})
    assert lpa[-1]["valor"] == 43.15 and "previsão" in lpa[-1]["ano"] and "previsão" in receita[-1]["ano"]
    sec = {"status": "ok", "lpa_12m": 8.6, "trimestres": [
        {"fim": f, "lpa": v, "tipo": "GAAP"} for f, v in
        zip(("30/11/2025", "28/02/2026", "31/05/2026", "31/08/2026"), (2.0, 2.1, 2.2, 2.3))]}
    assert td.card_futuro(None, sec, 172.0, 20.0, "SEC 10-Q")["receitaGuia"] is None


def test_quadrinho_sem_dado_some_do_crescimento(tmp_path):
    """27/12/2026: sem PEG nem crescimento oficial, nada de "—" nem de "Sem dado"; fica só a linha com o motivo."""
    sync_api = pytest.importorskip("playwright.sync_api")
    url = _pagina_com(_mu(), tmp_path)
    arq = tmp_path / "tela.html"
    html, n = re.subn(r'"pegRealizado":\{[^{}]*(?:\[[^\]]*\][^{}]*)*\}', '"pegRealizado":{"peg":null,"motivo":"Sem lucro anual oficial"}', arq.read_text(encoding="utf-8"), count=1)
    assert n == 1
    arq.write_text(html, encoding="utf-8")
    with sync_api.sync_playwright() as pw:
        nav = _browser(pw)
        p = nav.new_page()
        erros = []
        p.on("pageerror", lambda e: erros.append(str(e)))
        p.add_init_script("try { sessionStorage.setItem('fintai-modo', 'lynch'); } catch (e) {}")
        p.goto(url)
        p.wait_for_timeout(500)
        bloco = p.inner_text("#modo-bloco")
        nav.close()
    assert not erros and "Sem PEG: Sem lucro anual oficial." in bloco
    assert "—" not in bloco and "Sem dado" not in bloco and "CRESCIMENTO AO ANO" not in bloco.upper()


def test_pl_e_lpa_na_grade_do_crescimento():
    """A grade do Crescimento mantém LPA 12 meses | P/L; os Indicadores ficam só no Conservador (26/12/2026)."""
    assert "mini('LPA 12 meses'" in js_da_tela("detalhe") and "mini('P/L'" in js_da_tela("detalhe")
    assert "indicadores: ['graham']" in js_da_tela("detalhe_fundo")


# ---- 19/12/2026: bolinha no LPA 12 MESES, "Próximo resultado" no tile do guidance, biblioteca gravada ----
from utils import proximo_resultado as pr  # noqa: E402


def _tela_texto_tiles(tmp_path, card, atualizacao=None):
    """Renderiza a grade do Crescimento e devolve {rótulo do tile: texto completo do tile}."""
    sync_api = pytest.importorskip("playwright.sync_api")
    url = _pagina_com(card, tmp_path, round(PRECO_REF / card["lpaTtm"], 4), card["lpaTtm"])
    arq = pathlib.Path(url[len("file://"):])
    if atualizacao:
        html = arq.read_text(encoding="utf-8")
        # o JSON de demonstração não traz a data de atualização do TTM: entra no topo de `d`, antes de "lynch"
        html = html.replace('"lynch":{', f'"atualizacao":{json.dumps(atualizacao)},"lynch":{{', 1)
        arq.write_text(html, encoding="utf-8")
    with sync_api.sync_playwright() as pw:
        nav = _browser(pw)
        p = nav.new_page()
        erros = []
        p.on("pageerror", lambda e: erros.append(str(e)))
        p.add_init_script("try { sessionStorage.setItem('fintai-modo', 'lynch'); } catch (e) {}")
        p.goto(url)
        p.wait_for_timeout(500)
        tiles = p.eval_on_selector_all("#modo-bloco .ind", "els => els.map(e => e.innerText)")
        nav.close()
    assert not erros
    return {t.split("\n")[0].upper(): t for t in tiles}


ATUAL = {"em": "18/12 17:30", "iso": "2026-12-18T17:30:00-03:00", "tri": "03/09/2026", "triData": None}


def test_bolinha_so_no_tile_lpa_12_meses_com_a_data_do_ttm(tmp_path):
    card = {**_mu(), "proximoResultado": {"data": "24/03/2027", "oficial": False}}
    tiles = _tela_texto_tiles(tmp_path, card, ATUAL)
    assert "Atualizado em 18/12 às 17:30" in tiles["LPA 12 MESES"]
    com_bolinha = [r for r, t in tiles.items() if "Atualizado em" in t]
    assert com_bolinha == ["LPA 12 MESES"]
    assert "Atualizado em" not in tiles["LPA C/ GUIDANCE (2T FY2027)"]


def test_sem_data_do_ttm_nao_ha_bolinha_no_lpa_12_meses(tmp_path):
    card = _mu()
    sync_api = pytest.importorskip("playwright.sync_api")
    url = _pagina_com(card, tmp_path, round(PRECO_REF / card["lpaTtm"], 4), card["lpaTtm"])
    arq = pathlib.Path(url[len("file://"):])
    assert '"atualizacao":' not in arq.read_text(encoding="utf-8")      # demo sem data do TTM registrada
    with sync_api.sync_playwright() as pw:
        nav = _browser(pw)
        p = nav.new_page()
        p.add_init_script("try { sessionStorage.setItem('fintai-modo', 'lynch'); } catch (e) {}")
        p.goto(url)
        p.wait_for_timeout(500)
        texto = p.inner_text("#modo-bloco")
        nav.close()
    assert "Atualizado em" not in texto


@pytest.mark.parametrize("oficial,esperado", [(False, "Próximo resultado: 24/03/2027 (previsto)"),
                                              (True, "Próximo resultado: 24/03/2027")])
def test_tile_do_guidance_tem_proximo_resultado_da_biblioteca(tmp_path, oficial, esperado):
    card = {**_mu(), "proximoResultado": {"data": "24/03/2027", "oficial": oficial}}
    tile = _tela_texto_tiles(tmp_path, card, ATUAL)["LPA C/ GUIDANCE (2T FY2027)"]
    assert esperado in tile
    if oficial:
        assert "(previsto)" not in tile


def test_sem_data_gravada_a_linha_nao_aparece(tmp_path):
    card = {**_mu(), "proximoResultado": None}
    tile = _tela_texto_tiles(tmp_path, card)["LPA C/ GUIDANCE (2T FY2027)"]
    assert "Próximo resultado" not in tile and "previsto" not in tile


def test_montar_le_proximo_resultado_so_da_biblioteca_sem_chamada_ao_vivo(tmp_path, monkeypatch):
    """tela.dados.com_proximo_resultado só lê o arquivo gravado: sem entrada, None; nenhuma rede/Yahoo."""
    arq = tmp_path / "pr.json"
    monkeypatch.setattr(pr, "ARQ", arq)
    import utils.fetch_guidance as fg

    def _proibido(*a, **k):
        raise AssertionError("a tela não pode buscar o Yahoo ao vivo")

    monkeypatch.setattr(fg, "proximo_anuncio_eua", _proibido)
    card = {"periodo": "2T FY2027"}
    assert td.com_proximo_resultado(card, "MU")["proximoResultado"] is None
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=arq)
    assert td.com_proximo_resultado(card, "MU")["proximoResultado"] == {"data": "24/03/2027", "oficial": False}
    assert td.com_proximo_resultado({"periodo": ""}, "MU")["proximoResultado"] is None


def test_entrada_gravada_nao_e_sobrescrita_por_nova_estimativa(tmp_path):
    arq = tmp_path / "pr.json"
    assert pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=arq) is True
    assert pr.gravar_estimativa("MU", "2T FY2027", "25/03/2027", FONTE, hoje=HOJE, arq=arq) is False      # nova estimativa: ignorada
    assert pr.ler("MU", "2T FY2027", arq)["data"] == "24/03/2027"
    # robô: com entrada gravada, nem chama o Yahoo
    chamadas = []
    assert pr.registrar_estimativa("MU", "2T FY2027", lambda t: chamadas.append(t) or "01/04/2027", hoje=HOJE, arq=arq) is False
    assert chamadas == []
    # outro trimestre do mesmo ticker é outra entrada
    assert pr.registrar_estimativa("MU", "3T FY2027", lambda t: "23/06/2027", hoje=HOJE, arq=arq) is True


def test_estimada_vira_oficial_mas_oficial_nao_muda(tmp_path):
    arq = tmp_path / "pr.json"
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=arq)
    assert pr.gravar_oficial("MU", "2T FY2027", "25/03/2027", "8-K da empresa", hoje=HOJE, arq=arq) is True
    e = pr.ler("MU", "2T FY2027", arq)
    assert e["data"] == "25/03/2027" and e["oficial"] is True and e["fonte"] == "8-K da empresa"
    assert pr.gravar_estimativa("MU", "2T FY2027", "26/03/2027", FONTE, hoje=HOJE, arq=arq) is False
    assert pr.gravar_oficial("MU", "2T FY2027", "27/03/2027", "outra fonte", hoje=HOJE, arq=arq) is False
    assert pr.gravar_oficial("MU", "2T FY2027", "28/03/2027", "", hoje=HOJE, arq=arq) is False      # sem fonte oficial não grava
    assert pr.ler("MU", "2T FY2027", arq)["data"] == "25/03/2027"


def test_biblioteca_real_tem_a_mu_e_nenhum_campo_ao_vivo_na_tela():
    assert pr.para_tela("MU", "2T FY2027") == {"data": "24/03/2027", "oficial": False}
    import tela.dados as _td
    assert not hasattr(_td, "proximo_anuncio_info") and not hasattr(_td, "_com_proximo_anuncio")
