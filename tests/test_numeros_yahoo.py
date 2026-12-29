"""Biblioteca dos números que só o Yahoo tem (utils/numeros_yahoo.py): salva no fim do pregão, revisa no dia seguinte."""
import datetime as dt
import json

import pandas as pd
import pytest

from utils import numeros_yahoo as ny

HOJE = dt.date(2026, 12, 30)


def _em(dia, hora=22):
    return dt.datetime(2026, 12, dia, hora, tzinfo=dt.timezone.utc)


def _lentos(lucro=100.0, est=5.0):
    s = pd.Series([90.0, lucro], index=pd.to_datetime(["2026-06-30", "2026-09-30"]))
    fixa = pd.Series([90.0, 100.0], index=s.index)
    return {"lpa_tri": fixa / 10, "lucro_tri": s, "receita_tri": s * 5, "divida": {"liquida": 1.5, "vezes": None, "ate": "30/09/2026"},
            "lpa_anual": fixa, "receita_anual": fixa, "est_cresc": None, "est_receita": None,
            "est_lucro": pd.DataFrame({"avg": [est], "numberOfAnalysts": [7], "currency": ["USD"], "low": [float("nan")]}, index=["0y"])}


INFO = {"trailingEps": 2.0, "earningsGrowth": .2, "currency": "USD", "industry": "Banks", "regularMarketPrice": 50.0, "trailingPE": 25.0}


def test_ida_e_volta_mantem_o_formato_e_nao_guarda_nada_da_cotacao():
    g = json.loads(json.dumps(ny.agrupar(INFO, _lentos())))
    assert "regularMarketPrice" not in g["ficha"] and "trailingPE" not in g["ficha"]
    pd.testing.assert_series_equal(ny.de_json(g["trimestres"]["lucro_tri"]), _lentos()["lucro_tri"], check_freq=False)
    est = ny.de_json(g["estimativas"]["est_lucro"])
    assert est.loc["0y", "avg"] == 5 and est.loc["0y", "currency"] == "USD" and pd.isna(est.loc["0y", "low"])
    assert g["trimestres"]["divida"] == {"liquida": 1.5, "vezes": None, "ate": "30/09/2026"}


def test_salva_no_fim_do_pregao_e_confere_no_dia_seguinte():
    reg, mudou = ny.juntar(None, ny.agrupar(INFO, _lentos()), _em(28), "MU")
    assert mudou == [] and not reg["grupos"]["trimestres"]["conferido"]
    igual, _ = ny.juntar(reg, ny.agrupar(INFO, _lentos()), _em(29, 7))
    assert igual["grupos"]["trimestres"] | {"valores": 0} == {"visto": "2026-12-29", "conferido": True, "valores": 0}
    revisto, mudou = ny.juntar(reg, ny.agrupar(INFO, _lentos(lucro=130.0)), _em(29, 7))        # a revisão corrige o que ainda não estava conferido
    assert mudou == ["trimestres"] and revisto["grupos"]["trimestres"]["valores"]["lucro_tri"]["serie"][-1][1] == 130


def test_conferido_so_muda_com_duas_leituras_iguais():
    reg, _ = ny.juntar(None, ny.agrupar(INFO, _lentos()), _em(27), "MU")
    reg, _ = ny.juntar(reg, ny.agrupar(INFO, _lentos()), _em(28, 7))
    def lucro(r):
        return r["grupos"]["trimestres"]["valores"]["lucro_tri"]["serie"][-1][1]
    um, mudou = ny.juntar(reg, ny.agrupar(INFO, _lentos(lucro=9.0, est=6.0)), _em(28))
    assert lucro(um) == 100 and mudou == [] and um["grupos"]["estimativas"]["valores"]["est_lucro"]["tabela"]["valores"][0][0] == 6
    voltou, _ = ny.juntar(um, ny.agrupar(INFO, _lentos()), _em(29, 7))
    assert lucro(voltou) == 100 and "espera" not in voltou["grupos"]["trimestres"]
    dois, mudou = ny.juntar(um, ny.agrupar(INFO, _lentos(lucro=9.0)), _em(29, 7))
    assert lucro(dois) == 9 and mudou == ["trimestres"] and dois["grupos"]["trimestres"]["conferido"]
    insiste, _ = ny.juntar(um, ny.agrupar(INFO, _lentos(lucro=8.0)), _em(31))
    assert lucro(insiste) == 8


def test_leitura_vazia_ou_pela_metade_nao_apaga_o_salvo():
    reg, _ = ny.juntar(None, ny.agrupar(INFO, _lentos()), _em(28), "MU")
    assert ny.agrupar({"currency": "USD"}, None) == {}
    assert ny.juntar(reg, {}, _em(29))[0] == reg
    metade = ny.agrupar({}, {**_lentos(), "receita_tri": None})
    r, _ = ny.juntar(reg, metade, _em(29), inteiro=False)                      # alguma consulta falhou: o grupo sem a receita não conta
    assert r["grupos"]["trimestres"] == reg["grupos"]["trimestres"] and r["grupos"]["anos"]["conferido"]
    assert "trimestres" in ny.juntar(None, metade, _em(29), inteiro=False)[0]["grupos"]        # banco não tem dívida: salva o que tem


def test_tela_usa_o_salvo_so_no_grupo_que_nao_veio():
    reg, _ = ny.juntar(None, ny.agrupar(INFO, _lentos()), _em(28), "MU")
    nada = {"info": {"regularMarketPrice": 51.0, "currency": None}}
    d = ny.completar(nada, reg, HOJE)
    assert d["info"]["trailingEps"] == 2 and d["info"]["regularMarketPrice"] == 51 and d["info"]["currency"] == "USD"
    assert d["lucro_tri"].iloc[-1] == 100 and d["numeros_salvos_em"] == "28/12/2026" and "numeros_salvos_em" not in nada
    # a ficha veio sem o crescimento do lucro (empresa com prejuízo não tem): o salvo não entra no lugar
    veio = {"info": {"trailingEps": -1.0}, **_lentos()}
    assert ny.grupos_vazios(veio) == [] and "earningsGrowth" not in ny.completar(veio, reg, HOJE)["info"]


@pytest.mark.parametrize("hoje, desdobrou", [(dt.date(2027, 2, 20), None), (HOJE, dt.date(2026, 12, 29))])
def test_salvo_velho_ou_de_antes_do_desdobramento_nao_entra(hoje, desdobrou):
    reg, _ = ny.juntar(None, ny.agrupar(INFO, _lentos()), _em(28), "MU")
    assert ny.completar({"info": {}}, reg, hoje, desdobrou) == {"info": {}}
    assert ny.completar({"info": {}}, None, HOJE) == {"info": {}}


def test_robo_comeca_por_quem_espera_ha_mais_tempo_e_para_se_o_yahoo_recusar(tmp_path):
    g, ordem = ny.agrupar(INFO, _lentos()), []
    def ler(t):
        ordem.append(t)
        return g, True
    ny.atualizar(tmp_path, ["A", "B"], _em(28), ler)
    rel = ny.atualizar(tmp_path, ["A", "B", "C"], _em(29), ler)
    assert set(ordem[2:]) == {"A", "B", "C"} and rel["lidas"] == 3 and json.loads((tmp_path / "A.json").read_text())["grupos"]["anos"]["conferido"]
    antes = (tmp_path / "A.json").read_text()
    muitas = [f"T{i}" for i in range(40)] + ["A"]
    rel = ny.atualizar(tmp_path, muitas, _em(30), lambda t: ({}, True))
    assert rel["lidas"] == 0 and len(rel["nao_lidas"]) > 20 and (tmp_path / "A.json").read_text() == antes
    (tmp_path / "A.json").write_text("{quebrado")
    assert ny.atualizar(tmp_path, ["A"], _em(30), ler)["ilegiveis"] == ["A"] and (tmp_path / "A.json").read_text() == "{quebrado"
    assert "Sem resposta" in ny.relatorio(rel)
