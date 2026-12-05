"""Prova pedida pelo usuário (04/12/2026, padronização do alerta bancário - PR #115): "conta
quantas vezes aparecem" selo / gráfico de Inadimplência / bloco Alerta / aba Banco, pra BBDC4,
BBAS3 e 1 não-banco.

O projeto não roda JS em teste (ver tests/test_layout_banco.py) - cada tela só tem 1 elemento por
peça (#selo-fund-topo, #prova-fundamento-topo, bloco "Alerta - [Nome]", aba "Banco"), todos
alimentados por 1 único dado (`d.alertaBancario`/`d.banco`, ver test_layout_banco.py). Então a
contagem de verdade acontece aqui, na fonte de dado: pra cada ticker, ela confere que o Python
devolve exatamente 1 "pacote" de alerta (ou nenhum) e 1 aba Banco (ou nenhuma) - combinado com os
testes de `test_layout_banco.py` (que provam que cada um só é desenhado 1x no código-fonte), isso
prova a contagem real na tela.
"""
import utils.banco as banco
import utils.banco_biblioteca as bb
from tela.dados import _alerta_bancario, _tendencia_detalhe

INFO_BANCO = {"industry": "Banks - Regional"}
INFO_NAO_BANCO = {"industry": "Oil & Gas Integrated"}


def test_bbdc4_tem_1_inadimplencia_sem_duplicar_metrica_e_1_aba_banco():
    """Decisão travada do usuário (05/12/2026, "apagar de vez" a lógica antiga): a Inadimplência
    não entra mais em `motivos`/`cards` (lucro/ROE/dividendo reais do Bradesco não estão em queda,
    então `bancoAlerta` é None) - ela vive só no campo à parte `A["inadimplencia"]`, sempre
    presente quando há dado, nunca duplicada dentro de motivos/cards."""
    banco_alerta = bb.montar_alerta("BBDC4", "Bradesco", None)
    assert banco_alerta is None
    selo = {"nivel": None, "titulo": None, "motivos": [], "subtexto": None,
           "inadimplencia": {"valor": 4.6, "periodo": "3T26", "afetados": 0, "titulo": None, "cor": None}}
    A = _alerta_bancario(selo, banco_alerta)
    assert A is not None
    assert A["inadimplencia"]["valor"] == 4.6
    chaves = [m["chave"] for m in A["motivos"]]
    assert "inadimplencia" not in chaves
    assert all(c["chave"] != "inadimplencia" for c in A["cards"])
    # 1 aba Banco
    aba = banco.bloco_banco("BBDC4", INFO_BANCO)
    assert aba is not None
    assert len(aba["linhas"]) >= 1


def test_bbas3_tem_1_alerta_sem_metrica_duplicada_e_1_aba_banco():
    banco_alerta = bb.montar_alerta("BBAS3", "Banco do Brasil", None)
    pts = lambda *vs: [{"label": f"{i+1}T25", "valor": v} for i, v in enumerate(vs)]
    lucro_detalhe = _tendencia_detalhe(pts(9.2, 8.6, 7.9, 7.1))
    roe_detalhe = _tendencia_detalhe(pts(19.8, 18.9, 17.6, 16.2))
    dividendo_detalhe = _tendencia_detalhe(pts(0.42, 0.40, 0.37, 0.33))
    selo = {
        "nivel": 2, "titulo": "Fundamentos em alerta", "subtexto": "Preço baixo não significa barato.",
        "motivos": ["Lucro em queda", "ROE em queda", "Dividendo reduzido"],
        "prova": {"lucro": lucro_detalhe, "roe": {**roe_detalhe, "atual": 16.2},
                  "dividendo": dividendo_detalhe, "lucroPorAcao": False},
        "inadimplencia": {"valor": 6.08, "periodo": "3T26", "afetados": 3,
                          "titulo": "Inadimplência afetando 3 fundamentos", "cor": "vermelho"},
    }
    A = _alerta_bancario(selo, banco_alerta)
    assert A is not None
    chaves = [m["chave"] for m in A["motivos"]]
    # cada métrica aparece 1x só, mesmo cobrindo os 2 sistemas (selo + bancoAlerta) ao mesmo tempo;
    # inadimplência nunca entra em motivos/cards - vive só em A["inadimplencia"] (campo à parte)
    for chave in ("lucro", "roe", "dividendo"):
        assert chaves.count(chave) == 1
    assert "inadimplencia" not in chaves
    # 1 bloco "Alerta - Banco do Brasil" com 1 card por motivo (bancoAlerta cobre as 3 métricas)
    assert len(A["cards"]) == 3
    assert {c["chave"] for c in A["cards"]} == {"lucro", "roe", "dividendo"}
    assert A["inadimplencia"] == selo["inadimplencia"]
    # 1 aba Banco
    aba = banco.bloco_banco("BBAS3", INFO_BANCO)
    assert aba is not None


def test_nao_banco_sem_selo_sem_alerta_sem_aba_banco():
    banco_alerta = bb.montar_alerta("PETR4", "Petrobras", INFO_NAO_BANCO)
    assert banco_alerta is None
    A = _alerta_bancario(None, banco_alerta)
    # 0x selo, 0x gráfico de Inadimplência, 0x bloco Alerta
    assert A is None
    # 0x aba Banco
    aba = banco.bloco_banco("PETR4", INFO_NAO_BANCO)
    assert aba is None
