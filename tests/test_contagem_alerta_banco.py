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
import datetime as dt

import utils.banco as banco
import utils.banco_biblioteca as bb
from tela.dados import _alerta_bancario, _tendencia_detalhe

INFO_BANCO = {"industry": "Banks - Regional"}
INFO_NAO_BANCO = {"industry": "Oil & Gas Integrated"}


def test_bbdc4_tem_1_inadimplencia_sem_duplicar_metrica_e_1_aba_banco():
    """3ª revisão (05/12/2026, decisão travada do usuário: "bloco único, sem duplicar"): a
    Inadimplência agora é o PRIMEIRO item de `motivos`/`cards` (lucro/ROE/dividendo
    subindo, com valores fixos aqui, então `bancoAlerta` é None e ela é o único item) - aparece 1x só,
    nunca duplicada."""
    fonte = {"fonte": "f", "link": "https://x", "pagina": "p"}
    lucro = {t: {**fonte, "valor": v} for t, v in zip(("4T25", "1T26", "2T26", "3T26"), (6.5e9, 6.8e9, 7.0e9, 7.109e9))}
    dados = {"BBDC4": {"banco_inadimplencia_90d": {**fonte, "data_hora": "04/12/2026 00:00", "valor": {"valor": 4.6, "periodo": "3T26"}},
                       "banco_lucro_trimestral": {**fonte, "data_hora": "04/12/2026 00:00", "valor": {"serie": lucro}}}}
    banco_alerta = bb.montar_alerta("BBDC4", "Bradesco", None, dt.date(2026, 12, 4), dados)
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
    assert A["subtexto"] == "Lucro, ROE e dividendo: 3 de 3 em alerta. A inadimplência ainda não tem 4 trimestres para comparar."
    assert A["inadimplencia"]["linha"] == "Inadimplência >90 dias: 6,08%"      # sem histórico: só o valor, nunca "alta"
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


def _com_serie(serie, *motivos):
    """Banco com os 4 trimestres de inadimplência (4T25 a 3T26) e os fundamentos em queda pedidos."""
    pts = [{"tri": q, "valor": v} for q, v in zip(("4T25", "1T26", "2T26", "3T26"), serie)]
    prova = _tendencia_detalhe([{"label": f"{i}T", "valor": v} for i, v in enumerate((9.0, 8.0, 7.0, 6.0))])
    selo = {"nivel": None, "titulo": None, "subtexto": None, "motivos": list(motivos),
            "prova": {"lucro": prova, "roe": prova, "dividendo": prova, "lucroPorAcao": False},
            "inadimplencia": {"valor": serie[-1], "periodo": "3T26", "fonte": "f", "link": "https://x", "pagina": "p", "pontos": pts}}
    A = _alerta_bancario(selo, None, nome_banco="Banco")
    return A, (A["nivel"], A["titulo"], A["subtexto"], A["cards"][0]["cor"], A["motivos"][0]["resumoLinha"])


def test_inadimplencia_em_alta_conta_como_primeiro_alerta():
    """Pedido do usuário (25/12/2026): "para bancos a inadimplência é o primeiro alerta de todos", contando quando sobe (5% ou mais, média
    dos 2 últimos trimestres sobre a dos 2 anteriores). Séries oficiais de cada banco."""
    A, visto = _com_serie((5.17, 5.05, 5.61, 6.08), "Lucro em queda", "ROE em queda", "Dividendo reduzido")       # BBAS3
    assert visto == (3, "Fundamentos em alerta", "4 de 4 em alerta", "vermelho", "Inadimplência em alta (6,08%)")
    assert A["fundamentosEmAlerta"] == 3 and "14,4% acima da dos 2 anteriores" in A["cards"][0]["texto"]
    A, visto = _com_serie((4.1, 4.2, 4.3, 4.6))                                                                  # BBDC4
    assert visto == (1, "Observar: Inadimplência em alta (4,60%)", "1 de 4 em alerta", "amarelo", "Inadimplência em alta (4,60%)")
    assert A["fundamentosEmAlerta"] == 0                                                                         # o Estudo não muda
    assert _com_serie((1.9, 1.9, 1.9, 2.0), "ROE em queda")[1] == (                                              # ITUB4
        1, "Observar: ROE em queda", "1 de 4 em alerta", "amarelo", "Inadimplência estável (2,00%)")
    assert _com_serie((3.7, 3.3, 3.3, 3.4), "Lucro em queda", "ROE em queda")[1][2:] == (                        # SANB11
        "2 de 4 em alerta", "laranja", "Inadimplência estável (3,40%)")
    assert _com_serie((4.18, 4.81, 4.62, 4.74))[1][:2] == (None, "Inadimplência estável (4,74%)")                # BRSR6: 4,1%, abaixo do limite
    assert _com_serie((5.0, 5.0, 4.0, 4.0))[1][4] == "Inadimplência em queda (4,00%)"


def test_estudo_nao_conta_a_inadimplencia():
    from tela.estudo import crescimento
    p = {"lpa": 2.0, "semReceita": True, "lynch": {"lucroTrimestre": 10.0}, "alertaBancario": _com_serie((4.1, 4.2, 4.3, 4.6))[0]}
    assert crescimento(p)[0] is True
    assert crescimento({**p, "alertaBancario": _com_serie((4.1, 4.2, 4.3, 4.6), "ROE em queda")[0]})[0] is False
