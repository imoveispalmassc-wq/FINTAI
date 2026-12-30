"""Regressão de layout (04/12/2026: unificação do Selo no topo + remoção da aba "Banco -
Biblioteca"; depois, padronização do alerta bancário - PR #115 tinha criado 2 visuais diferentes
pra BBAS3 e BBDC4): como o projeto não roda JS em teste, isto só confere o CÓDIGO-FONTE de
tela/detalhe.html, tela/detalhe.js, tela/detalhe_fundo.js e tela/detalhe_fundo.html - não substitui
conferir a tela de verdade (Playwright/print), só evita que a mudança seja apagada por engano
depois ou que volte a duplicar selo/barra/card."""
import re
from pathlib import Path

from tela.montagem_js import js_da_tela

DETALHE_HTML = (Path(__file__).parent.parent / "tela" / "detalhe.html").read_text(encoding="utf-8")
DETALHE_JS = js_da_tela("detalhe")   # entrada + fragmentos (tela/montagem_js.py), não só tela/detalhe.js
DETALHE_FUNDO_JS = (Path(__file__).parent.parent / "tela" / "detalhe_fundo.js").read_text(encoding="utf-8")
DETALHE_FUNDO_HTML = (Path(__file__).parent.parent / "tela" / "detalhe_fundo.html").read_text(encoding="utf-8")
DETALHE_CSS = (Path(__file__).parent.parent / "tela" / "detalhe.css").read_text(encoding="utf-8")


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


def test_bloco_alerta_de_banco_le_so_d_alertabancario():
    """05/12/2026, 5ª revisão: o bloco DETALHADO "Alerta - [Nome]" (4 cards grandes) mora só
    embaixo (tela/detalhe_fundo.js); o card RESUMIDO (1 card, bullets curtos) mora no topo
    (tela/detalhe.js, no lugar do selo geral) - nunca o detalhado é copiado pro topo. Os 2 lugares
    leem a MESMA fonte única (d.alertaBancario), nunca d.bancoAlerta/d.seloFundamentos direto."""
    assert "d.bancoAlerta" not in DETALHE_FUNDO_JS
    assert "d.alertaBancario" in DETALHE_FUNDO_JS
    assert "d.alertaBancario" in DETALHE_JS


def test_selo_duplicado_dentro_das_faixas_foi_removido():
    """BBAS3 tinha o selo repetido dentro da zona "Faixa inferior" (classe .selo-fund, diferente do
    .selo-fund-topo) - removido de propósito; só sobra o badge do topo."""
    assert "seloFundamentosHtml" not in DETALHE_JS
    assert 'class="selo-fund ' not in DETALHE_JS


def test_grafico_duplicado_dentro_do_bloco_alerta_foi_removido():
    """O bloco "Alerta - [Nome]" (tela/detalhe_fundo.js) não desenha mais barra nenhuma (.pf-barra) -
    só cards de texto; as barras existem 1x só, em "Por que está em alerta?" (tela/detalhe.js)."""
    assert "pf-barra" not in DETALHE_FUNDO_JS


def test_prova_fundamento_fica_depois_da_faixa_antes_da_tendencia():
    """"Por que está em alerta?" (provaFundamentosHtml) fica no elemento #prova-fundamento, DEPOIS
    de #faixa e ANTES de #tendencia (05/12/2026, correção de ordem - item 4 estava colado no selo,
    antes do gráfico de preço; o usuário pediu pra mover pra depois de "Faixas de preço", item 3)."""
    assert DETALHE_HTML.index('id="faixa"') < DETALHE_HTML.index('id="prova-fundamento"') < DETALHE_HTML.index('id="tendencia"')
    assert '<div id="prova-fundamento-topo">' not in DETALHE_HTML   # posição antiga, não existe mais
    assert "$('prova-fundamento').innerHTML = provaFundamentosHtml();" in DETALHE_JS
    # garante que não ficou nenhuma chamada perdida dentro de renderFaixa (posição antiga)
    assert DETALHE_JS.count("provaFundamentosHtml()") == 1


def test_ordem_fixa_da_pagina_1_a_12():
    """Ordem travada pelo usuário (05/12/2026, 5ª revisão - o topo ganha um card RESUMIDO de banco
    (#selo-fund-topo, nunca o bloco detalhado) e o bloco DETALHADO "Alerta - [Nome]" (Inadimplência
    + fundamentos, 4 cards grandes) continua só embaixo, depois de "Banco"):
    1. selo geral OU card resumido de banco (#selo-fund-topo) + gráfico de preço; 2. decisão/zona/DY;
    3. Faixas de preço; 4. "Por que está em alerta?" (evolução, inclui Inadimplência);
    5. Tendência e força; 6. Mínimo/máximo/ponto médio; 7. bloco de cada modo (Lucro por ação);
    [gráfico nativo de LPA, fora do DOM destes 2 componentes]; 8. Dividendos;
    9. Indicadores; 10. Banco; 11. Alerta - [Nome] (bloco detalhado de banco); [Retorno acumulado,
    3º componente nativo do Streamlit, fora do DOM destes 2 arquivos]."""
    def pos(html, id_):
        m = re.search(rf'id="{id_}"', html)
        assert m is not None, f'id="{id_}" não encontrado'
        return m.start()

    ordem_topo = ["selo-fund-topo", "grafico", "decisao", "faixa", "prova-fundamento", "tendencia", "minmax", "modo-bloco"]
    posicoes_topo = [pos(DETALHE_HTML, i) for i in ordem_topo]
    assert posicoes_topo == sorted(posicoes_topo), f"ordem errada em detalhe.html: {ordem_topo}"

    ordem_fundo = ["fundamentos", "indicadores", "banco", "banco-alerta"]
    posicoes_fundo = [pos(DETALHE_FUNDO_HTML, i) for i in ordem_fundo]
    assert posicoes_fundo == sorted(posicoes_fundo), f"ordem errada em detalhe_fundo.html: {ordem_fundo}"


def test_selo_inad_topo_antigo_nao_volta_so_o_badge_geral_foi_restaurado():
    """3ª revisão (05/12/2026, follow-up - achado do usuário): o badge compacto de Inadimplência
    isolado (#selo-inad-topo, substituído pelo bloco único de banco) continua fora da tela; só o
    badge GERAL de Lucro/ROE/Dividendo (#selo-fund-topo), que vale pra QUALQUER ativo (não só
    banco), foi restaurado. 5ª revisão: banco ganha um card RESUMIDO próprio no MESMO
    #selo-fund-topo (nunca os 2 ao mesmo tempo - banco usa resumoAlertaBancoHtml, os demais ativos
    usam seloFundamentosTopoHtml, decidido em topoAlertaHtml())."""
    assert 'id="selo-fund-topo"' in DETALHE_HTML
    assert 'id="selo-inad-topo"' not in DETALHE_HTML
    assert "seloFundamentosTopoHtml" in DETALHE_JS
    assert "inadimplenciaTopoHtml" not in DETALHE_JS
    assert "selo-inad-topo" not in DETALHE_JS
    # nunca os 2 badges ao mesmo tempo: banco usa o card resumido próprio, resto usa o selo geral
    assert "if (A && A.cards && A.cards.length)" in DETALHE_JS


def test_bloco_detalhado_de_banco_mora_so_embaixo_topo_so_tem_o_resumo():
    """5ª revisão (05/12/2026, decisão travada do usuário: "não copia o bloco detalhado pro
    topo... topo = 1 card resumido só"): o bloco DETALHADO "Alerta - [Nome]" (4 cards grandes,
    <h2> + fontes com link/página) continua só embaixo (tela/detalhe_fundo.js, função
    BancoAlerta); o topo (tela/detalhe.js) só tem o card RESUMIDO (resumoAlertaBancoHtml, sem
    <h2>, 1 bullet curto por motivo) - nunca duplica o bloco detalhado."""
    assert DETALHE_FUNDO_JS.count("<h2>Alerta - ") == 1
    assert DETALHE_FUNDO_JS.count("function BancoAlerta") == 1
    assert "<h2>Alerta - " not in DETALHE_JS
    assert "function BancoAlerta" not in DETALHE_JS
    assert DETALHE_JS.count("resumoAlertaBancoHtml") >= 1
    assert "resumoAlertaBancoHtml" not in DETALHE_FUNDO_JS
    # some do modo Quantitativo (CLAUDE.md 5.4: "some no Quantitativo")
    assert "if (modo === 'simons') return '';" in DETALHE_JS


def test_subtexto_do_card_resumido_usa_a_mesma_cor_do_card_travado_pelo_usuario():
    """Versão travada pelo usuário (05/12/2026, 5ª revisão, confirmada com BRSR6: "está certo
    agora, mantém EXATAMENTE assim, não mexe mais nas cores"). Bug real achado por zoom: a legenda
    "Preço baixo não significa barato." (`.selo-fund-topo .sub`) herdava `color: var(--suave)` do
    `.sub` genérico (cinza-azulado) em vez da cor do próprio card (vermelho-claro/laranja/amarelo,
    igual título e bullets) - `.selo-fund-topo .sub` tem a MESMA especificidade do `.sub` genérico,
    então sem um `color` próprio a ordem no arquivo decidia, não a intenção. Fix: `color: inherit`
    (mesmo padrão já usado no bloco detalhado de baixo, `.card.alerta-vermelho .nota`)."""
    assert "color: var(--suave)" in DETALHE_CSS   # regra genérica de .sub continua existindo
    m = re.search(r"\.selo-fund-topo \.sub\s*\{([^}]*)\}", DETALHE_CSS)
    assert m is not None, '".selo-fund-topo .sub" não encontrado em detalhe.css'
    assert "color: inherit" in m.group(1), '".selo-fund-topo .sub" tem que herdar a cor do card (não ficar cinza-azulado)'


def test_inadimplencia_fora_de_alta_fica_separada_do_alerta():
    """ITUB4, 30/12/2026: a inadimplência estável dividia o quadro com o ROE em queda e parecia um 2º alerta."""
    assert "const foraDoAlerta = m => m.chave === 'inadimplencia' && !m.emAlerta;" in DETALHE_JS
    assert "grupo('Por que está em alerta?', A.motivos.filter(m => !foraDoAlerta(m)), 'pf-alerta')" in DETALHE_JS
    css = (Path(__file__).parent.parent / "tela" / "detalhe.css").read_text(encoding="utf-8")
    assert ".pf-fora .pf-barra { background: var(--ardosia); }" in css
