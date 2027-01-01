"""Avisos por e-mail da Minha lista (utils/avisos.py)."""
import utils.acesso
import utils.avisos as avisos

COD, LISTA = "ab" * 16, ["PETR4.SA", "MU"]


def _n8n(monkeypatch, resposta):
    pedidos = []
    monkeypatch.setattr(utils.acesso, "pedir", lambda url, corpo: pedidos.append(corpo) or resposta)
    return pedidos


def test_sem_cadastro_nao_ha_avisos():
    assert avisos.endereco({}) is None and avisos.endereco({"CADASTRO_URL": "https://x.y/z"}) == "https://x.y/z-avisos"


def test_o_aparelho_guarda_so_o_codigo_e_percebe_a_lista_mudada():
    valor = avisos.cartao(COD, LISTA)
    assert "PETR4" not in valor and avisos.ler_cartao(valor)[0] == COD
    assert not avisos.mudou(valor, LISTA[::-1]) and avisos.mudou(valor, ["MU"])      # mudar só a ordem não é mudar a lista
    assert avisos.mudou(avisos.cartao(COD, []), LISTA)      # cadastro: liga sem lista, e a primeira lista salva vai em seguida
    assert not avisos.mudou(valor, []) and not avisos.mudou("", LISTA)
    for torto in (None, "", "x|y", "A" * 32 + "|1", COD + "0|1"):
        assert avisos.ler_cartao(torto) is None


def test_pede_e_mail_aceite_e_lista():
    assert avisos.conferir("ana@site.com", True, LISTA) is None
    assert "vazia" in avisos.conferir("ana@site.com", True, []) and "e-mail" in avisos.conferir("ana@", True, LISTA)
    assert "caixa" in avisos.conferir("ana@site.com", False, LISTA)


def test_diz_o_que_ainda_falta_das_acoes_de_fora():
    assert avisos.so_datas(["PETR4.SA"]) is None and avisos.so_datas([]) is None
    assert avisos.so_datas(["PETR4.SA", "MU", "NKE", "AAPL"]) is None      # o robô já resume
    assert avisos.so_datas(["MU", "XYZW"]) == "Ainda sem documentos, só com as próximas datas: XYZW."
    assert avisos.so_datas(["XA", "XB", "XC", "XD", "XE"]).endswith("XA, XB, XC e mais 2.")
    assert avisos.so_datas(["PETR4.SA", "2330.TW"]) == "As da Ásia ainda não têm avisos."


def test_ligar_trocar_e_desligar(monkeypatch):
    pedidos = _n8n(monkeypatch, {"ok": True, "codigo": COD})
    assert avisos.ligar("u", " Ana@Site.com ", LISTA, "https://app") == COD
    assert avisos.trocar_lista("u", COD, ["MU"]) and avisos.desligar("u", COD)
    assert avisos.ligar("u", "ana@site.com", [], "https://app", cadastro=True) == COD and pedidos.pop()["cadastro"] is True
    assert pedidos[0]["cadastro"] is False and pedidos[0]["email"] == "ana@site.com" and [p["acao"] for p in pedidos] == ["ligar", "lista", "desligar"]
    assert "email" not in pedidos[1] and "email" not in pedidos[2]


def test_n8n_fora_ou_resposta_torta_nao_liga_nada(monkeypatch):
    for r in (None, {"ok": False}, {"ok": True}, {"ok": True, "codigo": "<b>"}):
        _n8n(monkeypatch, r)
        assert avisos.ligar("u", "a@b.com", LISTA, "") is None
    _n8n(monkeypatch, None)
    assert not avisos.trocar_lista("u", COD, LISTA) and not avisos.desligar("u", COD)
