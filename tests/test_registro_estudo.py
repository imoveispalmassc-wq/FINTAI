"""Registro diário do Estudo (utils/registro_estudo.py): mesmo resultado da tela, só acrescenta e só pregão encerrado."""
import datetime as dt
import types

import pytest

import tela.estudo
from utils import registro_estudo as re_

NOITE = dt.datetime(2026, 12, 23, 23, 40, tzinfo=dt.timezone.utc)


def _p(**troca):
    p = {"data": "23/12/2026", "preco": 60.0, "codMoeda": "USD", "lpa": 5.0, "pl": 12.0, "indiceGrafico": "Nasdaq",
         "conservadorFaixa": {"ancora1a": 100.0, "oportunidadeAte": 70.0},
         "lynch": {"pegRealizado": {"peg": .5}, "lucroTrimestre": 10.0, "receitaTrimestre": 5.0},
         "minimas": {"fecha": False, "data": "23/12", "acao": {"media": 65.0, "hoje": 60.0, "dist": -7.7, "abaixo": True},
                     "indice": {"media": 90.0, "hoje": 100.0, "dist": 11.1, "abaixo": False}}, **troca}
    return {**p, "etapas": tela.estudo.etapas(p)}


def _app(pacotes):
    def pacote(t, _versao):
        if isinstance(pacotes[t], Exception):
            raise pacotes[t]
        return pacotes[t]
    return types.SimpleNamespace(pacote=pacote, VERSAO_CALCULO="abcdef1234")


def test_linha_igual_ao_estudo_e_dado_ausente_fica_vazio():
    p = _p()
    x = re_.linha("MU", p, tela.estudo.avaliar(p), "v1")
    assert list(x) == re_.CAMPOS
    assert (x["pregao"], x["passa"], x["crescimento"], x["conservador"], x["quantitativo"]) == ("2026-12-23", 2, "sim", "sim", "nao")
    zero = _p(lynch={"lucroTrimestre": 10.0, "receitaTrimestre": 0.0})
    assert x["falta"] == "índice cair 10,0%" and re_.linha("MU", zero, tela.estudo.avaliar(zero), "v1")["receita_tri_pct"] == 0.0        # zero de verdade não some
    vazio = _p(minimas=None, conservadorFaixa=None, lpa=None, pl=None, lynch={})
    y = re_.linha("X", vazio, tela.estudo.avaliar(vazio), "v1")
    assert (y["passa"], y["crescimento"], y["lpa_12m"], y["media_minimas"], y["peg"]) == (0, "sem", "", "", "")


def test_so_entra_pregao_encerrado_e_leitura_inteira():
    pacotes = {"MU": _p(), "ABERTO": _p(data="24/12/2026"), "SEC": _p(lpaAnualSecMotivo="SEC falhou (HTTP 503)"),
               "CHAVE": _p(lpaAnualSecMotivo="SEC sem e-mail configurado"), "ERRO": ValueError("x")}
    linhas, fora = re_.ler(list(pacotes), _app(pacotes), dt.datetime(2026, 12, 24, 16, tzinfo=dt.timezone.utc))
    assert [x["ticker"] for x in linhas] == ["MU"]
    assert fora == {"ABERTO": "pregão aberto", "SEC": "SEC falhou", "CHAVE": "SEC falhou", "ERRO": "erro (ValueError)"}
    assert re_.ler(["MU"], _app(pacotes), NOITE, prazo=-1) == ([], {"MU": "prazo da rodada"})


def test_so_acrescenta_nunca_troca(tmp_path):
    a = re_.linha("MU", _p(), tela.estudo.avaliar(_p()), "v1")
    assert re_.acrescentar(tmp_path, [a]) == 1
    antes = (tmp_path / "2026-12.csv").read_text(encoding="utf-8")
    assert re_.acrescentar(tmp_path, [{**a, "preco": 1}, {**a, "ticker": "PETR4.SA"}, {**a, "pregao": "2027-01-04"}]) == 2
    depois = (tmp_path / "2026-12.csv").read_text(encoding="utf-8")
    assert depois.startswith(antes) and depois.count("pregao") == 1 and len(depois.splitlines()) == 3
    assert (tmp_path / "2027-01.csv").exists()


def test_coluna_diferente_para_sem_gravar(tmp_path):
    (tmp_path / "2026-12.csv").write_text("pregao,ticker\n2026-12-22,MU\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        re_.acrescentar(tmp_path, [re_.linha("MU", _p(), tela.estudo.avaliar(_p()), "v1")])
    assert (tmp_path / "2026-12.csv").read_text(encoding="utf-8") == "pregao,ticker\n2026-12-22,MU\n"


def test_relatorio():
    linhas, fora = re_.ler(["MU"], _app({"MU": _p()}), NOITE)
    t = re_.relatorio(2, linhas, 1, {**fora, "X": "erro"})
    assert "duas 1" in t and "2026-12-23 (1)" in t and "X (erro)" in t


def test_linhas_com_ressalva_ficam_no_arquivo_mas_fora_do_teste_das_regras(tmp_path):
    x = re_.linha("MU", _p(), tela.estudo.avaliar(_p()), "v1")
    todas = [{**x, "pregao": dia, "ticker": t} for dia in ("2026-12-23", "2026-12-28", "2026-12-29") for t in ("MU", "MOTV3.SA")]
    assert re_.acrescentar(tmp_path, todas) == 6
    lidas = {(y["pregao"], y["ticker"]) for y in re_.linhas_confiaveis(tmp_path)}
    assert lidas == {(y["pregao"], y["ticker"]) for y in todas} - {("2026-12-28", "MOTV3.SA")}
