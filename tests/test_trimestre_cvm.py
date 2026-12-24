"""Trimestre x mesmo trimestre do ano anterior na B3, pelas tabelas da CVM (24/12/2026)."""
import datetime as dt
import json

import pytest

from tela.estudo import crescimento
from utils import trimestre_cvm as t
from utils.fixos_cvm import Fora
from utils.revisao_pr import revisar

HOJE = dt.date(2026, 12, 24)
T26, T25 = ("2026-07-01", "2026-09-30"), ("2025-07-01", "2025-09-30")
LUCRO = "atribuído a sócios da empresa controladora"


def _doc(atual, antes, per=(T26, T25), base="con"):
    """atual/antes = {conta: (descrição, valor)}."""
    linhas = {(base, q, *p, c): v for q, p, contas in (("atual", per[0], atual), ("antes", per[1], antes)) for c, v in contas.items()}
    return {"versao": 1, "link": "https://www.rad.cvm.gov.br/x?d=1", "recebido": "2026-11-10", "linhas": linhas}


def _c(lucro, receita, **extra):
    return {"3.01": ("receita de venda de bens e/ou serviços", receita), "3.11.01": (LUCRO, lucro), **extra}


def _um(atual, antes, **k):
    return {("itr", "2026-09-30"): _doc(atual, antes, **k)}


def test_le_as_duas_colunas_do_mesmo_documento():
    r = t.montar(_um(_c(120.0, 1100.0), _c(100.0, 1000.0)), HOJE)
    assert (r["lucro"], r["lucro_antes"], r["receita"], r["receita_antes"]) == (120.0, 100.0, 1100.0, 1000.0)
    assert (r["fim"], r["fim_antes"]) == ("30/09/2026", "30/09/2025") and "IFRS" not in r["fonte"]
    tela = t.para_tela("AAAA3.SA", HOJE, {"AAAA3": r})
    assert tela["lucroTrimestre"] == 20.0 and tela["receitaTrimestre"] == 10.0 and tela["trimestreRotulo"] == "Lucro no trimestre"
    assert t.para_tela("AAAA3", dt.date(2027, 9, 1), {"AAAA3": r}) == {}              # registro velho não aparece
    assert t.para_tela("BBBB3", HOJE, {"AAAA3": r}) == {}


def test_controladora_zerada_usa_o_individual_e_banco_avisa_ifrs():
    docs = _um(_c(0.0, 1100.0), _c(0.0, 1000.0))
    with pytest.raises(Fora, match="lucro"):
        t.montar(docs, HOJE)
    for q, p, v in (("atual", T26, 50.0), ("antes", T25, 40.0)):
        docs[("itr", "2026-09-30")]["linhas"][("ind", q, *p, "3.11")] = ("lucro/prejuízo do período", v)
    assert t.montar(docs, HOJE)["lucro"] == 50.0
    banco = {"3.01": ("receitas de intermediação financeira", 900.0), "3.09.01": (LUCRO, 0.0), "3.11.01": ("atribuído aos sócios da empresa controladora", 80.0)}
    r = t.montar(_um(banco, banco), HOJE)
    assert r["lucro"] == 80.0 and "IFRS" in r["fonte"]


def test_sem_controladora_e_sem_individual_vale_o_consolidado_so_com_minoria_zero():
    def c(minoria):
        return _c(0.0, 1000.0, **{"3.11": ("lucro/prejuízo consolidado do período", 90.0), "3.11.02": ("atribuído a sócios não controladores", minoria)})
    r = t.montar(_um(c(0.0), c(0.0)), HOJE)
    assert r["lucro"] == 90.0 and "lucro consolidado" in r["fonte"]
    with pytest.raises(Fora, match="lucro"):
        t.montar(_um(c(5.0), c(5.0)), HOJE)


def test_empresa_sem_codigo_no_cadastro_confere_o_nome(monkeypatch):
    docs = _um(_c(120.0, 1100.0), _c(100.0, 1000.0))
    monkeypatch.setattr(t.fx, "cnpj_por_ticker", lambda *a, **k: {})
    monkeypatch.setattr(t, "ler_tabelas", lambda cnpjs, *a, **k: {c: docs for c in cnpjs})
    docs[("itr", "2026-09-30")]["nome"] = "CIA SIDERURGICA NACIONAL"
    nova, rel = t.atualizar(["CSNA3"], HOJE, {})
    assert list(nova) == ["CSNA3"] and "nome da empresa" in rel["fora"]["MBRF3"] and "cadastro" in rel["fora"]["EMBJ3"]


def test_quarto_trimestre_e_ano_menos_nove_meses():
    ano = _doc(_c(400.0, 4000.0), _c(300.0, 3500.0), per=(("2026-01-01", "2026-12-31"), ("2025-01-01", "2025-12-31")))
    nove = _doc(_c(280.0, 2900.0), _c(200.0, 2500.0), per=(("2026-01-01", "2026-09-30"), ("2025-01-01", "2025-09-30")))
    r = t.montar({("dfp", "2026-12-31"): ano, ("itr", "2026-09-30"): nove}, dt.date(2027, 3, 1))
    assert (r["lucro"], r["lucro_antes"], r["receita"], r["receita_antes"]) == (120.0, 100.0, 1100.0, 1000.0)
    with pytest.raises(Fora, match="9 meses"):
        t.montar({("dfp", "2026-12-31"): ano}, dt.date(2027, 3, 1))


def test_fora_quando_ha_duvida():
    desc = {"3.10": ("resultado líquido de operações descontinuadas", -5.0)}
    with pytest.raises(Fora, match="descontinuadas"):
        t.montar(_um(_c(120.0, 1100.0, **desc), _c(100.0, 1000.0, **desc)), HOJE)
    with pytest.raises(Fora, match="último balanço"):
        t.montar(_um(_c(1.0, 1.0), _c(1.0, 1.0)), dt.date(2027, 9, 1))


def test_estudo_na_b3_usa_o_lucro_total_e_explica_o_que_falta():
    def estudo(atual, antes):
        r = t.montar(_um(atual, antes), HOJE)
        return crescimento({"pl": 10.0, "lpa": 1.0, "lynch": {"pegRealizado": {"peg": None}, **t.para_tela("AAAA3", HOJE, {"AAAA3": r})}})
    ok, texto = estudo(_c(120.0, 1100.0), _c(100.0, 1000.0))
    assert ok is True and "no trimestre, lucro +20,0% e receita +10,0%" in texto
    assert estudo(_c(90.0, 1100.0), _c(100.0, 1000.0))[0] is False
    ok, texto = estudo(_c(120.0, 1100.0), _c(-100.0, 1000.0))
    assert ok is None and "prejuízo no mesmo trimestre do ano anterior" in texto
    assert estudo(_c(-120.0, 1100.0), _c(-100.0, 1000.0)) == (False, "sem PEG; prejuízo no último trimestre")
    assert estudo(_c(120.0, 0.0), _c(100.0, 0.0)) == (None, "sem PEG; a empresa não informa receita na CVM")


def test_arquivo_gravado_passa_nas_travas_e_trimestre_novo_e_atualizacao():
    tab = json.loads(t.ARQ.read_text(encoding="utf-8"))
    assert tab and revisar({}, tab, arquivo="trimestre_br.json")["passou"]
    for r in tab.values():
        assert r["url"].startswith("https://www.rad.cvm.gov.br/") and r["fim"][:5] == r["fim_antes"][:5]
    r = t.montar(_um(_c(120.0, 1100.0), _c(100.0, 1000.0)), HOJE)
    assert not revisar({"AAAA3": r}, {"AAAA3": {**r, "lucro": 999.0}}, arquivo="trimestre_br.json")["passou"]
    novo = {**r, "periodo": "31/12/2026", "fim": "31/12/2026", "fim_antes": "31/12/2025", "lucro": 999.0, "source_date": "2027-03-01"}
    assert revisar({"AAAA3": r}, {"AAAA3": novo}, arquivo="trimestre_br.json")["passou"]


def test_operacoes_que_continuam_so_nas_empresas_conferidas():
    """MOTV3 (24/12/2026): o 3T26 traz o ganho da venda dos aeroportos; a comparação é só do que continua, nas duas colunas."""
    desc = lambda v: {"3.10": ("resultado líquido de operações descontinuadas", v)}        # noqa: E731
    docs = _um(_c(3400e6, 5000e6, **desc(2800e6)), _c(1230e6, 4000e6, **desc(136e6)))
    linhas = docs[("itr", "2026-09-30")]["linhas"]
    with pytest.raises(Fora, match="individual não separa"):
        t.montar(docs, HOJE, True)
    linhas[("ind", "atual", *T26, "3.10")], linhas[("ind", "antes", *T25, "3.10")] = desc(2800e6)["3.10"], desc(80e6)["3.10"]
    r = t.montar(docs, HOJE, True)
    assert (r["lucro"], r["lucro_antes"]) == (600e6, 1150e6) and "operações que continuam" in r["fonte"]
    with pytest.raises(Fora, match="descontinuadas"):
        t.montar(docs, HOJE)


def test_descontinuada_so_no_individual_nao_mexe_no_lucro():
    """BBDC4: o balanço individual do banco traz a linha e o consolidado não; vale o consolidado, como sempre foi."""
    docs = _um(_c(120.0, 1100.0), _c(100.0, 1000.0))
    docs[("itr", "2026-09-30")]["linhas"][("ind", "atual", *T26, "3.10")] = ("resultado líquido de operações descontinuadas", 7.0)
    assert t.montar(docs, HOJE)["lucro"] == 120.0


def test_negocio_encerrado_so_na_coluna_do_ano_anterior():
    """CPLE3 (24/12/2026): o 3T26 não tem descontinuada; o 3T25 da mesma tabela tem, e só ela sai da conta."""
    desc = {"3.10": ("resultado líquido de operações descontinuadas", 19e6)}
    docs = _um(_c(687e6, 6953e6), _c(384e6, 6811e6, **desc))
    with pytest.raises(Fora, match="individual não separa"):
        t.montar(docs, HOJE)
    docs[("itr", "2026-09-30")]["linhas"][("ind", "antes", *T25, "3.10")] = desc["3.10"]
    r = t.montar(docs, HOJE)
    assert (r["lucro"], r["lucro_antes"]) == (687e6, 365e6) and "operações que continuam" in r["fonte"]


def test_receita_que_falta_num_lado_vem_do_individual_nos_dois():
    """TIMS3 (24/12/2026): a coluna do 3T25 do consolidado veio zerada; nunca comparar consolidado com individual."""
    docs = _um(_c(990.0, 7069.0), _c(1207.0, 0.0))
    assert t.montar(docs, HOJE)["receita_antes"] is None
    linhas = docs[("itr", "2026-09-30")]["linhas"]
    linhas[("ind", "atual", *T26, "3.01")], linhas[("ind", "antes", *T25, "3.01")] = ("receita", 7007.0), ("receita", 6711.0)
    r = t.montar(docs, HOJE)
    assert (r["receita"], r["receita_antes"]) == (7069.0, None) and "receita do balanço individual" in r["fonte"]
    assert t.para_tela("AAAA3", HOJE, {"AAAA3": r})["receitaTrimestre"] == round((7007 / 6711 - 1) * 100, 2)
