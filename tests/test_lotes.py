"""Robôs em lotes (utils/lotes.py, 16/12/2026): atuais primeiro e sem limite novo, lote de novos por
dia, teto de chamadas pagas só para novos, prazo que encerra o robô gravando o que já fez."""
import datetime as dt
import json
from pathlib import Path

import pytest

import utils.biblioteca as bib
import utils.fetch_guidance as fg
import utils.lotes as lotes
import utils.ttm_auto as ttm

HOJE = dt.date(2026, 12, 16)


def todos_divulgaram(tickers, hoje):
    """Checagem barata falsa: todo novo divulgou hoje (sem rede)."""
    return {t: [{"fonte": "SEC", "form": "8-K", "data": hoje.isoformat()}] for t in tickers}, {}


class Relogio:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


# ------------------------------------------------------------ regras puras
def test_lote_do_dia_roda_a_lista_inteira_sem_repetir_e_sem_estado():
    novos = [f"N{i:03d}" for i in range(158)]
    vistos = []
    for d in range(8):
        lote = lotes.lote_do_dia(novos, HOJE + dt.timedelta(days=d), 20)
        assert len(lote) == 20 and len(set(lote)) == 20
        vistos += lote
    assert set(vistos) == set(novos)                       # 8 dias cobrem os 158
    assert lotes.lote_do_dia(novos, HOJE, 20) == lotes.lote_do_dia(novos, HOJE, 20)
    assert lotes.lote_do_dia(novos[:5], HOJE, 20) == novos[:5]
    assert lotes.lote_do_dia(novos, HOJE, 0) == [] and lotes.lote_do_dia([], HOJE, 20) == []


def test_ordem_atuais_primeiro_na_ordem_original_depois_lote_de_novos():
    tickers = ["N1", "BBAS3", "N2", "NVDA", "N3", "AAPL"]
    ordem, lote = lotes.ordem_de_execucao(tickers, HOJE, novos={"N1", "N2", "N3"}, tamanho=2)
    assert ordem[:3] == ["BBAS3", "NVDA", "AAPL"]
    assert len(ordem) == 5 and set(ordem[3:]) == lote and lote <= {"N1", "N2", "N3"}


def test_lista_ampliada_real_vira_lote_de_20_por_dia():
    tickers = json.loads((Path(fg.__file__).parent / "guidance_tickers.json").read_text(encoding="utf-8"))
    ordem, lote = lotes.ordem_de_execucao(tickers, HOJE, tamanho=20)
    assert len(lotes.novos_da_lista()) == 159 and len(lote) == 20   # 158 de 15/12 + MU (16/12)
    assert ordem[:19] == tickers[:19]                       # os 19 atuais, na ordem de sempre


def test_teto_pago_nunca_bloqueia_atual_e_bloqueia_novo_sem_saldo():
    teto = lotes.TetoPago(2)                                # total da execução; atuais contam mas não param
    assert teto.pode(True, 2)
    teto.usar(2)
    assert not teto.pode(True) and teto.pode(False)
    teto.usar(5)                                            # atual é contado, nunca bloqueado
    assert teto.usadas == 7 and teto.pode(False)


def test_prazo_e_ambiente(monkeypatch):
    rel = Relogio()
    p = lotes.Prazo(1, relogio=rel)
    assert not p.esgotado()
    rel.t = 61
    assert p.esgotado()
    assert not lotes.Prazo(0, relogio=rel).esgotado()      # 0 = sem prazo
    monkeypatch.setenv("FINTAI_TETO_PAGO", "7")
    monkeypatch.setenv("FINTAI_LOTE_NOVOS", "abc")         # valor inválido cai no padrão
    assert lotes.TetoPago.do_ambiente(30).maximo == 7
    assert lotes.ordem_de_execucao(["A", "B"], HOJE, novos={"B"})[1] == {"B"}


# ------------------------------------------------------------ robô de guidance
@pytest.fixture
def robo(tmp_path, monkeypatch):
    lista = tmp_path / "t.json"
    lista.write_text(json.dumps(["NVDA", "AVGO", "JPM"]), encoding="utf-8")
    cod = tmp_path / "c.json"
    cod.write_text(json.dumps({"sec": {"AVGO": {"cik": "1", "desde": "15/12/2026"},
                                       "JPM": {"cik": "2", "desde": "15/12/2026"}}}), encoding="utf-8")
    vistos = tmp_path / "v" / "v.json"
    for nome, valor in (("ARQ_TICKERS", lista), ("ARQ_CODIGOS", cod), ("ARQ_AUTO", tmp_path / "a.json"),
                        ("ARQ_VISTOS", vistos), ("ARQ_INICIAL", tmp_path / "i.json"),
                        ("ARQ_LOG", tmp_path / "l.json"), ("ARQ_CONTABIL", tmp_path / "s.json"),
                        ("ARQ_CONTABIL_BR_CFG", tmp_path / "b.json")):
        monkeypatch.setattr(fg, nome, valor)
    monkeypatch.setattr(fg, "planejar_inicial", lambda *a, **k: None)
    monkeypatch.setattr(fg, "contabil_eua", lambda *a, **k: {"status": "incompleto", "motivo": "teste"})
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")

    def planejar_ticker(t, hoje, anterior, vistos_t, **k):
        vistos_t.add(f"doc-{t}")
        fg._cobrar_chamada_paga()                          # o ponto real de cobrança (antes da API)
        return {"ticker": t, "acao": "nada", "motivo": "sem guidance", "novo": None, "anterior": None}
    monkeypatch.setattr(fg, "planejar_ticker", planejar_ticker)
    return vistos


def test_teto_adia_ticker_novo_sem_gravar_visto_e_nao_toca_no_atual(robo):
    plano = {i["ticker"]: i for i in fg.planejar(HOJE, teto=lotes.TetoPago(1), prazo=lotes.Prazo(0), buscar_divulgacao=todos_divulgaram)}
    assert plano["NVDA"]["acao"] == "nada"                   # atual: roda e é contado (usa 1)
    assert plano["AVGO"]["acao"] == "adiado" and plano["JPM"]["acao"] == "adiado"
    vistos = json.loads(robo.read_text(encoding="utf-8"))
    assert vistos == {"NVDA": ["doc-NVDA"]}                 # documento do adiado continua "não visto"
    assert fg._TETO_CLAUDE is None and fg._CACHE_EXECUCAO is None   # nada vaza para fora da execução


def test_teto_com_saldo_deixa_novo_rodar(robo):
    plano = {i["ticker"]: i for i in fg.planejar(HOJE, teto=lotes.TetoPago(5), prazo=lotes.Prazo(0), buscar_divulgacao=todos_divulgaram)}
    assert all(i["acao"] == "nada" for i in plano.values()) and len(plano) == 3


def test_prazo_esgotado_roda_atuais_e_para_antes_dos_novos(robo):
    rel = Relogio()
    prazo = lotes.Prazo(1, relogio=rel)
    rel.t = 10_000                                           # passou do prazo antes de começar
    plano = fg.planejar(HOJE, teto=lotes.TetoPago(99), prazo=prazo, buscar_divulgacao=todos_divulgaram)
    assert [i["ticker"] for i in plano] == ["NVDA"]


def test_cache_da_execucao_baixa_a_lista_da_sec_uma_vez(robo, monkeypatch):
    chamadas = []

    class Resp:
        def json(self):
            return {"0": {"ticker": "NVDA", "cik_str": 1045810, "title": "NVIDIA"}}
    monkeypatch.setattr(fg, "_get_sec", lambda url, cab: chamadas.append(url) or Resp())
    monkeypatch.setattr(fg, "planejar_ticker", lambda t, *a, **k: (
        fg.cik_do_ticker(t, {"User-Agent": "x"}),
        {"ticker": t, "acao": "nada", "motivo": "", "novo": None, "anterior": None})[1])
    fg.planejar(HOJE, teto=lotes.TetoPago(99), prazo=lotes.Prazo(0), buscar_divulgacao=todos_divulgaram)
    assert len(chamadas) == 1
    fg.tickers_sec({"User-Agent": "x"})
    fg.tickers_sec({"User-Agent": "x"})
    assert len(chamadas) == 3                                # fora da execução: sem cache, como antes


# ------------------------------------------------------------ robô da biblioteca
def test_biblioteca_teto_so_para_novo_e_prazo(tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(bib, "obter", lambda t, *a, **k: chamadas.append(t) or None)
    arq = tmp_path / "b.json"
    arq.write_text("{}", encoding="utf-8")
    res = bib.atualizar_tickers(["NVDA", "AVGO", "JPM"], hoje=HOJE, caminho=arq, novos={"AVGO", "JPM"},
                                teto=lotes.TetoPago(4), prazo=lotes.Prazo(0))
    # teto é o total da execução: NVDA (atual) usa 2 e nunca é bloqueado; AVGO usa os 2 restantes; JPM adiado
    assert chamadas == ["NVDA", "AVGO"]
    assert [r.get("adiado") for r in res] == [None, None, True]
    rel = Relogio()
    prazo = lotes.Prazo(1, relogio=rel)
    rel.t = 10_000
    chamadas.clear()
    bib.atualizar_tickers(["NVDA", "AVGO"], hoje=HOJE, caminho=arq, novos={"AVGO"},
                          teto=lotes.TetoPago(99), prazo=prazo)
    assert chamadas == ["NVDA"]
    chamadas.clear()
    bib.atualizar_tickers(["NVDA", "AVGO"], hoje=HOJE, caminho=arq)        # sem lotes: como antes
    assert chamadas == ["NVDA", "AVGO"]


# ------------------------------------------------------------ TTM diário
class FontesFake:
    def __init__(self, falha):
        self.falha = falha

    def dolar(self, dia):
        return {}

    def documentos_novos(self, t, dia):
        if t in self.falha:
            raise ttm.ErroRede(f"HTTP 503 em {t}")
        return []

    def preco_fechamento(self, t, dia):
        return {"preco": 100.0, "preco_data": dia.isoformat(), "preco_moeda": "USD", "preco_fonte": "teste"}


def _base(tmp_path):
    reg = next(r for r in json.loads((Path(ttm.__file__).parent / "ttm_diario.json").read_text(encoding="utf-8"))
               if r["ticker"] == "AAPL")
    reg = {**reg, "regra_ttm": ttm.REGRA_TTM}      # já calculado pela regra atual: sem documento novo, não refaz
    (tmp_path / "guidance_tickers.json").write_text(json.dumps(["AAPL", "AVGO"]), encoding="utf-8")
    (tmp_path / "empresas_codigos.json").write_text(
        json.dumps({"sec": {"AVGO": {"cik": "1", "desde": "15/12/2026"}}}), encoding="utf-8")
    (tmp_path / "ttm_diario.json").write_text(json.dumps([reg]), encoding="utf-8")
    (tmp_path / "last_run.json").write_text(json.dumps({"last_run": "2026-12-15"}), encoding="utf-8")
    return tmp_path


def test_ttm_erro_de_ticker_novo_nao_trava_o_ttm_dos_atuais(tmp_path):
    base = _base(tmp_path)
    assert ttm.executar(base, HOJE, FontesFake({"AVGO"}), prazo=lotes.Prazo(0)) == 0
    saida = json.loads((base / "ttm_diario.json").read_text(encoding="utf-8"))
    assert {r["ticker"] for r in saida if r["data"] == HOJE.isoformat()} == {"AAPL"}


def test_ttm_erro_de_ticker_atual_continua_travando_como_antes(tmp_path):
    base = _base(tmp_path)
    antes = (base / "ttm_diario.json").read_text(encoding="utf-8")
    assert ttm.executar(base, HOJE, FontesFake({"AAPL"}), prazo=lotes.Prazo(0)) == 1
    assert (base / "ttm_diario.json").read_text(encoding="utf-8") == antes
