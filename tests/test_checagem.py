"""Checagem barata de documento novo (utils/checagem.py, 16/12/2026): índice gratuito SEC/CVM para todos
os tickers novos; só quem divulgou resultado/guidance entra no processamento pago; atuais com prioridade
e sem mudança nenhuma."""
import datetime as dt
import json

import utils.biblioteca as bib
import utils.checagem as ch
import utils.fetch_guidance as fg
import utils.lotes as lotes

HOJE = dt.date(2026, 12, 16)
DESDE = HOJE - dt.timedelta(days=4)


def _sub(*envios):
    """submissions da SEC no formato real (listas paralelas)."""
    return {"filings": {"recent": {"form": [e[0] for e in envios], "filingDate": [e[1] for e in envios],
                                   "items": [e[2] for e in envios], "accessionNumber": [f"acc{i}" for i in range(len(envios))]}}}


def test_sec_conta_so_resultado_e_guidance_na_janela():
    sub = _sub(("8-K", "2026-12-15", "2.02,9.01"),      # resultado: conta
               ("8-K", "2026-12-14", "5.02"),           # troca de diretor: não conta
               ("8-K", "2026-12-13", "7.01"),           # comunicado (guidance): conta
               ("10-Q", "2026-12-12", ""),              # trimestral: conta
               ("4", "2026-12-15", ""),                 # formulário de insider: não conta
               ("6-K", "2026-12-01", ""))               # fora da janela: não conta
    assert [(d["form"], d["data"]) for d in ch.filtrar_sec(sub, DESDE)] == [
        ("8-K", "2026-12-15"), ("8-K", "2026-12-13"), ("10-Q", "2026-12-12")]
    assert ch.filtrar_sec({}, DESDE) == []


def test_cvm_conta_documento_de_resultado_na_janela():
    docs = [{"data": "2026-12-15", "categoria": "Comunicado ao Mercado", "link": "https://x/1"},
            {"data": "2026-11-30", "categoria": "Fato Relevante", "link": "https://x/2"},
            {"data": "data-ruim", "categoria": "x"}]
    assert ch.filtrar_cvm(docs, DESDE) == [
        {"fonte": "CVM", "form": "Comunicado ao Mercado", "data": "2026-12-15", "link": "https://x/1"}]


def test_quem_divulgou_separa_b3_e_eua_e_falha_nunca_vira_divulgou():
    vistos = []

    def sec(t, hoje, desde):
        vistos.append(("SEC", t))
        if t == "ERRO":
            raise TimeoutError("SEC fora")
        return [{"data": "2026-12-15"}] if t == "AVGO" else []

    def cvm(t, hoje, desde):
        vistos.append(("CVM", t))
        return [{"data": "2026-12-14"}] if t == "ABEV3" else []
    div, falhas = ch.quem_divulgou(["AVGO", "JPM", "ABEV3", "RENT3", "ERRO"], HOJE, janela=4,
                                   buscar_sec=sec, buscar_cvm=cvm)
    assert set(div) == {"AVGO", "ABEV3"}
    assert set(falhas) == {"ERRO"} and "TimeoutError" in falhas["ERRO"]
    assert ("CVM", "ABEV3") in vistos and ("SEC", "AVGO") in vistos and ("SEC", "ABEV3") not in vistos


def test_janela_do_ambiente(monkeypatch):
    assert ch.janela_dias() == 4
    monkeypatch.setenv("FINTAI_JANELA_DOC_DIAS", "7")
    assert ch.janela_dias() == 7
    monkeypatch.setenv("FINTAI_JANELA_DOC_DIAS", "x")
    assert ch.janela_dias() == 4


def test_ordem_pagos_atuais_todos_novos_so_quem_divulgou_mais_recente_primeiro():
    olhados = []

    def divulgacao(tks, hoje):
        olhados.extend(tks)
        return {"N2": [{"data": "2026-12-13"}], "N3": [{"data": "2026-12-16"}, {"data": "2026-12-12"}]}, {"N4": "erro"}
    ordem, hoje_novos = lotes.ordem_pagos(["N1", "BBAS3", "N2", "NVDA", "N3", "N4"], HOJE,
                                          novos={"N1", "N2", "N3", "N4"}, buscar_divulgacao=divulgacao)
    assert olhados == ["N1", "N2", "N3", "N4"]               # checagem só nos novos (todos eles)
    assert ordem == ["BBAS3", "NVDA", "N3", "N2"]            # atuais primeiro; N3 divulgou mais recente
    assert hoje_novos == {"N3", "N2"}
    ordem, _ = lotes.ordem_pagos(["N2", "N3"], HOJE, novos={"N2", "N3"}, tamanho=1, buscar_divulgacao=divulgacao)
    assert ordem == ["N3"]


def test_ordem_pagos_sem_novos_nao_faz_checagem():
    def nunca(*a):
        raise AssertionError("não devia checar")
    assert lotes.ordem_pagos(["NVDA", "AAPL"], HOJE, novos=set(), buscar_divulgacao=nunca) == (["NVDA", "AAPL"], set())


def test_planejar_novo_sem_documento_novo_nao_e_processado(tmp_path, monkeypatch):
    lista = tmp_path / "t.json"
    lista.write_text(json.dumps(["NVDA", "AVGO", "JPM"]), encoding="utf-8")
    cod = tmp_path / "c.json"
    cod.write_text(json.dumps({"sec": {"AVGO": {"cik": "1", "desde": "15/12/2026"},
                                       "JPM": {"cik": "2", "desde": "15/12/2026"}}}), encoding="utf-8")
    for nome, valor in (("ARQ_TICKERS", lista), ("ARQ_CODIGOS", cod), ("ARQ_AUTO", tmp_path / "a.json"),
                        ("ARQ_VISTOS", tmp_path / "v" / "v.json"), ("ARQ_INICIAL", tmp_path / "i.json"),
                        ("ARQ_LOG", tmp_path / "l.json"), ("ARQ_CONTABIL", tmp_path / "s.json"),
                        ("ARQ_CONTABIL_BR_CFG", tmp_path / "b.json")):
        monkeypatch.setattr(fg, nome, valor)
    processados = []
    monkeypatch.setattr(fg, "planejar_ticker", lambda t, *a, **k: processados.append(t) or {
        "ticker": t, "acao": "nada", "motivo": "", "novo": None, "anterior": None})
    monkeypatch.setattr(fg, "planejar_inicial", lambda *a, **k: None)
    monkeypatch.setattr(fg, "contabil_eua", lambda *a, **k: {"status": "incompleto", "motivo": "teste"})
    checados = []
    so_avgo = lambda tks, hoje: (checados.extend(tks), ({"AVGO": [{"data": "2026-12-15"}]}, {}))[1]  # noqa: E731
    fg.planejar(HOJE, teto=lotes.TetoPago(9), prazo=lotes.Prazo(0), buscar_divulgacao=so_avgo)
    assert checados == ["AVGO", "JPM"]                       # atual (NVDA) não passa pela checagem
    assert processados == ["NVDA", "AVGO"]                   # JPM sem documento novo: nem abre nada


def test_biblioteca_cli_usa_checagem_e_atuais_primeiro(tmp_path, monkeypatch):
    lista = tmp_path / "t.json"
    lista.write_text(json.dumps(["AVGO", "NVDA", "JPM"]), encoding="utf-8")
    capturado = {}
    monkeypatch.setattr(lotes, "novos_da_lista", lambda *a: {"AVGO", "JPM"})
    monkeypatch.setattr(ch, "quem_divulgou", lambda tks, hoje: ({"JPM": [{"data": "2026-12-15"}]}, {}))
    monkeypatch.setattr(bib, "atualizar_tickers", lambda tks, campo, *a, **k: capturado.update(
        tickers=tks, novos=k.get("novos")) or [])
    bib.main(["atualizar", "--tickers", str(lista)])
    assert capturado == {"tickers": ["NVDA", "JPM"], "novos": {"JPM"}}


def test_fontes_reais_da_sec_baixam_a_lista_uma_vez(monkeypatch):
    pedidos = []

    class Resp:
        def __init__(self, url):
            self.url = url

        def json(self):
            if self.url.endswith("company_tickers.json"):
                return {"0": {"ticker": "AVGO", "cik_str": 1730168, "title": "Broadcom"},
                        "1": {"ticker": "JPM", "cik_str": 19617, "title": "JPMorgan"}}
            if "CIK0001730168" in self.url:
                return _sub(("8-K", "2026-12-15", "2.02"))
            return _sub(("8-K", "2026-12-15", "5.02"))
    monkeypatch.setattr(fg, "cabecalho_sec", lambda: {"User-Agent": "teste"})
    monkeypatch.setattr(fg, "_get_sec", lambda url, cab: pedidos.append(url) or Resp(url))
    div, falhas = ch.quem_divulgou(["AVGO", "JPM"], HOJE, janela=4)
    assert set(div) == {"AVGO"} and not falhas
    assert sum(u.endswith("company_tickers.json") for u in pedidos) == 1   # cache da checagem
    assert fg._CACHE_EXECUCAO is None                                     # desligado na saída
