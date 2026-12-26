"""Robô do trimestre novo dos bancos (26/12/2026). Valores fictícios; nada vai à rede nem à API."""
import copy
import datetime as dt
import json

import pytest

from utils import trimestre_bancos as tb

HOJE = dt.date(2027, 2, 12)
DOC = {"data": "2027-02-11", "categoria": "Dados Econômico-Financeiros", "tipo": "Relatório de Análise Gerencial",
       "assunto": "Análise do Desempenho 4T26", "link": "https://www.rad.cvm.gov.br/doc?numProtocolo=1"}
PAGINAS = ["Capa do relatório",
           "Indicadores 4T25 3T26 4T26\nInadimplência acima de 90 dias (carteira bruta) 4,70% 5,50% 5,80%\n"
           "Inadimplência acima de 90 dias (carteira expandida) 4,50% 5,30% 5,60%\nLucro Líquido Contábil 1.000 1.200 1.300\n"
           "ROE anualizado 12,0% 13,0% 13,5%"]


def _p(valor):
    return {"valor": valor, "fonte": "release, NPL carteira bruta", "link": "https://www.rad.cvm.gov.br/x", "pagina": "p. 1"}


def _reg(serie, **k):
    return {"fonte": "r", "link": "https://www.rad.cvm.gov.br/x", "pagina": "p. 1", "data_hora": "05/12/2026 10:00",
            "valor": {"serie": {t: _p(v) for t, v in serie.items()}, **k}}


@pytest.fixture
def bib():
    return {"BANC4": {"banco_inadimplencia_90d": _reg({"4T25": 4.7, "1T26": 5.1, "2T26": 5.3, "3T26": 5.5}, valor=5.5, periodo="3T26"),
                      "banco_lucro_trimestral": _reg({"4T25": 1.0e9, "3T26": 1.2e9}, periodoAtual="3T26"),
                      "banco_roe": _reg({"1T25": 9.0}, periodoAtual="3T26")},
            "PETR4": {"lpa_atual": {"valor": 1.0}}}


def _item(valor, anterior, ano, trecho, pagina="2"):
    return {"valor": valor, "anterior": anterior, "ano_antes": ano, "linha": trecho.split(" 4,")[0][:60], "trecho": trecho, "pagina": pagina}


INAD = _item("5.8", "5.5", "4.7", "Inadimplência acima de 90 dias (carteira bruta) 4,70% 5,50% 5,80%")
EXPANDIDA = _item("5.6", "5.3", "4.5", "Inadimplência acima de 90 dias (carteira expandida) 4,50% 5,30% 5,60%")
LUCRO = _item("1300000000", "1200000000", "1000000000", "Lucro Líquido Contábil 1.000 1.200 1.300")
CERTA = {"banco_inadimplencia_90d": INAD, "banco_lucro_trimestral": LUCRO}


def _rodar(bib, *respostas, visto=None, docs=(DOC,), hoje=HOJE, monkeypatch=None, **k):
    fila, pedidos = list(respostas), []

    def chamar(conteudo):
        pedidos.append(conteudo)
        r = fila.pop(0) if fila else None
        return r if r is None or isinstance(r, str) else json.dumps(r)
    visto = {} if visto is None else visto
    return tb.rodar(bib, visto, hoje, documentos=lambda t: list(docs), baixar=lambda link: b"%PDF", chamar=chamar, **k), visto, pedidos


@pytest.fixture(autouse=True)
def _pdf(monkeypatch):
    monkeypatch.setattr(tb, "paginas_do_pdf", lambda pdf: PAGINAS)


def test_grava_so_o_trimestre_novo_com_fonte_e_pagina(bib):
    antes = copy.deepcopy(bib)
    rel, visto, pedidos = _rodar(bib, CERTA, CERTA)
    reg = bib["BANC4"]["banco_inadimplencia_90d"]
    novo = reg["valor"]["serie"].pop("4T26")
    assert reg["valor"]["serie"] == antes["BANC4"]["banco_inadimplencia_90d"]["valor"]["serie"]
    assert (novo["valor"], novo["pagina"], novo["link"]) == (5.8, "p. 2", DOC["link"]) and "carteira bruta" in novo["fonte"]
    assert (reg["valor"]["valor"], reg["valor"]["periodo"], reg["link"]) == (5.8, "4T26", DOC["link"])
    assert bib["BANC4"]["banco_lucro_trimestral"]["valor"]["serie"]["4T26"]["valor"] == 1.3e9
    assert bib["BANC4"]["banco_lucro_trimestral"]["valor"]["periodoAtual"] == "4T26"
    assert bib["PETR4"] == antes["PETR4"] and bib["BANC4"]["banco_roe"] == antes["BANC4"]["banco_roe"]      # ROE sem âncora nem é pedido
    assert len(pedidos) == 2 and "banco_roe" not in str(pedidos) and "3T26 5,50%" in rel
    assert visto == {"BANC4": {"4T26": {"lidos": [DOC["link"]], "faltou": {}}}}


def test_outra_medida_do_mesmo_nome_nao_entra(bib):
    """O caso do Inter: a carteira expandida é mais baixa, e o trimestre anterior dela não é o que o app tem."""
    rel, visto, _ = _rodar(bib, *[{**CERTA, "banco_inadimplencia_90d": EXPANDIDA}] * 2)
    assert "4T26" not in bib["BANC4"]["banco_inadimplencia_90d"]["valor"]["serie"]
    assert "é 5,30% no relatório e 5,50% no app" in rel and "Não confirmado" in rel
    assert list(visto["BANC4"]["4T26"]["faltou"]) == ["banco_inadimplencia_90d"]


@pytest.mark.parametrize("ruim, motivo", [
    ({**INAD, "trecho": "Inadimplência acima de 90 dias 5,50% 5,80%"}, "não está na página"),
    ({**INAD, "pagina": "1"}, "não está na página"),
    ({**INAD, "pagina": "99"}, "sem página"),
    ({**INAD, "valor": "6.8"}, "não aparece no trecho"),
    ({**INAD, "valor": "58"}, "não aparece no trecho"),
    ({**INAD, "anterior": "", "ano_antes": ""}, "não repete nenhum trimestre"),
    ({**INAD, "valor": ""}, "não achei"),
    ({**INAD, "valor": "nan"}, "não achei"),
])
def test_cada_trava(bib, ruim, motivo):
    rel, *_ = _rodar(bib, *[{**CERTA, "banco_inadimplencia_90d": ruim}] * 2)
    assert "4T26" not in bib["BANC4"]["banco_inadimplencia_90d"]["valor"]["serie"] and motivo in rel


def test_leituras_diferentes_nao_entram(bib):
    trocada = {**INAD, "valor": "4.7"}                      # pegou a coluna errada: o número existe no trecho
    rel, *_ = _rodar(bib, CERTA, {**CERTA, "banco_inadimplencia_90d": trocada})
    assert "números diferentes" in rel and "4T26" not in bib["BANC4"]["banco_inadimplencia_90d"]["valor"]["serie"]


def test_sem_trimestre_anterior_vale_o_de_um_ano_antes(bib):
    del bib["BANC4"]["banco_lucro_trimestral"]["valor"]["serie"]["3T26"]
    _rodar(bib, CERTA, CERTA)
    assert bib["BANC4"]["banco_lucro_trimestral"]["valor"]["serie"]["4T26"]["valor"] == 1.3e9


def test_sem_relatorio_novo_nao_gasta_nada(bib):
    antes = copy.deepcopy(bib)
    velho = {**DOC, "assunto": "Análise do Desempenho 3T26"}
    fora = {**DOC, "assunto": "Apresentação Institucional 4T26", "tipo": "Apresentações a analistas"}
    antigo = {**DOC, "data": "2027-01-20"}
    rel, visto, pedidos = _rodar(bib, docs=(velho, fora, antigo))
    assert (rel, visto, pedidos, bib) == ("", {}, [], antes)


def test_documento_lido_nao_e_pago_de_novo_e_outro_do_mesmo_trimestre_completa(bib):
    _, visto, _ = _rodar(bib, *[{**CERTA, "banco_inadimplencia_90d": EXPANDIDA}] * 2)
    assert _rodar(bib, visto=visto)[2] == []
    outro = {**DOC, "tipo": "Press-release", "assunto": "Release de Resultados 4T2", "link": DOC["link"] + "0"}
    rel, visto, pedidos = _rodar(bib, {"banco_inadimplencia_90d": INAD}, {"banco_inadimplencia_90d": INAD}, visto=visto, docs=(DOC, outro))
    assert len(pedidos) == 2 and "banco_lucro" not in str(pedidos)            # só o que faltava
    assert bib["BANC4"]["banco_inadimplencia_90d"]["valor"]["serie"]["4T26"]["valor"] == 5.8 and visto["BANC4"]["4T26"]["faltou"] == {}


def test_api_fora_do_ar_tenta_de_novo_depois(bib):
    antes = copy.deepcopy(bib)
    assert _rodar(bib)[:2] == ("", {}) and bib == antes


def test_um_banco_com_erro_nao_derruba_os_outros(bib):
    bib["AAAA4"] = copy.deepcopy(bib["BANC4"])

    def docs(t):
        if t == "AAAA4":
            raise OSError("CVM fora do ar")
        return [DOC]
    rel = tb.rodar(bib, {}, HOJE, documentos=docs, baixar=lambda link: b"%PDF", chamar=lambda c: json.dumps(CERTA))
    assert "BANC4" in rel and "AAAA4" not in rel


def test_trimestre_e_prioridade_do_relatorio():
    tri = lambda a, d="2026-11-12": tb.trimestre_do_relatorio({"assunto": a, "data": d})  # noqa: E731
    assert [tri("Release de Resultados 3T26"), tri("Earnings 3Q26"), tri("Resultado do 2º Trimestre de 2026.")] == ["3T26", "3T26", "2T26"]
    assert tri("Release de Resultados 3T2") == "3T26" and tri("Análise Gerencial da Operação", "2027-02-04") == "4T26"
    pt, en = {**DOC, "link": "pt"}, {**DOC, "assunto": "Análise 4T26 - Versão em Inglês", "link": "en"}
    release, slides = {**DOC, "tipo": "Press-release", "link": "r"}, {**DOC, "tipo": "Apresentações", "assunto": "Apresentação do Resultado 4T26", "link": "s"}
    refeito = {**pt, "data": "2027-02-12", "link": "pt2"}
    alvo, ordem = tb.relatorios_novos([slides, en, release, pt, refeito], "3T26", None)
    assert alvo == "4T26" and [d["link"] for d in ordem] == ["pt2", "pt", "en", "r", "s"]


def test_numero_em_milhoes_e_taxa():
    assert tb._impresso("banco_lucro_trimestral", 7.109e9, "Net Income 7,109") and tb._impresso("banco_lucro_trimestral", 7.109e9, "Lucro 7.109")
    assert not tb._impresso("banco_lucro_trimestral", 7.2e9, "Lucro 7.109")
    assert tb._impresso("banco_roe", 2.0, "NPL 2.0%") and not tb._impresso("banco_roe", 20.0, "NPL 2.0%")


def test_bancos_cadastrados_de_verdade():
    """Só quem tem 4 trimestres; a data não entra na conta, para o teste não depender do robô."""
    nomes = tb.bancos(json.loads(tb.ARQ_BIBLIOTECA.read_text(encoding="utf-8")))
    assert {"BBAS3", "BBDC3", "BBDC4", "BRSR6", "INBR32", "ITUB4", "SANB11"} <= set(nomes)


# ------------------------------------------------------------ aba "Banco" (banco.json) e os 2 leitores
TABELA = ["Capa", "Indicadores 3T26 4T26\nÍndice de Cobertura 137,8% 140,2%\nCusto do Crédito 21.234 20.100\n"
          "Carteira de Crédito Expandida 1.306.664 1.320.000\nAgronegócio 403.600 410.500\nÍndice de Basileia 13,45% 13,90%"]


def _ind(valor, unidade="%", **k):
    return {"valor": valor, "unidade": unidade, "periodo": "3T26", "fonte": "Tabela 1", "link": "https://www.rad.cvm.gov.br/x", "pagina": "p. 1", **k}


@pytest.fixture
def aba(monkeypatch):
    monkeypatch.setattr(tb, "paginas_do_pdf", lambda pdf: PAGINAS + TABELA)
    return {"BANC4": {"ri": ["banco.com.br"], "indicadores": {
        "inadimplencia_90d": _ind(5.5), "indice_cobertura": _ind(137.8), "custo_credito": _ind(21_234_000_000, "R$", exibir_como="R$ 21,23 bi"),
        "carteira_credito": _ind(1_306_664_000_000, "R$", segmentos=[{"nome": "Agronegócio", "valor": 403_600_000_000}]), "basileia": _ind(13.45)}}}


def _r(valor, anterior, trecho):
    return _item(valor, anterior, "", trecho, "4")


DA_ABA = {"aba_indice_cobertura_pct": _r("140.2", "137.8", "Índice de Cobertura 137,8% 140,2%"),
          "aba_custo_credito_reais": _r("20100000000", "21234000000", "Custo do Crédito 21.234 20.100"),
          "aba_carteira_credito_reais": _r("1320000000000", "1306664000000", "Carteira de Crédito Expandida 1.306.664 1.320.000"),
          "aba_segmento_0": _r("410500000000", "403600000000", "Agronegócio 403.600 410.500"),
          "aba_basileia_pct": _r("13.9", "13.45", "Índice de Basileia 13,45% 13,90%")}


def test_aba_troca_o_indicador_inteiro_e_a_inadimplencia_acompanha_o_alerta(bib, aba):
    rel, visto, pedidos = _rodar(bib, *[{**CERTA, **DA_ABA}] * 2, aba=aba)
    ind = aba["BANC4"]["indicadores"]
    assert {c: (x["valor"], x["periodo"]) for c, x in ind.items()} == {
        "inadimplencia_90d": (5.8, "4T26"), "indice_cobertura": (140.2, "4T26"), "custo_credito": (2.01e10, "4T26"),
        "carteira_credito": (1.32e12, "4T26"), "basileia": (13.9, "4T26")}
    assert ind["carteira_credito"]["segmentos"] == [{"nome": "Agronegócio", "valor": 4.105e11}]
    assert "exibir_como" not in ind["custo_credito"] and all(x["link"] == DOC["link"] and x["pagina"] for x in ind.values())
    assert len(pedidos) == 2 and visto["BANC4"]["4T26"]["faltou"] == {} and "Agronegócio" in rel
    from utils.banco import montar_bloco
    assert len(montar_bloco(aba["BANC4"])["linhas"]) == 5
    assert not any(c.startswith("aba_") for c in bib["BANC4"])                   # a aba não vaza para a biblioteca
    assert _rodar(bib, visto=visto, aba=aba, docs=({**DOC, "link": "outro"},))[2] == []     # tudo confirmado: outro relatório não é pago


def test_aba_nao_confirmada_fica_no_trimestre_antigo(bib, aba):
    antes = copy.deepcopy(aba)
    rel, *_ = _rodar(bib, CERTA, CERTA, aba=aba)
    ind, velho = aba["BANC4"]["indicadores"], antes["BANC4"]["indicadores"]
    assert all(ind[c] == velho[c] for c in ("indice_cobertura", "custo_credito", "carteira_credito", "basileia"))
    assert ind["inadimplencia_90d"]["valor"] == 5.8 and "Índice de Basileia no 4T26: não achei" in rel


def test_parte_da_carteira_nao_entra_sem_o_total(bib, aba):
    antes = copy.deepcopy(aba["BANC4"]["indicadores"]["carteira_credito"])
    rel, *_ = _rodar(bib, *[{**CERTA, **DA_ABA, "aba_carteira_credito_reais": None}] * 2, aba=aba)
    assert aba["BANC4"]["indicadores"]["carteira_credito"] == antes and "(Agronegócio) no 4T26: a carteira total não foi confirmada" in rel


def test_total_novo_nunca_fica_com_a_parte_do_trimestre_antigo(bib, aba):
    rel, visto, _ = _rodar(bib, *[{**CERTA, **DA_ABA, "aba_segmento_0": None}] * 2, aba=aba)
    assert "segmentos" not in aba["BANC4"]["indicadores"]["carteira_credito"] and "(Agronegócio) no 4T26: não achei" in rel


def test_inadimplencia_da_aba_com_outra_medida_nao_e_trocada(bib, aba):
    aba["BANC4"]["indicadores"]["inadimplencia_90d"]["valor"] = 5.3
    _rodar(bib, CERTA, CERTA, aba=aba)
    assert aba["BANC4"]["indicadores"]["inadimplencia_90d"]["periodo"] == "3T26"


def test_banco_so_da_aba_tambem_entra_e_banco_da_sec_nao(aba):
    assert tb.bancos({}, {**aba, "NUNU4": {"indicadores": {"basileia": {**_ind(1), "link": "https://www.sec.gov/x"}}}}) == ["BANC4"]
    _rodar({}, DA_ABA, DA_ABA, aba=aba)
    assert aba["BANC4"]["indicadores"]["basileia"]["valor"] == 13.9


def test_dois_leitores_com_modelo_e_instrucao_diferentes(bib, aba, monkeypatch):
    chamadas = []

    def falso(conteudo, chamar, **k):
        chamadas.append((k["modelo"], conteudo[1]["text"]))
        return json.dumps({**CERTA, **DA_ABA})
    monkeypatch.setattr(tb.fetch_banco, "_chamar_claude", falso)
    _rodar(bib, aba=aba)
    (m2, i2), (m1, i1) = chamadas
    assert m1 != m2 and "a linha usada foi" in i1 and "a linha usada foi" not in i2
    assert "3T26 = 1306664000000" in i2 and "3T26 = 5.5, 4T25 = 4.7" in i2 and "= 5.5" not in i1
