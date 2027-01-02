"""FINTAI: análise de ações do Brasil e dos EUA.

Rodar:  streamlit run app.py
"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import datetime as dt
import hashlib
import importlib
import json
import logging
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import quote, unquote

import pandas as pd
import streamlit as st
import yfinance as yf
from extra_streamlit_components import CookieManager

import calculos
import components.lpa_chart
import components.preco_chart
import components.retorno_chart
import tela.series
import tela.mercado
import tela.estudo
import tela.estudo_visual
import tela.saude
import tela.quedas_indice
import tela.modos
import tela.alerta_fundamentos
import tela.dados
import tela.montagem_js
import utils.acesso
import utils.avisos
import utils.balanco_cvm
import utils.banco
import utils.base_acoes
import utils.lpa_por_classe
import utils.lucro_do_comunicado
import utils.biblioteca
import utils.contabil_br_leitura
import utils.banco_biblioteca
import utils.benchmarks
import utils.busca_nome
import utils.dados_fixos
import utils.escala_preco
import utils.lucro_anual_cvm
import utils.trimestre_cvm
import utils.falha_passageira
import utils.fechamentos
import utils.fila_github
import utils.fetch_guidance
import utils.formato
import utils.guardados
import utils.guidance_padroes
import utils.isolamento
import utils.juros_br
import utils.juros_eua
import utils.trava_acoes
import utils.lista_asia
import utils.lista_fintai
import utils.numeros_yahoo
import utils.novidades
import utils.agenda
import utils.lynch
import utils.outlook_trimestral_eua
import utils.override
import utils.percentile
import utils.previa
import utils.registro_estudo
import utils.risco_pdf_ri
import utils.sec_eps_trimestre
import utils.segundo_plano
import utils.setores
import utils.preco_setor
import utils.sobre
import utils.seo
import utils.signals
import utils.simons

for _modulo in (utils.isolamento, utils.acesso, utils.avisos, utils.lista_asia, utils.segundo_plano, utils.trava_acoes, utils.guardados, utils.base_acoes, utils.lpa_por_classe, utils.falha_passageira, utils.fila_github, utils.busca_nome, utils.formato, utils.juros_eua, utils.banco, utils.biblioteca, utils.banco_biblioteca, utils.percentile, utils.signals,
                utils.benchmarks, utils.juros_br, utils.lynch, utils.lista_fintai, utils.override,
                utils.simons, utils.sec_eps_trimestre, utils.guidance_padroes, utils.outlook_trimestral_eua,
                utils.contabil_br_leitura, utils.lucro_do_comunicado, utils.fetch_guidance, utils.dados_fixos, utils.fixos_cvm, utils.lucro_anual_cvm, utils.trimestre_cvm, utils.balanco_cvm, components.lpa_chart,
                components.retorno_chart, calculos, utils.fechamentos, utils.registro_estudo, utils.novidades, utils.previa, utils.numeros_yahoo, utils.agenda, utils.setores, utils.preco_setor, utils.sobre, components.preco_chart, utils.escala_preco, tela.series, tela.mercado, tela.quedas_indice, tela.estudo, tela.estudo_visual, tela.saude, tela.modos, tela.alerta_fundamentos,
                tela.dados, tela.montagem_js):
    importlib.reload(_modulo)

from calculos import calcular, normalizar_ticker, retorno_periodo
from tela.dados import montar
from tela.montagem_js import expandir
from utils.benchmarks import retornos_brasil
from utils.busca_nome import codigo_dos_dados

LOGO = Path(__file__).parent / "assets" / "logo.png"
st.set_page_config(page_title="FINTAI", page_icon=str(LOGO), layout="wide")

# ============================================================
# LISTA POR PESSOA - VIA COOKIE
# O cookie fica salvo no navegador/celular da pessoa e sobrevive ao
# fechar o aplicativo. Cada aparelho tem o seu. Quem nunca salvou
# abre vazio. Ninguém vê a lista do outro.
#
# 3 cuidados (era por isso que a lista sumia):
# 1. O CookieManager devolve {} na 1ª execução e o valor real só na
#    2ª. A lista em session_state é carregada do cookie quando ele
#    chega (flag _lista_do_cookie), não só na 1ª execução.
# 2. cookie.set() desenha um componente: chamado dentro do on_click
#    do botão ele nunca chega ao navegador. O botão só marca
#    "_cookie_pendente" e a gravação real acontece no corpo da página
#    (gravar_cookie_pendente()).
# 3. Validade por expires_at (datetime), aceito em todas as versões da
#    biblioteca. Antes ia max_age, que nem toda versão aceita: dava
#    erro, o "except: pass" escondia, e o cookie nunca era gravado.
# ============================================================
COOKIE_LISTA = "fintai_lista"
cookie = CookieManager(key="fintai_cookies")
try:
    _cookies = cookie.get_all() or {}
except Exception:
    _cookies = {}
salva_cookie = _cookies.get(COOKIE_LISTA) or ""

def gravar_cookie_pendente() -> None:
    """Grava/apaga o cookie da lista se o botão "Salvar na lista" marcou algo pendente.
    Chamado no corpo da página E dentro de painel() (o botão fica num st.fragment,
    então o clique só reroda o fragmento, não a página inteira)."""
    if "_cookie_pendente" not in st.session_state:
        return
    valor = st.session_state.pop("_cookie_pendente")
    try:
        if valor:
            cookie.set(COOKIE_LISTA, valor,
                       expires_at=dt.datetime.now() + dt.timedelta(days=365),
                       key=f"set_lista_{time.time_ns()}")
        else:
            cookie.delete(COOKIE_LISTA, key=f"del_lista_{time.time_ns()}")
    except Exception:
        pass

def gravar_passe_pendente() -> None:
    """Passe da entrada (utils/acesso.py) no aparelho, pelo mesmo caminho da lista: marcado na janela, gravado no corpo da página."""
    if "_passe_pendente" not in st.session_state:
        return
    valor, ate = st.session_state.pop("_passe_pendente")
    try:
        cookie.set(utils.acesso.COOKIE, valor, expires_at=dt.datetime.combine(ate, dt.time()) + dt.timedelta(days=60), key=f"set_acesso_{time.time_ns()}")
    except Exception:  # noqa: BLE001, S110 - sem o cookie, a entrada só aparece de novo na próxima visita
        pass

def _guardar_avisos(valor: str) -> None:
    st.session_state["_avisos"] = st.session_state["_avisos_pendente"] = valor


def gravar_avisos_pendentes() -> None:
    """No aparelho, por 1 ano; vazio apaga. Pelo mesmo caminho da lista: gravar logo antes de um rerun perde o cookie.
    Sem ele, os avisos continuam e são desligados pelo próprio e-mail."""
    if "_avisos_pendente" not in st.session_state:
        return
    valor = st.session_state.pop("_avisos_pendente")
    try:
        if valor:
            cookie.set(utils.avisos.COOKIE, valor, expires_at=dt.datetime.now() + dt.timedelta(days=365), key=f"set_avisos_{time.time_ns()}")
        else:
            cookie.delete(utils.avisos.COOKIE, key=f"del_avisos_{time.time_ns()}")
    except Exception:  # noqa: BLE001, S110
        pass


utils.seo.aplicar_meta_og()

def _versao_deploy() -> str:
    try:
        raiz = Path(__file__).parent
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=raiz, capture_output=True,
                             text=True, timeout=3).stdout.strip()
        branch = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=raiz,
                                capture_output=True, text=True, timeout=3).stdout.strip()
        return f"{branch}@{sha}" if sha else "desconhecido"
    except Exception:
        return "desconhecido"

VERSAO_DEPLOY = _versao_deploy()
MAX_TICKERS = 30
LISTA_FINTAI = "LISTA-FINTAI"      # no endereço, no lugar das 30 ações
NOME_FINTAI = "**FINT**:green[**AI**]"      # como na logo: AI em verde (27/12/2026, pedido do usuário)

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap');
.stApp { font-family: 'Inter', system-ui, sans-serif; }
.block-container { padding-top: 2.2rem; max-width: 1150px; }
@media (max-width:640px) { html:not([data-fintai-tela="acao"]) .block-container { padding-left:8px; padding-right:8px; } }
/* Quantitativo sem os gráficos que já estão nas outras abas; quem marca a aba ativa é tela/detalhe_fundo.js */
html[data-fintai-modo="simons"] [class*="st-key-lpa_evolucao_bloco_"],
html[data-fintai-modo="simons"] [class*="st-key-trimestres_bloco_"],
html[data-fintai-modo="simons"] [class*="st-key-setor_bloco_"],
html[data-fintai-modo="simons"] [class*="st-key-precos_bloco_"],
html[data-fintai-modo="simons"] [class*="st-key-retorno_bloco_"],
html[data-fintai-modo="simons"] [class*="st-key-dividendos_bloco_"],
/* lucro só no Crescimento, retorno só no Conservador (26/12/2026, pedido do usuário) */
html[data-fintai-modo="graham"] [class*="st-key-lpa_evolucao_bloco_"],
html[data-fintai-modo="graham"] [class*="st-key-trimestres_bloco_"],
html[data-fintai-modo="graham"] [class*="st-key-setor_bloco_"],
html[data-fintai-modo="graham"] [class*="st-key-precos_bloco_"],
html[data-fintai-modo="lynch"] [class*="st-key-dividendos_bloco_"],
html[data-fintai-modo="lynch"] [class*="st-key-retorno_bloco_"] { display: none; }
/* títulos dos gráficos nativos do mesmo tamanho dos títulos das outras seções (.sec > h2 de tela/detalhe.css) */
/* os gráficos do Crescimento sem folga entre eles, para caberem num print */
.stApp :is([class*="st-key-trimestres_bloco_"], [class*="st-key-precos_bloco_"], [class*="st-key-setor_bloco_"], [class*="st-key-lpa_evolucao_bloco_"], [class*="st-key-dividendos_bloco_"]) { gap: 18px; }
.stApp :is([class*="st-key-trimestres_bloco_"], [class*="st-key-precos_bloco_"], [class*="st-key-setor_bloco_"], [class*="st-key-lpa_evolucao_bloco_"], [class*="st-key-dividendos_bloco_"]) h3 { padding-bottom: 2px !important; }
.stApp :is([class*="st-key-trimestres_bloco_"], [class*="st-key-precos_bloco_"], [class*="st-key-setor_bloco_"], [class*="st-key-lpa_evolucao_bloco_"], [class*="st-key-dividendos_bloco_"]) h3 span[style*="0.875rem"] { font:400 13px Inter, sans-serif; color:#8c99b0; }
.stApp :is([class*="st-key-trimestres_bloco_"], [class*="st-key-precos_bloco_"], [class*="st-key-setor_bloco_"], [class*="st-key-lpa_evolucao_bloco_"], [class*="st-key-dividendos_bloco_"]) [data-testid="stElementContainer"]:has([data-testid="stVegaLiteChart"]) { margin-bottom:-12px; }
.stApp :is([class*="st-key-trimestres_bloco_"], [class*="st-key-precos_bloco_"], [class*="st-key-setor_bloco_"], [class*="st-key-lpa_evolucao_bloco_"], [class*="st-key-dividendos_bloco_"], [class*="st-key-retorno_bloco_"]) h3 { font-family:'Space Grotesk', sans-serif;
  font-size:19px; font-weight:600; line-height:1.25; padding:0 0 8px; }
#MainMenu, footer { visibility: hidden; }
[data-testid='stToolbarActions'], [data-testid='stMainMenu'], [data-testid='stAppDeployButton'] { display:none !important; }
/* entrada do Beta: surge depois de um instante, para não piscar para quem já entrou */
.st-key-entrada { animation: entrada .3s .9s both; } @keyframes entrada { from { opacity:0; } to { opacity:1; } }
.st-key-entrada h4 { text-align:center; padding:0; } .st-key-entrada h4 + p, .st-key-entrada [data-testid="stForm"] > div > [data-testid="stElementContainer"]:nth-child(2) p { text-align:center; }
.st-key-entrada [data-testid="stHeaderActionElements"] { display:none; }
.st-key-marca { gap:.7rem; margin-bottom:-1.1rem; } .marca { color:#8c99b0; font:400 .95rem "Source Sans", sans-serif; position:relative; top:-4px; }
.st-key-inicio button { width:2.8rem; height:2.8rem; min-height:0; padding:0; border:0; border-radius:22%; background:none center/cover no-repeat; } .st-key-inicio button:active { opacity:.6; } .st-key-marca:has(.st-key-inicio_escrito) { position:relative; min-height:3.6rem; margin-bottom:-.4rem; } .st-key-marca:has(.st-key-inicio_escrito) .st-key-inicio { position:absolute; left:calc(50% - 1.8rem); top:0; width:3.6rem; } .st-key-marca:has(.st-key-inicio_escrito) .st-key-inicio button { width:3.6rem; height:3.6rem; }      /* aberto: voltar à esquerda, logo maior no centro */
[data-testid="stMain"]:has(.st-key-entrada) .st-key-inicio_escrito { visibility:hidden; } [data-testid="stMain"]:has(.st-key-entrada) .st-key-inicio { pointer-events:none; }      /* no cadastro não há para onde voltar: o toque apagava a ação do link */
.st-key-inicio button * { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }      /* o nome fica só para o leitor de tela */
.rodape { color:#8c99b0; font-size:.76rem; margin-top:1.5rem; text-align:center; }
/* abas Comparativo/Estudo: quem troca é a barra de baixo (tela/detalhe.js); só aparecem aqui quando não há barra na tela */
html[data-fintai-barra] .st-key-abas_lista [role="tablist"] { display:none; }
/* duas telas (26/12/2026, pedido do usuário): a da lista mostra só a tabela, a da ação só a ação. Quem escolhe: a barra, o toque no ticker e o
   que foi digitado. Os painéis ficam sem altura, e não com display:none, porque a barra de baixo mora dentro deles. Sem barra, nada some.
   flex:none: sem ele o Streamlit estica o bloco de volta e sobra um vazio embaixo da tabela (27/12/2026). */
html[data-fintai-barra][data-fintai-tela="acao"] .st-key-lista_bloco { display:none; }
html[data-fintai-barra][data-fintai-tela="acao"] :is(.st-key-novidades, .st-key-agenda, .st-key-avisos) { display:none; }
/* na tela da ação, o bloco da lista e este ficam vazios entre os botões e o nome da ação: as folgas dos dois viravam um vão (29/12/2026) */
html[data-fintai-barra][data-fintai-tela="acao"] .st-key-manter_aba { margin-top:-32px; }
/* na tela da lista, o topo enxuto dá lugar a mais ações: o exemplo dentro do campo já diz o que digitar (29/12/2026) */
html[data-fintai-barra][data-fintai-tela="lista"] .st-key-tickers [data-testid="stWidgetLabel"] { display:none; }
html[data-fintai-barra][data-fintai-tela="lista"] .st-key-lista_bloco { margin-top:-16px; }
html[data-fintai-tela="lista"] .st-key-acoes_bloco { flex:none; height:0; overflow:hidden; visibility:hidden; }
html:not([data-fintai-barra]) .st-key-abas_lista [role="tablist"] { display:flex; gap:10px; width:100%; border:0; box-shadow:none; }
.st-key-abas_lista [role="tablist"]::before, .st-key-abas_lista [role="tablist"]::after,
.st-key-abas_lista [role="tab"]::before, .st-key-abas_lista [role="tab"]::after,
.st-key-abas_lista [role="tab"] > :empty, .st-key-abas_lista .react-aria-SelectionIndicator { display:none; }
.st-key-abas_lista [role="tab"] { flex:1; justify-content:center; height:auto; padding:11px 10px; border-radius:9px; cursor:pointer;
  color:#8c99b0; background:#161e2e; border:1px solid #263147; }
.st-key-abas_lista [role="tab"] p { font-size:.8rem; font-weight:600; letter-spacing:.04em; text-transform:uppercase; }
.st-key-abas_lista [role="tab"][aria-selected="true"] { color:#10151f; background:#e3e7ee; border-color:#e3e7ee; }
.st-key-abas_lista [role="tab"][aria-selected="true"] p { font-weight:700; }
/* barrinha do Streamlit (buscar, baixar, tela cheia...) cobria o botão Estudo ao tocar na tabela: fora, a pedido do usuário */
/* Tocar numa célula já selecionada abria uma caixa com o valor bruto ("1" no Ticker), que ficava na frente e engolia o toque (30/12/2026) */
#portal [id^="gdg-overlay"] { display:none !important; }
.st-key-abas_lista [data-testid^="stElementToolbar"], [class*="st-key-precos_bloco_"] [data-testid^="stElementToolbar"], .st-key-lista_espera [data-testid^="stElementToolbar"] { display:none !important; }
/* os 3 botões da lista cabem numa linha no celular; "Desfazer" é da tabela: só aparece com ela fora da sequência salva (tela/abrir_aba.js) e some no Estudo e na tela da ação */
.st-key-botoes_lista, .st-key-escolher_lista { gap:8px; }
.st-key-escolher_lista { flex-wrap:nowrap !important; } .st-key-escolher_lista > * { flex:1 1 auto !important; min-width:0 !important; }
.st-key-escolher_lista button p { white-space:nowrap; }
.st-key-escolher_lista button[kind=primary] { background:#e6ebf5; border-color:#e6ebf5; color:#0e131d; }
.st-key-escolher_lista button[kind=primary] p span { color:#0b7a4b !important; }      /* o AI da marca: verde mais escuro no botão claro */
.st-key-botoes_lista button { padding-left:8px; padding-right:8px; } .st-key-escolher_lista button { padding-left:4px; padding-right:4px; }
@media (max-width:480px) { .st-key-escolher_lista button p { font-size:14px; } }
@media (max-width:400px) { .st-key-escolher_lista { gap:5px; } .st-key-escolher_lista button { padding-left:2px; padding-right:2px; } .st-key-escolher_lista button p { font-size:13px; } }
html:not([data-fintai-ordenada]) .st-key-minha_ordem, html[data-fintai-tela="acao"] .st-key-minha_ordem, .stApp:has(.st-key-abas_lista [role="tab"]:last-of-type[aria-selected="true"]) .st-key-minha_ordem { display:none; }
/* menu da coluna do Comparativo: só o nome e as 2 ordenações (o resto do menu do Streamlit fica escondido) */
[data-testid="stDataFrameColumnMenu"] [role="menu"] > :nth-child(n+4) { display:none; }
</style>
"""

_PASTA = Path(__file__).parent / "tela"
_CSS_DETALHE = (_PASTA / "detalhe.css").read_text(encoding="utf-8")

def _js_com_marca_de_build(caminho: Path) -> str:
    # expandir(): troca cada `//@incluir` pelo fragmento (tela/montagem_js.py) - mesmo texto de antes da quebra
    return f"window.FINTAI_BUILD = {VERSAO_DEPLOY!r};\n" + expandir(caminho.read_text(encoding="utf-8"))

tela_detalhe = st.components.v2.component(
    "fintai_detalhe",
    html=(_PASTA / "detalhe.html").read_text(encoding="utf-8"),
    css=_CSS_DETALHE,
    js=_js_com_marca_de_build(_PASTA / "detalhe.js"),
)
tela_detalhe_fundo = st.components.v2.component(
    "fintai_detalhe_fundo",
    html=(_PASTA / "detalhe_fundo.html").read_text(encoding="utf-8"),
    css=_CSS_DETALHE,
    js=_js_com_marca_de_build(_PASTA / "detalhe_fundo.js"),
)

tela_cotacao = st.components.v2.component("fintai_cotacao", html="<i hidden></i>",
                                         js=(_PASTA / "cotacao.js").read_text(encoding="utf-8"))
manter_aba = st.components.v2.component("fintai_manter_aba", html="<i hidden></i>",
                                        js=(_PASTA / "manter_aba.js").read_text(encoding="utf-8"))
abrir_aba = st.components.v2.component("fintai_abrir_aba", html="<i hidden></i>",
                                       js=(_PASTA / "abrir_aba.js").read_text(encoding="utf-8"))
menu_portugues = st.components.v2.component("fintai_menu_portugues", html="<i hidden></i>",
                                            js=(_PASTA / "menu_portugues.js").read_text(encoding="utf-8"))
ordenar_lista = st.components.v2.component("fintai_ordenar_lista", html="<div class='ordem'></div>",
                                           css=(_PASTA / "ordenar_lista.css").read_text(encoding="utf-8"),
                                           js=(_PASTA / "ordenar_lista.js").read_text(encoding="utf-8"))
faixa_mercado = st.components.v2.component("fintai_mercado", html="<div class='mercado'></div>",
                                           css=(_PASTA / "mercado.css").read_text(encoding="utf-8"),
                                           js=(_PASTA / "mercado.js").read_text(encoding="utf-8"))
arrastar_fila = st.components.v2.component("fintai_arrastar_fila", html="<i hidden></i>",
                                           js=(_PASTA / "arrastar_fila.js").read_text(encoding="utf-8"))

compartilhar = st.components.v2.component(
    "fintai_compartilhar",
    html="<div class='compartilhar'><button type='button'><svg viewBox='0 0 24 24' aria-hidden='true'><path d='M12 15V3M8 7l4-4 4 4M5 12v7a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-7'/>"
         "</svg>Compartilhar o FINTAI</button><small role='status'></small></div>",
    css=(_PASTA / "compartilhar.css").read_text(encoding="utf-8"), js=(_PASTA / "compartilhar.js").read_text(encoding="utf-8"))

rolar = st.components.v2.component(
    "fintai_rolar", html="<button type='button' class='rolar' hidden><svg viewBox='0 0 24 24' aria-hidden='true'><path d='M12 5v14M6 13l6 6 6-6'/></svg><span>Ver mais</span></button>",
    css=(_PASTA / "rolar.css").read_text(encoding="utf-8"), js=(_PASTA / "rolar.js").read_text(encoding="utf-8"))

def _hoje_brasilia() -> dt.date:
    return dt.datetime.now(utils.fetch_guidance.BRASILIA).date()


def _liberar(ate: dt.date, chave: str, guardar: bool = True) -> None:
    st.session_state["_acesso"] = {"plano": "beta", "ate": ate, "vencido": False}
    if guardar:
        st.session_state["_passe_pendente"] = (utils.acesso.passe("beta", ate, chave), ate)
    st.rerun()


def _cadastro_beta(chave: str, venceu: dt.date | None) -> None:
    with st.form("cadastro_beta"):
        st.markdown(f"#### {NOME_FINTAI} Beta")
        st.markdown(f"Seus 30 dias terminaram em {venceu:%d/%m/%Y}" if venceu else "30 dias grátis, com tudo liberado")
        nome = st.text_input("Nome", autocomplete="name", max_chars=80)
        email = st.text_input("E-mail", autocomplete="email", max_chars=120)
        st.markdown("**Avisos por e-mail** quando sair documento das suas ações. Você cancela quando quiser, com um toque.")
        aceite = st.checkbox("Aceito que o FINTAI guarde meu nome, e-mail e lista para liberar o acesso e enviar os avisos.")
        enviou = st.form_submit_button("Entrar" if venceu else "Começar os 30 dias", type="primary", width="stretch")
    if not enviou:
        return
    if falta := utils.acesso.conferir_cadastro(nome, email, aceite):
        st.error(falta)
        return
    hoje = _hoje_brasilia()
    with st.spinner("Liberando..."):
        r = utils.acesso.cadastrar(chave, nome, email, hoje)
    if r["estado"] == "vencido":
        st.error(f"Os 30 dias deste e-mail terminaram em {r['ate']:%d/%m/%Y}. Para continuar, fale com @fint_ai no Instagram.")
    elif r["estado"] == "fora":      # a pessoa não fica do lado de fora por causa do n8n: entra só nesta visita
        _liberar(hoje, chave, guardar=False)
    else:
        if r["novo"] and not salva_cookie and "w" in st.query_params:
            del st.query_params["w"]      # link copiado da barra do navegador traz a lista de quem enviou: quem é novo começa com a sua vazia
        with st.spinner("Liberando..."):      # avisos já nascem ligados (01/01/2027, pedido do usuário); a lista vai quando a pessoa abrir a dela
            codigo = utils.avisos.ligar(utils.avisos.endereco(st.secrets), email, [], st.context.url.split("?")[0], cadastro=True)
        if codigo:
            _guardar_avisos(utils.avisos.cartao(codigo, []))
        _liberar(r["ate"], chave)


def entrada_do_app() -> None:
    """Cadastro do Beta antes de qualquer tela (29/12/2026, pedido do usuário), uma vez por aparelho. Sem o Secret, não existe.
    A tela surge com um pequeno atraso (CSS): quem já entrou não a vê piscar enquanto o cookie chega."""
    chave = utils.acesso.endereco(st.secrets)
    if not chave:
        return
    hoje = _hoje_brasilia()
    acesso = st.session_state.get("_acesso")
    if not acesso:
        guardado = _cookies.get(utils.acesso.COOKIE) or unquote(st.context.cookies.get(utils.acesso.COOKIE) or "")
        acesso = utils.acesso.ler_passe(guardado, chave, hoje)
    if acesso and hoje <= acesso["ate"]:
        st.session_state["_acesso"] = acesso
        with st.container():
            gravar_passe_pendente()
            gravar_avisos_pendentes()
        return
    with st.container(key="entrada"):
        _cadastro_beta(chave, acesso["ate"] if acesso else None)      # prazo esticado na tabela: o mesmo e-mail entra de novo
        st.caption("Para apagar os seus dados, fale com @fint_ai no Instagram.")
        st.caption("Ferramenta de estudo, não é recomendação de investimento.")
    st.stop()


def curto(ticker: str) -> str:
    return ticker[:-3] if ticker.endswith(".SA") else ticker

def _linha(df, nomes):
    if df is None or getattr(df, "empty", True):
        return None
    for n in nomes:
        if n in df.index:
            s = df.loc[n].dropna()
            if len(s):
                s.index = pd.to_datetime(s.index)
                return s.sort_index().astype(float)
    return None

@st.cache_data(ttl=3600, show_spinner=False)
def _fechamentos_salvos(ticker: str) -> dict | None:
    return utils.fechamentos.ler_salvo(ticker)      # falha de rede levanta exceção: não fica guardada no cache

def fechamentos_salvos(ticker: str) -> dict | None:
    try:
        return _fechamentos_salvos(ticker)
    except Exception:
        return None

@st.cache_data(ttl=3600, show_spinner=False)
def _numeros_salvos(ticker: str) -> dict | None:
    return utils.numeros_yahoo.ler_salvo(ticker)

def numeros_salvos(ticker: str) -> dict | None:
    try:
        return _numeros_salvos(ticker)
    except Exception:
        return None

@st.cache_data(ttl=30, show_spinner=False)
def cotacao_fora_do_pregao(ticker: str) -> dict:
    """Pré, after e madrugada (20h às 4h de Nova York) numa consulta leve só deles. A ficha (`tk.info`) não traz a madrugada,
    e o after ficava parado nas 21:59 de Brasília (print do usuário, 23/12/2026, MU). Guardada por 30 s, menos que os 60 s do
    painel: assim cada volta dele busca de novo. Erro do Yahoo sobe (não fica guardado)."""
    tk = yf.Ticker(ticker)
    try:
        r = tk._data.get("https://query1.finance.yahoo.com/v7/finance/quote",
                         params={"symbols": ticker, "formatted": "false", "overnightPrice": "true"}, timeout=8)
        q = r.json()["quoteResponse"]["result"][0]
    except Exception:      # recusada ("Invalid Crumb"): o gráfico com pré e after não tem a madrugada, mas responde
        barras = tk.history(period="1d", interval="5m", prepost=True, auto_adjust=False)
        q = calculos.fora_do_pregao_do_grafico(barras, tk.history_metadata)
    return {k: v for k, v in q.items() if k.startswith(("preMarket", "postMarket", "overnightMarket", "exchangeTimezoneName"))}

def com_fora_do_pregao(ticker: str, dados: dict) -> dict:
    """Troca só o `after` pelo de agora (só EUA). Consulta falhou: fica o que veio no pacote."""
    if ticker.endswith(".SA"):
        return dados
    try:
        agora = cotacao_fora_do_pregao(ticker)
        return {**dados, "after": tela.dados.fora_do_pregao(agora, dados["preco"], dt.datetime.strptime(dados["data"], "%d/%m/%Y").date())}
    except Exception:
        return dados

@st.cache_resource
def _fila_de_consultas() -> cf.ThreadPoolExecutor:
    """Uma fila só para o app inteiro: no máximo 8 consultas à rede ao mesmo tempo, porque o Yahoo bloqueia por excesso."""
    return cf.ThreadPoolExecutor(max_workers=8, thread_name_prefix="consulta")

def em_paralelo(funcao, *args) -> cf.Future:
    """Consulta que não depende das outras. Função que roda aqui NUNCA chama `em_paralelo`: esperaria por uma vaga que ela ocupa."""
    return _fila_de_consultas().submit(funcao, *args)

@st.cache_data(ttl=300, show_spinner=False)
def _dados_lentos(ticker: str) -> dict:
    """Balanços, estimativas e gráficos de 1S/1M: 5 minutos. Separados do preço para ele se renovar a cada volta do painel
    sem dobrar as consultas ao Yahoo, que bloqueia por excesso. Consulta que falhou não fica guardada."""
    falhou = []
    def tentar(funcao):
        try:
            return funcao()
        except (KeyError, TypeError, AttributeError):     # respondeu, mas não tem o dado
            return None
        except Exception:
            falhou.append(1)
            return None
    # um yf.Ticker por grupo: o que é do mesmo grupo aproveita a mesma resposta, e nenhum é usado por duas consultas ao mesmo tempo
    def datas(tk):
        return {"lpa_tri": tentar(lambda: tk.get_earnings_dates(limit=28)["Reported EPS"].dropna())}
    def trimestres(tk):
        return {"lucro_tri": tentar(lambda: _linha(tk.quarterly_income_stmt, ["Net Income", "Net Income Common Stockholders"])),
                "receita_tri": tentar(lambda: _linha(tk.quarterly_income_stmt, ["Total Revenue", "Operating Revenue"])),
                "divida": tentar(lambda: tela.saude.divida_dos_balancos(tk.quarterly_balance_sheet, tk.quarterly_income_stmt, aplicacoes=not ticker.endswith(".SA")))}
    def anos(tk):
        return {"lpa_anual": tentar(lambda: _linha(tk.income_stmt, ["Basic EPS", "Diluted EPS"])),
                "receita_anual": tentar(lambda: _linha(tk.income_stmt, ["Total Revenue", "Operating Revenue"]))}
    def estimativas(tk):
        return {"est_lucro": tentar(lambda: tk.earnings_estimate), "est_receita": tentar(lambda: tk.revenue_estimate),
                "est_cresc": tentar(lambda: tk.growth_estimates)}
    def grafico(tk, periodo, intervalo):
        return tentar(lambda: tk.history(period=periodo, interval=intervalo, auto_adjust=False))
    grupos = [em_paralelo(g, yf.Ticker(ticker)) for g in (datas, trimestres, anos, estimativas)]
    graficos = {chave: em_paralelo(grafico, yf.Ticker(ticker), periodo, intervalo)
                for chave, periodo, intervalo in (("1s", "5d", "30m"), ("1m", "1mo", "60m"))}
    d = {k: v for g in grupos for k, v in g.result().items()}
    d["intraday"] = {chave: g.result() for chave, g in graficos.items()}
    # o yfinance engole alguns erros e devolve vazio: sem nenhum balanço ou gráfico, também não guarda
    vazio = all(d[k] is None for k in ("lucro_tri", "receita_tri", "receita_anual")) or any(
        h is None or h.empty for h in d["intraday"].values())
    if falhou or vazio:
        raise utils.falha_passageira.FalhaPassageira(d)
    return d

def dados_lentos(ticker: str) -> dict:
    return utils.falha_passageira.com_pausa(("lentos", ticker), lambda: _dados_lentos(ticker), _falhas_recentes(), pausa=60)

# 30 s: menos que os 60 s do painel. Com 60, a volta seguinte ainda achava o preço guardado e ele só mudava a cada 2 minutos.
@st.cache_data(ttl=30, show_spinner=False)
def baixar(ticker: str) -> dict:
    tk = yf.Ticker(ticker)
    try:
        hist = tk.history(period="max", interval="1d", auto_adjust=False)
    except Exception:
        hist = None
    salvo = fechamentos_salvos(ticker) if utils.fechamentos.precisa_da_biblioteca(hist) else None
    sem_yahoo = hist is None or hist.empty
    if sem_yahoo:
        hist = utils.fechamentos.para_df(salvo)
        if hist.empty:
            raise ValueError(f"Não encontrei dados para {ticker}. Confira o código.")
    d = {"hist": hist, "so_biblioteca": sem_yahoo, "info": {}, "lpa_tri": None, "lucro_tri": None, "lpa_anual": None, "intraday": {},
         "receita_anual": None, "receita_tri": None, "est_lucro": None, "est_receita": None, "est_cresc": None}
    def tentar(funcao):
        try:
            return funcao()
        except Exception:
            return None
    ficha = em_paralelo(tentar, lambda: dict(yf.Ticker(ticker).info or {}))
    hoje = em_paralelo(tentar, lambda: tk.history(period="1d", interval="5m", auto_adjust=False))
    lentos = dados_lentos(ticker)
    d["info"], d["intraday"]["hoje"] = ficha.result() or {}, hoje.result()
    d["intraday"].update(lentos["intraday"])
    d.update({k: v for k, v in lentos.items() if k != "intraday"})
    if not d["info"].get("industry"):  # ficha vazia ou pela metade (JPM sem setor deixava de ser banco): nome, bolsa, moeda e setor salvos
        salvo = salvo or fechamentos_salvos(ticker)
        d["info"] = {**((salvo or {}).get("cadastro") or {}), **{k: v for k, v in d["info"].items() if v is not None}}
    # ficha recusada pelo Yahoo ("Invalid Crumb"): o gráfico traz o mesmo preço oficial do fechamento, sem essa exigência
    d["info"] = {**calculos.cotacao_do_grafico(tentar(lambda: tk.history_metadata)), **d["info"]}
    if not sem_yahoo:
        hist = calculos.completar_ultimo_pregao(hist, d["info"], d["intraday"].get("hoje"))
        d["hist"] = utils.fechamentos.completar(hist, utils.fechamentos.para_df(salvo), d["intraday"].get("hoje"),
                                                d["intraday"].get("1s"), d["info"].get("regularMarketPreviousClose"))
    d["hist"] = calculos.cortar_outra_escala(utils.escala_preco.corrigir(d["hist"], ticker))
    if utils.numeros_yahoo.grupos_vazios(d):        # o Yahoo não mandou lucro, ações, dívida ou estimativas: último valor salvo, com a data
        splits = d["hist"].get("Stock Splits", pd.Series(dtype=float))
        d = utils.numeros_yahoo.completar(d, numeros_salvos(ticker), dt.date.today(), splits.index[splits > 0][-1].date() if (splits > 0).any() else None)
    return d

def fechar_dia_da_asia(simbolo: str, h: pd.DataFrame, tk) -> pd.DataFrame:
    """Nos índices da Ásia a barra do dia fica vazia por horas depois do fechamento: completa com o preço oficial do Yahoo, como na ação.
    Com a bolsa aberta não mexe."""
    if simbolo not in {s for s, _ in utils.lista_asia.DA_BOLSA.values()} or h.index.tz is None:
        return h
    try:
        cinco = tk.history(period="1d", interval="5m", auto_adjust=False)
        if not utils.fechamentos.dia_fechado(cinco.index[-1].date(), str(h.index.tz), dt.datetime.now(dt.timezone.utc)):
            return h
        return calculos.completar_ultimo_pregao(h, calculos.cotacao_do_grafico(tk.history_metadata), cinco)
    except Exception:
        return h

@st.cache_data(ttl=900, show_spinner=False)
def baixar_indice(simbolos: tuple[str, ...]):
    for s in simbolos:
        try:
            h = yf.Ticker(s).history(period="10y", interval="1d", auto_adjust=False)
            if h is not None and not h.empty:
                c = fechar_dia_da_asia(s, h, yf.Ticker(s))["Close"].dropna()
                if c.index.tz is not None:
                    c.index = c.index.tz_localize(None)
                return c, s
        except Exception:
            continue
    for s in simbolos:                # Yahoo fora: fechamentos salvos do índice
        df = utils.fechamentos.para_df(fechamentos_salvos(s))
        if not df.empty:
            return df["Close"].tz_localize(None), s
    return None, None

@st.cache_data(ttl=900, show_spinner=False)
def _indice_diario(simbolo: str) -> pd.DataFrame:
    h = yf.Ticker(simbolo).history(period="max", interval="1d", auto_adjust=False)
    if h is None or h.empty:
        raise ValueError(f"sem histórico de {simbolo}")      # vazio não fica guardado
    if simbolo in utils.fechamentos.INDICES and utils.fechamentos.precisa_da_biblioteca(h):           # pregão que o Yahoo não mandou: mesma reposição da ação
        tk, semana, anterior = yf.Ticker(simbolo), None, None
        try:
            semana = tk.history(period="5d", interval="30m", auto_adjust=False)
            anterior = (tk.history_metadata or {}).get("previousClose")
        except Exception:
            pass
        h = utils.fechamentos.completar(h, utils.fechamentos.para_df(fechamentos_salvos(simbolo)), None, semana, anterior)
    return fechar_dia_da_asia(simbolo, h, yf.Ticker(simbolo))[["Close"]]

@st.cache_data(ttl=300, show_spinner=False)
def _indice_intraday(simbolo: str, periodo: str, intervalo: str) -> pd.DataFrame:
    return yf.Ticker(simbolo).history(period=periodo, interval=intervalo, auto_adjust=False)[["Close"]]

@st.cache_data(ttl=30, show_spinner=False)
def _indice_hoje(simbolo: str) -> pd.DataFrame:
    return yf.Ticker(simbolo).history(period="1d", interval="5m", auto_adjust=False)[["Close"]]

@st.cache_data(ttl=60, show_spinner=False)
def _brent_na_semana(intervalo: str) -> pd.DataFrame:
    """Pedido pela data: no feriado de 01/01/2027, por período ("1d", "5d"), o Yahoo devolveu vazio para os contratos futuros."""
    desde = (pd.Timestamp.now("America/New_York") - pd.Timedelta(days=7)).normalize()
    return yf.Ticker(tela.mercado.BRENT).history(start=desde, interval=intervalo, auto_adjust=False)[["Close"]]

def com_indice_no_grafico(ticker: str, d: dict, dados: dict) -> dict:
    """Linha do índice da bolsa do ticker no gráfico do Quantitativo (pedido do usuário, 23/12/2026). O mesmo índice serve
    a todos os tickers daquela bolsa, então são poucas consultas a mais. Sem o índice, a linha some; o resto segue igual."""
    indice = tela.series.indice_da_bolsa(ticker, d["info"])
    if not indice:
        return dados
    def tentar(funcao, *args):
        try:
            return funcao(*args)
        except Exception:
            return None
    simbolo, nome = indice
    pedidos = {"hoje": em_paralelo(tentar, _indice_hoje, simbolo), "1s": em_paralelo(tentar, _indice_intraday, simbolo, "5d", "30m"),
               "1m": em_paralelo(tentar, _indice_intraday, simbolo, "1mo", "60m")}
    diario = tentar(_indice_diario, simbolo)
    intraday = {chave: p.result() for chave, p in pedidos.items()}
    fuso, agora = str(d["hist"].index.tz or "America/New_York"), dt.datetime.now(dt.timezone.utc)
    def fechado(dia):
        return utils.fechamentos.dia_fechado(dia, fuso, agora)
    dados = {**dados, "indiceCotacao": tentar(tela.series.cotacao_do_indice, nome, diario, intraday["hoje"], fechado)}
    try:
        series = tela.series.indice_nas_series(dados["series"], d["hist"], diario, intraday, fechado, simbolo == "^BVSP")
    except Exception:
        return dados
    blocos = tentar(tela.quedas_indice.blocos_do_indice, d["hist"], diario, fechado, simbolo == "^BVSP") or {}
    agora_ = tentar(tela.quedas_indice.minimas_agora, d["hist"], diario, intraday["hoje"], fechado, simbolo == "^BVSP")
    return {**dados, "minimasAgora": agora_, "series": series, "indiceGrafico": nome, "contraIndice": blocos.get("contra"), "diasDoIndice": blocos.get("indice"),
            "quedaDoTopo": blocos.get("topo"), "minimas": blocos.get("minimas"), "maximas": blocos.get("maximas")}

@st.cache_data(ttl=30, max_entries=200, show_spinner=False)
def _cotacoes_da_lista(tickers: tuple[str, ...]) -> dict[str, dict]:
    """Preço de agora, pré e after de todas numa consulta só ao Yahoo, a mesma para quem estiver com a mesma lista aberta. Erro sobe (não fica guardado)."""
    r = yf.Ticker(tickers[0])._data.get("https://query1.finance.yahoo.com/v7/finance/quote",
                                        params={"symbols": ",".join(tickers), "formatted": "false", "overnightPrice": "true"}, timeout=8)
    return {q["symbol"]: q for q in r.json()["quoteResponse"]["result"]}

def _cotacao_lida(q: dict) -> dict:
    preco, quando = q.get("regularMarketPrice"), q.get("regularMarketTime")
    if not preco or not quando:
        return {"preco": None, "data": None, "erro": True}
    hora = pd.Timestamp(quando, unit="s", tz="UTC")
    return {"preco": float(preco), "data": hora.tz_convert(q.get("exchangeTimezoneName") or "America/New_York").date(), "hora": hora, "erro": False, "bruta": q}

def _do_mercado(tickers: list[str]) -> list[tuple[str, str]]:
    """Índices do país das ações da lista (nos EUA, também o VIX), o Brent (01/01/2027) e o dólar (29/12/2026, pedidos do usuário): vão na mesma consulta dos preços."""
    if not tickers:
        return []
    if utils.lista_asia.so_asia(tickers):
        return [(s, nome) for s, nome, _ in utils.lista_asia.INDICES]
    br = [t.endswith(".SA") for t in tickers if t not in utils.lista_asia.ACOES]
    return ([("^BVSP", "Ibovespa")] if any(br) else []) + ([("^GSPC", "S&P 500"), ("^IXIC", "Nasdaq"), ("^VIX", "VIX")] if not all(br) else []) + [(tela.mercado.BRENT, "Brent"), (tela.mercado.DOLAR, "Dólar")]

@st.cache_data(ttl=3600, show_spinner=False)
def _futuro_no_fechamento(simbolo: str, fechou: pd.Timestamp) -> float:
    base = tela.mercado.futuro_no_fechamento(yf.Ticker(simbolo).history(period="5d", interval="5m", auto_adjust=False), fechou)
    if base is None:
        raise ValueError(f"sem {simbolo} no fechamento")      # vazio não fica guardado
    return base

def _futuro(simbolo: str, cotacoes: dict) -> dict | None:
    """Com a bolsa dos EUA fechada, quanto o futuro do índice andou desde o fechamento (29/12/2026, pedido do usuário: "como um after")."""
    if simbolo not in tela.mercado.FUTUROS:
        return None
    contrato, nome = tela.mercado.FUTUROS[simbolo]
    indice, futuro = cotacoes.get(simbolo) or {}, cotacoes.get(contrato) or {}
    fechou = tela.mercado.fechou_as(indice.get("bruta"), indice.get("hora"))
    if fechou is None or futuro.get("preco") is None or futuro.get("hora") is None or futuro["hora"] < fechou:
        return None
    try:
        base = _futuro_no_fechamento(contrato, fechou)
    except Exception:
        return None
    return {"nome": nome, "preco": futuro["preco"], "dia": (futuro["preco"] / base - 1) * 100, "hora": f"{futuro['hora'].tz_convert('America/Sao_Paulo'):%d/%m, %H:%M}"}

def _faixa_do_mercado(tickers: list[str], cotacoes: dict) -> list[dict]:
    """Uma célula por índice, e o Brent e o dólar no fim: valor e variação sobre o fechamento anterior. Sem cotação, a célula não aparece."""
    celulas = []
    for simbolo, nome in _do_mercado(tickers):
        c = cotacoes.get(simbolo) or {}
        preco, antes = c.get("preco"), tela.mercado.fechamento_anterior(c.get("bruta"))
        if preco is not None:
            dolar, casas = simbolo == tela.mercado.DOLAR, 2 if simbolo in tela.mercado.SEM_HORA_CERTA else 0
            celulas.append({"simbolo": simbolo, "nome": nome, "bolsa": tela.mercado.bolinha(tela.mercado.bolsa(c, pd.Timestamp.now("UTC"), simbolo in tela.mercado.SEM_HORA_CERTA)), "titulo": utils.lista_asia.TITULOS.get(simbolo) or tela.mercado.TITULOS.get(simbolo), "nota": tela.mercado.NOTAS.get(simbolo), "preco": preco, "moeda": tela.mercado.MOEDA.get(simbolo, ""), "casas": casas, "casasNaTela": 4 if dolar else casas, "medo": simbolo == "^VIX", "anterior": antes,
                            "dia": (preco / antes - 1) * 100 if antes else None,
                            "futuro": _futuro(simbolo, cotacoes),
                            "hora": f"{c['hora'].tz_convert('America/Sao_Paulo'):%d/%m, %H:%M}" if c.get("hora") is not None else None})
    return celulas

def _series_do_mercado(celula: dict) -> dict:
    """Gráfico do índice, do Brent ou do dólar que está aberto (tela/mercado.py), com as mesmas leituras guardadas do índice do Quantitativo."""
    def tentar(funcao, *args):
        try:
            return funcao(*args)
        except Exception:
            return None
    simbolo = celula["simbolo"]
    brent = simbolo == tela.mercado.BRENT
    pedidos = {"hoje": em_paralelo(tentar, _brent_na_semana, "5m") if brent else em_paralelo(tentar, _indice_hoje, simbolo),
               "1s": em_paralelo(tentar, _brent_na_semana, "30m") if brent else em_paralelo(tentar, _indice_intraday, simbolo, "5d", "30m"),
               "1m": em_paralelo(tentar, _indice_intraday, simbolo, "1mo", "60m")}
    diario, horas = tentar(_indice_diario, simbolo), {k: p.result() for k, p in pedidos.items()}
    if simbolo == "^VIX":          # o Yahoo data o VIX em Chicago; os outros índices dos EUA, em Nova York
        horas = {k: h.tz_convert("America/New_York") if h is not None and len(h) else h for k, h in horas.items()}
    return tela.mercado.series(diario, horas, celula["preco"], celula["anterior"],
                               "America/Sao_Paulo" if simbolo in tela.mercado.MOEDA else None, dia_todo=brent)

def mostrar_mercado(celulas: list[dict]):
    """Tocar abre a tela do gráfico; as séries só são buscadas para a que estiver aberta."""
    def tocou():
        st.session_state["_mercado_aberto"] = st.session_state["faixa_mercado"].get("tela") or None
    aberta = next((c for c in celulas if c["simbolo"] == st.session_state.get("_mercado_aberto")), None)
    faixa_mercado(data={"celulas": celulas, "simbolo": aberta and aberta["simbolo"], "series": _series_do_mercado(aberta) if aberta else None},
                  key="faixa_mercado", on_tela_change=tocou)

def get_cotacoes(tickers: list[str]) -> dict[str, dict]:
    """Yahoo recusou: ficam as últimas que chegaram nesta sessão; sem nenhuma, o Comparativo usa o preço do pacote da ação."""
    lista = tuple(sorted({*tickers[:MAX_TICKERS], *(s for s, _ in _do_mercado(tickers)),
                          *(tela.mercado.FUTUROS[s][0] for s, _ in _do_mercado(tickers) if s in tela.mercado.FUTUROS)}))
    ultimas = st.session_state.setdefault("_ultimas_cotacoes", {})
    try:
        ultimas.update({t: {**_cotacao_lida(q), "lida": time.time()} for t, q in _cotacoes_da_lista(lista).items()} if lista else {})
    except Exception:
        logging.getLogger("fintai").warning("cotações da lista não vieram", exc_info=True)
    return {t: ultimas[t] for t in lista if t in ultimas}

VERSAO_CALCULO = hashlib.md5(b"".join(open(m.__file__, "rb").read() for m in (
    calculos, tela.dados, utils.lynch, utils.override, utils.benchmarks, utils.simons, utils.signals,
    utils.percentile, utils.formato, utils.banco, utils.fechamentos, utils.lucro_anual_cvm, utils.trimestre_cvm, utils.base_acoes)) + open(__file__, "rb").read()).hexdigest()[:10]

@st.cache_resource(max_entries=2)
def _segundo_plano(versao: str) -> utils.segundo_plano.SegundoPlano:
    return utils.segundo_plano.SegundoPlano()

def brasil_ou_parcial(dia: str) -> dict:
    """CDI, Selic, IPCA e poupança. Banco Central lento ou fora: a tela abre sem eles, que entram na próxima leitura."""
    r = _segundo_plano(VERSAO_CALCULO).ler(("comparadores", dia), lambda: retornos_brasil(pd.Timestamp(dia)), serve=lambda r: not r.get("falhas"), validade=86400)
    return r or {k: [None, None, None] for k in ("cdi", "selic", "ipca", "poupanca")}

def comparadores(ticker: str, fim: pd.Timestamp, info: dict) -> tuple[dict, str, dict]:
    usados, b3 = {}, ticker.endswith(".SA")
    asia = utils.lista_asia.indice(ticker)
    def baixar_se_usa(simbolos):
        """Só os índices que esta tela mostra: Ibovespa na B3; o do próprio país na Ásia; Nasdaq e S&P 500 nas demais."""
        usa = simbolos == asia[:1] if asia else ("^BVSP" in simbolos) == b3
        return baixar_indice(simbolos) if usa else (None, None)
    def do_indice(simbolos):
        serie, usados[simbolos[0]] = baixar_se_usa(simbolos)
        if serie is None or serie.empty:
            return [None, None, None]
        serie = serie[serie.index.normalize() <= pd.Timestamp(fim).normalize()]
        if serie.empty:
            return [None, None, None]
        saida = []
        for anos in (1, 3, 5):
            try:
                v = retorno_periodo(serie, anos)
                saida.append(None if v is None else round(float(v), 2))
            except Exception:
                saida.append(None)
        return saida
    def pontos_indice(simbolos):
        serie, _ = baixar_se_usa(simbolos)
        if serie is None or serie.empty:
            return [None, None, None]
        serie = serie[serie.index.normalize() <= pd.Timestamp(fim).normalize()]
        saida = []
        for anos in (1, 3, 5):
            base = serie[serie.index <= serie.index[-1] - pd.DateOffset(years=anos)]
            saida.append(None if base.empty or serie.empty else
                         f"{base.iloc[-1]:,.2f} em {base.index[-1]:%d/%m/%Y} → {serie.iloc[-1]:,.2f} em {serie.index[-1]:%d/%m/%Y}"
                         .replace(",", "X").replace(".", ",").replace("X", "."))
        return saida
    if asia:                      # um índice só, na moeda da ação; o Yahoo não tem a versão dele com dividendos
        return {"asia": {"nome": f"{asia[1]} (sem dividendos)", "curto": asia[1], "artigo": "do índice", "moeda": info.get("currency") or "",
                         "v": do_indice(asia[:1]), "conta": pontos_indice(asia[:1])}}, "asia", {}
    # Banco Central só para a B3: CDI, Selic, IPCA e poupança não aparecem nas demais, e a consulta é a mais lenta de todas
    br = brasil_ou_parcial(f"{fim:%Y-%m-%d}") if b3 else dict.fromkeys(("cdi", "selic", "ipca", "poupanca"), [None, None, None])
    arred = lambda lista: [None if v is None else round(v, 2) for v in lista]
    todos = {
        "nasdaq": {"nome": "Nasdaq", "curto": "Nasdaq", "artigo": "do índice", "moeda": "US$", "v": do_indice(("^XCMP", "^IXIC")), "conta": pontos_indice(("^XCMP", "^IXIC"))},
        "sp500": {"nome": "S&P 500", "curto": "S&P", "artigo": "do índice", "moeda": "US$", "v": do_indice(("^SP500TR", "^GSPC")), "conta": pontos_indice(("^SP500TR", "^GSPC"))},
        "ibov": {"nome": "Ibovespa", "curto": "Ibovespa", "artigo": "do índice", "moeda": "R$", "v": do_indice(("^BVSP",)), "conta": pontos_indice(("^BVSP",))},
        "cdi": {"nome": "CDI", "curto": "CDI", "artigo": "do CDI", "moeda": "R$", "v": arred(br["cdi"]), "conta": br.get("periodos", {}).get("cdi", [None, None, None]), "taxaAno": br.get("taxas", {}).get("cdi")},
        "selic": {"nome": "Selic", "curto": "Selic", "artigo": "da Selic", "moeda": "R$", "v": arred(br["selic"]), "conta": br.get("periodos", {}).get("selic", [None, None, None]), "taxaAno": br.get("taxas", {}).get("selic")},
        "ipca": {"nome": "IPCA", "curto": "IPCA", "artigo": "do IPCA", "moeda": "R$", "v": arred(br["ipca"]), "conta": br.get("periodos", {}).get("ipca", [None, None, None])},
        "poupanca": {"nome": "Poupança", "curto": "Poupança", "artigo": "da poupança", "moeda": "R$", "v": arred(br["poupanca"]), "conta": br.get("periodos", {}).get("poupanca", [None, None, None])},
    }
    # a ação entra com dividendos reinvestidos; o índice também (Ibovespa já é de retorno total). Só na falta dele, o de preço, dito no nome
    for chave, total, so_preco in (("sp500", "^SP500TR", "^GSPC"), ("nasdaq", "^XCMP", "^IXIC"), ("ibov", "^BVSP", None)):
        if so_preco and usados.get(total) == so_preco:
            todos[chave]["nome"] += " (sem dividendos)"
        else:
            todos[chave]["comDividendos"] = True
    if ticker.endswith(".SA"):
        ordem = ["ibov", "ipca", "poupanca"]
    else:
        bolsa = f"{info.get('exchange', '')} {info.get('fullExchangeName', '')}".lower()
        ordem = ["nasdaq", "sp500"] if ("nasdaq" in bolsa or info.get("exchange") in ("NMS", "NGM", "NCM")) else ["sp500", "nasdaq"]
    padrao = ordem[0]
    renda_fixa = {k: todos[k] for k in ("cdi", "selic")} if ticker.endswith(".SA") else {}
    return {k: todos[k] for k in ordem}, padrao, renda_fixa

@st.cache_data(ttl=86400, show_spinner=False)
def _tickers_sec_cache(cab: dict) -> dict:
    import utils.fetch_guidance as fg
    mapa = fg.tickers_sec(cab)
    if not mapa:
        raise ValueError("lista de tickers vazia")
    return mapa

# SEC (23/12/2026): só o que deu certo fica guardado por 24 h; falha passageira é tentada de novo em 5 min
@st.cache_resource
def _falhas_recentes() -> dict:
    return {}

def lpa_anual_eua(ticker: str) -> tuple[list[dict], str]:
    return utils.falha_passageira.com_pausa(("lpa", ticker), lambda: _lpa_anual_eua(ticker), _falhas_recentes())

def outlook_trimestral_eua(ticker: str) -> dict | None:
    return utils.falha_passageira.com_pausa(("outlook", ticker), lambda: _outlook_trimestral_eua(ticker), _falhas_recentes())

def dados_fixos_fonte(ticker: str) -> dict:
    return utils.falha_passageira.com_pausa(("fixos", ticker), lambda: _dados_fixos_fonte(ticker), _falhas_recentes())

@st.cache_data(ttl=86400, show_spinner=False)
def _lpa_anual_eua(ticker: str) -> tuple[list[dict], str]:
    if ticker.endswith(".SA"):
        return [], "ticker da B3"
    email = (st.secrets.get("SEC_CONTACT_EMAIL") or "").strip() if hasattr(st, "secrets") else ""
    if not email or "@" not in email:
        return [], "SEC sem e-mail configurado (Secret SEC_CONTACT_EMAIL do app no Streamlit Cloud)"
    import utils.fetch_guidance as fg
    cab = {"User-Agent": f"fintai/1.0 (contato: {email})", "Accept-Encoding": "gzip, deflate"}
    try:
        mapa = _tickers_sec_cache(cab)
        empresa = fg.cik_do_ticker(ticker, cab, mapa=mapa)
        if not empresa:
            return [], "SEC não encontrou esse ticker"
        fatos = fg.fatos_sec(ticker, empresa[0], cab, anual=True)
        anos = fg.converter_lpa_anual_para_usd(fg.lpa_anual_sec(fatos))
        return anos, ("SEC OK" if anos else "SEC sem o dado de lucro por ação pra esse ticker")
    except Exception as e:
        falha = ([], f"SEC falhou ({e})")
        if utils.falha_passageira.passageira(e):
            raise utils.falha_passageira.FalhaPassageira(falha) from e
        return falha

@st.cache_data(ttl=86400, show_spinner=False)
def _outlook_trimestral_eua(ticker: str, max_docs: int = 3) -> dict | None:
    if ticker.endswith(".SA"):
        return None
    email = (st.secrets.get("SEC_CONTACT_EMAIL") or "").strip() if hasattr(st, "secrets") else ""
    if not email or "@" not in email:
        return None
    import utils.fetch_guidance as fg
    cab = {"User-Agent": f"fintai/1.0 (contato: {email})", "Accept-Encoding": "gzip, deflate"}
    try:
        mapa = _tickers_sec_cache(cab)
        empresa = fg.cik_do_ticker(ticker, cab, mapa=mapa)
        if not empresa:
            return None
        cik, nome = empresa
        docs = fg.documentos_sec(cik, cab)
        # comunicados avulsos (ex.: desdobramento) não podem empurrar para fora o último 8-K de resultado
        resultado = next((x for x in docs[max_docs:] if "2.02" in x["itens"]), None)
        tem_resultado = any("2.02" in x["itens"] for x in docs[:max_docs])
        for doc in docs[:max_docs] + ([resultado] if resultado and not tem_resultado else []):
            anexo = fg.anexo_sec(doc, cab)
            if not anexo:
                continue
            link, texto = anexo
            dados = fg.extrair_outlook_trimestral_eua(texto)
            if dados and dados.get("moeda") == "EUR":
                data_doc = fg._data(doc["data"])
                taxas = fg.taxa_cambio_historica_eur_usd([data_doc]) if data_doc else {}
                if data_doc not in taxas:
                    continue
                taxa, data_taxa = taxas[data_doc]
                dados = fg.converter_outlook_para_usd(dados, taxa, data_taxa)
            if dados:
                return {**dados, "fonte": f"{nome}, Form {doc['form']} Exhibit 99.1 de {fg._data_br(doc['data'])} (SEC)",
                        "data": fg._data_br(doc["data"]), "url": link,
                        "atualizado_em": dt.datetime.now(fg.BRASILIA).strftime("%d/%m %H:%M")}
        return None
    except Exception as e:
        if utils.falha_passageira.passageira(e):
            raise utils.falha_passageira.FalhaPassageira(None) from e
        return None

@st.cache_data(ttl=86400, show_spinner=False)
def _dados_fixos_fonte(ticker: str) -> dict:
    # utils/dados_usd.json (05/12/2026, BDR Nubank/ROXO34): ticker cadastrado lá nunca passa pelo
    # auto-fetch CVM/SEC de baixo (que é só pra registro em R$/moeda nativa) - nunca mistura com
    # dados_fixos.json (regra do usuário).
    usd = utils.dados_fixos.obter_usd(ticker)
    if usd is not None:
        return usd
    try:
        r = utils.dados_fixos.obter(ticker, dt.date.today(), None, buscar_br=utils.dados_fixos.sem_busca_na_tela)
    except Exception as e:
        falha = {"status": "nao_encontrado", "mensagem": utils.dados_fixos.MENSAGEM_NAO_ENCONTRADO, "motivo": str(e)}
        if utils.falha_passageira.passageira(e):
            raise utils.falha_passageira.FalhaPassageira(falha) from e
        return falha
    if r.get("checagemFalhou"):       # mostra o salvo agora e confere de novo em 5 min, não amanhã
        raise utils.falha_passageira.FalhaPassageira(r)
    return r

def _sobre_a_empresa(ticker: str, d: dict, dados: dict, fixos: dict | None, irma) -> dict | None:
    """Frase e valor de mercado do cartão do preço (utils/sobre.py). Sem o preço da outra classe, fica só a frase."""
    try:
        outra = float(irma.result(timeout=5)["Close"].dropna().iloc[-1]) if irma else None
    except Exception:  # noqa: BLE001 - o cartão nunca cai por causa do valor de mercado
        outra = None
    try:
        return utils.sobre.montar(ticker, dados["moeda"], dados["preco"], d["info"], fixos, outra, d["hist"].get("Stock Splits"))
    except Exception:  # noqa: BLE001
        logging.getLogger("fintai").warning("sobre %s não montou", ticker, exc_info=True)
        return None

@st.cache_data(ttl=30, show_spinner=False)
def pacote(ticker: str, versao: str = "") -> dict:
    # a SEC (lucro anual e dados fixos) é lida enquanto o Yahoo responde
    anual_sec, fixos_sec = em_paralelo(lpa_anual_eua, ticker), em_paralelo(dados_fixos_fonte, codigo_dos_dados(ticker))
    irma = em_paralelo(_precos, outra) if (outra := utils.sobre.outra_classe(ticker)) else None      # ON e PN têm preços diferentes
    d = baixar(ticker)
    sec_anual, sec_motivo = anual_sec.result()
    if sec_anual:
        is_20f = any(x.get("form", "").startswith("20-F") for x in sec_anual)
        convertido = any(x.get("taxa_cambio") for x in sec_anual)
        fonte = ("SEC 20-F, lucro por ação diluído (GAAP)" + (" - convertido de euro pelo câmbio da data do anúncio de cada ano, Yahoo Finance" if convertido else ""))\
            if is_20f else f"SEC 10-K, {utils.lpa_por_classe.CLASSES.get(ticker, {}).get('nome', 'lucro por ação diluído')} (GAAP)"
        # todos os anos estão na base do último 10-K/20-F: desdobramento depois dele ainda não aparece na SEC
        anual = utils.base_acoes.na_base_de_hoje({"anos": sec_anual, "fonte": fonte}, sec_anual[-1].get("anuncio"),
                                                 utils.base_acoes.desdobramentos_do_preco(d["hist"]))
        sec_anual, fonte = anual["anos"], anual["fonte"]
        d = {**d, "lpa_anual": pd.Series({pd.to_datetime(x["fim"], format="%d/%m/%Y"): x["lpa"] for x in sec_anual}),
            "lpa_anual_fonte": fonte}
    elif not ticker.endswith(".SA"):
        d = {**d, "lpa_anual_sec_motivo": sec_motivo}
    else:                             # B3: demonstrações anuais da CVM, gravadas por robô (o Yahoo não traz o lucro por ano)
        splits = d["hist"].get("Stock Splits", pd.Series(dtype=float))
        anos_cvm, fonte_cvm = utils.lucro_anual_cvm.anos_para_tela(ticker, [f"{i:%Y-%m-%d}" for i in splits.index[splits > 0]])
        if anos_cvm:
            d = {**d, "lpa_anual": pd.Series({pd.Timestamp(k): v for k, v in anos_cvm.items()}), "lpa_anual_fonte": fonte_cvm}
    hist = d["hist"]
    proventos = hist["Dividends"][hist["Dividends"] > 0] if "Dividends" in hist else None
    r = calcular(hist, proventos)
    comps, padrao, renda_fixa = comparadores(ticker, r.data_ultimo, d["info"])
    fixos = fixos_sec.result()
    dados = montar(ticker, d, r, comps, padrao, dados_fixos=fixos, renda_fixa=renda_fixa)
    if not dados.get("outlookTrimestral"):
        ao_vivo = outlook_trimestral_eua(ticker)
        ao_vivo = utils.base_acoes.na_base_de_hoje(ao_vivo, (ao_vivo or {}).get("data"), utils.base_acoes.desdobramentos_do_preco(hist))
        if ao_vivo:
            dados = {**dados, "outlookTrimestral": {
                "periodo": ao_vivo.get("periodo"), "receitaMin": ao_vivo.get("receita_min"), "receitaMax": ao_vivo.get("receita_max"),
                "margemBruta": ao_vivo.get("margem_bruta"), "lpaMin": ao_vivo.get("lpa_min"), "lpaMax": ao_vivo.get("lpa_max"),
                "fonte": ao_vivo.get("fonte") or "", "data": ao_vivo.get("data") or "", "url": ao_vivo.get("url") or "",
                "lpaAjusteMin": ao_vivo.get("lpa_ajuste_min"), "lpaAjusteMax": ao_vivo.get("lpa_ajuste_max"),
                "moedaOriginal": ao_vivo.get("moeda_original") or "", "taxaCambio": ao_vivo.get("taxa_cambio"),
                "taxaCambioData": ao_vivo.get("taxa_cambio_data") or "",
                "atualizacao": tela.dados.atualizacao_contabil(ao_vivo, ticker=ticker),
                "lpaBase": ao_vivo.get("lpa_base")}}
            # PEG futuro do trimestre depende do guidance trimestral: refaz com o que chegou ao vivo
            dados["lynch"] = {**dados["lynch"], "pegFuturoTri": tela.dados._peg_tri_tela(
                dados["outlookTrimestral"], dados.get("lpaSec"), dados.get("pl"), dados.get("lpaFonte")),
                "cardFuturo": tela.dados.com_proximo_resultado(
                    tela.dados.card_futuro(dados["outlookTrimestral"], dados.get("lpaSec"),
                                           dados.get("preco"), dados.get("pl"), dados.get("lpaFonte")), curto(ticker))}
    dados = {**dados, "ultimosTrimestres": _pontos_trimestres_ttm(dados), "soBiblioteca": bool(d.get("so_biblioteca")), "numerosSalvosEm": d.get("numeros_salvos_em")}
    dados = com_indice_no_grafico(ticker, d, dados)
    # Bloco "Banco" (utils/banco.py): só para banco pelo setor do Yahoo; None = não mostra nada.
    dados = {**dados, "banco": utils.banco.bloco_banco(curto(codigo_dos_dados(ticker)), d["info"])}
    # Bloco "Alerta + Cards" (utils/banco_biblioteca.py): independente do Bloco Banco acima (lê só
    # utils/biblioteca.json, nunca banco.json/override.py - decisão do usuário, 04/12/2026). None =
    # não mostra nada. A aba "Banco - Biblioteca" (6 indicadores sem inadimplência) foi removida do
    # layout (04/12/2026) - biblioteca.json virou a fonte por trás da aba "Banco" (utils/banco.json
    # atualizado com os valores/fontes detalhadas de lá onde havia divergência).
    dados = {**dados, "bancoAlerta": utils.banco_biblioteca.montar_alerta(
                curto(codigo_dos_dados(ticker)), dados.get("nome") or curto(ticker), d["info"])}
    # Alerta bancário padronizado (04/12/2026, pedido do usuário): funde seloFundamentos +
    # bancoAlerta numa ÚNICA estrutura (tela.dados._alerta_bancario) - 1 padrão de selo/barras/
    # cards pra todo banco, nunca 2 caminhos de render por ticker. Não muda nenhuma regra de
    # classificação; só acrescenta d.alertaBancario (seloFundamentos/bancoAlerta continuam iguais).
    dados = {**dados, "alertaBancario": tela.dados._alerta_bancario(
                dados.get("seloFundamentos"), dados["bancoAlerta"], nome_banco=dados.get("nome") or curto(ticker))}
    # Alerta de Risco - Modo Conservador, pra empresa NÃO-financeira (CLAUDE.md): 4 indicadores de
    # balanço (Dívida Líq/EBITDA, FCO, Margem Bruta, Liquidez Corrente), só CVM estruturada
    # (utils/balanco_cvm.json). None pra banco (usa o alerta próprio acima), ticker fora da B3
    # (bug real, usuário com MU, 18/12/2026: mostrava "Trimestres insuficientes da CVM" pra ticker
    # dos EUA, que nunca teria esse dado) ou sem registro ainda.
    dados = {**dados, "alertaRisco": (
        tela.dados.alerta_risco_naofinanceiro(curto(codigo_dos_dados(ticker)), d["info"]) if ticker.endswith(".SA") else None)}
    # quadro de fundamentos das empresas que não são banco brasileiro: os itens sempre à vista, mesmo sem queda ou sem dado
    b3 = ticker.endswith(".SA")
    divida = d.get("divida") if b3 else tela.saude.divida_mais_nova(d.get("divida"), d.get("info") or {})
    dados = {**dados, "saude": tela.saude.montar(dados, b3, divida), "prejuizo": tela.saude.prejuizo(dados),
             "impostoBanco": tela.saude.imposto_do_banco(utils.trimestre_cvm.imposto_a_favor(curto(codigo_dos_dados(ticker)))) if b3 else None}
    # Contexto do PDF do RI (Backlog/Distratos/Estoque parado, utils/risco_pdf_ri.py): NUNCA
    # dispara o alerta acima - só mostra embaixo dele, com fonte+trecho citado, depois de aprovado
    # manualmente no fluxo "entrada única" (utils/pendente.py). Sem registro aprovado: None.
    dados = {**dados, "sobre": _sobre_a_empresa(ticker, d, dados, fixos, irma)}
    dados = {**dados, "contextoPdfRi": utils.risco_pdf_ri.contexto_pdf_ri(curto(codigo_dos_dados(ticker)))}
    return {**dados, "etapas": tela.estudo.etapas(dados)}

# Abrir com os últimos dados guardados e atualizar em seguida (utils/guardados.py; pedido do usuário, 24/12/2026)
VERSAO_GUARDADOS = f"{VERSAO_DEPLOY}:{VERSAO_CALCULO}"

@st.cache_resource
def _guardados() -> utils.guardados.Guardados:
    """Uma memória só para todas as visitas."""
    return utils.guardados.Guardados()

@st.cache_resource
def _fila_de_atualizacao() -> cf.ThreadPoolExecutor:
    """Separada da fila de consultas: `pacote` espera as consultas terminarem e, na mesma fila, ocuparia a vaga delas."""
    return cf.ThreadPoolExecutor(max_workers=4, thread_name_prefix="atualiza")

def pacote_novo(ticker: str) -> dict:
    dados = pacote(ticker, VERSAO_CALCULO)
    _guardados().guardar(ticker, VERSAO_GUARDADOS, dados, dt.datetime.now(dt.timezone.utc))
    return dados

def ler_guardados(tickers: list[str]) -> tuple[dict, dict, dt.datetime | None]:
    """(dados guardados que servem agora, os que estão sendo refeitos, hora do mais antigo entre estes)."""
    agora, prontos, refazendo, horas = dt.datetime.now(dt.timezone.utc), {}, {}, []
    for t in tickers:
        g = _guardados().ler(t, VERSAO_GUARDADOS, agora)
        if g:
            prontos[t] = g[0]
            if agora - g[1] > utils.guardados.RECENTE:
                refazendo[t] = _guardados().refazer(t, VERSAO_GUARDADOS, _fila_de_atualizacao(), pacote_novo)
                horas.append(g[1])
    return prontos, refazendo, min(horas, default=None)

def dados_da_tela(ticker: str) -> dict:
    """Enquanto a página está abrindo, os guardados; depois disso, sempre os novos."""
    return st.session_state.get("_guardados_da_vez", {}).get(ticker) or pacote_novo(ticker)

def terminar_atualizacao(prontos: dict, refazendo: dict, hora: dt.datetime | None, aviso) -> None:
    """Fim da página, com tudo já desenhado: se há dados novos a caminho, quem espera é `_conferir_atualizacao`. A página termina na hora: enquanto
    ela roda, o Streamlit deixa na fila o toque em qualquer st.fragment (Comparar no setor não respondia por até 60 s, 01/01/2027)."""
    if not refazendo:
        st.session_state["_guardados_da_vez"] = {}
        return
    with aviso.container():
        _conferir_atualizacao(prontos, refazendo, hora, {"limite": time.monotonic() + 60})

@st.fragment(run_every=2)
def _conferir_atualizacao(prontos: dict, refazendo: dict, hora: dt.datetime, volta: dict) -> None:
    """A cada 2 s, sem segurar a página: chegaram os dados novos? Se algo mudou, redesenha uma vez. `volta` guarda o texto final."""
    if "fim" in volta:
        st.caption(volta["fim"])
        return
    texto = f"Dados de {hora.astimezone(utils.fetch_guidance.BRASILIA):%d/%m às %H:%M}. "
    if not all(f.done() for f in refazendo.values()) and time.monotonic() < volta["limite"]:
        st.caption(texto + "Atualizando agora...")
        return
    st.session_state["_guardados_da_vez"] = {}
    novos = {t: f.result() for t, f in refazendo.items() if f.done() and not f.exception()}
    novos = {t: d for t, d in novos.items() if not d.get("soBiblioteca")}
    completo = len(novos) == len(refazendo)
    volta["fim"] = f"Dados atualizados às {dt.datetime.now(utils.fetch_guidance.BRASILIA):%H:%M}." if completo else texto + "O Yahoo Finance não respondeu agora."
    if any(utils.guardados.mudou(prontos[t], d) for t, d in novos.items()):
        if completo:       # a linha do aviso fica, com a hora nova: se sumisse, a tela pularia enquanto a pessoa lê
            st.session_state["_atualizado_as"] = volta["fim"]
        st.rerun()
    st.caption(volta["fim"])

ARQ_GUIDANCE_TICKERS = Path(__file__).parent / "utils" / "guidance_tickers.json"
ARQ_NAO_VALIDADO = Path(__file__).parent / "utils" / "queue_nao_validado.json"
ARQ_OUTLOOK_TRI = Path(__file__).parent / "utils" / "guidance_trimestral_eua.json"

@st.cache_data(ttl=900, show_spinner=False)
def _estado_fila() -> tuple[set[str], set[str], set[str]]:
    def ler(caminho, padrao):
        try:
            return json.loads(caminho.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return padrao
    registrados = {t.upper() for t in ler(ARQ_GUIDANCE_TICKERS, [])}
    nao_validados = {t.upper() for t in ler(ARQ_NAO_VALIDADO, {})}
    com_trimestral = {t.upper() for t in ler(ARQ_OUTLOOK_TRI, {})}
    return registrados, nao_validados, com_trimestral

@st.cache_data(ttl=3600, show_spinner=False)
def _pedir_na_fila(ticker_curto: str) -> str:
    token = st.secrets.get("GITHUB_QUEUE_TOKEN") if hasattr(st, "secrets") else None
    return utils.fila_github.pedir_ticker(ticker_curto, token)

@st.cache_resource
def _pedidos_por_pessoa() -> dict:
    return {}

def aviso_guidance_pendente(ticker: str) -> str | None:
    if ticker in utils.lista_asia.ACOES:          # o robô só lê CVM e SEC: pedir não traria nada
        return None
    curto_t = curto(codigo_dos_dados(ticker))
    registrados, nao_validados, com_trimestral = _estado_fila()
    if curto_t in registrados:
        return None
    if curto_t in nao_validados:
        if curto_t in com_trimestral:
            return (f"Guidance ANUAL de {curto_t} não encontrado nos comunicados oficiais — a empresa só dá "
                    "guidance trimestral. Guidance trimestral verificado abaixo.")
        return None
    pedidos = st.session_state.setdefault("_fila_pedidos", set())
    if curto_t not in pedidos:
        fila = utils.fila_github
        memoria = _pedidos_por_pessoa()
        quem = fila.quem_pede(st.context.ip_address, st.session_state.setdefault("_fila_sessao", uuid.uuid4().hex))
        pode = fila.pessoa_pode(quem, curto_t, memoria)
        resposta = _pedir_na_fila(curto_t) if pode else fila.LIMITE
        if resposta == fila.LIMITE:
            return (f"Guidance ANUAL de {curto_t} ainda não verificado. O limite de pedidos de tickers novos foi "
                    "atingido por hoje: abra este ticker de novo amanhã para pedir a verificação.")
        if resposta == fila.OK:
            fila.anotar_pedido(quem, curto_t, memoria)
        pedidos.add(curto_t)
    return f"Guidance ANUAL de {curto_t} ainda não verificado — vamos checar hoje à noite."

@st.cache_data(ttl=86400, show_spinner=False)
def _buscar_nome_cache(nome: str) -> list[dict]:
    def consultar(termo: str, aproximada: bool) -> list[dict]:
        return yf.Search(termo, max_results=20, news_count=0, lists_count=0, recommended=0,
                         enable_fuzzy_query=aproximada, timeout=6).quotes
    try:
        return utils.busca_nome.buscar(nome, consultar)
    except Exception as e:
        raise utils.falha_passageira.FalhaPassageira(None) from e

def buscar_nome(nome: str) -> list[dict] | None:
    """Opções para o nome digitado; None = busca fora do ar (não fica guardado como resposta)."""
    return utils.falha_passageira.com_pausa(("nome", nome), lambda: _buscar_nome_cache(nome), _falhas_recentes(), pausa=60)

def tickers_do_texto(texto: str) -> set[str]:
    return {t.strip().upper() for t in texto.split(",") if t.strip()}

def tickers_conhecidos() -> set[str]:
    return (utils.busca_nome.conhecidos() | st.session_state["_escolhidos"]
            | {curto(t) for t in st.session_state["lista"]})

def escolher_ticker(texto: str, ticker: str):
    st.session_state["tickers"] = utils.busca_nome.trocar(st.session_state["tickers"], texto, ticker, tickers_conhecidos())
    st.session_state["_escolhidos"].add(ticker)

def ordem_das_abas(digitados: list[str], abertos: list[str]) -> tuple[list[str], str | None]:
    """(tickers na ordem das abas, aba que abre primeiro). Com a lista salva aberta, o que a pessoa digitou vem na frente e
    já abre, sem mais um toque; só entra na lista quando ela salvar (pedido do usuário, 24/12/2026)."""
    return list(dict.fromkeys(digitados + abertos)), digitados[-1] if digitados and abertos else None

def lista_junto(digitados: list[str], abertos: list[str], lista: list[str]) -> list[str]:
    """Ações da lista que ficam na tela com o que foi digitado: todas, se a digitada já está salva (ou se nada foi digitado). Ação não
    salva abre sozinha, também no Comparativo e no Estudo; a lista volta ao limpar a caixa (pedido do usuário, 27/12/2026)."""
    return abertos if set(digitados) <= set(lista) else []

def mostrar_codigo_antigo(antigo: dict, ao_tocar, argumento: str, acao: str = "abrir") -> None:
    """Código que mudou (TRPL4 -> ISAE4): diz o que houve e oferece os códigos atuais da mesma empresa."""
    st.caption(f"{antigo['ticker']} não negocia mais. A empresa ({antigo['nome']}) hoje negocia com outro código. Toque para {acao}:")
    with st.container(horizontal=True):
        for o in antigo["opcoes"]:
            st.button(f"{o['ticker']} · {o['bolsa']}", key=f"antigo_{argumento}_{o['ticker']}",
                      on_click=ao_tocar, args=(argumento, o["ticker"]))

def mostrar_opcoes(texto: str, r: dict) -> None:
    if r.get("antigo"):
        mostrar_codigo_antigo(r["antigo"], escolher_ticker, texto)
    elif r["falhou"]:
        st.warning(f"A busca por nome está indisponível agora. Digite o ticker de {texto} (ex.: PETR4, AAPL).")
    elif not r["opcoes"] and not r["ticker"]:
        st.warning(f"Nenhuma ação encontrada para {texto}. Confira o nome ou digite o ticker (ex.: PETR4, AAPL).")
    elif r["opcoes"]:
        st.caption(f"Ações encontradas para {texto}. Toque para abrir:" if r["opcoes"][0]["nome"]
                   else f"Nenhum nome encontrado para {texto}. Continue digitando ou abra como ticker:")
        with st.container(horizontal=True):
            for o in r["opcoes"]:
                nome = o["nome"] if len(o["nome"]) <= 40 else o["nome"][:39] + "…"
                rotulo = f"{o['ticker']} · {nome} · {o['bolsa']}" if nome else f"Abrir {o['ticker']} como ticker"
                st.button(rotulo, key=f"nome_{texto}_{o['ticker']}",
                          on_click=escolher_ticker, args=(texto, o["ticker"]))

def alternar_lista(ticker: str):
    """Callback do botão: só atualiza a lista e marca o cookie como pendente.
    A gravação de verdade é feita por gravar_cookie_pendente(), fora do callback."""
    lista = st.session_state["lista"]
    if ticker in lista:
        lista.remove(ticker)
    else:
        lista.append(ticker)
    if abertos := st.session_state.get("_abertos"):       # a lista aberta acompanha: salvou, entra; tirou, sai
        st.session_state["_abertos"] = [t for t in abertos if t != ticker] + ([ticker] if ticker in lista else [])
    marcar_lista(lista)

def marcar_lista(lista: list[str]):
    """Endereço e cookie com a lista nova (o cookie é gravado depois, fora do callback)."""
    valor = ",".join(curto(t) for t in lista)
    if valor:
        st.query_params["w"] = valor
    elif "w" in st.query_params:
        del st.query_params["w"]
    st.session_state["_cookie_pendente"] = valor   # "" = apagar o cookie

def abrir_lista():
    """Abre a lista salva sem escrever na caixa: ela fica vazia para a pessoa digitar mais uma ação (pedido do usuário, 23/12/2026)."""
    st.session_state["_abertos"] = list(st.session_state["lista"])
    st.session_state["_pronta"] = False
    st.session_state["tickers"] = ""

@st.cache_data(ttl=600, show_spinner=False)
def get_lista_fintai() -> dict:
    return utils.lista_fintai.baixar()

def listas_prontas() -> dict:
    """As listas FINTAI do dia e a da Ásia, que é fixa."""
    return {**get_lista_fintai(), "asia": {"tickers": list(utils.lista_asia.ACOES)}}

def abrir_lista_fintai(pais: str):
    """Lista pronta (utils/lista_fintai.py e utils/lista_asia.py): não entra na lista da pessoa nem no cookie."""
    st.session_state["_abertos"], st.session_state["_pronta"] = [], pais
    st.session_state["tickers"] = ""

def abrir_ou_avisar():
    """A lista é lida na hora do toque: "Salvar na lista" só redesenha a ação, e este botão ainda é o de antes de salvar."""
    if st.session_state["lista"]:
        abrir_lista()
    else:
        st.session_state["_lista_vazia"] = True

def fechar_lista():
    st.session_state["_abertos"], st.session_state["_pronta"] = [], False
    if "t" in st.query_params:
        del st.query_params["t"]

def ir_ao_inicio():
    """Toque na logo: fecha a lista ou a ação aberta. A lista salva não muda."""
    fechar_lista()
    st.session_state["tickers"] = ""

def algo_aberto() -> bool:
    """Antes de a caixa existir (1ª execução), vale o endereço: link de ação já abre com o botão."""
    s = st.session_state
    if "tickers" in s:
        return bool(s.get("_abertos") or s.get("_pronta") or s["tickers"].strip(" ,"))
    return bool(texto_ao_abrir(st.query_params.get("t", ""), [normalizar_ticker(t) for t in st.query_params.get("w", "").split(",") if t.strip()]))

def texto_ao_abrir(texto: str, lista: list[str]) -> str:
    """O que vai para a caixa ao carregar a página. As listas nunca abrem sozinhas: a pessoa escolhe entre a dela e a Lista FINTAI
    (pedido do usuário, 27/12/2026). Endereço que ficou com uma lista aberta: sobra só o que não é da lista. Link de ação (?t=MU) abre a ação."""
    digitados = [t.strip() for t in texto.split(",") if t.strip()]
    if digitados == [LISTA_FINTAI]:
        return ""
    if len(lista) > 1 and set(lista) <= {normalizar_ticker(t) for t in digitados}:
        return ", ".join(t for t in digitados if normalizar_ticker(t) not in lista)
    return texto

def endereco_do_app() -> str:
    try:
        return st.context.url.split("?")[0]
    except Exception:
        return ""

def trocar_na_lista(antigo: str, novo: str):
    """Código que mudou: a ação nova entra no lugar da antiga na lista salva e nas abas abertas, sem repetir."""
    novo = normalizar_ticker(novo)
    for chave in ("lista", "_abertos"):
        st.session_state[chave] = list(dict.fromkeys(novo if t == antigo else t for t in st.session_state.get(chave, [])))
    marcar_lista(st.session_state["lista"])

def excluir_da_lista(ticker: str):
    """Tira da lista salva. Quem já saiu (toque repetido) não volta: `alternar_lista` salvaria de novo."""
    if ticker in st.session_state["lista"]:
        alternar_lista(ticker)
    # aberta pela lista, não está na caixa: sem isto não haveria como fechar
    st.session_state["_abertos"] = [t for t in st.session_state.get("_abertos", []) if t != ticker]

def aplicar_ordem(nova: list[str]):
    """Ordem escolhida em "Organizar lista": só troca a posição. Nunca põe nem tira ação da lista, mesmo que ela tenha mudado
    enquanto a pessoa arrastava."""
    posicao = {normalizar_ticker(t): i for i, t in enumerate(nova)}
    for chave in ("lista", "_abertos"):
        st.session_state[chave] = sorted(st.session_state.get(chave, []), key=lambda t: posicao.get(t, len(posicao)))
    marcar_lista(st.session_state["lista"])

def ordem_mudou():
    if nova := st.session_state["ordenar_lista"].get("ordem"):
        aplicar_ordem(nova)

def fila_mudou():
    if nova := st.session_state["arrastar_fila"].get("ordem"):
        aplicar_ordem(nova)

def minha_ordem():
    st.session_state["_vez_da_tabela"] = st.session_state.get("_vez_da_tabela", 0) + 1
    st.session_state["_fora_desce"] = False

def excluir_tocado():
    if pedido := st.session_state["ordenar_lista"].get("excluir"):
        aplicar_ordem(pedido["ordem"])
        excluir_da_lista(normalizar_ticker(pedido["ticker"]))

def barra_de_acoes(ticker: str):
    salvo = ticker in st.session_state["lista"]
    with st.container(horizontal=True):
        st.button("Na minha lista" if salvo else "Salvar na lista",
                  icon=":material/bookmark_added:" if salvo else ":material/bookmark_add:",
                  key=f"lista_{ticker}", on_click=alternar_lista, args=(ticker,),
                  type="primary" if salvo else "secondary")
        with st.popover("Compartilhar", icon=":material/share:"):
            base = endereco_do_app()
            if base:
                link = f"{base}?t={quote(curto(ticker))}"
                st.caption("Link direto para esta ação:")
                st.code(link, language=None)
                st.link_button("Enviar por WhatsApp", icon=":material/send:",
                               url="https://wa.me/?text=" + quote(f"{curto(ticker)} no FINTAI: {link}"))
            else:
                st.caption(f"Copie o endereço desta página e acrescente ?t={curto(ticker)} ao final.")

def _pontos_trimestres_ttm(dados: dict) -> dict | None:
    sec = dados.get("lpaSec")
    if not sec or sec.get("status") != "ok":
        return None
    acoes = sec.get("acoes")
    linhas = []
    for t in sec.get("trimestres") or []:
        fim = t.get("fim")
        if not fim:
            continue
        lpa = t.get("lpa")
        if lpa is None:
            lucro = t.get("lucro")
            if lucro is None or not acoes:
                continue
            lpa = lucro / acoes * (sec.get("lucroPorPapelFator") or 1)      # unit em que a PN recebe mais (SAPR11)
        try:
            dia, mes, ano = fim.split("/")
            trimestre = (int(mes) - 1) // 3 + 1
        except (ValueError, AttributeError):
            continue
        linhas.append({"label": f"Q{trimestre} {ano}", "valor": round(lpa, 4)})
    if not linhas:
        return None
    return {"linhas": linhas, "total": round(sum(l["valor"] for l in linhas), 4)}

def _titulo_grafico(titulo: str, legenda: str) -> None:
    """Título e unidade na mesma linha: os três gráficos do Crescimento cabem juntos na tela do celular (27/12/2026, pedido do usuário)."""
    st.subheader(f"{titulo} :small[{legenda}]".replace("$", r"\$"))

def _mesmo_setor(ticker: str, dados: dict) -> dict | None:
    """Empresas do mesmo negócio (utils/setores.py). Falha, ou registro da noite que não chegou: o quadro não aparece."""
    try:
        if not utils.setores.grupo(ticker):
            return None
        hoje = _hoje_brasilia()
        salvas = _segundo_plano(VERSAO_CALCULO).ler("setores", lambda: utils.setores.buscar(hoje), serve=bool, espera=3, validade=3 * 3600) or {}
        pregao = dt.datetime.strptime(dados["data"], "%d/%m/%Y").date().isoformat()
        return utils.setores.quadro(ticker, utils.setores.resumo(dados, tela.estudo.avaliar(dados), pregao), salvas)
    except Exception:
        logging.getLogger("fintai").warning("mesmo setor de %s não veio", ticker, exc_info=True)
        return None

@st.cache_data(ttl=900, max_entries=200, show_spinner=False)
def _precos(ticker: str, anos: int = 1) -> pd.DataFrame:
    """Fechamentos de pouco mais de `anos`; Yahoo fora: os salvos na biblioteca."""
    try:
        h = yf.Ticker(ticker).history(start=(pd.Timestamp.now() - pd.Timedelta(days=366 * anos + 14)).date(), interval="1d", auto_adjust=False)
        if h is not None and not h.empty:
            return h[["Close", "Adj Close"]]
    except Exception:
        logging.getLogger("fintai").warning("preço de %s não veio", ticker, exc_info=True)
    salvos = utils.fechamentos.para_df(fechamentos_salvos(ticker))
    if salvos is None or salvos.empty:
        raise ValueError(f"sem preço de {ticker}")      # vazio não fica guardado
    return salvos[[c for c in ("Close", "Adj Close") if c in salvos]]


@st.fragment
def preco_com_o_setor(ticker: str, serie: dict, moeda: str, opcoes: list[str]) -> None:
    """Tocar numa empresa do setor põe ou tira a linha dela (utils/preco_setor.py). Só este quadro é refeito, e o preço das outras só é pedido
    depois do toque. Com dividendos: ligado de início na B3, desligado nos EUA (01/01/2027, pedido do usuário)."""
    ps, grafico = utils.preco_setor, components.preco_chart
    _titulo_grafico("Comparar no setor", "toque para adicionar")
    escolhidas = st.pills("Comparar com", opcoes, selection_mode="multi", default=[o for o in opcoes if o == ps.BRENT], key=f"precos_{ticker}",
                          format_func=lambda o: "Brent" if o == ps.BRENT else curto(o), label_visibility="collapsed") or []
    with st.container(horizontal=True, vertical_alignment="center"):
        periodo = st.segmented_control("Período", list(ps.PERIODOS), default="1A", key=f"precos_tempo_{ticker}", label_visibility="collapsed") or "1A"
        dividendos = st.toggle("Com dividendos", value=ticker.endswith(".SA"), key=f"precos_div_{ticker}")
    anos = max(1, ps.PERIODOS[periodo] // 12)
    def buscar(o):
        try:
            return _indice_diario(tela.mercado.BRENT) if o == ps.BRENT else _precos(o, anos)
        except Exception:
            return None
    entram = escolhidas[:ps.MAIS]
    pedida = em_paralelo(buscar, ticker) if anos > 1 or (dividendos and not serie.get("acao")) else None
    outras = {o if o == ps.BRENT else curto(o): p.result() for o, p in [(o, em_paralelo(buscar, o)) for o in entram]}
    propria = pedida.result() if pedida else None
    if not (no_tempo := ps.no_periodo(serie, periodo, propria)):
        st.caption(f"{periodo} não veio agora. Mostrando 1A.")
        periodo, no_tempo = "1A", serie
    c = ps.comparar(no_tempo, curto(ticker), moeda, outras, dividendos, propria, minimo=5)
    if not c:      # sem os dividendos da ação aberta: volta para o preço, e a nota diz
        st.caption("Os dividendos não vieram agora. Mostrando só o preço.")
        c = ps.comparar(no_tempo, curto(ticker), moeda, outras, minimo=5)
    cor = grafico.cores(curto(ticker), [o if o == ps.BRENT else curto(o) for o in opcoes], ps.BRENT)
    st.html(ps.quadros_em_html(c, cor))
    grafico.render_preco_chart(c, cor, dia_a_dia=periodo == "1M")
    if len(escolhidas) > ps.MAIS:
        st.caption(f"Até {ps.MAIS} de cada vez. Tire uma para entrar outra.")
    if c["sem"]:
        st.caption(f"Sem preço desde {c['desde']}: {', '.join(c['sem'])}.")
    st.caption(ps.nota(c).replace("$", r"\$"))


def _proximo_pagamento(ticker: str) -> dict | None:
    """Próximo dividendo da ação aberta. Falha ou data que ainda não chegou: a linha não aparece."""
    try:
        if ticker.endswith(".SA"):
            return utils.agenda.proximo_pagamento(ticker, _hoje_brasilia(), [*utils.novidades._resumos(), *((_noticias_agora() or {}).get("resumos") or [])])
        return utils.agenda.proximo_pagamento(ticker, _hoje_brasilia(), salvo=(_datas_da_lista((ticker,), espera=2) or {}).get(ticker))
    except Exception:
        logging.getLogger("fintai").warning("próximo dividendo de %s não veio", ticker, exc_info=True)
        return None

def _pontos_lpa_grafico(dados: dict) -> list[dict]:
    lpa_anos = dados.get("lpaAnos") or []
    # os anos da janela do PEG (até 5, fonte oficial); sem ela, os 3 anos do card (27/12/2026, pedido do usuário: barras no lugar da lista)
    serie = [a for a in ((dados.get("lynch") or {}).get("pegRealizado") or {}).get("serie") or [] if not a.get("guidance")]
    pontos = [{"ano": str(a["ano"]), "valor": a["lpa"]} for a in serie or lpa_anos if a.get("lpa") is not None]
    guia = dados.get("guidance")
    ano_proj = (guia or {}).get("periodo") or (str(int(lpa_anos[-1]["ano"]) + 1) if lpa_anos else None)
    lpa_ttm = dados.get("lpa")
    lpa_ini = (dados.get("guidanceInicial") or {}).get("lpa")
    if ano_proj and lpa_ini is not None:
        pontos.append({"ano": f"{ano_proj}\nInicial", "valor": lpa_ini})
    if ano_proj and lpa_ttm is not None:
        pontos.append({"ano": f"{ano_proj}\nAtual", "valor": lpa_ttm})
    futuro = (dados.get("lynch") or {}).get("futuro") or {}
    proj = futuro.get("lpaEsteAno")
    # estimativa de 1 ou 2 analistas não vira barra ao lado do lucro real (PETR4, 24/12/2026); o texto do card continua, com o aviso
    if ano_proj and proj is not None and (guia or (futuro.get("analistas") or 0) >= 3):
        pontos.append({"ano": f"{ano_proj}E\n{'Guidance' if guia else 'Projeção'}", "valor": proj})
    return pontos

_NOME_CURTO_COMPARADOR = {"S&P 500": "S&P", "S&P 500 (sem dividendos)": "S&P s/div",
                          "Nasdaq (sem dividendos)": "Nasdaq s/div",
                          "Ibovespa": "Ibov", "Poupança": "Poup."}

def _ret_fmt(v) -> str:
    if v is None:
        return "—"
    return utils.formato.pct(v, 0 if abs(v) >= 100 else 1)

def texto_dividendos(retorno: dict, per: int, moeda: str, reinveste: bool) -> str:
    """Efeito dos dividendos no retorno. Reinvestir se compara com guardar o dinheiro, nunca com o preço puro: a diferença
    para o preço inclui os dividendos já recebidos (26/12/2026: PETR4 dizia 317 pontos; eram 180)."""
    pega = lambda chave: (retorno.get(chave) or [None] * 3)[per]
    total, preco, dinheiro, divs, p_sel = pega("total"), pega("preco"), pega("dinheiro"), pega("dividendos"), retorno["periodos"][per]
    if None in (total, preco, dinheiro, divs):
        return "Retorno com os dividendos reinvestidos em mais ações." if reinveste else "Retorno só do preço, sem os dividendos."
    if divs <= 0:
        return f"Sem dividendos em {p_sel}."
    dif = round(total, 1) - round(dinheiro, 1)
    if reinveste:
        return (f"Em {p_sel}: {_ret_fmt(total)} reinvestindo os dividendos em mais ações e {_ret_fmt(dinheiro)} "
                "guardando o dinheiro, sem reinvestir.")
    lado = f" ({utils.formato.num(abs(dif), 1)} pontos a {'mais' if dif > 0 else 'menos'})" if abs(dif) >= 0.1 else ""
    return (f"Em {p_sel}, a ação pagou {moeda} {utils.formato.num_preco(divs, moeda)} em dividendos. Só preço: {_ret_fmt(preco)}. "
            f"Somando esse dinheiro: {_ret_fmt(dinheiro)}. Reinvestindo: {_ret_fmt(total)}{lado}.")

def _retorno_bloco(dados: dict, ticker: str) -> None:
    st.subheader("Retorno acumulado")
    retorno = dados.get("retorno") or {}
    periodos = retorno.get("periodos") or []
    total = retorno.get("total") or []
    preco = retorno.get("preco") or []
    idx = [i for i in range(len(periodos)) if i < len(total) and total[i] is not None]
    if not idx:
        st.caption("Histórico curto demais para calcular retornos.")
        return
    comparadores = dados.get("comparadores") or {}
    moeda = dados.get("moeda") or ""
    nome_ticker = utils.lista_asia.nome(dados.get("ticker") or ticker)
    key_per, key_rein = f"retorno_per_{ticker}", f"retorno_reinveste_{ticker}"
    st.session_state.setdefault(key_rein, True)
    if key_per not in st.session_state or st.session_state[key_per] not in idx:
        st.session_state[key_per] = idx[0]
    with st.container(horizontal=True, vertical_alignment="center"):
        per = st.segmented_control("Período", options=idx, format_func=lambda i: periodos[i], key=key_per, label_visibility="collapsed")
        reinveste = st.toggle("Reinvestindo dividendos", key=key_rein)
    if per is None:
        per = st.session_state[key_per]
    vals = total if reinveste else preco
    p_sel = periodos[per]
    texto = texto_dividendos(retorno, per, moeda, reinveste)
    if texto:
        st.caption(texto)
    v_sel = vals[per] if per < len(vals) else None
    linhas = [{"nome": nome_ticker, "valor": v_sel, "rotulo": _ret_fmt(v_sel)}]
    for o in comparadores.values():
        v = o.get("v") or []
        vv = v[per] if per < len(v) else None
        linhas.append({"nome": o["curto"] if o is comparadores.get("asia") else _NOME_CURTO_COMPARADOR.get(o.get("nome"), o.get("nome")),
                       "valor": vv, "rotulo": _ret_fmt(vv)})
    linhas[1:] = sorted(linhas[1:], key=lambda l: l["valor"] if l["valor"] is not None else float("inf"))
    components.retorno_chart.render_retorno_chart(linhas)
    def _tem_dado(chave):
        c = comparadores.get(chave)
        return bool(c and any(v is not None for v in c.get("v") or []))
    padrao = dados.get("comparadorPadrao")
    comp_chave = padrao if _tem_dado(padrao) else next((k for k in comparadores if _tem_dado(k)), None)
    comp = comparadores.get(comp_chave) if comp_chave else None
    with st.container(border=True):
        if v_sel is None:
            st.markdown(f"**Retorno acumulado: Dados indisponíveis em {p_sel}**")
        else:
            cab = f"**{nome_ticker}: {_ret_fmt(v_sel)} em {p_sel}**" + ("" if reinveste else " (só preço)")
            comp_v = (comp.get("v") or [None])[per] if comp and per < len(comp.get("v") or []) else None
            if comp is None or comp_v is None:
                st.markdown(f"{cab}  \n{comp.get('nome') if comp else '—'}: Dados indisponíveis")
            else:
                dif = v_sel - comp_v
                casas = 0 if abs(dif) >= 100 else 1
                lado = "acima" if dif >= 0 else "abaixo"
                st.markdown(f"{cab}  \n{comp.get('nome')}: {_ret_fmt(comp_v)} | Diferença: "
                            f"{utils.formato.num(abs(dif), casas)} pontos {lado} "
                            f"{comp.get('artigo', '')}",
                            help=f"Pontos percentuais: {utils.formato.num(v_sel, 1)}% - {utils.formato.num(comp_v, 1)}% = "
                                 f"{utils.formato.num(abs(dif), casas)} pontos. Não é {utils.formato.num(abs(dif), casas)}%.")
                if not reinveste and comp.get("comDividendos"):
                    st.caption(f"O {comp.get('nome')} já inclui dividendos; aqui a ação está só com o preço.")
    renda_fixa = dados.get("rendaFixa") or {}
    linhas_rf = [o for o in renda_fixa.values()
                 if o.get("taxaAno") is not None or any(v is not None for v in (o.get("v") or []))]
    if linhas_rf:
        with st.container(border=True):
            textos_rf = ["**Renda fixa** *[Outro tipo de investimento]*"]
            for o in linhas_rf:
                v = (o.get("v") or [None])[per] if per < len(o.get("v") or []) else None
                taxa = f" ({utils.formato.num(o['taxaAno'])}% a.a. hoje)" if o.get("taxaAno") is not None else ""
                valor_txt = _ret_fmt(v) if v is not None else "Dados indisponíveis"
                textos_rf.append(f"{o.get('nome')}{taxa}: **{valor_txt} em {p_sel}**")
            st.markdown("  \n".join(textos_rf), help="CDI e Selic não são índice de bolsa: por isso ficam fora do gráfico.")
    t3 = total[1] if len(total) > 1 else None
    t5 = total[2] if len(total) > 2 else None
    porque = ""
    if per == 2 and t3 is not None and t5 is not None and t3 > t5:
        queda = abs((1 + t5 / 100) / (1 + t3 / 100) - 1) * 100
        porque = (f"Por que 3 anos ({_ret_fmt(t3)}) rendeu mais que 5 anos ({_ret_fmt(t5)})? Porque "
                  f"entre 5 e 3 anos atrás a ação caiu {utils.formato.num(queda, 0)}%. O ganho veio "
                  f"todo nos últimos 3 anos. ")
    st.caption(f"{porque}Retorno passado não garante retorno futuro.  \nFonte: Yahoo Finance - Dados até {dados.get('data', '')}.")

# o que a cotação viva troca na tela: preço, variação, pré/after e a zona do preço (tela/detalhe.js, "fintai-cotacao")
CAMPOS_COTACAO = ("ticker", "data", "preco", "varDia", "after", "indiceCotacao", "decisao", "faixas", "conservadorFaixa", "simons", "etapas")

@st.fragment(run_every=60)
def cotacao_viva(ticker: str, aberto_em: str, da_biblioteca: bool):
    """Só este pedaço roda a cada 60 s. Pregão novo (ou o Yahoo voltou): aí sim a tela inteira é refeita, uma vez."""
    dados = dados_da_tela(ticker)
    if not dados.get("soBiblioteca"):       # Yahoo fora do ar: fica a última cotação que chegou
        if da_biblioteca or dados["data"] != aberto_em:
            st.rerun()
        dados = com_fora_do_pregao(ticker, dados)
        tela_cotacao(data={"cotacao": {k: dados.get(k) for k in CAMPOS_COTACAO}, "estudo": tela.estudo_visual.cotacao_viva(dados)}, key=f"tela_cotacao_{ticker}")

def preco_sem_o_ultimo_pregao(ticker: str, data: str, agora) -> bool:
    """O preço da tela é de antes do último dia útil já encerrado na bolsa (só B3 e EUA)."""
    fuso = utils.guardados.fuso_da_bolsa(ticker)
    return bool(fuso) and dt.datetime.strptime(data, "%d/%m/%Y").date() < utils.fechamentos.ultimo_dia_util_fechado(fuso, agora)

@st.fragment
def painel(ticker: str):
    # o clique em "Salvar na lista" só reroda este fragmento: grava o cookie aqui também
    gravar_cookie_pendente()
    with st.spinner(f"Buscando {ticker}..."):
        try:
            dados = dados_da_tela(ticker)
        except Exception as e:      # dentro do fragmento, o erro que sobe vira um bloco de código na tela da pessoa
            logging.getLogger("fintai").warning("%s não abriu", ticker, exc_info=True)
            st.warning(f"Não encontrei dados para {curto(ticker)}. Confira o código ou tente de novo em instantes."
                       if isinstance(e, ValueError) else f"Não consegui carregar {curto(ticker)} agora. Tente de novo em instantes.")
            return
    barra_de_acoes(ticker)
    if dados.get("soBiblioteca"):
        st.info(f"O Yahoo Finance não respondeu agora. Preço de fechamento salvo em {dados['data']}.",
                icon=":material/history:")
    elif preco_sem_o_ultimo_pregao(ticker, dados["data"], dt.datetime.now(dt.timezone.utc)):
        st.info(f"Preço de {dados['data']}. O Yahoo Finance ainda não enviou um pregão mais novo (pode ter sido feriado).",
                icon=":material/history:")
    if dados.get("numerosSalvosEm"):
        st.caption(f"Parte dos números foi salva em {dados['numerosSalvosEm']}. O Yahoo Finance não respondeu agora.")
    aviso = aviso_guidance_pendente(ticker)
    if aviso:
        dados = {**dados, "avisoGuidanceAnual": aviso}
    tela_detalhe(data={"dados": {**com_fora_do_pregao(ticker, dados), "apelido": utils.lista_asia.ACOES.get(ticker, [None])[0]}}, key=f"tela_{ticker}")
    pontos_lpa = _pontos_lpa_grafico(dados)
    if pontos_lpa:
        with st.container(key=f"lpa_evolucao_bloco_{curto(ticker)}"):
            _titulo_grafico("Ano a ano", f"lucro por ação ({dados['moeda']})")
            components.lpa_chart.render_lpa_chart(pontos_lpa)
    lpa_tri, receita_tri, unidade = components.lpa_chart.pontos_por_trimestre(dados)
    if lpa_tri:
        with st.container(key=f"trimestres_bloco_{curto(ticker)}"):
            _titulo_grafico("Trimestre a trimestre", f"lucro por ação ({dados['moeda']})")
            components.lpa_chart.render_lpa_chart(lpa_tri)
            if receita_tri:
                _titulo_grafico("Receita", f"por trimestre ({dados['moeda']} {unidade})")
                components.lpa_chart.render_lpa_chart(receita_tri)
            lynch = dados.get("lynch") or {}
            if lynch.get("trimestreFim") and lynch.get("trimestreFonte"):
                st.caption(f"Último trimestre: até {lynch['trimestreFim']}. Fonte: {lynch['trimestreFonte']}.")
    if setor := _mesmo_setor(ticker, dados):
        with st.container(key=f"setor_bloco_{curto(ticker)}"):
            _titulo_grafico("Mesmo setor", setor["setor"])
            st.html(utils.setores.em_html(setor))
    serie = (dados.get("series") or {}).get("1a")
    if (pares := utils.preco_setor.opcoes(ticker)) and utils.preco_setor.comparar(serie, ticker, "", {}):
        with st.container(key=f"precos_bloco_{curto(ticker)}"):
            preco_com_o_setor(ticker, serie, dados["moeda"], pares)
    por_ano = dados.get("dividendosAno") or []
    if por_ano:
        with st.container(key=f"dividendos_bloco_{curto(ticker)}"):
            _titulo_grafico("Dividendos", f"por ação, em cada ano ({dados['moeda']})")
            components.lpa_chart.render_lpa_chart([{"ano": f"{p['ano']}\naté hoje" if p["emCurso"] else str(p["ano"]), "valor": p["valor"]} for p in por_ano])
            if lista := utils.agenda.dividendos_em_html(dados.get("ultimosDividendos") or [], _proximo_pagamento(ticker), dados["moeda"]):
                st.html(lista)
    tela_detalhe_fundo(data={"dados": dados}, key=f"tela_fundo_{ticker}")
    with st.container(key=f"retorno_bloco_{curto(ticker)}"):
        _retorno_bloco(dados, ticker)
    cotacao_viva(ticker, dados["data"], bool(dados.get("soBiblioteca")))

def _zona_comparativo(p: dict, preco: float | None = None) -> str:
    """Zona em que o preço está, a mesma do badge do Conservador: Faixa de preço (âncora de 1 ano) ou, sem 1 ano de
    histórico, a Faixa de 52 semanas. `preco`: o de agora, com os mesmos limites."""
    faixa = p.get("conservadorFaixa") or {}
    if preco is not None and faixa.get("oportunidadeAte") is not None and faixa.get("caroAcima") is not None:
        return "Faixa inferior" if preco <= faixa["oportunidadeAte"] else "Faixa superior" if preco > faixa["caroAcima"] else "Zona neutra"
    return (faixa.get("decisao") or p["decisao"])["zona"]


def _no_dia(p: dict, preco: float | None, data) -> float | None:
    """Variação do dia em %, na mesma base do card da ação: o fechamento anterior, sem descontar provento (a do Yahoo desconta: RENT3 em
    29/12/2026 daria +2,2% na lista e +0,4% no card)."""
    if preco is None or not p.get("preco"):
        return None
    if data is not None and p.get("data") and data > dt.datetime.strptime(p["data"], "%d/%m/%Y").date():
        base = p["preco"]                       # pregão novo: o preço do pacote é o fechamento anterior
    elif p.get("varDia") is None:
        return None
    else:
        base = p["preco"] / (1 + p["varDia"] / 100)
    return (preco / base - 1) * 100


def _registro_da_noite(espera: float = 0) -> dict:
    """O que o robô da noite gravou de cada ação no último fechamento (utils/previa.py), pedido assim que o app abre."""
    hoje = dt.datetime.now(utils.fetch_guidance.BRASILIA).date()
    return _segundo_plano(VERSAO_CALCULO).ler("registro", lambda: utils.previa.buscar(hoje), serve=bool, espera=espera, validade=3 * 3600) or {}


def _linhas_previas(tickers: list[str], cotacoes: dict) -> tuple[dict[str, dict], str]:
    """Linhas do Comparativo com o último fechamento gravado e o preço de agora, para a lista abrir preenchida; e o dia desse fechamento."""
    try:
        salvas = _registro_da_noite(espera=1.5)
        pacotes = {t: utils.previa.pacote(t, salvas.get(t), cotacoes.get(t) or {}, _hoje_brasilia()) for t in tickers}
        linhas = {}
        for t, p in pacotes.items():
            if p:
                vivo = {k: v for k, v in _ao_vivo(p, cotacoes.get(t) or {}).items() if k != "DY %"}
                linhas[t] = {"Ticker": t, "Etapas": p["etapas"], **vivo, "No dia": vivo["No dia"] if p["vespera"] else None,
                             "Âncora": p["conservadorFaixa"].get("ancora1a"), "P/L": p["pl"], "_prejuizo": p["prejuizo"]}
        return linhas, utils.previa.fechamento(pacotes.values())
    except Exception:  # noqa: BLE001 - é só o adiantamento: sem ele, a lista enche como antes
        logging.getLogger("fintai").warning("prévia da lista não veio", exc_info=True)
        return {}, ""


def _ao_vivo(p: dict, cot: dict) -> dict:
    """O que muda na linha do Comparativo com a cotação de agora. `p` pode ser só o pedaço do pacote guardado na linha (CAMPOS_AO_VIVO)."""
    preco = _preco_comparativo(p, cot)
    nova = not cot.get("erro", True) and preco == cot.get("preco")
    after = tela.dados.fora_do_pregao(cot["bruta"], preco, cot["data"]) if nova and not p["ticker"].endswith(".SA") else p.get("after")
    return {"Preço": preco, "No dia": _no_dia(p, preco, cot.get("data") if nova else None), "_bolsa": tela.mercado.bolsa(cot, pd.Timestamp.now("UTC")) if nova else None,
            "Fora do pregão": _fora_do_pregao_comparativo({"after": after}), "_variacao_fora": (after or {}).get("variacao"), "_after": after,
            "Zona": _zona_comparativo(p, preco), "DY %": p["dividendo"] / preco * 100 if p.get("dividendo") is not None and preco else None}


def _preco_comparativo(p: dict, cot: dict) -> float | None:
    """Cotação do lote só se for do mesmo pregão do card (ou mais nova): depois do fechamento nos EUA o lote
    vem com o dia vazio e devolveria o preço do pregão anterior (ver calculos.completar_ultimo_pregao)."""
    if cot.get("erro", True) or cot.get("preco") is None:
        return p["preco"]
    data = cot.get("data")
    if data is not None and p.get("data") and data < dt.datetime.strptime(p["data"], "%d/%m/%Y").date():
        return p["preco"]
    return cot["preco"]


def _fora_do_pregao_comparativo(p: dict) -> str | None:
    """Texto da coluna "Fora do pregão" (pré-mercado ou after, só EUA): a mesma leitura do card, nunca recalculada."""
    a = p.get("after")
    if not a:
        return None
    numero = lambda v, sinal="": f"{v:{sinal},.2f}".translate(str.maketrans(",.", ".,"))
    return f"{'Pré' if a['tipo'] == 'pre' else 'After'} {numero(a['preco'])} ({numero(a['variacao'], '+')}%)"


CAMPOS_AO_VIVO = ("preco", "varDia", "data", "after", "dividendo", "conservadorFaixa", "decisao")

# largura fixa em px (título ou maior valor): a automática do Streamlit sobra no celular (print do usuário, 23/12/2026)
# Ticker até Âncora somam 424: cabem no iPhone de 440 pontos com a margem de 8 (29/12/2026, pedido do usuário: "para a âncora aparecer na tela")
LARGURA_COLUNA = {"Ticker": 83, "Etapas": 56, "Preço": 57, "No dia": 74, "Zona": 94, "Âncora": 60, "Média 200d": 84, "P/L": 72, "P/L real": 72, "Lucro a.a. %": 86, "Nº de ações": 88,
                  "DY %": 50, "Ret. 1a %": 72, "Ret. 3a %": 72, "Ret. 5a %": 72}

LARGURA_TICKER_ASIA = 108      # nome da empresa no lugar do código


def _largura_do_texto(texto: str) -> int:
    """Pontos que o texto ocupa numa célula, com a margem dela (30/12/2026: o preço em wons e o fim do "After" saíam cortados)."""
    return round(sum(3.8 if c in ".,() " else 7.6 for c in texto)) + 18


def _largura_do_numero(coluna: str, valores) -> int:
    """A da tabela; cresce só quando a lista tem um número que não cabe nela, a partir de 10.000."""
    maior = max((abs(v) for v in valores if v is not None and v == v and abs(v) != float("inf")), default=0)
    return max(LARGURA_COLUNA[coluna], _largura_do_texto(f"{maior:,.2f}")) if maior >= 10_000 else LARGURA_COLUNA[coluna]


def _crescimento_comparativo(p: dict) -> float | None:
    """O mesmo "Crescimento ao ano" do lucro por ação do modo Crescimento (LPA anual oficial), nunca recalculado."""
    return ((p.get("lynch") or {}).get("pegRealizado") or {}).get("crescimento")


def _acoes_comparativo(p: dict) -> float | None:
    """O mesmo número do card "Ações em circulação" dos Indicadores: o do LPA contábil ou, sem ele, o da fonte oficial."""
    fixos = p.get("dadosFixos") or {}
    return p["acoes"] if p.get("acoes") is not None else fixos.get("acoesTotal") if fixos.get("status") == "ok" else None


def _quantidade(v: float) -> str:
    """5570000000 -> "5,57 bi", como o `qtd()` da tela."""
    for limite, sufixo in ((1e12, " tri"), (1e9, " bi"), (1e6, " mi")):
        if abs(v) >= limite:
            return f"{v / limite:.2f}".replace(".", ",") + sufixo
    return f"{v:,.0f}".replace(",", ".")


def _tabela_comparativo(linhas: list[dict], sem_after: float = float("inf")):
    """Tabela do Comparativo. "Fora do pregão" guarda a variação em % e MOSTRA o texto do card, linha a linha:
    tocar no título da coluna ordena pela alta/queda (guardada como texto, a ordem saía por letra).
    `sem_after`: valor de quem não tem after, para ficar no fim (vazio, a tabela trataria como 0%): +inf na ordem que sobe, -inf na que desce."""
    df = pd.DataFrame(linhas).set_index("Ticker")
    coluna, textos = "Fora do pregão", {}
    if coluna in df:
        textos = df[coluna].dropna().to_dict()
        if textos:
            df[coluna] = pd.to_numeric(df["_variacao_fora"]).astype(float).fillna(sem_after)
            textos = {t: textos.get(t, "—") for t in df.index}
        else:
            df = df.drop(columns=coluna)   # só B3 na lista: a coluna não aparece vazia
    if "Lucro a.a. %" in df and df["Lucro a.a. %"].isna().all():
        df = df.drop(columns="Lucro a.a. %")   # nenhuma ação da lista com histórico anual oficial
    if "Nº de ações" in df:
        df["Nº de ações"] = pd.to_numeric(df["Nº de ações"])
        if df["Nº de ações"].isna().all():
            df = df.drop(columns="Nº de ações")
    bolsas = df["_bolsa"].dropna().to_dict() if "_bolsa" in df else {}      # a bolinha vai junto do ticker, e a hora, na nota embaixo da tabela
    prejuizo = list(df.index[df["_prejuizo"].eq(True)]) if "_prejuizo" in df else []
    sem_dado = list(df.index[df["_sem_dado"].eq(True)]) if "_sem_dado" in df else []
    # P/L sem o ganho extra (29/12/2026, tela.dados.pl_limpo) em coluna própria: embaixo do oficial, dobrava a altura de todas as linhas
    extras = df["_pl_extra"].dropna().to_dict() if "_pl_extra" in df else {}
    df.attrs["bolsas"] = bolsas
    df.attrs["fora"] = list(textos.values())      # a largura da coluna sai do texto mais longo
    df = df.drop(columns=["_pl_extra", "_bolsa", "_variacao_fora", "_after", "_vivo", "_erro", "_prejuizo", "_sem_dado", "_ordem"], errors="ignore").rename_axis(None)
    if prejuizo:       # sem P/L; o infinito só segura a célula (vazia, o Streamlit ignora o texto) e fica depois do maior P/L ao ordenar
        df["P/L"] = pd.to_numeric(df["P/L"])
        df.loc[prejuizo, "P/L"] = float("inf")
    if extras:         # quem não tem ganho extra mostra "—"; o infinito é só para ficar no fim ao ordenar (vazia, a tabela trataria como 0)
        df.insert(df.columns.get_loc("P/L") + 1, "P/L real", [float(extras.get(t, "inf")) for t in df.index])
    # coluna comum: o Streamlit não avisa o toque no índice. Guarda a posição pelo Estudo (1 = passou em mais etapas) e MOSTRA o ticker:
    # tocar no título ordena por ela (27/12/2026, pedido do usuário); ação que não abriu fica no fim
    ordem = tela.estudo.ordenar({linha["Ticker"]: linha["_ordem"] for linha in linhas if "_ordem" in linha})
    ordem += [linha["Ticker"] for linha in linhas if "_ordem" not in linha]
    asia = utils.lista_asia.so_asia(df.index)
    if asia:          # sem etapas para ordenar: vale a ordem da lista
        ordem = [t for t in utils.lista_asia.ACOES if t in df.index]
        df["País"] = [utils.lista_asia.ACOES[t][1] for t in df.index]
    df.insert(0, "Ticker", df.index.map({t: n for n, t in enumerate(ordem, 1)}))
    if asia:
        df = df[[c for c in utils.lista_asia.COLUNAS if c in df]]
    tabela = df.style.format(precision=2, na_rep="—", decimal=",", thousands=".")
    for ticker in df.index:
        tabela = tabela.format(lambda _, texto=tela.mercado.com_bolinha(utils.lista_asia.nome(ticker), bolsas.get(ticker)): texto, subset=pd.IndexSlice[[ticker], ["Ticker"]])
        if asia:
            tabela = tabela.format(lambda v, t=ticker: utils.lista_asia.preco(t, v), subset=pd.IndexSlice[[ticker], ["Preço"]], na_rep="—")
    if "Etapas" in df:          # a contagem do Estudo, com a mesma cor de lá (28/12/2026, pedido do usuário)
        tabela = tabela.format(lambda v: f"{v:.0f} de 3", subset=["Etapas"], na_rep="—").map(
            lambda v: "color: #34d399" if v == 3 else "color: #fbbf24" if v == 2 else "", subset=["Etapas"])
        if sem_dado:            # falta o balanço da 1ª etapa: "0 de 3" parecia reprovação (29/12/2026)
            tabela = tabela.format(lambda _: "—", subset=pd.IndexSlice[sem_dado, ["Etapas"]])
    if "No dia" in df:          # subindo ou caindo, com a cor e a seta do topo da ação (29/12/2026, pedido do usuário)
        cor = lambda v: "" if pd.isna(v) or abs(v) < 0.005 else "color: #34d399" if v > 0 else "color: #f87171"
        tabela = tabela.format(lambda v: ("▲ " if v >= 0.005 else "▼ " if v <= -0.005 else "") + f"{abs(v):.2f}%".replace(".", ","), subset=["No dia"], na_rep="—").map(cor, subset=["No dia"])
    if "Nº de ações" in df:
        tabela = tabela.format(_quantidade, subset=["Nº de ações"], na_rep="—")
    for ticker, texto in textos.items():
        tabela = tabela.format(lambda _, texto=texto: texto, subset=pd.IndexSlice[[ticker], [coluna]])
    if extras and not asia:
        tabela = tabela.format(lambda v: "—" if v == float("inf") else f"{v:.2f}".replace(".", ","), subset=["P/L real"])
    if prejuizo and not asia:
        tabela = tabela.format(lambda _: "prejuízo", subset=pd.IndexSlice[prejuizo, ["P/L"]])
    return tabela


def _ticker_tocado(selecao: dict, tickers: list[str]) -> str | None:
    """Ticker da célula tocada, só quando o toque foi na coluna Ticker (a linha vem na ordem original, não na da tela)."""
    celulas = selecao.get("cells") or []
    if not celulas:
        return None
    linha, coluna = celulas[0]
    return tickers[linha] if coluna == "Ticker" and linha < len(tickers) else None


def _tabela_que_abre(tabela, colunas: dict, chave: str, sem_after: list[str]):
    """Tabela em que tocar no ticker abre a ação."""
    tickers = list(tabela.data.index)

    def tocou():
        ticker = _ticker_tocado(st.session_state[chave]["selection"], tickers)
        if ticker:
            st.session_state["_aba_tocada"] = {"ticker": ticker, "vez": time.time()}

    def fora_virou():
        if direcao := st.session_state[f"abrir_aba_{chave}"].get("fora"):
            st.session_state["_fora_desce"] = direcao == "desce"

    # height="content": todas as linhas à vista (até MAX_TICKERS); o padrão do Streamlit corta em 10 (27/12/2026, pedido do usuário)
    st.dataframe(tabela, width="content", height="content", column_config=colunas, placeholder="—", hide_index=True,
                 key=chave, on_select=tocou, selection_mode="single-cell")
    if nota := " ".join(filter(None, (tela.mercado.nota_bolsa(tabela.data.attrs.get("bolsas") or {}), "P/L real: sem ganhos extras do lucro (valor aproximado)." if "P/L real" in tabela.data else ""))):
        st.caption(nota)
    # posição pelo Estudo -> ação, e a ordem da lista: com isso a fila do Estudo segue a ordem que estiver na tabela
    ordem = {"ordem": [curto(t) for t in tabela.data["Ticker"].sort_values().index], "lista": [curto(t) for t in tickers],
             "semAfter": [curto(t) for t in sem_after], "foraDesce": st.session_state.get("_fora_desce", False),
             "larguraTicker": colunas["Ticker"].get("width")}
    abrir_aba(data={**st.session_state.get("_aba_tocada", {}), **ordem}, key=f"abrir_aba_{chave}", on_fora_change=fora_virou)


def _colunas_comparativo(tabela) -> dict:
    colunas = {c: st.column_config.Column(alignment="center") for c in tabela.data.columns}
    colunas["Ticker"] = st.column_config.Column(
        "Ticker ↕", help="Toque no título para ordenar pelo Estudo: mais etapas atendidas primeiro. Toque num ticker para abrir a ação.",
        width=LARGURA_COLUNA["Ticker"] if all(len(curto(t)) <= 7 for t in tabela.data.index) else None, alignment="center", pinned=True)      # cabe a bolinha com o ticker
    colunas["Fora do pregão"] = st.column_config.Column(
        "Fora do pregão ↕", help="Toque no título para ordenar pela alta ou queda.", alignment="center",
        width=max([132, *map(_largura_do_texto, tabela.data.attrs.get("fora", ()))]))      # 132: cabe o título
    colunas["No dia"] = st.column_config.Column("No dia ↕", help="Quanto o preço subiu ou caiu no pregão, sobre o fechamento anterior. Toque no título para ordenar.",
                                                width=LARGURA_COLUNA["No dia"], alignment="center")
    for coluna, ajuda in (("Etapas", "Quantas das 3 etapas do Estudo a ação passou. Traço: falta o balanço oficial da 1ª etapa. Os detalhes ficam na aba Estudo."),
                          ("Âncora", "Preço médio de 1 ano: a base da Faixa de preço."),
                          ("Média 200d", "Preço médio dos últimos 200 pregões.")):
        colunas[coluna] = st.column_config.Column(help=ajuda, width=_largura_do_numero(coluna, tabela.data.get(coluna, ())), alignment="center")
    colunas["Lucro a.a. %"] = st.column_config.Column(
        help="Crescimento ao ano do lucro por ação, nos anos fiscais oficiais (SEC ou CVM): o mesmo do modo Crescimento. "
             "Período e avisos ficam lá.", width=LARGURA_COLUNA["Lucro a.a. %"], alignment="center")
    colunas["Nº de ações"] = st.column_config.Column(
        help="Ações em circulação da empresa: o mesmo número dos Indicadores.", width=LARGURA_COLUNA["Nº de ações"], alignment="center")
    for coluna in ("Preço", "Zona", "P/L", "DY %", "Ret. 1a %", "Ret. 3a %", "Ret. 5a %"):
        largura = _largura_do_numero(coluna, tabela.data.get(coluna, ())) if coluna == "Preço" else LARGURA_COLUNA[coluna]
        colunas[coluna] = st.column_config.Column(width=largura, alignment="center")
    if "P/L real" in colunas:
        colunas["P/L real"] = st.column_config.Column(help="P/L sem os ganhos extras do lucro (valor aproximado). \"—\": sem ganho extra marcado.",
                                                      width=LARGURA_COLUNA["P/L real"], alignment="center")
    if "País" in tabela.data:
        colunas["Ticker"] = st.column_config.Column("Ticker ↕", help="Toque no nome para abrir a ação.", width=LARGURA_TICKER_ASIA, alignment="center", pinned=True)
        colunas["Preço"] = st.column_config.Column(help="Na moeda da bolsa de cada ação.", width=98, alignment="center")
    return colunas


def mostrar_carregando(tickers: list[str], linhas: dict[str, dict], cotacoes: dict, previas: dict[str, dict] | None = None) -> None:
    """A mesma tabela enquanto as ações chegam (29/12/2026, pedido do usuário: "conforme vai carregando vai subindo a lista"): todas aparecem na
    hora com o preço, que vem numa consulta só, e cada linha se completa quando a ação termina. "…" é o que ainda não chegou; "—", o que não existe.
    `previas`: linha do último fechamento, até a ação terminar (30/12/2026)."""
    linhas = {**(previas or {}), **linhas}
    vazia, agora = dict.fromkeys(("Etapas", "Preço", "No dia", "Zona")), pd.Timestamp.now("UTC")
    tabela = _tabela_comparativo([{k: v for k, v in linhas[t].items() if k != "_estudo"} if t in linhas else
                                  {"Ticker": t, **vazia, "Preço": (cotacoes.get(t) or {}).get("preco"), "_bolsa": tela.mercado.bolsa(cotacoes.get(t) or {}, agora)} for t in tickers])
    if "Fora do pregão" in tabela.data:
        tabela = tabela.format(lambda _: "…", subset=pd.IndexSlice[[t for t in tickers if t not in linhas], ["Fora do pregão"]])
    st.dataframe(tabela, width="content", height="content", column_config=_colunas_comparativo(tabela), placeholder="…", hide_index=True)


@st.fragment(run_every=60)
def mostrar_comparativo(linhas: list[dict]):
    """Só a tabela reage ao toque e se renova a cada 60 s: a página não é refeita. Preço que muda de zona (ou o dividendo que cruza a marca)
    pode mudar as Etapas e o Estudo: aí sim, tudo é refeito uma vez, com o mesmo preço."""
    cotacoes, novas = get_cotacoes([linha["Ticker"] for linha in linhas]), []
    for linha in linhas:
        vivo = _ao_vivo(linha["_vivo"], cotacoes.get(linha["Ticker"], {})) if "_vivo" in linha else {}
        marca = lambda d: (d["Zona"], (d["DY %"] or 0) >= tela.estudo.MARCA_DIVIDENDO)
        if vivo and marca(vivo) != marca(linha):
            st.rerun()
        novas.append({**linha, **vivo})
    linhas = novas
    if faixa := _faixa_do_mercado([linha["Ticker"] for linha in linhas], cotacoes):
        mostrar_mercado(faixa)
    tabela = _tabela_comparativo(linhas, float("-inf" if st.session_state.get("_fora_desce") else "inf"))
    colunas = _colunas_comparativo(tabela)
    # "Desfazer" muda a chave: a tabela nasce de novo, sem ordenação nenhuma, na ordem da lista
    _tabela_que_abre(tabela, colunas, f"comparativo_{st.session_state.get('_vez_da_tabela', 0)}",
                     [linha["Ticker"] for linha in linhas if pd.isna(linha.get("_variacao_fora"))])


@st.cache_resource
def _juros_do_dia() -> dict:
    return {}

@st.cache_data(ttl=1800, show_spinner=False)
def _juros_eua() -> dict:
    """Parte que falhou agora usa a última lida no mesmo dia."""
    agora, guardado = dt.datetime.now(dt.timezone.utc), _juros_do_dia()
    novo = {k: v for k, v in utils.juros_eua.quadro(agora).items() if v}
    if guardado.get("dia") != agora.date():
        guardado.clear()
    guardado.update(novo, dia=agora.date())
    return {k: v for k, v in guardado.items() if k != "dia"}

def _juros_br_do_dia() -> dict | None:
    """Guardado por 1 hora; resposta incompleta é pedida de novo em 1 minuto."""
    hoje = pd.Timestamp.now("America/Sao_Paulo").tz_localize(None).normalize()
    return _segundo_plano(VERSAO_CALCULO).ler("juros", lambda: utils.juros_br.quadro(hoje), serve=utils.juros_br.completo)

def _com_juros(estudos: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """Juros do país no fim de quem chegou às barras da entrada; busca só se houver alguém. Demorou ou falhou: sai sem o bloco e, com a
    resposta já guardada, ele entra na próxima volta do painel."""
    paises = {bool(a.get("brasil")) for _, a in estudos if any("regua" in q or "barra" in q for itens in (a.get("quadros") or {}).values() for q in itens)}
    pedidos, juros = {br: em_paralelo(_juros_br_do_dia if br else _juros_eua) for br in paises}, {}
    for br, pedido in pedidos.items():
        try:
            juros[br] = pedido.result(timeout=5)
        except Exception:  # noqa: BLE001, S112 - o Estudo nunca espera nem cai por causa dos juros
            continue
    return [(t, {**a, "juros": None if a.get("fora") else juros.get(bool(a.get("brasil")))}) for t, a in estudos]

def avaliar_com_quadros(p: dict) -> dict:
    a = tela.estudo.avaliar(p)
    return {**a, "quadros": tela.estudo_visual.quadros(p, a["criterios"]), "notas": tela.estudo_visual.notas(p, a["criterios"]), "informa": tela.estudo_visual.informa(p)}


def _novidades_do_dia(espera: float = 0) -> dict | None:
    """Etapas do último pregão e documentos da CVM: iguais para todos, guardados por 3 horas e pedidos assim que o app abre."""
    hoje = dt.datetime.now(utils.fetch_guidance.BRASILIA).date()
    return _segundo_plano(VERSAO_CALCULO).ler("novidades", lambda: utils.novidades.buscar(hoje), serve=utils.novidades.completo, espera=espera, validade=3 * 3600)

def _noticias_agora(espera: float = 0) -> dict | None:
    """Documentos do dia e resumos novos (coletor do n8n), guardados por 15 minutos para todos."""
    url = utils.acesso.endereco_noticias(st.secrets)
    return _segundo_plano(VERSAO_CALCULO).ler("noticias", lambda: utils.novidades.buscar_agora(url), serve=lambda r: bool(r["documentos"] or not url),
                                             espera=espera, validade=900)

def mostrar_novidades(lugar, tickers: list[str], espera: float = 0) -> bool:
    """O que mudou nas ações da lista da pessoa (utils/novidades.py). Sem nada, não aparece; falha nunca derruba a lista.
    Falso: os documentos da CVM ainda estão chegando, e o fim da página tenta de novo no mesmo lugar."""
    try:
        momento = dt.datetime.now(utils.fetch_guidance.BRASILIA)
        base, agora = _novidades_do_dia(espera), _noticias_agora(espera)
        itens = utils.novidades.da_lista(tickers, base, momento.date(), agora=agora)
    except Exception:
        logging.getLogger("fintai").warning("novidades da lista não vieram", exc_info=True)
        return True
    if itens:
        with lugar.popover(f"Notícias ({len(itens)})"):
            st.html(utils.novidades.em_html(itens))
    return bool(base and utils.novidades.completo(base) and agora is not None)

def _datas_da_lista(tickers: tuple[str, ...], espera: float = 0) -> dict | None:
    """Balanço e pagamento que o robô da noite salvou, por ação. Guardado por 3 horas; ação que falhou fica sem data."""
    def uma(t: str) -> dict:
        try:
            return utils.numeros_yahoo.datas_salvas(numeros_salvos(t), _hoje_brasilia())
        except Exception:  # noqa: BLE001
            return {}
    def todas() -> dict:
        with cf.ThreadPoolExecutor(6) as ex:
            return dict(zip(tickers, ex.map(uma, tickers)))
    return _segundo_plano(VERSAO_CALCULO).ler(f"agenda {','.join(tickers)}", todas, serve=lambda r: any(r.values()), espera=espera, validade=3 * 3600)

def mostrar_agenda(lugar, tickers: list[str], espera: float = 0) -> bool:
    """O que vem por aí nas ações da lista da pessoa (utils/agenda.py). Falso: as datas salvas ainda estão chegando."""
    try:
        salvos, agora = _datas_da_lista(tuple(tickers), espera), _noticias_agora(espera)
        resumos = [*utils.novidades._resumos(), *((agora or {}).get("resumos") or [])]
        itens = utils.agenda.da_lista(tickers, _hoje_brasilia(), resumos, salvos)
    except Exception:
        logging.getLogger("fintai").warning("agenda da lista não veio", exc_info=True)
        return True
    pronta = salvos is not None and agora is not None
    if itens and (pronta or espera):      # pela metade, não: a pessoa abriria sem as datas das ações dela
        with lugar.popover("Agenda"):
            st.html(utils.agenda.em_html(itens))
    return pronta

def _avisos_do_aparelho() -> str:
    return st.session_state.get("_avisos", _cookies.get(utils.avisos.COOKIE) or "")


def avisos_seguem_a_lista(url: str, lista: list[str]) -> None:
    """Lista mudou: o n8n fica com a nova. Uma tentativa por lista em cada visita."""
    valor = _avisos_do_aparelho()
    if not utils.avisos.mudou(valor, lista) or st.session_state.get("_avisos_tentou") == lista:
        return
    st.session_state["_avisos_tentou"] = list(lista)
    codigo = utils.avisos.ler_cartao(valor)[0]
    if utils.avisos.trocar_lista(url, codigo, lista):
        _guardar_avisos(utils.avisos.cartao(codigo, lista))


@st.fragment
def mostrar_avisos(url: str, lista: list[str]) -> None:
    """Avisos por e-mail (utils/avisos.py): só esta janela reage, a lista não é refeita."""
    gravar_avisos_pendentes()
    if ligado := utils.avisos.ler_cartao(_avisos_do_aparelho()):
        st.markdown("**Avisos por e-mail ligados**  \nUm resumo no começo da noite quando sair documento da sua lista. Sem novidade, sem e-mail.")
        st.caption(utils.avisos.so_datas(lista) or "Mudou a sua lista? O aviso acompanha.")
        if st.button("Cancelar os avisos", key="avisos_desligar"):
            if utils.avisos.desligar(url, ligado[0]):
                _guardar_avisos("")
                st.rerun(scope="fragment")
            st.error("Não deu certo agora. Tente de novo em alguns minutos.")
        return
    with st.form("avisos_form", border=False):
        st.markdown("**Receba os documentos da sua lista por e-mail**  \nUm resumo por dia útil, no começo da noite. Sem novidade, sem e-mail.")
        if nota := utils.avisos.so_datas(lista):
            st.caption(nota)
        email = st.text_input("E-mail", autocomplete="email", max_chars=120)
        aceite = st.checkbox("Aceito que o FINTAI guarde meu e-mail e a minha lista para enviar os avisos.")
        enviou = st.form_submit_button("Ligar avisos", type="primary", width="stretch")
    if not enviou:
        return
    if falta := utils.avisos.conferir(email, aceite, lista):
        st.error(falta)
        return
    with st.spinner("Ligando..."):
        codigo = utils.avisos.ligar(url, email, lista, st.context.url.split("?")[0])
    if not codigo:
        st.error("Não deu certo agora. Tente de novo em alguns minutos.")
        return
    _guardar_avisos(utils.avisos.cartao(codigo, lista))
    st.rerun(scope="fragment")


def mostrar_fatos_relevantes() -> None:
    """Tela inicial, por último: os de todas as empresas acompanhadas (30/12/2026, pedido do usuário). Sem nada, não aparece."""
    try:
        itens = utils.novidades.fatos(_noticias_agora(espera=8), _hoje_brasilia())
    except Exception:
        logging.getLogger("fintai").warning("fatos relevantes não vieram", exc_info=True)
        return
    if itens:
        with st.container(key="fatos_relevantes"):
            st.html(utils.novidades.fatos_em_html(itens))
            rolar(key="rolar")

def mostrar_estudo(estudos: list[tuple[str, dict]]):
    """Aba Estudo: até que etapa do funil a ação chega (tela/estudo.py), uma por vez; a lista fica só no Comparativo (27/12/2026, pedido do
    usuário). Todas vêm prontas e a da ação aberta aparece (html[data-fintai-estudo]). Só fatos; nunca sinal."""
    if not estudos:
        st.caption("Dados indisponíveis")
        return
    st.html(tela.estudo_visual.CSS)
    with st.container(key="fila_estudo"):
        st.html(tela.estudo_visual.pagina(estudos))
        if len(estudos) > 1:      # só a lista salva, na ordem dela, tem ordem para guardar
            arrastar_fila(data={"ativo": [t for t, _ in estudos] == st.session_state["lista"], "nomes": [curto(t) for t, _ in estudos]}, key="arrastar_fila", on_ordem_change=fila_mudou)
    with st.expander("Como ler o Estudo"):
        st.markdown("Quem não passa numa etapa para nela; as seguintes ficam como “Não avaliada” e os números delas só informam. ✓\\* = atendida com ressalva (ganho pontual no lucro ou inadimplência em alta).\n\n"
                    "1. **Crescimento:** sem prejuízo e, no último trimestre, lucro 10% ou mais e receita 5% ou mais acima de um ano antes. Banco e seguradora: só o lucro, 5% ou mais. O PEG só informa. “Salto no lucro” (mais de 300%) é um aviso: a base de comparação pode ter sido baixa.\n"
                    "**Nos EUA**, a 2ª etapa é o Conservador e a 3ª, o Quantitativo. **No Brasil**, a 2ª é o Quantitativo e a 3ª, os Dividendos; o Conservador só informa.\n\n"
                    "**Conservador:** preço na Faixa inferior.\n\n"
                    "**Quantitativo:** a ação e o índice na entrada. A da ação é a média das quedas mais fundas dela contra o índice em 12 meses (nos EUA, sempre dentro da Faixa inferior; no Brasil, contando os dividendos). A do índice é a média das mínimas dele. O fundo é o menor fechamento de 12 meses e só informa. Com o pregão aberto, as barras mostram o preço de agora; a etapa vale pelo último fechamento.\n\n"
                    "**Dividendos:** pagos em 12 meses, antes do imposto, de 4% do preço ou mais (Yahoo Finance).\n\n"
                    "**Juros do Brasil:** só informa. a previsão é a mediana do boletim Focus, do Banco Central, e pode mudar. De 2016 a 2026 ela acertou a direção da Selic em 91% das vezes para a reunião seguinte e em 83% para quatro reuniões à frente.\n\n"
                    "**Final, juros dos EUA:** só informa. Juro e expectativa são do Fed (o título de 2 anos contra o juro atual e contra 3 meses antes). A chance de alta ou corte é uma conta do app com os contratos futuros de juros (Yahoo Finance), supondo mudanças de 0,25 ponto.\n\n"
                    "**Ação x índice:** cada um é comparado com a média dos seus 12 preços baixos, um por mês. Conta do app, só informa.")
    st.caption("Filtro para escolher o que estudar. Passar nas três etapas não indica que o preço vai subir.")


def linhas_em_ordem(linhas: list[dict]) -> list[dict]:
    """Linhas do Comparativo na ordem do Estudo com os números de agora; ação que não abriu fica no fim."""
    lugar = {t: n for n, t in enumerate(tela.estudo.ordenar({linha["Ticker"]: linha["_ordem"] for linha in linhas if "_ordem" in linha}))}
    return sorted(linhas, key=lambda linha: lugar.get(linha["Ticker"], len(lugar)))

def com_progresso(funcao, tickers: list[str], mostrar=None, lugar=None, aviso=str) -> list:
    """Uma conta por ação, ao mesmo tempo, com a barra de quantas já terminaram. Lista já guardada abre sem a barra aparecer.
    Quatro por vez: a espera é mais conta do app que resposta do Yahoo, e com 8 o total era o mesmo e a primeira demorava o dobro.
    `mostrar`: recebe {ticker: resultado} das que já terminaram, para a tela não esperar a última. A preparação das outras listas para enquanto isso.
    `lugar`: o da barra, quando quem chamou é que a tira da tela. `aviso`: função com a continuação do texto da barra."""
    barra, total = lugar or st.empty(), len(tickers)
    with _guardados().na_tela(), cf.ThreadPoolExecutor(max_workers=min(4, total)) as executor:
        pedidos = [executor.submit(funcao, t) for t in tickers]
        faltam = cf.wait(pedidos, timeout=0.4).not_done
        while faltam and total > 1:
            prontas = total - len(faltam)
            barra.progress(prontas / total, text=f"Abrindo a lista: {prontas} de {total} ações{aviso()}")
            if mostrar:
                mostrar({t: p.result() for t, p in zip(tickers, pedidos) if p not in faltam})
            faltam = cf.wait(faltam, return_when=cf.FIRST_COMPLETED).not_done
    if not lugar:
        barra.empty()
    return [p.result() for p in pedidos]

def resumo(tickers: list[str], prontos: dict, em_ordem: bool = False, nota: str = ""):
    """`em_ordem`: Lista FINTAI. O robô grava a ordem no fechamento e a contagem é de agora: na ordem gravada, um "0 de 3" aparecia
    no meio dos "1 de 3" (28/12/2026, print do usuário)."""
    if not tickers:
        return
    cotacoes = get_cotacoes(tickers)
    def calcular_linha(t: str) -> dict:
        try:
            p = prontos.get(t) or pacote_novo(t)
            vivo = {**{k: p.get(k) for k in CAMPOS_AO_VIVO}, "ticker": t}
            agora = _ao_vivo(vivo, cotacoes.get(t, {}))
            com_preco = {**p, "preco": agora["Preço"], "ticker": curto(t)}
            topo = {**p, "preco": agora["Preço"], "varDia": agora["No dia"], "after": agora["_after"]}
            estudo = {**avaliar_com_quadros(com_preco), "cotacao": tela.estudo_visual.cotacao(topo)}
            return {
                "_estudo": estudo, "_ordem": tela.estudo.dados_de_ordem(com_preco, estudo), "_vivo": vivo,
                "Ticker": t, "Etapas": estudo["passa"], "_sem_dado": estudo["sem_dado"], **{k: v for k, v in agora.items() if k != "DY %"}, "Âncora": (p.get("conservadorFaixa") or {}).get("ancora1a"), "Média 200d": p.get("mm200"),
                "P/L": p["pl"], "_pl_extra": (p.get("plLimpo") or {}).get("pl"), "_prejuizo": p.get("lpa") is not None and p["lpa"] < 0, "Lucro a.a. %": _crescimento_comparativo(p), "Nº de ações": _acoes_comparativo(p),
                "DY %": agora["DY %"], "Ret. 1a %": p["retorno"]["total"][0],
                "Ret. 3a %": p["retorno"]["total"][1], "Ret. 5a %": p["retorno"]["total"][2],
            }
        except Exception as e:
            return {"Ticker": t, "_erro": str(e)}
    barra = st.empty()
    with st.container(key="lista_espera"):
        parcial = st.empty()
        # toque com a lista ainda enchendo: a página guarda o pedido e abre a ação quando a tela dela existir (30/12/2026)
        abrir_aba(data={"espera": [curto(t) for t in tickers], "larguraTicker": LARGURA_TICKER_ASIA if utils.lista_asia.so_asia(tickers) else LARGURA_COLUNA["Ticker"]}, key="abrir_aba_espera")
    previa = {"linhas": {}, "dia": "", "tentativas": 0}
    def adiantar_linhas() -> None:
        """A 1ª consulta de preços com o app acabando de ligar às vezes é recusada: tenta de novo quando mais ações terminam."""
        if previa["linhas"] and cotacoes or previa["tentativas"] >= 3 or all(t in prontos for t in tickers):
            return
        previa["tentativas"] += 1
        if not cotacoes:
            cotacoes.update(get_cotacoes(tickers))
        previa["linhas"], previa["dia"] = _linhas_previas(tickers, cotacoes)
    def mostrar(chegaram: dict) -> None:
        adiantar_linhas()
        with parcial.container():
            mostrar_carregando(tickers, chegaram, cotacoes, previa["linhas"])
    adiantar_linhas()
    linhas = com_progresso(calcular_linha, tickers, mostrar, barra, lambda: f"  \nEnquanto isso, números do fechamento de {previa['dia']}{' com o preço de agora' if cotacoes else ''}." if previa["linhas"] else "")
    if em_ordem:
        linhas = linhas_em_ordem(linhas)
    if len(tickers) == 1 and linhas[0].get("_erro"):
        barra.empty()
        return                      # a tela da ação já diz que não abriu
    estudos = _com_juros([(linha["Ticker"], linha.pop("_estudo")) for linha in linhas if "_estudo" in linha])
    barra.empty()                    # só agora, com tudo pronto: antes, a tela ficava meio segundo em branco
    parcial.empty()
    with st.container(key="lista_bloco"):
        with st.container(key="abas_lista"):       # o CSS desta chave dá às 2 abas o visual dos botões dos 3 modos
            aba_comparativo, aba_estudo = st.tabs(["Comparativo", "Estudo"])
        with aba_comparativo:
            mostrar_comparativo(linhas)
            if nota:
                st.caption(nota)
        with aba_estudo:
            mostrar_estudo(estudos)
        for linha in linhas:
            if linha.get("_erro"):
                st.caption(f"{linha['Ticker'].removesuffix('.SA')}: {linha['_erro']}")

def adiantar_brasil() -> None:
    """Pede CDI, IPCA e poupança ao Banco Central assim que o app abre, sem ninguém esperar: é igual para todas as ações da B3 e segurava
    a primeira da lista por até 4 segundos (29/12/2026)."""
    def pedir():
        pregao = _indice_diario("^BVSP").index[-1]
        return bool(brasil_ou_parcial(f"{pregao:%Y-%m-%d}"))
    _segundo_plano(VERSAO_CALCULO).ler(("adiantar", f"{dt.datetime.now(utils.fetch_guidance.BRASILIA):%Y-%m-%d}"), pedir, serve=bool, espera=0, validade=86400)

def preparar_listas_fintai() -> bool:
    """Uma ação por vez, para não disputar com quem está usando o app. Pula o que já está guardado neste pregão e para se o Yahoo recusar."""
    time.sleep(3)                    # a tela de quem acabou de abrir vem primeiro
    listas, falhas, seguidas = get_lista_fintai(), 0, 0
    for t in [t for pais in ("brasil", "eua") for t in (listas.get(pais) or {}).get("tickers", [])] + list(utils.lista_asia.ACOES):
        if _guardados().ler(t, VERSAO_GUARDADOS, dt.datetime.now(dt.timezone.utc)):
            continue
        limite = time.monotonic() + 60
        while _guardados().ocupado() and time.monotonic() < limite:       # a lista salva de quem está na tela vem antes
            time.sleep(0.5)
        try:
            ok = not pacote_novo(t).get("soBiblioteca")
        except Exception:
            ok = False
        falhas, seguidas = falhas + (not ok), 0 if ok else seguidas + 1
        if seguidas >= 4:
            break
    return bool(listas) and not falhas

def adiantar_listas() -> None:
    """Listas FINTAI prontas antes de alguém tocar nelas (29/12/2026, pedido do usuário). Uma rodada por pregão e por versão do app, na
    primeira visita; o que falhou tenta de novo depois de 15 minutos, em outra visita."""
    agora = dt.datetime.now(dt.timezone.utc)
    # a Ásia abre à noite: sem o pregão dela na chave, a lista só era refeita quando alguém tocava, e a pessoa esperava uns 15 s
    chave = ("listas", VERSAO_GUARDADOS, *(utils.guardados.pregao(t, agora) for t in ("PETR4.SA", "MU", *utils.lista_asia.ACOES)))
    _segundo_plano(VERSAO_CALCULO).ler(chave, preparar_listas_fintai, serve=bool, espera=0, validade=86400, nova_tentativa=900)

def adiantar_minha_lista() -> None:
    """A lista salva da pessoa vai sendo preparada enquanto ela está na tela inicial (29/12/2026): antes, a busca só começava no toque.
    Uma vez por visita e por lista; o que já está guardado neste pregão é pulado, e tocar no meio só espera o que falta."""
    lista = st.session_state["lista"][:MAX_TICKERS]
    if not lista or st.session_state.get("_adiantada") == lista:
        return
    st.session_state["_adiantada"] = list(lista)
    agora = dt.datetime.now(dt.timezone.utc)
    for t in lista:
        if not _guardados().ler(t, VERSAO_GUARDADOS, agora):
            _guardados().refazer(t, VERSAO_GUARDADOS, _fila_de_atualizacao(), pacote_novo)

st.markdown(CSS, unsafe_allow_html=True)
adiantar_brasil()
_registro_da_noite()
_novidades_do_dia()
_noticias_agora()
adiantar_listas()
# a logo volta à tela inicial, de uma lista ou de uma ação (30/12/2026, pedido do usuário: "Como voltar ao início?")
_logo_b64 = base64.b64encode(LOGO.read_bytes()).decode() if LOGO.exists() else ""
if _logo_b64:
    st.html(f"<style>.st-key-inicio button {{ background-image:url(data:image/png;base64,{_logo_b64}) !important; }}</style>")
with st.container(horizontal=True, vertical_alignment="center", key="marca"):
    st.button("Voltar ao início", key="inicio", on_click=ir_ao_inicio, type="tertiary")
    if algo_aberto():      # escrito: a logo sozinha não conta que é um botão (30/12/2026, pergunta do usuário: "Como o leigo vai saber?")
        st.button("Início", key="inicio_escrito", on_click=ir_ao_inicio, icon=":material/arrow_back:")
    else:
        st.html("<span class='marca'>Ações do Brasil, EUA e Ásia em um só painel</span>")

entrada_do_app()

if "lista" not in st.session_state:
    salvos = st.query_params.get("w", "") or salva_cookie
    st.session_state["lista"] = list(dict.fromkeys(
        normalizar_ticker(t) for t in salvos.split(",") if t.strip()))
    if st.session_state["lista"]:
        st.session_state["_lista_do_cookie"] = True

# O cookie só chega na 2ª execução: quando ele chegar, carrega a lista salva
# (uma vez só por sessão, pra não desfazer o que a pessoa mudar depois).
if salva_cookie and not st.session_state.get("_lista_do_cookie"):
    st.session_state["_lista_do_cookie"] = True
    st.session_state["lista"] = list(dict.fromkeys(
        normalizar_ticker(t) for t in salva_cookie.split(",") if t.strip()))
    if not st.query_params.get("w"):
        st.query_params["w"] = salva_cookie
    if not st.session_state.get("_abertos") and not st.session_state.get("_pronta"):
        st.session_state["tickers"] = st.session_state["_ao_abrir"] = texto_ao_abrir(st.session_state.get("tickers", ""), st.session_state["lista"])

if "tickers" not in st.session_state:
    # VAZIO de propósito: sem PETR4, AAPL fixo pra ninguém.
    st.session_state["tickers"] = st.session_state["_ao_abrir"] = texto_ao_abrir(st.query_params.get("t", ""), st.session_state["lista"])

# o que já veio pronto (link compartilhado) abre direto, sem pedir confirmação
if "_escolhidos" not in st.session_state:
    st.session_state["_escolhidos"] = tickers_do_texto(st.session_state["tickers"])

# grava o cookie se o botão "Salvar na lista" marcou algo nesta execução
with st.container():      # lugar fixo: solto, empurrava os botões de baixo e a lista aparecia duplicada enquanto a tela recarregava
    gravar_cookie_pendente()

entrada = st.text_input(
    "Ticker ou nome da empresa", key="tickers",
    value=st.session_state.get("_ao_abrir", ""),      # nasce com a ação do link: vazia, o navegador às vezes devolvia o "" e o app voltava à tela inicial
    help="Digite o ticker ou o nome da empresa (Petrobras) e escolha a ação. Separe por vírgula ou espaço. Brasileiras podem ir sem o .SA (PETR4, ITUB4, BOVA11); americanas como AAPL, MSFT.",
    placeholder="Ex: PETR4, AAPL ou Petrobras", autocomplete="off",
    live="0.8s",      # abre sozinho quando a pessoa para de digitar, sem precisar do Enter/seta do teclado
)
_conhecidos = tickers_conhecidos()
_digitados = []
_nomes = st.empty()      # some na hora em que a pessoa escolhe, sem esperar a ação carregar
_achados = {}
for _texto in utils.busca_nome.separar(entrada, _conhecidos)[:MAX_TICKERS + 1]:
    _achado = _achados[_texto] = utils.busca_nome.resolver(_texto, _conhecidos, buscar_nome)
    if _achado["ticker"]:
        _digitados.append(normalizar_ticker(_achado["ticker"]))
if any(a["opcoes"] or not a["ticker"] for a in _achados.values()):
    with _nomes.container():
        for _texto, _achado in _achados.items():
            mostrar_opcoes(_texto, _achado)
else:
    _nomes.empty()
_antigos = {t: a for t in st.session_state.setdefault("_abertos", []) if (a := utils.busca_nome.codigo_antigo(t))}
for _t, _antigo in _antigos.items():
    mostrar_codigo_antigo(_antigo, trocar_na_lista, _t, "trocar na sua lista")
_fintai = listas_prontas()
_pais = st.session_state.get("_pronta")
_pronta = _fintai[_pais]["tickers"] if _pais in _fintai else []
_da_lista = lista_junto(_digitados, _pronta or [t for t in st.session_state["_abertos"] if t not in _antigos], _pronta or st.session_state["lista"])
tickers, _abrir = ordem_das_abas(_digitados, _da_lista)
if len(tickers) > MAX_TICKERS:
    st.warning(f"Limite de {MAX_TICKERS} ações para manter rápido")
    tickers = tickers[:MAX_TICKERS]

_aberta = (_pais if _pronta else "minha" if st.session_state["_abertos"] else None) if _da_lista or not _digitados else None
# as 3 listas sempre à vista, a aberta em destaque: tocar em outra troca, tocar nela fecha (28/12/2026, pedido do usuário). "Minha lista" aparece
# mesmo sem nada salvo e aí diz como salvar (29/12/2026, pedido do usuário)
with st.container(horizontal=True, key="escolher_lista"):
    _e_ela = _aberta == "minha"
    st.button("Minha lista", on_click=fechar_lista if _e_ela else abrir_ou_avisar, key="abrir_lista",
              type="primary" if _e_ela else "secondary", width="stretch")
    for _p, _lugar in utils.lista_fintai.PAISES.items():
        if _p in _fintai:
            _e_ela = _aberta == _p
            st.button(f"{NOME_FINTAI} {_lugar}", on_click=fechar_lista if _e_ela else abrir_lista_fintai, args=() if _e_ela else (_p,),
                      key=f"abrir_fintai_{_p}", type="primary" if _e_ela else "secondary", width="stretch")
    _e_ela = _aberta == "asia"
    st.button(f"{NOME_FINTAI} Ásia", on_click=fechar_lista if _e_ela else abrir_lista_fintai, args=() if _e_ela else ("asia",), key="abrir_asia",
              type="primary" if _e_ela else "secondary", width="stretch")
if st.session_state.pop("_lista_vazia", False):
    st.info("Sua lista está vazia. Abra uma ação e toque em **Salvar na lista**.")
if _aberta == "minha":           # só na lista da pessoa: nas FINTAI, tocar em "Ticker" já volta à ordem delas (29/12/2026, pedido do usuário)
    with st.container(horizontal=True, key="botoes_lista"):
        with st.popover("Organizar lista", icon=":material/swap_vert:"):
            st.caption("☰ arraste para mudar de lugar  \n✕ toque para excluir da lista")
            ordenar_lista(data={"tickers": [curto(t) for t in st.session_state["lista"]]}, key="ordenar_lista",
                          on_ordem_change=ordem_mudou, on_excluir_change=excluir_tocado)
        with st.container(key="novidades", width="content"):
            _lugar_novidades = st.empty()
        _novidades_prontas = mostrar_novidades(_lugar_novidades, st.session_state["lista"])
        with st.container(key="agenda", width="content"):
            _lugar_agenda = st.empty()
        _agenda_pronta = mostrar_agenda(_lugar_agenda, st.session_state["lista"])
        if _url_avisos := utils.avisos.endereco(st.secrets):
            with st.container(key="avisos", width="content"), st.popover("Avisos"):
                mostrar_avisos(_url_avisos, st.session_state["lista"])
        if len(_da_lista) > 1:          # por último: aparece e some sem tirar os outros do lugar
            st.button("Desfazer", on_click=minha_ordem, key="minha_ordem")

if not tickers:
    adiantar_minha_lista()
    if not entrada.strip(" ,") and not _antigos:
        st.info("Digite o ticker ou o nome da empresa, ou abra uma lista.")
        compartilhar(data={"texto": "FINTAI: ações do Brasil, EUA e Ásia em um só painel."}, key="compartilhar")
        if (_acesso := st.session_state.get("_acesso") or {}).get("plano") == "beta":
            st.caption(f"{NOME_FINTAI} Beta: liberado até {_acesso['ate']:%d/%m/%Y}")
        if "t" in st.query_params:
            del st.query_params["t"]
        mostrar_fatos_relevantes()
    st.stop()

# o que era da tela inicial só sai no fim da execução: os fatos relevantes ficavam embaixo da lista enquanto ela carregava
st.html("<style>.st-key-fatos_relevantes { display:none; }</style>")
if tickers:
    st.query_params["t"] = LISTA_FINTAI if _pronta and _da_lista else ",".join(curto(t) for t in tickers)
elif "t" in st.query_params:
    del st.query_params["t"]

_prontos, _refazendo, _hora = ler_guardados(tickers)
st.session_state["_guardados_da_vez"] = _prontos
_aviso = st.empty()
if _refazendo:
    _aviso.caption(f"Dados de {_hora.astimezone(utils.fetch_guidance.BRASILIA):%d/%m às %H:%M}. Atualizando agora...")
elif "_atualizado_as" in st.session_state:
    _aviso.caption(st.session_state.pop("_atualizado_as"))

# embaixo da tabela, para a lista começar mais alto na tela (29/12/2026, pedido do usuário)
_nota = "" if not (_pronta and _da_lista) else utils.lista_asia.NOTA if _pais == "asia" else (f"Ações que costumam negociar {'R$' if _pais == 'brasil' else 'US$'} 100 milhões ou mais por dia. "      # mediana de 60 pregões
                                               f"Lista de {_fintai[_pais]['pregao']:%d/%m}. Filtro do app, não é recomendação.")
_lugar_da_lista = st.container()      # uma ação só: ela aparece primeiro e o Comparativo/Estudo dela entra aqui depois
if len(tickers) > 1:
    with _lugar_da_lista:
        resumo(tickers, _prontos, em_ordem=bool(_pronta and _da_lista) and _pais != "asia", nota=_nota)

manter_aba(data={"nome": curto(_abrir) if _abrir else "", "pedido": f"{_abrir or ''}|{entrada}|{_pais if _pronta else ''}", "tela": "lista" if len(tickers) > 1 and not _abrir else "acao"},
           key="manter_aba")
# a chave muda com o que foi digitado: sem isso, a tela ficaria na aba em que a pessoa já estava
with st.container(key="acoes_bloco"):
    if any(t in utils.lista_asia.ACOES for t in tickers):
        st.html(utils.lista_asia.css_das_abas(tickers))
    abas = st.tabs([curto(t) for t in tickers], default=curto(_abrir) if _abrir in tickers else None, key=f"acoes_{_abrir or ''}")
for aba, t in zip(abas, tickers):
    with aba:
        try:
            painel(t)
        except Exception as e:
            st.error(f"{t}: {e}")
if len(tickers) == 1:
    with _lugar_da_lista:
        resumo(tickers, _prontos, em_ordem=bool(_pronta and _da_lista) and _pais != "asia", nota=_nota)

menu_portugues(key="menu_portugues")
st.markdown(f"<div class='rodape'>Ferramenta de estudo, não é recomendação de investimento."
            f"<br><small>Versão: {VERSAO_DEPLOY}</small></div>", unsafe_allow_html=True)

if _aberta == "minha" and not _novidades_prontas:
    mostrar_novidades(_lugar_novidades, st.session_state["lista"], espera=8)
if _aberta == "minha" and not _agenda_pronta:
    mostrar_agenda(_lugar_agenda, st.session_state["lista"], espera=8)
if _aberta == "minha" and (_url_avisos := utils.avisos.endereco(st.secrets)):      # no fim: a tela não espera pelo n8n
    avisos_seguem_a_lista(_url_avisos, st.session_state["lista"])
    gravar_avisos_pendentes()
terminar_atualizacao(_prontos, _refazendo, _hora, _aviso)
