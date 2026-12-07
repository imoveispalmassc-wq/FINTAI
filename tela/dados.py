"""Monta, a partir dos dados do Yahoo Finance, o pacote único que a tela de detalhes lê.

Fonte única de verdade: cada indicador é calculado uma vez aqui e todas as seções da tela
usam o mesmo valor. O que faltar vai como None e a tela mostra "Dados indisponíveis".
"""
from __future__ import annotations

import json
from pathlib import Path

import math

import pandas as pd

from calculos import (Resultado, crescimento_lpa, dy_atual_e_medio, lpa_contabil_ttm, media_no_periodo, pl_medio_12m, pl_medio_contabil,
                      graham_duas_versoes, pl_medio_longo, preco_justo_graham, preco_teto_bazin,
                      teto_valuation_conservador)
from utils import dados_fixos as _df
from utils.balanco_cvm import indicadores_do_ticker as _indicadores_risco_cvm
from utils.banco import eh_banco
from utils.risco_naofinanceiro import montar_alerta_risco as _montar_alerta_risco
from utils.biblioteca import buscar_na_biblioteca
from utils.lynch import crescimento_anual, peg, preco_lynch, regra_prejuizo, veredito
from utils.override import guidance as guidance_oficial
from utils.override import guidance_inicial
from utils.percentile import percentil_na_faixa, zonas
from utils.signals import (avaliar_fundamentos, backtest_percentil, decidir_estado, decidir_estado_conservador,
                           fundamento_quebrou, selo_backtest)
from utils.simons import SELO as SELO_SIMONS
from utils.simons import JANELA, classificar, historico, leitura, melhor_linha, queda_desde_topo, timing

SIMBOLO = {"BRL": "R$", "USD": "US$", "EUR": "€", "GBP": "£"}
ROTULO_PERIODOS = ["1 ano", "3 anos", "5 anos"]


def _n(v, casas: int = 6):
    """Número seguro para JSON: None no lugar de ausente, NaN ou infinito."""
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else round(v, casas)


def _sem_fuso(df):
    df = df.copy()
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)   # mantém o horário local da bolsa
    return df.sort_index()


def _serie(df: pd.DataFrame, rot: str, variacao: str, base=None, **extra) -> dict | None:
    """Série do gráfico. Os instantes vão como horário local da bolsa tratado como UTC."""
    if df is None or df.empty:
        return None
    df = _sem_fuso(df).dropna(subset=["Close"])
    if len(df) < 2:
        return None
    t = ((df.index - pd.Timestamp(0)) // pd.Timedelta(milliseconds=1)).tolist()
    col = lambda nome: [_n(x, 4) for x in df[nome]]
    vol = df["Volume"].fillna(0) if "Volume" in df else pd.Series(0, index=df.index)
    return {"t": t, "o": col("Open"), "h": col("High"), "l": col("Low"), "c": col("Close"),
            "v": [_n(x, 0) or 0 for x in vol], "rot": rot, "variacao": variacao,
            "base": _n(base, 4), **extra}


def series_do_grafico(hist: pd.DataFrame, intraday: dict) -> dict:
    h = _sem_fuso(hist).dropna(subset=["Close"])
    fim = h.index[-1]
    regra = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    anterior = h["Close"].iloc[-2] if len(h) > 1 else None

    def desde(anos):
        """Do último pregão até `anos` atrás, incluindo o fechamento-base (o mesmo que o
        cálculo de retorno usa), para gráfico e retorno darem o mesmo número."""
        antes = h[h.index <= fim - pd.DateOffset(years=anos)]
        return h[h.index >= antes.index[-1]] if len(antes) else h

    um_ano = desde(1)
    cinco_d = desde(5)
    cinco = cinco_d.resample("W-FRI").agg(regra).dropna(subset=["Close"])
    tudo = h.resample("MS").agg(regra).dropna(subset=["Close"])
    return {
        "10d": _serie(h.tail(11), "dia", "em 10 dias", soPreco=True),
        "hoje": _serie(intraday.get("hoje"), "hora", "no dia", base=anterior),
        "1s": _serie(intraday.get("1s"), "dia", "em 7 dias"),
        "1m": _serie(intraday.get("1m"), "dia", "em 30 dias"),
        "1a": _serie(um_ano, "mes", "em 12 meses", casas=1, soPreco=True),
        "5a": _serie(cinco, "ano", "em 5 anos", base=cinco_d["Close"].iloc[0]),
        "max": _serie(tudo, "ano", "em todo o histórico"),
    }


def ultimo_balanco(lpa_tri) -> dict | None:
    """Data do último balanço divulgado (datas de resultado do Yahoo com lucro informado)."""
    if lpa_tri is None or not len(lpa_tri.dropna()):
        return None
    return {"data": f"{_sem_fuso(lpa_tri.dropna()).index.max():%d/%m/%Y}"}


ARQ_CONTABIL_SEC = Path(__file__).resolve().parent.parent / "utils" / "contabil_sec.json"
ARQ_OUTLOOK_TRI = Path(__file__).resolve().parent.parent / "utils" / "guidance_trimestral_eua.json"


def proximo_anuncio_info(info: dict) -> str | None:
    """Próxima data de divulgação de resultados (Yahoo Finance), a partir do "info" que o app já
    busca pra qualquer ticker (campo earningsTimestamp/earningsTimestampStart, em epoch UTC) - sem
    nenhuma chamada extra de rede, por isso mais confiável do que buscar à parte (ex.: calendário
    do yfinance, que pode falhar sozinho por instabilidade da própria Yahoo). None quando o Yahoo
    não tiver esse campo pro ticker (nem toda empresa anuncia a data com antecedência)."""
    import datetime as dt

    ts = info.get("earningsTimestampStart") or info.get("earningsTimestamp")
    if not ts:
        return None
    try:
        return f"{dt.datetime.fromtimestamp(ts, tz=dt.timezone.utc):%d/%m/%Y}"
    except (TypeError, ValueError, OSError):
        return None


def _com_proximo_anuncio(ot: dict | None, info: dict) -> dict | None:
    """Preenche/atualiza "proximoAnuncio" no outlook trimestral com o do "info" (sem rede extra,
    ver proximo_anuncio_info), que é mais confiável do que o gravado pelo robô ou buscado ao vivo
    (ambos dependem de uma chamada à parte que pode falhar). Sem nada no "info", mantém o que já
    veio (robô/ao vivo) como alternativa. ot=None (sem guidance trimestral achado) não muda nada."""
    if ot is None:
        return None
    return {**ot, "proximoAnuncio": proximo_anuncio_info(info) or ot.get("proximoAnuncio") or ""}


def outlook_trimestral_eua(ticker: str) -> dict | None:
    """Guidance TRIMESTRAL (receita, margem, LPA do próximo trimestre) gravado pelo robô, direto do
    earnings release na SEC - só informativo (não participa do P/L nem do selo GUIDANCE OFICIAL,
    que são do guidance ANUAL). None pra B3 ou quando o robô não achou nada pro ticker."""
    if ticker.endswith(".SA"):
        return None
    c = _ler(ARQ_OUTLOOK_TRI).get(ticker.upper())
    if not c:
        return None
    return {"periodo": c.get("periodo"), "receitaMin": _n(c.get("receita_min"), 2), "receitaMax": _n(c.get("receita_max"), 2),
            "margemBruta": _n(c.get("margem_bruta"), 2), "lpaMin": _n(c.get("lpa_min"), 4), "lpaMax": _n(c.get("lpa_max"), 4),
            "fonte": c.get("fonte") or "", "data": c.get("data") or "", "url": c.get("url") or "",
            "moedaOriginal": c.get("moeda_original") or "", "taxaCambio": _n(c.get("taxa_cambio"), 4),
            "taxaCambioData": c.get("taxa_cambio_data") or "", "atualizacao": atualizacao_contabil(c),
            "proximoAnuncio": c.get("proximo_anuncio") or ""}


ARQ_CONTABIL_BR = Path(__file__).resolve().parent.parent / "utils" / "contabil_br.json"
ARQ_CONTABIL_BR_CFG = Path(__file__).resolve().parent.parent / "utils" / "contabil_br_config.json"


def _ler(arq: Path) -> dict:
    try:
        d = json.loads(arq.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _contabil_b3(curto: str, lpa_yahoo: float | None, tabela_br: dict | None) -> tuple[float | None, str, dict | None]:
    """B3: release de resultados da empresa (robô, CVM) para os tickers configurados; senão Yahoo."""
    if curto not in _ler(ARQ_CONTABIL_BR_CFG):
        return lpa_yahoo, "Yahoo Finance", None
    c = (tabela_br if tabela_br is not None else _ler(ARQ_CONTABIL_BR)).get(curto)
    if not c or c.get("status") != "ok" or c.get("lpa_12m") is None:
        return lpa_yahoo, "Yahoo - pendente (release de resultados ainda não lido)", c
    return float(c["lpa_12m"]), c.get("fonte") or "Divulgação de Resultados", c


def atualizacao_contabil(c: dict | None, agora=None) -> dict | None:
    """Indicador de atualização do contábil gravado pelo robô ("17/11 18:32", Brasília).

    Devolve o texto e a hora em ISO (com o ano) para a tela calcular a idade e a cor da bolinha."""
    import datetime as dt

    if not c or not c.get("atualizado_em"):
        return None
    brasilia = dt.timezone(dt.timedelta(hours=-3))
    agora = agora or dt.datetime.now(brasilia)
    try:
        quando = dt.datetime.strptime(f"{c['atualizado_em']}/{agora.year}", "%d/%m %H:%M/%Y").replace(tzinfo=brasilia)
    except ValueError:
        return None
    if quando > agora + dt.timedelta(days=1):           # gravado em dezembro, lido em janeiro
        quando = quando.replace(year=agora.year - 1)
    return {"em": c["atualizado_em"], "iso": quando.isoformat(),
            "tri": c.get("trimestre_ref"), "triData": c.get("trimestre_data")}


def contabil_12m(ticker: str | None, lpa_yahoo: float | None, tabela: dict | None = None,
                 tabela_br: dict | None = None) -> tuple[float | None, str, dict | None]:
    """LPA contábil de 12 meses: SEC (robô, soma dos 4 últimos trimestres de LPA diluído) se estiver completa;
    senão o Yahoo, com o motivo. Devolve (lpa, fonte, detalhe da SEC).

    BDR/empresa em US$ (05/12/2026, Nubank/ROXO34 - CLAUDE.md 2.1, regra do usuário): ticker
    cadastrado em `utils/dados_usd.json` NUNCA cai no Yahoo aqui - o resultado dele é em US$ e a
    cotação do ticker (BDR) é em R$; sem câmbio, a única opção seria misturar moeda sem dizer.
    Trava antes de qualquer outro caminho (B3/EUA), mesmo sentido do `acoes_oficiais` abaixo."""
    if ticker and _df.tem_usd(ticker):
        return None, "LPA em US$, cotação em R$ - sem conversão cambial", None
    if tabela is None:
        try:
            tabela = json.loads(ARQ_CONTABIL_SEC.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            tabela = {}
    if not ticker:
        return lpa_yahoo, "Yahoo Finance", None
    if ticker.upper().endswith(".SA"):
        return _contabil_b3(ticker.upper()[:-3], lpa_yahoo, tabela_br)
    c = tabela.get(ticker.upper())
    if not c:
        return lpa_yahoo, "Yahoo - SEC ainda não lida pelo robô", None
    if c.get("status") != "ok" or c.get("lpa_12m") is None:
        return lpa_yahoo, "Yahoo - SEC incompleto", c
    return float(c["lpa_12m"]), c.get("fonte") or "SEC 10-Q/10-K, lucro por ação diluído (GAAP)", c


def acoes_oficiais(info: dict, lpa_sec: dict | None, ticker: str | None = None) -> tuple[float | None, str]:
    """Número de ações para lucro total = LPA × ações. O contábil do robô traz o número usado no próprio LPA
    (ex.: PETR4 ON+PN oficial do 6-K/ITR, 12,89 bi) - esse ganha do Yahoo, que para a PETR4 devolve só a PN
    (5,45 bi) e deixava o lucro total 2,4x menor que o oficial (issue #25).

    BDR/empresa em US$ (05/12/2026, Nubank/ROXO34): mesma trava de `contabil_12m` - nunca cai no
    Yahoo pra "Ações em circulação" de um ticker cadastrado em `utils/dados_usd.json`."""
    if lpa_sec and lpa_sec.get("status") == "ok" and lpa_sec.get("acoes"):
        return float(lpa_sec["acoes"]), lpa_sec.get("fonte_acoes") or "mesmo número de ações do LPA contábil"
    if ticker and _df.tem_usd(ticker):
        return None, "LPA em US$, cotação em R$ - sem conversão cambial"
    return info.get("sharesOutstanding") or info.get("impliedSharesOutstanding"), "Yahoo"


def fundamentos(d: dict, r: Resultado, ticker: str | None = None) -> dict:
    """Indicadores fundamentalistas, calculados uma única vez."""
    info, hist, lpa_tri = d["info"], _sem_fuso(d["hist"]), d["lpa_tri"]
    preco, fim = r.preco_atual, r.data_ultimo
    lpa, lpa_fonte, lpa_sec = contabil_12m(ticker, info.get("trailingEps") or info.get("epsTrailingTwelveMonths"))
    pl = preco / lpa if lpa and lpa > 0 else None       # sempre preço ÷ LPA, para as contas baterem
    acoes, acoes_fonte = acoes_oficiais(info, lpa_sec, ticker)
    splits = hist["Stock Splits"] if "Stock Splits" in hist else None
    pl_medio, metodo = pl_medio_12m(r.fechamentos_1a, lpa_tri, lpa, splits)
    preco_medio = float(r.fechamentos_1a.mean()) if len(r.fechamentos_1a) else None
    media_desde, media_meses = None, None
    if metodo == "simplificado":
        # série trimestral em outra base: tenta o lucro contábil de cada balanço (demonstrativos do Yahoo)
        acoes_ = acoes
        tem_split = splits is not None and (splits[splits.index > hist.index[-1] - pd.DateOffset(years=2)] != 0).any()
        if not tem_split:
            try:
                ttm = lpa_contabil_ttm(d["lucro_tri"], d["lpa_anual"], acoes_, lpa,
                                       lpa_tri.index if lpa_tri is not None else None)
                pc = pl_medio_contabil(r.fechamentos_1a, ttm)
            except Exception:
                pc = None
            if pc:
                pl_medio, metodo, preco_medio = pc["pl"], "contabil", pc["preco_medio"]
                media_desde, media_meses = f"{pc['desde']:%d/%m/%Y}", round(pc["meses"], 1)
    pl_hist, anos_hist = pl_medio_longo(hist["Close"], lpa_tri, lpa, splits)
    lpa_agora, lpa_antes, base_lpa = crescimento_lpa(lpa_tri, d["lpa_anual"])

    prov = hist["Dividends"][hist["Dividends"] > 0] if "Dividends" in hist else pd.Series(dtype=float)
    soma = lambda a, b: float(prov[(prov.index > fim - pd.DateOffset(years=a)) & (prov.index <= fim - pd.DateOffset(years=b))].sum())
    div12, div12_antes = soma(1, 0), soma(2, 1)
    cobre_5 = hist.index[0] <= fim - pd.DateOffset(years=5) + pd.Timedelta(days=10)
    dy = div12 / preco * 100 if preco else None
    _, dy_medio = dy_atual_e_medio(hist)
    bazin, div_medio5 = preco_teto_bazin(prov, hist.index[0], fim)
    vpa = info.get("bookValue")

    balanco = ultimo_balanco(lpa_tri)
    # receita de 12 meses: hoje (Yahoo), previsão do ano (consenso) e média no último ano (cada balanço)
    receita = info.get("totalRevenue")
    receita_media = None
    try:
        rec_ttm = lpa_contabil_ttm(d.get("receita_tri"), d.get("receita_anual"), 1.0, receita,
                                   lpa_tri.index if lpa_tri is not None else None)
        receita_media = media_no_periodo(r.fechamentos_1a, rec_ttm)
    except Exception:
        pass
    er = d.get("est_receita")
    receita_prev, analistas_rec = None, None
    if er is not None and not getattr(er, "empty", True) and "0y" in er.index:
        receita_prev = _n(er.loc["0y", "avg"]) if "avg" in er.columns else None
        analistas_rec = _n(er.loc["0y", "numberOfAnalysts"], 0) if "numberOfAnalysts" in er.columns else None
    divida, caixa, ebitda = info.get("totalDebt"), info.get("totalCash"), info.get("ebitda")
    dl_ebitda = (divida - (caixa or 0)) / ebitda if divida is not None and ebitda and ebitda > 0 else None
    return dict(
        pl=pl, pl_medio=pl_medio, metodo=metodo, lpa=lpa, lpa_fonte=lpa_fonte, lpa_sec=lpa_sec, preco_medio=preco_medio,
        media_desde=media_desde, media_meses=media_meses,
        lpa_agora=lpa_agora, lpa_antes=lpa_antes, base_lpa=base_lpa,
        div=div12, div_antes=div12_antes, dy=dy, dy_medio=dy_medio,
        div5=soma(5, 0) if cobre_5 else None,
        acoes=acoes, acoes_fonte=acoes_fonte,
        vpa=vpa, graham=preco_justo_graham(lpa, vpa), bazin=bazin, div_medio5=div_medio5,
        pl_hist=pl_hist, anos_hist=anos_hist,
        justo_pl=pl_hist * lpa if pl_hist and lpa and lpa > 0 else None,
        dl_ebitda=dl_ebitda, balanco=balanco, receita=receita, receita_media=receita_media,
        receita_prev=receita_prev, analistas_rec=analistas_rec,
        lucros=d["lucro_tri"] if d["lucro_tri"] is not None else lpa_tri,
    )


def _pontos_anuais(serie) -> list[tuple[int, float]]:
    """Série anual -> [(ano, valor)], do mais antigo ao mais novo, sem cortar: o Yahoo já costuma
    trazer só ~4 anos por conta própria, mas a SEC (LPA anual dos EUA, ver app.lpa_anual_eua) pode
    trazer bem mais - cortar aqui também travaria "Média 5/10 anos" em "Sem dado" mesmo com a SEC
    tendo o histórico completo."""
    if serie is None or not len(serie):
        return []
    s = serie.dropna().sort_index()
    return [(int(ts.year), float(v)) for ts, v in s.items()]


def _media_n_anos(pontos: list[tuple[int, float]], n: int) -> float | None:
    """Média simples do LPA dos últimos n anos; None se o Yahoo não tiver os n anos (nunca estende
    com menos anos do que o pedido, nem mistura com dado trimestral)."""
    if len(pontos) < n:
        return None
    return sum(v for _, v in pontos[-n:]) / n


def _estimativa(df, linhas, coluna):
    """Crescimento estimado pelos analistas (fração no Yahoo -> %). Devolve (valor, linha usada)."""
    if df is None or getattr(df, "empty", True) or coluna not in df.columns:
        return None, None
    for linha in linhas:
        if linha in df.index:
            v = _n(df.loc[linha, coluna])
            if v is not None:
                return v * 100, linha
    return None, None


def modo_lynch(d: dict, pl, regra: dict) -> dict:
    """Passado (demonstrativos anuais), futuro (estimativas de analistas no Yahoo) e PEG do futuro."""
    info = d["info"]
    # crescimento recente (não o histórico todo, que a SEC pode estender bem além de ~4 anos -
    # mudaria o sentido do indicador, de "crescimento recente" pra um CAGR de décadas)
    lpas, receitas = _pontos_anuais(d.get("lpa_anual"))[-4:], _pontos_anuais(d.get("receita_anual"))[-4:]
    lucro_pass, anos_lucro = (None, 0) if regra["status"] == "recorrente" else \
        crescimento_anual(lpas, excluir_negativos=regra["status"] == "excluido")
    rec_pass, anos_rec = crescimento_anual(receitas)
    # Futuro: só o que o Yahoo realmente fornece, cada linha com a sua base
    lucro_fut, _ = _estimativa(d.get("est_cresc"), ["LTG"], "stockTrend")      # longo prazo, ao ano
    rec_fut, _ = _estimativa(d.get("est_receita"), ["+1y"], "growth")          # próximo ano fiscal
    # LPA estimado do ano fiscal em curso: média do consenso, faixa e número de analistas
    lpa_este_ano = baixa = alta = analistas = None
    est = d.get("est_lucro")
    if est is not None and not getattr(est, "empty", True) and "avg" in est.columns and "0y" in est.index:
        linha = est.loc["0y"]
        lpa_este_ano = _n(linha.get("avg"), 4)
        baixa, alta = _n(linha.get("low"), 4), _n(linha.get("high"), 4)
        analistas = _n(linha.get("numberOfAnalysts"), 0)
    analistas_rec = None
    er = d.get("est_receita")
    if er is not None and not getattr(er, "empty", True) and "+1y" in er.index and "numberOfAnalysts" in er.columns:
        analistas_rec = _n(er.loc["+1y", "numberOfAnalysts"], 0)
    peg_futuro = None if regra["status"] == "recorrente" else peg(pl, lucro_fut)
    receita = rec_fut if rec_fut is not None else rec_pass
    fracao = lambda chave: None if info.get(chave) is None else _n(info[chave] * 100, 2)
    return {
        "passado": {"lucro": _n(lucro_pass, 2), "anosLucro": anos_lucro,
                    "receita": _n(rec_pass, 2), "anosReceita": anos_rec},
        "futuro": {"lucroLongo": _n(lucro_fut, 2), "receitaProx": _n(rec_fut, 2), "lpaEsteAno": lpa_este_ano,
                   "lpaBaixa": baixa, "lpaAlta": alta, "analistas": analistas, "analistasReceita": analistas_rec},
        "pegFuturo": _n(peg_futuro, 4),
        "pegYahoo": _n(info.get("trailingPegRatio") or info.get("pegRatio"), 4),
        "lucroTrimestre": fracao("earningsGrowth"), "receitaTrimestre": fracao("revenueGrowth"),
        "veredito": _veredito_com_fonte(peg_futuro, receita, regra["status"], lucro_fut,
                                        tem_estimativa=any(v is not None for v in (rec_fut, lpa_este_ano))),
    }


def _veredito_com_fonte(peg_futuro, receita, status, lucro_fut, tem_estimativa: bool) -> dict:
    """Sem PEG: diz qual dado falta no Yahoo, em vez de afirmar que não há estimativa nenhuma."""
    v = veredito(peg_futuro, receita, status, lucro_fut)
    if v["cor"] == "cinza" and tem_estimativa:
        v = {**v, "titulo": "Sem PEG - Yahoo não tem o crescimento de longo prazo deste ativo"}
    return v


def modo_simons(hist: pd.DataFrame, r: Resultado | None = None, faixa=None) -> dict:
    fech = _sem_fuso(hist)["Close"].dropna()
    q = queda_desde_topo(fech)
    janela = fech.tail(JANELA + 1)   # de -10 pregões até hoje
    topo_pos = q["topo_pos"] - (len(fech.tail(JANELA + 1)) - len(janela))
    hist_n = historico(fech)
    atual = hist_n.get(q["dias"]) if q["dias"] else None
    passo = {}
    if r is not None and faixa is not None:
        c = classificar(r.preco_atual, r.mm200, r.inclinacao_mm200, faixa.oportunidade_ate, faixa.cara_acima)
        t = timing(c["classe"], q["dias"], c["conservador"])
        passo = {"mm200": _n(r.mm200, 4), "distMM200": _n(c["distMM200"], 2), "mm200Caindo": c["mm200Caindo"], "mm200Incl": _n(r.inclinacao_mm200, 2),
                 "classe": c["classe"], "zona52": c["subzona"], "subzona": c["subzona"], "bemAbaixoAte": _n(c["bemAbaixoAte"], 4), "conservador": c["conservador"],
                 "parte": t["parte"], "entrada": t["acao"], "entradaDetalhe": t["detalhe"],
                 "oportunidadeAte": _n(c["oportunidadeAte"], 4), "caraAcima": _n(c["caroAcima"], 4),
                 "caraAcima52": _n(faixa.cara_acima, 4), "pelaMM200": c["pelaMM200"],
                 "min52": _n(faixa.minimo, 4), "max52": _n(faixa.maximo, 4)}
    return {**passo, "dias": q["dias"], "queda": _n(q["queda"], 2), "altas": q["altas"],
            **leitura(q["dias"], JANELA), "maximo": JANELA, "selo": SELO_SIMONS,
            "topo": _n(janela.iloc[topo_pos], 4) if q["dias"] else None,
            "topoData": f"{janela.index[topo_pos]:%d/%m/%Y}" if q["dias"] else None,
            "historico": [{"dias": n, "vezes": v["vezes"], "altas": v["altas"], "pct": _n(v["pct"], 1)} for n, v in hist_n.items()],
            "histAtual": None if not atual else {"vezes": atual["vezes"], "pct": _n(atual["pct"], 1)},
            "melhor": {k: (_n(v, 1) if isinstance(v, float) else v) for k, v in melhor_linha(hist_n).items()},
            "histDesde": f"{fech[fech.index > fech.index[-1] - pd.DateOffset(years=5)].index[0]:%d/%m/%Y}",
            "janelaDe": f"{janela.index[0]:%d/%m/%Y}", "janelaAte": f"{janela.index[-1]:%d/%m/%Y}",
            "pregoes": len(janela) - 1,
            "variacao10": _n((janela.iloc[-1] / janela.iloc[0] - 1) * 100, 2)}


def faixas_por_periodo(hist: pd.DataFrame, preco: float, *, compra_validada_52: bool,
                       quebrou: bool, motivo: str, simbolo: str, tendencia: str) -> dict:
    """Zonas e decisão calculadas com a mínima e a máxima de cada período do gráfico.

    "1a": últimas 52 semanas (padrão; é a faixa que o teste histórico valida).
    "5a": últimas 260 semanas. "max": todo o histórico.
    A mesma regra vale para todos: oportunidade = mínima + 30% da amplitude; fim da neutra = mínima + 70%.
    """
    h = _sem_fuso(hist).dropna(subset=["High", "Low", "Close"])
    fim = h.index[-1]
    periodos = {
        "1a": (h[h.index > fim - pd.DateOffset(years=1)], "Últimas 52 semanas", "52 semanas"),
        "5a": (h[h.index > fim - pd.DateOffset(years=5)], "Últimas 260 semanas (5 anos)", "5 anos"),
        "max": (h, f"Todo o histórico (desde {h.index[0]:%Y})", "todo o histórico"),
    }
    saida = {}
    for chave, (janela, rotulo, curto) in periodos.items():
        if janela.empty:
            continue
        anos = (fim - janela.index[0]).days / 365.25
        if chave == "5a" and anos < 4.75:          # histórico menor que 5 anos: diz quanto cobre
            rotulo, curto = f"Últimos {anos:.1f} anos (histórico disponível)".replace(".", ","), f"{anos:.1f} anos".replace(".", ",")
        minimo, maximo = float(janela["Low"].min()), float(janela["High"].max())
        z = zonas(minimo, maximo)
        e = decidir_estado(percentil_na_faixa(preco, minimo, maximo), minimo, maximo,
                           compra_validada=compra_validada_52 if chave == "1a" else False,
                           quebrou=quebrou, motivo_quebra=motivo, simbolo=simbolo,
                           preco=preco, tendencia=tendencia)
        saida[chave] = {"min": _n(minimo, 4), "max": _n(maximo, 4),
                        "zOport": _n(z.oportunidade_ate, 4), "zCara": _n(z.cara_acima, 4),
                        "rotulo": rotulo, "curto": curto, "testada": chave == "1a",
                        "decisao": {"codigo": e.codigo, "rotulo": e.rotulo, "texto": e.texto, "zona": e.zona,
                                    "validado": e.validado, "alerta": e.alerta}}
    return saida


def _backtest(hist, anos, nome):
    try:
        b = backtest_percentil(hist, anos)
    except Exception:
        return None
    ref = b["referencia"]
    if not ref["casos"]:
        return None
    lado = lambda s: {"vezes": s["casos"], "retorno": _n(s["retorno_12m"], 2), "acerto": _n(s["acerto_12m"], 1)}
    return {
        "anos": _n(b["anos"], 2), "insuficiente": bool(b["insuficiente"]),
        "oportunidade": lado(b["compra"]), "cara": lado(b["venda"]),
        "referencia": {"retorno": _n(ref["retorno_12m"], 2), "subiu": _n(ref["acerto_12m"], 1)},
        "compraValidada": selo_backtest("compra", b["compra"]["acerto_12m"], b["compra"]["retorno_12m"],
                                        ref["retorno_12m"], b["compra"]["casos"], nome).validado,
        "vendaValidada": selo_backtest("venda", b["venda"]["acerto_12m"], b["venda"]["retorno_12m"],
                                       ref["retorno_12m"], b["venda"]["casos"], nome).validado,
    }


def _inicial(curto: str, guia: dict | None, lpa_anos, r: Resultado, acoes) -> dict:
    """Projeção do início do ano (congelada) para o mesmo período do guidance atual."""
    ano = (guia or {}).get("periodo") or str(lpa_anos[-1][0] + 1 if lpa_anos else r.data_ultimo.year)
    g = guidance_inicial(curto, ano, acoes_padrao=acoes) or {}
    return {k: (_n(v, 4) if isinstance(v, float) else v) for k, v in g.items()}


def dados_fixos_tela(fixos: dict | None, cotacao: float | None, moeda_cotacao: str | None = None) -> dict | None:
    """Pacote pronto pra tela do card "Dados fixos (fonte oficial)" (Issue #29, utils/dados_fixos.py).

    None quando a busca ainda não foi tentada (ex.: app sem acesso à fonte oficial configurado).
    `fixos`: o que `utils.dados_fixos.obter(..., cotacao=None)` devolveu (fundamentos salvos, sem
    recalcular com a cotação - isso acontece aqui, com a cotação do dia já buscada pela tela), ou
    `utils.dados_fixos.obter_usd(...)` pro ticker cadastrado em `utils/dados_usd.json`.

    `moeda_cotacao` (05/12/2026, BDR Nubank/ROXO34 - CLAUDE.md 2.1): código da moeda da COTAÇÃO
    (info.get("currency")), só pra travar os indicadores que dividem pela cotação (P/L, DY, P/VP,
    P/L médio) quando `fixos["moeda_resultado"]` for diferente - nunca inventa câmbio, só esconde
    a conta que misturaria moeda (ex.: lucro em US$ do Nu Holdings ÷ cotação em R$ do BDR ROXO34).
    LPA/VPA/ROE/Payout não entram nessa trava: são razões só entre valores do próprio resultado
    (lucro/ações, lucro/patrimônio, dividendo/LPA), sem envolver a cotação - sempre na mesma moeda
    de quem gravou o dado, não importa em que moeda o ticker é cotado. Hoje nenhum ticker já
    cadastrado diverge (B3 sempre grava "BRL" com cotação BRL, EUA sempre "USD" com cotação USD) -
    a trava só passa a valer de verdade com um ticker US$ cotado em R$ (BDR)."""
    if not fixos:
        return None
    if fixos.get("status") != "ok":
        return {"status": "nao_encontrado", "ticker": fixos.get("ticker") or "",
                "mensagem": fixos.get("mensagem") or _df.MENSAGEM_NAO_ENCONTRADO}
    base = {
        "status": "ok", "ticker": fixos.get("ticker") or "",
        "acoesTotal": _n(fixos.get("acoes_total"), 0), "tipoAcao": fixos.get("tipo_acao") or "",
        "fatorAdr": _n(fixos.get("fator_adr"), 2), "moedaResultado": fixos.get("moeda_resultado") or "",
        "fonteOficial": fixos.get("fonte_oficial") or "", "dataUltimoBalanco": fixos.get("data_ultimo_balanco") or "",
        "lucro12m": _n(fixos.get("lucro_12m"), 2), "dividendo12m": _n(fixos.get("dividendo_12m"), 4),
        "dividendoMotivo": fixos.get("dividendo_motivo") or "",
        # Issue #35: patrimônio líquido (valor do balanço, nunca somado) - base de P/VP e ROE
        "patrimonioLiquido": _n(fixos.get("patrimonio_liquido"), 2),
        "patrimonioMotivo": fixos.get("patrimonio_motivo") or "",
        "avisoBalancoNovo": fixos.get("avisoBalancoNovo"),
    }
    if cotacao is None:
        return base
    ind = _df.calcular_indicadores(fixos, cotacao)
    moeda_fixos = (fixos.get("moeda_resultado") or "BRL").upper()
    moeda_cot = (moeda_cotacao or "BRL").upper()
    cambio_ok = moeda_fixos == moeda_cot
    return {**base, "lpa": _n(ind["lpa"], 4), "pl": _n(ind["pl"], 4) if cambio_ok else None,
            "dy": _n(ind["dy"], 6) if cambio_ok else None,
            "plMedio12m": _n(ind["plMedio12m"], 4) if cambio_ok else None,
            "lpaAdr": _n(ind["lpaAdr"], 4), "dividendoAdr": _n(ind["dividendoAdr"], 4),
            "vpa": _n(ind["vpa"], 4), "pvp": _n(ind["pvp"], 4) if cambio_ok else None,
            "payout": _n(ind["payout"], 6), "roe": _n(ind["roe"], 6),
            "contas": ind["contas"]}


def _tendencia_detalhe(pontos: list[dict], tolerancia: float = 0.0) -> dict | None:
    """pontos: [{"label": str, "valor": float}, ...], do trimestre mais antigo pro mais novo, já
    alinhados/filtrados por quem chama. Últimos 2 somados vs. os 2 anteriores - o máximo que dá pra
    comparar com só 4 trimestres guardados (sem 5-8, não dá pra fazer "mesmo trimestre do ano
    anterior"). Menos rigoroso que isso, mas real: só soma números que já estão salvos, nunca
    inventa nem busca de novo. Precisa de pelo menos 4; usa só os 4 últimos. Com menos de 4,
    devolve None (sem dado) - também serve de base pra prova visual do selo (Item 11, 28/11/2026:
    os mesmos 4 pontos + as 2 somas aparecem na tela, não só o veredito "caindo"/"não caindo").

    `tolerancia` (05/12/2026, bug achado com BPAC11): sem ela, qualquer diferença de ponto flutuante
    entre as 2 somas já marca "caindo", mesmo quando os 2 valores exibidos (1 casa, ex. ROE "12,4%"
    -> "12,4%") são iguais pra quem olha a tela - não é queda real. Quem chama passa a tolerância na
    MESMA unidade de `pontos[i]["valor"]` (ex. ROE em fração: 0,3pp de queda média entre os 2 pares
    = 0,003 por trimestre = 0,006 na soma de 2). Default 0 preserva o comportamento exato de antes
    pra quem não passar (Lucro/Dividendo/Inadimplência - nenhum pedido de tolerância pra esses)."""
    if len(pontos) < 4:
        return None
    p = pontos[-4:]
    soma_antes, soma_depois = p[0]["valor"] + p[1]["valor"], p[2]["valor"] + p[3]["valor"]
    return {"pontos": p, "somaAntes": soma_antes, "somaDepois": soma_depois,
            "caindo": soma_depois < soma_antes - tolerancia}


def _roe_trimestral(lpa_sec: dict | None, dados_fixos: dict | None) -> tuple[dict | None, float | None]:
    """ROE trimestral (lucro do trimestre ÷ patrimônio líquido DO MESMO trimestre - Item 11,
    28/11/2026) - pareia pelo campo "tri" (ex. "4T25") dos trimestres de lucro
    (`utils/contabil_br.json`) com `dados_fixos.patrimonio_trimestres` (mesmo campo "trimestre").
    Devolve o detalhe de `_tendencia_detalhe` (ou None, sem os 4 pares lucro+patrimônio - nunca
    estima) e o ROE "atual" (TTM): lucro_12m/patrimonio_liquido (MESMA fórmula de
    `utils.dados_fixos.calcular_indicadores`, pra bater com o que "Indicadores" já mostra) - só
    pra texto, não entra na comparação de tendência. Hoje só a B3 tem patrimonio_trimestres (ver
    `utils.dados_fixos.buscar_fixos_br`) - EUA ainda não (SEC, outra issue)."""
    pats = {p["trimestre"]: p["valor"] for p in (dados_fixos or {}).get("patrimonio_trimestres") or [] if p.get("valor")}
    roe_atual = None
    lucro_12m, patrimonio_liquido = (dados_fixos or {}).get("lucro_12m"), (dados_fixos or {}).get("patrimonio_liquido")
    if lucro_12m is not None and patrimonio_liquido:
        roe_atual = lucro_12m / patrimonio_liquido
    pontos = [{"label": t["tri"], "valor": t["lucro"] / pats[t["tri"]]} for t in (lpa_sec or {}).get("trimestres") or []
             if t.get("tri") in pats and t.get("lucro") is not None]
    # tolerância de 0,3pp na MÉDIA dos 2 pares (ver `_tendencia_detalhe`) = 0,006 na soma de 2
    # trimestres em fração - bug achado com BPAC11 (05/12/2026): 12,4% -> 12,4% disparava "ROE em
    # queda" por uma diferença de ponto flutuante bem menor que 0,1pp (a própria casa decimal
    # exibida na tela). Só Lucro/Dividendo/Inadimplência continuam com tolerância 0 (não pedido).
    return _tendencia_detalhe(pontos, tolerancia=0.006), roe_atual


def _roe_texto(roe_caindo: bool | None, roe_atual: float | None) -> str | None:
    """Texto real pra substituir "ROE em queda"/"ROE: sem dado" genéricos no selo, com o valor -
    pedido do usuário (28/11/2026): nunca só "sem dado" quando já se sabe o ROE atual (Indicadores
    já mostra esse número), mesmo sem o histórico pra dizer se está caindo ou não."""
    if roe_atual is None:
        return None
    pct = f"{roe_atual * 100:.1f}".replace(".", ",") + "%"
    if roe_caindo is None:
        return f"ROE atual {pct} - sem histórico"
    return f"ROE em queda ({pct})" if roe_caindo else f"ROE estável ({pct})"


def _eh_banco_ou_tem_inadimplencia(ticker_curto: str | None, info: dict | None, *,
                                   dados: dict | None = None) -> bool:
    """Bug achado em produção (04/12/2026, Streamlit Cloud): `eh_banco(info)` depende do Yahoo
    devolver `sector`/`industry` preenchidos - no Streamlit Cloud, `tk.info` às vezes vem vazio
    (rate-limit/timeout do Yahoo, `app.py:baixar()` já engole a exceção e devolve `{}`), fazendo o
    motivo/card de Inadimplência sumir mesmo pra um banco de verdade, de forma consistente (não é
    só cache de 60s - confirmado com 3 recargas reais do usuário).

    Fix: SÓ pros 2 usos de Inadimplência (`_inadimplencia_banco_texto`/`_inadimplencia_banco_prova`),
    considera banco também quando `utils/biblioteca.json` já tem um registro `banco_inadimplencia_90d`
    completo (fonte+link+página) pra esse ticker - só banco de verdade tem esse campo salvo (quem
    grava já filtra por `eh_banco`), então o próprio registro é prova de que é banco, sem precisar
    do Yahoo. Não muda `eh_banco` em nenhum outro lugar do projeto (Bloco Banco, Banco-Biblioteca,
    etc. continuam exatamente como estão)."""
    if eh_banco(info):
        return True
    if not ticker_curto:
        return False
    reg = buscar_na_biblioteca(ticker_curto.upper(), "banco_inadimplencia_90d", dados=dados)
    return bool(reg) and all(str(reg.get(c) or "").strip() for c in ("fonte", "link", "pagina"))


ORDEM_TRIMESTRES_INADIMPLENCIA = ("4T25", "1T26", "2T26", "3T26")  # mesma janela travada de
# `utils/banco_biblioteca.py` (Lucro/ROE/Dividendo) - mais antigo -> mais novo.

# Escada de alerta da Inadimplência (05/12/2026, decisão travada do usuário, substitui de vez a
# lógica antiga baseada em tendência/limite fixo - ver `_inadimplencia_motivo` em `_alerta_bancario`):
# o nível é SEMPRE quantos dos 3 fundamentos (Lucro/ROE/Dividendo) estão em queda ao mesmo tempo no
# alerta FINAL (Selo + bancoAlerta já fundidos - nunca só o que o Selo via sozinho, bug real do
# SANB11: ROE em queda só aparecia via bancoAlerta, e a escada antiga contava só o Selo) - nunca o
# tamanho da inadimplência em si nem sua própria tendência. 0 afetados = só mostra o número, sem
# cor de alerta (titulo None). 1/2/3 afetados = amarelo/laranja/vermelho forte.
_NIVEIS_INADIMPLENCIA = {
    0: (None, None),
    1: ("Inadimplência afetando 1 fundamento", "amarelo"),
    2: ("Inadimplência afetando 2 fundamentos", "laranja"),
    3: ("Inadimplência afetando 3 fundamentos", "vermelho"),
}


def _inadimplencia_valor_atual(ticker_curto: str | None, info: dict | None, *,
                               dados: dict | None = None) -> dict | None:
    """Valor MAIS RECENTE de inadimplência >90 dias pra SEMPRE aparecer no card (decisão travada do
    usuário, 05/12/2026: "apagar de vez" o limite fixo de 4% e a lógica de tendência antigos - o
    número nunca esconde por tamanho ou tendência; o que muda com o valor é a cor/nível da escada,
    não se ele aparece).

    Devolve `None` SÓ quando não dá pra provar que é banco (nem `eh_banco(info)` nem um registro
    completo de `banco_inadimplencia_90d` na biblioteca - `_eh_banco_ou_tem_inadimplencia`). Sendo
    banco de verdade mas SEM esse registro ainda (2ª revisão, 05/12/2026 - bug real do BPAC11: a
    linha simplesmente desaparecia), devolve a sentinela `{"valor": None, ...}` - quem lê mostra
    "sem dado" em vez de esconder a linha inteira.

    Aceita os 2 formatos já salvos em `utils/biblioteca.json`: campo plano `valor.valor` (prioridade,
    formato do BBAS3/BBDC4) OU, sem ele, o trimestre mais recente de `valor.serie` na janela travada
    `ORDEM_TRIMESTRES_INADIMPLENCIA` (formato do ITUB4/SANB11) - nunca mistura trimestre com fonte de
    outro. Sem fonte+link+página completos (no registro, ou no ponto da série usado), cai na mesma
    sentinela de "sem dado"."""
    if not ticker_curto or not _eh_banco_ou_tem_inadimplencia(ticker_curto, info, dados=dados):
        return None
    sem_dado = {"valor": None, "periodo": None, "fonte": None, "link": None, "pagina": None}
    reg = buscar_na_biblioteca(ticker_curto.upper(), "banco_inadimplencia_90d", dados=dados)
    if not reg:
        return sem_dado
    v = reg.get("valor") or {}
    valor = v.get("valor")
    if isinstance(valor, (int, float)) and not isinstance(valor, bool) \
            and all(str(reg.get(c) or "").strip() for c in ("fonte", "link", "pagina")):
        return {"valor": float(valor), "periodo": v.get("periodo") or None,
                "fonte": str(reg["fonte"]), "link": str(reg["link"]), "pagina": str(reg["pagina"])}
    serie = v.get("serie") or {}
    for tri in reversed(ORDEM_TRIMESTRES_INADIMPLENCIA):
        ponto = serie.get(tri)
        if not isinstance(ponto, dict):
            continue
        valor_p = ponto.get("valor")
        if not isinstance(valor_p, (int, float)) or isinstance(valor_p, bool):
            continue
        if not all(str(ponto.get(c) or "").strip() for c in ("fonte", "link", "pagina")):
            continue
        return {"valor": float(valor_p), "periodo": tri, "fonte": str(ponto["fonte"]),
               "link": str(ponto["link"]), "pagina": str(ponto["pagina"])}
    return sem_dado


def _inadimplencia_pontos_serie(ticker_curto: str | None, *, dados: dict | None = None) -> list[dict]:
    """4 pontos (janela travada `ORDEM_TRIMESTRES_INADIMPLENCIA`) de `banco_inadimplencia_90d.
    valor.serie`, cada um com fonte própria completa - pros 4 gráficos de evolução (05/12/2026,
    pedido do usuário: Inadimplência também com barras, igual Lucro/ROE/Dividendo). Mesma regra de
    `utils/banco_biblioteca.py._serie_em_ordem` (um ponto sem fonte+link+página próprios nunca usa
    a fonte de outro trimestre), replicada aqui porque este módulo não importa de lá - decisão do
    usuário, 04/12/2026. Devolve [] com menos de 4 pontos válidos (nunca completa um 4º ponto
    inventado) - quem chama cai pro valor único mais recente."""
    if not ticker_curto:
        return []
    reg = buscar_na_biblioteca(ticker_curto.upper(), "banco_inadimplencia_90d", dados=dados)
    serie = ((reg or {}).get("valor") or {}).get("serie") or {}
    pontos = []
    for tri in ORDEM_TRIMESTRES_INADIMPLENCIA:
        ponto = serie.get(tri)
        if not isinstance(ponto, dict):
            continue
        valor = ponto.get("valor")
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            continue
        if not all(str(ponto.get(c) or "").strip() for c in ("fonte", "link", "pagina")):
            continue
        pontos.append({"tri": tri, "valor": float(valor), "fonte": str(ponto["fonte"]),
                       "link": str(ponto["link"]), "pagina": str(ponto["pagina"])})
    return pontos if len(pontos) == 4 else []


def _fundamentos_selo(lpa_sec: dict | None, dados_fixos: dict | None, *,
                      ticker_curto: str | None = None, info: dict | None = None,
                      dados_biblioteca: dict | None = None) -> dict | None:
    """Selo de Fundamentos (issue #47, item 11) com dado REAL, sem fetch novo - reusa os mesmos 4
    trimestres que `utils/contabil_br.json`/`utils/contabil_sec.json` (via `lpa_sec`, já buscado
    pra tela de qualquer jeito) e `utils/dados_fixos.json` (via `dados_fixos`) já guardam.

    Lucro: compara os 2 trimestres mais recentes contra os 2 anteriores - BR usa o campo "lucro"
    de cada trimestre (contabil_br.json), EUA usa "lpa" direto (contabil_sec.json, já por ação).
    Dividendo: mesma conta, campo "dividendo" por trimestre em dados_fixos.json (só existe pra
    tickers com dados_fixos cadastrado, ex. BBAS3) - sem esse campo, o dividendo fica de fora do
    cálculo (equivalente a `paga_dividendo=False`, mas por falta de DADO, não porque a empresa não
    pague - documentado aqui pra não confundir os dois motivos).
    ROE (28/11/2026, ligado com dado real pra B3 - ver `_roe_trimestral`): mesmos 4 trimestres de
    lucro pareados com `dados_fixos.patrimonio_trimestres` (novo, `utils.dados_fixos.
    buscar_fixos_br`) - sem os 4 (ticker sem dados_fixos, ou patrimônio não encontrado em algum
    trimestre), `roe_disponivel=False` como antes (Nível 3 não dispara). O texto genérico do motivo
    ("ROE em queda"/"ROE estável"/"ROE: sem dado") é substituído pelo texto com o valor real
    (`_roe_texto`) sempre que o ROE atual (TTM) é conhecido, mesmo sem o histórico completo.

    `selo["prova"]` (28/11/2026, follow-up - "Por que está em alerta?"): os mesmos pontos/somas
    usados pra decidir, pra provar visualmente cada motivo (não só pedir pra acreditar no texto) -
    `{"lucro": _tendencia_detalhe, "roe": {...roe, "atual": roe_atual}, "dividendo":
    _tendencia_detalhe, "lucroPorAcao": bool}`, cada detalhe `None` quando aquele fundamento não tem
    dado suficiente (nunca mostra uma prova inventada). `lucroPorAcao` (28/11/2026, 2º follow-up -
    bug achado testando AAPL): diz se os pontos de "lucro" são LPA por ação (EUA, `contabil_sec.json`
    campo "lpa") ou lucro total em R$ (B3, `contabil_br.json` campo "lucro") - detectado pela
    PRÓPRIA FORMA do dado (nunca por ticker/bolsa travado no código), pra `tela/detalhe.js` escolher
    a formatação certa (bilhões x 2 casas decimais) e o texto de fonte certo (CVM x SEC EDGAR).

    Inadimplência (05/12/2026, 3ª revisão - decisão travada do usuário, substitui de vez a lógica
    antiga de limite fixo/tendência): SÓ pra banco (`_inadimplencia_valor_atual`), `selo["inadimplencia"]`
    SEMPRE traz o valor mais recente (ou a sentinela "sem dado" - nunca esconde a linha de um banco
    de verdade) + os 4 pontos de evolução (`_inadimplencia_pontos_serie`), quando a série tiver os 4
    completos. A cor/nível da escada (quantos dos 3 fundamentos afetou) NÃO é decidida aqui - só
    depois, em `tela.dados._alerta_bancario`, com a contagem FINAL (Selo + bancoAlerta já fundidos;
    bug real do SANB11: contar só o que o Selo via sozinho deixava a escada menor que o alerta de
    verdade). Não-banco: `selo["inadimplencia"]` é None. Quando os 3 fundamentos normais estão OK
    (selo de Lucro/ROE/Dividendo daria None) mas é banco, `_fundamentos_selo` ainda devolve um selo
    "vazio" (motivos=[], nivel=titulo=subtexto=None) só pra carregar a inadimplência - nunca some."""
    inad = _inadimplencia_valor_atual(ticker_curto, info, dados=dados_biblioteca)
    if inad is not None:
        pontos_serie = _inadimplencia_pontos_serie(ticker_curto, dados=dados_biblioteca)
        inad = {**inad, "pontos": pontos_serie or None}

    lucro_detalhe = lucro_por_acao = None
    if lpa_sec and lpa_sec.get("status") == "ok":
        trimestres = lpa_sec.get("trimestres") or []
        lucro_por_acao = any(t.get("lpa") is not None for t in trimestres)
        lucro_pontos = [{"label": t.get("tri") or t.get("fim"), "valor": t.get("lpa", t.get("lucro"))}
                       for t in trimestres if t.get("lpa") is not None or t.get("lucro") is not None]
        lucro_detalhe = _tendencia_detalhe(lucro_pontos)
    if lucro_detalhe is None:
        if inad is None:
            return None
        return {"nivel": None, "titulo": None, "motivos": [], "subtexto": None, "inadimplencia": inad,
               "prova": {"lucro": None, "roe": None, "dividendo": None, "lucroPorAcao": bool(lucro_por_acao)}}

    div_trimestres = (dados_fixos or {}).get("trimestres") or []
    div_pontos = [{"label": t.get("tri") or t.get("fim"), "valor": t.get("dividendo")}
                 for t in div_trimestres if t.get("dividendo") is not None]
    dividendo_detalhe = _tendencia_detalhe(div_pontos)
    roe_detalhe, roe_atual = _roe_trimestral(lpa_sec, dados_fixos)
    roe_caindo = roe_detalhe["caindo"] if roe_detalhe else None

    selo = avaliar_fundamentos(lucro_caindo=lucro_detalhe["caindo"], roe_disponivel=roe_caindo is not None,
                               roe_caindo=roe_caindo, paga_dividendo=dividendo_detalhe is not None,
                               dividendo_cortado=dividendo_detalhe["caindo"] if dividendo_detalhe else None)
    if not selo:
        if inad is None:
            return None
        selo = {"nivel": None, "titulo": None, "motivos": [], "subtexto": None}
    roe_texto = _roe_texto(roe_caindo, roe_atual)
    if roe_texto and selo.get("motivos"):
        selo = {**selo, "motivos": [roe_texto if m.startswith("ROE") else m for m in selo["motivos"]]}
    selo["inadimplencia"] = inad
    selo["prova"] = {
        "lucro": lucro_detalhe,
        "roe": {**roe_detalhe, "atual": roe_atual} if roe_detalhe else None,
        "dividendo": dividendo_detalhe,
        "lucroPorAcao": lucro_por_acao,
    }
    return selo


_ORDEM_ALERTA = ("lucro", "roe", "dividendo")
_FRASES_ALERTA = {
    "lucro": "Lucro Líquido Contábil caindo: empresa lucrando menos que antes.",
    "roe": "ROE caindo: gerando menos lucro pra cada R$ de patrimônio.",
    "dividendo": "Dividendo reduzido: pagando menos que antes.",
}
_UNIDADE_PONTOS_SELO = {"roe": "frac1", "dividendo": "reais4"}
_TITULOS_CURTOS = {"lucro": "Lucro", "roe": "ROE", "dividendo": "Dividendo"}
_FRASE_INADIMPLENCIA = ("Inadimplência >90 dias: parcela da carteira de crédito vencida há mais de "
                       "90 dias - quanto maior, mais clientes atrasados.")


def _fmt_pct_inad(v: float) -> str:
    return f"{v:.2f}".replace(".", ",") + "%"


def _fmt_pct_frac(v: float) -> str:
    """ROE em FRAÇÃO (0,117) -> "11,7%" - só pro bullet resumido do card compacto do topo (ver
    `resumoLinha` em `_alerta_bancario`); mesma conta de `_card_generico_selo`."""
    return f"{v * 100:.1f}".replace(".", ",") + "%"


def _card_generico_selo(chave: str, prova: dict, *, lucro_por_acao: bool | None) -> dict:
    """Card genérico pro bloco "Alerta - [Nome]" quando a métrica (Lucro/ROE/Dividendo) só tem
    dado do Selo (contabil_br.json/dados_fixos.json - fonte já oficial, CVM ou SEC EDGAR) e NÃO
    tem o detalhe por trimestre do bancoAlerta (biblioteca.json) - decisão travada do usuário,
    05/12/2026 (3ª revisão, modelo BRSR6): mostra o card mesmo assim, com "Fonte: CVM"/"Fonte: SEC
    EDGAR" (sem link por trimestre, só o selo da fonte oficial) - nunca deixa o card sumir só
    porque falta o detalhe por trimestre do bancoAlerta. `bancoAlerta`, quando existe pra essa
    métrica, continua tendo prioridade (sobrescreve este genérico - ver `_alerta_bancario`)."""
    fonte = "SEC EDGAR" if lucro_por_acao else "CVM"
    pontos = prova["pontos"]
    ultimo = pontos[-1]["valor"]
    if chave == "lucro":
        moeda = "US$" if lucro_por_acao else "R$"
        fmt = (lambda v: f"{v:.2f}".replace(".", ",")) if lucro_por_acao else \
            (lambda v: f"{v / 1e9:.2f}".replace(".", ",") + " bi")
        titulo = "Lucro - " + " → ".join(f"{moeda} {fmt(p['valor'])} ({p['label']})" for p in pontos)
        variacao = (prova["somaDepois"] / prova["somaAntes"] - 1) * 100 if prova["somaAntes"] else None
        texto = (f"Lucro em queda: {moeda} {fmt(ultimo)} no {pontos[-1]['label']}"
                + (f", queda de {f'{abs(variacao):.1f}'.replace('.', ',')}% nos 2 trimestres mais "
                   "recentes em relação aos 2 anteriores." if variacao is not None else "."))
    elif chave == "roe":
        pct = lambda v: f"{v * 100:.1f}".replace(".", ",") + "%"
        primeiro = pontos[0]["valor"]
        titulo = f"ROE - {pct(ultimo)} ({pontos[-1]['label']})"
        texto = (f"ROE em queda: {pct(ultimo)} no {pontos[-1]['label']}, abaixo dos {pct(primeiro)} do "
                f"{pontos[0]['label']}. Lucro menor para o mesmo patrimônio.")
    else:
        fmt4 = lambda v: f"{v:.4f}".replace(".", ",")
        titulo = "Dividendo - " + " → ".join(f"R$ {fmt4(p['valor'])} ({p['label']})" for p in pontos)
        texto = (f"Dividendo reduzido: R$ {fmt4(ultimo)} por ação no {pontos[-1]['label']}. "
                "Lucro menor gera dividendo menor.")
    return {"titulo": titulo, "texto": texto,
           "fontes": [{"trimestre": None, "fonte": fonte, "link": None, "pagina": None}]}


def _inadimplencia_motivo(inad: dict | None, afetados: int, nomes_afetados: list[str]) -> dict | None:
    """Monta o motivo/card ÚNICO de Inadimplência (05/12/2026, 3ª revisão - decisão travada do
    usuário: 1 bloco só "Alerta - [Nome do Banco]", com a Inadimplência SEMPRE em cima dele, nunca
    escondida mesmo sem dado ainda - bug real do BPAC11). `afetados`/cor da escada (ver
    `_NIVEIS_INADIMPLENCIA`) são decididos aqui, DEPOIS de já somar Lucro/ROE/Dividendo fundidos
    (Selo + bancoAlerta) - nunca antes (bug real do SANB11: contar só o que o Selo via sozinho
    deixava a escada menor que o alerta final mostrado na tela).

    `None` só quando `inad` é None (não é banco - nem aparece no bloco nem na evolução). Sentinela
    "sem dado" (`inad["valor"] is None`) vira card neutro, sem cor, sem fontes - nunca inventa
    número nem esconde a linha. Com valor: `titulo`/`texto`/`fontes` pro card do bloco "Alerta -
    [Nome]"; `pontos` (4 barras, quando a série completa existe) ou `valorUnico` (fallback de 1
    ponto, sem histórico) pra evolução "Por que está em alerta?", igual Lucro/ROE/Dividendo."""
    if inad is None:
        return None
    valor, periodo, pontos_serie = inad.get("valor"), inad.get("periodo"), inad.get("pontos")
    sem_dado = valor is None
    if sem_dado:
        cor, linha = None, "Inadimplência >90 dias: sem dado"
        titulo = "Inadimplência >90 dias - sem dado"
        texto = "Ainda não há inadimplência >90 dias com fonte oficial confirmada para este banco."
        fontes: list[dict] = []
        resumo_linha = linha
    else:
        titulo_escada, cor = _NIVEIS_INADIMPLENCIA[afetados]
        periodo_txt = f" ({periodo})" if periodo else ""
        linha = titulo_escada or f"Inadimplência >90 dias: {_fmt_pct_inad(valor)}"
        titulo = f"Inadimplência >90 dias - {_fmt_pct_inad(valor)}{periodo_txt}"
        texto = (f"Inadimplência >90 dias: {_fmt_pct_inad(valor)}" + (f" no {periodo}." if periodo else ".")
                + (f" Junto com queda em: {', '.join(nomes_afetados)}." if afetados
                   else " Nenhum dos outros fundamentos (Lucro, ROE, Dividendo) está em queda ao mesmo tempo."))
        fontes = [{"trimestre": periodo, "fonte": inad.get("fonte"), "link": inad.get("link"), "pagina": inad.get("pagina")}]
        # resumoLinha (card compacto do topo, 05/12/2026, 4ª revisão): valor real + rótulo curto,
        # pedido do usuário ("Inadimplência alta (4,74%)") - diferente de `linha` (texto da escada,
        # usado na evolução "Por que está em alerta?"), só pro card resumido.
        resumo_linha = f"Inadimplência alta ({_fmt_pct_inad(valor)})"
    m = {"chave": "inadimplencia", "tituloCurto": "Inadimplência", "linha": linha, "frase": _FRASE_INADIMPLENCIA,
        "resumoLinha": resumo_linha,
        "pontos": None, "somaAntes": None, "somaDepois": None, "unidadePontos": None,
        "atual": None, "valorUnico": None, "triUnico": None, "fonteUnico": None, "linkUnico": None, "paginaUnico": None,
        "titulo": titulo, "texto": texto, "fontes": fontes, "cor": cor}
    if pontos_serie:
        m.update(pontos=[{"label": p["tri"], "valor": p["valor"]} for p in pontos_serie],
                 somaAntes=pontos_serie[0]["valor"] + pontos_serie[1]["valor"],
                 somaDepois=pontos_serie[2]["valor"] + pontos_serie[3]["valor"], unidadePontos="pct")
    elif not sem_dado:
        m.update(valorUnico=valor, triUnico=periodo, fonteUnico=inad.get("fonte"),
                 linkUnico=inad.get("link"), paginaUnico=inad.get("pagina"))
    return m


def _alerta_bancario(selo: dict | None, banco_alerta: dict | None, *, nome_banco: str | None = None) -> dict | None:
    """Fonte ÚNICA de alerta bancário pra render (04/12/2026, pedido do usuário: padronizar o
    alerta - PR #115 criou 2 visuais diferentes pra BBAS3 e BBDC4, "inaceitável, 3º banco seria um
    3º padrão"). Funde `d.seloFundamentos` (Lucro/ROE/Dividendo, `utils.signals.avaliar_fundamentos`)
    e `d.bancoAlerta` (`utils.banco_biblioteca.montar_alerta`, pipeline independente que só lê
    `biblioteca.json`) numa ÚNICA lista de motivos, ordem fixa Inadimplência -> Lucro -> ROE ->
    Dividendo, sem duplicar a mesma MÉTRICA quando os 2 sistemas concordam que ela piorou (quando
    os 2 têm a métrica, o Selo tem prioridade).

    ESCADA POR DADOS (05/12/2026, 7ª revisão, decisão travada do usuário, trava final - substitui
    de vez o `nivel`/`titulo`/`subtexto` do Selo sozinho pra BANCO; bug real do SANB11:
    `avaliar_fundamentos` só via "Lucro em queda" - 1 fundamento -, mas `bancoAlerta` somava o ROE
    depois, e a tela acabava mostrando título/nível de 1 fundamento com cor e subtexto de 2):
    SÓ PRA BANCO (`inad is not None`), `nivel`/`titulo`/`subtexto`/`cor` são SEMPRE recalculados
    aqui, juntos, a partir da contagem FINAL `afetados` (Lucro+ROE+Dividendo já fundidos - nunca o
    que o Selo viu sozinho). Conta só esses 3; Inadimplência NUNCA entra na escada - nem na cor,
    nem no título ("Observar:"), nem no subtexto - mas sempre aparece (1º bullet + card, topo e
    detalhe) quando o banco tem dado (valor real OU "sem dado", nunca escondida):
      - 1 de 3 = amarelo, "Observar: <fundamento>".
      - 2 ou 3 de 3 = laranja/vermelho, MESMO texto "Fundamentos em alerta" (o nível "estrutural"
        do Selo não é alcançável na prática - não dá pra chegar em 3 sem passar por 1 e 2 antes),
        subtexto "N fundamentos em alerta" (N = `afetados`, nunca a frase genérica do Selo comum).
      - 0 de 3 = SEM cor de escada (card neutro) - título é só o da própria Inadimplência
        (`resumoLinha`, ex. "Inadimplência alta (4,60%)"), NUNCA com o prefixo "Observar:" (bug
        real do BBDC4/BBDC3: 1ª tentativa confundiu "Inadimplência aparecer" com "Inadimplência
        contar pra escada" - card ficou amarelo/"Observar" só por causa dela, errado; 2ª tentativa
        foi pro outro extremo e escondeu o card inteiro - também errado, porque o detalhe já
        mostrava a Inadimplência mesmo com 0 de 3).
    Não-banco (`inad is None`, nunca tem `bancoAlerta` pra fundir): `nivel`/`titulo`/`subtexto`
    continuam só do Selo (`avaliar_fundamentos`), sem mudança - a contagem nunca diverge aqui, mas
    o texto do badge geral (CLAUDE.md 3.10) não é o mesmo da escada de banco.

    Inadimplência (05/12/2026, 3ª revisão - decisão travada do usuário: "bloco único, sem
    duplicar"): 1 bloco só "Alerta - [Nome do Banco]" (`tela/detalhe_fundo.js`), com a
    Inadimplência como 1º card (`cards[0]`, sempre presente quando é banco - dado real ou "sem
    dado", nunca escondida) e os cards de Lucro/ROE/Dividendo embaixo - nunca repete a
    Inadimplência de novo nos cards de baixo. Cor ÚNICA pro bloco inteiro (correção pedida pelo
    usuário com BRSR6, mesmo dia: a Inadimplência e os fundamentos usavam 2 níveis DIFERENTES -
    a própria escada pra Inadimplência, o nível do Selo pros outros - e isso gerava inconsistência
    real, cards de cor diferente na mesma tela pro mesmo banco): TODOS os cards (Inadimplência +
    Lucro/ROE/Dividendo) usam a MESMA cor, a da escada de `afetados` (`_NIVEIS_INADIMPLENCIA`,
    NÍVEL 1/2/3 = quantos dos 3 fundamentos estão em queda ao mesmo tempo - NÃO o nível do Selo).
    Card compacto do topo (05/12/2026, 4ª revisão - decisão travada do usuário: NÃO duplica o
    bloco detalhado de 4 cards grandes no topo; o topo mostra 1 card resumido só, igual o padrão
    do selo geral de qualquer ativo - mesmo título/subtexto do Selo (`titulo`/`subtexto`), mesma
    cor ÚNICA da escada (`cards[0].cor`), com 1 bullet por `motivo` usando `resumoLinha` (texto
    curto com o valor real quando disponível - "Inadimplência alta (4,74%)"/"ROE em queda
    (11,7%)" - só quando a métrica tem um ÚNICO valor atual pra mostrar; Lucro/Dividendo reusam
    `linha`, sem inventar % onde só há a série de 4 pontos). O bloco detalhado de 4 cards grandes
    continua existindo só embaixo (`tela/detalhe_fundo.js`, "Alerta - [Nome]"), nunca no topo -
    `tela/detalhe.js` decide entre o card resumido (banco) e o selo geral (`seloFundamentosTopoHtml`,
    qualquer ativo) no MESMO lugar, nunca os 2. As barras de evolução "Por que está em alerta?"
    (`tela/detalhe.js`) continuam lendo `motivos` (campo `linha`), que agora também traz a
    Inadimplência como 4º bloco de evolução (`_inadimplencia_motivo`).

    Cada motivo: `chave`, `tituloCurto` (rótulo curto da barra), `linha` (texto curto, já pronto),
    `resumoLinha` (bullet do card resumido do topo - igual `linha` quando não há valor único pra
    mostrar; com valor, mais específico: "Inadimplência alta (X%)"/"ROE em queda (X%)"), `frase`
    (explicação embaixo das barras), `pontos`/`somaAntes`/`somaDepois`/`unidadePontos`
    (barras) quando há histórico de 4 trimestres. `titulo`/`texto`/`fontes` viram os cards de texto
    do bloco "Alerta - [Nome]". Pro banco (`inad is not None` - mesmo gate de
    `_eh_banco_ou_tem_inadimplencia`), um motivo SÓ do Selo (sem o detalhe por trimestre do
    bancoAlerta) ainda ganha um card genérico (`_card_generico_selo`, decisão travada do usuário,
    05/12/2026, 3ª revisão, modelo BRSR6: o card de fundamentos não pode sumir só porque o banco
    ainda não tem biblioteca.json completo) - fonte "CVM"/"SEC EDGAR", sem link por trimestre.
    Pra NÃO banco (PETR4 com
    Lucro em queda, por exemplo), o motivo aparece só nas barras de evolução, nunca ganha card -
    senão o bloco "Alerta - [Nome]" vazaria pra empresa comum."""
    motivos: dict[str, dict] = {}
    nome_banco_final = nome_banco
    inad = (selo or {}).get("inadimplencia")
    if selo and selo.get("motivos"):
        P = selo.get("prova") or {}
        for linha in selo.get("motivos") or []:
            if linha.startswith("Lucro"):
                chave, prova = "lucro", P.get("lucro")
            elif linha.startswith("ROE"):
                chave, prova = "roe", P.get("roe")
            elif linha.startswith("Dividendo"):
                chave, prova = "dividendo", P.get("dividendo")
            else:
                continue
            m = {"chave": chave, "tituloCurto": _TITULOS_CURTOS[chave],
                "linha": linha, "frase": _FRASES_ALERTA[chave], "resumoLinha": linha,
                "pontos": None, "somaAntes": None, "somaDepois": None, "unidadePontos": None,
                "atual": None, "valorUnico": None, "triUnico": None,
                "fonteUnico": None, "linkUnico": None, "paginaUnico": None,
                "titulo": None, "texto": None, "fontes": None,
                # moeda (05/12/2026, fix pro Nubank/ROXO34): None aqui porque este card vem do
                # Selo (ativo não-BDR ou dado contábil próprio) - mesma moeda da cotação, igual
                # sempre. Só o card vindo de bancoAlerta/biblioteca.json (abaixo) pode sobrescrever
                # com a moeda real da fonte, quando o ponto cadastrado informa uma diferente.
                "moeda": None}
            if chave == "lucro" and prova:
                # "lpa": EUA, LPA por ação (contabil_sec.json, campo "lpa") - 2 casas, nunca bi/mi
                # nem "%" (bug achado nesta revisão: unidade errada reaproveitava "pct1" do ROE).
                m.update(pontos=prova["pontos"], somaAntes=prova["somaAntes"], somaDepois=prova["somaDepois"],
                        unidadePontos="lpa" if P.get("lucroPorAcao") else "bi")
            elif chave == "roe" and prova:
                # "frac1": ROE do Selo vem FRAÇÃO (lucro/patrimônio, ex. 0,028 - ver
                # tela.dados._roe_trimestral), precisa de ×100 pra virar "%" (bug achado em
                # produção, BBAS3 mostrando "0,0%": reusava "pct1" do bancoAlerta, que já vem em
                # PERCENTUAL - utils/banco_biblioteca.py lê direto de biblioteca.json - sem ×100).
                m.update(pontos=prova["pontos"], somaAntes=prova["somaAntes"], somaDepois=prova["somaDepois"],
                        unidadePontos=_UNIDADE_PONTOS_SELO["roe"], atual=prova.get("atual"))
                # resumoLinha (card compacto do topo, 05/12/2026, 4ª revisão): só o ROE tem valor
                # ATUAL disponível aqui (Lucro/Dividendo não - só a série de 4 pontos); com ele,
                # mostra "ROE em queda (11,7%)" no bullet resumido - sem inventar % onde não há dado.
                if prova.get("atual") is not None:
                    m["resumoLinha"] = f"ROE em queda ({_fmt_pct_frac(prova['atual'])})"
            elif chave == "dividendo" and prova:
                m.update(pontos=prova["pontos"], somaAntes=prova["somaAntes"], somaDepois=prova["somaDepois"],
                        unidadePontos=_UNIDADE_PONTOS_SELO["dividendo"])
            else:
                continue  # motivo no badge sem prova numérica correspondente - nunca deveria
                          # acontecer hoje (avaliar_fundamentos só decide com base na mesma prova),
                          # mas por segurança não inventa barra: pula, a linha já não tem de onde vir
            if inad is not None:
                # SÓ pra banco (inad só é não-None quando `_eh_banco_ou_tem_inadimplencia` já
                # confirmou isso) - card genérico do Selo, nunca pra empresa comum (PETR4 com
                # lucro em queda não pode ganhar um bloco "Alerta - Petrobras" que não existia,
                # bug que apareceria se este card fosse construído sem o gate de banco).
                m.update(_card_generico_selo(chave, prova, lucro_por_acao=P.get("lucroPorAcao")))
            motivos[chave] = m
    if banco_alerta and banco_alerta.get("cards"):
        nome_banco_final = banco_alerta.get("nomeBanco") or nome_banco_final
        for card in banco_alerta["cards"]:
            chave = card.get("chave")
            if not chave:
                continue
            if chave in motivos:
                # Selo já decide badge/barras pra essa métrica (prioridade, igual antes desta
                # mudança) - mas o CARD detalhado (título/texto/fonte+link+página por trimestre)
                # só existe em bancoAlerta (biblioteca.json), então entra mesmo assim no bloco
                # "Alerta - [Nome]" de baixo; nunca descarta uma fonte real já disponível.
                motivos[chave].update(titulo=card["titulo"], texto=card["texto"], fontes=card["fontes"])
                continue
            motivos[chave] = {
                "chave": chave, "tituloCurto": card.get("tituloCurto") or _TITULOS_CURTOS.get(chave, chave),
                "linha": card["linhaAlerta"], "frase": card["texto"], "resumoLinha": card["linhaAlerta"],
                "pontos": card.get("pontos"), "somaAntes": card.get("somaAntes"),
                "somaDepois": card.get("somaDepois"), "unidadePontos": card.get("unidadePontos"),
                "atual": None, "valorUnico": card.get("valorUnico"), "triUnico": card.get("triUnico"),
                "fonteUnico": (card.get("fontes") or [{}])[0].get("fonte") if card.get("valorUnico") is not None else None,
                "linkUnico": (card.get("fontes") or [{}])[0].get("link") if card.get("valorUnico") is not None else None,
                "paginaUnico": (card.get("fontes") or [{}])[0].get("pagina") if card.get("valorUnico") is not None else None,
                "titulo": card["titulo"], "texto": card["texto"], "fontes": card["fontes"],
                # moeda (05/12/2026, fix pro Nubank/ROXO34 - CLAUDE.md 2.1): vem do ponto
                # cadastrado em biblioteca.json (utils.banco_biblioteca); None = sem moeda
                # informada, front cai no fallback `d.moeda` de sempre (nenhuma mudança pros
                # bancos já cadastrados, que nunca tiveram esse campo).
                "moeda": card.get("moeda"),
            }
    if not motivos and inad is None:
        return None
    ordenados_fundamentos = [motivos[c] for c in _ORDEM_ALERTA if c in motivos]
    # `afetados` é a CONTAGEM final (Selo + bancoAlerta já fundidos) - nunca só o que o Selo via
    # sozinho (bug real do SANB11: `bancoAlerta` acrescentava o ROE depois de o Selo já ter
    # decidido "1 fundamento" sozinho). `nivel`/`titulo`/`subtexto`/`cor` são TODOS recalculados
    # daqui, juntos - nunca título de um nível com cor/texto de outro (ver docstring da função).
    afetados = len(ordenados_fundamentos)
    nomes_afetados = [m["tituloCurto"] for m in ordenados_fundamentos]
    inad_motivo = _inadimplencia_motivo(inad, afetados, nomes_afetados)
    ordenados = ([inad_motivo] if inad_motivo else []) + ordenados_fundamentos
    if inad is not None:
        # Banco (confirmado pelo gate de `_eh_banco_ou_tem_inadimplencia`): nivel/titulo/subtexto
        # SEMPRE recalculados da contagem final `afetados` (escada por dados, só Lucro/ROE/
        # Dividendo - Inadimplência NUNCA entra nela, mesmo tendo valor real ou tendência própria).
        if afetados == 1:
            nivel, titulo, subtexto = 1, f"Observar: {ordenados_fundamentos[0]['linha']}", "1 fundamento em alerta"
        elif afetados >= 2:
            nivel = 2 if afetados == 2 else 3
            titulo, subtexto = "Fundamentos em alerta", f"{afetados} fundamentos em alerta"
        elif inad_motivo:
            # 0 dos 3 fundamentos em queda - card NEUTRO, só com a Inadimplência (valor real ou
            # "sem dado"), sem cor de escada e sem o prefixo "Observar:" (Inadimplência não é um
            # nível da escada, é só o dado dela mesma - bug real do BBDC4/BBDC3: sem isso, ficava
            # sem nenhum card no topo mesmo tendo alerta no bloco detalhado de baixo).
            nivel, titulo = None, inad_motivo["resumoLinha"]
            subtexto = "Lucro, ROE e Dividendo não estão em queda."
        else:
            nivel = titulo = subtexto = None
    else:
        # Não-banco: nunca tem `bancoAlerta` pra fundir (gate de `_card_generico_selo`/`cards`
        # garante isso), então `afetados` nunca diverge do que o Selo já decidiu sozinho - usa o
        # nivel/titulo/subtexto dele direto, sem reinventar o texto geral (CLAUDE.md 3.10).
        nivel = selo.get("nivel") if selo else None
        titulo = selo.get("titulo") if selo else None
        subtexto = selo.get("subtexto") if selo else None
    # Cor ÚNICA pros cards de Lucro/ROE/Dividendo, a da escada de `afetados` (_NIVEIS_INADIMPLENCIA);
    # a Inadimplência usa a sua própria (`inad_motivo["cor"]`, mesma tabela, calculada dentro de
    # `_inadimplencia_motivo`) - as 2 sempre concordam porque usam a mesma contagem `afetados`.
    cor_geral = _NIVEIS_INADIMPLENCIA.get(afetados, (None, None))[1]
    cards = []
    if inad_motivo and inad_motivo.get("titulo") and inad_motivo.get("texto"):
        cards.append(inad_motivo)
    cards += [{**m, "cor": cor_geral} for m in ordenados_fundamentos if m.get("titulo") and m.get("texto")]
    return {"nivel": nivel, "titulo": titulo, "subtexto": subtexto, "nomeBanco": nome_banco_final,
           "motivos": ordenados, "cards": cards, "inadimplencia": inad_motivo}


def alerta_risco_naofinanceiro(ticker_curto: str, info: dict | None) -> dict | None:
    """Alerta de Risco - Modo Conservador, pra empresa NÃO-financeira (ver CLAUDE.md, seção sobre
    o Alerta de Risco não-bancário - 4 indicadores de balanço, só CVM estruturada). Banco usa o
    bloco de Inadimplência/PDD/etc. próprio (`utils.banco`/`d.alertaBancario`) - nunca os 2 ao
    mesmo tempo pro mesmo ticker, por isso o gate `eh_banco` aqui."""
    if eh_banco(info):
        return None
    indicadores = _indicadores_risco_cvm(ticker_curto)
    return _montar_alerta_risco(indicadores)


def montar(ticker: str, d: dict, r: Resultado, comparadores: dict, padrao: str, dados_fixos: dict | None = None,
          renda_fixa: dict | None = None) -> dict:
    """Pacote completo da tela para um ticker."""
    info, hist = d["info"], d["hist"]
    cod = info.get("currency") or ("BRL" if ticker.endswith(".SA") else "USD")
    moeda = SIMBOLO.get(cod, cod)
    curto = ticker[:-3] if ticker.endswith(".SA") else ticker
    f = fundamentos(d, r, ticker)

    bt5, btmax = _backtest(hist, 5, curto), _backtest(hist, None, curto)
    quebrou, motivo = fundamento_quebrou(f["lucros"], f["dl_ebitda"])
    # direção da tendência: só a posição do preço em relação à média de 200 dias
    direcao = "—" if r.mm200 is None else ("Alta" if r.preco_atual > r.mm200 else "Baixa")
    pontos_lpa = _pontos_anuais(d.get("lpa_anual"))
    lpa_anos = pontos_lpa[-3:]
    regra = regra_prejuizo([v for _, v in lpa_anos])
    lpa_media_3a = regra["media"] if regra["status"] in ("ok", "excluido") else None
    graham = graham_duas_versoes(f["lpa"], lpa_media_3a, f["vpa"])
    # médias de 5 e 10 anos: mesma fonte anual (Yahoo, ou SEC quando disponível - ver
    # app.lpa_anual_eua), sem estender com dado trimestral; "Sem dado" quando a fonte não tem os
    # anos pedidos (o Yahoo sozinho costuma trazer só ~4 anos; a SEC, bem mais)
    lpa_media_5a, lpa_media_10a = _media_n_anos(pontos_lpa, 5), _media_n_anos(pontos_lpa, 10)
    pl_conservador = r.preco_atual / lpa_media_10a if lpa_media_10a and lpa_media_10a > 0 and r.preco_atual else None
    teto_conservador = lpa_media_10a * 15 if lpa_media_10a and lpa_media_10a > 0 else None
    # Faixa de preço do modo Conservador: valuation (âncora = preço médio dos últimos 1 ano), não
    # a faixa de preço histórica de 52 semanas. Sem 1 ano de histórico de preço: fica None, e a
    # tela usa a faixa de 52 semanas como alternativa visual (nunca inventa o teto).
    teto_v = teto_valuation_conservador(r.media_fechamentos, r.media_fech_3a, r.media_fech_5a)
    faixa = zonas(r.minimo_1a, r.maximo_1a)   # faixa de 52 semanas: usada abaixo também por modo_simons/zOport/zCara
    conservador_faixa = None
    if teto_v["teto"] is not None:
        # zona neutra alargada: 30% acima da âncora, não trava em "Cara" assim que passa do teto
        caro_acima = teto_v["teto"] * 1.30
        oportunidade_ate = teto_v["teto"] * 0.70
        estado_c = decidir_estado_conservador(r.preco_atual, teto_v["teto"], caro_acima,
                                              quebrou=quebrou, motivo_quebra=motivo, simbolo=moeda)
        conservador_faixa = {
            "ancora1a": _n(teto_v["ancora1a"], 4), "teto": _n(teto_v["teto"], 4),
            "oportunidadeAte": _n(oportunidade_ate, 4), "caroAcima": _n(caro_acima, 4),
            # referência extra (não trava a decisão, só marcada na própria barra): limite de 3 anos
            # (margem de 40%), de 5 anos (margem de 50%) e a média de 200 dias
            "limite3a": _n(teto_v["limite3a"], 4), "limite5a": _n(teto_v["limite5a"], 4),
            "mm200": _n(r.mm200, 4),
            "decisao": {"codigo": estado_c.codigo, "rotulo": estado_c.rotulo, "texto": estado_c.texto,
                       "zona": estado_c.zona, "validado": estado_c.validado, "alerta": estado_c.alerta},
        }
    estado = decidir_estado(
        r.percentil, r.minimo_1a, r.maximo_1a,
        compra_validada=bool(bt5 and bt5["compraValidada"]),
        venda_validada=bool(bt5 and bt5["vendaValidada"]),
        quebrou=quebrou, motivo_quebra=motivo, simbolo=moeda,
        preco=r.preco_atual, tendencia=direcao)

    # guidance oficial da empresa (OVERRIDE) ganha do consenso do Yahoo no LPA projetado
    lynch = modo_lynch(d, f["pl"], regra)
    pl_ = preco_lynch(r.preco_atual, r.mm200, moeda)
    lynch["preco"] = None if not pl_ else {**pl_, "dist": _n(pl_["dist"], 2), "mm200": _n(r.mm200, 4),
                                           **{k: _n(pl_[k], 4) for k in ("bemAbaixoAte", "oportunidadeAte", "caroAcima")}}
    g = guidance_oficial(curto, acoes_padrao=f["acoes"])
    guia = None
    # consenso do Yahoo para o ano em curso, guardado antes do guidance substituir (card de P/L mostra os dois)
    fu = lynch["futuro"]
    consenso_ano = {"lpa": fu["lpaEsteAno"], "analistas": fu["analistas"], "baixa": fu["lpaBaixa"], "alta": fu["lpaAlta"]}
    if g:
        lynch["futuro"].update({"lpaEsteAno": _n(g["lpa"], 4), "lpaBaixa": _n(g["lpaMin"], 4),
                                "lpaAlta": _n(g["lpaMax"], 4), "analistas": None})
        guia = {"lpa": _n(g["lpa"], 4), "lpaMin": _n(g["lpaMin"], 4), "lpaMax": _n(g["lpaMax"], 4),
                "dividendo": _n(g["dividendo"], 4), "payout": _n(g["payout"], 4),
                "lucroMin": _n(g["lucroMin"], 0), "lucroMax": _n(g["lucroMax"], 0),
                "acoes": _n(g["acoes"], 0), "fonte": g["fonte"], "data": g["data"],
                "url": g["url"] if g["url"].startswith("https://") else "", "metodo": g["metodo"],
                "acoesFonte": g["acoesFonte"], "lucroTipo": g["lucroTipo"], "porLpa": g.get("porLpa", False),
                "periodo": g.get("periodo", ""), "dividendoFonte": g.get("dividendoFonte", ""),
                "bases": g.get("bases", [])}
    guidance_inicial = _inicial(curto, guia, lpa_anos, r, f["acoes"])

    after = None
    if info.get("postMarketPrice") and info.get("postMarketChangePercent") is not None:
        hora = ""
        try:
            fuso = info.get("exchangeTimezoneName") or "America/New_York"
            hora = f"{pd.Timestamp(info['postMarketTime'], unit='s', tz='UTC').tz_convert(fuso):%H:%M}"
        except Exception:
            pass
        after = {"preco": _n(info["postMarketPrice"], 4), "variacao": _n(info["postMarketChangePercent"], 2),
                 "hora": hora}

    series = series_do_grafico(hist, d.get("intraday") or {})
    um_ano = series["1a"]
    agora = pd.Timestamp.now(tz="America/Sao_Paulo")
    return {
        "ticker": curto, "nome": info.get("shortName") or info.get("longName") or curto,
        "razao": info.get("longName") or info.get("shortName") or curto,
        "bolsa": info.get("fullExchangeName") or info.get("exchange") or "",
        "moeda": moeda, "codMoeda": cod, "fonte": "Yahoo Finance",
        "data": f"{r.data_ultimo:%d/%m/%Y}", "atualizado": f"{agora:%d/%m/%Y} às {agora:%H:%M}",
        "preco": _n(r.preco_atual, 4), "varDia": _n(r.variacao_dia, 2), "after": after,
        "min52": _n(r.minimo_1a, 4), "max52": _n(r.maximo_1a, 4),
        "min30": _n(r.minimo_30d, 4), "max30": _n(r.maximo_30d, 4),
        "mm200": _n(r.mm200, 4), "tendencia": direcao, "forca": _n(r.ifr, 0),
        "dist200d7d": _n(r.dist_mm200_7d, 2), "forca7d": _n(r.ifr_7d, 0),
        "lpaAnos": [{"ano": a, "lpa": _n(v, 4)} for a, v in lpa_anos],
        "lpaAnualFonte": d.get("lpa_anual_fonte") or "",
        "lpaAnualSecMotivo": d.get("lpa_anual_sec_motivo") or "",
        "outlookTrimestral": _com_proximo_anuncio(outlook_trimestral_eua(ticker), info),
        "regra": {"status": regra["status"], "media": _n(regra["media"], 4), "mensagem": regra["mensagem"]},
        "lpaMedia5a": _n(lpa_media_5a, 4), "lpaMedia10a": _n(lpa_media_10a, 4),
        "plConservador": _n(pl_conservador, 2), "tetoConservador": _n(teto_conservador, 2),
        "conservadorFaixa": conservador_faixa,
        "lynch": lynch,
        "guidance": guia, "consensoAno": consenso_ano,
        "guidanceInicial": guidance_inicial,
        "simons": modo_simons(hist, r, faixa),
        "pl": _n(f["pl"], 4), "plMedio12": _n(f["pl_medio"], 4), "precoMedio12": _n(f["preco_medio"], 4), "mediaDesde": f["media_desde"], "mediaMeses": f["media_meses"], "plMetodo": f["metodo"],
        "lpa": _n(f["lpa"], 4), "lpaAgora": _n(f["lpa_agora"], 4), "lpa12Atras": _n(f["lpa_antes"], 4),
        "baseLpa": f["base_lpa"], "balanco": f["balanco"], "lpaFonte": f["lpa_fonte"], "lpaSec": f["lpa_sec"],
        "atualizacao": atualizacao_contabil(f["lpa_sec"]),
        "receita": _n(f["receita"], 0), "receitaMedia": _n(f["receita_media"], 0),
        "receitaPrev": _n(f["receita_prev"], 0), "analistasReceitaAno": f["analistas_rec"],
        "dividendo": _n(f["div"], 4), "dividendo12Atras": _n(f["div_antes"], 4),
        "dyMedio12": _n(f["dy_medio"], 4), "dividendos5Anos": _n(f["div5"], 4),
        "acoes": _n(f["acoes"], 0), "acoesFonte": f["acoes_fonte"], "vpa": _n(f["vpa"], 4),
        "plHistorico": _n(f["pl_hist"], 4), "plHistAnos": _n(f["anos_hist"], 1),
        "graham": _n(graham["usado"], 4), "grahamAtual": _n(graham["atual"], 4),
        "grahamMedia": _n(graham["media"], 4), "grahamBase": graham["base"], "grahamAviso": graham["aviso"],
        "lpaMedio3a": _n(lpa_media_3a, 4),
        "justoPL": _n(f["justo_pl"], 4),
        "bazin": _n(f["bazin"], 4), "divMedio5": _n(f["div_medio5"], 4),
        "retorno": {"periodos": ROTULO_PERIODOS,
                    "total": [_n(x, 2) for x in (r.retorno_1a, r.retorno_3a, r.retorno_5a)],
                    "preco": [_n(x, 2) for x in (r.retorno_preco_1a, r.retorno_preco_3a, r.retorno_preco_5a)]},
        "preco1AnoAtras": um_ano["c"][0] if um_ano else None,
        "data1AnoAtras": f"{pd.Timestamp(um_ano['t'][0], unit='ms'):%d/%m/%Y}" if um_ano else None,
        "dadosFixos": dados_fixos_tela(dados_fixos, r.preco_atual, moeda_cotacao=cod),
        "comparadores": comparadores, "comparadorPadrao": padrao, "rendaFixa": renda_fixa or {},
        # Selo de Fundamentos (issue #47, item 11; ligado com dado real em 28/11/2026, ver
        # _fundamentos_selo): lucro e dividendo vêm dos 4 trimestres já salvos (contabil_br.json/
        # contabil_sec.json + dados_fixos.json) - sem ROE (sem série trimestral em nenhuma fonte),
        # o selo fica limitado a Níveis 1/2; sem 4 trimestres de lucro pro ticker, devolve None e o
        # selo não aparece (nunca inventa). Ver limitação de ROE/Nível 3 no CLAUDE.md.
        "seloFundamentos": _fundamentos_selo(f["lpa_sec"], dados_fixos, ticker_curto=curto, info=info),
        "backtest": {"5a": bt5, "max": btmax},
        "decisao": {"codigo": estado.codigo, "rotulo": estado.rotulo, "texto": estado.texto, "zona": estado.zona,
                    "validado": estado.validado, "alerta": estado.alerta},
        "zOport": _n(faixa.oportunidade_ate, 4), "zCara": _n(faixa.cara_acima, 4),
        "faixas": faixas_por_periodo(hist, r.preco_atual, compra_validada_52=bool(bt5 and bt5["compraValidada"]),
                                     quebrou=quebrou, motivo=motivo, simbolo=moeda, tendencia=direcao),
        "series": series,
    }
