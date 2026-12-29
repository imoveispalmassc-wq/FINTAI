"""Lucro líquido total de 12 meses dos EUA (29/12/2026, pedido do usuário): os mesmos 4 trimestres do LPA, direto da SEC."""
import json
from pathlib import Path

from utils import fetch_guidance as fg

RAIZ = Path(__file__).resolve().parents[1]
TRI = [("2025-10-01", "2025-12-31"), ("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30"), ("2026-07-01", "2026-09-30")]


def _fatos(lucros, acoes=100e6, tag="NetIncomeLoss"):
    linha = lambda i, f, v: {"start": i, "end": f, "val": v, "form": "10-Q", "filed": "2026-11-01", "accn": "0000000001-26-000001"}      # noqa: E731
    return {"facts": {"us-gaap": {
        tag: {"units": {"USD": [linha(i, f, v) for (i, f), v in zip(TRI, lucros)]}},
        "WeightedAverageNumberOfDilutedSharesOutstanding": {"units": {"shares": [linha(*TRI[-1], acoes)]}}}}}


def _gaap(lpa=4.0, **k):
    return {"status": "ok", "lpa_12m": lpa, "trimestres": [{"fim": f"{f[8:]}/{f[5:7]}/{f[:4]}"} for _, f in TRI], **k}


def test_soma_os_mesmos_4_trimestres_do_lpa():
    r = fg.lucro_12m_sec(_fatos([1e8] * 4), _gaap(), "1")
    assert r["valor"] == 4e8 and r["fim"] == "30/09/2026" and r["url"].startswith("https://www.sec.gov/") and "NetIncomeLoss" in r["fonte"]


def test_prejuizo_aparece():
    assert fg.lucro_12m_sec(_fatos([-1e8] * 4), _gaap(-4.0), "1")["valor"] == -4e8


def test_trimestre_que_falta_ou_conta_que_nao_fecha_nao_grava():
    assert fg.lucro_12m_sec(_fatos([1e8] * 3), _gaap(), "1") == {}
    assert fg.lucro_12m_sec(_fatos([1e8] * 4), _gaap(-4.0), "1") == {}                 # sinal trocado
    assert fg.lucro_12m_sec(_fatos([1e8] * 4, acoes=400e6), _gaap(), "1") == {}        # um quarto do lucro real (caso ANET)


def test_com_descontinuadas_so_as_que_continuam():
    assert fg.lucro_12m_sec(_fatos([1e8] * 4), _gaap(tem_descontinuadas=True), "1") == {}
    f = _fatos([1e8] * 4, tag="IncomeLossFromContinuingOperations")
    assert fg.lucro_12m_sec(f, _gaap(tem_descontinuadas=True), "1")["valor"] == 4e8


def test_leitura_que_nao_achou_nao_apaga_o_ja_gravado():
    tri = [{"fim": "30/09/2026", "lpa": 1.0}]
    velho = {"trimestres": tri, "lucro_12m_total": {"valor": 1.0}}
    assert fg._preservar_marcacoes(velho, {"trimestres": [dict(tri[0])]})["lucro_12m_total"] == {"valor": 1.0}
    assert "lucro_12m_total" not in fg._preservar_marcacoes(velho, {"trimestres": [{"fim": "31/12/2026", "lpa": 1.0}]})


def test_gravados_tem_fonte_sinal_e_periodo_do_lpa():
    for t, r in json.loads((RAIZ / "utils" / "contabil_sec.json").read_text(encoding="utf-8")).items():
        if lucro := r.get("lucro_12m_total"):
            assert lucro["url"].startswith("https://www.sec.gov/") and lucro["fonte"], t
            assert lucro["valor"] * r["lpa_12m"] > 0 and lucro["fim"] == r["trimestres"][-1]["fim"], t
