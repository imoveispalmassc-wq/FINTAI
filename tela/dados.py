"""Monta, a partir dos dados do Yahoo Finance, o pacote único que a tela de detalhes lê.

Fonte única de verdade: cada indicador é calculado uma vez aqui e todas as seções da tela
usam o mesmo valor. O que faltar vai como None e a tela mostra "Dados indisponíveis".
"""
from __future__ import annotations

import json
from pathlib import Path

import math

import pandas as pd

from calculos import (Resultado, crescimento_lpa, dividendos_por_ano, ultimos_dividendos, dy_atual_e_medio, lpa_contabil_ttm, media_no_periodo, pl_medio_12m, pl_medio_contabil,
                      graham_duas_versoes, pl_medio_longo, preco_justo_graham, preco_teto_bazin,
                      retorno_em_dinheiro, tem_historico, teto_valuation_conservador)
from utils import base_acoes
from utils import dados_fixos as _df
from utils import escala_preco
from utils.busca_nome import codigo_dos_dados
from utils import trimestre_cvm
from utils.balanco_cvm import indicadores_12m as _balanco_12m
from utils.balanco_cvm import indicadores_do_ticker as _indicadores_risco_cvm
from utils.banco import eh_banco
from utils.risco_naofinanceiro import montar_alerta_risco as _montar_alerta_risco
from utils.biblioteca import buscar_na_biblioteca
from utils.lynch import crescimento_anual, peg, preco_lynch, regra_prejuizo, veredito
from utils.outlook_trimestral_eua import base_lpa_outlook
from utils.override import guidance as guidance_oficial
from utils.override import guidance_inicial
from utils.percentile import percentil_na_faixa, zonas
from utils.signals import (avaliar_fundamentos, backtest_percentil, decidir_estado, decidir_estado_conservador,
                           fundamento_quebrou, selo_backtest)
from utils.simons import SELO as SELO_SIMONS
from utils.simons import JANELA, classificar, historico, leitura, melhor_linha, queda_desde_topo, timing

SIMBOLO = {"BRL": "R$", "USD": "US$", "EUR": "€", "GBP": "£",
           "KRW": "₩", "JPY": "¥", "TWD": "NT$", "HKD": "HK$"}     # as da lista da Ásia, iguais às da tabela
ROTULO_PERIODOS = ["1 ano", "3 anos", "5 anos"]


# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# tela.dados (ou faz monkeypatch neles aqui) continua funcionando.
from tela.series import (  # noqa: E402,F401
    _n,
    _sem_fuso,
    _serie,
    series_do_grafico,
    ultimo_balanco,
)


ARQ_CONTABIL_SEC = Path(__file__).resolve().parent.parent / "utils" / "contabil_sec.json"
ARQ_OUTLOOK_TRI = Path(__file__).resolve().parent.parent / "utils" / "guidance_trimestral_eua.json"


def com_proximo_resultado(card: dict, ticker: str) -> dict:
    """Acrescenta ao card de futuro a data do PRÓXIMO RESULTADO do trimestre do guidance, lida SOMENTE da biblioteca
    gravada (`utils/proximo_resultado.json`) - a tela nunca busca o Yahoo ao vivo para isso. Sem entrada gravada,
    `proximoResultado` fica None e a linha não aparece."""
    from utils import proximo_resultado as _pr

    return {**card, "proximoResultado": _pr.para_tela(ticker, card.get("periodo") or (card.get("ajustado") or {}).get("periodo") or "")}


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
            "lpaAjusteMin": _n(c.get("lpa_ajuste_min"), 4), "lpaAjusteMax": _n(c.get("lpa_ajuste_max"), 4),
            "moedaOriginal": c.get("moeda_original") or "", "taxaCambio": _n(c.get("taxa_cambio"), 4),
            "taxaCambioData": c.get("taxa_cambio_data") or "", "atualizacao": atualizacao_contabil(c, ticker=ticker),
            # base do LPA guiado: gravada pelo robô (lpa_base) ou lida do trecho guardado do documento
            "lpaBase": c.get("lpa_base") or base_lpa_outlook(c.get("trecho"))}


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
    if fator := _df.fator_do_contabil(curto):          # BBDC3/BBDC4: a PN recebe 10% a mais (29/12/2026); o arquivo guarda a média das ações
        c = {**c, "lpa_12m": round(c["lucro_12m"] / c["acoes"] * fator, 4), "lucroPorPapelFator": fator,
             "fonte": (c.get("fonte") or "Divulgação de Resultados") + "; a PN recebe 10% a mais que a ON"}
    return float(c["lpa_12m"]), c.get("fonte") or "Divulgação de Resultados", c


def lucro_12m_cvm(fixos: dict | None, hist, hoje) -> dict | None:
    """B3 sem release configurado (24/12/2026): LPA = lucro de 12 meses ÷ ações totais das tabelas ITR/DFP da CVM, que o robô
    `fixos_cvm` grava em `dados_fixos.json`. Antes vinha do Yahoo e sumia quando ele falhava. Mesmo formato do registro contábil.

    None (segue no Yahoo): ticker sem esse registro, balanço com mais de 230 dias, ou desdobramento/bonificação depois do balanço
    (as ações do ITR estariam em outra base)."""
    from utils.fixos_cvm import IDADE_MAX, ORIGEM

    f = fixos or {}
    fim = _dia(f.get("data_ultimo_balanco"))
    if f.get("origem") != ORIGEM or f.get("lucro_12m") is None or not f.get("acoes_total") or not fim or (hoje - fim).days > IDADE_MAX:
        return None
    if "Stock Splits" in hist and any(v > 0 and v != 1 and i.date() > fim for i, v in hist["Stock Splits"].items()):
        return None
    tri = f.get("trimestres") or []
    return {"status": "ok", "base": "contábil", "origem": ORIGEM, "lucro_12m": f["lucro_12m"], "acoes": f["acoes_total"], "lucroPorPapelFator": f.get("lucro_por_papel_fator"),
            "lpa_12m": round(f["lucro_12m"] / f["acoes_total"] * (f.get("lucro_por_papel_fator") or 1), 4), "trimestres": tri, "data": tri[-1].get("data") if tri else None,
            "fonte": "CVM, lucro de 12 meses" + (" das operações que continuam" if f.get("descontinuado_o_que") else "") + (" por ação; a PN recebe 10% a mais que a ON (ITR/DFP)" if f.get("papel") else " ÷ ações totais (ITR/DFP)"), "fonte_acoes": "CVM, total emitido (ITR)"}


def avisos_lucro(ticker: str | None, lpa_sec: dict | None, tabela: dict | None = None) -> list[dict]:
    """Valor extraordinário que a empresa informa dentro do lucro oficial (24/12/2026, UGPA3): só avisa, não muda número nenhum.
    `utils/avisos_lucro.json`, conferido à mão, com fonte, link oficial e página; faltou um, não aparece. Sai sozinho quando o
    trimestre deixa os 4 do lucro de 12 meses. Valor somado de vários trimestres: `trimestre` é o mais antigo da soma; a
    parte que sobra fica em outro aviso com `depois_de` = esse mesmo trimestre, que só aparece quando ele sai."""
    if tabela is None:
        try:
            tabela = json.loads((Path(__file__).parent.parent / "utils" / "avisos_lucro.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
    fins = {t.get("fim") for t in (lpa_sec or {}).get("trimestres") or []}
    oficial = ("https://www.rad.cvm.gov.br/", "https://www.sec.gov/", "https://api.mziq.com/mzfilemanager/")      # mziq: arquivos do RI (AZUL3)
    ultimo = ((lpa_sec or {}).get("trimestres") or [{}])[-1].get("fim")
    # variacao_sem_ganho: % do lucro do trimestre em um ano sem os ganhos pontuais, dito pela empresa. Só vale para o último
    # trimestre, o mesmo que a etapa Crescimento do Estudo compara. operacao_prejuizo (IONQ): o balanço traz prejuízo da
    # operação no trimestre e o lucro só existe pelo ganho do aviso; mesma validade.
    # variacao_antes_imposto (PANW): % em um ano do lucro antes do imposto, os dois valores do próprio balanço; mesma validade
    return [{**{k: a[k] for k in ("texto", "fonte", "link", "pagina")},
             **({"variacaoSemGanho": a["variacao_sem_ganho"]} if a.get("variacao_sem_ganho") is not None and a["trimestre"] == ultimo else {}),
             **({"valor": a["valor"], "tirarDoAno": a["tirar_do_ano"], "oQue": a["o_que"]} if a.get("tirar_do_ano") and a.get("o_que") and a.get("valor") else {}),
             **({"valor": a["valor"], "oQue": a["o_que"], "moeda": a.get("moeda")} if not a.get("tirar_do_ano") and a.get("o_que") and a.get("valor") else {}),
             **({"operacaoPrejuizo": True} if a.get("operacao_prejuizo") and a["trimestre"] == ultimo else {}),
             **({"variacaoAntesImposto": a["variacao_antes_imposto"]} if a.get("variacao_antes_imposto") is not None and a["trimestre"] == ultimo else {})}
            for a in tabela.get((ticker or "").upper().removesuffix(".SA"), [])
            if a.get("trimestre") in fins and a.get("depois_de") not in fins and a.get("texto") and a.get("fonte") and a.get("pagina") and (a.get("link") or "").startswith(oficial)]


IMPOSTO_BR = 0.34          # IRPJ (25%) + CSLL (9%), a soma cheia da lei para empresa que não é financeira


def pl_limpo(avisos: list[dict], lpa_sec: dict | None, lpa: float | None, preco: float | None) -> dict | None:
    """LPA e P/L de 12 meses sem os itens pontuais já conferidos (29/12/2026, pedido do usuário). Só informa: o oficial segue em toda conta.
    Item gravado antes do imposto (`tirar_do_ano`) sai com o desconto de `IMPOSTO_BR`: a empresa não publica o imposto de cada item, então
    a tela diz "valor aproximado". Só entra item marcado; AURA33 não é: os contratos de ouro mexem nos 4 trimestres e só um foi conferido."""
    itens, lucro = [a for a in avisos if a.get("tirarDoAno")], (lpa_sec or {}).get("lucro_12m")
    if not itens or not lucro or lucro <= 0 or not lpa or lpa <= 0 or not preco:
        return None
    por_item: dict[str, float] = {}
    for a in itens:
        por_item[a["oQue"]] = por_item.get(a["oQue"], 0) + a["valor"] * (1 - IMPOSTO_BR if a["tirarDoAno"] == "antes do imposto" else 1)
    tirado = sum(por_item.values())
    limpo = lpa * (1 - tirado / lucro)
    if abs(tirado / lucro) < 0.01:                 # menos de 1% do lucro: o P/L não muda de verdade
        return None
    return {"lpa": round(limpo, 4), "pl": round(preco / limpo, 4) if limpo > 0 else None, "tirado": round(tirado), "parte": round(tirado / lucro * 100),
            "oQue": " e ".join(por_item), "itens": [{"oQue": k, "valor": round(v), "parte": round(v / lucro * 100)} for k, v in por_item.items()],
            "semImposto": any(a["tirarDoAno"] == "antes do imposto" for a in itens)}


def _dia(txt):
    import datetime as dt

    try:
        return dt.datetime.strptime(txt or "", "%d/%m/%Y").date()
    except (TypeError, ValueError):
        return None


def situacao_balanco(ticker: str | None, c: dict, hoje) -> str | None:
    """Cor da bolinha (23/12/2026): o último balanço divulgado já está na conta? Não depende da hora da gravação.

    "verde": sim. "amarela": um balanço novo pode já ter saído (sem confirmação). "vermelha": já saiu, ou o prazo legal
    acabou, e ele ainda não entrou. None: sem data para saber (sem bolinha). Só usa datas já gravadas, sem rede.
    Trimestre de ~91 dias; prazo máximo de entrega à SEC/CVM: 90 dias (balanço anual)."""
    import datetime as dt

    from utils import proximo_resultado as _pr

    dias = lambda n: dt.timedelta(days=n)  # noqa: E731
    tri = c.get("trimestres") or []
    doc = _dia(c.get("data"))
    if tri:
        fim = _dia(tri[-1].get("fim"))
        if not fim:
            return None
        fim_novo = fim + dias(91)
        prazo, saida = fim_novo + dias(90), fim_novo + dias(12)      # os primeiros balanços saem ~2 semanas após o fim
        lido = _dia((_ler(ARQ_OUTLOOK_TRI).get((ticker or "").upper()) or {}).get("data"))
        if lido and lido >= fim_novo and lido > (doc or fim):        # o robô já leu o comunicado do trimestre seguinte
            return "vermelha"
    elif doc:                                                        # guidance: conta a partir do comunicado
        fim_novo = doc + dias(45)
        prazo, saida = doc + dias(120), doc + dias(80)
    else:
        return None
    datas = [(q, bool(e.get("oficial"))) for e in _pr.todas(ticker) if (q := _dia(e.get("data"))) and q >= fim_novo]
    if datas:
        saida, oficial = min(datas)
        if oficial and hoje > saida + dias(1):                       # 1 dia de folga: o robô roda 1 vez por dia
            return "vermelha"
        saida += dias(1)
    return "vermelha" if hoje > prazo else "amarela" if hoje >= saida else "verde"


def atualizacao_contabil(c: dict | None, agora=None, ticker: str | None = None) -> dict | None:
    """Indicador de atualização do contábil gravado pelo robô ("17/11 18:32", Brasília).

    Devolve o texto e a hora em ISO (com o ano) e a cor da bolinha (`situacao_balanco`)."""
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
            "tri": c.get("trimestre_ref"), "triData": c.get("trimestre_data"),
            "bola": situacao_balanco(ticker, c, agora.date())}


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


PAPEL_NOS_EUA = {"TSMC34": "TSM", "ROXO34": "NU"}      # papel da B3 -> a mesma empresa em `contabil_sec.json`


def _registro_da_empresa(curto: str) -> dict | None:
    r = _ler(ARQ_CONTABIL_SEC).get(PAPEL_NOS_EUA.get(curto.upper(), "")) or {}
    return r if r.get("status") == "ok" else None


def _acoes_eua(info: dict, lpa_sec: dict | None, fixos: dict | None) -> tuple[float | None, str]:
    """EUA: total de TODAS as classes. O `sharesOutstanding` do Yahoo traz só a classe do ticker (24/12/2026: DELL 305,58 mi
    de ~630 mi; também GOOGL, META, NKE, V...); o total dele é o `impliedSharesOutstanding` (valor de mercado ÷ preço).

    1. SEC (dados fixos), se bater com o total do Yahoo em até 10%; 2. sem o Yahoo, SEC se for coerente com o próprio
    lucro (lucro total ÷ LPA); 3. total do Yahoo."""
    sec = (fixos or {}).get("acoes_total") if (fixos or {}).get("status") == "ok" else None
    total = info.get("impliedSharesOutstanding") or info.get("sharesOutstanding")
    if sec and total:
        return (float(sec), "SEC") if abs(sec / total - 1) <= 0.10 else (total, "Yahoo")
    if sec:
        lucro, lpa = fixos.get("lucro_12m"), (lpa_sec or {}).get("lpa_12m") if (lpa_sec or {}).get("status") == "ok" else None
        coerente = not lucro or not lpa or 0.6 <= sec / (lucro / lpa) <= 1.6
        return (float(sec), "SEC") if coerente else (None, "SEC: quantidade de ações incoerente com o lucro")
    return total, "Yahoo"


def _sem_acoes_reprovadas(ticker: str, fixos: dict | None, usadas: float | None) -> dict | None:
    """EUA: se a quantidade da SEC foi reprovada em `_acoes_eua`, ela também não serve para o P/VP e o LPA do card."""
    if ticker.upper().endswith(".SA") or not (fixos or {}).get("acoes_total") or fixos["acoes_total"] == usadas:
        return fixos
    return {**fixos, "acoes_total": None}


def acoes_oficiais(info: dict, lpa_sec: dict | None, ticker: str | None = None,
                   fixos: dict | None = None) -> tuple[float | None, str]:
    """Número de ações para lucro total = LPA × ações. O contábil do robô traz o número usado no próprio LPA
    (ex.: PETR4 ON+PN oficial do 6-K/ITR, 12,89 bi) - esse ganha do Yahoo, que para a PETR4 devolve só a PN
    (5,45 bi) e deixava o lucro total 2,4x menor que o oficial (issue #25).

    BDR/empresa em US$ (05/12/2026, Nubank/ROXO34): mesma trava de `contabil_12m` - nunca cai no
    Yahoo pra "Ações em circulação" de um ticker cadastrado em `utils/dados_usd.json`."""
    if lpa_sec and lpa_sec.get("status") == "ok" and lpa_sec.get("acoes"):
        return float(lpa_sec["acoes"]), lpa_sec.get("fonte_acoes") or "mesmo número de ações do LPA contábil"
    if ticker and _df.tem_usd(ticker):
        return None, "LPA em US$, cotação em R$ - sem conversão cambial"
    if ticker and not ticker.upper().endswith(".SA"):
        return _acoes_eua(info, lpa_sec, fixos)
    return info.get("sharesOutstanding") or info.get("impliedSharesOutstanding"), "Yahoo"


def fundamentos(d: dict, r: Resultado, ticker: str | None = None, dados_fixos: dict | None = None) -> dict:
    """Indicadores fundamentalistas, calculados uma única vez."""
    info, hist, lpa_tri = d["info"], _sem_fuso(d["hist"]), d["lpa_tri"]
    preco, fim = r.preco_atual, r.data_ultimo
    lpa, lpa_fonte, lpa_sec = contabil_12m(ticker, info.get("trailingEps") or info.get("epsTrailingTwelveMonths"))
    if ticker and ticker.upper().endswith(".SA") and str(lpa_fonte).startswith("Yahoo"):
        cvm = lucro_12m_cvm(dados_fixos, hist, fim.date())
        if cvm:
            lpa, lpa_fonte, lpa_sec = cvm["lpa_12m"], cvm["fonte"], cvm
    if lpa is not None and str(lpa_fonte).startswith("Yahoo") and r.preco_atual and abs(lpa) > 50 * r.preco_atual:
        lpa = None      # lucro por ação 50x maior que o preço é erro do Yahoo (AZUL3 após o grupamento: R$ 1,58 milhão por ação)
    if lpa_sec and lpa_sec.get("status") == "ok" and ticker and not ticker.upper().endswith(".SA"):
        lpa_sec = base_acoes.na_base_de_hoje(lpa_sec, lpa_sec.get("data"), base_acoes.desdobramentos_do_preco(hist))
        lpa, lpa_fonte = float(lpa_sec["lpa_12m"]), lpa_sec.get("fonte") or lpa_fonte
    lote = escala_preco.acoes_por_cotacao(ticker)       # RAIZ55: o preço é de 100 ações, o LPA é de 1
    pl = preco / lote / lpa if lpa and lpa > 0 else None       # sempre preço ÷ LPA, para as contas baterem
    acoes, acoes_fonte = acoes_oficiais(info, lpa_sec, ticker, dados_fixos)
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
    if lote > 1:            # médias de P/L e preços de referência misturariam o preço do lote com o LPA de 1 ação
        pl_medio = pl_hist = None
    divida, caixa, ebitda = info.get("totalDebt"), info.get("totalCash"), info.get("ebitda")
    dl_ebitda = (divida - (caixa or 0)) / ebitda if divida is not None and ebitda and ebitda > 0 else None
    return dict(
        pl=pl, pl_medio=pl_medio, metodo=metodo, lpa=lpa, lpa_fonte=lpa_fonte, lpa_sec=lpa_sec, preco_medio=preco_medio,
        media_desde=media_desde, media_meses=media_meses,
        lpa_agora=lpa_agora, lpa_antes=lpa_antes, base_lpa=base_lpa,
        div=div12, div_antes=div12_antes, dy=dy, dy_medio=dy_medio,
        div5=soma(5, 0) if cobre_5 else None, div_retorno=[soma(n, 0) for n in (1, 3, 5)],
        acoes=acoes, acoes_fonte=acoes_fonte,
        vpa=vpa, graham=None if lote > 1 else preco_justo_graham(lpa, vpa), bazin=bazin, div_medio5=div_medio5,
        pl_hist=pl_hist, anos_hist=anos_hist,
        justo_pl=pl_hist * lpa if pl_hist and lpa and lpa > 0 else None,
        dl_ebitda=dl_ebitda, balanco=balanco, receita=receita, receita_media=receita_media,
        receita_prev=receita_prev, analistas_rec=analistas_rec,
        lucros=d["lucro_tri"] if d["lucro_tri"] is not None else lpa_tri,
    )


# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# tela.dados (ou faz monkeypatch neles aqui) continua funcionando.
from tela.modos import (  # noqa: E402,F401
    _pontos_anuais,
    _media_n_anos,
    _estimativa,
    modo_lynch,
    card_futuro,
    peg_futuro_trimestre,
    trimestre_da_empresa,
    trimestre_oficial,
    _veredito_com_fonte,
    modo_simons,
    faixas_por_periodo,
    _backtest,
)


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
    if fator := _df.fator_do_contabil(fixos.get("ticker")):
        fixos = {**fixos, "lucro_por_papel_fator": fator, "papel": _df.PN_MAIS}
    base = {
        "status": "ok", "ticker": fixos.get("ticker") or "", "papel": fixos.get("papel"),
        "acoesTotal": _n(fixos.get("acoes_total"), 0), "tipoAcao": fixos.get("tipo_acao") or "",
        "unit": fixos.get("unit"), "descontinuado12m": _n(fixos.get("descontinuado_12m"), 2), "descontinuadoOQue": fixos.get("descontinuado_o_que"),
        "acoesEmitidas": _n(fixos.get("acoes_emitidas"), 0), "acoesPorUnit": fixos.get("acoes_por_unit"),
        "fatorAdr": _n(fixos.get("fator_adr"), 2), "moedaResultado": fixos.get("moeda_resultado") or "",
        "fonteOficial": fixos.get("fonte_oficial") or "", "dataUltimoBalanco": fixos.get("data_ultimo_balanco") or "",
        "lucro12m": _n(fixos.get("lucro_12m"), 2), "dividendo12m": _n(fixos.get("dividendo_12m"), 4),
        "dividendoMotivo": fixos.get("dividendo_motivo") or "",
        # tabelas ITR/DFP não trazem dividendo por ação (utils/fixos_cvm.py): o DY segue sobre o Pago, como sem registro
        "dividendoForaDaFonte": fixos.get("origem") == "cvm_tabelas",
        # Issue #35: patrimônio líquido (valor do balanço, nunca somado) - base de P/VP e ROE
        "patrimonioLiquido": _n(fixos.get("patrimonio_liquido"), 2),
        "patrimonioMotivo": fixos.get("patrimonio_motivo") or "",
        "avisoBalancoNovo": fixos.get("avisoBalancoNovo"),
        # fim do último trimestre somado no lucro (nunca `data_ultimo_balanco`: em registro antigo é a data da coleta)
        "lucroAte": ((fixos.get("trimestres") or [{}])[-1]).get("fim"),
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


# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# tela.dados (ou faz monkeypatch neles aqui) continua funcionando.
from tela.alerta_fundamentos import (  # noqa: E402,F401
    _tendencia_detalhe,
    _roe_trimestral,
    _roe_texto,
    _eh_banco_ou_tem_inadimplencia,
    _cor_escada,
    _inadimplencia_variacao,
    _inadimplencia_valor_atual,
    _inadimplencia_pontos_serie,
    _fundamentos_selo,
    _ORDEM_ALERTA,
    _FRASES_ALERTA,
    _UNIDADE_PONTOS_SELO,
    _TITULOS_CURTOS,
    _FRASE_INADIMPLENCIA,
    _fmt_pct_inad,
    _fmt_pct_frac,
    _card_generico_selo,
    _inadimplencia_motivo,
    _alerta_bancario,
)


def alerta_risco_naofinanceiro(ticker_curto: str, info: dict | None) -> dict | None:
    """Alerta de Risco - Modo Conservador, pra empresa NÃO-financeira (ver CLAUDE.md, seção sobre
    o Alerta de Risco não-bancário - 4 indicadores de balanço, só CVM estruturada). Banco usa o
    bloco de Inadimplência/PDD/etc. próprio (`utils.banco`/`d.alertaBancario`) - nunca os 2 ao
    mesmo tempo pro mesmo ticker, por isso o gate `eh_banco` aqui."""
    if eh_banco(info):
        return None
    indicadores = _indicadores_risco_cvm(ticker_curto)
    return _montar_alerta_risco(indicadores)


def _peg_tri_tela(ot, lpa_sec, pl, lpa_fonte) -> dict:
    """PEG futuro do trimestre já arredondado para a tela (ver tela.modos.peg_futuro_trimestre)."""
    r = peg_futuro_trimestre(ot, lpa_sec, pl, lpa_fonte)
    casas = {"peg": 4, "crescimento": 2, "lpaGuia": 4, "lpaGuiaMin": 4, "lpaGuiaMax": 4, "lpaAnoAntes": 4}
    return {k: (_n(v, casas[k]) if k in casas else v) for k, v in r.items()}


def fora_do_pregao(info: dict, preco_tela: float | None, data_tela) -> dict | None:
    """Pré-mercado, after market ou negociação da madrugada do Yahoo (só EUA; a B3 vem vazia), só informativo: nunca entra em
    conta nenhuma. Vale a cotação mais RECENTE das três. A variação é sobre o último pregão regular, então só aparece se esse
    pregão for o do preço da tela: after do mesmo dia; madrugada (20h às 4h de Nova York) e pré depois dele."""
    achados = []
    for tipo, rotulo, campo in (("pre", "Pré-mercado", "preMarket"), ("after", "After Market", "postMarket"),
                                ("madrugada", "After Market", "overnightMarket")):
        preco, variacao, hora = (info.get(campo + c) for c in ("Price", "ChangePercent", "Time"))
        if not preco or variacao is None or not hora or not preco_tela:
            continue
        try:
            quando = pd.Timestamp(hora, unit="s", tz="UTC").tz_convert(info.get("exchangeTimezoneName") or "America/New_York")
        except Exception:
            continue
        depois = quando.date() > data_tela
        vale = {"pre": depois, "after": quando.date() == data_tela,
                "madrugada": (depois and quando.hour < 4) or (quando.date() >= data_tela and quando.hour >= 20)}[tipo]
        if vale and abs((preco / preco_tela - 1) * 100 - variacao) <= 0.2:
            achados.append((quando, {"tipo": tipo, "rotulo": rotulo, "preco": _n(preco, 4), "variacao": _n(variacao, 2),
                                     "hora": f"{quando.tz_convert('America/Sao_Paulo'):%H:%M}"}))
    return max(achados, key=lambda a: a[0])[1] if achados else None


def montar(ticker: str, d: dict, r: Resultado, comparadores: dict, padrao: str, dados_fixos: dict | None = None,
          renda_fixa: dict | None = None) -> dict:
    """Pacote completo da tela para um ticker."""
    info, hist = d["info"], d["hist"]
    cod = info.get("currency") or ("BRL" if ticker.endswith(".SA") else "USD")
    moeda = SIMBOLO.get(cod, cod)
    nome_curto = ticker[:-3] if ticker.endswith(".SA") else ticker
    ticker = codigo_dos_dados(ticker)                       # INBR34: a tela mostra o código novo, os dados oficiais estão no antigo
    curto = ticker[:-3] if ticker.endswith(".SA") else ticker
    if not ticker.upper().endswith(".SA"):
        dados_fixos = base_acoes.fixos_na_base_de_hoje(dados_fixos, base_acoes.desdobramentos_do_preco(hist))
    f = fundamentos(d, r, ticker, dados_fixos)
    dados_fixos = _sem_acoes_reprovadas(ticker, dados_fixos, f["acoes"])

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
    # Faixa de preço do modo Conservador: valuation (âncora = preço médio dos últimos 1 ano), não
    # a faixa de preço histórica de 52 semanas. Sem 1 ano de histórico de preço: fica None, e a
    # tela usa a faixa de 52 semanas como alternativa visual (nunca inventa o teto).
    # menos de 1 ano de preços comparáveis (29/12/2026, pedido do usuário): média de poucos meses não é "preço médio de 1 ano"
    teto_v = teto_valuation_conservador(r.media_fechamentos if tem_historico(d["hist"], 1) else None, r.media_fech_3a, r.media_fech_5a)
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
    g = guidance_oficial(curto, acoes_padrao=f["acoes"])
    lynch = modo_lynch(d, f["pl"], regra, lpa_fonte=f["lpa_fonte"], guidance=g, moeda=cod)
    # quadrinhos do trimestre: só dado oficial gravado pelos robôs (SEC; na B3, tabelas da CVM), nunca o Yahoo
    empresa = _registro_da_empresa(curto) if ticker.upper().endswith(".SA") else None
    lynch.update({**(trimestre_da_empresa(empresa) if empresa else trimestre_oficial(f["lpa_sec"])), **trimestre_cvm.para_tela(curto)})
    pl_ = preco_lynch(r.preco_atual, r.mm200, moeda)
    lynch["preco"] = None if not pl_ else {**pl_, "dist": _n(pl_["dist"], 2), "mm200": _n(r.mm200, 4),
                                           **{k: _n(pl_[k], 4) for k in ("bemAbaixoAte", "oportunidadeAte", "caroAcima")}}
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

    after = fora_do_pregao(info, r.preco_atual, r.data_ultimo.date())

    series = series_do_grafico(hist, d.get("intraday") or {})
    um_ano = series["1a"]
    agora = pd.Timestamp.now(tz="America/Sao_Paulo")
    ot_tri = outlook_trimestral_eua(ticker)
    ot_tri = base_acoes.na_base_de_hoje(ot_tri, (ot_tri or {}).get("data"), base_acoes.desdobramentos_do_preco(hist))
    lynch["pegFuturoTri"] = _peg_tri_tela(ot_tri, f["lpa_sec"], f["pl"], f["lpa_fonte"])
    lynch["cardFuturo"] = com_proximo_resultado(card_futuro(ot_tri, f["lpa_sec"], r.preco_atual, f["pl"], f["lpa_fonte"]), ticker)
    return {
        "ticker": nome_curto, "nome": info.get("shortName") or info.get("longName") or nome_curto,
        "razao": info.get("longName") or info.get("shortName") or nome_curto,
        "bolsa": info.get("fullExchangeName") or info.get("exchange") or "",
        "moeda": moeda, "codMoeda": cod, "fonte": "Yahoo Finance",
        "data": f"{r.data_ultimo:%d/%m/%Y}", "atualizado": f"{agora:%d/%m/%Y} às {agora:%H:%M}",
        "acoesPorCotacao": escala_preco.acoes_por_cotacao(ticker),
        "preco": _n(r.preco_atual, 4), "varDia": _n(r.variacao_dia, 2), "after": after,
        "min52": _n(r.minimo_1a, 4), "max52": _n(r.maximo_1a, 4),
        "min30": _n(r.minimo_30d, 4), "max30": _n(r.maximo_30d, 4),
        "mm200": _n(r.mm200, 4), "tendencia": direcao, "forca": _n(r.ifr, 0),
        "dist200d7d": _n(r.dist_mm200_7d, 2), "forca7d": _n(r.ifr_7d, 0),
        "lpaAnos": [{"ano": a, "lpa": _n(v, 4)} for a, v in lpa_anos],
        "lpaAnualFonte": d.get("lpa_anual_fonte") or "",
        "lpaAnualSecMotivo": d.get("lpa_anual_sec_motivo") or "",
        "outlookTrimestral": ot_tri,
        "regra": {"status": regra["status"], "media": _n(regra["media"], 4), "mensagem": regra["mensagem"]},
        "lpaMedia5a": _n(lpa_media_5a, 4), "lpaMedia10a": _n(lpa_media_10a, 4),
        "conservadorFaixa": conservador_faixa,
        "lynch": lynch,
        "guidance": guia, "consensoAno": consenso_ano,
        "guidanceInicial": guidance_inicial,
        "simons": modo_simons(hist, r, faixa),
        "pl": _n(f["pl"], 4), "plMedio12": _n(f["pl_medio"], 4), "precoMedio12": _n(f["preco_medio"], 4), "mediaDesde": f["media_desde"], "mediaMeses": f["media_meses"], "plMetodo": f["metodo"],
        "lpa": _n(f["lpa"], 4), "lpaAgora": _n(f["lpa_agora"], 4), "lpa12Atras": _n(f["lpa_antes"], 4),
        "baseLpa": f["base_lpa"], "balanco": f["balanco"], "lpaFonte": f["lpa_fonte"], "lpaSec": f["lpa_sec"],
        "avisosLucro": (avisos := avisos_lucro(PAPEL_NOS_EUA[curto], empresa) if empresa else avisos_lucro(ticker, f["lpa_sec"])), "plLimpo": pl_limpo(avisos, f["lpa_sec"], f["lpa"], r.preco_atual),
        "atualizacao": atualizacao_contabil(f["lpa_sec"], ticker=ticker),
        "receita": _n(f["receita"], 0), "receitaMedia": _n(f["receita_media"], 0),
        "receitaPrev": _n(f["receita_prev"], 0), "analistasReceitaAno": f["analistas_rec"],
        "dividendosAno": dividendos_por_ano(hist), "ultimosDividendos": ultimos_dividendos(hist),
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
                    "preco": [_n(x, 2) for x in (r.retorno_preco_1a, r.retorno_preco_3a, r.retorno_preco_5a)],
                    "dividendos": [_n(x, 4) for x in f["div_retorno"]],
                    "dinheiro": [_n(retorno_em_dinheiro(p, r.preco_atual, v), 2) for p, v in zip(
                        (r.retorno_preco_1a, r.retorno_preco_3a, r.retorno_preco_5a), f["div_retorno"])]},
        "preco1AnoAtras": um_ano["c"][0] if um_ano else None,
        "data1AnoAtras": f"{pd.Timestamp(um_ano['t'][0], unit='ms'):%d/%m/%Y}" if um_ano else None,
        "financeira": str(info.get("industry") or "").startswith(("Banks", "Capital Markets", "Insurance")),      # no Estudo, só o lucro decide
        "semReceita": str(info.get("industry") or "").startswith(("Banks", "Capital Markets")),
        "sedeEua": info.get("country") == "United States",
        "dadosFixos": dados_fixos_tela(dados_fixos, r.preco_atual / escala_preco.acoes_por_cotacao(ticker), moeda_cotacao=cod),
        "balanco12m": _balanco_12m(curto, (dados_fixos or {}).get("lucro_12m"),
                                   (((dados_fixos or {}).get("trimestres") or [{}])[-1]).get("fim")) if ticker.endswith(".SA") else None,
        "comparadores": comparadores, "comparadorPadrao": padrao, "rendaFixa": renda_fixa or {},
        # Selo de Fundamentos (issue #47, item 11; ligado com dado real em 28/11/2026, ver
        # _fundamentos_selo): lucro e dividendo vêm dos 4 trimestres já salvos (contabil_br.json/
        # contabil_sec.json + dados_fixos.json) - sem ROE (sem série trimestral em nenhuma fonte),
        # o selo fica limitado a Níveis 1/2; sem 4 trimestres de lucro pro ticker, devolve None e o
        # selo não aparece (nunca inventa). Ver limitação de ROE/Nível 3 no CLAUDE.md.
        "seloFundamentos": _fundamentos_selo(None if (f["lpa_sec"] or {}).get("origem") else f["lpa_sec"], dados_fixos, ticker_curto=curto, info=info),
        "backtest": {"5a": bt5, "max": btmax},
        "decisao": {"codigo": estado.codigo, "rotulo": estado.rotulo, "texto": estado.texto, "zona": estado.zona,
                    "validado": estado.validado, "alerta": estado.alerta},
        "zOport": _n(faixa.oportunidade_ate, 4), "zCara": _n(faixa.cara_acima, 4),
        "faixas": faixas_por_periodo(hist, r.preco_atual, compra_validada_52=bool(bt5 and bt5["compraValidada"]),
                                     quebrou=quebrou, motivo=motivo, simbolo=moeda, tendencia=direcao),
        "series": series,
    }
