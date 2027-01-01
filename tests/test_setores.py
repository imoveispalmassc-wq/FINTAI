"""Quadro "Mesmo setor" (01/01/2027, pedido do usuário)."""
import json
from pathlib import Path

from utils import setores


def _linha(pl="", lpa="1", lucro="", receita="", pregao="2026-12-30"):
    return {"pl": pl, "lpa_12m": lpa, "lucro_tri_pct": lucro, "receita_tri_pct": receita, "pregao": pregao}


def test_grupos_sem_repeticao_e_com_nome():
    d = json.loads((Path(setores.__file__).parent / "setores.json").read_text(encoding="utf-8"))
    for pais in ("brasil", "eua"):
        acoes = [a for g in d[pais].values() for a in g]
        assert len(acoes) == len(set(acoes)) and all(d["nomes"].get(a) for a in acoes)
        assert all(len(g) > 1 for g in d[pais].values())


def test_uma_acao_por_empresa_e_bolsa_separada():
    nome, outras = setores.grupo("BBDC3.SA")
    assert nome == "Bancos" and "BBDC4.SA" not in outras and "ITUB4.SA" in outras and "BPAC11.SA" in outras and "BPAC3.SA" not in outras
    assert "AMD" in setores.grupo("NVDA")[1] and setores.grupo("WEGE3.SA") is None and setores.grupo("PETR4") is None


def test_quadro_usa_a_tela_para_a_aberta_e_o_registro_para_as_outras():
    dados = {"pl": 3.84, "lpa": 10.9, "lynch": {"lucroTrimestre": 21.5, "receitaTrimestre": 32.4}}
    salvas = {"PRIO3.SA": _linha("8.5", "7", "655.96", "134.85"), "BRAV3.SA": _linha("", "-0.47", "-228.98", "", "2026-12-29")}
    q = setores.quadro("PETR4.SA", dados, salvas)
    assert [x["ticker"] for x in q["linhas"]] == ["PETR4.SA", "PRIO3.SA", "BRAV3.SA"] and q["dia"] == "2026-12-29"
    tela = setores.em_html(q)
    assert "+ de 300%" in tela and "655" not in tela and "228" not in tela and tela.count(">prejuízo<") == 2 and "sem base para comparar" in tela and "29/12/2026" in tela
    assert not any(p in tela.lower() for p in ("comprar", "melhores", "barata", "cara<"))
    assert setores.quadro("PETR4.SA", dados, {}) is None and setores.quadro("WEGE3.SA", dados, salvas) is None


def test_banco_sem_receita_e_no_maximo_quatro_outras():
    salvas = {f"{t}.SA": _linha("9", "4", "8", "13") for t in ("BBDC4", "BBAS3", "SANB11", "BPAC11", "ABCB4")}
    q = setores.quadro("ITUB4.SA", {"pl": 9, "lpa": 4, "lynch": {"lucroTrimestre": 0.01, "receitaTrimestre": 13}}, salvas)
    assert q["colunas"] == ["pl", "lucro"] and len(q["linhas"]) == 5 and ">0,0%<" in setores.em_html(q) and "sem base" not in setores.em_html(q)
    del salvas["BBAS3.SA"]
    assert [x["ticker"] for x in setores.quadro("ITUB4.SA", {}, salvas)["linhas"]][-1] == "ABCB4.SA"        # sem número gravado, entra a seguinte
