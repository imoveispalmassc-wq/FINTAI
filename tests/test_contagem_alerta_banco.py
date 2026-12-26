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
    """3ª revisão (05/12/2026, decisão travada do usuário: "bloco único, sem duplicar"): a
    Inadimplência agora é o PRIMEIRO item de `motivos`/`cards` (lucro/ROE/dividendo reais do
    Bradesco não estão em queda, então `bancoAlerta` é None e ela é o único item) - aparece 1x só,
    nunca duplicada."""
    banco_alerta = bb.montar_alerta("BBDC4", "Bradesco", None)
    assert banco_alerta is None
    selo = {"nivel": None, "titulo": None, "motivos": [], "subtexto": None,
           "inadimplencia": {"valor": 4.6, "periodo": "3T26", "fonte": "f", "link": "https://x",
                             "pagina": "p", "pontos": None}}
    A = _alerta_bancario(selo, banco_alerta, nome_banco="Bradesco")
    assert A is not None
    assert A["inadimplencia"]["titulo"] == "Inadimplência >90 dias - 4,60% (3T26)"
    chaves = [m["chave"] for m in A["motivos"]]
    assert chaves == ["inadimplencia"] and chaves.count("inadimplencia") == 1
    assert [c["chave"] for c in A["cards"]] == ["inadimplencia"]
    # 1 aba Banco
    aba = banco.bloco_banco("BBDC4", INFO_BANCO)
    assert aba is not None
    assert len(aba["linhas"]) >= 1


def test_bbas3_tem_1_alerta_sem_metrica_duplicada_e_1_aba_banco():
    """Bug real do SANB11, reafirmado aqui com BBAS3 (05/12/2026, 3ª revisão): a contagem da
    escada da Inadimplência usa o total FINAL de fundamentos fundidos (Selo + bancoAlerta), nunca
    só o que o Selo via sozinho - aqui as 3 métricas batem nos 2 sistemas, então afetados=3."""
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
        "inadimplencia": {"valor": 6.08, "periodo": "3T26", "fonte": "f", "link": "https://x",
                          "pagina": "p", "pontos": None},
    }
    A = _alerta_bancario(selo, banco_alerta, nome_banco="Banco do Brasil")
    assert A is not None
    chaves = [m["chave"] for m in A["motivos"]]
    # cada métrica aparece 1x só, mesmo cobrindo os 2 sistemas (selo + bancoAlerta) ao mesmo tempo;
    # inadimplência aparece 1x só, SEMPRE em 1º
    assert chaves[0] == "inadimplencia"
    for chave in ("lucro", "roe", "dividendo"):
        assert chaves.count(chave) == 1
    # 1 bloco "Alerta - Banco do Brasil" com a Inadimplência + 1 card por motivo (4 no total)
    assert len(A["cards"]) == 4
    assert {c["chave"] for c in A["cards"]} == {"inadimplencia", "lucro", "roe", "dividendo"}
    # 3 fundamentos afetados (Selo + bancoAlerta fundidos) -> escada NÍVEL 3, vermelho
    assert A["inadimplencia"]["cor"] == "vermelho"
    # 4 itens na lista, 3 na conta: a frase diz quais são (25/12/2026, pedido do usuário)
    assert A["subtexto"] == "Lucro, ROE e dividendo: 3 de 3 em alerta. A inadimplência não entra nessa conta."
    assert A["inadimplencia"]["linha"] == "Inadimplência afetando 3 fundamentos"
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
