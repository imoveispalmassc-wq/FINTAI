"""A bolinha diz se o último balanço já está na conta, não há quanto tempo o robô gravou (23/12/2026)."""
import datetime as dt
import json

import pytest

import tela.dados as td
from tela.montagem_js import js_da_tela
from utils import proximo_resultado as pr

MU = {"trimestres": [{"fim": "03/12/2026", "lpa": 41.19}], "data": "17/12/2026", "atualizado_em": "18/12 17:30"}


@pytest.fixture
def cor(tmp_path, monkeypatch):
    datas, outlook = tmp_path / "datas.json", tmp_path / "outlook.json"
    monkeypatch.setattr(pr, "ARQ", datas)
    monkeypatch.setattr(td, "ARQ_OUTLOOK_TRI", outlook)

    def f(dia, c=MU, data=None, oficial=False, lido=None):
        datas.write_text(json.dumps({"MU": {"2T": {"data": data, "oficial": oficial}}} if data else {}))
        outlook.write_text(json.dumps({"MU": {"data": lido}} if lido else {}))
        return td.situacao_balanco("MU", c, dt.datetime.strptime(dia, "%d/%m/%Y").date())
    return f


def test_mu_verde_ate_o_proximo_resultado(cor):
    for dia in ("23/12/2026", "10/02/2027", "24/03/2027"):
        assert cor(dia, data="24/03/2027") == "verde"
    assert cor("25/03/2027", data="24/03/2027") == "amarela"                    # data estimada: pode ter mudado
    assert cor("26/03/2027", data="24/03/2027", oficial=True) == "vermelha"     # data oficial: já saiu
    assert cor("03/06/2027", data="24/03/2027") == "vermelha"                   # passou do prazo legal


def test_sem_data_gravada_usa_o_fim_do_trimestre(cor):
    # trimestre seguinte termina ~04/03/2027
    assert [cor(d) for d in ("23/12/2026", "15/03/2027", "16/03/2027", "02/06/2027", "03/06/2027")] == \
        ["verde", "verde", "amarela", "amarela", "vermelha"]


def test_data_do_trimestre_que_ja_entrou_nao_conta(cor):
    assert cor("23/12/2026", data="17/12/2026", oficial=True) == "verde"


def test_comunicado_novo_ja_lido_sem_o_balanco_na_conta(cor):
    assert cor("25/03/2027", data="24/03/2027", lido="24/03/2027") == "vermelha"
    assert cor("23/12/2026", lido="17/12/2026") == "verde"


def test_guidance_conta_do_comunicado_e_sem_data_nao_ha_cor(cor):
    g = {"data": "17/12/2026"}
    assert [cor(d, g) for d in ("23/12/2026", "10/03/2027", "20/04/2027")] == ["verde", "amarela", "vermelha"]
    assert cor("24/03/2027", g, data="24/03/2027") == "verde"
    assert cor("23/12/2026", {}) is None and cor("23/12/2026", {"trimestres": [{"tri": "3T26"}]}) is None


def test_nas_duas_metades_a_cor_vem_pronta_e_nao_da_idade():
    for parte in ("detalhe", "detalhe_fundo"):
        js = js_da_tela(parte)
        assert "[A.bola]" in js and "36e5" not in js.split("const bolaAtualizacao")[1].split("};")[0]
