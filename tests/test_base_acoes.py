"""LPA de 12 meses com desdobramento no meio (KLAC e CRWD, 23/12/2026). LPA e lucro abaixo são os da SEC."""
import datetime as dt

import pytest

import utils.fetch_guidance as fg
import utils.ttm_auto as ttm
from utils import base_acoes as ba


def f(ini, fim, val, form, filed):
    return {"start": ini, "end": fim, "val": val, "form": form, "filed": filed, "accn": "0000000000-26-000001"}


KLAC_LPA = [
    f("2025-07-01", "2025-09-30", 8.47, "10-Q", "2025-10-31"), f("2025-07-01", "2025-09-30", 0.85, "10-Q", "2026-10-29"),
    f("2025-10-01", "2025-12-31", 8.68, "10-Q", "2026-01-30"), f("2025-07-01", "2025-12-31", 17.15, "10-Q", "2026-01-30"),
    f("2026-01-01", "2026-03-31", 9.12, "10-Q", "2026-04-30"), f("2025-07-01", "2026-03-31", 26.26, "10-Q", "2026-04-30"),
    f("2025-07-01", "2026-06-30", 3.66, "10-K", "2026-08-06"), f("2026-07-01", "2026-09-30", 1.18, "10-Q", "2026-10-29"),
    # comparativo do ano anterior, já dividido no 10-K novo (valores de exemplo)
    f("2024-07-01", "2025-06-30", 30.0, "10-K", "2025-08-08"), f("2024-07-01", "2025-06-30", 3.0, "10-K", "2026-08-06")]
KLAC_ACOES = [
    f("2024-07-01", "2025-06-30", 133_000_000, "10-K", "2025-08-08"), f("2024-07-01", "2025-06-30", 1_330_000_000, "10-K", "2026-08-06"),
    f("2025-07-01", "2025-09-30", 132_300_000, "10-Q", "2025-10-31"), f("2025-07-01", "2025-09-30", 1_323_000_000, "10-Q", "2026-10-29")]
CRWD_LPA = [
    f("2025-05-01", "2025-07-31", -0.31, "10-Q", "2025-08-28"), f("2025-05-01", "2025-07-31", -0.08, "10-Q", "2026-08-27"),
    f("2025-02-01", "2025-10-31", -0.89, "10-Q", "2025-12-03"), f("2025-02-01", "2025-10-31", -0.2, "10-Q", "2026-11-23"),
    f("2025-08-01", "2025-10-31", -0.14, "10-Q", "2025-12-03"), f("2025-08-01", "2025-10-31", -0.03, "10-Q", "2026-11-23"),
    f("2025-02-01", "2026-01-31", -0.65, "10-K", "2026-03-05"), f("2026-02-01", "2026-04-30", 0.11, "10-Q", "2026-06-04"),
    f("2026-05-01", "2026-07-31", 0.01, "10-Q", "2026-08-27"), f("2026-08-01", "2026-10-31", 0.02, "10-Q", "2026-11-23")]
CRWD_ACOES = [
    f("2025-05-01", "2025-07-31", 249_800_000, "10-Q", "2025-08-28"), f("2025-05-01", "2025-07-31", 999_200_000, "10-Q", "2026-08-27"),
    f("2025-08-01", "2025-10-31", 251_000_000, "10-Q", "2025-12-03"), f("2025-08-01", "2025-10-31", 1_004_000_000, "10-Q", "2026-11-23")]
CRWD_LUCRO = [
    f("2025-02-01", "2025-10-31", -221_879_000, "10-Q", "2025-12-03"), f("2025-02-01", "2025-10-31", -201_193_000, "10-Q", "2026-11-23"),
    f("2025-02-01", "2026-01-31", -162_502_000, "10-K", "2026-03-05"), f("2025-02-01", "2026-01-31", -161_165_000, "DEF 14A", "2026-05-05"),
    f("2026-02-01", "2026-04-30", 27_774_000, "10-Q", "2026-06-04"), f("2026-05-01", "2026-07-31", 5_306_000, "10-Q", "2026-08-27"),
    f("2026-08-01", "2026-10-31", 24_856_000, "10-Q", "2026-11-23")]


def _rede(lpa, acoes, lucro, unidade_extra=None):
    tags = {"EarningsPerShareDiluted": ("USD/shares", lpa), ba.TAGS_ACOES[0]: ("shares", acoes), "NetIncomeLoss": ("USD", lucro),
            **(unidade_extra or {})}

    class Rede:
        def json(self, url):
            if "company_tickers" in url:
                return {"0": {"ticker": "TESTE", "cik_str": 1}}
            nome = url.rsplit("/", 1)[1][:-5]
            return {"units": {tags[nome][0]: [dict(x) for x in tags[nome][1]]}} if tags.get(nome) and tags[nome][1] else None
    return ttm.Fontes(Rede()).calcular_ttm("TESTE")


def _fatos(lpa, acoes):
    return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": lpa}}, ba.TAGS_ACOES[0]: {"units": {"shares": acoes}}}}}


@pytest.mark.parametrize("lpa, acoes, esperado", [(KLAC_LPA, KLAC_ACOES, [("2026-08-06", 10.0)]), (CRWD_LPA, CRWD_ACOES, [("2026-08-27", 4.0)])])
def test_acha_o_desdobramento_pela_quantidade_de_acoes(lpa, acoes, esperado):
    assert ba.desdobramentos(lpa, acoes) == esperado


@pytest.mark.parametrize("lpa, acoes, hoje, q4, total", [
    (KLAC_LPA, KLAC_ACOES, dt.date(2026, 12, 23), 3.66 - 2.626, 0.868 + 0.912 + 1.034 + 1.18),
    (CRWD_LPA, CRWD_ACOES, dt.date(2026, 12, 23), 0.24 / 4, 0.06 + 0.0275 + 0.01 + 0.02)])
def test_ttm_soma_trimestres_na_mesma_base_nos_dois_robos(lpa, acoes, hoje, q4, total):
    r = _rede(lpa, acoes, None)
    assert r["q4_usado"] == pytest.approx(q4, abs=1e-3) and r["lpa_ttm"] == pytest.approx(total, abs=1e-3)
    app = fg.lpa_ttm_sec(_fatos(lpa, acoes), hoje)          # o que abastece a tela
    assert app["lpa_12m"] == pytest.approx(r["lpa_ttm"], abs=1e-3)


def test_grupamento_multiplica():
    lpa = [f("2025-07-01", "2025-09-30", 2.86, "10-Q", "2025-10-23"), f("2025-07-01", "2025-09-30", 5.71, "10-Q", "2026-10-22")]
    acoes = [f("2025-07-01", "2025-09-30", 640_000_000, "10-Q", "2025-10-23"), f("2025-07-01", "2025-09-30", 320_000_000, "10-Q", "2026-10-22")]
    assert ba.desdobramentos(lpa, acoes) == [("2026-10-22", 0.5)]
    assert ba.lpa_na_base_atual(lpa, acoes)[0]["val"] == 5.72


@pytest.mark.parametrize("antes, depois", [(132_000_000, 131_000_000), (132_000, 132_000_000)])
def test_recompra_ou_troca_de_unidade_nao_e_desdobramento(antes, depois):
    acoes = [f("2025-07-01", "2025-09-30", antes, "10-Q", "2025-10-31"), f("2025-07-01", "2025-09-30", depois, "10-Q", "2026-10-29")]
    assert ba.desdobramentos(KLAC_LPA, acoes) == []


def test_quantidade_de_acoes_sozinha_nao_muda_o_lpa():
    lpa = [f("2025-07-01", "2025-09-30", 8.47, "10-Q", "2025-10-31"), f("2025-07-01", "2025-09-30", 8.47, "10-Q", "2026-10-29")]
    assert ba.lpa_na_base_atual(lpa, KLAC_ACOES) == lpa


def test_lucro_usa_so_balanco_e_os_9_meses_da_epoca():
    r = _rede(CRWD_LPA, CRWD_ACOES, CRWD_LUCRO)
    assert r["lucro_ttm"] == (-162_502_000 + 221_879_000) + 27_774_000 + 5_306_000 + 24_856_000
    assert r["status"] == "ATUALIZADO" and r["regra_ttm"] == ttm.REGRA_TTM


def test_lucro_de_outro_periodo_nao_entra():
    """CAT: NetIncomeLoss parou de sair por trimestre; vale a linha que cobre os mesmos trimestres do LPA, ou nenhuma."""
    velho = [f(f"{a}-{i}", f"{a}-{b}", 1e9, "10-Q", f"{a}-12-30") for a in (2012,) for i, b in
             (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30"), ("10-01", "12-31"))]
    assert _rede(CRWD_LPA, CRWD_ACOES, velho)["lucro_ttm"] is None
    outra = {"NetIncomeLossAvailableToCommonStockholdersBasic": ("USD", CRWD_LUCRO)}
    assert _rede(CRWD_LPA, CRWD_ACOES, velho, outra)["lucro_ttm"] == 117_313_000


def test_sinais_opostos_nao_grava_o_lpa():
    r = _rede(CRWD_LPA, CRWD_ACOES, [{**x, "val": -abs(x["val"]) if x["form"] != "10-K" else -9e9} for x in CRWD_LUCRO])
    assert r["lucro_ttm"] < 0 and r["lpa_ttm"] is None and r["status"].startswith("PENDENTE")
    assert any("sinais opostos" in p for p in r["pendencias"])


def test_regra_nova_refaz_cada_ticker_uma_vez():
    velho = {"ticker": "KLAC", "status": "SEM_NOVO_DOCUMENTO"}
    assert ttm._precisa_recalcular(velho, []) and not ttm._precisa_recalcular({**velho, "regra_ttm": ttm.REGRA_TTM}, [])
    assert not ttm._precisa_recalcular({"ticker": "PETR4", "status": "SEM_NOVO_DOCUMENTO"}, [])
