"""Bloco "Banco" (utils/banco.py): só para banco, só com fonte oficial + página, contábil principal.

Os valores numéricos abaixo são FICTÍCIOS de propósito (só exercitam a lógica de mostrar/esconder
linha) - não são dados do Banco do Brasil e nunca devem ser copiados para utils/banco.json."""
import json
from pathlib import Path

from utils.banco import INDICADORES, bloco_banco, eh_banco, linha_valida, montar_bloco

INFO_BBAS3 = {"sector": "Financial Services", "industry": "Banks - Regional"}   # forma do Yahoo
INFO_PETR4 = {"sector": "Energy", "industry": "Oil & Gas Integrated"}
INFO_B3SA3 = {"sector": "Financial Services", "industry": "Financial Data & Stock Exchanges"}

RI_BB = ["bb.com.br", "mziq.com"]
LINK_RI = "https://ri.bb.com.br/documento-ficticio.pdf"


def _linha(valor=1.0, **extra):
    return {"valor": valor, "unidade": "%", "periodo": "3T26", "fonte": "Documento de teste",
            "link": LINK_RI, "pagina": "p. 1", **extra}


def test_eh_banco_pelo_setor_do_yahoo():
    assert eh_banco(INFO_BBAS3)
    assert eh_banco({"industry": "Banks—Diversified"})
    assert eh_banco({"industryKey": "banks-regional"})
    assert not eh_banco(INFO_PETR4)
    assert not eh_banco(INFO_B3SA3)        # financeiro, mas não é banco
    assert not eh_banco({})
    assert not eh_banco(None)


def test_petr4_nao_mostra_bloco_de_banco():
    assert bloco_banco("PETR4", INFO_PETR4, dados={"PETR4": {"indicadores": {"basileia": _linha()}}}) is None


def test_bbas3_sem_dado_com_fonte_mostra_bloco_vazio_nunca_numero():
    b = bloco_banco("BBAS3", INFO_BBAS3, dados={})
    assert b == {"linhas": []}


def test_bbas3_linhas_na_ordem_fixa():
    inds = {chave: _linha(float(i)) for i, (chave, _) in enumerate(reversed(INDICADORES))}
    b = bloco_banco("BBAS3", INFO_BBAS3, dados={"BBAS3": {"ri": RI_BB, "indicadores": inds}})
    assert [l["chave"] for l in b["linhas"]] == [c for c, _ in INDICADORES]
    assert [l["rotulo"] for l in b["linhas"]][:3] == ["Inadimplência 90 dias", "PDD / Provisão", "Custo do crédito"]


def test_banco_investimento_sem_inadimplencia_mas_com_basileia_mostra_bloco():
    # BPAC11 (banco de investimento, 05/12/2026): nunca reporta inadimplência/PDD no formato de
    # varejo, só Basileia/Capital Principal/Carteira de crédito. O gate não pode exigir
    # especificamente inadimplência - qualquer indicador completo do bloco já basta.
    dados = {"BPAC11": {"ri": ["btgpactual.com"],
                         "indicadores": {"basileia": _linha(link="https://ri.btgpactual.com/doc-ficticio")}}}
    b = bloco_banco("BPAC11", info=None, dados=dados)
    assert b is not None
    assert [l["chave"] for l in b["linhas"]] == ["basileia"]


def test_ticker_sem_industria_e_sem_nenhum_indicador_valido_nao_mostra_bloco():
    assert bloco_banco("XPTO9", info=None, dados={"XPTO9": {"ri": [], "indicadores": {}}}) is None
    assert bloco_banco("XPTO9", info=None, dados={}) is None


def test_bloco_le_indicadores_sem_wrapper_indicadores():
    # robô de banco automático (fetch_banco.py) gravou o registro do SANB11 sem o wrapper
    # "indicadores" (bug achado em produção depois do PR #138: valores com fonte+link+página
    # corretos em banco.json, mas a seção Banco aparecia vazia porque montar_bloco só lia
    # reg["indicadores"]). montar_bloco tem que aceitar os 2 formatos.
    inds = {chave: _linha(float(i), link="https://www.rad.cvm.gov.br/doc-ficticio")
            for i, (chave, _) in enumerate(INDICADORES)}
    b = bloco_banco("SANB11", {"industry": "Banks—Regional"}, dados={"SANB11": inds})
    assert [l["chave"] for l in b["linhas"]] == [c for c, _ in INDICADORES]


def test_linha_sem_fonte_link_ou_pagina_some():
    assert not linha_valida(_linha(fonte=""), RI_BB)
    assert not linha_valida(_linha(pagina=""), RI_BB)
    assert not linha_valida(_linha(link=""), RI_BB)
    assert not linha_valida(_linha(valor=None), RI_BB)
    assert not linha_valida(_linha(valor="3,5"), RI_BB)          # texto não é número
    assert linha_valida(_linha(), RI_BB)


def test_link_so_de_dominio_oficial():
    assert linha_valida(_linha(link="https://www.sec.gov/Archives/x.htm"), [])
    assert linha_valida(_linha(link="https://www.rad.cvm.gov.br/x"), [])
    assert linha_valida(_linha(link="https://www.b3.com.br/x"), [])
    assert not linha_valida(_linha(link="https://www.investing.com/x"), RI_BB)   # agregador
    assert not linha_valida(_linha(link="https://noticia.com/bb.com.br"), RI_BB)  # domínio falso
    assert not linha_valida(_linha(link="http://ri.bb.com.br/x"), RI_BB)         # sem https
    assert not linha_valida(_linha(), [])                    # RI não cadastrado p/ o ticker


def test_contabil_principal_ajustado_so_a_parte():
    so_ajustado = {"basileia": {**_linha(), "valor": None, "valor_ajustado": 2.0}}
    assert montar_bloco({"ri": RI_BB, "indicadores": so_ajustado})["linhas"] == []
    ambos = {"basileia": _linha(1.0, valor_ajustado=2.0)}
    linha = montar_bloco({"ri": RI_BB, "indicadores": ambos})["linhas"][0]
    assert linha["valor"] == 1.0 and linha["valorAjustado"] == 2.0


def test_segmentos_da_carteira_so_com_nome_e_valor():
    reg = {"ri": RI_BB, "indicadores": {"carteira_credito": _linha(100.0, unidade="R$", segmentos=[
        {"nome": "Segmento A", "valor": 60.0}, {"nome": "", "valor": 10.0}, {"nome": "Segmento B", "valor": None}])}}
    linha = montar_bloco(reg)["linhas"][0]
    assert linha["segmentos"] == [{"nome": "Segmento A", "valor": 60.0}]


def test_banco_json_versionado_nao_tem_linha_sem_fonte():
    """Trava para o arquivo real: tudo que estiver gravado em utils/banco.json precisa passar na
    validação (senão é um número sem fonte esperando para aparecer)."""
    base = json.loads((Path(__file__).parent.parent / "utils" / "banco.json").read_text(encoding="utf-8"))
    for ticker, reg in base.items():
        for chave, r in (reg.get("indicadores") or {}).items():
            assert linha_valida(r, reg.get("ri") or []), f"{ticker}.{chave} sem fonte oficial completa"


def test_banco_json_bbdc4_6_campos_batem_com_biblioteca_mesma_fonte():
    """Correção (04/12/2026, pedido do usuário): os 6 campos de BBDC4 vêm de biblioteca.json
    (CVM, 3T26) - valor E fonte/link/página espelham o registro de lá, sem manter 2 citações
    diferentes pro mesmo dado. Os números que o usuário tinha passado antes (1,26 tri / 23,12 bi /
    13,50% / 10,60%) não têm fonte em nenhum JSON e foram descartados."""
    base = json.loads((Path(__file__).parent.parent / "utils" / "banco.json").read_text(encoding="utf-8"))
    biblioteca = json.loads((Path(__file__).parent.parent / "utils" / "biblioteca.json").read_text(encoding="utf-8"))
    ind = base["BBDC4"]["indicadores"]
    bib = biblioteca["BBDC4"]
    pares = [
        ("custo_credito", "banco_custo_credito"),
        ("indice_cobertura", "banco_cobertura"),
        ("carteira_credito", "banco_carteira_credito"),
        ("margem_financeira", "banco_margem_financeira"),
        ("basileia", "banco_basileia"),
        ("capital_principal", "banco_capital_principal"),
    ]
    for chave_banco, chave_biblioteca in pares:
        linha = ind[chave_banco]
        reg = bib[chave_biblioteca]
        if linha["periodo"] != "3T26":           # o robô já trouxe um trimestre mais novo para a aba
            continue
        assert linha["valor"] == reg["valor"]["valor"], chave_banco
        assert linha["fonte"] == reg["fonte"], chave_banco
        assert linha["link"] == reg["link"], chave_banco
        assert linha["pagina"] == reg["pagina"], chave_banco


def test_banco_json_bbas3_cobertura_carteira_margem_batem_com_biblioteca():
    base = json.loads((Path(__file__).parent.parent / "utils" / "banco.json").read_text(encoding="utf-8"))
    ind = base["BBAS3"]["indicadores"]
    if any(ind[c]["periodo"] != "3T26" for c in ("indice_cobertura", "carteira_credito", "margem_financeira")):
        return                                   # os números abaixo são os do 3T26
    assert ind["indice_cobertura"]["valor"] == 137.76
    assert ind["carteira_credito"]["valor"] == 1_306_664_000_000
    assert ind["carteira_credito"]["exibir_como"] == "R$ 1,31 tri"
    assert ind["margem_financeira"]["valor"] == 25_982_000_000
    assert ind["margem_financeira"]["exibir_como"] == "R$ 25,98 bi"
