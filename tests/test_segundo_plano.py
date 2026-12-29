"""29/12/2026: o Banco Central levava 30 s para responder e as ações do Brasil não abriam."""
import threading
import time

from utils.segundo_plano import SegundoPlano


def test_fonte_lenta_nao_segura_a_tela_e_entra_na_proxima_leitura():
    s, solta, vezes = SegundoPlano(), threading.Event(), []

    def lenta():
        vezes.append(1)
        solta.wait(5)
        return "dado"
    inicio = time.monotonic()
    assert s.ler("x", lenta, espera=0.05) is None and s.ler("x", lenta, espera=0.05) is None      # a segunda pessoa nem espera
    assert time.monotonic() - inicio < 1 and len(vezes) == 1                                       # e não repete o pedido
    solta.set()
    s._itens["x"]["pedido"].result(2)
    assert s.ler("x", lenta) == "dado" and len(vezes) == 1


def test_parcial_serve_mas_e_pedida_de_novo():
    s, respostas = SegundoPlano(), iter([{"falhas": ["ipca"]}, {"falhas": []}])
    ler = lambda nova: s.ler("x", lambda: next(respostas), serve=lambda r: not r["falhas"], nova_tentativa=nova)      # noqa: E731
    assert ler(60) == {"falhas": ["ipca"]} and ler(60) == {"falhas": ["ipca"]}
    assert ler(0) == {"falhas": []}


def test_vencida_continua_na_tela_se_a_nova_falha():
    s = SegundoPlano()

    def cai():
        raise ConnectionError
    assert s.ler("x", lambda: 1) == 1
    assert s.ler("x", cai, validade=0) == 1
    assert SegundoPlano().ler("y", cai) is None


def test_guarda_so_as_mais_novas():
    s = SegundoPlano()
    for k in range(20):
        assert s.ler(k, lambda k=k: k) == k
    assert len(s._itens) <= 13 and 19 in s._itens
