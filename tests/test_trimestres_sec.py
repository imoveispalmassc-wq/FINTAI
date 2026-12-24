"""Trimestres de tamanho diferente (Costco, PepsiCo) e empresa sucessora na SEC (Exxon): valores reais lidos na SEC em 24/12/2026."""
import datetime as dt

import pytest

from utils import base_acoes, fetch_guidance as fg, ttm_auto

HOJE = dt.date(2026, 12, 24)


def _f(ini, fim, val, form, filed, accn="0000000001-26-000001"):
    return {"start": ini, "end": fim, "val": val, "form": form, "filed": filed, "accn": accn}


def _fatos(lista):
    return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": lista}}}}}


COST = [_f("2024-09-02", "2024-11-24", 4.04, "10-Q", "2024-12-19"), _f("2024-11-25", "2025-02-16", 4.02, "10-Q", "2025-03-13"),
        _f("2025-02-17", "2025-05-11", 4.28, "10-Q", "2025-06-05"), _f("2024-09-02", "2025-05-11", 12.34, "10-Q", "2025-06-05"),
        _f("2024-09-02", "2025-08-31", 18.21, "10-K", "2025-10-08"), _f("2025-09-01", "2025-11-23", 4.50, "10-Q", "2025-12-17"),
        _f("2025-11-24", "2026-02-15", 4.58, "10-Q", "2026-03-11"), _f("2025-09-01", "2026-05-10", 14.01, "10-Q", "2026-06-03"),
        _f("2026-02-16", "2026-05-10", 4.93, "10-Q", "2026-06-03"), _f("2025-09-01", "2026-08-30", 20.76, "10-K", "2026-10-07"),
        _f("2026-08-31", "2026-11-22", 5.66, "10-Q", "2026-12-16")]
PEP = [_f("2025-06-15", "2025-09-06", 1.9, "10-Q", "2025-10-09"), _f("2024-12-29", "2025-09-06", 4.15, "10-Q", "2025-10-09"),
       _f("2024-12-29", "2025-12-27", 6.0, "10-K", "2026-02-03"), _f("2025-12-28", "2026-03-21", 1.7, "10-Q", "2026-04-16"),
       _f("2026-03-22", "2026-06-13", 2.18, "10-Q", "2026-07-09"), _f("2026-06-14", "2026-09-05", 2.23, "10-Q", "2026-10-08")]
XOM_ANTIGA = [_f("2025-01-01", "2025-03-31", 1.76, "10-Q", "2025-05-05", "0000034088-25-000024"),
              _f("2025-04-01", "2025-06-30", 1.64, "10-Q", "2025-08-04", "0000034088-25-000042"),
              _f("2025-01-01", "2025-09-30", 5.16, "10-Q", "2025-11-03", "0000034088-25-000061"),
              _f("2025-07-01", "2025-09-30", 1.76, "10-Q", "2025-11-03", "0000034088-25-000061"),
              _f("2025-01-01", "2025-12-31", 6.70, "10-K", "2026-02-18", "0000034088-26-000045"),
              _f("2026-01-01", "2026-03-31", 1.00, "10-Q", "2026-05-04", "0000034088-26-000067")]
XOM_NOVA = [_f("2025-04-01", "2025-06-30", 1.64, "10-Q", "2026-08-03", "0000034088-26-000093"),
            _f("2025-01-01", "2025-09-30", 5.16, "10-Q", "2026-11-02", "0002115436-26-000020"),
            _f("2025-07-01", "2025-09-30", 1.76, "10-Q", "2026-11-02", "0002115436-26-000020"),
            _f("2026-04-01", "2026-06-30", 3.48, "10-Q", "2026-08-03", "0000034088-26-000093"),
            _f("2026-07-01", "2026-09-30", 3.72, "10-Q", "2026-11-02", "0002115436-26-000020")]


@pytest.mark.parametrize("lista, tri, soma", [
    (COST, [4.58, 4.93, 6.75, 5.66], 21.92),        # 4º tri de 16 semanas = 20,76 - 14,01
    (PEP, [1.85, 1.70, 2.18, 2.23], 7.96),          # 4º tri de 16 semanas = 6,00 - 4,15
])
def test_trimestres_de_12_e_16_semanas(lista, tri, soma):
    r = fg.lpa_ttm_sec(_fatos(lista), HOJE)
    assert r["status"] == "ok" and [t["lpa"] for t in r["trimestres"]] == tri and r["lpa_12m"] == pytest.approx(soma)
    q = ttm_auto.ultimos_4_consecutivos(ttm_auto.trimestres_de_fatos([{**f} for f in lista]))
    assert [round(x["val"], 2) for x in q] == tri                                       # os dois robôs chegam ao mesmo número


def test_trimestre_faltando_continua_recusado():
    sem = [f for f in COST if f["end"] != "2026-02-15"]
    r = fg.lpa_ttm_sec(_fatos(sem), HOJE)
    assert r["status"] == "incompleto" and "consecutivos" in r["motivo"]


def _nova_sozinha():
    return fg.lpa_ttm_sec(_fatos(XOM_NOVA), HOJE)


def test_exxon_junta_o_historico_do_cadastro_anterior(monkeypatch):
    assert _nova_sozinha()["status"] == "incompleto"                                    # o defeito: só o cadastro novo
    pedidos = []

    class R:
        def __init__(self, d): self.d = d
        def json(self): return self.d

    def pegar(url, cab):
        pedidos.append(url)
        return R(_fatos(XOM_ANTIGA if "0000034088" in url else XOM_NOVA))
    monkeypatch.setattr(fg, "_get_sec", pegar)
    monkeypatch.setattr(fg, "ajustados_sec", lambda *a, **k: {})
    r = fg.contabil_eua("XOM", HOJE, cabecalho=lambda: {"x": 1}, buscar_cik=lambda t, c: ("0002115436", "ExxonMobil Holdings Corp"))
    assert r["status"] == "ok" and r["lpa_12m"] == pytest.approx(9.74) and sum("companyfacts" in p for p in pedidos) == 2
    assert [t["lpa"] for t in r["trimestres"]] == [1.54, 1.00, 3.48, 3.72]
    pastas = [t["url"].split("/data/")[1].split("/")[0] for t in r["trimestres"]]
    assert pastas == ["34088", "34088", "34088", "2115436"]                              # cada documento no cadastro que o entregou
    assert r["trimestre_ano_antes"]["lpa"] == 1.76


def test_exxon_no_robo_do_ttm():
    class Rede:
        def json(self, url):
            if "EarningsPerShareDiluted" not in url:
                return None
            return {"units": {"USD/shares": [dict(f) for f in (XOM_ANTIGA if "CIK0000034088" in url else XOM_NOVA)]}}
    q, _ = ttm_auto.Fontes(Rede())._ttm_xbrl("0002115436", ["EarningsPerShareDiluted"], "USD/shares")
    assert [round(x["val"], 2) for x in q] == [1.54, 1.00, 3.48, 3.72]
    assert "/data/34088/" in q[0]["ref"] and "/data/2115436/" in q[-1]["ref"]


def test_empresa_sem_cadastro_anterior_nao_muda():
    pedidos = []
    r = base_acoes.fatos_da_empresa("0000909832", lambda c: pedidos.append(c) or {"facts": {}})
    assert r == {"facts": {}} and pedidos == ["0000909832"]
    assert base_acoes.cik_do_documento("0000909832", "0000034088-26-000093") == "0000909832"
