import datetime as dt
import json

import pytest

import utils.fetch_banco as fbanco

HOJE = dt.date(2026, 12, 4)

TEXTO_DOC = """Release de Resultados 3T26. Patrimônio Líquido Atribuído aos Acionistas
Controladores: R$ 50.000.000.000 (p. 10). Dividendos/JCP por Ação (Após IR): R$ 0,40 por ação
(p. 11). Despesa de PDD (Provisão para Devedores Dudosos): R$ 2.000.000.000 (p. 12). Lucro Líquido
Contábil: R$ 3.000.000.000 (p. 5). Índice de inadimplência 90 dias: 3,2% (p. 6)."""


def _item(valor, trecho, pagina="p. 1"):
    return {"valor": valor, "trecho": trecho, "pagina": pagina}


def test_valida_patrimonio_exige_controladores():
    assert fbanco._valida_patrimonio("atribuído aos acionistas controladores")
    assert fbanco._valida_patrimonio("attributable to controlling shareholders")
    assert not fbanco._valida_patrimonio("patrimônio líquido total consolidado")


def test_valida_pdd_so_termo_conhecido():
    assert fbanco._valida_pdd("Despesa de PDD do trimestre")
    assert fbanco._valida_pdd("Provisão para Devedores Dudosos")
    assert not fbanco._valida_pdd("Expected Loss Expenses")  # caso real do ITUB4, nunca conta


def test_valida_dividendo_exige_por_acao():
    assert fbanco._valida_dividendo_por_acao("R$ 0,40 por ação")
    assert fbanco._valida_dividendo_por_acao("$0.10 per share")
    assert not fbanco._valida_dividendo_por_acao("R$ 400 milhões em dividendos")


def test_confere_trecho_precisa_existir_no_documento():
    assert fbanco._confere_trecho("Lucro Líquido Contábil: R$ 3.000.000.000", TEXTO_DOC)
    assert not fbanco._confere_trecho("Lucro Líquido Contábil: R$ 999.999.999", TEXTO_DOC)


def test_extrair_campos_banco_descarta_trecho_nao_confirmado(monkeypatch):
    resposta = json.dumps({**{c: None for c in fbanco.CAMPOS},
                           "lucro_contabil": _item(3e9, "um trecho que não existe no documento")})
    resultado = fbanco.extrair_campos_banco(b"", TEXTO_DOC, "TESTE4", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"] is None


def test_extrair_campos_banco_descarta_pdd_sem_convencao(monkeypatch):
    resposta = json.dumps({**{c: None for c in fbanco.CAMPOS},
                           "pdd": _item(2e9, "Expected Loss Expenses")})
    resultado = fbanco.extrair_campos_banco(b"", TEXTO_DOC, "TESTE4", chamar=lambda c: resposta)
    assert resultado["pdd"] is None


def test_extrair_campos_banco_aceita_quando_tudo_bate():
    resposta = json.dumps({**{c: None for c in fbanco.CAMPOS},
                           "lucro_contabil": _item(3e9, "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5"),
                           "patrimonio_liquido": _item(
                               5e10, "Patrimônio Líquido Atribuído aos Acionistas Controladores: "
                               "R$ 50.000.000.000", "p. 10")})
    resultado = fbanco.extrair_campos_banco(b"", TEXTO_DOC, "TESTE4", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"]["valor"] == 3e9
    assert resultado["patrimonio_liquido"]["valor"] == 5e10


def test_esquema_banco_fica_dentro_do_limite_de_parametros_com_union():
    # a API recusa schema com mais de 16 parâmetros com union/anyOf - "valor" não pode voltar a
    # ter union (number|string) além da union externa (null|objeto) de cada um dos 15 campos.
    def contar_unions(obj):
        n = 0
        if isinstance(obj, dict):
            if "anyOf" in obj or isinstance(obj.get("type"), list):
                n += 1
            n += sum(contar_unions(v) for v in obj.values())
        elif isinstance(obj, list):
            n += sum(contar_unions(v) for v in obj)
        return n

    assert contar_unions(fbanco._ESQUEMA_BANCO) <= 16


def test_extrair_campos_banco_converte_valor_string_em_numero():
    # schema real manda "valor" sempre como string (sem union number|string, por causa do limite
    # de parâmetros com union da API) - o código converte pra número.
    resposta = json.dumps({**{c: None for c in fbanco.CAMPOS},
                           "lucro_contabil": _item("3000000000", "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")})
    resultado = fbanco.extrair_campos_banco(b"", TEXTO_DOC, "TESTE4", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"]["valor"] == 3e9
    assert isinstance(resultado["lucro_contabil"]["valor"], float)


def test_extrair_campos_banco_descarta_valor_nao_numerico():
    resposta = json.dumps({**{c: None for c in fbanco.CAMPOS},
                           "lucro_contabil": _item("não disponível", "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")})
    resultado = fbanco.extrair_campos_banco(b"", TEXTO_DOC, "TESTE4", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"] is None


def test_extrair_campos_banco_trata_3_strings_vazias_como_campo_ausente():
    # schema real não tem mais "null" (a union null|objeto estourava o limite de parâmetros com
    # union da API) - o campo ausente vem como objeto com as 3 strings vazias, não null.
    resposta = json.dumps({**{c: _item("", "", "") for c in fbanco.CAMPOS},
                           "lucro_contabil": _item("3000000000", "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")})
    resultado = fbanco.extrair_campos_banco(b"", TEXTO_DOC, "TESTE4", chamar=lambda c: resposta)
    assert resultado["lucro_contabil"]["valor"] == 3e9
    assert resultado["roe"] is None


def test_revisao_cruzada_mantem_so_quando_concordam():
    chamadas = [
        json.dumps({**{c: None for c in fbanco.CAMPOS},
                   "lucro_contabil": _item(3e9, "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")}),
        json.dumps({**{c: None for c in fbanco.CAMPOS},
                   "lucro_contabil": _item(3e9, "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")}),
    ]
    resultado = fbanco.extrair_campos_banco_revisado(b"", TEXTO_DOC, "TESTE4",
                                                     chamar=lambda c: chamadas.pop(0))
    assert resultado["lucro_contabil"]["valor"] == 3e9


def test_revisao_cruzada_descarta_quando_discordam():
    chamadas = [
        json.dumps({**{c: None for c in fbanco.CAMPOS},
                   "lucro_contabil": _item(3e9, "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")}),
        json.dumps({**{c: None for c in fbanco.CAMPOS},
                   "lucro_contabil": _item(9e9, "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")}),
    ]
    resultado = fbanco.extrair_campos_banco_revisado(b"", TEXTO_DOC, "TESTE4",
                                                     chamar=lambda c: chamadas.pop(0))
    assert resultado["lucro_contabil"] is None


def test_revisao_cruzada_descarta_quando_uma_passagem_nao_acha():
    chamadas = [
        json.dumps({**{c: None for c in fbanco.CAMPOS},
                   "lucro_contabil": _item(3e9, "Lucro Líquido Contábil: R$ 3.000.000.000", "p. 5")}),
        json.dumps({c: None for c in fbanco.CAMPOS}),
    ]
    resultado = fbanco.extrair_campos_banco_revisado(b"", TEXTO_DOC, "TESTE4",
                                                     chamar=lambda c: chamadas.pop(0))
    assert resultado["lucro_contabil"] is None


def test_localizar_releases_br_sem_cnpj_devolve_vazio(monkeypatch):
    monkeypatch.setattr(fbanco, "cnpj_do_ticker", lambda ticker, hoje: None)
    assert fbanco.localizar_releases_br("XXXX4", HOJE) == []


def test_localizar_releases_br_baixa_e_extrai_texto():
    docs_fn = lambda cnpj, hoje: [
        {"link": "https://x/1.pdf", "data": "2026-11-01", "tipo": "Press-release",
         "assunto": "Release de Resultados 3T26"},
        {"link": "https://x/2.pdf", "data": "2026-08-01", "tipo": "Press-release",
         "assunto": "Release de Resultados 2T26"}]
    baixar_fn = lambda link: b"%PDF-fake"
    texto_fn = lambda pdf: "texto do documento"
    releases = fbanco.localizar_releases_br("TEST4", HOJE, cnpj="00.000.000/0001-00",
                                            documentos_fn=docs_fn, baixar_fn=baixar_fn, texto_fn=texto_fn)
    assert len(releases) == 2 and releases[0]["texto"] == "texto do documento"


def test_localizar_releases_br_pula_doc_que_falha_download_nas_3_tentativas():
    def baixar_fn(link):
        if "1" in link:
            raise ValueError("não é PDF")
        return b"%PDF-fake"
    docs_fn = lambda cnpj, hoje: [
        {"link": "https://x/1.pdf", "data": "2026-11-01", "tipo": "Press-release",
         "assunto": "Release de Resultados 3T26"},
        {"link": "https://x/2.pdf", "data": "2026-08-01", "tipo": "Press-release",
         "assunto": "Release de Resultados 2T26"}]
    releases = fbanco.localizar_releases_br("TEST4", HOJE, cnpj="00.000.000/0001-00",
                                            documentos_fn=docs_fn, baixar_fn=baixar_fn,
                                            texto_fn=lambda pdf: "texto", dormir=lambda s: None)
    assert len(releases) == 1 and releases[0]["link"] == "https://x/2.pdf"


def test_baixar_com_retry_tenta_de_novo_antes_de_desistir():
    """Achado real com SANB11 (04/12/2026): a CVM às vezes devolve erro numa tentativa isolada -
    o MESMO link funcionou na 2ª tentativa."""
    chamadas = []

    def baixar_fn(link):
        chamadas.append(link)
        if len(chamadas) == 1:
            raise ValueError("não é PDF (página de erro)")
        return b"%PDF-ok"

    dormiu = []
    resultado = fbanco._baixar_com_retry("https://x/1.pdf", baixar_fn, dormir=dormiu.append)
    assert resultado == b"%PDF-ok" and len(chamadas) == 2 and dormiu == [1.5]


def test_baixar_com_retry_tenta_3_vezes_antes_de_desistir():
    chamadas = []

    def baixar_fn(link):
        chamadas.append(link)
        raise ValueError("não é PDF (página de erro)")

    dormiu = []
    with pytest.raises(ValueError):
        fbanco._baixar_com_retry("https://x/1.pdf", baixar_fn, dormir=dormiu.append)
    assert len(chamadas) == 3 and dormiu == [1.5, 1.5]


def test_escolhe_documentos_por_trimestre_1_por_trimestre_prioriza_pt():
    """Achado real com SANB11 (04/12/2026): a empresa publica apresentação PT, apresentação EN,
    release PT e release EN do MESMO trimestre - os primeiros documentos não podem ser 4 versões
    do mesmo trimestre, senão o robô nunca chega nos trimestres mais antigos. Dedup por
    TRIMESTRE (lido do assunto), nunca por data (um trimestre pode ter mais de uma data, ex.
    reapresentação)."""
    docs = [
        {"data": "2026-10-28", "tipo": "Apresentações a analistas/agentes do mercado",
         "assunto": "Apresentação de Resultados 3T26 - Versão em Português", "link": "a"},
        {"data": "2026-10-28", "tipo": "Apresentações a analistas/agentes do mercado",
         "assunto": "Apresentação de Resultados 3T26 - Versão em Inglês", "link": "b"},
        {"data": "2026-10-28", "tipo": "Press-release",
         "assunto": "Release de Resultados 3T26 - Versão em Português", "link": "c"},
        {"data": "2026-10-29", "tipo": "Press-release",  # mesmo trimestre, data diferente (reapresentação)
         "assunto": "Release de Resultados 3T26 - Versão em Inglês", "link": "d"},
        {"data": "2026-07-29", "tipo": "Press-release", "assunto": "Release de Resultados 2T26", "link": "e"},
    ]
    resultado = fbanco._escolher_documentos_por_trimestre(docs, max_trimestres=4)
    assert [d["link"] for d in resultado] == ["c", "e"]


def test_escolhe_documentos_por_trimestre_para_ao_achar_max_trimestres():
    docs = [{"data": "x", "tipo": "Press-release", "assunto": f"Release de Resultados {t}", "link": t}
           for t in ("3T26", "2T26", "1T26", "4T25", "3T25")]
    resultado = fbanco._escolher_documentos_por_trimestre(docs, max_trimestres=4)
    assert [d["link"] for d in resultado] == ["3T26", "2T26", "1T26", "4T25"]


def test_escolhe_documentos_por_trimestre_normaliza_q_e_t():
    """Achado real com SANB11 (04/12/2026): "Release de Resultados 2T26" (PT) e
    "Earnings_Release 2Q26" (EN) são o MESMO trimestre - sem normalizar Q->T viravam 2 grupos."""
    docs = [{"data": "2026-07-29", "tipo": "Press-release", "assunto": "Release de Resultados 2T26", "link": "pt"},
           {"data": "2026-07-29", "tipo": "Press-release", "assunto": "Earnings_Release 2Q26", "link": "en"}]
    resultado = fbanco._escolher_documentos_por_trimestre(docs, max_trimestres=4)
    assert [d["link"] for d in resultado] == ["pt"]


def test_escolhe_documentos_por_trimestre_ignora_doc_sem_trimestre_identificavel():
    docs = [{"data": "x", "tipo": "Fato Relevante", "assunto": "Comunicado qualquer", "link": "sem-trimestre"},
           {"data": "y", "tipo": "Press-release", "assunto": "Release de Resultados 3T26", "link": "3T26"}]
    resultado = fbanco._escolher_documentos_por_trimestre(docs, max_trimestres=4)
    assert [d["link"] for d in resultado] == ["3T26"]


def _doc(periodo, lucro, link, patrimonio=None, dividendo=None, acoes=None, extra=None):
    campos = {c: None for c in fbanco.CAMPOS}
    campos["periodo"] = _item(periodo, f"documento do trimestre {periodo}")
    campos["lucro_contabil"] = _item(lucro, "Lucro Líquido Contábil: R$ X", "p. 5")
    campos["linha_lucro"] = _item("Lucro Líquido Contábil", "Lucro Líquido Contábil: R$ X", "p. 5")
    if patrimonio is not None:
        campos["patrimonio_liquido"] = _item(
            patrimonio, "Patrimônio Líquido Atribuído aos Acionistas Controladores: R$ Y", "p. 10")
    if dividendo is not None:
        campos["dividendo_por_acao"] = _item(dividendo, "R$ 0,40 por ação", "p. 11")
    if acoes is not None:
        campos["acoes_total"] = _item(acoes, "Total de ações: N", "p. 1")
    if extra:
        campos.update(extra)
    return {"pdf": b"%PDF-fake", "texto": "x", "link": link, "data": "01/11/2026"}, campos


def test_montar_banco_automatico_sem_releases_devolve_none():
    assert fbanco.montar_banco_automatico("TEST4", HOJE, localizar=lambda t, h: []) is None


def test_montar_banco_automatico_ignora_periodo_invalido(monkeypatch):
    doc, campos = _doc("não-é-periodo", 3e9, "https://x/1.pdf")
    monkeypatch.setattr(fbanco, "extrair_campos_banco_revisado", lambda *a, **k: campos)
    assert fbanco.montar_banco_automatico("TEST4", HOJE, localizar=lambda t, h: [doc]) is None


def test_montar_banco_automatico_monta_resumo_preenchido_vazio(monkeypatch):
    doc, campos = _doc("3T26", 3e9, "https://x/1.pdf", patrimonio=5e10)
    monkeypatch.setattr(fbanco, "extrair_campos_banco_revisado", lambda *a, **k: campos)
    resultado = fbanco.montar_banco_automatico("TEST4", HOJE, localizar=lambda t, h: [doc])
    assert resultado is not None
    assert "lucro_contabil" in resultado["resumo"]["preenchidos"]
    assert "patrimonio_liquido" in resultado["resumo"]["preenchidos"]
    assert "pdd" in resultado["resumo"]["vazios"]


def test_montar_banco_automatico_nao_sobrescreve_trimestre_de_doc_mais_antigo(monkeypatch):
    doc_novo, campos_novo = _doc("3T26", 3e9, "https://x/novo.pdf")
    doc_velho, campos_velho = _doc("3T26", 999e9, "https://x/velho.pdf")  # mesmo período, doc mais antigo
    fila = [campos_novo, campos_velho]
    monkeypatch.setattr(fbanco, "extrair_campos_banco_revisado", lambda *a, **k: fila.pop(0))
    resultado = fbanco.montar_banco_automatico("TEST4", HOJE, localizar=lambda t, h: [doc_novo, doc_velho])
    assert resultado["trimestres"]["3T26"]["lucro_contabil"]["valor"] == 3e9


def _resultado_4_trimestres(tmp_prefix=""):
    trimestres = {}
    for i, (periodo, lucro, div, pat) in enumerate([
            ("4T25", 1e9, 0.10, 40e9), ("1T26", 1.1e9, 0.11, 41e9),
            ("2T26", 1.2e9, 0.12, 42e9), ("3T26", 1.3e9, 0.13, 43e9)]):
        campos = {c: None for c in fbanco.CAMPOS}
        campos["lucro_contabil"] = _item(lucro, "x", "p. 5")
        campos["linha_lucro"] = _item("Lucro Líquido Contábil", "x")
        campos["dividendo_por_acao"] = _item(div, "R$ por ação", "p. 11")
        campos["patrimonio_liquido"] = _item(pat, "controladores", "p. 10")
        if periodo == "3T26":
            campos["acoes_total"] = _item(1_000_000_000, "x", "p. 1")
            campos["inadimplencia_90d"] = _item(3.5, "x", "p. 6")
            campos["roe"] = _item(20.0, "x", "p. 7")
        campos["_link"] = f"https://x/{periodo}.pdf"
        campos["_data"] = "01/11/2026"
        trimestres[periodo] = campos
    preenchidos = ["lucro_contabil", "linha_lucro", "dividendo_por_acao", "patrimonio_liquido",
                  "acoes_total", "inadimplencia_90d", "roe"]
    vazios = sorted(set(fbanco.CAMPOS) - {"periodo"} - set(preenchidos))
    return {"trimestres": trimestres, "resumo": {"preenchidos": preenchidos, "vazios": vazios}}


def test_gravar_banco_automatico_cria_as_5_entradas(tmp_path):
    resultado = _resultado_4_trimestres()
    arqs = {nome: tmp_path / f"{nome}.json" for nome in
           ("banco", "biblioteca", "contabil_config", "contabil", "dados_fixos")}
    for a in arqs.values():
        a.write_text("{}", encoding="utf-8")
    ok = fbanco.gravar_banco_automatico(
        "TEST4", resultado, HOJE, arq_banco=arqs["banco"], arq_biblioteca=arqs["biblioteca"],
        arq_contabil_config=arqs["contabil_config"], arq_contabil=arqs["contabil"],
        arq_dados_fixos=arqs["dados_fixos"])
    assert ok is True

    banco = json.loads(arqs["banco"].read_text(encoding="utf-8"))
    assert banco["TEST4"]["inadimplencia_90d"]["valor"] == 3.5

    contabil = json.loads(arqs["contabil"].read_text(encoding="utf-8"))
    assert contabil["TEST4"]["status"] == "ok"
    assert contabil["TEST4"]["lucro_12m"] == pytest.approx(1e9 + 1.1e9 + 1.2e9 + 1.3e9)
    assert contabil["TEST4"]["acoes"] == 1_000_000_000

    fixos = json.loads(arqs["dados_fixos"].read_text(encoding="utf-8"))
    assert fixos["TEST4"]["dividendo_12m"] == pytest.approx(0.10 + 0.11 + 0.12 + 0.13, rel=1e-6)
    assert fixos["TEST4"]["patrimonio_liquido"] == 43e9
    assert len(fixos["TEST4"]["patrimonio_trimestres"]) == 4

    biblioteca = json.loads(arqs["biblioteca"].read_text(encoding="utf-8"))
    assert set(biblioteca["TEST4"]["banco_lucro_trimestral"]["valor"]["serie"]) == {
        "4T25", "1T26", "2T26", "3T26"}


def test_gravar_banco_automatico_nao_apaga_outro_ticker(tmp_path):
    resultado = _resultado_4_trimestres()
    arq_banco = tmp_path / "banco.json"
    arq_banco.write_text(json.dumps({"OUTRO4": {"inadimplencia_90d": {"valor": 1}}}), encoding="utf-8")
    outros = {nome: tmp_path / f"{nome}.json" for nome in
             ("biblioteca", "contabil_config", "contabil", "dados_fixos")}
    for a in outros.values():
        a.write_text("{}", encoding="utf-8")
    fbanco.gravar_banco_automatico("TEST4", resultado, HOJE, arq_banco=arq_banco,
                                   arq_biblioteca=outros["biblioteca"],
                                   arq_contabil_config=outros["contabil_config"],
                                   arq_contabil=outros["contabil"], arq_dados_fixos=outros["dados_fixos"])
    banco = json.loads(arq_banco.read_text(encoding="utf-8"))
    assert "OUTRO4" in banco and "TEST4" in banco


def test_gravar_banco_automatico_dividendo_vazio_quando_nao_tem_4_trimestres(tmp_path):
    resultado = _resultado_4_trimestres()
    del resultado["trimestres"]["4T25"]["dividendo_por_acao"]
    arqs = {nome: tmp_path / f"{nome}.json" for nome in
           ("banco", "biblioteca", "contabil_config", "contabil", "dados_fixos")}
    for a in arqs.values():
        a.write_text("{}", encoding="utf-8")
    fbanco.gravar_banco_automatico("TEST4", resultado, HOJE, arq_banco=arqs["banco"],
                                   arq_biblioteca=arqs["biblioteca"], arq_contabil_config=arqs["contabil_config"],
                                   arq_contabil=arqs["contabil"], arq_dados_fixos=arqs["dados_fixos"])
    fixos = json.loads(arqs["dados_fixos"].read_text(encoding="utf-8"))
    assert fixos["TEST4"]["dividendo_12m"] is None
    assert fixos["TEST4"]["dividendo_motivo"]


def test_ja_tem_banco(tmp_path):
    arq = tmp_path / "banco.json"
    arq.write_text(json.dumps({"TEST4": {"inadimplencia_90d": {"valor": 1}}}), encoding="utf-8")
    assert fbanco.ja_tem_banco("TEST4", arq_banco=arq) is True
    assert fbanco.ja_tem_banco("OUTRO4", arq_banco=arq) is False


def test_banco_fn_real_ignora_ticker_nao_banco(monkeypatch):
    class FakeTicker:
        info = {"industry": "Software"}

    monkeypatch.setattr(fbanco, "yf", type("m", (), {"Ticker": lambda s: FakeTicker()}), raising=False)
    import yfinance as yf
    monkeypatch.setattr(yf, "Ticker", lambda s: FakeTicker())
    assert fbanco.banco_fn_real("TOTS3", HOJE) is None


def test_banco_fn_real_pula_ticker_ja_processado(monkeypatch):
    class FakeTicker:
        info = {"industry": "Banks - Regional"}

    import yfinance as yf
    monkeypatch.setattr(yf, "Ticker", lambda s: FakeTicker())
    monkeypatch.setattr(fbanco, "ja_tem_banco", lambda ticker: True)
    assert fbanco.banco_fn_real("SANB11", HOJE) is None


def test_banco_fn_real_formato_invalido_devolve_none():
    assert fbanco.banco_fn_real("ticker invalido!!", HOJE) is None


def test_banco_fn_real_volta_para_main_mesmo_se_gravar_falhar(monkeypatch):
    class FakeTicker:
        info = {"industry": "Banks - Regional"}

    import yfinance as yf
    monkeypatch.setattr(yf, "Ticker", lambda s: FakeTicker())
    monkeypatch.setattr(fbanco, "ja_tem_banco", lambda ticker: False)
    monkeypatch.setattr(fbanco, "montar_banco_automatico", lambda t, h: {"trimestres": {}, "resumo": {}})
    monkeypatch.setattr(fbanco, "criar_branch_banco", lambda t, h: "banco/teste-auto-20261204")
    monkeypatch.setattr(fbanco, "gravar_banco_automatico", lambda *a, **k: False)
    chamado = {"voltou": False}
    monkeypatch.setattr(fbanco, "voltar_para_main", lambda: chamado.__setitem__("voltou", True))
    resultado = fbanco.banco_fn_real("SANB11", HOJE)
    assert resultado["motivo"]
    assert chamado["voltou"] is True
