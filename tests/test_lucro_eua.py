import datetime as dt
import json

import pytest

from utils import fetch_guidance as fg
from utils import lucro_eua as le
from utils.lotes import Prazo

HOJE = dt.date(2026, 12, 24)


def _ok(lpa, fim):
    return {"status": "ok", "lpa_12m": lpa, "trimestres": [{"fim": fim, "lpa": lpa}]}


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


def test_ordem_nunca_lida_depois_velha_depois_incompleta():
    tab = {"EM_DIA": _ok(1, "30/09/2026"), "VELHA": _ok(1, "30/06/2026"), "FALTA": {"status": "incompleto"}}
    assert le.na_ordem(["EM_DIA", "FALTA", "NOVA", "VELHA"], tab, HOJE) == ["NOVA", "VELHA", "FALTA"]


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


def test_sem_tempo_nao_comeca(arquivos):
    arquivos(["QCOM"], [], {})
    class Fim(Prazo):
        def esgotado(self):
            return True
    assert le.atualizar(HOJE, buscar=lambda *a, **k: 1 / 0, prazo=Fim(0)) == {}
