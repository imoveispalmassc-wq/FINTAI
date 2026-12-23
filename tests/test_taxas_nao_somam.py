"""Taxa (inadimplência, ROE, dívida/EBITDA) nunca aparece somada no "Por que está em alerta?" (23/12/2026)."""
import json
import re
import shutil
import subprocess

import pytest

from tela.montagem_js import js_da_tela


def _linha(m):
    if not shutil.which("node"):
        pytest.skip("sem node")
    trecho = re.search(r"  const TAXAS = .*?\n  };\n", js_da_tela("detalhe"), re.S).group(0)
    fmt = {"pct": "f(v,2)+'%'", "frac1": "f(v*100,1)+'%'", "x1": "f(v,1)+'x'", "bi": "'R$ '+f(v/1e9,2)+' bi'"}[m["unidadePontos"]]
    codigo = ("const tem = x => x !== null && x !== undefined, f = (v, n) => v.toFixed(n).replace('.', ',');\n" + trecho
              + f"console.log(comparacaoHtml({json.dumps(m)}, v => {fmt}))")
    return subprocess.run(["node", "-e", codigo], capture_output=True, text=True, check=True).stdout.strip()


def _m(chave, unidade, valores):
    return {"chave": chave, "unidadePontos": unidade, "somaAntes": sum(valores[:2]), "somaDepois": sum(valores[2:]),
            "pontos": [{"label": t, "valor": v} for t, v in zip(("4T25", "1T26", "2T26", "3T26"), valores)]}


def test_inadimplencia_do_bbas3_mostra_a_taxa_e_nao_a_soma():
    assert _linha(_m("inadimplencia", "pct", [5.17, 5.05, 5.61, 6.08])) == "5,17% (4T25) → 6,08% (3T26): +0,91 ponto percentual"
    assert _linha(_m("inadimplencia", "pct", [5.0, 5.0, 4.8, 4.6])).endswith("−0,40 ponto percentual")


def test_demais_taxas_mostram_a_media_e_lucro_segue_somado():
    assert _linha(_m("roe", "frac1", [0.026, 0.016, 0.018, 0.006])) == "2,1% (média dos 2 primeiros) → 1,2% (média dos 2 últimos)"
    assert _linha(_m("divida", "x1", [2.1, 2.3, 3.4, 3.6])) == "2,2x (média dos 2 primeiros) → 3,5x (média dos 2 últimos)"
    assert _linha(_m("lucro", "bi", [5e9, 3e9, 3e9, 1e9])) == "R$ 8,00 bi (2 primeiros) → R$ 4,00 bi (2 últimos)"
    assert _linha({**_m("lucro", "bi", [5e9, 3e9, 3e9, 1e9]), "anoAnterior": True}).startswith("R$ 8,00 bi (mesmos 2 trimestres do ano anterior)")
