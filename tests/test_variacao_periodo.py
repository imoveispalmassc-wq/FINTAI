"""O texto da variação diz o período que a conta cobre (29/12/2026, CBRS e AZUL3 mostravam "em 12 meses" com menos de 1 ano)."""
import pandas as pd

from tela.montagem_js import js_da_tela
from tela.series import series_do_grafico


def _textos(inicio):
    dias = pd.bdate_range(inicio, "2026-12-28")
    h = pd.DataFrame({c: 10.0 for c in ("Open", "High", "Low", "Close", "Volume")}, index=dias)
    s = series_do_grafico(h, {})
    return s["1a"]["variacao"], s["5a"]["variacao"]


def test_diz_desde_quando_se_falta_historico():
    assert _textos("2026-05-14") == ("desde 14/05/2026", "desde 14/05/2026")
    assert _textos("2024-01-02") == ("em 12 meses", "desde 02/01/2024")
    assert _textos("2015-01-02") == ("em 12 meses", "em 5 anos")
    assert _textos("2026-01-12")[0] == "em 12 meses"            # quase completou: 30 dias de tolerância


def test_minimo_e_maximo_usam_o_mesmo_periodo():
    assert "v1a.startsWith('desde')" in js_da_tela("detalhe")


def test_faixa_de_preco_nao_fala_em_52_semanas_sem_1_ano():
    from tela.dados import faixas_por_periodo

    def rotulos(inicio):
        dias = pd.bdate_range(inicio, "2026-12-28")
        h = pd.DataFrame({"Open": 10.0, "High": 12.0, "Low": 8.0, "Close": 10.0, "Volume": 1.0}, index=dias)
        fx = faixas_por_periodo(h, 10.0, compra_validada_52=False, quebrou=False, motivo="", simbolo="R$", tendencia="")
        return [(fx[k]["rotulo"], fx[k]["curto"]) for k in ("1a", "5a")]

    assert rotulos("2026-05-14") == [("Desde 14/05/2026", "desde 14/05/2026")] * 2
    assert [r for r, _ in rotulos("2024-01-02")] == ["Últimas 52 semanas", "Últimos 3,0 anos (histórico disponível)"]
    js = js_da_tela("detalhe")
    assert js.count("${desde52 || 'das 52 semanas'}") == 3 and "${desde52 || 'de 52 semanas'}" in js
