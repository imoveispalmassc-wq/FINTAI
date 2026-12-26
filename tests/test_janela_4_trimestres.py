"""Comparação dos bancos usa os 4 trimestres seguidos mais recentes, não mais 4T25-3T26 fixos (26/12/2026). Valores fictícios."""
import datetime as dt

from tela.alerta_fundamentos import _inadimplencia_pontos_serie, _inadimplencia_valor_atual
from utils.banco_biblioteca import montar_alerta
from utils.biblioteca import janela_4_trimestres

INFO = {"sector": "Financial Services", "industry": "Banks - Regional"}


def _p(valor, **k):
    return {"valor": valor, "fonte": "release", "link": "https://www.rad.cvm.gov.br/x", "pagina": "p. 1", **k}


def _reg(**valor):
    return {"fonte": "release", "link": "https://www.rad.cvm.gov.br/x", "pagina": "p. 1", "data_hora": "20/02/2027 10:00", "valor": valor}


ANO = {"3T26": _p(4.0), "4T25": _p(1.0), "1T26": _p(2.0), "2T26": _p(3.0)}


def test_trimestre_novo_entra_e_o_mais_antigo_sai():
    assert janela_4_trimestres(ANO) == ["4T25", "1T26", "2T26", "3T26"]
    assert janela_4_trimestres({**ANO, "4T26": _p(5.0)}) == ["1T26", "2T26", "3T26", "4T26"]
    assert janela_4_trimestres({**ANO, "4T26": _p(5.0), "1T27": _p(6.0)}) == ["2T26", "3T26", "4T26", "1T27"]


def test_buraco_no_meio_nao_puxa_trimestre_mais_antigo():
    sem_2t = {t: p for t, p in ANO.items() if t != "2T26"}
    assert janela_4_trimestres({**sem_2t, "4T26": _p(5.0)}) == ["1T26", "3T26", "4T26"]
    assert janela_4_trimestres(None) == [] and janela_4_trimestres({"2026": _p(1.0), "5T26": _p(1.0)}) == []


def test_trimestre_novo_sem_fonte_nao_conta():
    for ruim in (_p(5.0, pagina=""), _p(None), _p(True), 5.0):
        assert janela_4_trimestres({**ANO, "4T26": ruim}) == ["4T25", "1T26", "2T26", "3T26"]


def test_inadimplencia_passa_a_usar_o_trimestre_novo_mesmo_com_valor_unico_antigo():
    dados = {"BBAS3": {"banco_inadimplencia_90d": _reg(valor=4.0, periodo="3T26", serie={**ANO, "4T26": _p(5.0)})}}
    atual = _inadimplencia_valor_atual("BBAS3", INFO, dados=dados)
    assert (atual["valor"], atual["periodo"]) == (5.0, "4T26")
    assert [p["tri"] for p in _inadimplencia_pontos_serie("BBAS3", dados=dados)] == ["1T26", "2T26", "3T26", "4T26"]
    dados["BBAS3"]["banco_inadimplencia_90d"]["valor"].update(valor=5.5, periodo="1T27")       # valor único mais novo que a série: vale ele
    assert _inadimplencia_valor_atual("BBAS3", INFO, dados=dados)["periodo"] == "1T27"


def test_lucro_do_banco_tambem_anda():
    serie = {"4T25": _p(1e9), "1T26": _p(9e9), "2T26": _p(8e9), "3T26": _p(5e9), "4T26": _p(4e9)}
    r = montar_alerta("BBAS3", "Banco do Brasil", INFO, dt.date(2027, 2, 20), {"BBAS3": {"banco_lucro_trimestral": _reg(serie=serie)}})
    assert "4T26" in str(r) and "4T25" not in str(r)
