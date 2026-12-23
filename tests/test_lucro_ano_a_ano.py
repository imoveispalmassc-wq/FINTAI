"""Lucro em queda nos EUA: 2 últimos trimestres x os mesmos 2 do ano anterior (23/12/2026)."""
import pytest

from tela.dados import _alerta_bancario, _card_generico_selo, _fundamentos_selo
from tela.montagem_js import js_da_tela

FINS = ["27/12/2025", "28/03/2026", "27/06/2026", "26/09/2026"]


def _sec(antes, atuais, fins_antes=("28/12/2024", "29/03/2025", "28/06/2025", "27/09/2025")):
    tri = lambda fins, vs: [{"fim": f, "lpa": v} for f, v in zip(fins, vs)]      # noqa: E731
    return {"status": "ok", "trimestres": tri(FINS, atuais), "trimestres_anteriores": tri(fins_antes, antes)}


@pytest.mark.parametrize("nome,antes,atuais,queda", [
    ("AAPL", [2.4, 1.65, 1.57, 1.84], [2.84, 2.01, 2.02, 2.1], False),        # sazonal: antes dava alarme falso
    ("META", [7.98, 6.43, 7.14, 1.05], [8.87, 10.44, 6.18, 3.83], False),
    ("TSLA", [0.61, 0.12, 0.33, 0.39], [0.24, 0.13, 0.32, 0.22], True),       # queda real que não aparecia
    ("PANW", [0.38, 0.37, 0.36, 0.47], [0.61, -0.22, -0.35, 0.57], True),
    ("igual", [1, 1, 1, 1], [1, 1, 1, 1], False),
])
def test_casos_reais(nome, antes, atuais, queda):
    s = _fundamentos_selo(_sec(antes, atuais), None)
    assert (s is not None and "Lucro em queda" in s["motivos"]) is queda


def test_a_prova_na_tela_mostra_os_4_numeros_comparados():
    s = _fundamentos_selo(_sec([0.61, 0.12, 0.33, 0.39], [0.24, 0.13, 0.32, 0.22]), None)
    m = next(x for x in _alerta_bancario(s, None)["motivos"] if x["chave"] == "lucro")
    assert [p["label"] for p in m["pontos"]] == ["28/06/2025", "27/09/2025", "27/06/2026", "26/09/2026"]
    assert m["anoAnterior"] is True and (m["somaAntes"], m["somaDepois"]) == (pytest.approx(0.72), pytest.approx(0.54))
    texto = _card_generico_selo("lucro", s["prova"]["lucro"], lucro_por_acao=True)["texto"]
    assert "queda de 25,0% nos 2 trimestres mais recentes em relação aos mesmos 2 do ano anterior" in texto
    assert "mesmos 2 trimestres do ano anterior" in js_da_tela("detalhe")


def test_prejuizo_maior_e_queda_mas_sem_percentual():
    s = _fundamentos_selo(_sec([-0.24, -1.49, -0.6, -0.22], [-0.89, -1.4, -1.14, -1.27]), None)
    texto = _card_generico_selo("lucro", s["prova"]["lucro"], lucro_por_acao=True)["texto"]
    assert "%" not in texto and "ano anterior" in texto


def test_sem_o_ano_anterior_ou_desalinhado_nao_da_veredito():
    ruim = [2.48, 11.09, 1.34, 2.59]
    assert _fundamentos_selo({**_sec([], ruim), "trimestres_anteriores": []}, None) is None
    assert _fundamentos_selo(_sec([9, 9, 9, 9], ruim, ("28/12/2024", "29/03/2025", "28/06/2025", "27/03/2025")), None) is None


def test_b3_segue_nos_4_trimestres_salvos():
    lpa_sec = {"status": "ok", "trimestres": [{"tri": t, "lucro": v} for t, v in zip(("4T25", "1T26", "2T26", "3T26"), (5e9, 5e9, 1e9, 1e9))]}
    s = _fundamentos_selo(lpa_sec, None)
    assert "Lucro em queda" in s["motivos"] and "anoAnterior" not in s["prova"]["lucro"]
