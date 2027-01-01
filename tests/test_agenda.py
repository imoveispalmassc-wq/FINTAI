"""Botão "Agenda" da Minha lista (utils/agenda.py): só data que existe, só das ações da pessoa, e "prevista" quando não veio da empresa."""
import datetime as dt

import pytest

from utils import agenda, numeros_yahoo

HOJE = dt.date(2026, 12, 30)


def _da(tickers, **k):
    return [(f"{x['dia']}", x["titulo"], x["prevista"]) for x in agenda.da_lista(tickers, HOJE, **{"gravadas": {}, "calendario": {}, **k}) if not x.get("geral")]


@pytest.mark.parametrize("texto,esperado", [
    ("Vai pagar R$ 1,15 bilhão em dividendos, cerca de R$ 1,4558 por ação, em 21/01/2027, para quem tiver a ação em 30/12/2026.", ("2027-01-21", False)),
    ("Aprovou juros sobre capital próprio. O pagamento de R$ 0,0604 por ação antes do imposto será em 19/05/2027.", ("2027-05-19", False)),
    ("Dividendos de R$ 1,00. Paga em 21/01/2027 a quem tinha ações em 30/12/2026.", ("2027-01-21", False)),
    ("Juros sobre capital próprio. Quem tinha ações em 09/12/2026 tem direito ao pagamento, previsto até 25/05/2027.", ("2027-05-25", True)),
    ("Dividendos: tem direito quem tiver ações em 30/12/2026, sem data de pagamento.", None),
    ("Dividendos com pagamento a quem tinha ações em 22/12/2026.", None),
    ("Dividendos: pagamento em 10/01/2027 e novo pagamento em 10/02/2027.", None),
    ("Vai pagar a dívida em 10/01/2027.", None),
])
def test_data_de_pagamento_so_quando_o_resumo_diz(texto, esperado):
    r = agenda.pagamento(texto)
    assert (r and (f"{r[0]}", r[1])) == esperado


def test_provento_escrito_so_no_titulo_tambem_entra():
    banrisul = {"ticker": "BRSR6", "titulo": "Juros sobre capital próprio", "resumo": "O Banrisul vai pagar R$ 110 milhões, ou R$ 0,2690 por ação antes do imposto, em 11/01/2027. Tem direito quem era acionista em 29/12/2026."}
    santander = {"ticker": "SANB11", "titulo": "Santander aprova juros sobre capital próprio", "resumo": "Por Unit, R$ 0,3342. O pagamento começa em 20/01/2027 para quem tiver ações no fim de 11/01/2027."}
    divida = {"ticker": "PRIO3", "titulo": "PRIO quita dívida", "resumo": "Vai pagar a dívida em 10/01/2027."}
    assert _da(["BRSR6.SA", "SANB11.SA", "PRIO3.SA"], resumos=[banrisul, santander, divida]) == [("2027-01-11", "BRSR6", False), ("2027-01-20", "SANB11", False)]


def test_juros_e_inflacao_conforme_o_pais_das_acoes():
    def gerais(ts):
        return {x["titulo"] for x in agenda.da_lista(ts, HOJE, gravadas={}, calendario={}) if x.get("geral")}
    assert gerais(["PETR4.SA"]) == {"Copom"}
    assert gerais(["MU"]) == {"Fed", "Inflação dos EUA"}
    assert gerais([]) == set()


def test_balanco_gravado_vem_antes_do_yahoo_e_so_o_oficial_perde_o_prevista():
    salvos = {"MU": {"balanco": "2027-01-20"}, "KO": {"balanco": "2027-02-09"}, "VALE3.SA": {"balanco": "2025-08-01"}}
    gravadas = {"MU": {"2T": {"data": "15/01/2027", "oficial": True}}}
    assert _da(["MU", "KO", "VALE3.SA"], salvos=salvos, gravadas=gravadas) == [("2027-01-15", "MU", False), ("2027-02-09", "KO", True)]


def test_provento_uma_vez_por_empresa_e_so_da_lista():
    r = [{"ticker": "BBDC4", "resumo": "Dividendos: paga em 20/01/2027."}] * 2 + [{"ticker": "PRIO3", "resumo": "Dividendos: paga em 21/01/2027."}]
    assert _da(["BBDC3.SA", "BBDC4.SA"], resumos=r) == [("2027-01-20", "BBDC3", False)]


def test_pagamento_de_fora_e_previsto_e_o_distante_nao_entra():
    assert _da(["MU", "TSM"], salvos={"MU": {"pagamento": "2027-01-13"}, "TSM": {"pagamento": "2027-04-08"}}) == [("2027-01-13", "MU", True)]


def test_tela_avisa_o_que_e_previsto_e_escapa_o_texto():
    x = {"dia": dt.date(2027, 1, 13), "titulo": "<b>", "texto": "balanço", "prevista": True}
    tela = agenda.em_html([x])
    assert "prevista</em>" in tela and "ainda não confirmada pela empresa" in tela and "&lt;b&gt;" in tela and "Janeiro de 2027" in tela
    assert "prevista" not in agenda.em_html([{**x, "prevista": False}]).lower()


def test_datas_salvas_no_dia_da_bolsa_e_com_validade():
    instante = int(dt.datetime(2027, 1, 14, 2, tzinfo=dt.timezone.utc).timestamp())          # 21h do dia 13 em Nova York
    dia = int(dt.datetime(2027, 1, 20, tzinfo=dt.timezone.utc).timestamp())
    info = {"trailingEps": 1.0, "exchangeTimezoneName": "America/New_York", "earningsTimestampStart": instante, "dividendDate": dia}
    reg, _ = numeros_yahoo.juntar(None, numeros_yahoo.agrupar(info, {}), dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc), "MU")
    assert numeros_yahoo.datas_salvas(reg, HOJE) == {"balanco": "2027-01-13", "pagamento": "2027-01-20"}
    assert numeros_yahoo.datas_salvas(reg, HOJE + dt.timedelta(days=11)) == {}
    assert numeros_yahoo.datas_salvas(None, HOJE) == {}


def test_agenda_nao_conta_como_numero_que_o_yahoo_deixou_de_mandar():
    assert "agenda" not in numeros_yahoo.grupos_vazios({})


def test_ultimos_dividendos_e_proximo_pagamento_da_acao():
    """01/01/2027 (pedido do usuário): abaixo das barras de dividendos, quem teve direito, o valor e o próximo pagamento."""
    import datetime as dt
    import pandas as pd
    from calculos import ultimos_dividendos
    from utils import agenda
    dias = pd.bdate_range("2026-01-02", "2026-12-30", tz="America/Sao_Paulo")
    h = pd.DataFrame({"Close": 10.0, "Dividends": 0.0}, index=dias)
    assert ultimos_dividendos(h) == [] and ultimos_dividendos(None) == [] and ultimos_dividendos(h[["Close"]]) == []
    for dia, v in (("2026-02-02", 1), ("2026-04-06", .5), ("2026-06-01", .25), ("2026-09-01", .30), ("2026-12-22", 1.187328)):
        h.loc[pd.Timestamp(dia, tz="America/Sao_Paulo"), "Dividends"] = v
    u = ultimos_dividendos(h)
    assert [x["dia"] for x in u] == ["21/12/2026", "31/08/2026", "29/05/2026", "03/04/2026"] and u[0]["valor"] == 1.1873      # o pregão anterior à data ex
    assert len(ultimos_dividendos(h.drop(h.index[(h.index >= "2026-08-10") & (h.index < "2026-09-01")]))) == 1       # com buraco antes da data ex, para ali
    hoje = dt.date(2027, 1, 1)
    r = [{"ticker": "RENT3", "titulo": "JCP", "resumo": "R$ 0,5810 por ação. Pagamento em 17/02/2027."},
         {"ticker": "RENT3", "titulo": "JCP", "resumo": "R$ 0,5 por ação. Pagamento em 10/12/2026."}]
    p = agenda.proximo_pagamento("RENT3.SA", hoje, r)
    assert p == {"dia": dt.date(2027, 2, 17), "ate": False, "prevista": False}
    assert agenda.proximo_pagamento("PETR4.SA", hoje, r) is None
    fora = agenda.proximo_pagamento("MU", hoje, r, {"pagamento": "2027-01-13"})
    assert fora["prevista"] and agenda.proximo_pagamento("MU", hoje, r, {"pagamento": "2026-10-20"}) is None
    tela = agenda.dividendos_em_html(u, p, "R$")
    assert "17/02/2027" in tela and "R$ 1,1873" in tela and "R$ 0,30" in tela and "prevista" not in tela and "Yahoo Finance e CVM" in tela
    assert "(prevista)" in agenda.dividendos_em_html([], fora, "US$") and agenda.dividendos_em_html([], None, "R$") == ""
