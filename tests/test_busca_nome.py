"""Busca pelo nome da empresa na caixa de tickers (23/12/2026)."""
import json
import re

import pytest

from utils import busca_nome as bn

PETRO, ITAU = "Petróleo Brasileiro S.A. - Petrobras", "Itaú Unibanco Holding S.A."


def y(symbol, exchange, nome, tipo="EQUITY"):
    return {"symbol": symbol, "exchange": exchange, "longname": nome, "quoteType": tipo}


def yahoo(respostas):
    pedidos = []

    def consultar(termo, aproximada):
        pedidos.append((termo, aproximada))
        return respostas.get((termo, aproximada), [])
    consultar.pedidos = pedidos
    return consultar


@pytest.mark.parametrize("texto, esperado", [
    ("PETR4", "ticker"), ("petr4.sa", "ticker"), ("B3SA3", "ticker"), ("BRK-B", "ticker"), ("^BVSP", "ticker"), ("MU", "ticker"),
    ("Petrobras", "nome"), ("Banco do Brasil", "nome"), ("itaú", "nome"), ("coca-cola", "nome"), ("NVIDIA", "nome"),
    ("VALE", "duvida"), ("weg", "duvida"), ("B3", "duvida")])
def test_tipo(texto, esperado):
    assert bn.tipo(texto, {"MU"}) == esperado


def test_b3_primeiro_sem_fracionario_fundo_futuro_nem_outra_bolsa():
    c = yahoo({("petrobras", False): [
        y("PBR", "NYQ", PETRO), y("PJXC.F", "FRA", PETRO), y("PETR4.SA", "SAO", PETRO), y("PETR4F.SA", "SAO", PETRO),
        y("XX", "NMS", "Fundo", "ETF"), y("PTRBY", "PNK", PETRO), y("PETR3.SA", "SAO", PETRO)]})
    assert [(o["ticker"], o["bolsa"]) for o in bn.buscar("  Petrobrás ", c)] == [
        ("PETR4", "B3, PN"), ("PETR3", "B3, ON"), ("PBR", "NYSE"), ("PTRBY", "EUA, balcão")]
    assert c.pedidos == [("petrobras", False)]


def test_apelido_erro_de_digitacao_e_banco_na_frente():
    nu = [y("NU", "NYQ", "Nu Holdings Ltd."), y("ROXO34.SA", "SAO", "Nu Holdings Ltd.")]
    assert [o["bolsa"] for o in bn.buscar("Nubank", yahoo({("nu holdings", False): nu}))] == ["B3, BDR", "NYSE"]
    assert bn.buscar("nvidea", yahoo({("nvidea", True): [y("NVDA", "NMS", "NVIDIA")]}))[0]["ticker"] == "NVDA"
    assert bn.buscar("banco itau", yahoo({("itau", False): [y("ITUB4.SA", "SAO", ITAU)]}))[0]["ticker"] == "ITUB4"
    assert bn.buscar("xyzxyz", yahoo({})) == []


def test_nome_completo_que_so_acha_a_dos_eua_traz_a_mesma_empresa_na_b3():
    c = yahoo({("itau unibanco", False): [y("ITUB", "NYQ", ITAU)],
               ("itau", False): [y("ITSA4.SA", "SAO", "Itaúsa S.A."), y("ITUB4.SA", "SAO", ITAU), y("ITUB", "NYQ", ITAU)]})
    assert [o["ticker"] for o in bn.buscar("Itaú Unibanco", c)] == ["ITUB4", "ITUB"]


OP = [{"ticker": "VALE3", "nome": "Vale S.A.", "bolsa": "B3, ON"}, {"ticker": "VALE", "nome": "Vale S.A.", "bolsa": "NYSE"}]


def test_resolver_nunca_escolhe_pela_pessoa_e_ticker_conhecido_nao_consulta():
    def nao(_):
        raise AssertionError("não devia consultar")
    assert bn.resolver("mu", {"MU"}, nao)["ticker"] == "MU" and bn.resolver("PETR4", set(), nao)["ticker"] == "PETR4"
    r = bn.resolver("Petrobras", set(), lambda q: OP[:1])
    assert r["ticker"] is None and len(r["opcoes"]) == 1
    # é ticker nos EUA e nome no Brasil, ou só o começo de outra palavra: mostra as duas, não abre sozinho
    r = bn.resolver("vale", set(), lambda q: OP[::-1])
    assert r["ticker"] is None and [o["ticker"] for o in r["opcoes"]] == ["VALE3", "VALE"]
    assert bn.resolver("vale", {"VALE"}, nao)["ticker"] == "VALE"      # já escolhido nesta visita
    r = bn.resolver("weg", set(), lambda q: OP[:1])       # a busca não trouxe um ticker "WEG": ainda dá para abrir assim
    assert r["ticker"] is None and [(o["ticker"], bool(o["nome"])) for o in r["opcoes"]] == [("VALE3", True), ("WEG", False)]


def test_busca_fora_do_ar_nao_impede_ticker():
    for resposta in (None, []):                                        # letras soltas: um toque abre como ticker
        assert bn.resolver("val", set(), lambda q, r=resposta: r) == {
            "ticker": None, "opcoes": [{"ticker": "VAL", "nome": "", "bolsa": ""}], "falhou": False}
    assert bn.resolver("PETR4", set(), lambda q: None)["ticker"] == "PETR4"
    assert bn.resolver("Petrobras", set(), lambda q: None)["falhou"] is True
    assert bn.resolver("xyzxyz", set(), lambda q: []) == {"ticker": None, "opcoes": [], "falhou": False}


@pytest.mark.parametrize("entrada, esperado", [
    ("PETR4 MU", ["PETR4", "MU"]), ("petr4  itub4.sa", ["petr4", "itub4.sa"]), ("PETR4 vale", ["PETR4", "vale"]),
    ("PETR4 MU, AAPL", ["PETR4", "MU", "AAPL"]), ("MU MU", ["MU"]), (" , ", []),
    ("Banco do Brasil", ["Banco do Brasil"]), ("Itaú Unibanco, MU", ["Itaú Unibanco", "MU"]), ("Banco Inter", ["Banco Inter"]),
    ("PETR4 Petrobras", ["PETR4 Petrobras"]), ("rede dor", ["rede dor"])])
def test_espaco_separa_ticker_mas_nunca_nome_de_empresa(entrada, esperado):
    assert bn.separar(entrada, {"MU", "AAPL"}) == esperado


def test_trocar_com_espaco():
    assert bn.trocar("PETR4 vale MU", "vale", "VALE3", {"MU"}) == "PETR4, VALE3, MU"


def test_trocar_so_o_nome_escolhido():
    assert bn.trocar("MU, Petrobras , AAPL", "Petrobras", "PETR4") == "MU, PETR4, AAPL"
    assert bn.trocar("PETR4, Petrobras", "Petrobras", "PETR4") == "PETR4"
    assert bn.trocar("VALE", "VALE", "VALE3") == "VALE3"


def test_codigo_que_mudou_oferece_o_atual_da_mesma_empresa_e_nao_abre_sozinho():
    """26/12/2026: TRPL4 virou ISAE4 (mesmo CNPJ na CVM). Digitar o antigo dava só erro."""
    sem_busca = lambda nome: pytest.fail("não precisa da busca")  # noqa: E731
    r = bn.resolver("trpl4", set(), sem_busca)
    assert r["ticker"] is None and [o["ticker"] for o in r["opcoes"]] == ["ISAE4", "ISAE3"]          # a mesma classe primeiro
    assert r["opcoes"][0]["bolsa"] == "B3, PN" and "ISA" in r["antigo"]["nome"]
    assert bn.resolver("TRPL4.SA", {"TRPL4"}, sem_busca)["antigo"]["ticker"] == "TRPL4"              # nem salvo na lista abre
    assert bn.resolver("ISAE4", set(), sem_busca) == {"ticker": "ISAE4", "opcoes": [], "falhou": False}
    assert bn.codigo_antigo("PETR4") is None and bn.codigo_antigo("MU") is None


def test_inter_trocou_de_codigo_e_os_dados_vao_junto():
    """29/12/2026: INBR32 parou em 16/10/2026 e virou INBR34, 1 por 1 (RI do Inter)."""
    assert [o["ticker"] for o in bn.codigo_antigo("INBR32")["opcoes"]] == ["INBR34"] == [o["ticker"] for o in bn.codigo_antigo("INBR31")["opcoes"]]
    assert bn.codigo_dos_dados("INBR34.SA") == "INBR32.SA" and bn.codigo_dos_dados("INBR34") == "INBR32"
    assert bn.codigo_que_negocia("INBR32.SA") == "INBR34.SA"
    assert all(bn.codigo_dos_dados(t) == t == bn.codigo_que_negocia(t) for t in ("PETR4.SA", "MU", "ISAE4.SA", "^BVSP"))
    from utils import fechamentos
    lista = fechamentos.tickers_acompanhados()
    assert "INBR34.SA" in lista and "INBR32.SA" not in lista and len(lista) == len(set(lista))


def test_mapa_de_codigos_antigos_e_coerente():
    d = json.loads((bn.PASTA / "codigos_antigos.json").read_text(encoding="utf-8"))
    antigos = [a for e in d["empresas"].values() for a in e["antigos"]]
    atuais = {n for e in d["empresas"].values() for n in e["atuais"]}
    assert d["link"].startswith("https://dados.cvm.gov.br/") and d["conferido_em"] and len(antigos) == len(set(antigos))
    assert not set(antigos) & (atuais | bn.conhecidos())              # código que o app acompanha nunca é tratado como antigo
    assert all(re.fullmatch(r"\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}", c) and e["nome"] and e["atuais"] for c, e in d["empresas"].items())
    assert all(e["fonte"] and e["link"].startswith("https://") and e["dados_em"] in e["antigos"] and len(e["atuais"]) == 1
               for e in d["empresas"].values() if "dados_em" in e)
    assert not {"BRFS3", "LAME4", "NTCO3", "JBSS3"} & set(antigos)    # compradas por outra empresa: o código novo não é da mesma
