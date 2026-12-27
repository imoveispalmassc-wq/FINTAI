"""Lista FINTAI (27/12/2026, pedido do usuário): 10 ações dos EUA e 10 do Brasil que passam em mais etapas do Estudo."""
import datetime as dt
import json

import tela.estudo
from utils import lista_fintai, registro_estudo

HOJE = dt.date(2026, 12, 27)


def _a(ticker, passa=1, ordem=0.0):
    return {"ticker": ticker, "pregao": "2026-12-24", "passa": passa, "ordem": (-passa, False, False, False, ordem)}


def test_dez_por_pais_na_ordem_do_estudo_uma_por_empresa_e_sem_reprovada():
    eua = [_a(f"T{n:02d}", ordem=n) for n in range(12)] + [_a("DUAS", 2, 99.0)]
    brasil = [_a("BBDC4.SA", ordem=1.0), _a("BBDC3.SA", ordem=1.1), _a("RENT3.SA", ordem=0.5), _a("ZERO3.SA", 0)]
    lista = lista_fintai.montar(eua + brasil)
    assert lista["eua"]["tickers"] == ["DUAS"] + [f"T{n:02d}" for n in range(9)]
    assert lista["brasil"]["tickers"] == ["RENT3.SA", "BBDC4.SA"]       # sobra vaga: não completa com quem não passou em nenhuma


def test_tela_so_aceita_lista_inteira_e_recente():
    boa = lista_fintai.montar([_a("MU"), _a("PETR4.SA")])
    assert lista_fintai.conferir(boa, HOJE) == {"tickers": ["MU", "PETR4.SA"], "eua": 1, "brasil": 1, "pregao": dt.date(2026, 12, 24)}
    assert lista_fintai.conferir(boa, HOJE + dt.timedelta(days=30)) is None
    for ruim in (None, [], {}, {"eua": boa["eua"]}, {**boa, "brasil": {"pregao": "2026-12-24", "tickers": ["MU"]}}, {**boa, "eua": {"pregao": "x", "tickers": []}}):
        assert lista_fintai.conferir(ruim, HOJE) is None


def test_robo_nao_troca_a_lista_com_leitura_incompleta(tmp_path):
    avaliadas = [_a("MU"), _a("PETR4.SA")]
    assert not registro_estudo.gravar_lista(tmp_path, avaliadas, 10)
    assert not registro_estudo.gravar_lista(tmp_path, avaliadas[:1], 1)
    assert not (tmp_path / "lista.json").exists()
    assert registro_estudo.gravar_lista(tmp_path, avaliadas, 4)
    assert lista_fintai.conferir(json.loads((tmp_path / "lista.json").read_text(encoding="utf-8")), HOJE)["tickers"] == ["MU", "PETR4.SA"]


def test_reprovada_no_crescimento_fica_fora_mesmo_passando_nas_outras(monkeypatch):
    """27/12/2026, pedido do usuário: a 1ª etapa é obrigatória."""
    monkeypatch.setattr(tela.estudo, "crescimento", lambda p: (False, "lucro caiu"))
    monkeypatch.setattr(tela.estudo, "conservador", lambda p: (True, ""))
    monkeypatch.setattr(tela.estudo, "quantitativo", lambda p: (True, ""))
    monkeypatch.setattr(tela.estudo, "falta", lambda *a: "")
    passa = tela.estudo.avaliar({})["passa"]
    assert passa == 0
    assert "eua" not in lista_fintai.montar([_a("MU", passa)])
