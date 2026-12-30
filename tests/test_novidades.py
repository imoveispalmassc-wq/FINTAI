"""Botão "Notícias" da Minha lista (30/12/2026, pedido do usuário)."""
import datetime as dt
import io
import json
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
    assert "Passou de 1 para 2 etapas atendidas" in h and "R$\u00a00,3660 &lt;b&gt;" in h and "exemplo.com" not in h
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




def _doc(ticker, data, numero, titulo="Assunto", categoria="Comunicado ao Mercado"):
    return {"ticker": ticker, "categoria": categoria, "titulo": titulo, "data": data, "link": f"https://www.rad.cvm.gov.br/x.aspx?NumeroProtocoloEntrega={numero}"}


def test_coletores_do_dia_entram_sem_limite_e_resposta_torta_nao_derruba():
    docs = [_doc("PETR4", "2026-12-29", i) for i in range(4)]
    corpo = {n.RESUMOS_DO_DIA: {"resumos": [{**docs[0], "resumo": "x", "protocolo": "0"}, {**docs[0], "resumo": "x", "protocolo": "0", "link": "https://exemplo.com"}, {**docs[0], "resumo": "x"}]},
             "https://n8n/x": {"documentos": [*docs, {"ticker": "PETR4"}, None]}}
    a = n.buscar_agora("https://n8n/x", baixar=lambda url, espera=8: json.dumps(corpo[url]).encode())
    assert len(a["documentos"]) == 4 and len(a["resumos"]) == 1
    assert len(n.da_lista(["PETR4.SA"], {}, HOJE, [], a)) == 4 and n.da_lista(["VALE3.SA"], {}, HOJE, [], a) == []
    vazio = {"documentos": [], "resumos": []}
    assert n.buscar_agora("https://n8n/x", baixar=lambda url, espera=8: b"<html>") == n.buscar_agora(None, baixar=lambda url, espera=8: None) == vazio


def test_resumo_substitui_so_o_documento_dele():
    a = {"documentos": [_doc("BBDC4", "2026-12-29", 1), _doc("BBDC4", "2026-12-29", 2, "Outro")],
         "resumos": [{**_doc("BBDC4", "2026-12-29", 1, "JCP"), "resumo": "R$ 0,3660 por ação", "protocolo": "1"}]}
    base = {"cnpj": {"BBDC3": "9"}, "documentos": [{"cnpj": "9", "categoria": "Comunicado ao Mercado", "titulo": "Outro", "data": "2026-12-29", "link": "https://www.rad.cvm.gov.br/d?numProtocolo=2&x=1"}]}
    assert [i["titulo"] for i in n.da_lista(["BBDC3.SA"], base, HOJE, [], a)] == ["JCP", "Outro"]         # índice semanal e coletor: uma vez só


def test_fatos_relevantes_de_todas_as_empresas_na_tela_inicial():
    fr = "Fato Relevante"
    a = {"documentos": [{**_doc("PETR4", "2026-12-29", 1, "Preço", fr), "hora": "09:00"}, {**_doc("VALE3", "2026-12-29", 2, "Mina <b>", fr), "hora": "18:00"}, _doc("ITUB4", "2026-12-29", 3),
                        _doc("BBAS3", "2026-12-28", 4, "Repetido", fr), _doc("RENT3", "2026-12-10", 5, "Velho", fr)],
         "resumos": [{**_doc("PETR4", "2026-12-29", 1, "Preço do diesel", fr), "resumo": "Resumo", "protocolo": "1"}]}
    resumos = [{"ticker": "BBAS3", "data": "2026-12-28", "categoria": fr, "titulo": "Novo presidente", "resumo": "R", "link": "https://api.mziq.com/x"}]
    itens = n.fatos(a, HOJE, resumos)
    assert [i["titulo"] for i in itens] == ["Mina <b>", "Preço do diesel", "Novo presidente"] and n.fatos(None, HOJE, []) == []
    h = n.fatos_em_html(itens)
    assert h.count("<b>FINT<i>AI</i></b> Resumos</div>") == 1 and "Fatos relevantes" not in h and "Mina &lt;b&gt;" in h and h.count("Ver documento") == 3 and "<span>29/12</span>" in h


def test_endereco_das_noticias_sai_do_mesmo_secret():
    from utils import acesso
    assert acesso.endereco_noticias({"CADASTRO_URL": "https://n8n/abc/"}) == "https://n8n/abc-noticias" and acesso.endereco_noticias({}) is None


def test_manchete_de_site_nao_entra_no_app():
    inicial = APP.split("if not tickers:")[1].split("st.stop()")[0]
    assert "mostrar_fatos_relevantes()" in inicial and "noticias" not in n.buscar_agora(None, baixar=lambda url, espera=8: None)


def test_botao_de_rolar_so_na_tela_inicial():
    js = (Path(__file__).parent.parent / "tela" / "rolar.js").read_text(encoding="utf-8")
    assert APP.count('rolar(key="rolar")') == 1 and 'rolar(key="rolar")' in APP.split("def mostrar_fatos_relevantes(")[1].split("\ndef ")[0]
    assert "ResizeObserver(ver)" in js and "Voltar ao topo" in js          # sem isso, ele nascia achando que já estava no fim


def test_resumo_com_data_diferente_da_entrega_nao_repete():
    """SIMH3: documento de 28/12 entregue à CVM em 29/12 aparecia 2 vezes, com e sem resumo."""
    doc = _doc("SIMH3", "2026-12-29", 1605134, "Aditivo do contrato", "Fato Relevante")
    assert [i["titulo"] for i in n.fatos({"documentos": [doc]}, HOJE) if i["ticker"] == "SIMH3"] == ["Venda do CS Porto Aratu"]


def test_resumo_do_robo_entra_uma_vez_por_documento():
    """Para o mesmo documento: repositório, depois conversa, depois robô."""
    def r(numero, texto, link=None):
        d = {**_doc("PRIO3", "2026-12-29", numero, texto, "Fato Relevante"), "resumo": texto, "protocolo": str(numero)}
        return {**d, "link": link or d["link"]}
    corpo = {"https://n8n/x": {"documentos": [], "resumos": [r(7, "robô"), r(8, "só do robô"), r(1605134, "SIMH3 já no repositório"), r(9, "fora", "https://site.com/x")]},
             n.RESUMOS_DO_DIA: {"resumos": [r(7, "conversa")]}}
    a = n.buscar_agora("https://n8n/x", baixar=lambda url, espera=8: json.dumps(corpo[url]).encode())
    assert [x["titulo"] for x in a["resumos"]] == ["conversa", "só do robô"]


def _provento(categoria, protocolo, resumo, titulo="Dividendos", data="2026-12-23"):
    return {"ticker": "PRIO3", "categoria": categoria, "titulo": titulo, "data": data, "protocolo": protocolo, "resumo": resumo,
            "link": f"https://www.rad.cvm.gov.br/x?numProtocolo={protocolo}"}


def test_ata_que_repete_o_provento_vira_link_no_cartao():
    fato = _provento("Fato Relevante", "1", "Vai pagar R$ 1,15 bilhão em dividendos em 21/01/2027.")
    ata = _provento(n.ATA, "2", "Aprovou R$ 1,15 bilhão em dividendos.")
    outra = _provento(n.ATA, "3", "Aprovou recompra de R$ 200 milhões.", "Recompra")
    outro_valor = _provento(n.ATA, "4", "Aprovou R$ 1,1 bilhão em dividendos.")
    r = n.com_atas([ata, fato, outra, outro_valor])
    assert [d["protocolo"] for d in r] == ["1", "3", "4"] and r[0]["atas"] == [ata["link"]] and "atas" not in fato
    tela = n.em_html(r)
    assert tela.count("Ver ata ›") == 1 and ata["link"] in tela
    assert n.com_atas([ata]) == [ata]          # sozinha, ela é o cartão


def test_dois_documentos_com_o_mesmo_titulo_no_mesmo_dia_nao_se_apagam():
    a, b = _provento("Aviso aos Acionistas", "1", "Plano A."), _provento("Fato Relevante", "2", "Plano B.")
    assert {d["protocolo"] for d in n.da_lista(["PRIO3.SA"], None, dt.date(2026, 12, 30), [a, b])} == {"1", "2"}


def test_documento_dos_eua_so_com_resumo_e_so_do_ticker_exato():
    link = "https://www.sec.gov/Archives/edgar/data/723125/000072312526000042/a2027q1ex991-pressrelease.htm"
    mu = {"ticker": "MU", "data": "2026-12-28", "categoria": "Balanço", "titulo": "Receita da Micron", "resumo": "A receita passou de US$ 13,64 bilhões para US$ 63,61 bilhões.", "link": link, "protocolo": "0000723125-26-000042"}
    rent = {**mu, "ticker": "RENT", "protocolo": "2"}
    assert [d["ticker"] for d in n.da_lista(["MU", "RENT3.SA", "NVDA"], None, HOJE, [mu, rent])] == ["MU"]
    assert [d["ticker"] for d in n.fatos(None, HOJE, [mu])] == ["MU"]
    pagina = n.em_html([mu])
    assert link in pagina and "Documentos: SEC, em inglês." in pagina and "CVM" not in pagina
