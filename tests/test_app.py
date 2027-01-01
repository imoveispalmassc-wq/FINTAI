"""`app.py` roda código de script no nível do módulo (monta a página Streamlit de verdade) e não
pode ser importado direto num teste (ver tests/test_app_reload.py, mesmo motivo) - por isso a
função testada aqui é extraída do próprio texto do arquivo (`ast`) e executada isolada, só como
código Python puro (ela não chama nada externo: só lê chaves de dict)."""
import ast
from pathlib import Path

import pandas as pd

import utils.lista_asia
from utils.percentile import zonas

APP = Path(__file__).parent.parent / "app.py"


def _carregar_funcao(nome: str):
    arvore = ast.parse(APP.read_text(encoding="utf-8"))
    for no in arvore.body:
        if isinstance(no, ast.FunctionDef) and no.name == nome:
            modulo = ast.Module(body=[no], type_ignores=[])
            ns = {"zonas": zonas, "utils": utils, "pd": pd}   # nomes que a função extraída referencia como globais de app.py
            exec(compile(modulo, str(APP), "exec"), ns)
            return ns[nome]
    raise AssertionError(f"não achei {nome} em app.py")


_pontos_lpa_grafico = _carregar_funcao("_pontos_lpa_grafico")
_pontos_trimestres_ttm = _carregar_funcao("_pontos_trimestres_ttm")


def _dados(**over):
    base = {
        "lpaAnos": [{"ano": 2023, "lpa": 5.23}, {"ano": 2024, "lpa": 4.62}, {"ano": 2025, "lpa": 2.40}],
        "lpa": 2.18,
        "guidance": {"periodo": "2026", "lpa": 1.75},
        "guidanceInicial": {"lpa": 4.20},
        "lynch": {"futuro": {"lpaEsteAno": 1.75}},
    }
    base.update(over)
    return base


def test_pontos_lpa_grafico_com_os_3_dados_mostra_as_6_barras():
    pontos = _pontos_lpa_grafico(_dados())
    anos = [p["ano"] for p in pontos]
    assert anos == ["2023", "2024", "2025", "2026\nInicial", "2026\nAtual", "2026E\nGuidance"]
    assert all(p["valor"] is not None for p in pontos)


def test_pontos_lpa_grafico_mostra_os_anos_da_janela_do_peg():
    """27/12/2026 (pedido do usuário): barras no lugar da lista; prejuízo entra negativo e o guidance não vira ano realizado."""
    serie = [{"ano": a, "lpa": v, "guidance": g} for a, v, g in ((2022, 7.75, False), (2023, -5.34, False), (2024, 0.7, False), (2025, 7.59, True))]
    pontos = _pontos_lpa_grafico(_dados(lynch={"pegRealizado": {"serie": serie}, "futuro": {}}))
    assert [(p["ano"], p["valor"]) for p in pontos[:3]] == [("2022", 7.75), ("2023", -5.34), ("2024", 0.7)]
    assert "2025" not in [p["ano"] for p in pontos]


def test_pontos_lpa_grafico_sem_previsao_anual_nao_mostra_barra_inicial():
    """Ativo sem Previsão Anual (guidanceInicial.lpa ausente) - nunca uma barra vazia/zero no lugar,
    a barra "2026 / Inicial" simplesmente não entra na lista."""
    pontos = _pontos_lpa_grafico(_dados(guidanceInicial=None))
    anos = [p["ano"] for p in pontos]
    assert "2026\nInicial" not in anos
    assert anos == ["2023", "2024", "2025", "2026\nAtual", "2026E\nGuidance"]


def test_pontos_lpa_grafico_sem_guidance_nem_consenso_nao_mostra_barra_e():
    """Ativo sem Guidance oficial E sem consenso do Yahoo (lpaEsteAno ausente) - a barra "2026E"
    não entra na lista; nenhum valor 0/traço no lugar."""
    pontos = _pontos_lpa_grafico(_dados(guidance=None, lynch={"futuro": {"lpaEsteAno": None}}))
    anos = [p["ano"] for p in pontos]
    assert not any(a.startswith("2026E") for a in anos)
    assert anos == ["2023", "2024", "2025", "2026\nInicial", "2026\nAtual"]


def test_pontos_lpa_grafico_sem_previsao_e_sem_guidance_mostra_so_historico_e_ttm():
    pontos = _pontos_lpa_grafico(
        _dados(guidanceInicial=None, guidance=None, lynch={"futuro": {"lpaEsteAno": None}}))
    anos = [p["ano"] for p in pontos]
    assert anos == ["2023", "2024", "2025", "2026\nAtual"]


def test_pontos_lpa_grafico_sem_ttm_nao_mostra_barra_atual():
    pontos = _pontos_lpa_grafico(_dados(lpa=None))
    anos = [p["ano"] for p in pontos]
    assert "2026\nAtual" not in anos


def test_pontos_lpa_grafico_sem_nenhum_dado_do_ano_mostra_so_historico():
    pontos = _pontos_lpa_grafico(
        _dados(lpa=None, guidanceInicial=None, guidance=None, lynch={"futuro": {"lpaEsteAno": None}}))
    anos = [p["ano"] for p in pontos]
    assert anos == ["2023", "2024", "2025"]


def test_pontos_lpa_grafico_sem_guidance_oficial_mas_com_consenso_mostra_barra_projecao():
    """Sem OVERRIDE/guidance automático (guia None), mas com estimativa do Yahoo (lpaEsteAno) -
    a barra aparece, rotulada "Projeção" (não "Guidance", que exigiria fonte oficial citada)."""
    pontos = _pontos_lpa_grafico(_dados(guidance=None, lynch={"futuro": {"lpaEsteAno": 1.75, "analistas": 8}}))
    anos = [p["ano"] for p in pontos]
    assert "2026E\nProjeção" in anos
    assert "2026E\nGuidance" not in anos


def test_pontos_lpa_grafico_valor_negativo_real_nao_e_escondido():
    """Guidance de prejuízo (LPA inicial negativo) é um dado real, não um dado ausente - a barra
    continua aparecendo com o valor negativo (regra travada 28/11/2026: só `is not None` esconde
    a barra, nunca um filtro de sinal/positividade)."""
    pontos = _pontos_lpa_grafico(_dados(guidanceInicial={"lpa": -1.5}))
    por_ano = {p["ano"]: p["valor"] for p in pontos}
    assert por_ano["2026\nInicial"] == -1.5


# ---------------- card "Últimos 4 trimestres (TTM)" (28/11/2026, pedido do usuário após o caso GOOGL) ----------------

def _googl_trimestres():
    """Os 4 trimestres reais do GOOGL já conferidos pelo usuário (CLAUDE.md, REGRA 7) - fonte EUA
    (contabil_sec.json): cada trimestre já tem "lpa" direto, nunca "lucro"."""
    return {"status": "ok", "acoes": None, "trimestres": [
        {"fim": "31/12/2025", "lpa": 2.82},
        {"fim": "31/03/2026", "lpa": 5.11},
        {"fim": "30/06/2026", "lpa": 9.11},
        {"fim": "30/09/2026", "lpa": 2.12},
    ]}


def test_pontos_trimestres_ttm_googl_soma_19_16():
    """Trava o caso real que gerou a confusão 19,16 x 19,03 (CLAUDE.md, REGRA 7): a soma exata dos
    4 trimestres GAAP diluídos do GOOGL é 19,16, não 19,03."""
    ut = _pontos_trimestres_ttm({"lpaSec": _googl_trimestres()})
    assert ut["total"] == 19.16
    assert ut["linhas"] == [
        {"label": "Q4 2025", "valor": 2.82},
        {"label": "Q1 2026", "valor": 5.11},
        {"label": "Q2 2026", "valor": 9.11},
        {"label": "Q3 2026", "valor": 2.12},
    ]


def test_pontos_trimestres_ttm_b3_calcula_lpa_por_lucro_sobre_acoes():
    """B3 (contabil_br.json): o trimestre só tem "lucro" (total da empresa) - o LPA é lucro ÷ acoes,
    o MESMO `acoes` do registro que já produz o lpa_12m total (REGRA 1 do TTM) - nunca um número novo."""
    sec = {"status": "ok", "acoes": 1_000_000_000.0, "trimestres": [
        {"fim": "31/12/2025", "lucro": 500_000_000.0},
        {"fim": "31/03/2026", "lucro": 300_000_000.0},
    ]}
    ut = _pontos_trimestres_ttm({"lpaSec": sec})
    assert ut["linhas"] == [
        {"label": "Q4 2025", "valor": 0.5},
        {"label": "Q1 2026", "valor": 0.3},
    ]
    assert ut["total"] == 0.8


def test_pontos_trimestres_ttm_trimestre_ausente_mostra_so_os_que_existem():
    """Um trimestre sem "fim" nem dado suficiente (nem "lpa", nem "lucro"+"acoes") nunca é
    completado/estimado - simplesmente não entra na lista; os outros continuam aparecendo."""
    sec = {"status": "ok", "acoes": None, "trimestres": [
        {"fim": "31/12/2025", "lpa": 2.82},
        {"fim": "31/03/2026"},          # sem "lpa" e sem "acoes" pra calcular via "lucro" - ausente
        {"fim": "30/06/2026", "lpa": 9.11},
    ]}
    ut = _pontos_trimestres_ttm({"lpaSec": sec})
    assert [l["label"] for l in ut["linhas"]] == ["Q4 2025", "Q2 2026"]
    assert ut["total"] == 2.82 + 9.11


def test_pontos_trimestres_ttm_sem_nenhum_trimestre_nao_mostra_o_bloco():
    assert _pontos_trimestres_ttm({"lpaSec": {"status": "ok", "trimestres": []}}) is None
    assert _pontos_trimestres_ttm({"lpaSec": None}) is None
    assert _pontos_trimestres_ttm({"lpaSec": {"status": "incompleto"}}) is None
    assert _pontos_trimestres_ttm({}) is None


def test_tela_fundo_nao_mostra_placeholder_xtxx():
    """Issue #150: a linha de fonte do lucro (hoje no Crescimento) mostrava o texto
    literal "release XTXX". O trimestre tem que vir do dado contábil real."""
    raiz = Path(__file__).resolve().parent.parent
    for rel in ("tela/detalhe_fundo.js", "docs/index.html"):
        texto = (raiz / rel).read_text(encoding="utf-8")
        assert "XTXX" not in texto, rel
    assert "Sc.trimestre_ref" in (raiz / "tela/detalhe/bloco_modo.js").read_text(encoding="utf-8")


def test_previsao_de_poucos_analistas_nao_vira_barra():
    barra = lambda n: any(p["ano"].startswith("2026E") for p in _pontos_lpa_grafico(      # noqa: E731
        _dados(guidance=None, lynch={"futuro": {"lpaEsteAno": 15.81, "analistas": n}})))
    assert not barra(1) and not barra(2) and not barra(None) and barra(3)


def test_graficos_do_crescimento_cabem_juntos_na_tela_do_celular():
    """27/12/2026 (pedido do usuário, para um print com os três): título e unidade na mesma linha e gráfico mais baixo.
    No aparelho dele sobram 692 pontos entre o topo fixo e a barra de baixo."""
    from pathlib import Path
    from components.lpa_chart import ALTURA_PX
    fonte = Path("app.py").read_text(encoding="utf-8")
    assert 3 * (ALTURA_PX + 26 + 2) + 2 * 18 + 40 <= 692
    assert fonte.count("_titulo_grafico(") == 7          # a função, os três gráficos e o setor do Crescimento, e o de dividendos (Conservador)


def test_aviso_de_preco_sem_o_ultimo_pregao():
    import datetime as dt
    import utils.fechamentos
    import utils.guardados
    f = _carregar_funcao("preco_sem_o_ultimo_pregao")
    f.__globals__.update(dt=dt, utils=utils)
    manha = dt.datetime(2026, 12, 29, 12, tzinfo=dt.timezone.utc)
    assert f("PETR4.SA", "23/12/2026", manha) and f("MU", "24/12/2026", manha)
    assert not f("PETR4.SA", "28/12/2026", manha) and not f("PETR4.SA", "29/12/2026", manha)
    assert not f("SAP.DE", "23/12/2026", manha)           # bolsa sem horário conhecido aqui


def test_lista_mostra_quantas_acoes_ja_abriram():
    """29/12/2026: a lista ficava uns 25 segundos com um aviso parado. A ordem das ações não muda com a de chegada."""
    import concurrent.futures as cf
    import time

    from utils.guardados import Guardados

    class Lugar:
        textos, limpo = [], False
        def progress(self, valor, text):
            assert 0 <= valor < 1
            self.textos.append(text)
        def empty(self):
            self.limpo = True

    class St:
        def empty(self):
            self.lugar = Lugar()
            return self.lugar
    st, f = St(), _carregar_funcao("com_progresso")
    guardados = Guardados()
    f.__globals__.update(st=st, cf=cf, _guardados=lambda: guardados)
    Lugar.textos = []
    assert f(lambda t: time.sleep(.9 if t == "A" else .5) or t.lower(), ["A", "B", "C"]) == ["a", "b", "c"]
    assert st.lugar.textos[0] == "Abrindo a lista: 0 de 3 ações" and st.lugar.textos[-1] == "Abrindo a lista: 2 de 3 ações" and st.lugar.limpo
    Lugar.textos = []
    assert f(str.lower, ["A", "B"]) == ["a", "b"] and not st.lugar.textos        # já guardada: a barra nem aparece
    vistos, barra = [], Lugar()      # 29/12/2026: a tabela recebe as que já chegaram, na ordem da lista, com a preparação das outras listas parada
    assert f(lambda t: time.sleep({"A": .9, "B": .5, "C": .7}[t]) or guardados.ocupado(), ["A", "B", "C"], lambda c: vistos.append(list(c)), barra) == [True] * 3
    assert vistos == [[], ["B"], ["B", "C"]] and not guardados.ocupado() and not barra.limpo


def test_tabela_aparece_enquanto_a_lista_carrega():
    """29/12/2026, pedido do usuário: todas as linhas na hora, com o preço; "…" no que falta e nada de "—", que quer dizer sem dado."""
    f, telas = _carregar_funcao("mostrar_carregando"), []
    g = f.__globals__
    g["st"] = type("St", (), {"dataframe": staticmethod(lambda t, **k: telas.append((t, k)))})
    g["_colunas_comparativo"], g["_tabela_comparativo"] = lambda t: {}, _carregar_funcao("_tabela_comparativo")
    import tela.estudo
    import tela.mercado
    g["tela"] = tela
    g["_tabela_comparativo"].__globals__.update(tela=tela)
    pronta = {"Ticker": "MU", "_estudo": {}, "_sem_dado": False, "Etapas": 1, "Preço": 712.35, "No dia": -4.54, "Fora do pregão": "After 710,00 (-0,33%)", "_variacao_fora": -.33, "Zona": "Neutro"}
    f(["LRCX", "MU"], {}, {"LRCX": {"preco": 181.22}})
    f(["LRCX", "MU"], {"MU": pronta}, {"LRCX": {"preco": 181.22}})
    assert all(k["placeholder"] == "…" and list(t.data.index) == ["LRCX", "MU"] for t, k in telas) and "_estudo" in pronta
    html = telas[1][0].to_html()
    assert "181,22" in telas[0][0].to_html() and "1 de 3" in html and "After 710,00" in html and "…" in html


def test_banco_central_e_pedido_ao_abrir_sem_ninguem_esperar():
    import datetime as dt
    import time
    import types

    import pandas as pd

    from utils.segundo_plano import SegundoPlano
    pedidos, plano, f = [], SegundoPlano(), _carregar_funcao("adiantar_brasil")
    def brasil(dia):
        time.sleep(.3)
        pedidos.append(dia)
        return {"cdi": 1}
    f.__globals__.update(dt=dt, VERSAO_CALCULO="x", _segundo_plano=lambda v: plano, brasil_ou_parcial=brasil,
                         utils=types.SimpleNamespace(fetch_guidance=types.SimpleNamespace(BRASILIA=dt.timezone.utc)),
                         _indice_diario=lambda s: pd.DataFrame({"Close": [1.0]}, [pd.Timestamp("2026-12-28")]))
    t = time.monotonic()
    f()
    assert time.monotonic() - t < .2 and pedidos == []
    time.sleep(.5)
    f()                              # a volta seguinte da página não pede de novo
    time.sleep(.1)
    assert pedidos == ["2026-12-28"]


def _preparar(pacote, listas=None):
    import datetime as dt
    import types

    from utils.guardados import Guardados
    g, f = Guardados(), _carregar_funcao("preparar_listas_fintai")
    pedidos = []
    def novo(t):
        pedidos.append(t)
        d = pacote(t)
        g.guardar(t, "v", d, dt.datetime.now(dt.timezone.utc))
        return d
    f.__globals__.update(dt=dt, time=types.SimpleNamespace(sleep=lambda s: None, monotonic=lambda: 0), _guardados=lambda: g, VERSAO_GUARDADOS="v", pacote_novo=novo,
                         get_lista_fintai=lambda: {"eua": {"tickers": ["MU", "AMD"]}, "brasil": {"tickers": ["PETR4.SA"]}} if listas is None else listas)
    return f, pedidos


def test_listas_fintai_ficam_prontas_e_nao_sao_refeitas():
    f, pedidos = _preparar(lambda t: {"preco": 1})
    assert f() and pedidos == ["PETR4.SA", "MU", "AMD", *utils.lista_asia.ACOES]
    assert f() and len(pedidos) == 3 + len(utils.lista_asia.ACOES)                    # já guardadas neste pregão
    assert _preparar(lambda t: {"preco": 1}, {})[0]() is False        # a lista não veio: tenta de novo depois


def test_preparo_das_listas_segue_depois_de_um_erro_e_para_se_o_yahoo_recusar():
    def falha(t):
        if t == "MU":
            raise ValueError("sem dado")
        return {"preco": 1}
    f, pedidos = _preparar(falha)
    assert f() is False and pedidos == ["PETR4.SA", "MU", "AMD", *utils.lista_asia.ACOES]
    f, pedidos = _preparar(lambda t: {"soBiblioteca": True}, {"eua": {"tickers": [f"T{i}" for i in range(20)]}})
    assert f() is False and len(pedidos) == 4


def test_ancora_cabe_na_largura_do_celular():
    """29/12/2026, pedido do usuário (iPhone de 440 pontos): da coluna Ticker até a Âncora, sem rolar para o lado."""
    app = APP.read_text(encoding="utf-8")
    larguras = next(ast.literal_eval(no.value) for no in ast.parse(app).body if isinstance(no, ast.Assign) and no.targets[0].id == "LARGURA_COLUNA")
    assert sum(larguras[c] for c in ("Ticker", "Etapas", "Preço", "No dia", "Zona", "Âncora")) <= 440 - 2 * 8
    assert "padding-left:8px; padding-right:8px;" in app.split("@media (max-width:640px)")[1][:150]


def test_toque_no_ticker_abre_na_hora_e_nunca_se_perde():
    """30/12/2026, foto do usuário: ao tocar de novo na mesma ação aparecia uma caixa com "1" na frente, e com a página carregando o toque se perdia."""
    app, js = APP.read_text(encoding="utf-8"), (APP.parent / "tela" / "abrir_aba.js").read_text(encoding="utf-8")
    assert '#portal [id^="gdg-overlay"] { display:none !important; }' in app
    assert "acaoDaLinha(tabela, t.linha)" in js and "esperar(aba ? null : nome)" in js
    assert 'abrir_aba(data={"espera": [curto(t) for t in tickers]' in app and '"larguraTicker": colunas["Ticker"].get("width")' in app
