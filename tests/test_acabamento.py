"""Detalhes de acabamento da auditoria de 24/12/2026: número arredondado para zero sem sinal, vírgula no eixo e rótulo dentro do gráfico."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tela import estudo, saude
from utils.formato import EIXO, num, pct

RAIZ = Path(__file__).resolve().parent.parent
precisa_node = pytest.mark.skipif(shutil.which("node") is None, reason="sem node")


def _node(codigo: str):
    return json.loads(subprocess.run(["node", "-e", codigo], capture_output=True, text=True, check=True, timeout=30).stdout)


def test_zero_arredondado_nao_leva_sinal():
    assert [num(-0.001), pct(-0.04, 0), pct(0.001), pct(-1.25, 1), pct(5, 0), num(-1234.5)] == ["0,00", "0%", "0,00%", "-1,2%", "+5%", "-1.234,50"]
    assert [estudo._f(-0.04, 1, True), estudo._f(0.04, 1, True), estudo._f(3, 1, True), estudo._f(-3.21, 1)] == ["0,0", "0,0", "+3,0", "-3,2"]
    assert [saude._pct(-0.04), saude._pct(1234.56), saude._pct(-7)] == ["0,0%", "+1.234,6%", "-7,0%"]


@precisa_node
@pytest.mark.parametrize("arquivo", ["detalhe.js", "detalhe_fundo.js"])
def test_sinal_da_tela(arquivo):
    js = (RAIZ / "tela" / arquivo).read_text(encoding="utf-8")
    partes = [re.search(p, js, re.M | re.S).group(0) for p in (r"^const tem = .*?;$", r"^const numero = .*?;$", r"^const sinal = .*?^};$")]
    assert _node("\n".join(partes) + "\nconsole.log(JSON.stringify([sinal(-0.3,0),sinal(0.004),sinal(0),sinal(-0.6,0),sinal(12.345),sinal(null)]))") == \
        ["0%", "0,00%", "0,00%", "-1%", "+12,35%", "—"]


@precisa_node
def test_eixo_com_virgula():
    conta = EIXO.replace("replace(", "r(")
    js = f"const r=(s,a,b)=>s.replace(a,b);const g=t=>{{const datum={{label:t}};return {conta}}};console.log(JSON.stringify(['1.5','0.0','1,500.5','−2,000','150'].map(g)))"
    assert _node(js) == ["1,5", "0,0", "1.500,5", "−2.000", "150"]


@precisa_node
def test_rotulos_de_baixo_cabem_sem_cruzar_o_preco():
    js = (RAIZ / "tela" / "detalhe" / "grafico.js").read_text(encoding="utf-8")
    trecho = js[js.index("const FOLGA_MIN_LINHA"):js.index("ctx.textAlign = 'left'; ctx.font = '10.5px")]
    casos = [(110, [118, 150, 195, 208]), (110, [111, 112, 113, 114]), (60, [205]), (150, [160, 180, 209]), (90, [120, 150, 180])]
    saida = _node("const yTop=44,yPlot=212;const roda=(yPreco,ys)=>{const linhas=ys.map(y=>({y}));" + trecho +
                  "return linhas.map(r=>[r.y,r.yTxt])};console.log(JSON.stringify(" + json.dumps(casos) + ".map(c=>roda(...c))))")
    for (preco, ys), linhas in zip(casos, saida):
        assert [y for y, _ in linhas] == ys                              # o traço nunca sai do valor real
        textos = [t for _, t in linhas]
        assert textos[0] >= preco + 16 and textos[-1] <= 212 - 7.9
        assert all(b - a >= 14.9 for a, b in zip(textos, textos[1:]))
    assert [t for _, t in saida[4]] == [120, 150, 180]                   # com espaço, nada muda


def test_aba_sem_sa_e_diferenca_sem_negativo_duplo():
    app = (RAIZ / "app.py").read_text(encoding="utf-8")
    assert "st.tabs([curto(t) for t in tickers]," in app
    assert r"ticker.replace(/\.SA$/, '')" in (RAIZ / "tela" / "abrir_aba.js").read_text(encoding="utf-8")      # o toque na tabela acha a aba
    assert re.search(r'f"\{utils\.formato\.num\(abs\(dif\), casas\)\} pontos \{lado\} "', app)


@pytest.mark.parametrize("arquivo", ["detalhe.js", "detalhe_fundo.js"])
def test_cifrao_nunca_separa_do_numero(arquivo):
    """Print da MU, 29/12/2026: "US$" no fim de uma linha e "575,43" na de baixo."""
    js = (RAIZ / "tela" / arquivo).read_text(encoding="utf-8")
    assert re.search(r"const din = .*\$\{moeda \|\| d\.moeda\}\\u00a0\$\{", js)
