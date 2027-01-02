"""Abrir com os últimos dados guardados e atualizar em seguida (pedido do usuário, 24/12/2026)."""
import ast
import datetime as dt
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest

from utils import simons
from utils.guardados import Guardados, mudou, pregao

FONTE = Path(__file__).parents[1].joinpath("app.py").read_text(encoding="utf-8")
FUNCOES = {n.name: ast.get_source_segment(FONTE, n) for n in ast.parse(FONTE).body if isinstance(n, ast.FunctionDef)}


def utc(dia, hora, minuto=0):
    return dt.datetime(2026, 12, dia, hora, minuto, tzinfo=dt.timezone.utc)


@pytest.mark.parametrize("ticker,quando,dia", [
    ("MU", utc(22, 14, 29), 21), ("MU", utc(22, 14, 30), 22),                # Nova York abre 9h30 = 14h30 UTC
    ("PETR4.SA", utc(22, 12, 59), 21), ("PETR4.SA", utc(22, 13, 0), 22),     # B3 abre 10h = 13h UTC
    ("MU", utc(26, 18), 25), ("MU", utc(27, 18), 25), ("MU", utc(28, 10), 25),   # fim de semana e antes da segunda abrir
    ("BRK-B", utc(23, 2), 22),                                                # noite do mesmo pregão
])
def test_pregao_em_que_o_dado_foi_feito(ticker, quando, dia):
    assert pregao(ticker, quando) == dt.date(2026, 12, dia)


def test_bolsa_sem_horario_conhecido_nunca_usa_guardado():
    g = Guardados()
    g.guardar("SAP.DE", "v", {"preco": 1}, utc(22, 15))
    assert pregao("SAP.DE", utc(22, 15)) is None and g.ler("SAP.DE", "v", utc(22, 15)) is None


def test_so_vale_no_mesmo_pregao_e_na_mesma_versao():
    g = Guardados()
    g.guardar("MU", "v1", {"preco": 1}, utc(22, 15))
    assert g.ler("MU", "v1", utc(23, 14, 29)) == ({"preco": 1}, utc(22, 15))
    assert g.ler("MU", "v1", utc(23, 14, 30)) is None               # pregão novo abriu
    assert g.ler("MU", "v2", utc(22, 16)) is None and g.ler("AAPL", "v1", utc(22, 16)) is None


def test_reserva_do_yahoo_fora_do_ar_nao_apaga_o_bom():
    g = Guardados()
    g.guardar("MU", "v", {"preco": 1}, utc(22, 15))
    g.guardar("MU", "v", {"preco": 9, "soBiblioteca": True}, utc(22, 16))
    assert g.ler("MU", "v", utc(22, 17))[0] == {"preco": 1}


def test_uma_tela_nao_mexe_nos_dados_da_outra_e_o_tamanho_e_limitado():
    g = Guardados(maximo=2)
    for t in ("A", "B", "C"):
        g.guardar(t, "v", {"lista": [1]}, utc(22, 15))
    assert g.ler("A", "v", utc(22, 15)) is None
    g.ler("C", "v", utc(22, 15))[0]["lista"].append(2)
    assert g.ler("C", "v", utc(22, 15))[0] == {"lista": [1]}


def test_varias_pessoas_abrindo_juntas_refazem_uma_vez():
    g, solta, vezes = Guardados(), threading.Event(), []
    def refaz(t):
        vezes.append(t)
        solta.wait(5)
    with ThreadPoolExecutor(4) as fila:
        fs = {id(g.refazer("MU", "v", fila, refaz)) for _ in range(5)}
        assert g.ocupado()
        solta.set()
    assert len(fs) == 1 and vezes == ["MU"] and not g.ocupado()


def test_so_a_hora_da_leitura_nao_redesenha_a_tela():
    a = {"preco": 1.0, "x": float("nan"), "atualizado": "10:00"}
    assert not mudou(a, {**a, "x": float("nan"), "atualizado": "10:05"}) and mudou(a, {**a, "preco": 1.1})


def test_espera_dos_dados_novos_so_depois_da_tela_pronta():
    assert FONTE.rstrip().endswith("terminar_atualizacao(_prontos, _refazendo, _hora, _aviso)")
    assert "pacote(" not in FUNCOES["resumo"].replace("pacote_novo(", "")
    assert all("dados_da_tela(ticker)" in FUNCOES[f] for f in ("painel", "cotacao_viva"))


def _terminar(antes, depois=None, erro=None, chegou=True, limite=60):
    """Roda o fim da página com um Streamlit de mentira. Devolve (redesenhou, último aviso)."""
    import time
    import types
    from concurrent.futures import Future

    import utils.fetch_guidance
    import utils.guardados
    f, avisos, redesenhos = Future(), [], []
    if chegou:
        f.set_exception(erro) if erro else f.set_result(depois)
    estado = {"_guardados_da_vez": {"MU": antes}}
    ns = {"time": time, "dt": dt, "utils": utils, "st": types.SimpleNamespace(
        session_state=estado, rerun=lambda: redesenhos.append(1), caption=avisos.append, fragment=lambda **k: lambda g: g)}
    exec("from __future__ import annotations\n" + FUNCOES["_conferir_atualizacao"], ns)
    volta = {"limite": time.monotonic() + limite}
    for _ in range(2):      # a 2ª volta, com tudo terminado, só repete o aviso
        ns["_conferir_atualizacao"]({"MU": antes}, {"MU": f}, utc(22, 17, 32), volta)
    assert len(redesenhos) <= 1 and avisos[-1] == avisos[-2]
    esperando = not chegou and limite > 0
    assert estado["_guardados_da_vez"] == ({"MU": antes} if esperando else {})            # terminou: daqui em diante, só dado novo
    return bool(redesenhos), avisos[-1]


def test_espera_nao_segura_a_pagina():
    """01/01/2027: com um laço de espera no fim da página, o toque em Comparar no setor (st.fragment) ficava até 60 s na fila."""
    assert "sleep" not in FUNCOES["terminar_atualizacao"] + FUNCOES["_conferir_atualizacao"] and "while" not in FUNCOES["_conferir_atualizacao"]
    assert _terminar({"preco": 1}, chegou=False) == (False, "Dados de 22/12 às 14:32. Atualizando agora...")
    assert _terminar({"preco": 1}, chegou=False, limite=0) == (False, "Dados de 22/12 às 14:32. O Yahoo Finance não respondeu agora.")


def test_dado_novo_redesenha_e_igual_so_troca_o_aviso():
    assert _terminar({"preco": 1}, {"preco": 2})[0]
    redesenhou, aviso = _terminar({"preco": 1}, {"preco": 1})
    assert not redesenhou and aviso.startswith("Dados atualizados às ")


@pytest.mark.parametrize("depois,erro", [({"preco": 9, "soBiblioteca": True}, None), (None, ConnectionError())])
def test_yahoo_fora_do_ar_mantem_a_tela_e_diz_a_hora(depois, erro):
    assert _terminar({"preco": 1}, depois, erro) == (False, "Dados de 22/12 às 14:32. O Yahoo Finance não respondeu agora.")


def test_dias_de_queda_de_uma_vez_igual_a_um_por_um():
    g = np.random.default_rng(1)
    for k in range(30):
        c = np.round(100 * np.exp(np.cumsum(g.normal(0, .02, 40 * (k % 7)))), k % 3)      # arredondado: há topos repetidos
        assert simons._dias_de_queda(c, 10) == [simons.queda_desde_topo(c[t - 10:t + 1], 10)["dias"] for t in range(10, len(c))]


def test_lista_salva_e_preparada_na_tela_inicial_uma_vez():
    from types import SimpleNamespace

    from tests.test_app import _carregar_funcao
    f, pedidos = _carregar_funcao("adiantar_minha_lista"), []
    guardados = SimpleNamespace(ler=lambda t, *a: ({}, None) if t == "MU" else None, refazer=lambda t, *a: pedidos.append(t))
    st = SimpleNamespace(session_state={"lista": []})
    f.__globals__.update(st=st, dt=dt, MAX_TICKERS=30, VERSAO_GUARDADOS="v", _guardados=lambda: guardados, _fila_de_atualizacao=lambda: None, pacote_novo=None)
    f()
    assert not pedidos and "_adiantada" not in st.session_state          # sem lista salva, nada é pedido
    st.session_state["lista"] = ["MU", "PETR4.SA", "RENT3.SA"]
    f()
    f()                                                                  # digitar na caixa refaz a página: não pede de novo
    assert pedidos == ["PETR4.SA", "RENT3.SA"]
    st.session_state["lista"].append("NVDA")
    f()
    assert pedidos[-1] == "NVDA"
