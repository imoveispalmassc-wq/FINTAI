"""Lista que abre preenchida com o último fechamento gravado (utils/previa.py)."""
import datetime as dt

import pandas as pd

import tela.dados
import tela.mercado
from tests.test_app import _carregar_funcao
from utils import previa, registro_estudo

HOJE = dt.date(2026, 12, 30)
CAB = ",".join(registro_estudo.CAMPOS)


def _linha(ticker="MU", pregao="2026-12-29", **k):
    base = {"pregao": pregao, "ticker": ticker, "passa": "1", "crescimento": "sim", "preco": "100", "lpa_12m": "10", "pl": "10", "ancora_1a": "120"}
    return {**dict.fromkeys(registro_estudo.CAMPOS, ""), **base, **k}


def _cot(preco=110.0, dia=dt.date(2026, 12, 30), **k):
    return {"preco": preco, "data": dia, "erro": False, "hora": pd.Timestamp("2026-12-30 15:00", tz="UTC"), "bruta": {}, **k}


def _csv(*linhas):
    return "\n".join([CAB, *(",".join(x[c] for c in registro_estudo.CAMPOS) for x in linhas)]).encode()


def test_ultima_linha_de_cada_acao_e_virada_do_mes():
    arquivos = {"2026-12": _csv(_linha(pregao="2026-12-28", preco="90"), _linha(), _linha("PETR4.SA", "2026-12-28"))}
    pedidos = []
    r = previa.buscar(dt.date(2027, 1, 4), lambda url: pedidos.append(url) or next((v for m, v in arquivos.items() if m in url), None))
    assert len(pedidos) == 2 and r["MU"]["preco"] == "100" and "PETR4.SA" not in r          # a da B3 de 28/12 tem ressalva


def test_numeros_do_fechamento_com_o_preco_de_agora():
    p = previa.pacote("MU", _linha(), _cot(), HOJE)
    assert (p["etapas"], round(p["pl"], 4), p["prejuizo"], p["vespera"]) == (1.0, 11.0, False, True)
    f = {n: _carregar_funcao(n) for n in ("_ao_vivo", "_preco_comparativo", "_no_dia", "_zona_comparativo", "_fora_do_pregao_comparativo")}
    for g in f.values():
        g.__globals__.update(f, tela=tela, dt=dt, pd=pd)
    vivo = f["_ao_vivo"](p, _cot())
    assert (vivo["Preço"], round(vivo["No dia"], 4), vivo["Zona"]) == (110.0, 10.0, "Zona neutra")
    assert f["_ao_vivo"](p, _cot(80.0))["Zona"] == "Faixa inferior" and f["_ao_vivo"](p, _cot(157.0))["Zona"] == "Faixa superior"


def test_o_que_falta_no_registro_fica_esperando():
    p = previa.pacote("MU", _linha(crescimento="sem", pl="", ancora_1a="", lpa_12m="-2"), _cot(), HOJE)
    assert (p["etapas"], p["pl"], p["conservadorFaixa"], p["prejuizo"]) == (None, None, {}, True)


def test_registro_que_nao_serve_a_linha_espera():
    assert previa.pacote("MU", None, _cot(), HOJE) is None
    assert previa.pacote("MU", _linha(), _cot(12.5), HOJE) is None                                     # desdobramento depois do registro
    assert previa.pacote("MU", _linha(pregao="2026-12-20"), _cot(), HOJE) is None                      # robô parado
    assert previa.pacote("MU", _linha(pregao="2026-12-28"), _cot(), HOJE)["vespera"] is False          # pregão pulado: sem a variação do dia


def test_dia_do_aviso():
    assert previa.fechamento([None, previa.pacote("MU", _linha(), _cot(), HOJE)]) == "29/12" and previa.fechamento([None]) == ""


def test_yahoo_fora_mostra_o_fechamento_inteiro():
    p = previa.pacote("MU", _linha(), {}, HOJE)
    assert (p["preco"], p["pl"], p["data"]) == (100.0, 10.0, "29/12/2026") and previa.pacote("MU", _linha(pregao="2026-12-20"), {}, HOJE) is None
