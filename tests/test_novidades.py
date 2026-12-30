"""Botão "Notícias" da Minha lista (30/12/2026, pedido do usuário)."""
import datetime as dt
import io
import re
import zipfile
from pathlib import Path

from utils import novidades as n

HOJE = dt.date(2026, 12, 30)
APP = (Path(__file__).parent.parent / "app.py").read_text(encoding="utf-8")


def _x(ticker, pregao, passa, versao="a", crescimento="sim"):
    return {"ticker": ticker, "pregao": pregao, "passa": passa, "versao": versao, "crescimento": crescimento}


def test_etapas_so_comparam_a_mesma_regra():
    """De 24 para 28/12/2026, 23 ações mudaram porque nós mudamos as regras: isso nunca pode virar aviso."""
    linhas = [_x("MU", "2026-12-28", "1"), _x("MU", "2026-12-29", "2"), _x("MU", "2026-12-24", "0"), _x("LRCX", "2026-12-28", "0"), _x("LRCX", "2026-12-29", "2", "b"),
              _x("V", "2026-12-28", "0", crescimento="sem"), _x("V", "2026-12-29", "1"), _x("AMD", "2026-12-28", "1"), _x("AMD", "2026-12-29", "1"),
              _x("RENT3.SA", "2026-12-28", "2"), _x("RENT3.SA", "2026-12-29", "3"), _x("KO", "2026-12-29", "1")]
    assert n.mudancas(linhas, HOJE) == {"MU": {"antes": 1, "agora": 2, "dia": dt.date(2026, 12, 29)}}      # RENT3: 28/12 na B3 tem ressalva
    assert n.mudancas(linhas, dt.date(2027, 1, 10)) == {}


def _ipe():
    linhas = ["CNPJ_Companhia;Nome_Companhia;Categoria;Assunto;Data_Entrega;Link_Download",
              "33.000.167/0001-01;PETROBRAS;Fato Relevante;Estratégia comercial;2026-12-22;https://www.rad.cvm.gov.br/a",
              "33.000.167/0001-01;PETROBRAS;Comunicado ao Mercado;FPSO;2026-12-23;https://www.rad.cvm.gov.br/b",
              "33.000.167/0001-01;PETROBRAS;Fato Relevante;Antigo;2026-11-02;https://www.rad.cvm.gov.br/c",
              "33.000.167/0001-01;PETROBRAS;Aviso aos Acionistas;;2026-12-22;https://www.rad.cvm.gov.br/d"]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("ipe.csv", "\n".join(linhas).encode("latin-1"))
    return b.getvalue()


def test_documentos_da_cvm():
    docs = n.ler_ipe(_ipe(), HOJE - dt.timedelta(days=15))
    assert [(d["cnpj"], d["titulo"]) for d in docs] == [("33000167000101", "Estratégia comercial")]


def test_titulo_todo_em_maiusculas_vira_frase():
    assert n._titulo("ALTERAÇÕES NO CONSELHO DO BRADESCO", "BCO BRADESCO S.A.") == "Alterações no conselho do Bradesco"
    assert n._titulo("Petrobras aprova  FPSO", "PETROBRAS") == "Petrobras aprova FPSO"


def test_lista_junta_etapas_documentos_e_resumos():
    base = {"etapas": {"MU": {"antes": 1, "agora": 2, "dia": dt.date(2026, 12, 29)}}, "cnpj": {"PETR4": "33000167000101", "BBDC4": "1"},
            "documentos": [*n.ler_ipe(_ipe(), dt.date(2026, 12, 15)), {"cnpj": "1", "categoria": "Fato Relevante", "titulo": "O mesmo", "data": "2026-12-16", "link": "https://www.rad.cvm.gov.br/e"}]}
    resumos = [{"ticker": "BBDC4", "data": "2026-12-16", "categoria": "Fato Relevante", "titulo": "JCP", "resumo": "R$ 0,3660 <b>", "link": "https://exemplo.com/x"},
               {"ticker": "SAPR11", "data": "2026-12-17", "categoria": "Fato Relevante", "titulo": "Fora da lista", "resumo": "x", "link": ""}]
    itens = n.da_lista(["MU", "BBDC3.SA", "BBDC4.SA", "PETR4.SA"], base, HOJE, resumos)
    assert [i["ticker"] for i in itens] == ["MU", "PETR4", "BBDC3"]                     # o mesmo documento não aparece 2 vezes
    h = n.em_html(itens)
    assert "Passou de 1 para 2 etapas atendidas" in h and "R$ 0,3660 &lt;b&gt;" in h and "exemplo.com" not in h
    assert n.da_lista(["AAPL"], None, HOJE, resumos) == [] and n.da_lista(["BBDC4.SA"], None, dt.date(2027, 2, 1), resumos) == []


def test_fonte_fora_do_ar_nao_derruba():
    r = n.buscar(HOJE, baixar=lambda url: None)
    assert r == {"etapas": {}, "documentos": [], "cnpj": {}} and not n.completo(r)


def test_resumos_gravados_tem_fonte_oficial_e_linguagem_neutra():
    for r in n._resumos():
        assert re.fullmatch(r"[A-Z0-9]{4}\d{1,2}", r["ticker"]) and dt.date.fromisoformat(r["data"]) and r["categoria"] in n.CATEGORIAS
        assert n._link_oficial(r["link"]) and 40 < len(r["resumo"]) <= 260
        assert not re.search(r"\b(compr(a|e|ar)|oportunidade|melhor(es)?|aguard\w+|recomend\w+)\b", r["resumo"], re.I)


def test_so_na_lista_da_pessoa():
    chamada = 'mostrar_novidades(_lugar_novidades, st.session_state["lista"]'
    assert APP.count(chamada) == 2 and chamada in APP.split('if _aberta == "minha":')[1].split("if not tickers:")[0]
    assert 'if _aberta == "minha" and not _novidades_prontas:' in APP          # a 2ª tentativa, no fim da página


def test_desfazer_so_aparece_com_a_tabela_ordenada():
    js = (Path(__file__).parent.parent / "tela" / "abrir_aba.js").read_text(encoding="utf-8")
    assert "html:not([data-fintai-ordenada]) .st-key-minha_ordem" in APP and "toggleAttribute('data-fintai-ordenada', !!nova)" in js
    assert js.count("window.__fintaiOrdem = ") == 1           # sempre junto do aviso do botão
    assert "Minha ordem" not in APP and APP.index('key="novidades"') < APP.index('key="minha_ordem"')
