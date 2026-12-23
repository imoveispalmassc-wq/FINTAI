"""EUA já salvo não pode ficar com lucro de um período e LPA de outro (caso MU, 23/12/2026)."""
import datetime as dt
import json

import pytest

import utils.dados_fixos as df
from tela.dados import dados_fixos_tela
from tela.montagem_js import js_da_tela
from utils.fixos_cvm import atualizar_eua
from utils.revisao_pr import revisar

HOJE = dt.date(2026, 12, 23)
VELHO = {"acoes_total": 1.0e9, "lucro_12m": 84e9, "dividendo_12m": 0.53, "data_ultimo_balanco": "03/09/2026", "moeda_resultado": "USD",
         "trimestres": [{"fim": "03/09/2026", "valor": 37e9}]}
NOVO = {"status": "ok", "acoes_total": 1.1e9, "lucro_12m": 126e9, "dividendo_12m": 0.6, "data_ultimo_balanco": "03/12/2026",
        "moeda_resultado": "USD", "trimestres": [{"fim": "03/12/2026", "valor": 47e9}], "link": "https://data.sec.gov/x.json"}


def _obter(monkeypatch, tmp_path, buscar, recente="03/12/2026"):
    monkeypatch.setattr(df, "ARQ", tmp_path / "d.json")
    df.ARQ.write_text(json.dumps({"MU": VELHO}))
    r = df.obter("MU", HOJE, None, buscar_eua=buscar, buscar_data_mais_recente=lambda: recente)
    assert json.loads(df.ARQ.read_text()) == {"MU": VELHO}                 # o arquivo versionado só muda por PR
    return r


def test_trimestre_novo_na_sec_troca_o_registro_inteiro_na_tela(monkeypatch, tmp_path):
    r = _obter(monkeypatch, tmp_path, lambda t, h: NOVO)
    assert (r["lucro_12m"], r["acoes_total"], r["dividendo_12m"], r["avisoBalancoNovo"]) == (126e9, 1.1e9, 0.6, None)
    assert dados_fixos_tela(r, 900.0, "USD")["lucroAte"] == "03/12/2026"


def _cai(t, h):
    raise OSError("SEC fora")


@pytest.mark.parametrize("buscar", [_cai, lambda t, h: {"status": "nao_encontrado"}, lambda t, h: {"status": "ok", **VELHO}])
def test_sem_conseguir_ler_o_novo_fica_o_salvo_com_aviso(monkeypatch, tmp_path, buscar):
    r = _obter(monkeypatch, tmp_path, buscar)
    assert r["lucro_12m"] == 84e9 and "Balanço novo" in r["avisoBalancoNovo"]


def test_em_dia_nao_busca_de_novo(monkeypatch, tmp_path):
    assert _obter(monkeypatch, tmp_path, lambda t, h: pytest.fail("não busca"), "03/09/2026")["lucro_12m"] == 84e9


def test_robo_atualiza_so_o_americano_com_trimestre_novo():
    tab = {"MU": VELHO, "AAPL": {**VELHO, "data_ultimo_balanco": "03/12/2026"}, "BBAS3": {"lucro_12m": 1.0}}
    nova, rel = atualizar_eua(HOJE, tab, buscar=lambda t, h: NOVO)
    assert nova["MU"]["lucro_12m"] == 126e9 and "status" not in nova["MU"] and "ATUALIZADO" in rel["MU"]
    assert nova["AAPL"] == tab["AAPL"] and nova["BBAS3"] == tab["BBAS3"] and set(rel) == {"MU", "AAPL"}
    assert revisar(tab, nova, arquivo="dados_fixos.json")["passou"]
    assert atualizar_eua(HOJE, tab, buscar=_cai)[0] == tab


def test_card_do_lucro_mostra_o_periodo():
    js = js_da_tela("detalhe_fundo")
    assert "· até ${lucroAte}" in js and "o LPA já vai até ${lpaMaisNovo}" in js
