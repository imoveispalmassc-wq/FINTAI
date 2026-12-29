"""Lucro lido no comunicado de resultados (24/12/2026). Linhas reais dos comunicados (SEC 8-K Exhibit 99.1) do trimestre de dezembro/2025 e da ADBE."""
import datetime as dt

import pytest

from utils import fetch_guidance as fg
from utils import lucro_do_comunicado as lc
from utils import lucro_eua as le

D = dt.date
FIM = "fourth quarter ended December 31, 2025. "


def _c(ano_antes, ultimos, anual=None, nove=None, apos=D(2025, 9, 30), fim_antes=D(2024, 12, 31), calculado=True):
    c = {"apos": apos, "ano_antes_fim": fim_antes, "ano_antes": ano_antes, "ano_antes_calculado": calculado, "ultimos": ultimos}
    return c if anual is None else {**c, "anual_antes": anual, "nove_meses": nove}


CASOS = {
    "MSFT": ("Three Months Ended December 31, 2025 2024 Six Months Ended December 31, 2025 2024 Diluted $ 5.16 $ 3.23 $ 8.87 $ 6.53 Diluted 7,460 7,468 "
             "Net Income Diluted Earnings per Share 2024 As Reported (GAAP) $ 24,108 $ 3.23 2025 As Adjusted (non-GAAP) $ 30,875 $ 4.14",
             _c(3.23, [3.46, 3.65, 3.72], calculado=False), (5.16, None)),
    "NFLX": ("Three Months Ended December 31, 2025 September 30, 2025 December 31, 2024 Diluted EPS $ 0.43 $ 0.66 $ 0.72 $ 0.59 $ 0.56 $ 0.76 "
             "Diluted $ 0.56 $ 0.59 $ 0.43 $ 2.53 $ 1.98 Diluted 4,317,144 4,340,392", _c(0.43, [0.66, 0.72, 0.59], 1.98, 1.97), (0.56, 2.53)),
    "INTC": ("Three Months Ended Dec 27, 2025 Dec 28, 2024 Earnings (loss) per share attributable to Intel—diluted $ (0.12 ) $ (0.03 ) $ (0.06 ) $ (4.38 ) "
             "Non-GAAP earnings (loss) per share attributable to Intel—diluted $ 0.15 $ 0.13 $ 0.42 $ (0.13 )",
             _c(-0.03, [-0.19, -0.67, 0.90], -4.38, 0.06, D(2025, 9, 27), D(2024, 12, 28)), (-0.12, -0.06)),
    "CAT": ("Three Months Ended December 31, 2025 2024 Profit per common share — diluted 2 $ 5.12 $ 5.78 $ 18.81 $ 22.05 – Diluted 2 469.0 482.6 472.3 489.4",
            _c(5.78, [4.20, 4.62, 4.88], 22.05, 13.69), (5.12, 18.81)),
    "UBER, ano antigo primeiro": ("Three Months Ended December 31, 2024 2025 Diluted $ 3.21 $ 0.14 $ 4.56 $ 4.73 GAAP Diluted EPS $ 3.21 $ 0.14 (96)%",
                                  _c(3.21, [0.83, 0.63, 3.11], 4.56, 4.59), (0.14, 4.73)),
    "KO, ano em outra tabela": (FIM + "Diluted Net Income Per Share1 $ 0.53 $ 0.51 4 Effect of dilutive securities 11 11 (8) Diluted Net Income Per Share1 $ 3.04 $ 2.46 23 "
                                "Comparable (Non-GAAP) diluted net income per share $ 0.58 $ 0.55", _c(0.51, [0.77, 0.88, 0.86], 2.46, 2.51), (0.53, 3.04)),
    "JPM": (FIM + "4Q25 3Q25 4Q24 Earnings per share - diluted $ 4.63 $ 5.07 $ 4.81 $ (0.44) (9)% $ (0.18) (4)%", _c(4.81, [5.07, 5.24, 5.07], 19.75, 15.38), (4.63, None)),
    "XOM": ("Three Months Ended December 31, 2025 2024 Earnings per common share - assuming dilution (U.S. dollars) 1.53 1.72 6.70 7.84 "
            "Average - assuming dilution 4,238 4,413", _c(1.72, [1.76, 1.64, 1.76], 7.84, 5.16), (1.53, 6.70)),
    # contábil e ajustado iguais no ano anterior (0,60): só a sequência inteira separa os dois
    "TSLA, 5 trimestres": (FIM + "Q4-2024 Q1-2025 Q2-2025 Q3-2025 Q4-2025 Diluted (1) $ 0.60 $ 0.12 $ 0.33 $ 0.39 $ 0.24 EPS, diluted (GAAP) (1) 0.60 0.12 0.33 0.39 0.24 -60% "
                           "EPS, diluted (non-GAAP) (1) (2) 0.60 0.27 0.40 0.50 0.50 -17%", _c(0.60, [0.12, 0.33, 0.39], 2.04, 0.84), (0.24, None)),
}


@pytest.mark.parametrize("nome", CASOS)
def test_comunicados_reais(nome):
    texto, conhecidos, (tri, ano) = CASOS[nome]
    r, motivo = lc.ler(texto, conhecidos, D(2026, 2, 4))
    assert r, motivo
    assert (r["lpa"], r["ano"]) == (tri, ano) and r["fim"].year == 2025


@pytest.mark.parametrize("texto, motivo", [
    ("Diluted $ 0.53 $ 0.51", "data de fim"),
    (FIM + "Non-GAAP diluted $ 0.58 $ 0.55", "nenhuma linha"),                                   # só o ajustado
    (FIM + "Diluted $ 0.63 $ 0.51 Adjusted diluted $ 0.68 $ 0.51", "valores diferentes"),        # duas linhas casam e discordam
    (FIM + "Diluted $ 0.51 $ 0.53", "quase iguais"),                                             # qual é o novo? sem prova da ordem
    (FIM + "Diluted $ 0.51 $ 0.90", "nenhuma linha"),                                            # ano antigo primeiro, sem o ano inteiro
    (FIM + "Earnings from discontinued operations - diluted $ (0.07) $ 0.04 Diluted $ 0.53 $ 0.51", "descontinuadas"),
    ("quarter ended September 30, 2025 Diluted $ 0.53 $ 0.51", "data de fim")])
def test_sem_prova_nao_vale(texto, motivo):
    r, m = lc.ler(texto, _c(0.51, [0.77, 0.88, 0.86], 2.46, 2.51), D(2026, 2, 4))
    assert r is None and motivo in m


# ---- a conta inteira, com os números da ADBE (SEC e comunicado de 09/12/2026)
ADBE = ("Three Months Ended November 27, 2026 November 28, 2025 Twelve Months Ended November 27, 2026 November 28, 2025 Diluted net income per share "
        "$ 4.80 $ 4.45 $ 18.27 $ 16.70 Shares 388 417 Non-GAAP diluted net income per share $ 6.38 $ 5.50 $ 24.52 $ 20.94")


def _fatos(com_10k=False):
    p = [("2024-11-30", "2025-02-28", 4.14, "10-Q", "2025-03-26"), ("2025-03-01", "2025-05-30", 3.94, "10-Q", "2025-06-25"),
         ("2025-05-31", "2025-08-29", 4.18, "10-Q", "2025-09-24"), ("2024-11-30", "2025-08-29", 12.26, "10-Q", "2025-09-24"),
         ("2024-11-30", "2025-11-28", 16.7, "10-K", "2026-01-15"), ("2025-11-29", "2026-02-27", 4.6, "10-Q", "2026-03-25"),
         ("2026-02-28", "2026-05-29", 4.25, "10-Q", "2026-06-15"), ("2026-05-30", "2026-08-28", 4.62, "10-Q", "2026-09-22"),
         ("2025-11-29", "2026-08-28", 13.47, "10-Q", "2026-09-22")]
    if com_10k:
        p.append(("2025-11-29", "2026-11-27", 18.27, "10-K", "2027-01-14"))
    return {"facts": {"us-gaap": {"EarningsPerShareDiluted": {"units": {"USD/shares": [
        {"start": a, "end": b, "val": v, "form": f, "filed": d, "accn": f"0000796343-{d[2:4]}-000001"} for a, b, v, f, d in p]}}}}}


@pytest.fixture
def sec(monkeypatch, tmp_path):
    monkeypatch.setattr(fg, "ARQ_CONTABIL", tmp_path / "contabil_sec.json")
    monkeypatch.setattr(fg, "ARQ_Q4_RELEASE", tmp_path / "q4.json")
    monkeypatch.setattr(fg, "ajustados_sec", lambda *a: {})
    monkeypatch.setattr(fg, "documentos_sec_periodo", lambda cik, cab, i, f: [d for d in [{"form": "8-K", "data": "2026-12-09"}] if i <= D(2026, 12, 9) <= f])
    monkeypatch.setattr(fg, "anexo_sec", lambda doc, cab: ("https://www.sec.gov/x/ex991.htm", ADBE))

    def ler(hoje, anterior=None, com_10k=False):
        monkeypatch.setattr(fg, "fatos_sec", lambda *a, **k: _fatos(com_10k))
        return fg.contabil_eua("ADBE", hoje, cabecalho=lambda: {"x": 1}, buscar_cik=lambda t, c: ("0000796343", "Adobe"), anterior=anterior)
    return ler


def test_adbe_entra_pelo_comunicado_e_depois_vale_o_balanco(sec):
    antes = sec(D(2026, 12, 8))
    assert antes["lpa_12m"] == 17.91 and "do_comunicado" not in antes                 # nada divulgado ainda
    c = sec(D(2026, 12, 24), antes)
    ultimo = c["trimestres"][-1]
    assert (c["status"], c["lpa_12m"], c["do_comunicado"]) == ("ok", 18.27, True)
    assert (ultimo["fim"], ultimo["lpa"], ultimo["url"], ultimo["data"]) == ("27/11/2026", 4.8, "https://www.sec.gov/x/ex991.htm", "09/12/2026")
    assert c["trimestre_ano_antes"]["lpa"] == 4.45 and c["trimestre_ano_antes"]["url"]
    assert le._novidade(antes, c, D(2026, 12, 24))
    fg.aplicar_contabil([{"ticker": "ADBE", "contabil": c}])
    salvo = fg._ler_json(fg.ARQ_CONTABIL, {})["ADBE"]
    assert not le._novidade(salvo, c, D(2026, 12, 25))                                # o mesmo comunicado não regrava
    k = sec(D(2027, 1, 15), salvo, com_10k=True)
    assert k["lpa_12m"] == 18.27 and "do_comunicado" not in k and k["trimestres"][-1]["lpa"] == 4.8
    assert le._novidade(salvo, k, D(2027, 1, 15))


def test_comunicado_que_nao_abre_deixa_a_janela_da_sec(sec, monkeypatch):
    monkeypatch.setattr(fg, "anexo_sec", lambda *a: (_ for _ in ()).throw(ConnectionError("SEC")))
    assert sec(D(2026, 12, 24))["lpa_12m"] == 17.91


@pytest.mark.parametrize("envio, do_comunicado, le_de_novo", [
    (("8-K", "2027-01-20", "2.02,9.01"), False, True), (("8-K", "2027-01-20", "5.02"), False, False), (("8-K", "2026-10-29", "2.02"), False, False),
    (("8-K", "2027-01-20", "2.02"), True, False), (("10-K", "2027-02-10", ""), True, True)])
def test_porta_so_olha_o_indice(monkeypatch, envio, do_comunicado, le_de_novo):
    form, data, itens = envio
    monkeypatch.setattr(fg, "cabecalho_sec", lambda: {"x": 1})
    monkeypatch.setattr(fg, "cik_do_ticker", lambda t, c: ("1", "X"))
    monkeypatch.setattr(fg, "submissions_sec", lambda cik, cab: {"filings": {"recent": {"form": [form], "filingDate": [data], "items": [itens]}}})
    fim = "31/12/2026" if do_comunicado else "30/09/2026"
    reg = {"status": "ok", "trimestres": [{"fim": fim}], **({"do_comunicado": True} if do_comunicado else {})}
    assert le.saiu_documento("X", reg, D(2027, 2, 11)) is le_de_novo


# ---- receita do mesmo comunicado (29/12/2026: CEG e CTAS ficavam "Sem dado" na 1ª etapa do Estudo até sair o balanço)
CTAS = ("Three Months Ended November 30, 2026 November 30, 2025 % Change Revenue: Uniform rental and facility services $ 2,341,002 $ 2,155,307 8.6% "
        "Other 725,065 644,685 12.5% Total revenue 3,066,067 2,799,992 9.5% Costs and expenses: Cost of uniform rental 1,160,000 1,080,000 7.4%")


@pytest.mark.parametrize("texto, antes, ultimo, oficiais, esperado", [
    (CTAS, 2799992e3, 3013981e3, [2799992e3, 3013981e3], 3066067e3),
    ("Operating revenues $ 9,550 $ 6,570 $ 28,176 $ 19,459", 6570e6, 7504e6, [], 9550e6),
    ("Revenue $ 5,000 $ 4,800 $ 4,000 4 %", 4000e6, 4800e6, [], 5000e6),                                   # trimestre anterior no meio
    ("Revenue was $3.07 billion, compared to $2.80 billion. " + CTAS, 2799992e3, None, [], 3066067e3),       # frase em bilhões não atrapalha
    ("Total revenue (in millions) $ 3,066.1 $ 2,800.0 " + CTAS, 2799992e3, None, [], 3066067e3),             # a mesma receita arredondada: vale a exata
    ("Organic revenue 3,020,000 2,799,992 7.9% " + CTAS, 2799992e3, None, [], None),                          # receita ajustada discorda
    ("Net sales $ 3,500 $ 4,000 $ 5,000", 4000e6, None, [3500e6, 4000e6], None),                              # do ano antigo para o novo
    ("Total revenue 3,066,067 2,700,000 13.6%", 2799992e3, None, [], None),                                   # não bate com o oficial
    ("Revenue $ 9 $ 6", 6e6, None, [], None)])                                                               # poucos dígitos: coincidência
def test_receita_so_vale_com_a_do_ano_anterior_ao_lado(texto, antes, ultimo, oficiais, esperado):
    assert lc.ler_receita(texto, antes, ultimo, oficiais) == esperado


def test_receita_entra_com_o_comunicado_e_nao_some_depois(sec, monkeypatch):
    f, base = _fatos(), [("2025-08-30", "2025-11-28", 6194e6), ("2025-11-29", "2026-02-27", 6400e6), ("2026-02-28", "2026-05-29", 6500e6), ("2026-05-30", "2026-08-28", 6600e6)]
    f["facts"]["us-gaap"]["Revenues"] = {"units": {"USD": [{"start": a, "end": b, "val": v, "form": "10-Q", "filed": b, "accn": "0000796343-26-000001"} for a, b, v in base]}}
    monkeypatch.setattr(fg, "anexo_sec", lambda doc, cab: ("https://www.sec.gov/x/ex991.htm", ADBE + " Total revenue 6,900 6,194 23,000 21,000"))
    sec(D(2026, 12, 24))
    monkeypatch.setattr(fg, "fatos_sec", lambda *a, **k: f)
    c = fg.contabil_eua("ADBE", D(2026, 12, 24), cabecalho=lambda: {"x": 1}, buscar_cik=lambda t, c: ("0000796343", "Adobe"))
    r = c["receita_trimestres"]
    assert len(r) == 5 and (r[0]["valor"], r[-1]["valor"], r[-1]["form"], r[-1]["url"]) == (6194e6, 6900e6, "8-K", "https://www.sec.gov/x/ex991.htm")
    assert r[-1]["fim"] == c["trimestres"][-1]["fim"] == "27/11/2026" and "8-K Exhibit 99.1" in c["receita_fonte"] and "receita_comunicado" not in c
    sem = {k: v for k, v in c.items() if not k.startswith("receita_")}
    assert fg._preservar_marcacoes(c, dict(sem))["receita_trimestres"] == r                                   # mesma janela: não some
    outro = {**sem, "trimestres": [*sem["trimestres"][1:], {"fim": "26/02/2027", "lpa": 5.0}]}
    assert "receita_trimestres" not in fg._preservar_marcacoes(c, outro)                                      # trimestre novo: a antiga não serve
