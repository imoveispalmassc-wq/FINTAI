"""Leitura do calendário de eventos corporativos da CVM (utils/calendario_cvm.py) e a data dele na Agenda."""
import csv
import datetime as dt
import io
import zipfile

import pytest

from utils import agenda, calendario_cvm as c

HOJE = dt.date(2026, 12, 30)
# texto real, como o leitor de PDF devolve (CSNA3, entregue em 12/2026), sem os contatos
CSNA3 = """CALENDÁRIO ANUAL DE EVENTOS CORPORATIVOS
Denominação Social: CIA SIDERURGICA NACIONAL
Data de referência: 2027
Demonstrações Financeiras Anuais Completas e Demonstrações Financeiras Padronizadas – DFP relativas ao exercício social findo em
31/12/2026 10/03/2027
Formulário de Referência, relativo ao exercício social em curso 26/05/2027
Informações Trimestrais – ITR
Referentes ao 1º trimestre 12/05/2027
Referentes ao 2º trimestre 11/08/2027
Referentes ao 3º trimestre 09/11/2027
Assembleia Geral Ordinária
Envio do Edital de Convocação 26/03/2027
Referentes ao 1º trimestre 13/05/2027"""
CERTO = {"anual": "2027-03-10", "1T": "2027-05-12", "2T": "2027-08-11", "3T": "2027-11-09"}


def test_le_o_formulario_e_ignora_as_datas_das_reunioes():
    assert c.ler_texto(CSNA3, "2027") == CERTO
    assert c.ler_texto(CSNA3.replace("31/12/2026 10/03/2027", "10/03/2027\n31/12/2026").replace("1º", "1o"), "2027") == CERTO


@pytest.mark.parametrize("antes,depois", [
    ("Data de referência: 2027", "Data de referência: 2026"),                                   # outro ano
    ("31/12/2026 10/03/2027", "31/12/2026"),                                                     # sem a data do anual
    ("31/12/2026 10/03/2027", "31/12/2026 10/03/2027 12/03/2027"),                               # duas datas para o anual
    ("Referentes ao 2º trimestre 11/08/2027", "Referentes ao 2º trimestre"),                     # falta um trimestre
    ("2º trimestre 11/08/2027", "2º trimestre 11/02/2027"),                                      # fora de ordem
    ("2º trimestre 11/08/2027", "2º trimestre 31/06/2027"),                                      # data que não existe
    ("2º trimestre 11/08/2027", "2º trimestre 11/08/2027 2º trimestre 12/08/2027"),              # duas datas para o mesmo
])
def test_na_duvida_nada_entra(antes, depois):
    assert antes in CSNA3 and c.ler_texto(CSNA3.replace(antes, depois), "2027") is None


def _zip(linhas):
    colunas = ["CNPJ_Companhia", "Data_Referencia", "Categoria", "Data_Entrega", "Link_Download"]
    texto = io.StringIO()
    w = csv.writer(texto, delimiter=";")
    w.writerows([colunas, *linhas])
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("ipe.csv", texto.getvalue().encode("latin-1"))
    return b.getvalue()


def _link(n):
    return f"{c.LINK}ENET/frmDownloadDocumento.aspx?numProtocolo={n}&numVersao=1"


def _rodar(linhas, tabela=None, tickers=("CSNA3",), documento=lambda link: b"pdf", texto=CSNA3):
    return c.atualizar(list(tickers), HOJE, tabela or {}, baixar=lambda u: _zip(linhas) if "2026" in u else None,
                       cnpjs={"CSNA3": "1", "BBDC3": "2", "BBDC4": "2", "A": "3", "B": "4", "C": "5", "D": "6", "E": "7"},
                       documento=documento, textos=lambda pdf: ["embaralhado", texto], pausa=0)


def test_vale_o_ultimo_entregue_e_nao_baixa_de_novo():
    linhas = [["1", "2027-12-31", c.CATEGORIA, "2026-12-01", _link(9)], ["1", "2027-12-31", c.CATEGORIA, "2026-12-10", _link(10)],
              ["1", "2025-12-31", c.CATEGORIA, "2026-12-20", _link(11)], ["1", "2027-12-31", "Fato Relevante", "2026-12-20", _link(12)]]
    tabela, rel = _rodar(linhas)
    assert tabela == {"CSNA3": {"2027": {**CERTO, "fonte": c.FONTE, "protocolo": "10", "entregue_em": "2026-12-10", "link": _link(10)}}}
    assert rel["novos"] == ["CSNA3 2027"]
    def nao(link):
        raise AssertionError("baixou de novo")
    assert _rodar(linhas, tabela, documento=nao) == (tabela, {**rel, "novos": [], "iguais": 1})


def test_falha_nunca_apaga_o_gravado_e_uma_entrada_por_empresa():
    antigo = {"BBDC3": {"2027": {**CERTO, "protocolo": "1"}}}
    linhas = [["2", "2027-12-31", c.CATEGORIA, "2026-12-10", _link(2)]]
    tabela, rel = _rodar(linhas, antigo, ("BBDC3", "BBDC4"), texto="nada")
    assert tabela == antigo and rel["nao_lidos"] == ["BBDC3 2027"]
    tabela, rel = c.atualizar(["BBDC3"], HOJE, antigo, baixar=lambda u: None)
    assert tabela == antigo and "Nada mudou" in c.relatorio(rel)


def test_cvm_fora_do_ar_para_depois_de_4_recusas():
    def cai(link):
        raise OSError("sem resposta")
    linhas = [[f"{n}", "2027-12-31", c.CATEGORIA, "2026-12-10", _link(n)] for n in range(3, 8)]
    _, rel = _rodar(linhas, tickers="ABCDE", documento=cai)
    assert len(rel["nao_baixados"]) == 4 and rel["adiados"] == ["E 2027"]


def test_agenda_usa_a_data_oficial_antes_da_prevista():
    cal = {"BBDC4": {"2027": {**CERTO, "anual": "2027-02-04"}}}
    def dia(t, **k):
        return [(f"{x['dia']}", x["prevista"]) for x in agenda.da_lista([t], HOJE, **{"gravadas": {}, "calendario": cal, **k}) if not x.get("geral")]
    yahoo = {"BBDC3.SA": {"balanco": "2027-02-09"}, "BBDC": {"balanco": "2027-02-09"}}
    assert dia("BBDC3.SA", salvos=yahoo) == [("2027-02-04", False)]
    assert dia("BBDC3.SA", gravadas={"BBDC3.SA": {"4T": {"data": "05/02/2027", "oficial": False}}}) == [("2027-02-04", False)]
    assert dia("BBDC3.SA", gravadas={"BBDC3.SA": {"4T": {"data": "05/02/2027", "oficial": True}}}) == [("2027-02-05", False)]
    assert dia("BBDC", salvos=yahoo) == [("2027-02-09", True)]          # ação de fora com começo igual não usa o calendário da CVM
