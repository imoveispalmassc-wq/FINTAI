"""Bloco "Final: juros dos EUA" do Estudo (28/12/2026, pedido do usuário)."""
import datetime as dt
import json

import pandas as pd
import pytest

from tela.estudo_visual import html
from tests.test_estudo import _p, eua
from tests.test_estudo_visual import _montar
from utils import juros_eua as j

DATAS = json.loads(j.AGENDA.read_text(encoding="utf-8"))
HOJE = dt.date(2026, 12, 28)
FUTUROS = {"ZQZ26.CBT": 95.9325, "ZQF27.CBT": 95.835, "ZQG27.CBT": 95.65, "ZQH27.CBT": 95.565, "ZQJ27.CBT": 95.46}
REUNIOES = [dt.date.fromisoformat(d) for d in DATAS["fed"]]


def test_agenda_tem_fonte_oficial_e_datas_validas():
    assert all("https://www.whitehouse.gov/" in v or "https://www.federalreserve.gov/" in v for k, v in DATAS["_fontes"].items() if k != "conferido_em")
    for k in j.NOMES:
        dias = [dt.date.fromisoformat(d) for d in DATAS[k]]
        assert dias == sorted(set(dias)) and all(d.weekday() < 5 for d in dias), k
    assert [len(DATAS[k]) for k in ("emprego", "cpi", "pce")] == [12, 12, 12]


def test_agenda_na_hora_de_brasilia_com_e_sem_horario_de_verao():
    a = j.agenda(DATAS, dt.datetime(2026, 12, 28, tzinfo=dt.timezone.utc))
    assert [(x["dia"], x["nome"], x["hora"], x["fed"]) for x in a] == [
        ("08/01", "Emprego", "10h30", False), ("13/01", "Inflação (CPI)", "10h30", False), ("27/01", "Decisão do Fed", "16h", True)]
    assert [x["hora"] for x in j.agenda(DATAS, dt.datetime(2027, 4, 1, tzinfo=dt.timezone.utc))][:2] == ["9h30", "9h30"]
    depois = j.agenda(DATAS, dt.datetime(2027, 1, 27, 19, 1, tzinfo=dt.timezone.utc))      # a decisão das 16h já saiu
    assert depois[0]["nome"] == "Inflação (PCE)" and j.agenda(DATAS, dt.datetime(2028, 1, 1, tzinfo=dt.timezone.utc)) == []


def test_chance_de_alta_e_de_corte_pelos_contratos():
    assert j.chances(FUTUROS, REUNIOES, HOJE) == [{"mes": "janeiro", "tipo": "alta", "pct": 85}, {"mes": "março", "tipo": "alta", "pct": 75}]
    corte = {k: 95.86 for k in FUTUROS} | {"ZQF27.CBT": 95.86 + .25 * 4 / 31, "ZQG27.CBT": 96.11}
    assert j.chances(corte, REUNIOES, HOJE)[0] == {"mes": "janeiro", "tipo": "corte", "pct": 100}
    igual = j.chances({k: 95.86 for k in FUTUROS}, REUNIOES, HOJE)
    assert [c["pct"] for c in igual] == [0, 0]
    assert j.chances({}, REUNIOES, HOJE) == [] and len(j.chances({k: v for k, v in FUTUROS.items() if k != "ZQH27.CBT"}, REUNIOES, HOJE)) == 1
    # todas as reuniões do ano têm conta possível, com qualquer mistura de meses vizinhos
    todos = {j.contrato(2026, 12): 95.86} | {j.contrato(2027, m): 95.86 for m in range(1, 13)} | {j.contrato(2028, 1): 95.86}
    assert len(j.chances(todos, REUNIOES, HOJE, 8)) == 8


def test_faixa_e_expectativa_do_fed():
    linha = '<th>Level (%)</th></tr></thead><tbody> <tr> <td>December 10</td> <td>25</td> <td>0</td> <td class="stub">4.00-4.25</td> </tr><tr><td>3.75-4.00</td></tr>'
    assert j.faixa_atual(linha) == (4.0, 4.25) and j.faixa_atual("<html>fora do ar</html>") is None
    dias = pd.bdate_range("2026-08-01", periods=80)
    dois, fed = pd.Series(4.85, dias), pd.Series([3.89, 4.14], dias[-2:])
    assert j.expectativa(dois, fed) == {"espera": "alta", "rumo": "estável", "doisAnos": 4.85, "doisAnosAntes": 4.85}
    dois.iloc[-1] = 3.89
    assert j.expectativa(dois, fed) == {"espera": "corte", "rumo": "caiu", "doisAnos": 3.89, "doisAnosAntes": 4.85}
    assert j.expectativa(dois.iloc[-10:], fed) == {"espera": "corte"} and j.expectativa(dois[:0], fed) == {}


def test_h15_vazio_tenta_de_novo(monkeypatch):
    csv = '"a","b"\n' * 5 + '"Time Period","X"\n2026-12-22,4.85\n'
    respostas = iter(["", "", csv])
    monkeypatch.setattr(j.time, "sleep", lambda s: None)
    monkeypatch.setattr(j, "_baixar", lambda url: next(respostas))
    assert j._h15("s", "X", HOJE).iloc[-1] == 4.85
    monkeypatch.setattr(j, "_baixar", lambda url: "")
    with pytest.raises(RuntimeError):
        j._h15("s", "X", HOJE)


def test_fonte_fora_do_ar_deixa_so_a_agenda(monkeypatch):
    def cai(*a):
        raise OSError
    for nome in ("_baixar", "_futuro"):
        monkeypatch.setattr(j, nome, cai)
    r = j.quadro(dt.datetime(2026, 12, 28, 12, tzinfo=dt.timezone.utc))
    assert r["faixa"] is None and r["chances"] == [] and "espera" not in r and len(r["agenda"]) == 3


def test_bloco_em_todas_as_acoes_dos_eua():
    juros = {"faixa": (4.0, 4.25), "espera": "alta", "rumo": "estável", "doisAnos": 4.85, "doisAnosAntes": 4.87, "chances": [{"mes": "janeiro", "tipo": "alta", "pct": 85}, {"mes": "março", "tipo": "corte", "pct": 10}],
             "agenda": [{"dia": "08/01", "nome": "Emprego", "hora": "10h30", "fed": False}, {"dia": "27/01", "nome": "Decisão do Fed", "hora": "16h", "fed": True}]}
    t = html({**_montar(eua()), "juros": juros})
    assert all(x in t for x in ("Final: juros dos EUA", "Alta esperada", "4,00 a 4,25%", "Alta em janeiro", "85%", "Corte em março", "10h30", "Decisão do Fed", "Juro de 2 anos", "4,85%", "estável: era 4,87% há 3 meses")) and "Expectativa" not in t
    assert not any(x in t.lower() for x in ("compr", "vend", "oportunidade"))
    assert "juros dos EUA" in html({**_montar({**eua(), "lpa": -1.0}), "juros": juros})          # parou no Crescimento: mesmo desenho
    assert "juros dos EUA" not in html({**_montar(_p()), "juros": juros})                         # sem a entrada, sem o bloco
    assert "juros dos EUA" not in html({**_montar(eua()), "juros": {}}) and "juros dos EUA" not in html(_montar(eua()))
    so_agenda = html({**_montar(eua()), "juros": {"agenda": juros["agenda"]}})
    assert "Só informa" in so_agenda and "Juro hoje" not in so_agenda
