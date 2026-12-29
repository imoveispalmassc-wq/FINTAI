"""Listas FINTAI EUA e Brasil (28/12/2026, pedido do usuário): até 30 ações de cada país, as que passam em mais etapas do Estudo."""
import datetime as dt
import json

import tela.estudo
from utils import lista_fintai, registro_estudo

HOJE = dt.date(2026, 12, 27)


def _a(ticker, passa=1, cresce=10.0, giro=1e9, bolsa=None):
    return {"ticker": ticker, "giro": giro, "bolsa": bolsa or ("São Paulo" if ticker.endswith(".SA") else "NasdaqGS"), "pregao": "2026-12-24", "passa": passa, 
            "ordem": {"antes": (-passa, False, False, False), "brasil": ticker.endswith(".SA"), "cresce": cresce, "pl": 10.0, "dy": 5.0}}


def test_o_limite_por_pais_na_ordem_do_estudo_uma_por_empresa_e_sem_reprovada():
    eua = [_a(f"T{n:02d}", cresce=100 - n, giro=1e9 + n) for n in range(lista_fintai.POR_PAIS + 2)] + [_a("DUAS", 2, 6.0)]
    brasil = [_a("BBDC4.SA", giro=8e8), _a("BBDC3.SA", cresce=99.0, giro=2e8), _a("RENT3.SA", cresce=20.0, giro=3e8), _a("ZERO3.SA", 0)]
    lista = lista_fintai.montar(eua + brasil)
    assert lista["eua"]["tickers"] == ["DUAS"] + [f"T{n:02d}" for n in range(lista_fintai.POR_PAIS - 1)]
    assert lista["brasil"]["tickers"] == ["RENT3.SA", "BBDC4.SA"]       # da empresa, a mais negociada; sobra vaga: não completa com reprovada


def test_so_bolsa_principal_e_com_liquidez():
    """28/12/2026, pedido do usuário: "liquidez é importante para a venda"."""
    a = [_a("MU", cresce=366.0, giro=25e9), _a("UPST", 2, giro=75e6), _a("OTC", 3, bolsa="OTC Markets OTCQX"), _a("CLS", bolsa="NYSE", giro=100e6), _a("SEMGIRO", 3, giro=None)]
    assert lista_fintai.montar(a)["eua"]["tickers"] == ["MU", "CLS"]
    dias = {"c": [10.0] * 70, "v": [1e6] * 69 + [9e9]}
    assert lista_fintai.giro({"series": {"1a": dias}}) == 1e7                              # um dia fora do normal não muda
    assert lista_fintai.giro({"series": {"1a": {"c": [10.0] * 20, "v": [1e6] * 20}}}) is None and lista_fintai.giro({}) is None


def test_tela_so_aceita_lista_boa_e_recente_e_um_pais_nao_derruba_o_outro():
    boa = lista_fintai.montar([_a("MU"), _a("PETR4.SA")])
    dia = dt.date(2026, 12, 24)
    assert lista_fintai.conferir(boa, HOJE) == {"eua": {"tickers": ["MU"], "pregao": dia}, "brasil": {"tickers": ["PETR4.SA"], "pregao": dia}}
    for ruim in (None, [], {}, {"eua": {"pregao": "x", "tickers": ["MU"]}}, {"eua": {"pregao": "2026-12-24", "tickers": []}}):
        assert lista_fintai.conferir(ruim, HOJE) == {}
    assert lista_fintai.conferir(boa, HOJE + dt.timedelta(days=30)) == {}
    so_eua = {"eua": boa["eua"]}
    assert list(lista_fintai.conferir({**boa, "brasil": {"pregao": "2026-12-24", "tickers": ["MU"]}}, HOJE)) == ["eua"]          # ação do país errado
    assert list(lista_fintai.conferir({**so_eua, "brasil": {"pregao": "2026-11-01", "tickers": ["PETR4.SA"]}}, HOJE)) == ["eua"]


def test_app_tem_um_botao_por_pais_dentro_do_limite_de_acoes():
    fonte = open("app.py", encoding="utf-8").read()
    assert 'key=f"abrir_fintai_{_p}"' in fonte and "else (_p,)" in fonte
    assert f"MAX_TICKERS = {lista_fintai.POR_PAIS}\n" in fonte


def test_as_tres_listas_ficam_sempre_a_vista_para_alternar():
    """28/12/2026, pedido do usuário (prints do BBAS3 e da Lista EUA): com ação digitada ou lista aberta, as 3 continuam na tela."""
    fonte = open("app.py", encoding="utf-8").read()
    antes, bloco = fonte.split('key="escolher_lista"):', 1)
    assert antes.splitlines()[-1].startswith("with st.container(")                     # sem condição: aparece até sem lista salva (29/12/2026)
    assert "fechar_lista if _e_ela else abrir_ou_avisar" in bloco and "Salvar na lista" in bloco
    assert bloco.split("if _aberta:")[0].count("fechar_lista if _e_ela else") == 3          # as 2 do laço contam uma vez; a da Ásia, outra


def test_minha_lista_le_a_lista_na_hora_do_toque():
    """29/12/2026: logo depois de salvar a primeira ação, o botão ainda dizia que a lista estava vazia."""
    from types import SimpleNamespace

    from tests.test_app import _carregar_funcao
    abrir, tocar = [], _carregar_funcao("abrir_ou_avisar")
    estado = {"lista": []}
    tocar.__globals__.update(st=SimpleNamespace(session_state=estado), abrir_lista=lambda: abrir.append(1))
    tocar()
    assert estado.pop("_lista_vazia") and not abrir
    estado["lista"] = ["PETR4.SA"]
    tocar()
    assert abrir and "_lista_vazia" not in estado


def test_robo_nao_troca_a_lista_com_leitura_incompleta(tmp_path):
    avaliadas = [_a("MU"), _a("PETR4.SA")]
    assert not registro_estudo.gravar_lista(tmp_path, avaliadas, 10)
    assert not registro_estudo.gravar_lista(tmp_path, avaliadas[:1], 1)
    assert not (tmp_path / "lista.json").exists()
    assert registro_estudo.gravar_lista(tmp_path, avaliadas, 4)
    assert lista_fintai.conferir(json.loads((tmp_path / "lista.json").read_text(encoding="utf-8")), HOJE)["eua"]["tickers"] == ["MU"]


def test_reprovada_no_crescimento_fica_fora_mesmo_passando_nas_outras(monkeypatch):
    """27/12/2026, pedido do usuário: a 1ª etapa é obrigatória."""
    monkeypatch.setattr(tela.estudo, "crescimento", lambda p: (False, "lucro caiu"))
    monkeypatch.setattr(tela.estudo, "conservador", lambda p: (True, ""))
    monkeypatch.setattr(tela.estudo, "quantitativo", lambda p: (True, ""))
    monkeypatch.setattr(tela.estudo, "falta", lambda *a: "")
    passa = tela.estudo.avaliar({})["passa"]
    assert passa == 0
    assert "eua" not in lista_fintai.montar([_a("MU", passa)])


def test_lista_fintai_abre_na_ordem_da_contagem_que_esta_na_tela():
    """28/12/2026, print do usuário: a AXIA3, com 0 de 3, aparecia no meio das que tinham 1 de 3."""
    import tela
    from tests.test_app import _carregar_funcao

    def linha(ticker, passa):
        return {"Ticker": ticker, "_ordem": {"antes": (-passa, False, False, False), "brasil": True, "cresce": 0.1, "pl": 10.0, "dy": 5.0}}
    f = _carregar_funcao("linhas_em_ordem")
    f.__globals__["tela"] = tela
    linhas = [{"Ticker": "RUIM", "_erro": "x"}, linha("AXIA3.SA", 0), linha("ITUB4.SA", 1), linha("RENT3.SA", 3)]
    assert [x["Ticker"] for x in f(linhas)] == ["RENT3.SA", "ITUB4.SA", "AXIA3.SA", "RUIM"]
    fonte = open("app.py", encoding="utf-8").read()
    assert fonte.count("resumo(tickers, _prontos, em_ordem=bool(_pronta and _da_lista) and _pais != \"asia\", nota=_nota)") == 2      # a lista da pessoa segue a ordem dela
