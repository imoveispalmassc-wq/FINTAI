"""Trava do número de ações fixo: balanço novo só usa o número cadastrado se o capital na CVM não mudou."""
import datetime as dt
import json

import pytest

import utils.fetch_guidance as fg
from utils import dados_fixos, fixos_cvm, trava_acoes as ta

CNPJ = "60.746.948/0001-12"
BASE, NOVO = dt.date(2026, 9, 30), dt.date(2026, 12, 31)
CFG = {"acoes": 1000, "acoes_em": "30/09/2026"}


def _csv(*linhas):
    """linhas = (data, versão, capital, tesouraria); devolve um leitor que guarda as URLs pedidas."""
    def ler(url, nome):
        ler.urls.append(url)
        return [{"cnpj_cia": CNPJ, "dt_refer": d, "versao": str(v), "qt_acao_total_cap_integr": str(c), "qt_acao_total_tesouro": str(t)}
                for d, v, c, t in linhas]
    ler.urls = []
    return ler


def _motivo(ler, fim=NOVO, **cfg):
    return ta.motivo_para_nao_usar("60746948000112", {**CFG, **cfg}, fim, ler)


def test_mesmo_balanco_nao_consulta_a_cvm():
    ler = _csv()
    assert _motivo(ler, BASE) is None and ler.urls == []


def test_capital_igual_segue_e_le_itr_e_dfp():
    ler = _csv(("2026-09-30", 1, 1000, 0), ("2026-12-31", 1, 1000, 0))
    assert _motivo(ler) is None
    assert "itr_cia_aberta_2026" in ler.urls[0] and "dfp_cia_aberta_2026" in ler.urls[1]


@pytest.mark.parametrize("antes,depois,trecho", [
    (10592012028, 11196864781, "+5,71%"),        # Bradesco: aumento de capital de outubro/2026
    (453446, 421434, "-7,06%"),                  # Cyrela: cancelamento de novembro/2026
])
def test_capital_mudou_trava_e_diz_quanto(antes, depois, trecho):
    m = _motivo(_csv(("2026-09-30", 1, antes, 0), ("2026-12-31", 1, depois, 0)))
    assert m.startswith(ta.INICIO) and trecho in m and "31/12/2026" in m


def test_unidade_e_milhar_nao_sao_mudanca_mas_nao_escondem_mudanca():
    assert _motivo(_csv(("2026-09-30", 1, 10592012028, 0), ("2026-12-31", 1, 10592012, 0))) is None
    assert _motivo(_csv(("2026-09-30", 1, 10592012, 0), ("2026-12-31", 1, 11196864781, 0)))


def test_reapresentacao_vale_a_maior_versao():
    assert _motivo(_csv(("2026-09-30", 1, 1000, 0), ("2026-12-31", 2, 1100, 0), ("2026-12-31", 1, 1000, 0)))


def test_tesouraria_so_conta_para_numero_sem_tesouraria():
    ler = _csv(("2026-09-30", 1, 1000, 0), ("2026-12-31", 1, 1000, 20))
    assert _motivo(ler) is None
    assert "sem tesouraria" in _motivo(ler, acoes_sem_tesouraria=True)


def test_sem_prova_nao_calcula():
    assert "ainda não traz" in _motivo(_csv(("2026-09-30", 1, 1000, 0)))
    assert "acoes_em" in _motivo(_csv(), acoes_em=None)
    assert "precisa ser refeito" in _motivo(_csv(), acoes_derivadas=True)

    def fora_do_ar(url, nome):
        raise TimeoutError
    assert "TimeoutError" in _motivo(fora_do_ar)


def test_todo_numero_fixo_do_cadastro_tem_a_data_do_balanco():
    cfg = json.loads(fg.ARQ_CONTABIL_BR_CFG.read_text(encoding="utf-8"))
    assert not [t for t, c in cfg.items() if c.get("acoes") and not ta._data(c.get("acoes_em"))]


def _robo(monkeypatch, capital_novo):
    datas = {"1T26": "2026-05-05", "2T26": "2026-08-05", "3T26": "2026-11-05", "4T26": "2027-02-05"}
    docs = [{"data": d, "categoria": "Resultado", "assunto": "Divulgação de Resultados", "link": t} for t, d in datas.items()]
    monkeypatch.setattr(fg.isolamento, "falha", lambda *a: avisos.append(a))
    avisos = []
    c = fg.contabil_br("BBDC4", dt.date(2027, 2, 10), {"linha": "Lucro Líquido Contábil", "acoes": 1e10, "acoes_em": "30/09/2026"},
                       buscar_cnpj=lambda t, h: (CNPJ, "BRADESCO"), buscar_docs=lambda c, h: docs,
                       ler_pdf=lambda t: (b"", f"Principais indicadores R$ milhões {t} Lucro Líquido Contábil 6.000 RSPL 12,0%"),
                       ler_csv=_csv(("2026-09-30", 1, 1e10, 0), ("2026-12-31", 1, capital_novo, 0)))
    return c, avisos


def test_robo_calcula_quando_o_capital_nao_mudou(monkeypatch):
    c, avisos = _robo(monkeypatch, 1e10)
    assert c["status"] == "ok" and c["lpa_12m"] == pytest.approx(2.4) and not avisos


def test_robo_nao_calcula_avisa_e_mantem_o_salvo(monkeypatch, tmp_path):
    c, avisos = _robo(monkeypatch, 1.06e10)
    assert c["status"] == "pendente" and "lpa_12m" not in c and avisos[0][0] == "BBDC4"
    arq = tmp_path / "br.json"
    arq.write_text(json.dumps({"BBDC4": {"status": "ok", "lpa_12m": 2.42}}), encoding="utf-8")
    monkeypatch.setattr(fg, "ARQ_CONTABIL_BR", arq)
    fg.aplicar_contabil_br([{"ticker": "BBDC4", "contabil_br": c}])
    salvo = json.loads(arq.read_text(encoding="utf-8"))["BBDC4"]
    assert salvo["lpa_12m"] == 2.42 and salvo["ultima_tentativa"].startswith(ta.INICIO)


def test_aviso_vai_para_o_topo_do_pr_uma_vez(monkeypatch):
    from tools import resumo_ttm_pr as r
    antes = {"BBDC4": {"status": "ok", "lpa_12m": 2.42}}
    depois = {"BBDC4": {**antes["BBDC4"], "ultima_tentativa": f"{ta.INICIO}: o capital na CVM mudou +5,71%"}}
    monkeypatch.setattr(r, "ARQUIVOS", ("utils/contabil_br.json",))
    monkeypatch.setattr(r, "_atual", lambda c: depois)
    monkeypatch.setattr(r, "_base", lambda ref, c: antes)
    assert "+5,71%" in r.resumo().split("## Ativos alterados")[0]
    monkeypatch.setattr(r, "_base", lambda ref, c: depois)
    assert "+5,71%" not in r.resumo()


def test_dados_fixos_nao_usam_acoes_salvas_de_outro_balanco():
    fatos = {"banco": False, "lpa": {}, "acoes": {}, "pl": {"con": {}, "ind": {("total", f): (1, 5e9) for f in
             ("2026-03-31", "2026-06-30", "2026-09-30", "2026-12-31")}},
             "links": {f: (1, ("https://www.rad.cvm.gov.br/x", f)) for f in ("2026-03-31", "2026-06-30", "2026-09-30", "2026-12-31")},
             "dre": {"con": {}, "ind": {("lucro", i, f): (1, 1e9) for i, f in (("2026-01-01", "2026-03-31"), ("2026-04-01", "2026-06-30"),
                     ("2026-07-01", "2026-09-30"), ("2026-10-01", "2026-12-31"))}}}
    salvo = {"lucro_12m": 4e9, "acoes": 1e9, "trimestres": [{"fim": "30/09/2026"}]}
    with pytest.raises(fixos_cvm.Fora, match="contábil salvo é do balanço de 30/09/2026"):
        fixos_cvm.montar("VALE3", fatos, dt.date(2027, 3, 1), yahoo={"desdobramentos": []}, contabil=salvo)
    salvo["trimestres"][0]["fim"] = "31/12/2026"
    assert fixos_cvm.montar("VALE3", fatos, dt.date(2027, 3, 1), yahoo={"desdobramentos": []}, contabil=salvo)["acoes_total"] == 1e9
    assert dados_fixos._data("30/09/2026") == BASE
