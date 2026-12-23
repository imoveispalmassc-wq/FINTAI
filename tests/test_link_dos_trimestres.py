"""Cada trimestre lido da SEC leva o link do documento de onde saiu (23/12/2026: 17 empresas estavam sem)."""
import datetime as dt
import json
from pathlib import Path
from urllib.parse import urlparse

import utils.fetch_guidance as fg


def _fatos():
    f = lambda ini, fim, val, form, filed, accn: {"start": ini, "end": fim, "val": val, "form": form, "filed": filed, "accn": accn}
    e = [f("2025-01-01", "2025-09-30", 1.29, "10-Q", "2025-11-04", "0000000007-25-000090"),
         f("2025-01-01", "2025-12-31", 2.23, "10-K", "2026-02-18", "0000000007-26-000010"),
         f("2026-01-01", "2026-03-31", 1.07, "10-Q", "2026-05-05", "0000000007-26-000020"),
         f("2026-04-01", "2026-06-30", 1.41, "10-Q", "2026-08-05", "0000000007-26-000030"),
         f("2026-07-01", "2026-09-30", 1.70, "10-Q", "2026-11-04", "0000000007-26-000040")]
    return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": e}}}}}


def test_trimestre_do_xbrl_ganha_link_e_data_do_proprio_documento(monkeypatch):
    monkeypatch.setattr(fg, "_get_sec", lambda url, cab: type("R", (), {"json": staticmethod(_fatos)}))
    monkeypatch.setattr(fg, "ajustados_sec", lambda *a, **k: {})
    c = fg.contabil_eua("ADM", dt.date(2026, 11, 17), cabecalho=lambda: {"User-Agent": "x"}, buscar_cik=lambda t, cab: ("0000007084", "ADM"))
    base = "https://www.sec.gov/Archives/edgar/data/7084/"
    assert [(t["url"], t["data"]) for t in c["trimestres"]] == [
        (base + "000000000726000010/", "18/02/2026"),            # 4º tri = 10-K menos 9 meses: link do 10-K
        (base + "000000000726000020/", "05/05/2026"), (base + "000000000726000030/", "05/08/2026"),
        (base + "000000000726000040/", "04/11/2026")]
    assert c["lpa_12m"] == 5.12 and not any("accn" in t or "filed" in t for t in c["trimestres"])


def test_link_que_ja_existe_nao_e_trocado():
    g = fg._com_link_do_filing({"trimestres": [{"fim": "30/09/2026", "lpa": 1.0, "url": "https://release", "accn": "1-26-1"}]}, "7084")
    assert g["trimestres"][0]["url"] == "https://release" and "data" not in g["trimestres"][0]


def test_registro_salvo_sem_link_recebe_o_link_novo_com_o_mesmo_valor():
    velho = {"lpa_12m": 1.0, "trimestres": [{"fim": "30/09/2026", "lpa": 1.0, "fonte": "SEC 10-Q (GAAP)", "url": "", "data": "18/11/2026"}]}
    novo = {"lpa_12m": 1.0, "trimestres": [{"fim": "30/09/2026", "lpa": 1.0, "fonte": "SEC 10-Q (GAAP)", "url": "https://sec", "data": "04/11/2026"}]}
    t = fg._preservar_fontes_trimestre(velho, novo)["trimestres"][0]
    assert (t["lpa"], t["url"], t["data"]) == (1.0, "https://sec", "04/11/2026")


def test_indicador_de_banco_aponta_para_o_documento_e_nao_para_a_pagina_inicial():
    banco = json.loads((Path(__file__).parent.parent / "utils" / "banco.json").read_text(encoding="utf-8"))
    for ticker, reg in banco.items():
        for nome, i in (reg.get("indicadores") or {}).items():
            u = urlparse(i.get("link") or "")
            assert u.query or u.path.strip("/") not in ("", "ri"), f"{ticker} {nome}: {i.get('link')}"
