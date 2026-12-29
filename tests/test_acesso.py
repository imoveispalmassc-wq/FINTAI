"""Entrada do app: Beta com cadastro, PRO com código (utils/acesso.py)."""
import datetime as dt

import pytest
import requests

import utils.acesso as acesso

HOJE, URL = dt.date(2026, 12, 29), "https://exemplo.invalid/x"


class _Resposta:
    def __init__(self, dados, status=200):
        self.dados, self.status_code = dados, status

    def json(self):
        if isinstance(self.dados, Exception):
            raise self.dados
        return self.dados


@pytest.fixture
def responder(monkeypatch):
    pedidos = []

    def troca(dados, status=200):
        def post(url, json, timeout):
            pedidos.append(json)
            if isinstance(dados, requests.RequestException):
                raise dados
            return _Resposta(dados, status)
        monkeypatch.setattr(acesso.requests, "post", post)
        return pedidos
    return troca


def test_sem_secret_nao_existe_entrada():
    class Quebra:
        def get(self, _):
            raise FileNotFoundError
    assert acesso.endereco({}) is None and acesso.endereco(Quebra()) is None
    assert acesso.endereco({"CADASTRO_URL": "http://sem-cadeado"}) is None and acesso.endereco({"CADASTRO_URL": f" {URL} "}) == URL


def test_passe_so_vale_com_a_assinatura_certa():
    p = acesso.passe("beta", HOJE + dt.timedelta(days=30), URL)
    assert acesso.ler_passe(p, URL, HOJE) == {"plano": "beta", "ate": dt.date(2027, 1, 28), "vencido": False}
    assert acesso.ler_passe(p, URL, dt.date(2027, 1, 28))["vencido"] is False and acesso.ler_passe(p, URL, dt.date(2027, 1, 29))["vencido"] is True
    for falso in (p.replace("beta", "pro"), p.replace("2027", "2099"), p + "0", "pro|2099-01-01|", "pro|2099-01-01|é", "", None, "x"):
        assert acesso.ler_passe(falso, URL, HOJE) is None
    assert acesso.ler_passe(p, URL + "outra", HOJE) is None


def test_cadastro_confere_o_que_falta():
    assert acesso.conferir_cadastro("Ana", "ana@site.com.br", True) is None
    assert "nome" in acesso.conferir_cadastro(" ", "ana@site.com", True)
    assert all("e-mail" in acesso.conferir_cadastro("Ana", e, True) for e in ("ana", "ana@site", "a b@site.com", "@site.com"))
    assert "caixa" in acesso.conferir_cadastro("Ana", "ana@site.com", False)


def test_prazo_e_o_da_tabela(responder):
    pedidos = responder({"ok": True, "ate": "2027-01-28", "novo": True})
    assert acesso.cadastrar(URL, " Ana ", " ANA@Site.com ", HOJE) == {"estado": "ok", "ate": dt.date(2027, 1, 28), "novo": True}
    assert pedidos == [{"acao": "beta", "nome": "Ana", "email": "ana@site.com", "aceite": True}]
    responder({"ok": True, "ate": "2026-12-01"})
    assert acesso.cadastrar(URL, "Ana", "ana@site.com", HOJE)["estado"] == "vencido"


@pytest.mark.parametrize("dados, status", [(requests.Timeout(), 200), ({"ok": True}, 500), (ValueError(), 200), ({"message": "x"}, 200), ([], 200)])
def test_n8n_fora_do_ar_nunca_vira_recusa(responder, dados, status):
    responder(dados, status)
    assert acesso.cadastrar(URL, "Ana", "ana@site.com", HOJE) == {"estado": "fora"} and acesso.entrar_com_codigo(URL, "ABC") == "fora"


def test_codigo_certo_e_errado(responder):
    pedidos = responder({"ok": True})
    assert acesso.entrar_com_codigo(URL, " fint-abc ") == "ok" and pedidos[-1] == {"acao": "pro", "codigo": "FINT-ABC"}
    responder({"ok": False})
    assert acesso.entrar_com_codigo(URL, "x") == "errado"
