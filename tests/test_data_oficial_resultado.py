"""Robô da data OFICIAL do próximo resultado (19/12/2026): troca a estimada pela oficial só com anúncio da empresa
na SEC, com fonte; nunca por Yahoo/agregador; nunca sobrescreve oficial."""
import datetime as dt
import json
import pathlib

import pytest
import yaml

import utils.fetch_guidance as fg
from utils import data_oficial_resultado as dor
from utils import proximo_resultado as pr

HOJE = dt.date(2026, 12, 19)      # data fixa: as datas de teste não podem virar "passadas" com o tempo
FONTE = "Yahoo Finance (calendário de resultados), coletado em 19/12/2026"
RAIZ = pathlib.Path(__file__).resolve().parents[1]
LINK_8K = "https://www.sec.gov/Archives/edgar/data/723125/000072312527000005/a8k-date-ex991.htm"
ANUNCIO = ("BOISE, Idaho, Jan. 15, 2027 -- Micron Technology, Inc. (Nasdaq: MU) will announce results of its second "
           "quarter of fiscal 2027 on Tuesday, March 24, 2027, after market close. A conference call will be webcast "
           "the same day. A replay will be available through March 31, 2027.")
RELEASE_SEM_DATA = ("BOISE, Idaho, Dec. 17, 2026 -- Micron today announced results for its first quarter of fiscal "
                    "2027, which ended on November 27, 2026. Business Outlook for the second quarter of fiscal 2027.")
DOC = {"form": "8-K", "data": "2027-01-15", "acc": "0000723125-27-000005", "cik": "0000723125"}


@pytest.fixture
def arqs(tmp_path):
    prox, outl = tmp_path / "prox.json", tmp_path / "outlook.json"
    outl.write_text(json.dumps({
        "MU": {"periodo": "2T FY2027", "lpa_base": "GAAP", "data": "17/12/2026"},
        "PANW": {"periodo": "2T FY2027", "lpa_base": "não-GAAP", "data": "18/11/2026"}}), encoding="utf-8")
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=prox)
    pr.gravar_estimativa("PANW", "2T FY2027", "20/02/2027", FONTE, hoje=HOJE, arq=prox)
    return prox, outl


def _rodar(arqs, texto, link=LINK_8K, docs=None):
    prox, outl = arqs
    return dor.atualizar(
        cabecalho=lambda: {"User-Agent": "x"}, buscar_cik=lambda t, cab: ("0000723125", "MICRON TECHNOLOGY INC"),
        buscar_docs=lambda cik, cab: docs if docs is not None else [DOC], ler_anexo=lambda doc, cab: (link, texto),
        arq_prox=prox, arq_outlook=outl, hoje=dt.date(2027, 1, 16), dominios={})


def test_a_anuncio_oficial_no_8k_grava_oficial_com_fonte_e_troca_o_status(arqs):
    g = _rodar(arqs, ANUNCIO.replace("March 24, 2027", "March 25, 2027"))
    assert [(x["ticker"], x["data"], x["estimada"]) for x in g] == [("MU", "25/03/2027", "24/03/2027")]
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] is True and e["data"] == "25/03/2027" and e["link"] == LINK_8K
    assert "Form 8-K" in e["fonte"] and "0000723125-27-000005" in e["fonte"] and "(SEC)" in e["fonte"]
    assert pr.para_tela("MU", "2T FY2027", arqs[0]) == {"data": "25/03/2027", "oficial": True}


def test_b_sem_anuncio_a_estimativa_fica_intacta(arqs):
    antes = pr.ler("MU", "2T FY2027", arqs[0])
    assert _rodar(arqs, RELEASE_SEM_DATA) == []
    assert pr.ler("MU", "2T FY2027", arqs[0]) == antes and antes["oficial"] is False


@pytest.mark.parametrize("link", ["https://finance.yahoo.com/quote/MU/", "https://www.sec.gov.evil.com/x.htm",
                                  "https://notsec.gov/x.htm", "http://www.sec.gov/x.htm", "", None])
def test_c_fonte_que_nao_e_oficial_e_recusada(arqs, link):
    antes = pr.ler("MU", "2T FY2027", arqs[0])
    assert _rodar(arqs, ANUNCIO, link=link) == []
    assert pr.ler("MU", "2T FY2027", arqs[0]) == antes


def test_c_robo_nunca_consulta_o_yahoo(arqs, monkeypatch):
    def _proibido(*a, **k):
        raise AssertionError("a data oficial não pode vir do Yahoo")
    monkeypatch.setattr(fg, "proximo_anuncio_eua", _proibido)
    assert len(_rodar(arqs, ANUNCIO)) == 1


def test_fonte_oficial_valida_so_sec_e_cvm():
    assert dor.fonte_oficial_valida(LINK_8K) and dor.fonte_oficial_valida("https://data.sec.gov/x")
    assert dor.fonte_oficial_valida("https://www.rad.cvm.gov.br/x")
    assert not dor.fonte_oficial_valida("https://br.investing.com/x") and not dor.fonte_oficial_valida("sec.gov")


def test_d_entrada_ja_oficial_nao_e_sobrescrita(arqs):
    prox, _ = arqs
    pr.gravar_oficial("MU", "2T FY2027", "24/03/2027", "8-K anterior", hoje=HOJE, arq=prox, link=LINK_8K)
    assert dor.candidatos(*arqs) == []        # nem entra na busca
    assert _rodar(arqs, ANUNCIO.replace("March 24", "April 2")) == []
    e = pr.ler("MU", "2T FY2027", prox)
    assert e["data"] == "24/03/2027" and e["fonte"] == "8-K anterior"
    # e a função de gravação também barra
    assert pr.gravar_oficial("MU", "2T FY2027", "02/04/2027", "outra", hoje=HOJE, arq=prox) is False


def test_e_oficial_igual_a_estimada_vira_oficial_com_fonte(arqs):
    g = _rodar(arqs, ANUNCIO)
    assert g and g[0]["data"] == g[0]["estimada"] == "24/03/2027"
    e = pr.ler("MU", "2T FY2027", arqs[0])
    assert e["oficial"] is True and e["data"] == "24/03/2027" and e["fonte"] and e["link"] == LINK_8K


def test_escopo_so_estimadas_com_guidance_gaap(arqs):
    assert [c["ticker"] for c in dor.candidatos(*arqs)] == ["MU"]      # PANW é não-GAAP: fora


@pytest.mark.parametrize("texto", [
    ANUNCIO.replace("second quarter", "third quarter"),                 # outro trimestre
    ANUNCIO.replace("fiscal 2027", "fiscal 2028"),                      # outro ano fiscal
    ANUNCIO.replace("will announce", "announced"),                      # passado, sem verbo de futuro
    ANUNCIO.replace("March 24, 2027", "December 1, 2026"),              # antes do documento
    ANUNCIO.replace("March 24, 2027", "March 24, 2028"),                # longe demais
    "A replay of the call will be available through March 31, 2027 for the second quarter of fiscal 2027.",
])
def test_extracao_recusa_texto_que_nao_anuncia_a_data_do_trimestre(texto):
    assert dor.extrair_data_anuncio(texto, "2T FY2027", dt.date(2027, 1, 15)) is None


def test_extracao_aceita_formatos_e_infere_o_ano():
    ref = dt.date(2027, 1, 15)
    assert dor.extrair_data_anuncio(ANUNCIO, "2T FY2027", ref)[0] == "24/03/2027"
    sem_ano = "Acme will report its fiscal second quarter earnings on March 24 after the close."
    assert dor.extrair_data_anuncio(sem_ano, "2T FY2027", ref)[0] == "24/03/2027"
    assert dor.extrair_data_anuncio("Acme plans to release Q2 FY27 results on 24 March 2027.", "2T FY2027", ref)[0] == "24/03/2027"


def test_so_olha_documentos_a_partir_do_guidance(arqs):
    antigo = {**DOC, "data": "2026-11-01"}
    assert _rodar(arqs, ANUNCIO, docs=[antigo]) == []


def test_relatorio_so_quando_ha_novidade(arqs):
    assert dor.relatorio([]) == ""
    txt = dor.relatorio(_rodar(arqs, ANUNCIO))
    assert "MU" in txt and "24/03/2027" in txt and LINK_8K in txt


def test_cli_escreve_relatorio_so_com_novidade_e_nao_derruba_o_robo(tmp_path, monkeypatch):
    monkeypatch.setattr(fg, "atualizar_outlook_trimestral_eua", lambda *a, **k: {})
    rel = tmp_path / "datas.md"
    monkeypatch.setattr(dor, "atualizar", lambda **k: [])
    assert fg.main(["outlook-trimestral", "--relatorio-datas", str(rel)]) == 0 and not rel.exists()
    monkeypatch.setattr(dor, "atualizar", lambda **k: [{"ticker": "MU", "periodo": "2T FY2027", "data": "24/03/2027",
                                                        "estimada": "24/03/2027", "fonte": "f", "link": LINK_8K, "trecho": ""}])
    assert fg.main(["outlook-trimestral", "--relatorio-datas", str(rel)]) == 0 and "24/03/2027" in rel.read_text(encoding="utf-8")

    def _quebra(**k):
        raise RuntimeError("x")
    monkeypatch.setattr(dor, "atualizar", _quebra)
    assert fg.main(["outlook-trimestral"]) == 0


def test_workflow_abre_pr_das_datas_antes_de_publicar_e_nunca_empurra_na_main():
    y = yaml.safe_load((RAIZ / ".github/workflows/update-guidance.yml").read_text(encoding="utf-8"))
    passos = {(p.get("name") or ""): p.get("run", "") for p in y["jobs"]["guidance"]["steps"]}
    nomes = list(passos)
    i = next(k for k, n in enumerate(nomes) if "datas do próximo resultado" in n)
    assert nomes.index("Buscar outlook trimestral (EUA)") < i < nomes.index("Publicar o que passou nas 4 travas")
    assert "--relatorio-datas" in passos["Buscar outlook trimestral (EUA)"]
    run = passos[nomes[i]]
    assert "git worktree add" in run and "gh pr create" in run and "origin HEAD:main" not in run
    assert "origin main" in run and "proximo-resultado/revisar" in run
