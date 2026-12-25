"""Busca pelo nome da empresa na caixa de tickers (23/12/2026)."""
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
