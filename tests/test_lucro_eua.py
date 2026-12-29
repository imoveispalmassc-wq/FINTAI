import datetime as dt
import json

import pytest

from utils import fetch_guidance as fg
from utils import lucro_eua as le
from utils.lotes import Prazo

HOJE = dt.date(2026, 12, 24)


def _ok(lpa, fim):
    return {"status": "ok", "lpa_12m": lpa, "trimestres": [{"fim": fim, "lpa": lpa}]}


COMPARA = {"trimestre_ano_antes": {"fim": "30/11/2025", "lpa": 2.1}, "trimestres_anteriores": [{"fim": "30/11/2025", "lpa": 2.1}],
           "receita_trimestres": [{"fim": "30/11/2025", "valor": 1}], "receita_fonte": "SEC", "lucro_limpo": {"antes_imposto": 1.0}, "lucro_12m_total": {"valor": 1.0}}


@pytest.fixture
def arquivos(tmp_path, monkeypatch):
    def gravar(guidance, lista, tabela):
        for nome, dado in (("g", guidance), ("l", lista), ("c", tabela)):
            (tmp_path / nome).write_text(json.dumps(dado), encoding="utf-8")
        monkeypatch.setattr(fg, "ARQ_TICKERS", tmp_path / "g")
        monkeypatch.setattr(le, "ARQ_LISTA", tmp_path / "l")
        monkeypatch.setattr(fg, "ARQ_CONTABIL", tmp_path / "c")
        return lambda: json.loads((tmp_path / "c").read_text(encoding="utf-8"))
    return gravar


def test_so_eua_e_sem_repetir(arquivos):
    arquivos(["PETR4", "QCOM", "KLBN11", "AMD"], ["amd", "SNDK"], {})
    assert le.acompanhados() == ["AMD", "QCOM", "SNDK"]


def test_ordem_sem_registro_bom_e_depois_a_velha():
    tab = {"EM_DIA": {**_ok(1, "30/09/2026"), **COMPARA}, "VELHA": _ok(1, "30/06/2026"), "FALTA": {"status": "incompleto"},
           "ANO_ANTES": _ok(1, "30/09/2026")}
    assert le.na_ordem(["ANO_ANTES", "EM_DIA", "FALTA", "NOVA", "VELHA"], tab, HOJE) == ["FALTA", "NOVA", "VELHA", "ANO_ANTES"]


@pytest.mark.parametrize("lido, entra", [
    (lambda: {**_ok(5.86, "30/11/2026"), **COMPARA, "fonte": "nova"}, True),
    (lambda: {"status": "mantido_ttm_anterior", "completar": COMPARA}, True),
    (lambda: {**_ok(5.99, "30/11/2026"), **COMPARA}, False),                  # outro LPA: não mistura
    (lambda: {**_ok(5.86, "31/08/2026"), **COMPARA}, False),                  # outra janela
    (lambda: {"status": "incompleto", "motivo": "x"}, False)])
def test_completa_so_a_comparacao_que_falta(arquivos, lido, entra):
    """ORCL e UNH (24/12/2026): gravadas em 16/12 sem o ano anterior, nunca mais eram lidas."""
    salvo = {**_ok(5.86, "30/11/2026"), "fonte": "conferida", "last_updated": "16/12/2026", "trimestres_anteriores": [{"fim": "salvo"}]}
    ler = arquivos(["ORCL"], [], {"ORCL": salvo})
    le.atualizar(HOJE, buscar=lambda *a, **k: lido(), prazo=Prazo(0))
    novo = {k: v for k, v in COMPARA.items() if k != "trimestres_anteriores"} if entra else {}
    assert ler()["ORCL"] == {**salvo, **novo}                                 # o que já estava gravado fica igual


def test_grava_so_novidade_e_falha_de_rede_nao_grava(arquivos):
    ler = arquivos(["QCOM", "RUIM", "VELHA"], [], {"VELHA": _ok(5, "30/06/2026")})
    def buscar(t, hoje, anterior=None):
        if t == "RUIM":
            raise ConnectionError("SEC fora")
        return _ok(12, "30/09/2026") if t == "QCOM" else _ok(5.5, "30/06/2026")
    le.atualizar(HOJE, buscar=buscar, prazo=Prazo(0))
    tab = ler()
    assert tab["QCOM"]["lpa_12m"] == 12 and tab["QCOM"]["trimestre_ref"] == "3T26"
    assert "RUIM" not in tab and tab["VELHA"] == _ok(5, "30/06/2026")      # mesmo trimestre: nada muda


def test_incompleto_nunca_apaga_o_valor_bom(arquivos):
    ler = arquivos([], ["VELHA"], {"VELHA": _ok(5, "30/06/2026")})
    le.atualizar(HOJE, buscar=lambda *a, **k: {"status": "incompleto", "motivo": "x"}, prazo=Prazo(0))
    assert ler()["VELHA"] == _ok(5, "30/06/2026")


def test_incompleta_ou_atrasada_nao_entra(arquivos):
    ler = arquivos(["ASML", "CEG"], [], {})
    le.atualizar(HOJE, buscar=lambda t, *a, **k: _ok(10.26, "30/06/2026") if t == "CEG" else {"status": "incompleto", "motivo": "x"},
                 prazo=Prazo(0))
    assert ler() == {}


def test_sem_tempo_nao_comeca(arquivos):
    arquivos(["QCOM"], [], {})
    class Fim(Prazo):
        def esgotado(self):
            return True
    assert le.atualizar(HOJE, buscar=lambda *a, **k: 1 / 0, prazo=Fim(0)) == {}


# ---------------------------------------------------- desdobramento depois do último documento (SNDK)
def _hist(splits):
    import pandas as pd
    dias = pd.to_datetime(["2026-10-01", "2026-11-20", "2026-12-23"]).tz_localize("America/New_York")
    return pd.DataFrame({"Close": [80.0, 90.0, 87.31], "Stock Splits": splits}, index=dias)


def test_desdobramento_depois_do_documento_divide_so_o_que_e_por_acao():
    from utils import base_acoes as b
    s = b.desdobramentos_do_preco(_hist([0.0, 8.0, 0.0]))
    reg = {"status": "ok", "lpa_12m": 125.12, "fonte": "SEC", "q4_usado": 44.34, "trimestres_gaap": 4, "lpaBase": "GAAP",
           "trimestres": [{"fim": "02/10/2026", "lpa": 52.6}], "receita_trimestres": [{"valor": 11031000000.0}]}
    novo = b.na_base_de_hoje(reg, "30/10/2026", s)
    assert novo["lpa_12m"] == 15.64 and novo["trimestres"][0]["lpa"] == 6.575 and novo["q4_usado"] == 5.5425
    assert novo["receita_trimestres"] == reg["receita_trimestres"] and novo["trimestres_gaap"] == 4 and novo["lpaBase"] == "GAAP"
    assert novo["fonte"] == "SEC, ajustado ao desdobramento de 8 para 1 em 20/11/2026"
    assert reg["lpa_12m"] == 125.12                                   # o gravado não muda
    assert b.na_base_de_hoje(reg, "05/02/2027", s) is reg             # documento novo já vem na base nova
    assert b.na_base_de_hoje(None, None, s) is None


def test_grupamento_e_cisao():
    from utils import base_acoes as b
    g = b.na_base_de_hoje({"lpa_12m": 1.0, "fonte": "SEC"}, "30/10/2026", b.desdobramentos_do_preco(_hist([0.0, 0.1, 0.0])))
    assert g["lpa_12m"] == 10 and "grupamento de 10 para 1" in g["fonte"]
    assert b.desdobramentos_do_preco(_hist([0.0, 0.9535, 0.0])) == [] == b.desdobramentos_do_preco(None)     # cisão não muda as ações


def test_quantidade_de_acoes_da_capa_e_multiplicada_pelo_desdobramento():
    from utils import base_acoes as b
    from utils import dados_fixos as df
    s = b.desdobramentos_do_preco(_hist([0.0, 8.0, 0.0]))
    fixos = {"status": "ok", "acoes_total": 142290000.0, "acoes_em": "23/10/2026", "dividendo_12m": 0.8, "dividendo_em": "30/10/2026",
             "data_ultimo_balanco": "02/10/2026", "lucro_12m": 18e9, "patrimonio_liquido": 30e9, "fonte_oficial": "SEC EDGAR"}
    novo = b.fixos_na_base_de_hoje(fixos, s)
    assert novo["acoes_total"] == 1138320000.0 and novo["dividendo_12m"] == 0.1 and novo["lucro_12m"] == 18e9
    assert "desdobramento de 8 para 1 em 20/11/2026" in novo["fonte_oficial"]
    ind = df.calcular_indicadores(novo, 87.31)
    assert 5 < ind["pl"] < 6 and fixos["acoes_total"] == 142290000.0
    # capa contada depois do desdobramento (trimestre fechou antes): já está na base nova
    assert b.fixos_na_base_de_hoje({**fixos, "acoes_em": "25/11/2026"}, s)["acoes_total"] == 142290000.0


def test_capa_da_sec_devolve_o_dia_da_contagem():
    from utils import dados_fixos as df
    fatos = {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [
        {"end": "2026-08-10", "filed": "2026-08-17", "val": 141e6}, {"end": "2026-10-23", "filed": "2026-10-30", "val": 142.29e6}]}}}}}
    assert df._acoes_sec(fatos) == (142.29e6, "23/10/2026") and df._acoes_sec({}) == (None, None)
