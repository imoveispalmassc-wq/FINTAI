"""5º trimestre (pedido do usuário, 16/12/2026): além dos 4 trimestres do TTM, guardar o MESMO trimestre
do ano anterior ao último (LPA GAAP) e 5 trimestres de receita da SEC, para os quadrinhos do trimestre
usarem dado oficial em vez do Yahoo. Nada estimado: sem o dado, o quadrinho some."""
import datetime as dt

import utils.fetch_guidance as fg
from tela.modos import trimestre_oficial


def _q(tag, unid, linhas):
    return {tag: {"units": {unid: [{"form": f, "start": a, "end": b, "val": v, "filed": fl, "accn": ac}
                                   for f, a, b, v, fl, ac in linhas]}}}


# forma da NVDA (ano fiscal termina em janeiro): 4T = ano - 9 meses
LPA = [
    ("10-Q", "2025-07-28", "2025-10-26", 1.30, "2025-11-19", "0001045810-25-000230"),   # 3T FY26 (ano anterior)
    ("10-K", "2025-01-27", "2026-01-25", 4.90, "2026-02-25", "0001045810-26-000010"),
    ("10-Q", "2025-01-27", "2025-10-26", 3.14, "2025-11-19", "0001045810-25-000230"),   # 9 meses FY26
    ("10-Q", "2026-01-26", "2026-04-26", 2.39, "2026-05-28", "0001045810-26-000050"),
    ("10-Q", "2026-04-27", "2026-07-26", 2.46, "2026-08-27", "0001045810-26-000070"),
    ("10-Q", "2026-07-27", "2026-10-25", 2.70, "2026-11-19", "0001045810-26-000090"),
]
REC = [
    ("10-Q", "2025-07-28", "2025-10-26", 57.0e9, "2025-11-19", "0001045810-25-000230"),
    ("10-K", "2025-01-27", "2026-01-25", 216.0e9, "2026-02-25", "0001045810-26-000010"),
    ("10-Q", "2025-01-27", "2025-10-26", 148.0e9, "2025-11-19", "0001045810-25-000230"),
    ("10-Q", "2026-01-26", "2026-04-26", 75.0e9, "2026-05-28", "0001045810-26-000050"),
    ("10-Q", "2026-04-27", "2026-07-26", 85.0e9, "2026-08-27", "0001045810-26-000070"),
    ("10-Q", "2026-07-27", "2026-10-25", 95.0e9, "2026-11-19", "0001045810-26-000090"),
]
FATOS = {"facts": {"us-gaap": {**_q("EarningsPerShareDiluted", "USD/shares", LPA),
                               **_q("Revenues", "USD", REC)}}}
GAAP = {"status": "ok", "trimestres": [{"fim": "25/01/2026", "lpa": 1.76}, {"fim": "26/04/2026", "lpa": 2.39},
                                       {"fim": "26/07/2026", "lpa": 2.46}, {"fim": "25/10/2026", "lpa": 2.70}]}


def test_trimestrais_sec_deriva_o_4o_tri():
    tri = fg.trimestrais_sec(FATOS, "EarningsPerShareDiluted", "USD/shares")
    assert round(tri[dt.date(2026, 1, 25)]["val"], 2) == 1.76          # 4,90 - 3,14
    assert tri[dt.date(2026, 1, 25)]["q4"] == "10-K - 9 meses"


def test_quinto_trimestre_e_receita_com_link_da_sec():
    r = fg.quinto_trimestre_sec(FATOS, "0001045810", GAAP)
    a = r["trimestre_ano_antes"]
    assert a["fim"] == "26/10/2025" and a["lpa"] == 1.30 and a["tipo"] == "GAAP"
    assert a["url"] == "https://www.sec.gov/Archives/edgar/data/1045810/000104581025000230/"
    rec = r["receita_trimestres"]
    assert [x["fim"] for x in rec] == ["26/10/2025", "25/01/2026", "26/04/2026", "26/07/2026", "25/10/2026"]
    assert rec[1]["valor"] == 68.0e9 and rec[1]["q4"] == "10-K - 9 meses"   # 216 - 148
    assert r["receita_fonte"] == "SEC 10-Q/10-K, receita (Revenues)"


def test_sem_o_mesmo_trimestre_do_ano_anterior_nao_inventa():
    fatos = {"facts": {"us-gaap": _q("EarningsPerShareDiluted", "USD/shares", LPA[3:])}}
    assert fg.quinto_trimestre_sec(fatos, "1", GAAP) == {}


def test_tela_usa_so_o_dado_oficial():
    reg = {**GAAP, **fg.quinto_trimestre_sec(FATOS, "0001045810", GAAP)}
    t = trimestre_oficial(reg)
    assert t["lucroTrimestre"] == round((2.70 / 1.30 - 1) * 100, 2)        # +107,69%
    assert t["receitaTrimestre"] == round((95 / 57 - 1) * 100, 2)          # +66,67%
    assert (t["trimestreFim"], t["trimestreAntes"]) == ("25/10/2026", "26/10/2025")
    assert trimestre_oficial(None)["lucroTrimestre"] is None               # sem SEC: some (nada do Yahoo)


def test_prejuizo_no_ano_anterior_nao_vira_porcentagem():
    reg = {**GAAP, "trimestre_ano_antes": {"fim": "26/10/2025", "lpa": -0.5}}
    assert trimestre_oficial(reg)["lucroTrimestre"] is None


def test_quadrinhos_somem_sem_dado():
    from tela.montagem_js import js_da_tela
    js = js_da_tela("detalhe")
    assert "${!d.saude && (tem(L.receitaTrimestre) || tem(L.lucroTrimestre)) ?" in js
    assert "Lucro por ação no trimestre" in js and "Fonte: ${L.trimestreFonte}" in js


def test_card_ultimos_trimestres():
    reg = {**GAAP, **fg.quinto_trimestre_sec(FATOS, "0001045810", GAAP)}
    t5 = trimestre_oficial(reg)["trimestres5"]
    assert [x["fim"] for x in t5] == ["26/10/2025", "25/01/2026", "26/04/2026", "26/07/2026", "25/10/2026"]
    assert t5[0]["anoAntes"] and t5[0]["lpa"] == 1.30 and t5[0]["receita"] == 57.0e9
    assert t5[1]["receita"] == 68.0e9 and not t5[-1]["anoAntes"]
    from components.lpa_chart import pontos_por_trimestre
    lpa, receita, _ = pontos_por_trimestre({"lynch": {"trimestres5": t5}})
    assert [x["ano"] for x in lpa] == ["out/25", "jan/26", "abr/26", "jul/26", "out/26"] and len(receita) == 5


def test_card_sem_quinto_trimestre_mostra_so_os_4():
    t5 = trimestre_oficial(GAAP)["trimestres5"]
    assert len(t5) == 4 and all(x["receita"] is None for x in t5)


# ---------------------------------------------------------- ano anterior que faltava (auditoria, item 12, 24/12/2026)
ANT = [{"fim": "31/01/2025", "lpa": 0.5}, {"fim": "27/04/2025", "lpa": 0.6}, {"fim": "27/07/2025", "lpa": 1.0},
       {"fim": "26/10/2025", "lpa": 1.30, "tipo": "GAAP"}]


def test_tela_le_o_ano_anterior_em_trimestres_anteriores():
    """ORCL e UNH: o número estava gravado só em `trimestres_anteriores`."""
    t = trimestre_oficial({**GAAP, "trimestres_anteriores": ANT})
    assert t["lucroTrimestre"] == round((2.70 / 1.30 - 1) * 100, 2) and t["trimestreAntes"] == "26/10/2025"
    assert [x["anoAntes"] for x in t["trimestres5"]] == [True, False, False, False, False]
    # último dos anteriores não termina 1 ano antes, ou não é GAAP: não compara
    assert trimestre_oficial({**GAAP, "trimestres_anteriores": ANT[:3]})["lucroTrimestre"] is None
    assert trimestre_oficial({**GAAP, "trimestres_anteriores": [*ANT[:3], {**ANT[3], "tipo": "Ajustado"}]})["lucroTrimestre"] is None


def test_ano_anterior_sai_da_mesma_linha_do_ttm():
    """ABNB: só a linha de operações contínuas tem os trimestres."""
    fatos = {"facts": {"us-gaap": _q(fg.TAG_LPA_CONTINUAS, "USD/shares", LPA)}}
    gaap = fg.lpa_ttm_sec(fatos, dt.date(2026, 11, 22))
    assert gaap["status"] == "ok" and gaap["tag_lpa"] == fg.TAG_LPA_CONTINUAS
    assert fg.quinto_trimestre_sec(fatos, "1", gaap)["trimestre_ano_antes"]["lpa"] == 1.30


def test_completa_o_ano_anterior_quando_o_ultimo_trimestre_veio_do_comunicado(monkeypatch, tmp_path):
    """CTAS e NKE: o balanço do último trimestre ainda não está na SEC, mas o do ano anterior está."""
    import json
    import types
    fatos = {"facts": {"us-gaap": _q("EarningsPerShareDiluted", "USD/shares", [x for x in LPA if x[2] != "2026-10-25"])}}
    monkeypatch.setattr(fg, "_get_sec", lambda u, c: types.SimpleNamespace(json=lambda: fatos))
    salvo = {**GAAP, "lpa_12m": 9.31, "fonte": "release", "last_updated": "x"}
    c = fg.contabil_eua("NVDA", dt.date(2026, 11, 22), cabecalho=lambda: {"x": 1}, buscar_cik=lambda t, k: ("0001045810", "NVIDIA"),
                        anterior=salvo, buscar_pendente=lambda *a, **k: None)
    assert c["status"] == "mantido_ttm_anterior" and c["completar"]["trimestre_ano_antes"]["lpa"] == 1.30
    arq = tmp_path / "c.json"
    arq.write_text(json.dumps({"NVDA": salvo}), encoding="utf-8")
    monkeypatch.setattr(fg, "ARQ_CONTABIL", arq)
    assert fg.aplicar_contabil([{"ticker": "NVDA", "contabil": c}]) == 1
    novo = json.loads(arq.read_text(encoding="utf-8"))["NVDA"]
    assert novo["trimestre_ano_antes"]["lpa"] == 1.30 and "completar" not in novo
    assert {k: novo[k] for k in salvo} == salvo                              # o que já estava gravado não muda


def test_guarda_o_lucro_antes_do_imposto_e_o_da_operacao():
    """28/12/2026, pedido do usuário (lucro limpo dos EUA): cada par da mesma linha; 4º tri = ano - 9 meses; sem par, nada."""
    imposto, operacao = fg.TAGS_LUCRO_LIMPO["antes_imposto"][1], "OperatingIncomeLoss"
    fatos = {"facts": {"us-gaap": {**FATOS["facts"]["us-gaap"], **_q(imposto, "USD", REC), **_q(operacao, "USD", REC[-1:])}}}
    r = fg.quinto_trimestre_sec(fatos, "0001045810", GAAP)["lucro_limpo"]
    assert (r["fim"], r["fim_antes"], r["antes_imposto"], r["antes_imposto_antes"]) == ("25/10/2026", "26/10/2025", 95.0e9, 57.0e9)
    assert r["url_antes"].endswith("/1045810/000104581025000230/") and "operacional" not in r
    fatos["facts"]["us-gaap"].update(_q(operacao, "USD", REC))
    assert fg.lucro_limpo_sec(fatos, "1", dt.date(2026, 1, 25)) == {}                                    # sem o de um ano antes
    assert fg.lucro_limpo_sec(fatos, "1", dt.date(2026, 10, 25))["operacional_antes"] == 57.0e9
    assert "lucro_limpo" not in fg.quinto_trimestre_sec(FATOS, "1", GAAP)


def test_sem_a_linha_pronta_o_lucro_antes_do_imposto_sai_da_soma():
    """COST (29/12/2026): a SEC não traz a linha; lucro 2.514 + imposto 564 = 3.078, o número do balanço."""
    def tag(atual, antes, accn="n1"):
        um = lambda ini, fim, val, a: {"start": ini, "end": fim, "val": val, "filed": "2026-12-16", "form": "10-Q", "accn": a}      # noqa: E731
        return {"units": {"USD": [um("2026-08-31", "2026-11-22", atual, accn), um("2025-09-01", "2025-11-23", antes, accn)]}}
    fim = dt.date(2026, 11, 22)
    ler = lambda **k: fg.lucro_limpo_sec({"facts": {"us-gaap": k}}, "909832", fim)      # noqa: E731
    lucro, imposto = tag(2514e6, 2001e6), tag(564e6, 582e6)
    r = ler(NetIncomeLoss=lucro, IncomeTaxExpenseBenefit=imposto, OperatingIncomeLoss=tag(2920e6, 2463e6))
    assert (r["antes_imposto"], r["antes_imposto_antes"], r["operacional"]) == (3078e6, 2583e6, 2920e6) and "imposto de renda" in r["fonte"]
    assert ler(NetIncomeLoss=lucro) == {}                                                                # sem o imposto, não calcula
    assert ler(NetIncomeLoss=lucro, IncomeTaxExpenseBenefit=tag(564e6, 582e6, "outro")) == {}            # documentos diferentes: não mistura
    assert ler(NetIncomeLoss=lucro, IncomeTaxExpenseBenefit=imposto, IncomeLossFromDiscontinuedOperationsNetOfTax=tag(1e6, 1e6)) == {}
