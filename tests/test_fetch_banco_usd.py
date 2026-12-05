import datetime as dt
import json

import pytest

import utils.fetch_banco as fbanco
import utils.fetch_banco_usd as fbusd

HOJE = dt.date(2026, 12, 5)

TEXTO_DOC_USD = """Earnings Release 3Q26. Shareholders' equity attributable to controlling
shareholders: $5,000,000,000 (p. 10). Net income (loss) for the period: $1,091,600,000 (p. 5).
The 90-day non-performing loan (NPL) ratio was 7.3% in the quarter (p. 3). Total credit portfolio:
$41,600,000,000 (p. 3). Risk Adjusted NIM: 12.1% (p. 3). Coverage of 90+ NPLs was 234% (p. 2).
Expected credit loss: $1,668,500,000 (p. 5)."""


def _item(valor, trecho, pagina="p. 1"):
    return {"valor": valor, "trecho": trecho, "pagina": pagina}


def _resposta_vazia(**sobrescreve):
    base = {c: {"valor": "", "trecho": "", "pagina": ""} for c in fbanco.CAMPOS}
    base.update(sobrescreve)
    return json.dumps(base)


# --------------------------------------------------------------------- classificação / CIK


def test_eh_banco_moeda_estrangeira_detecta_bdr():
    info = {"industry": "Banks - Regional", "currency": "BRL", "country": "Cayman Islands"}
    assert fbusd.eh_banco_moeda_estrangeira(info) is True


def test_eh_banco_moeda_estrangeira_nao_marca_banco_br():
    info = {"industry": "Banks - Regional", "currency": "BRL", "country": "Brazil"}
    assert fbusd.eh_banco_moeda_estrangeira(info) is False


def test_eh_banco_moeda_estrangeira_nao_marca_nao_banco():
    info = {"industry": "Software", "currency": "BRL", "country": "Cayman Islands"}
    assert fbusd.eh_banco_moeda_estrangeira(info) is False


def test_eh_banco_moeda_estrangeira_nao_marca_cotacao_ja_em_usd():
    # EUA nativo (ex. um banco americano comum, cotado na própria moeda) - não é o caso do BDR.
    info = {"industry": "Banks - Regional", "currency": "USD", "country": "United States"}
    assert fbusd.eh_banco_moeda_estrangeira(info) is False


def test_cik_por_nome_casa_pelo_nome_nao_pelo_ticker():
    mapa = {
        "0": {"cik_str": 1691493, "ticker": "NU", "title": "Nu Holdings Ltd."},
        "1": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."},
    }
    achado = fbusd.cik_por_nome("Nu Holdings Ltd", {}, mapa=mapa)
    assert achado == ("0001691493", "Nu Holdings Ltd.")


def test_cik_por_nome_sem_match_devolve_none():
    assert fbusd.cik_por_nome("Empresa Que Nao Existe Ltd", {}, mapa={}) is None


# --------------------------------------------------------------------- extração (revisão cruzada)


def test_extrair_campos_banco_usd_descarta_trecho_nao_confirmado():
    resposta = _resposta_vazia(lucro_contabil=_item(1091600000.0, "trecho inventado que não existe"))
    resultado = fbusd.extrair_campos_banco_usd(TEXTO_DOC_USD, "FAKE34", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"] is None


def test_extrair_campos_banco_usd_descarta_pdd_sem_termo_conhecido():
    resposta = _resposta_vazia(pdd=_item(1.0, "Expected Loss Expenses"))
    resultado = fbusd.extrair_campos_banco_usd(TEXTO_DOC_USD, "FAKE34", chamar=lambda c: resposta)
    assert resultado["pdd"] is None


def test_extrair_campos_banco_usd_aceita_quando_tudo_bate():
    resposta = _resposta_vazia(
        periodo=_item("3T26", "3Q26"),
        lucro_contabil=_item(1091600000.0, "Net income (loss) for the period: $1,091,600,000", "p. 5"),
        patrimonio_liquido=_item(
            5000000000.0, "Shareholders' equity attributable to controlling shareholders: $5,000,000,000", "p. 10"),
        inadimplencia_90d=_item(7.3, "The 90-day non-performing loan (NPL) ratio was 7.3% in the quarter", "p. 3"),
    )
    resultado = fbusd.extrair_campos_banco_usd(TEXTO_DOC_USD, "FAKE34", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"]["valor"] == 1091600000.0
    assert resultado["patrimonio_liquido"]["valor"] == 5000000000.0
    assert resultado["inadimplencia_90d"]["valor"] == 7.3


def test_extrair_campos_banco_usd_revisado_descarta_quando_2_passagens_discordam():
    resp1 = _resposta_vazia(lucro_contabil=_item(1091600000.0, "Net income (loss) for the period: $1,091,600,000", "p. 5"))
    resp2 = _resposta_vazia(lucro_contabil=_item(999999999.0, "Net income (loss) for the period: $1,091,600,000", "p. 5"))
    chamadas = iter([resp1, resp2])
    resultado = fbusd.extrair_campos_banco_usd_revisado(TEXTO_DOC_USD, "FAKE34", chamar=lambda c: next(chamadas))
    assert resultado["lucro_contabil"] is None


# --------------------------------------------------------------------- montar/gravar


def _campos_completos():
    return {
        "periodo": _item("3T26", "3Q26"),
        "lucro_contabil": _item(1091600000.0, "x"),
        "linha_lucro": _item("Net income (loss) for the period", "x"),
        "acoes_total": None,
        "patrimonio_liquido": None,
        "dividendo_por_acao": None,
        "roe": None,
        "inadimplencia_90d": _item(7.3, "x", "p. 3"),
        "pdd": None,
        "custo_credito": _item(1668500000.0, "x", "p. 5"),
        "indice_cobertura": _item(234.0, "x", "p. 2"),
        "carteira_credito": _item(41600000000.0, "x", "p. 3"),
        "margem_financeira": _item(12.1, "x", "p. 3"),
        "basileia": None,
        "capital_principal": None,
        "_link": "https://www.sec.gov/Archives/edgar/data/1691493/exemplo/nupr3q26_6k.htm",
        "_data": "2026-11-12",
    }


def test_montar_banco_automatico_usd_sem_documento_devolve_none():
    resultado = fbusd.montar_banco_automatico_usd(
        "FAKE34", HOJE, nome_empresa="Fake Holdings Ltd.", localizar=lambda *a, **k: [])
    assert resultado is None


def test_montar_banco_automatico_usd_monta_periodo_e_resumo(monkeypatch):
    doc = {"link": "https://www.sec.gov/exemplo", "data": "2026-11-12", "texto": TEXTO_DOC_USD}
    monkeypatch.setattr(fbusd, "extrair_campos_banco_usd_revisado", lambda *a, **k: _campos_completos())
    resultado = fbusd.montar_banco_automatico_usd(
        "FAKE34", HOJE, nome_empresa="Fake Holdings Ltd.", localizar=lambda *a, **k: [doc])
    assert resultado["periodo"] == "3T26"
    assert "lucro_contabil" in resultado["resumo"]["preenchidos"]
    assert "patrimonio_liquido" in resultado["resumo"]["vazios"]


def test_gravar_banco_automatico_usd_grava_moeda_so_no_monetario(tmp_path):
    arq_dados = tmp_path / "dados_usd.json"
    arq_banco = tmp_path / "banco_usd.json"
    resultado = {"periodo": "3T26", "campos": _campos_completos()}
    assert fbusd.gravar_banco_automatico_usd(
        "FAKE34", resultado, HOJE, arq_dados_usd=arq_dados, arq_banco_usd=arq_banco) is True

    dados = json.loads(arq_dados.read_text(encoding="utf-8"))
    assert dados["FAKE34"]["moeda"] == "US$"
    assert dados["FAKE34"]["status"] == "incompleto"
    assert "faltam 3" in dados["FAKE34"]["motivo_incompleto"]
    assert dados["FAKE34"]["trimestres"][0]["lucro"] == 1091600000.0

    banco = json.loads(arq_banco.read_text(encoding="utf-8"))
    inds = banco["FAKE34"]["indicadores"]
    assert inds["inadimplencia_90d"]["unidade"] == "%"
    assert "moeda" not in inds["inadimplencia_90d"]  # regra do usuário: moeda só no monetário
    assert inds["carteira_credito"]["moeda"] == "US$"
    assert inds["custo_credito"]["moeda"] == "US$"


def test_gravar_banco_automatico_usd_fecha_ttm_com_4_trimestres(tmp_path):
    arq_dados = tmp_path / "dados_usd.json"
    arq_banco = tmp_path / "banco_usd.json"
    for i, tri in enumerate(("4T25", "1T26", "2T26", "3T26")):
        campos = _campos_completos()
        campos["periodo"] = _item(tri, tri)
        resultado = {"periodo": tri, "campos": campos}
        fbusd.gravar_banco_automatico_usd("FAKE34", resultado, HOJE, arq_dados_usd=arq_dados, arq_banco_usd=arq_banco)
    dados = json.loads(arq_dados.read_text(encoding="utf-8"))
    assert dados["FAKE34"]["status"] == "ok"
    assert dados["FAKE34"]["motivo_incompleto"] is None
    assert len(dados["FAKE34"]["trimestres"]) == 4


# --------------------------------------------------------------------- 4 travas + PR (draft)


def test_rodar_4_travas_detecta_ticker_apagado(tmp_path, monkeypatch):
    # TRAVA 1: ticker que já estava em origin/main (antes) some do arquivo gravado agora (depois).
    rel = "utils/dados_usd.json"
    depois_path = fbusd._RAIZ / rel
    conteudo_original = depois_path.read_text(encoding="utf-8") if depois_path.exists() else None
    try:
        depois_path.write_text(json.dumps({"FAKE34": {"trimestres": []}}), encoding="utf-8")

        def executar_fake(cmd, **kw):
            class R:
                returncode = 0
                stdout = json.dumps({"OLD34": {"trimestres": []}, "FAKE34": {"trimestres": []}})
            return R()

        veredito = fbusd.rodar_4_travas([rel], executar=executar_fake)
        assert veredito[rel]["passou"] is False
        assert "TRAVA 1 - ticker apagado" in veredito[rel]["falhas"]
        assert veredito[rel]["falhas"]["TRAVA 1 - ticker apagado"] == ["OLD34"]
    finally:
        if conteudo_original is None:
            depois_path.unlink(missing_ok=True)
        else:
            depois_path.write_text(conteudo_original, encoding="utf-8")


def test_abrir_pr_banco_usd_sem_token_nao_abre(monkeypatch):
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    assert fbusd.abrir_pr_banco_usd("FAKE34", "banco/fake34-usd-auto-20261205", {}, HOJE, {}) is None


def test_abrir_pr_banco_usd_passa_draft_true(monkeypatch):
    chamadas = []

    def executar_fake(cmd, **kw):
        chamadas.append(cmd)
        class R:
            returncode = 0
            stdout = json.dumps({"html_url": "https://github.com/x/y/pull/999"})
        if cmd[:2] == ["git", "status"]:
            R.stdout = "M utils/dados_usd.json\n"
        return R()

    url = fbusd.abrir_pr_banco_usd(
        "FAKE34", "banco/fake34-usd-auto-20261205",
        {"preenchidos": ["lucro_contabil"], "vazios": ["roe"]}, HOJE,
        {"utils/dados_usd.json": {"passou": True, "falhas": {}}},
        token="fake-token", executar=executar_fake)
    assert url == "https://github.com/x/y/pull/999"
    gh_api = next(c for c in chamadas if c[:2] == ["gh", "api"])
    assert "-F" in gh_api and "draft=true" in gh_api


# --------------------------------------------------------------------- fluxo completo (ticker fake)


def test_banco_fn_usd_real_fluxo_completo_simulado(monkeypatch):
    """Simula 'adicionar FAKE34' ponta a ponta: classificação -> montar -> gravar -> 4 travas ->
    abrir PR (DRAFT) -> volta pra main. Tudo mockado (sem rede, sem git/gh de verdade) - é o
    mesmo teste que comprova o robô "acorda sozinho" quando a Issue da fila abre."""
    info = {"industry": "Banks - Regional", "currency": "BRL", "country": "Cayman Islands",
           "longName": "Fake Holdings Ltd."}
    chamado = {"branch_criada": False, "voltou": False}

    monkeypatch.setattr(fbusd, "montar_banco_automatico_usd",
                        lambda t, h, **k: {"periodo": "3T26",
                                            "campos": _campos_completos(),
                                            "resumo": {"preenchidos": ["lucro_contabil", "inadimplencia_90d"],
                                                       "vazios": ["roe", "patrimonio_liquido"]}})
    monkeypatch.setattr(fbusd, "criar_branch_banco_usd",
                        lambda t, h: chamado.__setitem__("branch_criada", True) or "banco/fake34-usd-auto-20261205")
    monkeypatch.setattr(fbusd, "gravar_banco_automatico_usd", lambda *a, **k: True)
    monkeypatch.setattr(fbusd, "rodar_4_travas", lambda *a, **k: {"utils/dados_usd.json": {"passou": True, "falhas": {}}})
    monkeypatch.setattr(fbusd, "abrir_pr_banco_usd",
                        lambda *a, **k: "https://github.com/imoveispalmassc-wq/fintai/pull/999")
    monkeypatch.setattr(fbusd, "voltar_para_main_usd", lambda: chamado.__setitem__("voltou", True))
    monkeypatch.setattr(fbusd, "ja_tem_banco_usd", lambda t: False)

    resultado = fbusd.banco_fn_usd_real("FAKE34", HOJE, info=info, token="fake-token")

    assert resultado["pr_url"] == "https://github.com/imoveispalmassc-wq/fintai/pull/999"
    assert chamado["branch_criada"] is True
    assert chamado["voltou"] is True


def test_banco_fn_real_delega_para_usd_quando_moeda_estrangeira(monkeypatch):
    """`utils.fetch_banco.banco_fn_real` (o ponto já disparado por `fila-tickers.yml` no evento
    `issues: opened`) tem que delegar pro robô US$, nunca seguir pro caminho CVM/R$."""
    class FakeTicker:
        info = {"industry": "Banks - Regional", "currency": "BRL", "country": "Cayman Islands"}

    import yfinance as yf
    monkeypatch.setattr(yf, "Ticker", lambda s: FakeTicker())
    chamado = {}
    import utils.fetch_banco_usd as fb_usd_mod

    def _fake_usd_real(t, h, **k):
        chamado["ticker"] = t
        return {"pr_url": "https://x/pull/1"}

    monkeypatch.setattr(fb_usd_mod, "banco_fn_usd_real", _fake_usd_real)
    resultado = fbanco.banco_fn_real("FAKE34", HOJE)
    assert resultado == {"pr_url": "https://x/pull/1"}
    assert chamado["ticker"] == "FAKE34"
