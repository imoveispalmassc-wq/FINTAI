"""Coluna "Bolsa" da lista (30/12/2026, pedido do usuário): aberta ou fechada e a hora do último preço."""
import pandas as pd

from tela.mercado import bolsa

AGORA = pd.Timestamp("2026-12-30 14:10", tz="UTC")


def _cot(estado, hora, lida=AGORA):
    return {"hora": pd.Timestamp(hora, tz="UTC"), "bruta": {"marketState": estado}, "lida": lida.timestamp()}


def test_aberta_e_fechada_com_a_hora_de_brasilia():
    assert bolsa(_cot("REGULAR", "2026-12-30 13:55"), AGORA) == "🟢 10:55"
    assert bolsa(_cot("POSTPOST", "2026-12-30 06:30"), AGORA) == "🔴 03:30"


def test_pre_mercado_e_after_sao_pregao_fechado_e_preco_de_ontem_mostra_a_data():
    for estado in ("PRE", "POST", "CLOSED"):
        assert bolsa(_cot(estado, "2026-12-29 21:00"), AGORA) == "🔴 29/12"


def test_o_dia_vira_a_meia_noite_de_brasilia():
    noite = pd.Timestamp("2026-12-31 01:30", tz="UTC")       # 22:30 do dia 30 em Brasília
    assert bolsa(_cot("CLOSED", "2026-12-30 21:00", noite), noite) == "🔴 18:00"


def test_sem_estado_ou_leitura_velha_nao_diz_nada():
    assert bolsa({}, AGORA) is None
    assert bolsa(_cot(None, "2026-12-30 13:55"), AGORA) is None
    assert bolsa(_cot("REGULAR", "2026-12-30 13:55", AGORA - pd.Timedelta(minutes=6)), AGORA) is None
