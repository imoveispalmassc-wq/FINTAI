"""RI como fonte para ENCONTRAR a data + confronto com a SEC (19/12/2026): data só de RI nunca vira oficial."""
import datetime as dt
import json
import pathlib

import pytest

from utils import data_oficial_resultado as dor
from utils import proximo_resultado as pr

HOJE = dt.date(2027, 1, 16)
FONTE = "Yahoo Finance (calendário de resultados), coletado em 19/12/2026"
LINK_8K = "https://www.sec.gov/Archives/edgar/data/723125/000072312527000005/a8k-date-ex991.htm"
LINK_RI = "https://investors.micron.com/news/press-release/2027/Micron-to-Report-Fiscal-Second-Quarter-Results/default.aspx"
DOM = {"MU": "investors.micron.com"}


def _texto(data):
    return (f"Micron Technology, Inc. (Nasdaq: MU) will announce results of its second quarter of fiscal 2027 on "
            f"Tuesday, {data}, after market close.")


DOC = {"form": "8-K", "data": "2027-01-15", "acc": "0000723125-27-000005", "cik": "0000723125"}


@pytest.fixture
def arqs(tmp_path):
    prox, outl = tmp_path / "prox.json", tmp_path / "outlook.json"
    outl.write_text(json.dumps({"MU": {"periodo": "2T FY2027", "lpa_base": "GAAP", "data": "17/12/2026"}}), encoding="utf-8")
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=dt.date(2026, 12, 19), arq=prox)
    return prox, outl


def _rodar(arqs, sec=None, ri=None, dominios=DOM, ri_link=LINK_RI):
    """sec/ri: texto do anúncio (None = sem nada)."""
    prox, outl = arqs
    return dor.atualizar(
        cabecalho=lambda: {"User-Agent": "x"}, buscar_cik=lambda t, c: ("0000723125", "MICRON TECHNOLOGY INC"),
        buscar_docs=lambda cik, c: [DOC] if sec is not None else [],
        ler_anexo=lambda d, c: (LINK_8K, sec),
        comunicados=lambda t, dom: [(ri_link, ri)] if ri is not None else [],
        arq_prox=prox, arq_outlook=outl, hoje=HOJE, dominios=dominios)


def test_ri_acha_e_sec_confirma_grava_oficial_com_as_duas_fontes(arqs):
    g = _rodar(arqs, sec=_texto("March 25, 2027"), ri=_texto("March 25, 2027"))
    assert [(x["tipo"], x["data"]) for x in g] == [("oficial", "25/03/2027")]
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] is True and e["data"] == "25/03/2027" and e["link"] == LINK_8K
    assert "0000723125-27-000005" in e["fonte"] and LINK_RI in e["fonte"] and "(SEC)" in e["fonte"]
    assert "ri_pendente" not in e and "Divergência" not in dor.relatorio(g)


def test_sec_com_data_diferente_vale_a_sec_e_divergencia_vai_ao_relatorio(arqs):
    g = _rodar(arqs, sec=_texto("March 25, 2027"), ri=_texto("March 26, 2027"))
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] and e["data"] == "25/03/2027" and e["link"] == LINK_8K
    rel = dor.relatorio(g)
    assert "Divergência SEC x RI" in rel and "SEC 25/03/2027; RI 26/03/2027" in rel and LINK_RI in rel


def test_ri_acha_e_sec_nao_tem_nada_fica_estimada_com_pendencia_registrada_uma_vez(arqs):
    g = _rodar(arqs, sec="Micron today announced results.", ri=_texto("March 25, 2027"))
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] is False and e["data"] == "24/03/2027"           # a tela continua com a estimada
    assert e["ri_pendente"]["data"] == "25/03/2027" and e["ri_pendente"]["link"] == LINK_RI
    assert pr.para_tela("MU", "2T FY2027", arqs[0]) == {"data": "24/03/2027", "oficial": False}
    assert [x["tipo"] for x in g] == ["pendente"]
    assert "aguardando confirmação na SEC" in dor.relatorio(g) and "25/03/2027" in dor.relatorio(g)
    # rodada seguinte, mesma pendência: nada de novo no relatório
    assert _rodar(arqs, sec="Micron today announced results.", ri=_texto("March 25, 2027")) == []
    # a empresa muda a data no RI: registra de novo
    assert [x["tipo"] for x in _rodar(arqs, sec="x", ri=_texto("March 26, 2027"))] == ["pendente"]
    # depois a SEC confirma: vira oficial e a pendência some
    g = _rodar(arqs, sec=_texto("March 26, 2027"), ri=_texto("March 26, 2027"))
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] and e["data"] == "26/03/2027" and "ri_pendente" not in e and g[0]["tipo"] == "oficial"


def test_data_so_do_ri_nunca_vira_oficial(arqs):
    _rodar(arqs, sec=None, ri=_texto("March 25, 2027"))      # SEC sem nenhum documento
    assert pr.ler("MU", "2T FY2027", arqs[0])["oficial"] is False


@pytest.mark.parametrize("link", [
    "https://investors-micron.com.evil.com/news/press-release/x", "https://investors.micron.com.evil.com/x",
    "https://evilinvestors.micron.com/x", "http://investors.micron.com/x", "https://investors.intuit.com/x",
    "https://finance.yahoo.com/news/micron", "https://www.reddit.com/r/MU", "https://seekingalpha.com/x", "",
])
def test_dominio_parecido_outro_ticker_yahoo_agregador_sao_recusados_nem_como_candidata(arqs, link):
    assert dor.link_ri_valido(link, "MU", DOM) is False
    assert _rodar(arqs, sec="x", ri=_texto("March 25, 2027"), ri_link=link) == []
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] is False and "ri_pendente" not in e


def test_dominio_exato_e_subdominio_valem():
    assert dor.link_ri_valido("https://investors.micron.com/x", "MU", DOM)
    assert dor.link_ri_valido("https://www.investors.micron.com/x", "MU", DOM)
    assert not dor.link_ri_valido("https://investors.micron.com/x", "INTU", DOM)      # RI de outro ticker


def test_ticker_sem_ri_registrado_segue_so_sec(arqs):
    chamadas = []
    prox, outl = arqs
    g = dor.atualizar(
        cabecalho=lambda: {"User-Agent": "x"}, buscar_cik=lambda t, c: ("0000723125", "MICRON TECHNOLOGY INC"),
        buscar_docs=lambda cik, c: [DOC], ler_anexo=lambda d, c: (LINK_8K, _texto("March 25, 2027")),
        comunicados=lambda t, dom: chamadas.append(t) or [(LINK_RI, _texto("March 26, 2027"))],
        arq_prox=prox, arq_outlook=outl, hoje=HOJE, dominios={})
    assert chamadas == [] and g[0]["data"] == "25/03/2027" and "RI" not in g[0]["fonte"]


def test_sec_direta_sem_ri_grava_oficial_normalmente(arqs):
    g = _rodar(arqs, sec=_texto("March 25, 2027"), ri=None)
    assert g[0]["tipo"] == "oficial" and pr.ler("MU", "2T FY2027", arqs[0])["oficial"]


def test_oficial_ja_gravado_nunca_e_sobrescrito_pelo_ri(arqs):
    assert pr.gravar_oficial("MU", "2T FY2027", "25/03/2027", "8-K SEC", hoje=HOJE, arq=arqs[0], link=LINK_8K)
    assert _rodar(arqs, sec=_texto("March 26, 2027"), ri=_texto("March 26, 2027")) == []
    assert pr.ler("MU", "2T FY2027", arqs[0])["data"] == "25/03/2027"
    assert pr.marcar_ri_pendente("MU", "2T FY2027", "26/03/2027", LINK_RI, hoje=HOJE, arq=arqs[0]) is False


def test_ri_que_falha_nao_derruba_e_a_sec_continua(arqs):
    prox, outl = arqs
    def _quebra(t, dom):
        raise OSError("rede")
    g = dor.atualizar(cabecalho=lambda: {"User-Agent": "x"}, buscar_cik=lambda t, c: ("0000723125", "MICRON"),
                      buscar_docs=lambda cik, c: [DOC], ler_anexo=lambda d, c: (LINK_8K, _texto("March 25, 2027")),
                      comunicados=_quebra, arq_prox=prox, arq_outlook=outl, hoje=HOJE, dominios=DOM)
    assert g[0]["data"] == "25/03/2027"


def test_comunicados_ri_nunca_sai_do_dominio_registrado():
    class R:
        def __init__(self, url, text): self.url, self.text = url, text
    pagina = ('<a href="/news/press-release/2027/a/">a</a><a href="https://evil.com/news/press-release/b">b</a>'
              '<a href="https://investors.micron.com.evil.com/news/press-release/c">c</a>')
    visitados = []
    def get(url):
        visitados.append(url)
        if url.endswith("/news-events/press-releases"):
            return R(url, pagina)
        if "evil" in url:
            raise AssertionError("saiu do domínio")
        return R(url, "<p>Micron will announce results on March 25, 2027</p>")
    r = dor.comunicados_ri("MU", "investors.micron.com", get=get)
    assert [l for l, _ in r] == ["https://investors.micron.com/news/press-release/2027/a/"]
    assert not any("evil" in v for v in visitados)
    # redirecionamento para fora do domínio descarta o texto
    def get2(url):
        return R("https://evil.com/x", "<p>x</p>") if "press-release/2027" in url else R(url, pagina)
    assert dor.comunicados_ri("MU", "investors.micron.com", get=get2) == []


def test_config_so_tem_dominio_confirmado_por_escrito():
    arq = pathlib.Path(dor.ARQ_RI)
    bruto = json.loads(arq.read_text(encoding="utf-8"))
    assert bruto and set(dor.dominios_ri()) == set(bruto)
    for t, v in bruto.items():
        assert v["dominio"] == v["dominio"].lower() and "/" not in v["dominio"] and "://" not in v["dominio"]
        assert len(v["confirmacao"]) > 40, f"{t}: sem confirmação escrita"
    assert dor.dominios_ri()["MU"] == "investors.micron.com"


def test_dominio_sem_confirmacao_nao_entra(tmp_path):
    a = tmp_path / "ri.json"
    a.write_text(json.dumps({"MU": {"dominio": "investors.micron.com"}, "X": {"dominio": "a.com", "confirmacao": "ok ok"},
                             "Y": {"dominio": "https://a.com/x", "confirmacao": "c"}}), encoding="utf-8")
    assert dor.dominios_ri(a) == {"X": "a.com"}


def test_workflow_continua_levando_so_o_arquivo_da_biblioteca_por_pr():
    w = (pathlib.Path(__file__).resolve().parents[1] / ".github/workflows/update-guidance.yml").read_text(encoding="utf-8")
    assert "proximo-resultado/revisar" in w and "utils/proximo_resultado.json" in w
