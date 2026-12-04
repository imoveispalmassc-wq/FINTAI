"""Bloco "Banco - Biblioteca" (utils/banco_biblioteca.py): Alerta + Cards e os 6 indicadores sem
inadimplência, lendo SÓ utils/biblioteca.json - independente do Bloco Banco (utils/banco.py,
banco.json) e do Selo de Fundamentos.

Os valores numéricos abaixo são FICTÍCIOS de propósito (só exercitam a lógica de tendência/
mostrar-esconder) - nunca devem ser copiados para utils/biblioteca.json."""
import datetime as dt

from utils.banco_biblioteca import (INDICADORES_GRUPO2, montar_alerta,
                                    montar_banco_biblioteca)

INFO_BANCO = {"sector": "Financial Services", "industry": "Banks - Regional"}
INFO_PETR4 = {"sector": "Energy", "industry": "Oil & Gas Integrated"}
HOJE = dt.date(2026, 12, 4)

FONTE = {"fonte": "Análise do Desempenho 3T26", "link": "https://www.rad.cvm.gov.br/doc.pdf", "pagina": "p. 10",
        "data_hora": "04/12/2026 10:00"}


def _ponto(tri, valor, pagina=None):
    """1 ponto da série com fonte/link/página PRÓPRIOS (cada trimestre vem de um release
    diferente - decisão do usuário, 04/12/2026, Etapa 1 parte de dados)."""
    return {"valor": valor, "fonte": f"Análise do Desempenho {tri}",
            "link": f"https://www.rad.cvm.gov.br/doc_{tri}.pdf", "pagina": pagina or f"p. 10 ({tri})"}


def _serie_caindo(periodo="3T26"):
    return {"serie": {"4T25": _ponto("4T25", 10.0), "1T26": _ponto("1T26", 9.5),
                      "2T26": _ponto("2T26", 7.0), "3T26": _ponto("3T26", 6.0)}, "periodoAtual": periodo}


def _serie_subindo():
    return {"serie": {"4T25": _ponto("4T25", 6.0), "1T26": _ponto("1T26", 7.0),
                      "2T26": _ponto("2T26", 9.5), "3T26": _ponto("3T26", 10.0)}, "periodoAtual": "3T26"}


def _dados(**campos):
    return {"BBAS3": {chave: {**FONTE, "valor": valor} for chave, valor in campos.items()}}


def test_nao_banco_nunca_mostra_nenhum_dos_2_blocos():
    dados = _dados(banco_inadimplencia_90d={"valor": 7.0, "periodo": "3T26"})
    assert montar_alerta("PETR4", "Petrobras", INFO_PETR4, HOJE, dados) is None
    assert montar_banco_biblioteca("PETR4", INFO_PETR4, HOJE, dados) is None


def test_sem_nenhum_dado_na_biblioteca_bloco_alerta_nao_aparece():
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, {}) is None


def test_inadimplencia_sempre_mostra_quando_tem_fonte_completa():
    dados = _dados(banco_inadimplencia_90d={"valor": 6.92, "periodo": "3T26"})
    alerta = montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados)
    assert alerta is not None
    assert alerta["nomeBanco"] == "Banco do Brasil"
    card = alerta["cards"][0]
    assert card["titulo"] == "Inadimplência 90 dias - 6,92% (3T26)"
    assert card["linhaAlerta"] == "Inadimplência alta (6,92%)"
    assert "Inadimplência alta: mais clientes deixando de pagar" in card["texto"]
    assert card["fontes"] == [{"trimestre": "3T26", "fonte": FONTE["fonte"], "link": FONTE["link"], "pagina": FONTE["pagina"]}]


def test_lucro_caindo_mostra_card_com_variacao():
    dados = _dados(banco_lucro_trimestral=_serie_caindo_lucro())
    alerta = montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados)
    card = alerta["cards"][0]
    assert "Lucro -" in card["titulo"]
    assert "4T25" in card["titulo"] and "3T26" in card["titulo"]
    assert card["linhaAlerta"].startswith("Lucro em queda")
    # a queda é 2 trimestres mais recentes vs 2 anteriores (mesma conta de _tendencia/"caindo"),
    # nunca trimestre-contra-trimestre-anterior isolado (bug achado em produção com SANB11: 2T26
    # 2,67 bi -> 3T26 2,83 bi SUBIU, mas o texto antigo dizia "redução" mesmo assim)
    assert "queda de 37,6% nos 2 trimestres mais recentes em relação aos 2 anteriores" in card["texto"]
    assert [f["trimestre"] for f in card["fontes"]] == ["4T25", "1T26", "2T26", "3T26"]
    assert card["fontes"][0]["link"] != card["fontes"][-1]["link"]  # cada trimestre com seu próprio link


def test_lucro_ultimo_trimestre_sobe_mas_2x2_cai_nunca_diz_reducao_isolada():
    # caso real do SANB11 (4T25=4,02bi, 1T26=3,73bi, 2T26=2,67bi, 3T26=2,83bi): o ÚLTIMO trimestre
    # SOBE em relação ao anterior (2,83 > 2,67), mas a soma dos 2 mais recentes ainda é menor que a
    # soma dos 2 anteriores - então o alerta deve aparecer (queda real pela conta 2x2), mas o texto
    # nunca pode insinuar queda trimestre-contra-trimestre-anterior isolada, que seria falsa.
    serie = {"serie": {"4T25": _ponto("4T25", 4_023_000_000.0), "1T26": _ponto("1T26", 3_725_000_000.0),
                      "2T26": _ponto("2T26", 2_667_000_000.0), "3T26": _ponto("3T26", 2_833_000_000.0)},
            "periodoAtual": "3T26"}
    dados = _dados(banco_lucro_trimestral=serie)
    alerta = montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados)
    card = alerta["cards"][0]
    assert card["linhaAlerta"].startswith("Lucro em queda")
    assert "nos 2 trimestres mais recentes em relação aos 2 anteriores" in card["texto"]
    assert "trimestre anterior" not in card["texto"]  # nunca a comparação isolada (seria enganosa aqui)
    assert "redução" not in card["texto"]  # "redução" sem contexto também seria ambíguo


def _serie_caindo_lucro():
    return {"serie": {"4T25": _ponto("4T25", 8_060_000_000.0), "1T26": _ponto("1T26", 7_000_000_000.0),
                      "2T26": _ponto("2T26", 5_000_000_000.0), "3T26": _ponto("3T26", 4_390_000_000.0)},
           "periodoAtual": "3T26"}


def test_lucro_subindo_nao_mostra_card():
    dados = _dados(banco_lucro_trimestral=_serie_subindo())
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados) is None


def test_lucro_com_menos_de_4_trimestres_nao_mostra_card_nunca_inventa():
    serie = {"serie": {"2T26": _ponto("2T26", 5.0), "3T26": _ponto("3T26", 4.0)}, "periodoAtual": "3T26"}
    dados = _dados(banco_lucro_trimestral=serie)
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados) is None


# ---------------- _eh_banco_ou_tem_inadimplencia (04/12/2026, bug de produção: info vazio do Yahoo
# no Streamlit Cloud não pode derrubar o bloco "Alerta" de um banco de verdade) ----------------

def test_bbdc4_info_vazio_mas_biblioteca_tem_registro_completo_mostra_alerta():
    dados = {"BBDC4": {"banco_inadimplencia_90d": {**FONTE, "valor": {"valor": 4.6, "periodo": "3T26"}}}}
    alerta = montar_alerta("BBDC4", "Bradesco", {}, HOJE, dados)
    assert alerta is not None
    assert alerta["cards"][0]["linhaAlerta"] == "Inadimplência alta (4,60%)"


def test_bbdc4_info_vazio_e_sem_registro_na_biblioteca_nao_mostra_alerta():
    assert montar_alerta("BBDC4", "Bradesco", {}, HOJE, {}) is None


def test_serie_com_1_trimestre_sem_fonte_propria_nao_mostra_card():
    """Regra 2: cada trimestre precisa do link/página PRÓPRIO - um 3T26 sem fonte não pode usar a
    fonte de outro trimestre como fallback, mesmo com os outros 3 completos."""
    serie = _serie_caindo_lucro()
    serie["serie"]["3T26"] = {"valor": 4_390_000_000.0}  # sem fonte/link/pagina
    dados = _dados(banco_lucro_trimestral=serie)
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados) is None


def test_serie_formato_antigo_numero_solto_e_tratada_como_sem_fonte():
    """Compatibilidade: série salva no formato antigo (número solto, sem fonte por trimestre)
    nunca inventa um link - o ponto some, igual a um trimestre sem fonte nenhuma."""
    serie = {"serie": {"4T25": 10.0, "1T26": 9.5, "2T26": 7.0, "3T26": 6.0}, "periodoAtual": "3T26"}
    dados = _dados(banco_roe=serie)
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados) is None


def test_roe_caindo_mostra_card_comparando_primeiro_e_ultimo_trimestre():
    dados = _dados(banco_roe=_serie_caindo())
    alerta = montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados)
    card = alerta["cards"][0]
    assert card["titulo"] == "ROE - 6,0% (3T26)"
    assert "abaixo dos 10,0% do 4T25" in card["texto"]


def test_dividendo_reduzido_mostra_card():
    dados = _dados(banco_dividendo_por_acao=_serie_caindo())
    alerta = montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados)
    card = alerta["cards"][0]
    assert card["titulo"].startswith("Dividendo -")
    assert card["linhaAlerta"] == "Dividendo reduzido (R$ 6,00)"


def test_so_os_criterios_ruins_aparecem_juntos():
    dados = _dados(banco_inadimplencia_90d={"valor": 6.92, "periodo": "3T26"},
                   banco_lucro_trimestral=_serie_subindo(),  # bom - não deve aparecer
                   banco_roe=_serie_caindo())
    alerta = montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados)
    titulos = [c["titulo"] for c in alerta["cards"]]
    assert any(t.startswith("Inadimplência") for t in titulos)
    assert any(t.startswith("ROE") for t in titulos)
    assert not any(t.startswith("Lucro") for t in titulos)


def test_registro_sem_link_ou_pagina_nunca_aparece():
    dados = {"BBAS3": {"banco_inadimplencia_90d": {
        "fonte": "Análise do Desempenho", "valor": {"valor": 6.92, "periodo": "3T26"}, "data_hora": "04/12/2026 10:00"}}}
    # sem "link" nem "pagina" -> _fonte_completa reprova
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados) is None


def test_dado_desatualizado_mais_de_120_dias_nao_aparece():
    velho = {**FONTE, "data_hora": "01/01/2026 10:00", "valor": {"valor": 6.92, "periodo": "1T26"}}
    dados = {"BBAS3": {"banco_inadimplencia_90d": velho}}
    assert montar_alerta("BBAS3", "Banco do Brasil", INFO_BANCO, HOJE, dados) is None


# ---------------- Banco - Biblioteca (Grupo 2: 6 indicadores sem inadimplência) ----------------

def test_grupo2_nao_banco_nunca_mostra():
    dados = {"BBAS3": {c: {**FONTE, "valor": {"valor": 1.0}} for c, _ in INDICADORES_GRUPO2}}
    assert montar_banco_biblioteca("PETR4", INFO_PETR4, HOJE, dados) is None


def test_grupo2_sem_nenhum_indicador_bloco_nao_aparece():
    assert montar_banco_biblioteca("BBAS3", INFO_BANCO, HOJE, {}) is None


def test_grupo2_todos_os_6_na_ordem_fixa():
    dados = {"BBAS3": {c: {**FONTE, "valor": {"valor": float(i), "unidade": "%", "periodo": "3T26"}}
                      for i, (c, _) in enumerate(INDICADORES_GRUPO2)}}
    bloco = montar_banco_biblioteca("BBAS3", INFO_BANCO, HOJE, dados)
    assert [l["chave"] for l in bloco["linhas"]] == [c for c, _ in INDICADORES_GRUPO2]
    assert bloco["linhas"][0]["rotulo"] == "Custo do crédito"


def test_grupo2_indicador_sem_fonte_some_outros_continuam():
    dados = {"BBAS3": {
        "banco_custo_credito": {"valor": {"valor": 1.0}},  # sem fonte/link/pagina -> some
        "banco_cobertura": {**FONTE, "valor": {"valor": 2.0, "unidade": "%", "periodo": "3T26"}},
    }}
    bloco = montar_banco_biblioteca("BBAS3", INFO_BANCO, HOJE, dados)
    assert [l["chave"] for l in bloco["linhas"]] == ["banco_cobertura"]


def test_grupo2_nunca_mistura_com_inadimplencia():
    assert "banco_inadimplencia_90d" not in [c for c, _ in INDICADORES_GRUPO2]
