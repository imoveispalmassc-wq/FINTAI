"""O preço se renova a cada volta de 60 s do painel; os dados lentos ficam à parte (23/12/2026)."""
import re
import textwrap
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

import utils.falha_passageira
from tela.montagem_js import js_da_tela

FONTE = Path(__file__).parents[1].joinpath("app.py").read_text(encoding="utf-8")


def _guarda(funcao):
    return int(re.search(rf"@st\.cache_data\(ttl=(\d+)[^\n]*\)\ndef {funcao}\(", FONTE).group(1))


def test_preco_guardado_por_menos_tempo_que_a_volta_do_painel():
    volta = int(re.search(r"@st\.fragment\(run_every=(\d+)\)\ndef cotacao_viva", FONTE).group(1))
    assert all(_guarda(f) <= volta / 2 for f in ("baixar", "pacote", "cotacao_fora_do_pregao"))
    assert _guarda("_dados_lentos") > volta


class _Yahoo:
    quarterly_income_stmt = income_stmt = quarterly_balance_sheet = "balanco"
    earnings_estimate = revenue_estimate = growth_estimates = "estimativa"

    def __init__(self, erro=None):
        self.erro = erro

    def get_earnings_dates(self, limit):
        if self.erro:
            raise self.erro
        return {"Reported EPS": pd.Series([1.0])}

    def history(self, **k):
        return pd.DataFrame({"Close": [1.0]})


def _rodar(yahoo, linha=lambda df, nomes: pd.Series([1.0])):
    arvore = FONTE[FONTE.index("def _dados_lentos("):FONTE.index("def dados_lentos(")]
    ns = {"yf": SimpleNamespace(Ticker=lambda t: yahoo), "_linha": linha, "utils": SimpleNamespace(falha_passageira=utils.falha_passageira),
          "tela": SimpleNamespace(saude=SimpleNamespace(divida_dos_balancos=lambda b, r, **_k: "divida"))}
    with ThreadPoolExecutor(8) as fila:
        ns["em_paralelo"] = fila.submit
        exec(arvore, ns)
        return ns["_dados_lentos"]("MU")


def test_dados_lentos_completos():
    d = _rodar(_Yahoo())
    assert set(d["intraday"]) == {"1s", "1m"} and d["est_lucro"] == "estimativa" and d["divida"] == "divida" and len(d["lpa_tri"]) == 1


def test_erro_do_yahoo_nao_fica_guardado_mas_o_resto_aparece():
    with pytest.raises(utils.falha_passageira.FalhaPassageira) as e:
        _rodar(_Yahoo(ConnectionError("fora")))
    assert e.value.reserva["lpa_tri"] is None and e.value.reserva["lucro_tri"] is not None


def test_dado_que_nao_existe_nao_e_falha():
    assert _rodar(_Yahoo(KeyError("Reported EPS")))["lpa_tri"] is None


def test_tudo_vazio_nao_fica_guardado():
    with pytest.raises(utils.falha_passageira.FalhaPassageira):
        _rodar(_Yahoo(), linha=lambda df, nomes: None)


def test_baixar_junta_preco_e_dados_lentos():
    corpo = FONTE[FONTE.index("def baixar("):FONTE.index("def baixar_indice(")]
    assert "dados_lentos(ticker)" in corpo and "income_stmt" not in corpo


def test_ficha_pela_metade_usa_o_setor_salvo():
    """24/12/2026: a ficha do JPM veio sem o setor e ele deixou de ser tratado como banco."""
    corpo = FONTE[FONTE.index("def baixar("):FONTE.index("def baixar_indice(")]
    trecho = corpo[corpo.index('    if not d["info"].get("industry")'):corpo.index("    # ficha recusada")]
    def completar(info, cadastro):
        ns = {"d": {"info": info}, "salvo": None, "ticker": "JPM", "fechamentos_salvos": lambda t: {"cadastro": cadastro}}
        exec(textwrap.dedent(trecho), ns)
        return ns["d"]["info"]
    cadastro = {"industry": "Banks - Diversified", "longName": "JPMorgan"}
    assert completar({"trailingPegRatio": None, "longName": "JP"}, cadastro) == {"industry": "Banks - Diversified", "longName": "JP"}
    assert completar({}, None) == {} and completar({"industry": "Semiconductors"}, cadastro) == {"industry": "Semiconductors"}


def test_so_a_cotacao_roda_de_tempo_em_tempo():
    """Pedido do usuário, 23/12/2026: a volta de 60 s refazia o painel inteiro (a tela esmaecia e voltava ao topo)."""
    assert re.findall(r"run_every=60\)\ndef (\w+)", FONTE) == ["cotacao_viva", "mostrar_comparativo"] and FONTE.count("run_every=") == 3 and "@st.fragment\ndef painel(" in FONTE
    assert "@st.fragment(run_every=2)\ndef _conferir_atualizacao(" in FONTE      # só a linha "Dados de ... Atualizando agora..." (01/01/2027)
    corpo = FONTE[FONTE.index("def cotacao_viva("):FONTE.index("def painel(")]
    assert "tela_detalhe" not in corpo and "st.spinner" not in corpo


def test_cotacao_viva_troca_so_o_preco_e_a_zona():
    js = js_da_tela("detalhe")
    vivo = js[js.index("const aoCotar = e =>"):js.index("document.addEventListener('fintai-cotacao'")]
    assert "e.detail.ticker !== d.ticker" in vivo and "renderModo" not in vivo and "montar(" not in vivo
    campos = re.search(r"CAMPOS_COTACAO = \(([^)]*)\)", FONTE).group(1)
    assert '"pl"' not in campos and '"series"' not in campos      # o resto da tela fica com o preço de quando abriu
