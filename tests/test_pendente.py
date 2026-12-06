from __future__ import annotations

import pytest

from utils import pendente


@pytest.fixture(autouse=True)
def _pasta_isolada(tmp_path, monkeypatch):
    monkeypatch.setattr(pendente, "PASTA", tmp_path)
    yield


def _campos_ok():
    return {
        "trimestres": [
            {"tri": "3T26", "valor": 1091600000.0, "unidade": "US$",
             "fonte": "Nu Holdings, 6-K 3T26", "link": "https://www.sec.gov/exemplo", "pagina": "p. 5"},
        ]
    }


def test_estagiar_recusa_sem_fonte():
    campos = {"trimestres": [{"tri": "4T25", "valor": 10.0}]}
    with pytest.raises(ValueError, match="falta 'fonte'"):
        pendente.estagiar("DEMO99", tipo="banco_us_moeda_estrangeira", destino=["dados_usd.json"], campos=campos)


def test_estagiar_recusa_mistura_moeda_no_arquivo_rs():
    campos = _campos_ok()
    with pytest.raises(ValueError, match="destino não pode ser"):
        pendente.estagiar("DEMO99", tipo="banco_us_moeda_estrangeira", destino=["dados_fixos.json"],
                           campos=campos, moeda_resultado="USD", moeda_cotacao="BRL")


def test_fluxo_completo_estagiar_mensagem_aprovar():
    campos = _campos_ok()
    r = pendente.estagiar(
        "DEMO99", tipo="banco_us_moeda_estrangeira", destino=["dados_usd.json", "banco_usd.json"],
        campos=campos, moeda_resultado="USD", moeda_cotacao="BRL",
        pendencias=["falta 4T25 e 1T26 para fechar TTM"],
    )
    assert r["status"] == "pendente_revisao"
    assert r["trava_moeda"] is True
    assert "DEMO99" in pendente.listar()

    msg = pendente.mensagem_revisao("DEMO99")
    assert "DEMO99 pronto para revisar" in msg
    assert "Dados indisponíveis" in msg
    assert "falta 4T25 e 1T26" in msg
    assert 'Responda "aprovar" ou "rejeitar"' in msg

    aprovado = pendente.aprovar("DEMO99")
    assert aprovado["campos"] == campos
    assert pendente.carregar("DEMO99") is None
    assert "DEMO99" not in pendente.listar()


def test_rejeitar_remove_rascunho():
    pendente.estagiar("DEMO99", tipo="outro", destino=["dados_fixos.json"], campos=_campos_ok() and {
        "campo": {"valor": 1.0, "fonte": "x", "link": "https://cvm.gov.br/x", "pagina": "p. 1"}
    })
    pendente.rejeitar("DEMO99", motivo="valor não bate com o documento")
    assert pendente.carregar("DEMO99") is None
