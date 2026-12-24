"""Lucro por ação por classe (Visa, Berkshire): valores reais dos 10-Q/10-K lidos em 24/12/2026, no formato do arquivo da SEC."""
import datetime as dt

import pytest

from utils import fetch_guidance as fg, lpa_por_classe as lc

HOJE = dt.date(2026, 12, 24)


def _xml(tag, eixo, classes):
    """classes: {membro: [(ini, fim, valor)]}, mais uma linha com segundo membro (que não pode entrar)."""
    ctx, fatos = [], []
    for membro, linhas in classes.items():
        for ini, fim, v in linhas:
            i = f"c-{len(ctx)}"
            m = f'<xbrldi:explicitMember dimension="us-gaap:StatementClassOfStockAxis">{eixo}:{membro}</xbrldi:explicitMember>'
            for extra, val in (("", v), ('<xbrldi:explicitMember dimension="x:Eixo">x:OutroMember</xbrldi:explicitMember>', 999)):
                k = i + ("b" if extra else "")
                ctx.append(f'<context id="{k}"><entity><segment>{m}{extra}</segment></entity><period><startDate>{ini}</startDate>'
                           f'<endDate>{fim}</endDate></period></context>')
                fatos.append(f'<us-gaap:{tag} contextRef="{k}" decimals="2" id="f-{k}" unitRef="usdPerShare">{val}</us-gaap:{tag}>')
    return "<xbrl>" + "\n".join(ctx + fatos) + "</xbrl>"


def _brk(linhas):
    return _xml("EarningsPerShareBasic", "brka", {"EquivalentClassAMember": [(i, f, 1.0) for i, f, _ in linhas], "EquivalentClassBMember": linhas})


BRK = [("10-Q", "2026-11-09", "0001193125-26-452412", _brk([("2026-07-01", "2026-09-30", 10.33), ("2025-07-01", "2025-09-30", 14.28),
                                                            ("2026-01-01", "2026-09-30", 26.92), ("2025-01-01", "2025-09-30", 22.14)])),
       ("10-Q", "2026-08-10", "0001193125-26-341032", _brk([("2026-04-01", "2026-06-30", 11.91), ("2025-04-01", "2025-06-30", 5.73)])),
       ("10-Q", "2026-05-04", "0001193125-26-202243", _brk([("2026-01-01", "2026-03-31", 4.68), ("2025-01-01", "2025-03-31", 2.13)])),
       ("10-K", "2026-03-02", "0001193125-26-083899", _brk([("2025-01-01", "2025-12-31", 31.04), ("2024-01-01", "2024-12-31", 41.27)])),
       ("10-Q", "2025-11-03", "0001193125-25-261548", _brk([("2025-07-01", "2025-09-30", 14.28), ("2024-01-01", "2024-09-30", 32.14)]))]


def _v(linhas):
    return _xml("EarningsPerShareDiluted", "us-gaap", {"CommonClassAMember": linhas, "CommonClassCMember": [(i, f, 50.0) for i, f, _ in linhas]})


V = [("10-K", "2026-11-05", "0001403161-26-000134", _v([("2025-10-01", "2026-09-30", 12.32), ("2024-10-01", "2025-09-30", 10.20)])),
     ("10-Q", "2026-07-29", "0001403161-26-000104", _v([("2026-04-01", "2026-06-30", 2.97), ("2025-10-01", "2026-06-30", 9.14), ("2024-10-01", "2025-06-30", 7.59)])),
     ("10-Q", "2026-04-29", "0001403161-26-000079", _v([("2026-01-01", "2026-03-31", 3.14)])),
     ("10-Q", "2026-01-30", "0001403161-26-000045", _v([("2025-10-01", "2025-12-31", 3.03)]))]


def _rodar(monkeypatch, ticker, cik, docs, **k):
    doc = "brka-x.htm" if ticker != "V" else "v-x.htm"
    por_pasta = {a.replace("-", ""): x for _, _, a, x in docs}
    sub = {"filings": {"recent": {"form": ["4", *(d[0] for d in docs)], "filingDate": ["2026-12-20", *(d[1] for d in docs)],
                                  "accessionNumber": ["x", *(d[2] for d in docs)], "primaryDocument": ["f4.xml", *[doc] * len(docs)]}}}

    class R:
        def __init__(self, d): self.d = d
        def json(self): return self.d
        @property
        def content(self): return self.d.encode()

    def pegar(url, cab):
        if "companyfacts" in url:
            return R({"facts": {"us-gaap": {}}})
        if "submissions" in url:
            return R(sub)
        assert url.endswith(doc.replace(".htm", "_htm.xml"))
        return R(por_pasta[url.split("/")[-2]])
    monkeypatch.setattr(fg, "_get_sec", pegar)
    monkeypatch.setattr(fg, "ajustados_sec", lambda *a, **kw: {})
    return fg.contabil_eua(ticker, HOJE, cabecalho=lambda: {"x": 1}, buscar_cik=lambda t, c: (cik, "Empresa"), **k)


def test_berkshire_classe_b(monkeypatch):
    r = _rodar(monkeypatch, "BRK-B", "0001067983", BRK)
    assert r["status"] == "ok" and [t["lpa"] for t in r["trimestres"]] == [8.90, 4.68, 11.91, 10.33]     # 4º tri = 31,04 - 22,14
    assert r["lpa_12m"] == pytest.approx(35.82) and "classe B" in r["fonte"]
    assert r["trimestre_ano_antes"]["lpa"] == 14.28 and r["trimestres"][-1]["url"].endswith("/1067983/000119312526452412/")
    assert [t["lpa"] for t in r["trimestres_anteriores"]] == [9.13, 2.13, 5.73, 14.28]                   # 41,27 - 32,14


def test_visa_classe_a_ano_fiscal_fechado(monkeypatch):
    r = _rodar(monkeypatch, "V", "0001403161", V)
    assert [t["lpa"] for t in r["trimestres"]] == [3.03, 3.14, 2.97, 3.18] and r["lpa_12m"] == 12.32 and "classe A" in r["fonte"]


def test_classe_nunca_usa_o_texto_do_comunicado(monkeypatch):
    """Balanço novo ainda não saiu: mantém o anterior, sem ler o comunicado (que traz o lucro das duas classes)."""
    monkeypatch.setattr(fg, "_trimestre_pendente_gaap", lambda *a, **k: pytest.fail("leu o comunicado"))
    r = _rodar(monkeypatch, "BRK-B", "0001067983", BRK, anterior={"trimestres": [{"fim": "31/12/2026"}]})
    assert r["status"] == "mantido_ttm_anterior"


def test_anual_so_10k_e_ticker_comum_nao_muda():
    docs = {"filings": {"recent": {"form": ["10-K", "10-Q", "10-K", "10-K"], "filingDate": ["2026-11-05", "2026-07-29", "2025-11-06", "2024-11-13"],
                                   "accessionNumber": ["a", "b", "c", "d"], "primaryDocument": ["v.htm"] * 4}}}
    lidos = []
    lc.com_a_classe("V", "1", {}, lambda: docs, lambda u: lidos.append(u.split("/")[-2]) or "", anual=True)
    assert lidos == ["a", "d"]                                       # último e o de dois anos antes: 5 anos
    f = {"facts": {}}
    assert lc.com_a_classe("MU", "1", f, None, None) is f


def test_dois_valores_no_mesmo_periodo_recusa():
    p = ("2026-01-01", "2026-03-31")
    with pytest.raises(ValueError):
        lc.fatos_do_documento(_v([(*p, 3.0), (*p, 4.0)]), "EarningsPerShareDiluted", "CommonClassAMember")
