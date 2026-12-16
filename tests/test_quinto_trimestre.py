"""5º trimestre (pedido do usuário, 16/12/2026): além dos 4 trimestres do TTM, guardar o MESMO trimestre
do ano anterior ao último (LPA GAAP) e 5 trimestres de receita da SEC, para os quadrinhos do trimestre
usarem dado oficial em vez do Yahoo. Nada estimado: sem o dado, o quadrinho some."""
import datetime as dt

import utils.fetch_guidance as fg
from tela.modos import trimestre_oficial


def _q(tag, unid, linhas):
    return {tag: {"units": {unid: [{"form": f, "start": a, "end": b, "val": v, "filed": fl, "accn": ac}
                                   for f, a, b, v, fl, ac in linhas]}}}


# forma da NVDA (ano fiscal termina em janeiro): 4T = ano - 9 meses
LPA = [
    ("10-Q", "2025-07-28", "2025-10-26", 1.30, "2025-11-19", "0001045810-25-000230"),   # 3T FY26 (ano anterior)
    ("10-K", "2025-01-27", "2026-01-25", 4.90, "2026-02-25", "0001045810-26-000010"),
    ("10-Q", "2025-01-27", "2025-10-26", 3.14, "2025-11-19", "0001045810-25-000230"),   # 9 meses FY26
    ("10-Q", "2026-01-26", "2026-04-26", 2.39, "2026-05-28", "0001045810-26-000050"),
    ("10-Q", "2026-04-27", "2026-07-26", 2.46, "2026-08-27", "0001045810-26-000070"),
    ("10-Q", "2026-07-27", "2026-10-25", 2.70, "2026-11-19", "0001045810-26-000090"),
]
REC = [
    ("10-Q", "2025-07-28", "2025-10-26", 57.0e9, "2025-11-19", "0001045810-25-000230"),
    ("10-K", "2025-01-27", "2026-01-25", 216.0e9, "2026-02-25", "0001045810-26-000010"),
    ("10-Q", "2025-01-27", "2025-10-26", 148.0e9, "2025-11-19", "0001045810-25-000230"),
    ("10-Q", "2026-01-26", "2026-04-26", 75.0e9, "2026-05-28", "0001045810-26-000050"),
    ("10-Q", "2026-04-27", "2026-07-26", 85.0e9, "2026-08-27", "0001045810-26-000070"),
    ("10-Q", "2026-07-27", "2026-10-25", 95.0e9, "2026-11-19", "0001045810-26-000090"),
]
FATOS = {"facts": {"us-gaap": {**_q("EarningsPerShareDiluted", "USD/shares", LPA),
                               **_q("Revenues", "USD", REC)}}}
GAAP = {"status": "ok", "trimestres": [{"fim": "25/01/2026", "lpa": 1.76}, {"fim": "26/04/2026", "lpa": 2.39},
                                       {"fim": "26/07/2026", "lpa": 2.46}, {"fim": "25/10/2026", "lpa": 2.70}]}


def test_trimestrais_sec_deriva_o_4o_tri():
    tri = fg.trimestrais_sec(FATOS, "EarningsPerShareDiluted", "USD/shares")
    assert round(tri[dt.date(2026, 1, 25)]["val"], 2) == 1.76          # 4,90 - 3,14
    assert tri[dt.date(2026, 1, 25)]["q4"] == "10-K - 9 meses"


def test_quinto_trimestre_e_receita_com_link_da_sec():
    r = fg.quinto_trimestre_sec(FATOS, "0001045810", GAAP)
    a = r["trimestre_ano_antes"]
    assert a["fim"] == "26/10/2025" and a["lpa"] == 1.30 and a["tipo"] == "GAAP"
    assert a["url"] == "https://www.sec.gov/Archives/edgar/data/1045810/000104581025000230/"
    rec = r["receita_trimestres"]
    assert [x["fim"] for x in rec] == ["26/10/2025", "25/01/2026", "26/04/2026", "26/07/2026", "25/10/2026"]
    assert rec[1]["valor"] == 68.0e9 and rec[1]["q4"] == "10-K - 9 meses"   # 216 - 148
    assert r["receita_fonte"] == "SEC 10-Q/10-K, receita (Revenues)"


def test_sem_o_mesmo_trimestre_do_ano_anterior_nao_inventa():
    fatos = {"facts": {"us-gaap": _q("EarningsPerShareDiluted", "USD/shares", LPA[3:])}}
    assert fg.quinto_trimestre_sec(fatos, "1", GAAP) == {}


def test_tela_usa_so_o_dado_oficial():
    reg = {**GAAP, **fg.quinto_trimestre_sec(FATOS, "0001045810", GAAP)}
    t = trimestre_oficial(reg)
    assert t["lucroTrimestre"] == round((2.70 / 1.30 - 1) * 100, 2)        # +107,69%
    assert t["receitaTrimestre"] == round((95 / 57 - 1) * 100, 2)          # +66,67%
    assert (t["trimestreFim"], t["trimestreAntes"]) == ("25/10/2026", "26/10/2025")
    assert trimestre_oficial(None)["lucroTrimestre"] is None               # sem SEC: some (nada do Yahoo)


def test_prejuizo_no_ano_anterior_nao_vira_porcentagem():
    reg = {**GAAP, "trimestre_ano_antes": {"fim": "26/10/2025", "lpa": -0.5}}
    assert trimestre_oficial(reg)["lucroTrimestre"] is None


def test_quadrinhos_somem_sem_dado():
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "${tem(L.receitaTrimestre) || tem(L.lucroTrimestre) ?" in js
    assert "Lucro por ação no trimestre" in js and "Fonte: ${L.trimestreFonte}" in js


def test_card_ultimos_trimestres():
    reg = {**GAAP, **fg.quinto_trimestre_sec(FATOS, "0001045810", GAAP)}
    t5 = trimestre_oficial(reg)["trimestres5"]
    assert [x["fim"] for x in t5] == ["26/10/2025", "25/01/2026", "26/04/2026", "26/07/2026", "25/10/2026"]
    assert t5[0]["anoAntes"] and t5[0]["lpa"] == 1.30 and t5[0]["receita"] == 57.0e9
    assert t5[1]["receita"] == 68.0e9 and not t5[-1]["anoAntes"]
    from tela.montagem_js import js_da_tela
    assert "Últimos trimestres" in js_da_tela("detalhe")


def test_card_sem_quinto_trimestre_mostra_so_os_4():
    t5 = trimestre_oficial(GAAP)["trimestres5"]
    assert len(t5) == 4 and all(x["receita"] is None for x in t5)
