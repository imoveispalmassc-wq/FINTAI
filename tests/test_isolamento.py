"""Isolamento da rodada do guidance (22/12/2026): fonte travada é cortada, registrada, e a rodada continua."""
import datetime as dt
import json
import pathlib
import time

import pytest
import requests
import yaml

import utils.fetch_guidance as fg
from utils import data_oficial_resultado as dor
from utils import isolamento as iso
from utils import lotes
from utils import proximo_resultado as pr

RAIZ = pathlib.Path(__file__).resolve().parents[1]
HOJE = dt.date(2026, 12, 20)
CAB = {"User-Agent": "x"}


@pytest.fixture
def falhas(tmp_path, monkeypatch):
    arq = tmp_path / "falhas.jsonl"
    monkeypatch.setenv("FINTAI_FALHAS", str(arq))
    monkeypatch.setattr(iso, "_avisadas", set())
    return lambda: [json.loads(x) for x in arq.read_text(encoding="utf-8").splitlines()] if arq.exists() else []


def travar(*a, **k):
    """Fonte presa, dentro do mesmo `except Exception` que os robôs usam por documento."""
    for _ in range(100):
        try:
            time.sleep(30)
        except Exception:  # noqa: BLE001
            continue


# ------------------------------------------------------------ peças
def test_rodar_corta_mesmo_dentro_de_except_exception_e_limpa_o_alarme():
    t0 = time.monotonic()
    with pytest.raises(iso.EtapaTravada):
        iso.rodar(0.2, travar)
    assert time.monotonic() - t0 < 3
    assert iso.signal.getitimer(iso.signal.ITIMER_REAL)[0] == 0
    assert iso.rodar(5, lambda: 7) == 7
    with pytest.raises(KeyError):                     # erro comum passa igual
        iso.rodar(5, lambda: {}["x"])
    with pytest.raises(iso.EtapaTravada):             # sem tempo restante: nem começa
        iso.rodar(0, lambda: pytest.fail("não devia rodar"))


def test_disjuntor_host_sem_resposta_sai_da_execucao_e_os_outros_seguem(monkeypatch, falhas):
    pedidos = []

    class Ok:
        status_code = 200

        def raise_for_status(self):
            pass

    def get(url, **kw):
        pedidos.append(url)
        assert kw["timeout"] == (10, 60)
        if "rad.cvm" in url:
            raise requests.ConnectTimeout("sem conexão")
        return Ok()
    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr(fg.time, "sleep", lambda s: None)
    with fg.cache_da_execucao():
        for i in range(6):                            # 6 documentos x 3 tentativas eram 18 esperas
            with pytest.raises((requests.ConnectTimeout, iso.FonteForaDoAr)):
                fg.texto_do_pdf(f"https://www.rad.cvm.gov.br/{i}")
        assert len(pedidos) == 3
        fg._get("https://dados.cvm.gov.br/x")         # outro host não é afetado
    assert [f["fonte"] for f in falhas()] == ["www.rad.cvm.gov.br"]
    with pytest.raises(requests.ConnectTimeout):      # fora da execução do robô não há disjuntor
        fg._get("https://www.rad.cvm.gov.br/x")


def test_disjuntor_so_conta_falhas_seguidas(falhas):
    d = iso.Disjuntor(3)
    for _ in range(4):
        d.falhou("a", "x")
        d.falhou("a", "x")
        d.ok("a")
    d.checar("a")
    assert falhas() == []


# ------------------------------------------------------------ SEC recusando por excesso de pedidos (28/12/2026)
class Relogio:
    def __init__(self, monkeypatch):
        self.t = 1000.0
        for modulo in (fg.time, iso.time):
            monkeypatch.setattr(modulo, "monotonic", lambda: self.t)
            monkeypatch.setattr(modulo, "sleep", lambda s: setattr(self, "t", self.t + s))


def _resposta(status, **cabecalho):
    r = requests.Response()
    r.status_code, r._content = status, b"{}"
    r.headers.update(cabecalho)
    return r


def test_robo_nao_passa_do_ritmo_da_sec(monkeypatch):
    relogio, quando = Relogio(monkeypatch), []
    monkeypatch.setattr(requests, "get", lambda url, **kw: quando.append(relogio.t) or _resposta(200))
    with fg.cache_da_execucao():
        for i in range(40):
            fg._get_sec(f"https://www.sec.gov/{i}", CAB)
    assert max(sum(t <= x < t + 1 for x in quando) for t in quando) < 10       # limite da SEC: 10 por segundo
    quando.clear()
    antes = relogio.t
    fg._get_sec("https://www.sec.gov/x", CAB)        # fora do robô (tela) não espera
    fg._get_sec("https://www.sec.gov/x", CAB)
    assert relogio.t == antes


@pytest.mark.parametrize("cabecalho, pausa", [({}, 600), ({"Retry-After": "120"}, 120), ({"Retry-After": "Mon, 28 Dec 2026"}, 600)])
def test_sec_recusou_o_robo_para_de_pedir_e_volta_depois_da_pausa(monkeypatch, falhas, cabecalho, pausa):
    relogio, pedidos, status = Relogio(monkeypatch), [], [429]
    monkeypatch.setattr(requests, "get", lambda url, **kw: pedidos.append(url) or _resposta(status[0], **cabecalho))
    with fg.cache_da_execucao():
        with pytest.raises(requests.HTTPError):
            fg._get_sec("https://www.sec.gov/a", CAB)
        for _ in range(50):
            with pytest.raises(iso.FonteForaDoAr):
                fg._get_sec("https://www.sec.gov/a", CAB)
        assert len(pedidos) == 1
        status[0] = 200
        fg._get_sec("https://data.sec.gov/a", CAB)      # outro endereço não é afetado
        relogio.t += pausa
        fg._get_sec("https://www.sec.gov/a", CAB)       # voltou
    assert len(pedidos) == 3
    assert [f["fonte"] for f in falhas()] == ["www.sec.gov"]


DOCS_SEC = [{"form": "8-K", "data": "2026-11-05", "acc": "2", "cik": "1"}, {"form": "8-K", "data": "2026-08-05", "acc": "1", "cik": "1"}]
TEXTO_EPS = "We expect fiscal 2026 adjusted EPS of approximately $5.50 to $5.80. Adjusted EPS of $5.50 to $5.80 for fiscal 2026."


def _so_o_antigo_abre(doc, cab):
    if doc["acc"] == "2":
        raise iso.FonteForaDoAr("www.sec.gov em pausa")
    return "https://www.sec.gov/antigo.htm", TEXTO_EPS


def test_comunicado_mais_novo_nao_abriu_o_antigo_nao_publica_sozinho(falhas):
    base = {"cabecalho": lambda: CAB, "buscar_cik": lambda t, c: ("1", "Empresa"), "ler_claude": lambda *a: None}
    i = fg.planejar_ticker_eua("AAA", dt.date(2026, 12, 28), None, buscar_docs=lambda c, h: DOCS_SEC, ler_anexo=_so_o_antigo_abre,
                               buscar_mercado=lambda t: {"preco": 100.0, "pl": 18.2}, **base)
    assert i["acao"] == "pr" and "05/11/2026" in i["motivo"]
    i = fg.planejar_ticker_eua("AAA", dt.date(2026, 12, 28), None, buscar_docs=lambda c, h: DOCS_SEC[:1], ler_anexo=_so_o_antigo_abre, **base)
    assert i["acao"] == "nada" and "não abriram" in i["motivo"] and "sem guidance" not in i["motivo"]


def test_projecao_inicial_com_documento_anterior_fechado_espera(tmp_path, monkeypatch):
    def buscar(docs):
        return fg.buscar_inicial_eua("AAA", "2026", cabecalho=lambda: CAB, buscar_cik=lambda t, c: ("1", "Empresa"),
                                     buscar_docs=lambda *a: docs, ler=_so_o_antigo_abre)
    assert buscar(DOCS_SEC[1:])[0]["lpa_min"] == 5.5
    novo, motivo = buscar(DOCS_SEC)                     # um documento de antes não abriu: este pode ser a revisão
    assert novo is None and "documento anterior não abriu" in motivo
    novo, motivo = buscar(DOCS_SEC[:1])
    assert novo is None and "não abriram" in motivo
    monkeypatch.setattr(fg, "ARQ_INICIAL", tmp_path / "inicial.json")
    falhou = {"ticker": "AAA", "inicial": {"ano": "2026", "novo": None, "motivo": "HTTPError: 429"}}
    assert fg.aplicar_iniciais([falhou]) == 0 and not fg.ARQ_INICIAL.exists()      # não leu: não grava "não encontrada"
    falhou["inicial"]["motivo"] = "sem projeção inicial encontrada"
    assert fg.aplicar_iniciais([falhou]) == 1


def test_outlook_mais_novo_nao_abriu_nao_volta_para_o_trimestre_anterior(tmp_path, monkeypatch, falhas):
    arq = tmp_path / "tri.json"
    monkeypatch.setattr(fg, "ARQ_OUTLOOK_TRI", arq)
    monkeypatch.setattr(fg, "extrair_outlook_trimestral_eua", lambda texto: {"periodo": "3T FY2026", "moeda": "USD"})
    monkeypatch.setattr(pr, "registrar_estimativa", lambda *a, **k: None)

    def rodar(gravado):
        arq.write_text(json.dumps(gravado), encoding="utf-8")
        return fg.atualizar_outlook_trimestral_eua(["AAA"], cabecalho=lambda: CAB, buscar_cik=lambda t, c: ("1", "Empresa"),
                                                   buscar_docs=lambda *a: DOCS_SEC, ler_anexo=_so_o_antigo_abre)
    atual = {"AAA": {"periodo": "4T FY2026", "data": "05/11/2026"}}
    assert rodar(atual) == atual
    assert rodar({})["AAA"]["periodo"] == "3T FY2026"      # nada gravado: o que abriu serve


# ------------------------------------------------------------ guidance: o caso de 19 e 20/12
@pytest.fixture
def robo(tmp_path, monkeypatch):
    for nome in ("ARQ_AUTO", "ARQ_INICIAL", "ARQ_LOG", "ARQ_CONTABIL", "ARQ_CODIGOS"):
        monkeypatch.setattr(fg, nome, tmp_path / f"{nome}.json")
    monkeypatch.setattr(fg, "ARQ_VISTOS", tmp_path / "cache" / "vistos.json")
    monkeypatch.setattr(fg, "ARQ_TICKERS", tmp_path / "tickers.json")
    monkeypatch.setattr(fg, "ARQ_CONTABIL_BR_CFG", tmp_path / "cfg.json")
    fg.ARQ_TICKERS.write_text('["BBAS3", "ADM", "VALE3"]', encoding="utf-8")
    monkeypatch.setattr(fg, "planejar_inicial", lambda *a: None)
    monkeypatch.setattr(fg, "contabil_eua", lambda *a, **k: {"status": "ok", "lpa_12m": 1.0})
    monkeypatch.setattr(fg, "LIMITE_GUIDANCE_S", 0.2)
    return tmp_path


def _bbas3_travada(t, hoje, anterior, vistos, **k):
    if t == "BBAS3":
        vistos.add("doc-que-nao-terminou")
        travar()
    return {"ticker": t, "acao": "nada", "motivo": "ok", "novo": None, "anterior": None}


def test_ticker_travado_vai_ao_relatorio_e_os_demais_sao_processados(robo, monkeypatch, falhas):
    monkeypatch.setattr(fg, "planejar_ticker", _bbas3_travada)
    saida = robo / "plano.json"
    assert fg.main(["planejar", "--saida", str(saida)]) == 0
    plano = {i["ticker"]: i for i in json.loads(saida.read_text(encoding="utf-8"))}
    assert plano["BBAS3"]["acao"] == "erro" and plano["ADM"]["acao"] == plano["VALE3"]["acao"] == "nada"
    assert plano["ADM"]["contabil"]["lpa_12m"] == 1.0
    assert [(f["ticker"], f["etapa"], f["fonte"]) for f in falhas()] == [("BBAS3", "guidance", "CVM")]
    vistos = json.loads(fg.ARQ_VISTOS.read_text(encoding="utf-8"))
    assert "BBAS3" not in vistos and "ADM" in vistos          # documento não lido continua "não visto"


def test_plano_parcial_fica_gravado_se_o_passo_morrer(robo, monkeypatch, falhas):
    def planejar_ticker(t, *a, **k):
        if t == "VALE3":
            raise KeyboardInterrupt                            # o GitHub interrompe o passo
        return _bbas3_travada("ADM", *a, **k)
    monkeypatch.setattr(fg, "planejar_ticker", planejar_ticker)
    with pytest.raises(KeyboardInterrupt):
        fg.main(["planejar", "--saida", str(robo / "plano.json")])
    assert len(json.loads((robo / "plano.json").read_text(encoding="utf-8"))) == 2


def test_prazo_total_vale_tambem_para_os_atuais_e_registra_quem_ficou_de_fora(robo, monkeypatch, falhas):
    relogio = [0.0]

    def planejar_ticker(t, *a, **k):
        relogio[0] += 9999
        return {"ticker": t, "acao": "nada", "motivo": "ok", "novo": None, "anterior": None}
    monkeypatch.setattr(fg, "planejar_ticker", planejar_ticker)
    duro = lotes.Prazo(20, relogio=lambda: relogio[0])
    plano = fg.planejar(HOJE, prazo_duro=duro)
    assert [i["ticker"] for i in plano] == ["BBAS3"]
    assert {f["ticker"] for f in falhas() if "não processado" in f["texto"]} == {"ADM", "VALE3"}


def test_outlook_com_um_ticker_travado_segue_para_os_outros(tmp_path, monkeypatch, falhas):
    monkeypatch.setattr(fg, "ARQ_OUTLOOK_TRI", tmp_path / "o.json")
    monkeypatch.setattr(fg, "LIMITE_OUTLOOK_S", 0.2)
    vistos = []
    fg.atualizar_outlook_trimestral_eua(
        ["MU", "INTC"], cabecalho=lambda: CAB, buscar_cik=lambda t, c: (t, t),
        buscar_docs=lambda cik, c: travar() if cik == "MU" else vistos.append(cik) or [])
    assert vistos == ["INTC"] and [f["ticker"] for f in falhas()] == ["MU"]


def test_checagem_barata_corta_ticker_travado_e_tem_teto_total(monkeypatch, falhas):
    from utils import checagem
    monkeypatch.setattr(checagem, "LIMITE_CHECAGEM_S", 0.2)
    sec = lambda t, h, d: travar() if t == "AAA" else [{"data": "2026-12-20"}]      # noqa: E731
    achou, erros = checagem.quem_divulgou(["AAA", "BBB"], HOJE, buscar_sec=sec, buscar_cvm=sec)
    assert list(achou) == ["BBB"] and list(erros) == ["AAA"] and falhas()[0]["etapa"] == "checagem"
    monkeypatch.setattr(checagem, "PRAZO_CHECAGEM_MIN", 1e-9)
    assert checagem.quem_divulgou(["BBB"], HOJE, buscar_sec=sec, buscar_cvm=sec)[0] == {}


# ------------------------------------------------------------ datas do próximo resultado
@pytest.fixture
def datas(tmp_path, monkeypatch):
    prox, outl = tmp_path / "prox.json", tmp_path / "out.json"
    outl.write_text(json.dumps({t: {"periodo": "2T FY2027", "lpa_base": "GAAP", "data": "17/12/2026"}
                                for t in ("INTC", "INTU", "MU")}), encoding="utf-8")
    for t in ("INTC", "INTU", "MU"):
        assert pr.gravar_estimativa(t, "2T FY2027", "24/03/2027", "Yahoo, coletado em 20/12/2026", hoje=HOJE, arq=prox)
    monkeypatch.setattr(dor, "LIMITE_RI_S", 0.2)
    monkeypatch.setattr(dor, "LIMITE_SEC_S", 0.2)
    anuncio = "The company will announce results of its second quarter of fiscal 2027 on March 25, 2027."

    def rodar(**k):
        base = dict(cabecalho=lambda: CAB, buscar_cik=lambda t, c: (t, t), arq_prox=prox, arq_outlook=outl, hoje=HOJE,
                    buscar_docs=lambda cik, c: [{"form": "8-K", "data": "2026-12-18", "acc": "1", "cik": cik}],
                    ler_anexo=lambda d, c: (f"https://www.sec.gov/{d['cik']}.htm", anuncio),
                    dominios={"MU": "investors.micron.com", "INTU": "investors.intuit.com", "INTC": "intc.com"},
                    comunicados=lambda t, dom: [(f"https://{dom}/news/1", anuncio)])
        return dor.atualizar(**{**base, **k})
    return prox, rodar


def test_ri_travado_nao_impede_a_sec_nem_os_outros_tickers(datas, falhas):
    prox, rodar = datas
    g = rodar(comunicados=lambda t, dom: travar() if t == "INTC" else [])
    assert [x["ticker"] for x in g] == ["INTC", "INTU", "MU"]
    assert all(pr.ler(t, "2T FY2027", prox)["oficial"] for t in ("INTC", "INTU", "MU"))
    f = [x for x in falhas() if x["tipo"] == "falha"]
    assert [(x["ticker"], x["fonte"]) for x in f] == [("INTC", "RI intc.com")]


def test_sec_travada_num_ticker_mantem_a_estimada_e_os_outros_gravam(datas, falhas):
    prox, rodar = datas
    antes = pr.ler("INTC", "2T FY2027", prox)
    g = rodar(buscar_docs=lambda cik, c: travar() if cik == "INTC" else
              [{"form": "8-K", "data": "2026-12-18", "acc": "1", "cik": cik}])
    assert [x["ticker"] for x in g] == ["INTU", "MU"]
    # SEC que não respondeu não é "SEC sem nada": nem oficial, nem pendência
    assert pr.ler("INTC", "2T FY2027", prox) == antes
    assert ("INTC", "SEC") in [(x["ticker"], x["fonte"]) for x in falhas() if x["tipo"] == "falha"]


def test_leitura_do_ri_fica_provada_no_relatorio_mesmo_sem_novidade(datas, falhas):
    _, rodar = datas
    assert rodar(comunicados=lambda t, dom: [(f"https://{dom}/news/1", "nada")] * 2, ler_anexo=lambda d, c: ("x", "nada")) == []
    lidas = {(x["ticker"], x["fonte"]): x["texto"] for x in falhas() if x["tipo"] == "leitura"}
    assert lidas[("MU", "RI investors.micron.com")].startswith("2 comunicado(s) lido(s)")
    assert lidas[("INTC", "SEC")].startswith("1 de 1 documento(s)")


def test_ri_bloqueado_aparece_como_falha_e_nao_como_sem_anuncio(falhas):
    def get(url):
        r = requests.Response()
        r.status_code = 403
        raise requests.HTTPError(response=r)
    assert dor.comunicados_ri("INTC", "intc.com", get=get) == []
    assert "HTTP 403" in falhas()[0]["texto"] and falhas()[0]["fonte"] == "RI intc.com"


def test_biblioteca_nunca_fica_pela_metade(tmp_path, monkeypatch):
    arq = tmp_path / "p.json"
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", "Yahoo", hoje=HOJE, arq=arq)
    antes = arq.read_text(encoding="utf-8")

    def morre(*a):
        raise KeyboardInterrupt
    monkeypatch.setattr(iso.os, "replace", morre)
    with pytest.raises(KeyboardInterrupt):
        pr.gravar_estimativa("INTC", "4T FY2026", "28/01/2027", "Yahoo", hoje=HOJE, arq=arq)
    assert arq.read_text(encoding="utf-8") == antes


# ------------------------------------------------------------ relatório e workflow
def test_relatorio_junta_falhas_repetidas_e_ignora_linha_cortada(tmp_path, falhas, capsys):
    iso.falha("BBAS3", "guidance", "CVM", "sem conexão")
    iso.falha("BBAS3", "guidance", "CVM", "sem | conexão")
    arq = tmp_path / "falhas.jsonl"
    arq.write_text(arq.read_text(encoding="utf-8") + '{"tipo": "fal', encoding="utf-8")
    saida = tmp_path / "resumo.md"
    assert iso.main(["--saida", str(saida), "--passo", "Guidance=success", "--passo", "PR=skipped"]) == 0
    txt = saida.read_text(encoding="utf-8")
    assert "| BBAS3 | guidance | CVM | sem / conexão (2 vezes) |" in txt and "| Guidance | success |" in txt
    assert iso.main(["--saida", str(saida), "--passo", "Guidance=failure"]) == 1
    assert "Nenhuma." in iso.relatorio(tmp_path / "nao_existe")


def _job():
    y = yaml.safe_load((RAIZ / ".github/workflows/update-guidance.yml").read_text(encoding="utf-8"))
    return y["jobs"]["guidance"]


def test_workflow_soma_dos_limites_dos_passos_cabe_no_job():
    job = _job()
    com_run = [p for p in job["steps"] if p.get("run")]
    assert all(p.get("timeout-minutes") for p in com_run), "passo sem limite próprio"
    assert sum(p.get("timeout-minutes", 0) for p in job["steps"]) < job["timeout-minutes"]


def test_workflow_datas_rodam_sempre_e_guidance_travado_nao_derruba_a_rodada():
    passos = {p.get("id"): p for p in _job()["steps"]}
    ordem = [p.get("id") for p in _job()["steps"]]
    assert ordem.index("outlook") < ordem.index("datas") < ordem.index("pr_datas") < ordem.index("guidance")
    for i in ("datas", "pr_datas"):
        assert passos[i]["if"] == "${{ !cancelled() && !inputs.so_lucro_eua }}"
    for i in ("outlook", "datas", "pr_datas", "guidance"):
        assert passos[i]["continue-on-error"] is True
    ultimo = _job()["steps"][-1]
    assert ultimo["name"] == "Relatório da rodada" and ultimo["if"] == "${{ always() }}"
    assert fg.PRAZO_GUIDANCE_DURO_MIN < passos["guidance"]["timeout-minutes"]
    assert fg.PRAZO_OUTLOOK_DURO_MIN < passos["outlook"]["timeout-minutes"]
    assert fg.PRAZO_DATAS_MIN < passos["datas"]["timeout-minutes"]
