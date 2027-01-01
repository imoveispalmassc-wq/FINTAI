"""Quadro "Mesmo setor" (01/01/2027, pedido do usuário)."""
import datetime as dt
import json
from pathlib import Path

from utils import setores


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


def _r(passa=1, cresce=10.0, pl=10.0, dy=0.0, brasil=True, alerta=False, ressalva=False, **troca):
    return {"pregao": "2026-12-30", "ordem": {"antes": (-passa, ressalva, alerta, False), "brasil": brasil, "cresce": cresce, "pl": pl, "dy": dy}, "passa": passa,
            "sem_dado": False, "ressalva": ressalva, "pl": pl, "prejuizo": False, "lucro": cresce, "limpo": True, "perda": False, "voltou": False, "receita": cresce, **troca}


def test_classifica_pelas_regras_do_estudo():
    """Pedido do usuário: a classificação segue as nossas regras, e não uma ordem fixa."""
    from tela.estudo import ordenar
    salvas = {"PRIO3.SA": _r(cresce=134.9, pl=8.8, voltou=True, lucro=None), "BRAV3.SA": _r(0, pl=None, prejuizo=True, perda=True, lucro=None, limpo=False)}
    aberta = _r(cresce=32.4, pl=3.8, dy=12.2)
    q = setores.quadro("PETR4.SA", aberta, salvas)
    assert [x["ticker"] for x in q["linhas"]] == ordenar({t: x["ordem"] for t, x in {"PETR4.SA": aberta, **salvas}.items()}) and q["linhas"][-1]["ticker"] == "BRAV3.SA"
    tela = setores.em_html(q)
    assert "P/L real" in tela and "Lucro limpo" in tela and "saiu do<br>prejuízo" in tela and tela.count(">prejuízo<") == 3 and "30/12/2026" in tela
    assert "lucro oficial: BRAV3." in tela and "regras do Estudo FINTAI" in tela
    assert not any(p in tela.lower() for p in ("comprar", "melhor", "barata"))
    assert setores.quadro("PETR4.SA", aberta, {}) is None and setores.quadro("WEGE3.SA", aberta, salvas) is None


def test_a_aberta_aparece_mesmo_fora_das_primeiras_e_banco_sem_receita():
    bancos = {f"{t}.SA": _r(2) for t in ("ITUB4", "BBDC4", "SANB11", "BPAC11", "ABCB4")}
    q = setores.quadro("BBAS3.SA", _r(0, alerta=True, lucro=6900), bancos)
    assert len(q["linhas"]) == 5 and q["linhas"][-1]["ticker"] == "BBAS3.SA" and q["linhas"][-1]["lugar"] == 6 == q["total"]
    assert q["colunas"] == ["pl", "lucro"] and "+ de 300%" in setores.em_html(q) and "6.900" not in setores.em_html(q)


def test_resumo_usa_pl_real_e_lucro_limpo():
    import tela.estudo
    p = {"ticker": "PRIO3.SA", "lpa": 7.0, "pl": 8.49, "preco": 60.0, "plLimpo": {"pl": 8.84}, "lynch": {"lucroTrimestre": 656.0, "receitaTrimestre": 134.9}}
    x = setores.resumo(p, tela.estudo.avaliar(p), "2026-12-30")
    assert x["pl"] == 8.84 and x["lucro"] == 656.0 and not x["limpo"] and setores.CAMPOS <= set(x)
    p["lynch"]["lucroLimpo"] = {"pct": None, "atual": 5, "antes": -3}
    x = setores.resumo(p, tela.estudo.avaliar(p), "2026-12-30")
    assert x["voltou"] and x["limpo"] and x["lucro"] is None
    volta = setores.conferir(json.loads(json.dumps({"PRIO3.SA": x, "X": {"pregao": "2026-12-30"}})), dt.date(2027, 1, 4))
    assert volta == {"PRIO3.SA": {**x, "ordem": {**x["ordem"], "antes": tuple(x["ordem"]["antes"])}}}
    assert setores.conferir({"PRIO3.SA": x}, dt.date(2027, 1, 20)) == {} and setores.buscar(dt.date(2027, 1, 1), lambda _: None) == {}


def test_robo_grava_e_mantem_quem_nao_foi_lido(tmp_path):
    from utils import registro_estudo
    assert registro_estudo.gravar_setores(tmp_path, [{"ticker": "MU", "setor": None}]) == 0 and not list(tmp_path.iterdir())
    assert registro_estudo.gravar_setores(tmp_path, [{"ticker": "MU", "setor": _r()}]) == 1
    assert registro_estudo.gravar_setores(tmp_path, [{"ticker": "SNDK", "setor": _r(2)}]) == 2
    assert set(setores.buscar(dt.date(2027, 1, 1), lambda _: (tmp_path / "setores.json").read_bytes())) == {"MU", "SNDK"}
