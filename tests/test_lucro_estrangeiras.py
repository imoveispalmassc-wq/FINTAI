"""Lucro oficial de empresa estrangeira na SEC (27/12/2026, pedido do usuário: ARM e ASML sem dado no Crescimento)."""
import datetime as dt
import json

import utils.fetch_guidance as fg
from tests.test_quinto_trimestre import _q

# valores reais da Arm (6-K e 20-F lidos em 27/12/2026): o 4º trimestre só sai na carta aos acionistas, 0,29 (ano - 9 meses daria 0,30)
LPA = [("6-K", "2025-07-01", "2025-09-30", .22, "2025-11-05", "a1"), ("6-K", "2025-10-01", "2025-12-31", .21, "2026-02-04", "a2"),
       ("6-K", "2025-04-01", "2025-12-31", .55, "2026-02-04", "a2"), ("20-F", "2025-04-01", "2026-03-31", .85, "2026-05-26", "a3"),
       ("6-K", "2026-04-01", "2026-06-30", .25, "2026-07-29", "a4"), ("6-K", "2026-07-01", "2026-09-30", .12, "2026-11-04", "a5")]
FATOS = {"facts": {"us-gaap": _q("EarningsPerShareDiluted", "USD/shares", LPA)}}
HOJE = dt.date(2026, 12, 27)


def test_le_trimestre_de_6k_e_20f():
    r = fg.lpa_ttm_sec(FATOS, HOJE, "ARM")
    assert r["status"] == "ok" and [t["lpa"] for t in r["trimestres"]] == [.21, .29, .25, .12] and r["lpa_12m"] == .87
    assert r["fonte"].startswith("SEC 6-K/20-F") and r["q4_calculado"] == .30
    assert fg.quinto_trimestre_sec(FATOS, "0001973239", r, "ARM")["trimestre_ano_antes"]["lpa"] == .22


def test_americana_continua_com_o_nome_dos_balancos_dela():
    assert fg._balancos(["10-K", "10-Q"]) == "10-Q/10-K"


def test_leitura_que_falha_nao_apaga_o_registro_da_asml(tmp_path, monkeypatch):
    arq = tmp_path / "contabil_sec.json"
    arq.write_text(json.dumps({"ASML": {"status": "ok", "lpa_12m": 40.4}}))
    monkeypatch.setattr(fg, "ARQ_CONTABIL", arq)
    fg.aplicar_contabil([{"ticker": "ASML", "contabil": {"status": "incompleto", "motivo": "SEC sem EarningsPerShareDiluted"}}])
    assert json.loads(arq.read_text())["ASML"]["lpa_12m"] == 40.4


def test_valor_convertido_de_euro_guarda_o_original_e_o_cambio():
    """CLAUDE.md 2.1: moeda só se mistura com conversão explícita (câmbio da data do anúncio)."""
    for t, r in json.loads((fg.RAIZ / "utils" / "contabil_sec.json").read_text(encoding="utf-8")).items():
        if r.get("moeda_original") != "EUR":
            continue
        for x in [*r["trimestres"], *r["trimestres_anteriores"], r["trimestre_ano_antes"]]:
            assert abs(x["lpa_eur"] * x["taxa_cambio"] - x["lpa"]) < .001 and x["taxa_cambio_data"] == x["data"], (t, x["fim"])


def test_acao_sem_numero_nao_entra_e_as_outras_sao_gravadas(tmp_path, monkeypatch):
    """29/12/2026: a SHEL entrava no arquivo sem nenhum valor e reprovava a revisão do PR inteiro."""
    arq, br = tmp_path / "contabil_sec.json", tmp_path / "contabil_br.json"
    vazia = {"status": "incompleto", "motivo": "SEC sem EarningsPerShareDiluted"}
    arq.write_text(json.dumps({"XP": vazia}))
    monkeypatch.setattr(fg, "ARQ_CONTABIL", arq)
    monkeypatch.setattr(fg, "ARQ_CONTABIL_BR", br)
    assert fg.aplicar_contabil([{"ticker": "SHEL", "contabil": vazia}, {"ticker": "XP", "contabil": {**vazia, "motivo": "outro"}}]) == 0
    boa = {"status": "ok", "lpa_12m": 5.0, "trimestres": [{"fim": "30/09/2026", "lpa": 1.2}]}
    assert fg.aplicar_contabil([{"ticker": "SHEL", "contabil": vazia}, {"ticker": "XP", "contabil": boa}]) == 1       # passou a ter: entra
    tab = json.loads(arq.read_text())
    assert set(tab) == {"XP"} and tab["XP"]["lpa_12m"] == 5.0
    # B3: sem nenhum trimestre não entra; com trimestre lido e à espera de confirmação, continua entrando
    assert fg.aplicar_contabil_br([{"ticker": "AAAA3", "contabil_br": {"status": "pendente", "motivo": "PDF não abriu"}}]) == 0 and not br.exists()
    espera = {"status": "aguardando_confirmacao", "lpa_12m": None, "trimestres": [{"tri": "3T26", "lucro": 1.0}]}
    assert fg.aplicar_contabil_br([{"ticker": "BBBB3", "contabil_br": espera}]) == 1
