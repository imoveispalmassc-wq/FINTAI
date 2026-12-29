"""Trava de segurança pros PRs do Automático (pedida pelo usuário, 28/11/2026): 4 travas, nenhuma
pode falhar pra mergear. Ver utils/revisao_pr.py para a explicação de cada uma."""
import pytest

from utils.revisao_pr import (
    base_gaap_trocada_por_ajustada,
    fonte_oficial_rastreavel,
    marcacoes_apagadas,
    revisar,
    tickers_removidos,
    tickers_trocados,
    valores_regredidos,
)


def test_trava1_detecta_ticker_apagado():
    antes = {"PETR4": {"lpa_ttm": 3.0}, "BBAS3": {"lpa_ttm": 2.18}}
    depois = {"BBAS3": {"lpa_ttm": 2.18}}
    assert tickers_removidos(antes, depois) == ["PETR4"]


def test_trava1_passa_sem_ticker_apagado():
    antes = {"PETR4": {"lpa_ttm": 3.0}}
    depois = {"PETR4": {"lpa_ttm": 3.0}, "BBAS3": {"lpa_ttm": 2.18}}
    assert tickers_removidos(antes, depois) == []


def test_trava2_detecta_valor_regredido_mesmo_periodo():
    antes = {"TGT": {"trimestre_ref": "3T26", "lpa_ttm": 10.77}}
    depois = {"TGT": {"trimestre_ref": "3T26", "lpa_ttm": 10.76}}
    achados = valores_regredidos(antes, depois)
    assert achados == [{"ticker": "TGT", "campo": "lpa_ttm", "antes": 10.77, "depois": 10.76,
                        "periodo": {"trimestre_ref": "3T26"}}]


def test_trava2_periodo_novo_nunca_e_regressao_mesmo_com_valor_menor():
    antes = {"TGT": {"trimestre_ref": "2T26", "lpa_ttm": 10.77}}
    depois = {"TGT": {"trimestre_ref": "3T26", "lpa_ttm": 9.50}}
    assert valores_regredidos(antes, depois) == []


def test_trava2_biblioteca_json_campo_aninhado():
    antes = {"BBAS3": {"lpa_atual": {"periodo": "3T26", "valor": 0.21}}}
    depois = {"BBAS3": {"lpa_atual": {"periodo": "3T26", "valor": 0.19}}}
    achados = valores_regredidos(antes, depois)
    assert achados[0]["campo"] == "lpa_atual.valor"
    assert achados[0]["antes"] == 0.21 and achados[0]["depois"] == 0.19


def test_trava3_sem_link_falha():
    assert fonte_oficial_rastreavel({"valor": 10.77}) is False


def test_trava3_com_link_passa():
    assert fonte_oficial_rastreavel({"valor": 10.77, "link": "https://sec.gov/x"}) is True


def test_trava4_detecta_ticker_trocado_mesmo_link_e_valor():
    depois = {
        "GOOGL": {"lpa_atual": {"valor": 19.16, "link": "https://x.com/msft-release"}},
        "MSFT": {"lpa_atual": {"valor": 19.16, "link": "https://x.com/msft-release"}},
    }
    achados = tickers_trocados(depois)
    assert len(achados) == 1
    assert achados[0]["tickers"] == ["GOOGL", "MSFT"]


def test_trava4_mesmo_link_valores_diferentes_nao_e_troca():
    depois = {
        "GOOGL": {"lpa_atual": {"valor": 19.03, "link": "https://x.com/release"}},
        "MSFT": {"lpa_atual": {"valor": 19.16, "link": "https://x.com/release"}},
    }
    assert tickers_trocados(depois) == []


def test_trava4_valor_em_serie_dict_nao_quebra_nem_conta_como_troca():
    # biblioteca.json guarda série trimestral como "valor": {"periodoAtual": ..., "serie": {...}} -
    # não é hashable e não faz sentido comparar por igualdade de dict pra achar troca de ticker
    # (achado rodando contra SANB11 pela 1a vez, PR #138: TypeError: unhashable type: 'dict').
    depois = {
        "SANB11": {"banco_roe": {"link": "https://rad.cvm.gov.br/x",
                                  "valor": {"periodoAtual": "3T26", "serie": {"3T26": 17.0}}}},
        "ITUB4": {"banco_roe": {"link": "https://rad.cvm.gov.br/y",
                                 "valor": {"periodoAtual": "3T26", "serie": {"3T26": 21.0}}}},
    }
    assert tickers_trocados(depois) == []


def test_revisar_passa_nas_4_travas():
    antes = {"BBAS3": {"lpa_atual": {"periodo": "3T26", "valor": 0.21, "link": "https://sec.gov/x"}}}
    depois = {
        "BBAS3": {"lpa_atual": {"periodo": "3T26", "valor": 0.21, "link": "https://sec.gov/x"}},
        "PETR4": {"lpa_atual": {"periodo": "3T26", "valor": 1.50, "link": "https://rad.cvm.gov.br/y"}},
    }
    v = revisar(antes, depois)
    assert v["passou"] is True
    assert v["falhas"] == {}


def test_revisar_falha_relata_o_motivo():
    antes = {"PETR4": {"lpa_atual": {"periodo": "3T26", "valor": 1.5, "link": "https://rad.cvm.gov.br/y"}}}
    depois = {}  # PETR4 sumiu
    v = revisar(antes, depois)
    assert v["passou"] is False
    assert "TRAVA 1 - ticker apagado" in v["falhas"]
    assert v["falhas"]["TRAVA 1 - ticker apagado"] == ["PETR4"]


# ------------------------------------------------------------ TRAVA 2 (dentro do registro) - achada no PR #88
# (29/11/2026): BBAS3/TGT perderam last_updated/updated_by/source_date/correcao sem a trava mecânica detectar,
# porque ela só olhava campos numéricos e link/url no nível raiz do registro.
def test_marcacoes_apagadas_detecta_perda_de_last_updated():
    antes = {"TGT": {"lpa_12m": 10.77, "last_updated": "27/11/2026 às 10:30",
                     "updated_by": "robo-claude-10h", "source_date": "18/11/2026"}}
    depois = {"TGT": {"lpa_12m": 10.77}}
    achados = marcacoes_apagadas(antes, depois)
    campos = {a["campo"] for a in achados}
    assert campos == {"last_updated", "updated_by", "source_date"}


def test_marcacoes_apagadas_passa_quando_preservadas():
    antes = {"TGT": {"lpa_12m": 10.77, "last_updated": "27/11/2026 às 10:30"}}
    depois = {"TGT": {"lpa_12m": 10.77, "last_updated": "27/11/2026 às 10:30", "atualizado_em": "29/11 08:55"}}
    assert marcacoes_apagadas(antes, depois) == []


def test_revisar_falha_quando_pr_apaga_marcacao_mesmo_sem_regressao_numerica():
    antes = {"BBAS3": {"lucro_12m": 4.39e9, "last_updated": "22/11/2026 às 11:35",
                       "updated_by": "robo-claude-10h", "source_date": "11/11/2026", "correcao": "nota"}}
    depois = {"BBAS3": {"lucro_12m": 4.39e9}}  # mesmo valor numérico, só a marcação sumiu
    v = revisar(antes, depois)
    assert v["passou"] is False
    assert "TRAVA 2 - marcação apagada" in v["falhas"]


def test_trava3_acha_link_dentro_de_trimestres():
    # contabil_br.json/dados_fixos.json guardam o link POR TRIMESTRE, não no nível raiz do
    # registro (achado rodando a TRAVA 3 pela 1a vez contra SANB11, PR #138).
    registro = {"status": "ok", "lucro_12m": 1e9,
                "trimestres": [{"tri": "3T26", "lucro": 1e9, "url": "https://rad.cvm.gov.br/x"}]}
    assert fonte_oficial_rastreavel(registro) is True


def test_trava3_sem_link_nem_em_trimestres_falha():
    registro = {"status": "ok", "lucro_12m": 1e9,
                "trimestres": [{"tri": "3T26", "lucro": 1e9}]}
    assert fonte_oficial_rastreavel(registro) is False


def test_trava3_acha_link_dentro_de_indicadores_formato_manual():
    # banco.json guarda o cadastro manual (BBAS3/BBDC4/ITUB4/BBDC3) como {"ri": [...],
    # "indicadores": {chave: {..., "link": ...}}} - sem link/url no nível raiz nem em "trimestres"
    # (achado rodando a TRAVA 3 pela 1a vez contra BBDC3, PR #142).
    registro = {"ri": ["bradescori.com.br"],
                "indicadores": {"basileia": {"valor": 16.0, "link": "https://www.rad.cvm.gov.br/x"}}}
    assert fonte_oficial_rastreavel(registro) is True


def test_trava3_indicadores_sem_nenhum_link_falha():
    registro = {"ri": ["bradescori.com.br"],
                "indicadores": {"basileia": {"valor": 16.0}}}
    assert fonte_oficial_rastreavel(registro) is False


def test_revisar_isenta_trava3_so_pro_arquivo_na_allowlist():
    # contabil_br_config.json nunca carrega link/url próprio por design (a fonte real fica no
    # contabil_br.json) - só esse arquivo, por nome explícito, fica isento da TRAVA 3.
    antes = {"ITUB4": {"linha": "Lucro líquido contábil", "fonte": "Itaú RAO"}}
    depois = {"ITUB4": {"linha": "Lucro líquido contábil", "fonte": "Itaú RAO"},
              "SANB11": {"linha": "Lucro líquido contábil", "fonte": "CVM (IPE)"}}
    v_isento = revisar(antes, depois, arquivo="contabil_br_config.json")
    assert v_isento["passou"] is True
    v_outro_arquivo = revisar(antes, depois, arquivo="dados_fixos.json")
    assert v_outro_arquivo["passou"] is False
    assert "TRAVA 3 - sem fonte rastreável" in v_outro_arquivo["falhas"]


def test_trava5_detecta_gaap_trocado_por_ajustado():
    # CLAUDE.md 2.4: "O LPA da tela é SEMPRE o contábil (GAAP) TTM" - um ticker que já era contábil
    # nunca pode virar ajustado/recorrente no mesmo campo "base" (modo ausência, 06/12/2026).
    antes = {"MU": {"base": "GAAP", "lpa_12m": 1.5}}
    depois = {"MU": {"base": "Non-GAAP (adjusted)", "lpa_12m": 1.9}}
    achados = base_gaap_trocada_por_ajustada(antes, depois)
    assert achados == [{"ticker": "MU", "base_antes": "GAAP", "base_depois": "Non-GAAP (adjusted)"}]
    v = revisar(antes, depois)
    assert v["passou"] is False
    assert "TRAVA 5 - GAAP trocado por ajustado" in v["falhas"]


def test_trava5_passa_quando_continua_contabil():
    antes = {"PETR4": {"base": "contábil", "lpa_12m": 3.0}}
    depois = {"PETR4": {"base": "contábil", "lpa_12m": 3.2}}
    assert base_gaap_trocada_por_ajustada(antes, depois) == []


def test_trava5_nao_falsoposivo_sem_campo_base():
    antes = {"XP": {"lpa_12m": 1.0}}
    depois = {"XP": {"lpa_12m": 1.1}}
    assert base_gaap_trocada_por_ajustada(antes, depois) == []


def test_cli_main_roda_as_travas_de_verdade(tmp_path, monkeypatch):
    # Achado corrigindo o "modo ausência" (06/12/2026): utils/revisao_pr.py não tinha CLI nenhuma -
    # `python utils/revisao_pr.py --ciclo 1 --base origin/main` (chamado no ttm_diario.yml) sempre
    # "passava" porque o arquivo só definia funções. Este teste garante que `_main` de verdade roda
    # `revisar()` e devolve o código de saída certo.
    import json
    import subprocess

    from utils.revisao_pr import _main

    def git_show_vazio(cmd, **kwargs):
        class R:
            stdout = "{}"
        return R()
    monkeypatch.setattr(subprocess, "run", git_show_vazio)
    monkeypatch.chdir(tmp_path)

    arq = tmp_path / "dados.json"
    arq.write_text(json.dumps({"XYZ9": {"valor": 1.0}}), encoding="utf-8")
    assert _main(["--arquivo", "dados.json", "--base", "origin/main"]) == 1  # sem fonte - trava

    arq.write_text(json.dumps({"XYZ9": {"valor": 1.0, "link": "https://rad.cvm.gov.br/x"}}), encoding="utf-8")
    assert _main(["--arquivo", "dados.json", "--base", "origin/main"]) == 0  # com fonte - passa


# ---- formato LOG (lista de registros, ex. utils/ttm_diario.json) - bug do run #32, 08/12/2026:
# revisar() quebrava com "TypeError: unhashable type: 'dict'" antes de dar veredito.
def _linha(ticker, data, lpa=10.77, link="https://www.sec.gov/Archives/edgar/data/27419/x/", **extra):
    return {"data": data, "ticker": ticker, "lpa_ttm": lpa, "lucro_ttm": 1e9 if lpa is not None else None,
            "lpa_tipo": "diluido_gaap", "link_oficial": link, "status": "SEM_NOVO_DOCUMENTO", **extra}


def test_log_lista_nao_quebra_e_passa_so_com_linhas_novas():
    antes = [_linha("TGT", "2026-12-06"), _linha("AAPL", "2026-12-06", lpa=8.97, link="https://www.sec.gov/a/")]
    depois = antes + [_linha("TGT", "2026-12-07"), _linha("AAPL", "2026-12-07", lpa=8.97, link="https://www.sec.gov/a/")]
    assert revisar(antes, depois, arquivo="ttm_diario.json") == {"passou": True, "falhas": {}}


def test_log_trava1_linha_apagada():
    antes = [_linha("TGT", "2026-12-06"), _linha("TGT", "2026-12-07")]
    v = revisar(antes, antes[:1], arquivo="ttm_diario.json")
    assert v["falhas"]["TRAVA 1 - ticker apagado"] == ["TGT@2026-12-07"]


def test_log_trava2_dia_publicado_reescrito():
    antes = [_linha("TGT", "2026-12-06", lpa=10.77)]
    depois = [_linha("TGT", "2026-12-06", lpa=10.91)]
    assert "TRAVA 2 - valor regredido" in revisar(antes, depois, arquivo="ttm_diario.json")["falhas"]


def test_log_trava3_linha_nova_com_numero_sem_link_trava_pendencia_sem_numero_passa():
    antes = [_linha("TGT", "2026-12-06")]
    sem_link = antes + [_linha("TGT", "2026-12-07", link=None)]
    assert "TRAVA 3 - sem fonte rastreável" in revisar(antes, sem_link, arquivo="ttm_diario.json")["falhas"]
    pendencia = antes + [_linha("TGT", "2026-12-07", lpa=None, link=None, status="PENDENTE_SEC")]
    assert revisar(antes, pendencia, arquivo="ttm_diario.json")["passou"]


def test_log_trava4_mesmo_ticker_em_dias_diferentes_nao_e_troca_mas_ticker_diferente_e():
    antes = [_linha("AAPL", "2026-12-06")]
    assert revisar(antes, antes + [_linha("AAPL", "2026-12-07")], arquivo="ttm_diario.json")["passou"]
    v = revisar(antes, antes + [_linha("MSFT", "2026-12-07")], arquivo="ttm_diario.json")
    assert v["falhas"]["TRAVA 4 - ticker trocado"][0]["tickers"] == ["AAPL", "MSFT"]


def test_log_trava5_gaap_trocado_por_ajustado_na_linha_nova():
    antes = [_linha("TGT", "2026-12-06")]
    depois = antes + [_linha("TGT", "2026-12-07", lpa=10.91, lpa_tipo="diluido_ajustado")]
    assert "TRAVA 5 - GAAP trocado por ajustado" in revisar(antes, depois, arquivo="ttm_diario.json")["falhas"]


# ------------------------------------------------------------ TRAVA 3 - link apagado (PR #174)
def test_trava3_falha_quando_link_de_trimestre_vira_vazio():
    from utils.revisao_pr import revisar
    antes = {"NVDA": {"base": "GAAP", "lpa_12m": 9.31, "trimestres": [
        {"fim": "25/10/2026", "lpa": 2.7, "url": "https://www.sec.gov/a/q3fy27pr.htm"}]}}
    depois = {"NVDA": {"base": "GAAP", "lpa_12m": 9.31, "trimestres": [
        {"fim": "25/10/2026", "lpa": 2.7, "url": ""}]}}
    v = revisar(antes, depois, arquivo="contabil_sec.json")
    assert not v["passou"]
    assert "TRAVA 3 - link apagado" in v["falhas"]


def test_trava3_link_apagado_ignora_trimestre_que_saiu_da_janela():
    from utils.revisao_pr import revisar
    antes = {"NVDA": {"base": "GAAP", "lpa_12m": 9.31, "url": "https://www.sec.gov/r", "trimestres": [
        {"fim": "25/07/2026", "lpa": 2.4, "url": "https://www.sec.gov/a"}]}}
    depois = {"NVDA": {"base": "GAAP", "lpa_12m": 9.31, "url": "https://www.sec.gov/r", "trimestres": [
        {"fim": "25/10/2026", "lpa": 2.7, "url": ""}]}}
    v = revisar(antes, depois, arquivo="contabil_sec.json")
    assert "TRAVA 3 - link apagado" not in v["falhas"]


def _com_ajustado(**troca):
    tri = [{"fim": f"t{i}", "lpa": 1.0, "lpa_ajustado": 1.5, "url_ajustado": "https://www.sec.gov/x"} for i in range(4)]
    return {"base": "GAAP", "trimestre_ref": "3T26", "lpa_12m": 4.0, "lpa_ajustado": 6.0, "url": "https://www.sec.gov/x", "trimestres": tri,
            "correcao_ajustado": {"data": "24/12/2026", "motivo": "previsão no lugar do resultado", "de": 5.0, "para": 6.0}, **troca}


def test_correcao_do_ajustado_com_fonte_oficial_passa():
    from utils.revisao_pr import revisar
    antes = {"VRT": {**_com_ajustado(lpa_ajustado=5.0), "correcao_ajustado": None}}
    assert revisar(antes, {"VRT": _com_ajustado()})["passou"]


@pytest.mark.parametrize("troca", [
    {"correcao_ajustado": None},                                                                  # sem anotação
    {"correcao_ajustado": {"data": "x", "de": 5.0, "para": 6.0}},                                 # sem motivo
    {"correcao_ajustado": {"data": "x", "motivo": "x", "de": 4.0, "para": 6.0}},                  # anotação de outra troca
    {"lpa_ajustado": 7.0, "correcao_ajustado": {"data": "x", "motivo": "x", "de": 5.0, "para": 7.0}},   # soma não bate
    {"trimestres": [{"lpa_ajustado": 1.5, "url_ajustado": "https://www.sec.gov.exemplo.com/x"}] * 4},   # link não oficial
    {"trimestres": [{"lpa_ajustado": 3.0, "url_ajustado": "https://www.sec.gov/x"}] * 2},         # faltam trimestres
    {"lpa_12m": 4.5},                                                                             # o LPA oficial continua travado
])
def test_excecao_do_ajustado_nao_abre_mais_nada(troca):
    from utils.revisao_pr import revisar
    antes = {"VRT": {**_com_ajustado(lpa_ajustado=5.0), "correcao_ajustado": None}}
    assert "TRAVA 2 - valor regredido" in revisar(antes, {"VRT": _com_ajustado(**troca)})["falhas"]


# ------------------------------------------------------------ guidance trimestral (25/12/2026): entra na checagem, com 2 exceções
_G = {"periodo": "4T FY2026", "receita_min": 15.0, "receita_max": 16.0, "lpa_min": 0.1, "lpa_max": 0.2, "data": "29/10/2026",
      "url": "https://www.sec.gov/Archives/edgar/data/50863/a.htm"}
_BI = {"receita_min": 15e9, "receita_max": 16e9}
_NOVO = {"url": "https://www.sec.gov/Archives/edgar/data/50863/b.htm", "data": "05/12/2026"}


def _passa(muda, arquivo="guidance_trimestral_eua.json"):
    return revisar({"INTC": _G}, {"INTC": {**_G, **muda}}, arquivo=arquivo)["passou"]


def test_guidance_trimestral_esta_na_checagem_dos_prs():
    from pathlib import Path
    yml = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "review.yml").read_text(encoding="utf-8")
    assert "utils/guidance_trimestral_eua.json" in yml.split("ARQUIVOS_DADOS: >-")[1].split("jobs:")[0]


def test_guidance_trimestral_excecoes_aceitas():
    assert _passa(_BI)                                                      # 1. acerto de unidade, mesmo documento
    assert _passa({**_NOVO, "receita_min": 17.0, "lpa_min": 0.15})          # 2. previsão revisada em documento mais novo


def test_guidance_trimestral_resto_continua_barrado():
    for muda in (
        {"receita_min": 17.0},                                              # outro número, mesmo documento
        {"receita_min": 15e9},                                              # só um lado da faixa
        {"receita_min": 15e9, "receita_max": 16e6},                         # fatores diferentes
        {"receita_min": 15.1e9, "receita_max": 16e9},                       # não é só a unidade
        {"receita_min": 0.015, "receita_max": 0.016},                       # diminuiu
        {**_BI, "lpa_min": 0.15},                                           # LPA não entra no acerto de unidade
        {"lpa_min": 0.1e3, "lpa_max": 0.2e3},
        {**_NOVO, "data": "29/10/2026", "receita_min": 17.0},               # outro link, mesma data
        {**_NOVO, "data": "01/10/2026", "receita_min": 17.0},               # documento mais antigo
        {**_NOVO, "data": "", "receita_min": 17.0},
        {**_NOVO, "url": "https://noticia.com/b", "receita_min": 17.0},     # fonte que não é a SEC
    ):
        assert not _passa(muda), muda
    assert not _passa(_BI, "contabil_sec.json")                             # as exceções não valem em outro arquivo


def test_guidance_trimestral_excecao_nao_libera_marcacao_nem_link():
    marcado = {**_G, "updated_by": "revisor"}
    assert not revisar({"INTC": marcado}, {"INTC": {**_G, **_BI}}, arquivo="guidance_trimestral_eua.json")["passou"]
    assert not _passa({**_NOVO, "url": ""})


# ------------------------------------------------------------ 4º tri divulgado pela empresa (26/12/2026, caso IONQ)
_SEC = "https://www.sec.gov/Archives/edgar/data/1/ex99.htm"


def _q4(release=None, **muda):
    v = 3.0 if release is None else release
    tri = [{"fim": "31/12/2025", "lpa": v, "url": "https://www.sec.gov/Archives/edgar/data/1/10k" if release is None else _SEC}] + \
          [{"fim": f, "lpa": x, "url": "https://www.sec.gov/Archives/edgar/data/1/q"} for f, x in (("31/03/2026", 1.0), ("30/06/2026", -2.0), ("30/09/2026", 0.5))]
    return {"base": "GAAP", "trimestre_ref": "3T26", "lpa_12m": round(v - 0.5, 4), "trimestres": tri, "q4_calculado": 3.0, "q4_release": release,
            "q4_usado": v, "q4_fim": "31/12/2025", "q4_fonte": release and "release", "q4_url": release and _SEC, **muda}


def test_quarto_tri_do_comunicado_passa():
    assert revisar({"IONQ": _q4()}, {"IONQ": _q4(2.0)})["passou"]


@pytest.mark.parametrize("depois", [
    _q4(2.0, q4_url="https://www.sec.gov.exemplo.com/Archives/x"),                                 # link não oficial
    _q4(2.0, q4_url="https://www.sec.gov/Archives/outro"),                                          # link diferente do trimestre
    _q4(2.0, q4_fonte=None),                                                                        # sem fonte
    _q4(2.0, lpa_12m=9.0),                                                                          # soma não bate
    _q4(2.0, q4_calculado=2.0),                                                                     # apagou a conta original
    _q4(2.0, q4_fim="31/03/2026"),                                                                  # outro trimestre
    _q4(2.0, base="ajustado"),                                                                      # trocou a base
    _q4(2.0, lpa_12m=2.5, trimestres=[{**t, "lpa": t["lpa"] + 1} if i == 1 else t for i, t in enumerate(_q4(2.0)["trimestres"])]),   # mexeu em outro
    _q4(2.0, q4_release=None),                                                                      # mudou sem comunicado
])
def test_excecao_do_quarto_tri_nao_abre_mais_nada(depois):
    assert "TRAVA 2 - valor regredido" in revisar({"IONQ": _q4()}, {"IONQ": depois})["falhas"]


def test_quarto_tri_do_comunicado_so_muda_uma_vez():
    assert "TRAVA 2 - valor regredido" in revisar({"IONQ": _q4(2.0)}, {"IONQ": _q4(1.5)})["falhas"]
    outro = {"receita_12m": 1.0}
    assert "TRAVA 2 - valor regredido" in revisar({"IONQ": {**_q4(), **outro}}, {"IONQ": {**_q4(2.0), "receita_12m": 2.0}})["falhas"]


def test_cli_revisa_os_meses_do_ttm_juntos(tmp_path, monkeypatch):
    """Ramo dados-ttm (29/12/2026): em janeiro o arquivo do mês é novo; apagar ou mexer em dezembro tem de travar do mesmo jeito."""
    import json
    import subprocess

    from utils.revisao_pr import _main
    monkeypatch.chdir(tmp_path)
    git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True, capture_output=True)      # noqa: E731
    git("init", "-q")
    pasta = tmp_path / "ttm"
    pasta.mkdir()
    dez, jan = pasta / "2026-12.json", pasta / "2027-01.json"
    dezembro = [_linha("AAPL", "2026-12-30"), _linha("MSFT", "2026-12-30", link="https://www.sec.gov/msft")]
    dez.write_text(json.dumps(dezembro))
    assert _main(["--pasta", "ttm", "--base", "HEAD"]) == 1                    # sem base para comparar: trava
    git("add", "ttm")
    git("commit", "-qm", "x")
    jan.write_text(json.dumps([_linha("AAPL", "2027-01-01")]))
    assert _main(["--pasta", "ttm", "--base", "HEAD"]) == 0
    dez.write_text(json.dumps(dezembro[:1]))
    assert _main(["--pasta", "ttm", "--base", "HEAD"]) == 1
