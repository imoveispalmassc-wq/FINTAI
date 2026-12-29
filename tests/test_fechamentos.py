"""Biblioteca de fechamentos (ramo dados-fechamentos): o app não quebra quando o Yahoo falha."""
import datetime as dt
import json

import numpy as np
import pandas as pd
import pytest

import utils.fechamentos as fe

NOITE = dt.datetime(2026, 12, 23, 1, 0, tzinfo=dt.timezone.utc)        # 22/12, 20h em NY e 22h em SP
MANHA = dt.datetime(2026, 12, 23, 11, 20, tzinfo=dt.timezone.utc)
PREGAO = dt.datetime(2026, 12, 22, 17, 0, tzinfo=dt.timezone.utc)      # 12h em NY


def _hist(fechamentos: dict, **por_dia) -> pd.DataFrame:
    df = pd.DataFrame([{"Open": c, "High": c * 1.01, "Low": c * 0.99, "Close": c, "Adj Close": c, "Volume": 10,
                        "Dividends": 0.0, "Stock Splits": 0.0} for c in fechamentos.values()],
                      index=pd.DatetimeIndex(list(fechamentos)))
    for dia, campos in por_dia.items():
        for k, v in campos.items():
            df.loc[dia.replace("_", "-").strip("-"), k] = v
    return df


def _reg(*dias, fuso="America/New_York", ticker="MU"):
    return {"ticker": ticker, "fonte": fe.FONTE, "fuso": fuso, "dias": list(dias)}


def _dia(d, c, *, div=0, split=0, prov=False):
    return [d, c, c * 1.01, c * 0.99, c, 10, div, split] + ([1] if prov else [])


# ------------------------------------------------------------ gravação
def test_pregao_aberto_nao_entra_e_dia_da_noite_fica_provisorio():
    h = _hist({"2026-12-21": 800.0, "2026-12-22": 774.0})
    assert [x[0] for x in fe.juntar(_reg(), h, PREGAO)[0]["dias"]] == ["2026-12-21"]
    noite = fe.juntar(_reg(), h, NOITE)[0]["dias"]
    assert [len(x) for x in noite] == [8, 9]                      # hoje provisório, ontem confirmado
    h.loc["2026-12-22", "Close"] = 773.92
    manha = fe.juntar(_reg(*noite), h, MANHA)[0]["dias"]
    assert manha[-1][4] == 773.92 and len(manha[-1]) == 8


@pytest.mark.parametrize("campos", [{"Close": np.nan}, {"High": 0.0, "Low": 0.0}, {"Close": 0.0}, {"Close": 900.0}])
def test_dia_vazio_zerado_ou_fora_da_faixa_nao_entra(campos):
    h = _hist({"2026-12-21": 800.0, "2026-12-22": 774.0}, **{"_2026_12_22": campos})
    assert [x[0] for x in fe.juntar(_reg(), h, MANHA)[0]["dias"]] == ["2026-12-21"]


def test_fechamento_confirmado_nunca_e_trocado():
    reg, avisos, _ = fe.juntar(_reg(_dia("2026-12-21", 800.0)), _hist({"2026-12-21": 750.0}), MANHA)
    assert reg["dias"][0][4] == 800.0 and "mantido o salvo" in avisos[0]
    assert fe.juntar(_reg(_dia("2026-12-21", 800.0)), _hist({"2026-12-21": 801.0}), MANHA)[1] == []


def test_salto_absurdo_espera_o_pregao_seguinte_confirmar():
    salvo = _reg(_dia("2026-12-18", 1200.0))
    reg, avisos, _ = fe.juntar(salvo, _hist({"2026-12-21": 272.0}), MANHA)
    assert len(reg["dias"]) == 1 and "espera" in avisos[0]
    reg, avisos, _ = fe.juntar(salvo, _hist({"2026-12-21": 272.0, "2026-12-22": 1210.0}), MANHA)     # era erro do Yahoo
    assert len(reg["dias"]) == 1 and avisos
    reg, avisos, _ = fe.juntar(salvo, _hist({"2026-12-21": 272.0, "2026-12-22": 260.0}), MANHA)      # queda real (AMER3, 2023)
    assert len(reg["dias"]) == 3 and not avisos


def test_carga_inicial_nao_para_numa_queda_real():
    assert len(fe.juntar(_reg(), _hist({"2026-12-21": 1200.0, "2026-12-22": 272.0}), MANHA)[0]["dias"]) == 2


def test_robo_parado_por_dias_nao_deixa_buraco(tmp_path):
    _rodar(tmp_path, _hist({"2026-12-01": 800.0}))
    pedidos = []
    def baixar(ts, **k):
        pedidos.append(k)
        return {"MU": _hist({"2026-12-01": 800.0, "2026-12-02": 801.0, "2026-12-22": 774.0})} if ts else {}
    fe.atualizar(tmp_path, ["MU"], MANHA, baixar=baixar, info=lambda t: {})
    assert "start" in pedidos[0] and len(json.loads((tmp_path / "MU.json").read_text())["dias"]) == 3


def test_carga_inicial_aceita_desdobramento_antigo():
    h = _hist({"2026-12-21": 80.0, "2026-12-22": 81.0}, **{"_2026_12_21": {"Stock Splits": 10.0}})
    reg, avisos, recarregar = fe.juntar(_reg(), h, MANHA)
    assert len(reg["dias"]) == 2 and not avisos and not recarregar


def test_desdobramento_novo_regrava_o_historico_so_se_bater_com_o_fator():
    velho = _reg(_dia("2015-01-02", 100.0), _dia("2026-12-18", 790.0), _dia("2026-12-21", 800.0))
    split = {"_2026_12_22": {"Stock Splits": 10.0}}
    assert fe.juntar(velho, _hist({"2026-12-22": 80.0}, **split), MANHA)[2] is True
    certo = _hist({"2026-12-18": 79.0, "2026-12-21": 80.0, "2026-12-22": 81.0}, **split)
    reg, avisos = fe.recarregar(velho, certo, MANHA)
    assert [x[4] for x in reg["dias"]] == [10.0, 79.0, 80.0, 81.0] and not avisos    # o dia antigo também muda de base
    errado = _hist({"2026-12-18": 790.0, "2026-12-21": 800.0, "2026-12-22": 81.0}, **split)
    reg, avisos = fe.recarregar(velho, errado, MANHA)
    assert reg == velho and "não bate" in avisos[0]


def _rodar(pasta, hist, agora=MANHA, info=None):
    return fe.atualizar(pasta, ["MU"], agora, baixar=lambda ts, **k: {"MU": hist} if ts else {},
                        info=lambda t: info or {"currency": "USD", "trailingEps": 9.9})


def test_robo_grava_so_identificacao_e_nao_reescreve_sem_mudanca(tmp_path):
    h = _hist({"2026-12-21": 800.0, "2026-12-22": 774.0})
    assert _rodar(tmp_path, h)["mudaram"] == 1
    reg = json.loads((tmp_path / "MU.json").read_text())
    assert reg["cadastro"] == {"currency": "USD"} and len(reg["dias"]) == 2
    assert _rodar(tmp_path, h)["mudaram"] == 0


def test_robo_completa_o_dia_sem_fechamento_com_a_cotacao_do_mesmo_dia(tmp_path):
    h = _hist({"2026-12-21": 800.0, "2026-12-22": 774.0}, **{"_2026_12_22": {"Close": np.nan}})
    q = int(pd.Timestamp("2026-12-22 16:00", tz="America/New_York").timestamp())
    _rodar(tmp_path, h, NOITE, {"regularMarketPrice": 773.915, "regularMarketTime": q, "exchangeTimezoneName": "America/New_York"})
    assert json.loads((tmp_path / "MU.json").read_text())["dias"][-1][4] == 773.915


def test_robo_sem_resposta_do_yahoo_nao_apaga_nada(tmp_path):
    _rodar(tmp_path, _hist({"2026-12-21": 800.0}))
    antes = (tmp_path / "MU.json").read_text()
    rel = fe.atualizar(tmp_path, ["MU"], MANHA, baixar=lambda ts, **k: {}, info=lambda t: {})
    assert (tmp_path / "MU.json").read_text() == antes and rel["sem_dado"] == ["MU"]
    (tmp_path / "MU.json").write_text("{quebrado")
    assert _rodar(tmp_path, _hist({"2026-12-21": 800.0}))["avisos"] and (tmp_path / "MU.json").read_text() == "{quebrado"


def _noite_na_b3(pasta, hist, preco=41.63, dia="2026-12-28", agora=dt.datetime(2026, 12, 29, 4, 25, tzinfo=dt.timezone.utc)):
    """29/12/2026, 01:25: o Yahoo ainda não tinha a barra de 28/12 da B3, só a cotação e o gráfico de 5 min dela."""
    fecho = pd.Timestamp(f"{dia} 18:05", tz="America/Sao_Paulo")
    barras = pd.DataFrame({"Open": [41.04, 41.5], "High": [41.69, 41.6], "Low": [40.91, 41.4], "Close": [41.5, 41.55], "Volume": [10, 20]},
                          index=pd.DatetimeIndex([f"{dia} 10:00", f"{dia} 16:50"]).tz_localize("America/Sao_Paulo"))
    cotacao = {"regularMarketPrice": preco, "regularMarketTime": int(fecho.timestamp())}
    return fe.atualizar(pasta, ["PETR4.SA"], agora, baixar=lambda ts, **k: {"PETR4.SA": hist} if ts else {},
                        info=lambda t: {"currency": "BRL", "regularMarketPreviousClose": 41.04}, minutos=lambda t: (barras, cotacao))


def test_robo_monta_o_pregao_da_b3_que_o_yahoo_ainda_nao_mandou_e_troca_pelo_oficial(tmp_path):
    velho = _hist({"2026-12-22": 40.80, "2026-12-23": 41.04})
    rel = _noite_na_b3(tmp_path, velho)
    arq = tmp_path / "PETR4.SA.json"
    ultimo = json.loads(arq.read_text())["dias"][-1]
    assert ultimo[:5] == ["2026-12-28", 41.04, 41.69, 40.91, 41.63] and ultimo[-1] == 1 and len(ultimo) == 9      # provisório
    assert rel["atrasados"] == [] and rel["ultimos"] == {"2026-12-28": 1}
    oficial = _hist({"2026-12-22": 40.80, "2026-12-23": 41.04, "2026-12-28": 41.63})
    fe.atualizar(tmp_path, ["PETR4.SA"], dt.datetime(2026, 12, 29, 12, tzinfo=dt.timezone.utc),
                 baixar=lambda ts, **k: {"PETR4.SA": oficial} if ts else {}, info=lambda t: {}, minutos=lambda t: pytest.fail("não precisa"))
    ultimo = json.loads(arq.read_text())["dias"][-1]
    assert len(ultimo) == 8 and ultimo[5] == 10                                                                   # barra oficial, confirmada


def test_robo_avisa_quando_houve_pregao_e_nao_conseguiu_salvar(tmp_path):
    rel = _noite_na_b3(tmp_path, _hist({"2026-12-22": 40.80, "2026-12-23": 41.04}), preco=50.0)       # fora da faixa dos 5 min: não grava
    assert rel["atrasados"] == ["PETR4.SA"] and rel["ultimos"] == {"2026-12-23": 1} and "PETR4.SA" in fe.relatorio(rel).split("não salvo")[1]


def test_feriado_nao_vira_pregao_nem_aviso(tmp_path):
    rel = _noite_na_b3(tmp_path, _hist({"2026-12-22": 40.80, "2026-12-23": 41.55}), preco=41.55, dia="2026-12-23",
                       agora=dt.datetime(2026, 12, 25, 4, 25, tzinfo=dt.timezone.utc))
    assert rel["atrasados"] == [] and rel["ultimos"] == {"2026-12-23": 1}


def test_ultimo_dia_util_fechado():
    def dia(*h):
        return fe.ultimo_dia_util_fechado("America/Sao_Paulo", dt.datetime(2026, 12, *h, tzinfo=dt.timezone.utc))
    assert dia(29, 4) == dia(29, 15) == dt.date(2026, 12, 28) and dia(29, 22) == dt.date(2026, 12, 29)
    assert dia(27, 12) == dia(28, 15) == dt.date(2026, 12, 25)


# ------------------------------------------------------------ leitura
@pytest.fixture(autouse=True)
def _dia_do_teste(monkeypatch):
    monkeypatch.setattr(fe, "_hoje", lambda fuso: dt.date(2026, 12, 23))


def _tz(h, fuso="America/New_York"):
    return h.tz_localize(fuso)


def test_yahoo_vazio_usa_a_biblioteca():
    salvo = fe.para_df(_reg(_dia("2026-12-21", 800.0), _dia("2026-12-22", 773.92)))
    assert fe.completar(None, salvo)["Close"].iloc[-1] == 773.92
    assert fe.completar(pd.DataFrame(), None).empty


def test_barra_zerada_da_b3_usa_o_salvo_ou_o_grafico_do_dia():
    h = _tz(_hist({"2026-12-21": 41.57, "2026-12-22": 40.8}, **{"_2026_12_22": {"High": 0.0, "Low": 0.0, "Open": 0.0}}))
    salvo = fe.para_df(_reg(_dia("2026-12-22", 40.8)))
    assert fe.completar(h, salvo)["Low"].iloc[-1] == pytest.approx(40.8 * 0.99)
    intra = pd.DataFrame({"Open": [41.0, 40.9], "High": [41.2, 41.0], "Low": [40.5, 40.6], "Close": [40.9, 40.64]},
                         index=pd.DatetimeIndex(["2026-12-22 10:00", "2026-12-22 16:55"], tz="America/New_York"))
    b = fe.completar(h, None, intra).iloc[-1]
    assert (b["Open"], b["High"], b["Low"], b["Close"]) == (41.0, 41.2, 40.5, 40.8)
    sem = fe.completar(h, None, None)                              # sem prova: fica o pregão anterior, nunca mínima 0
    assert len(sem) == 1 and sem["Low"].min() > 0


def test_barras_boas_do_yahoo_nao_mudam():
    h = _tz(_hist({"2026-12-21": 800.0, "2026-12-22": 774.0}))
    assert not fe.precisa_da_biblioteca(h)
    assert fe.completar(h, fe.para_df(_reg(_dia("2026-12-22", 1.0)))) is h


def test_ajustado_desconta_o_dividendo_dos_dias_anteriores():
    df = fe.para_df(_reg(_dia("2026-12-18", 100.0), _dia("2026-12-21", 100.0), _dia("2026-12-22", 98.0, div=2.0)))
    assert list(df["Adj Close"].round(6)) == [98.0, 98.0, 98.0]


def test_ler_salvo_separa_ticker_fora_da_lista_de_falha_de_rede():
    class R:
        def __init__(self, s): self.status_code = s
        def raise_for_status(self): raise OSError("fora")
    assert fe.ler_salvo("ZZZZ", get=lambda *a, **k: R(404)) is None
    with pytest.raises(OSError):
        fe.ler_salvo("MU", get=lambda *a, **k: R(503))
    assert fe.nome_arquivo("^BVSP") == "IDX_BVSP.json"


# ------------------------------------------------------------ pregão que o Yahoo não mandou (caso real, 23/12/2026)
def _sem_dia_22():
    return _tz(_hist({"2026-12-18": 806.37, "2026-12-21": 800.0, "2026-12-23": 769.75}))


def test_pregao_que_falta_volta_pela_biblioteca():
    h = _sem_dia_22()
    assert fe.precisa_da_biblioteca(h)
    salvo = fe.para_df(_reg(_dia("2026-12-21", 800.0), _dia("2026-12-22", 773.915)))
    r = fe.completar(h, salvo)
    assert list(r["Close"]) == [806.37, 800.0, 773.915, 769.75]
    assert r["Close"].iloc[-1] / r["Close"].iloc[-2] - 1 == pytest.approx(-0.0054, abs=1e-4)   # e não -3,78%
    assert r["Adj Close"].notna().all() if "Adj Close" in r else True


def test_biblioteca_em_outra_escala_ou_feriado_nao_cria_barra():
    outra = fe.para_df(_reg(_dia("2026-12-21", 8000.0), _dia("2026-12-22", 7739.15)))      # desdobramento novo no Yahoo
    assert len(fe.completar(_sem_dia_22(), outra)) == 3
    assert len(fe.completar(_sem_dia_22(), fe.para_df(_reg(_dia("2026-12-21", 800.0))))) == 3   # ninguém tem o dia: feriado


def test_pregao_que_falta_sem_biblioteca_usa_o_fechamento_anterior_oficial():
    semana = pd.DataFrame({"Open": [758.0, 770.0], "High": [777.4, 775.0], "Low": [747.9, 768.0], "Close": [770.0, 773.0], "Volume": [5, 6]},
                          index=pd.DatetimeIndex(["2026-12-22 09:30", "2026-12-22 15:30"], tz="America/New_York"))
    b = fe.completar(_sem_dia_22(), None, None, semana, 773.915).iloc[-2]
    assert (b["Close"], b["High"], b["Low"], b["Volume"]) == (773.915, 777.4, 747.9, 11)
    assert len(fe.completar(_sem_dia_22(), None, None, semana, 900.0)) == 3                 # não bate com o dia: não inventa
    assert len(fe.completar(_sem_dia_22(), None, None, None, 773.915)) == 3


def test_vespera_que_falta_antes_de_abrir_o_pregao():
    h = _tz(_hist({"2026-12-18": 806.37, "2026-12-21": 800.0}))
    salvo = fe.para_df(_reg(_dia("2026-12-21", 800.0), _dia("2026-12-22", 773.915)))
    assert fe.completar(h, salvo)["Close"].iloc[-1] == 773.915
