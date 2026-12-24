"""Lista ampliada de empresas (SEC/EUA e CVM/Brasil), pedido do usuário em 15/12/2026.

Trava: a única lista que os robôs acompanham é utils/guidance_tickers.json; utils/empresas_codigos.json
só guarda o CIK / código CVM de cada ticker e a data de inclusão. Nada das empresas que já estavam no
app muda, nenhum código se repete entre empresas diferentes e documento antigo de empresa nova não
vira PR/aviso retroativo."""
import datetime as dt
import json
from collections import Counter
from pathlib import Path

import utils.fetch_guidance as fg

UTILS = Path(__file__).resolve().parent.parent / "utils"
CODIGOS = json.loads((UTILS / "empresas_codigos.json").read_text(encoding="utf-8"))
TICKERS = json.loads((UTILS / "guidance_tickers.json").read_text(encoding="utf-8"))
NAO_VALIDADOS = json.loads((UTILS / "queue_nao_validado.json").read_text(encoding="utf-8"))
SEC, CVM = CODIGOS["sec"], CODIGOS["cvm"]

# os 19 que já estavam em guidance_tickers.json antes da lista, na mesma ordem
ATUAIS = ["BBAS3", "ADM", "HSIC", "ACM", "XP", "PETR4", "AAPL", "NVDA", "TGT", "PANW", "VALE3", "ITUB4",
          "WEGE3", "B3SA3", "MSFT", "META", "GOOGL", "AMZN", "TSLA"]
# da lista, já existiam no app (fila de não validados / banco / contábil): não entram no acompanhamento
JA_EXISTIAM = {"AMD", "INTC", "ARM", "ASML", "NVO", "SNDK",
               "MGLU3", "SUZB3", "BBDC4", "SANB11", "BPAC11", "PSSA3", "TAEE11", "CSMG3", "ALOS3", "LREN3"}
FORA = {"GOLL4", "CRFB3", "WBD", "JFRO", "INFA"}
# códigos CVM informados/corrigidos pelo usuário em 16/12/2026 (ALUP11 incluída com 021490)
CORRIGIDOS = {"TIMS3": "024929", "RENT3": "019739", "SUZB3": "013986", "PRIO3": "022187", "AXIA3": "002437",
              "EQTL3": "020010", "ENGI11": "015253", "CMIG4": "002453", "ALUP11": "021490"}


def test_contagem_da_lista():
    assert len(SEC) == 123                       # 123 SEC da lista
    assert len(CVM) == 52                        # 52 CVM da lista (ALUP11 incluída em 16/12/2026)
    novos_sec = [t for t, r in SEC.items() if "desde" in r]
    novos_cvm = [t for t, r in CVM.items() if "desde" in r]
    assert len(novos_sec) == 123 - 6 and len(novos_cvm) == 52 - 10   # MU entrou em 16/12/2026
    assert len(ATUAIS) + len(novos_sec) + len(novos_cvm) == 178
    assert len(TICKERS) >= 178 and len(set(TICKERS)) == len(TICKERS)      # a fila pública soma tickers no fim


def test_sem_ticker_cik_ou_codigo_cvm_duplicado():
    assert not [t for t, n in Counter(TICKERS).items() if n > 1]
    assert not set(SEC) & set(CVM)
    for grupo, campo in ((SEC, "cik"), (CVM, "codigo_cvm")):
        repetidos = {c: [t for t, r in grupo.items() if r[campo] == c]
                     for c, n in Counter(r[campo] for r in grupo.values()).items() if n > 1}
        assert not repetidos, f"{campo} repetido entre tickers diferentes: {repetidos}"


def test_formato_dos_codigos():
    assert all(len(r["cik"]) == 10 and r["cik"].isdigit() for r in SEC.values())
    assert all(len(r["codigo_cvm"]) == 6 and r["codigo_cvm"].isdigit() for r in CVM.values())
    assert all(r.get("desde") in (None, "15/12/2026") for t, r in [*SEC.items(), *CVM.items()] if t != "MU")
    assert SEC["MU"]["desde"] == "16/12/2026"   # pedido do usuário: MU no acompanhamento (lotes/evento)


def test_pendentes_ficam_fora():
    for t in FORA:
        assert t not in SEC and t not in CVM and t not in TICKERS, t


def test_codigos_cvm_corrigidos_pelo_usuario():
    """16/12/2026: 021490 é da Alupar (ALUP11), não da TIM; TIMS3 = 024929. Mais 7 correções."""
    for t, codigo in CORRIGIDOS.items():
        assert CVM[t]["codigo_cvm"] == codigo, t
    assert [t for t, r in CVM.items() if r["codigo_cvm"] == "021490"] == ["ALUP11"]
    assert "ALUP11" in TICKERS and CVM["ALUP11"]["desde"] == "15/12/2026"
    assert "SUZB3" not in TICKERS            # já existia (fila): só o código muda, não entra no acompanhamento


def test_uma_so_fonte_da_verdade():
    """Todo ticker com código está na lista acompanhada ou já existia na fila; quem entrou por esta
    lista (`desde`) está em guidance_tickers.json; quem já existia NÃO foi posto lá."""
    for t, r in [*SEC.items(), *CVM.items()]:
        if "desde" in r:
            assert t in TICKERS, t
        else:
            assert t in JA_EXISTIAM and t in NAO_VALIDADOS and t not in TICKERS, t
    assert {t for t, r in [*SEC.items(), *CVM.items()] if "desde" not in r} == JA_EXISTIAM


def test_empresas_atuais_intactas():
    assert TICKERS[:len(ATUAIS)] == ATUAIS
    assert not set(ATUAIS) & (set(SEC) | set(CVM))
    nvda = json.loads((UTILS / "contabil_sec.json").read_text(encoding="utf-8"))["NVDA"]
    ultimo = nvda["trimestres"][-1]            # o número muda a cada balanço; a fonte oficial da própria NVDA, não
    assert nvda["lpa_12m"] is not None and ultimo["fonte"]
    assert ultimo["url"] == "" or ultimo["url"].startswith("https://www.sec.gov/Archives/edgar/data/1045810/")


def test_datas_de_inclusao_so_para_quem_entrou_pela_lista():
    inc = fg.datas_de_inclusao(CODIGOS)
    assert len(inc) == 159 and set(inc.values()) == {dt.date(2026, 12, 15), dt.date(2026, 12, 16)}
    assert inc["MU"] == dt.date(2026, 12, 16)
    assert not set(inc) & (set(ATUAIS) | JA_EXISTIAM)


def _item(acao, data):
    return {"ticker": "AVGO", "acao": acao, "motivo": "travou", "travas": [{"nome": "x", "ok": False, "detalhe": "teste"}],
            "novo": {"data": data, "lpa": 1.0}, "anterior": None}


def test_documento_anterior_a_inclusao_nao_vira_pr_nem_projecao_inicial():
    desde = dt.date(2026, 12, 15)
    ini = {"ano": "2026", "novo": {"data": "20/01/2026", "lpa": 1.0}, "motivo": ""}
    item, ini2 = fg.segurar_retroativo(_item("pr", "10/09/2026"), ini, desde)
    assert item["acao"] == "nada" and item["novo"] is None and item["travas"] == []
    assert "inicialização" in item["motivo"]
    assert ini2["novo"] is None and "inicialização" in ini2["motivo"]
    assert fg.segurar_retroativo(_item("commit", "14/12/2026"), None, desde)[0]["acao"] == "nada"


def test_documento_da_inclusao_em_diante_segue_o_fluxo_normal():
    desde = dt.date(2026, 12, 15)
    for data in ("15/12/2026", "05/02/2027"):
        item, ini = fg.segurar_retroativo(_item("pr", data), {"ano": "2027", "novo": {"data": data}}, desde)
        assert item["acao"] == "pr" and item["novo"] and item["travas"]
        assert ini["novo"] == {"data": data}
    nada = {"ticker": "AVGO", "acao": "nada", "motivo": "sem guidance", "novo": None, "anterior": None}
    assert fg.segurar_retroativo(nada, None, desde) == (nada, None)


def test_planejar_segura_so_o_ticker_novo(tmp_path, monkeypatch):
    """Integração: no mesmo plano, ticker atual com documento antigo continua indo pro PR; ticker que
    entrou pela lista com documento antigo vira "nada" (só visto)."""
    lista = tmp_path / "t.json"
    lista.write_text(json.dumps(["NVDA", "AVGO"]), encoding="utf-8")
    cod = tmp_path / "c.json"
    cod.write_text(json.dumps({"sec": {"AVGO": {"cik": "0001730168", "desde": "15/12/2026"}}}), encoding="utf-8")
    for nome, valor in (("ARQ_TICKERS", lista), ("ARQ_CODIGOS", cod), ("ARQ_AUTO", tmp_path / "a.json"),
                        ("ARQ_VISTOS", tmp_path / "v" / "v.json"), ("ARQ_INICIAL", tmp_path / "i.json"),
                        ("ARQ_LOG", tmp_path / "l.json"), ("ARQ_CONTABIL", tmp_path / "s.json"),
                        ("ARQ_CONTABIL_BR_CFG", tmp_path / "b.json")):
        monkeypatch.setattr(fg, nome, valor)
    monkeypatch.setattr(fg, "planejar_ticker", lambda t, *a, **k: _item("pr", "10/09/2026") | {"ticker": t})
    monkeypatch.setattr(fg, "planejar_inicial", lambda *a, **k: None)
    monkeypatch.setattr(fg, "contabil_eua", lambda *a, **k: {"status": "incompleto", "motivo": "teste"})
    divulgou = lambda tks, hoje: ({t: [{"data": "2026-12-16"}] for t in tks}, {})  # noqa: E731 (checagem falsa)
    plano = {i["ticker"]: i for i in fg.planejar(dt.date(2026, 12, 16), buscar_divulgacao=divulgou)}
    assert plano["NVDA"]["acao"] == "pr"
    assert plano["AVGO"]["acao"] == "nada" and "inicialização" in plano["AVGO"]["motivo"]


def test_mu_entra_no_acompanhamento_como_novo():
    """16/12/2026: MU sai da fila de não validados e entra no acompanhamento pelas regras de lote
    (robôs pagos só quando divulgar documento; gratuitos no rodízio de novos)."""
    assert "MU" in TICKERS and TICKERS[177] == "MU"
    assert "MU" not in NAO_VALIDADOS
    assert SEC["MU"]["cik"] == "0000723125"


def test_codigos_que_mudaram_e_busca_sem_o_ticker_no_cadastro(monkeypatch):
    """24/12/2026: EMBR3 virou EMBJ3 e MRFG3 virou MBRF3 (os antigos não negociam mais). A MBRF3 não está no FCA."""
    import utils.fetch_guidance as fg
    assert {"EMBJ3", "MBRF3"} <= set(TICKERS) & set(CVM) and not {"EMBR3", "MRFG3"} & (set(TICKERS) | set(CVM))
    monkeypatch.setattr(fg, "_csv_do_zip", lambda *a: [{"codigo_negociacao": "ADR", "cnpj_companhia": "1", "nome_empresarial": "X"}])
    assert fg.cnpj_do_ticker("MBRF3", dt.date(2026, 12, 24)) == ("03853896000140", "MARFRIG")
    assert fg.cnpj_do_ticker("ZZZZ3", dt.date(2026, 12, 24)) is None


def test_mais_quatro_codigos_que_nao_negociam_mais():
    """24/12/2026: conferidos no FCA de 2026 da CVM (AZUL3, AXIA3, CPLE3) e no cadastro de empresas estrangeiras (JBS N.V., BDR JBSS32)."""
    assert {"AZUL3", "AXIA3", "CPLE3", "JBSS32"} <= set(TICKERS) & set(CVM)
    assert not {"AZUL4", "ELET3", "CPLE6", "JBSS3"} & (set(TICKERS) | set(CVM)) and "AXIA3" not in NAO_VALIDADOS
