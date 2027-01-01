"""Bolinha da bolsa (30/12/2026, pedido do usuário): aberta ou fechada, junto do ticker e do índice, e a hora do último preço na nota."""
import pandas as pd

from tela.mercado import bolinha, bolsa, com_bolinha, nota_bolsa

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


def test_bolinha_junto_do_ticker_e_sem_estado_so_o_ticker():
    assert com_bolinha("PETR4", "🟢 12:28") == "🟢 PETR4" and com_bolinha("PETR4", None) == "PETR4"
    assert bolinha("🔴 29/12") == "🔴" and bolinha(None) is None


def test_nota_com_a_hora_de_cada_mercado():
    assert nota_bolsa({}) == ""
    assert nota_bolsa({"PETR4.SA": "🟢 12:28", "VALE3.SA": "🟢 12:28", "AZEV3.SA": "🟢 12:20"}) == "🟢 Bolsa aberta, 🔴 fechada. Último preço: B3 12:28 (Brasília)."
    assert "B3 12:28, EUA 29/12, Ásia 03:30 (" in nota_bolsa({"MU": "🔴 29/12", "PETR4.SA": "🟢 12:28", "8035.T": "🔴 03:30"})


def test_vix_e_dolar_no_feriado_ficam_fechados():
    agora = pd.Timestamp("2027-01-01 15:28", tz="UTC")
    def cot(hora):
        return {"hora": pd.Timestamp(hora, tz="UTC"), "lida": agora.timestamp(), "bruta": {"marketState": "REGULAR"}}
    assert bolinha(bolsa(cot("2026-12-31 21:15"), agora, True)) == "🔴"
    assert bolinha(bolsa(cot("2027-01-01 15:20"), agora, True)) == "🟢"
    assert bolinha(bolsa(cot("2027-01-01 12:00"), agora)) == "🟢"      # ação de pouco negócio continua valendo o estado do Yahoo
