import pandas as pd
import pytest

from utils.lynch import cagr, crescimento_anual, peg, regra_prejuizo, veredito
from utils.simons import REGUA, leitura, sequencia_de_quedas


# ------------------------------------------------------------ regra de prejuízo
def test_sem_prejuizo_usa_a_media_dos_3_anos():
    r = regra_prejuizo([2.0, 4.0, 6.0])
    assert r["status"] == "ok" and r["media"] == pytest.approx(4.0) and r["mensagem"] == ""


def test_um_ano_de_prejuizo_sai_da_media():
    r = regra_prejuizo([-5.0, 4.0, 6.0])
    assert r["status"] == "excluido" and r["media"] == pytest.approx(5.0)
    assert r["mensagem"] == "Ano de prejuízo excluído"


def test_dois_anos_de_prejuizo_nao_calcula():
    r = regra_prejuizo([-5.0, -1.0, 6.0])
    assert r["status"] == "recorrente" and r["media"] is None
    assert r["mensagem"] == "Sem cálculo - Empresa com prejuízo recorrente"


def test_regra_usa_so_os_3_ultimos_anos_e_trata_falta_de_dados():
    assert regra_prejuizo([-9.0, 2.0, 4.0, 6.0])["status"] == "ok"
    assert regra_prejuizo([])["status"] == "sem_dados"
    assert regra_prejuizo([None, float("nan")])["status"] == "sem_dados"


# ------------------------------------------------------------ Lynch
def test_cagr():
    assert cagr(100, 133.1, 3) == pytest.approx(10.0)
    assert cagr(-1, 5, 3) is None and cagr(5, -1, 3) is None and cagr(5, 6, 0) is None


def test_crescimento_anual_com_e_sem_exclusao():
    pontos = [(2022, 100.0), (2023, 110.0), (2024, 121.0), (2025, 133.1)]
    g, anos = crescimento_anual(pontos)
    assert g == pytest.approx(10.0) and anos == 3
    com_prejuizo = [(2022, -3.0), (2023, 2.0), (2024, 3.0), (2025, 4.5)]
    assert crescimento_anual(com_prejuizo)[0] is None
    g, anos = crescimento_anual(com_prejuizo, excluir_negativos=True)
    assert g == pytest.approx(50.0) and anos == 2


def test_peg():
    assert peg(10.47, 20.0) == pytest.approx(0.5235)
    assert peg(10.0, -5.0) is None and peg(None, 10.0) is None and peg(-3.0, 10.0) is None


@pytest.mark.parametrize("p,receita,cor,titulo", [
    (0.5, 25.0, "verde", "Lynch aprova"),
    (0.5, 5.0, "amarelo", "Lynch fica de olho"),     # PEG bom, receita cresce pouco
    (1.5, 25.0, "amarelo", "Lynch fica de olho"),
    (2.5, 25.0, "vermelho", "Lynch não compra"),
    (0.5, -2.0, "vermelho", "Lynch não compra"),     # receita caindo
])
def test_veredito_lynch(p, receita, cor, titulo):
    v = veredito(p, receita, "ok")
    assert (v["cor"], v["titulo"]) == (cor, titulo)


def test_veredito_lynch_sem_lucro_e_sem_peg():
    assert veredito(0.5, 25.0, "recorrente")["titulo"] == "Sem PEG - Lynch não compra empresa sem lucro"
    assert veredito(None, 12.0, "ok")["cor"] == "cinza"
    assert veredito(None, 12.0, "ok", lucro_futuro=-8.0)["titulo"] == "Lynch não compra"


# ------------------------------------------------------------ Simons
def _fech(valores):
    return pd.Series(valores, index=pd.bdate_range("2026-11-02", periods=len(valores)), dtype=float)


def test_sequencia_de_quedas():
    assert sequencia_de_quedas(_fech([10, 11, 12])) == (0, 0.0)
    dias, queda = sequencia_de_quedas(_fech([10, 12, 11, 10.5, 9.9]))
    assert dias == 3 and queda == pytest.approx((9.9 / 12 - 1) * 100)
    assert sequencia_de_quedas(_fech([10, 9, 9.5, 9.4]))[0] == 1


def test_sequencia_respeita_a_janela_de_10_dias():
    dias, _ = sequencia_de_quedas(_fech(list(range(40, 20, -1))))
    assert dias == 10


@pytest.mark.parametrize("dias,prob,acao", [(1, 51, "NÃO FAZ NADA"), (2, 54, "OBSERVA"),
                                            (3, 58, "MOVIMENTO CURTO"), (4, 61, "MOVIMENTO CURTO"),
                                            (5, 64, "MOVIMENTO CURTO"), (8, 64, "MOVIMENTO CURTO")])
def test_regua_fixa(dias, prob, acao):
    l = leitura(dias)
    assert (l["prob"], l["acao"]) == (prob, acao) and l["nivel"] == min(dias, 5)


def test_sem_queda_nao_ha_probabilidade():
    l = leitura(0)
    assert l["prob"] is None and l["acao"] == "NÃO FAZ NADA" and l["nivel"] == 0


def test_app_nao_usa_a_palavra_proibida():
    import pathlib
    raiz = pathlib.Path(__file__).parent.parent
    proibida = "tra" + "de"
    from tela.montagem_js import js_da_tela
    for nome in ("app.py", "tela/detalhe.html", "tela/dados.py",
                 "utils/simons.py", "utils/lynch.py", "utils/signals.py"):
        assert proibida not in (raiz / nome).read_text(encoding="utf-8").lower(), nome
    assert proibida not in js_da_tela("detalhe").lower(), "tela/detalhe.js (+ fragmentos)"
    assert all(proibida not in " ".join(map(str, v)).lower() for v in REGUA.values())


def test_queda_desde_o_topo_nao_quebra_com_alta_no_meio():
    from utils.simons import queda_desde_topo
    c = [16.5, 16.4, 16.1, 16.4, 16.4, 17.13, 17.0, 17.1, 16.9, 15.5, 15.1, 14.73]   # -11 .. hoje
    q = queda_desde_topo(_fech(c))
    assert q["dias"] == 6 and q["altas"] == 1
    assert q["queda"] == pytest.approx((14.73 / 17.13 - 1) * 100)


def test_queda_desde_o_topo_zera_se_hoje_subiu_ou_hoje_e_o_topo():
    from utils.simons import queda_desde_topo
    assert queda_desde_topo(_fech([10, 9, 8, 8.5]))["dias"] == 0
    assert queda_desde_topo(_fech([8, 9, 10]))["dias"] == 0


def test_queda_desde_o_topo_vai_ate_10_dias():
    from utils.simons import queda_desde_topo
    assert queda_desde_topo(_fech(list(range(40, 20, -1))))["dias"] == 10


def test_historico_conta_casos_e_altas_no_dia_seguinte():
    from utils.simons import historico
    # padrão repetido: topo 11, três quedas (10, 9, 8), volta ao topo
    c = [10, 9, 8, 11] * 30
    h = historico(_fech(c), anos=50)
    assert h[1]["vezes"] > 0 and h[1]["pct"] == 0 and h[2]["pct"] == 0   # depois de 1 e 2 dias, mais queda
    assert h[3]["pct"] == 100                                            # depois de 3 dias, sempre subiu
    assert h[7]["vezes"] == 0 and h[7]["pct"] is None


def test_leitura_ate_10_dias_usa_a_ultima_linha_da_regua():
    l = leitura(8, 10)
    assert l["nivel"] == 8 and l["prob"] == 64 and l["acao"] == "MOVIMENTO CURTO"


# ------------------------------------------------------------ SIMONS: MM200 -> oportunidade -> dias
@pytest.mark.parametrize("dias,parte", [(0, 0), (1, 0), (2, 1), (3, 1), (4, 2), (5, 2), (6, 2), (7, 3), (10, 3)])
def test_entrada_escalonada_normal(dias, parte):
    from utils.simons import timing
    assert timing("OPORTUNIDADE", dias, False)["parte"] == parte


@pytest.mark.parametrize("dias,parte", [(2, 0), (3, 0), (4, 1), (5, 1), (6, 1), (7, 2), (10, 2)])
def test_entrada_conservadora_abaixo_da_mm200_em_baixa(dias, parte):
    from utils.simons import timing
    assert timing("OPORTUNIDADE", dias, True)["parte"] == parte


def test_dias_de_queda_nao_compram_fora_da_oportunidade():
    from utils.simons import timing
    assert timing("NEUTRO", 8, False) == {"parte": 0, "acao": "Sem etapa", "detalhe": "Fora da faixa inferior, os dias de queda não contam etapa"}
    assert timing("CARO", 8, False)["acao"] == "Sem etapa"
    assert timing("OPORTUNIDADE", 5, False)["acao"] == "Etapa 2 de 3"      # 5º dia nunca manda tudo


def test_historico_conta_queda_longa_uma_vez_no_grupo_de_10():
    import numpy as np
    from utils.simons import historico
    c = np.r_[np.linspace(10, 12, 15), np.linspace(11.9, 9, 20), np.linspace(9.1, 10, 10)]
    h = historico(_fech(list(c)), anos=50)
    assert h[10]["vezes"] == 1 and h[9]["vezes"] == 1


# ------------------------------------------------------------ SIMONS: faixa 30/70 + MM200
def test_simons_csmg3_neutro_pela_faixa():
    from utils.simons import classificar, timing
    c = classificar(54.67, 56.94, 8.7, 46.48, 58.68)
    assert c["classe"] == "NEUTRO" and c["oportunidadeAte"] == 46.48 and c["caroAcima"] == 58.68


def test_simons_usa_faixa_e_mm200():
    from utils.simons import classificar, timing
    assert classificar(11, 11.5, 0.5, 12, 18)["classe"] == "OPORTUNIDADE"
    assert classificar(11, 10.0, 0.5, 12, 18)["classe"] == "NEUTRO"          # 10% acima da MM200
    assert classificar(19, 18, 0, 12, 18)["classe"] == "CARO"                # zona cara
    assert classificar(17, 14.5, 0, 12, 18)["classe"] == "CARO"              # 17% acima da MM200
    c = classificar(11, 14, -3, 12, 18)
    assert c["classe"] == "OPORTUNIDADE" and c["conservador"]


# ------------------------------------------------------------ Lynch: só pela MM200
def test_lynch_csmg3_oportunidade_pela_mm200():
    from utils.lynch import preco_lynch
    p = preco_lynch(54.67, 56.94)
    assert p["codigo"] == "COMPRAR" and p["zona"] == "Faixa inferior" and p["dist"] == -3.99
    assert [round(p[k], 2) for k in ("bemAbaixoAte", "oportunidadeAte", "caroAcima")] == [51.25, 59.79, 65.48]
    assert p["texto"] == "Faixa inferior até R$ 59,79"   # preço está na Faixa inferior (dist -3,99)


@pytest.mark.parametrize("preco,codigo,zona", [(85, "COMPRAR", "Bem abaixo da MM200"), (90, "COMPRAR", "Faixa inferior"),
                                               (105, "COMPRAR", "Faixa inferior"), (106, "AGUARDAR", "Zona neutra"),
                                               (114.9, "AGUARDAR", "Zona neutra"), (115, "CARO", "Faixa superior")])
def test_lynch_faixas_so_pela_mm200(preco, codigo, zona):
    from utils.lynch import preco_lynch
    p = preco_lynch(preco, 100)
    assert (p["codigo"], p["zona"]) == (codigo, zona)
    assert preco_lynch(100, None) is None


@pytest.mark.parametrize("preco,texto_esperado", [
    (85, "Faixa inferior até R$ 105,00"),     # Bem abaixo da MM200: também descreve a Faixa inferior
    (90, "Faixa inferior até R$ 105,00"),     # Faixa inferior
    (110, "Faixa neutra a partir de R$ 105,00"),   # Zona neutra
    (120, "Faixa superior acima de R$ 115,00"),    # Faixa superior
])
def test_lynch_texto_descreve_o_limite_da_propria_zona_do_preco(preco, texto_esperado):
    # mesmo bug reportado com BBAS3 (utils.signals.decidir_estado): o texto tem que descrever o
    # limite da zona em que o PREÇO está, nunca o de uma zona diferente.
    from utils.lynch import preco_lynch
    assert preco_lynch(preco, 100)["texto"] == texto_esperado


# ------------------------------------------------------------ "melhor" linha do histórico
def _h(**linhas):
    return {int(k[1:]): {"vezes": v, "altas": a} for k, (v, a) in linhas.items()}


def test_melhor_csmg3_sem_padrao_forte():
    from utils.simons import melhor_linha
    # números do print da CSMG3: 2 dias = 64% mas a média geral é ~56% e o 5 dias (61%) fica a 3 pontos
    h = _h(d1=(147, 82), d2=(66, 42), d3=(46, 26), d4=(38, 20), d5=(36, 22), d6=(33, 19), d7=(37, 21),
           d8=(31, 13), d9=(44, 26), d10=(61, 34))
    m = melhor_linha(h)
    assert m["dias"] is None and m["motivo"] == "ruido"


def test_melhor_exige_30_casos_8_pontos_da_media_e_5_do_segundo():
    from utils.simons import melhor_linha
    base = dict(d1=(200, 100), d3=(40, 20))
    assert melhor_linha(_h(**base, d2=(40, 28)))["dias"] == 2           # 70%: +18 da média e +20 do segundo
    assert melhor_linha(_h(**base, d2=(29, 25)))["dias"] is None         # só 29 casos
    assert melhor_linha(_h(**base, d2=(40, 28), d4=(40, 27)))["dias"] is None   # 70% x 67,5%: empate


def test_quantitativo_sem_palavra_de_recomendacao_na_tela():
    """Regra 2.2: os 3 modos mostram faixa e etapa, nunca ordem nem juízo (23/12/2026)."""
    import re
    from pathlib import Path

    from utils.simons import classificar, timing
    proibidas = re.compile(r"oportunidade|\bcar[oa]\b|compra|aguarda|esper|entrada|observa|evita", re.I)
    for classe in ("OPORTUNIDADE", "NEUTRO", "CARO"):
        for dias in range(11):
            for conservador in (False, True):
                t = timing(classe, dias, conservador)
                assert not proibidas.search(f"{t['acao']} {t['detalhe']}"), t
    assert [classificar(p, 100, 0, 90, 110)["subzona"] for p in (80, 100, 120)] == ["Faixa inferior", "Zona neutra", "Faixa superior"]
    pasta = Path(__file__).parent.parent / "tela" / "detalhe"
    js = "\n".join(l for a in ("bloco_modo.js", "grafico.js") for l in (pasta / a).read_text(encoding="utf-8").splitlines()
                   if not l.strip().startswith("//"))
    for frase in ("'Oportunidade", "'Caro", "'Cara'", "Quanto comprar", "Entrada hoje", "a compra toda", "abrem compra"):
        assert frase not in js, frase


def test_pagina_de_exemplo_tem_os_passos_do_quantitativo():
    """Sem estes campos a página pública mostrava "undefined"."""
    from pathlib import Path
    html = (Path(__file__).parent.parent / "docs" / "index.html").read_text(encoding="utf-8")
    assert all(f'"{c}":' in html for c in ("classe", "entrada", "entradaDetalhe", "zona52", "caraAcima"))


def test_cabecalho_so_fica_fixo_depois_de_rolar():
    """Fixo desde o início, o nome da empresa cobria o logo do app (23/12/2026)."""
    import re
    from pathlib import Path
    css = re.sub(r"/\*.*?\*/", "", (Path(__file__).parent.parent / "tela" / "detalhe.css").read_text(encoding="utf-8"), flags=re.S)
    regras = re.findall(r"([^{}]+)\{([^{}]*)\}", css)
    fixos = [sel.strip() for sel, corpo in regras if "position: fixed" in corpo and ".topo" in sel]
    assert fixos == [".topo.rolou"]
