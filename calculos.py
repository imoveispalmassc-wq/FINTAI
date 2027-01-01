"""Cálculos do FINTAI, separados da interface para poderem ser testados."""
from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
import pandas as pd

from utils.percentile import percentil_na_faixa

# PETR4, VALE3, BOVA11, TAEE11, SANB11 ... => ação/FII/ETF da B3
_PADRAO_B3 = re.compile(r"^(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}[A-Z]?$")   # B3SA3: dígito dentro do próprio código


def normalizar_ticker(texto: str) -> str:
    """Coloca .SA em tickers da B3 digitados sem sufixo (PETR4 -> PETR4.SA)."""
    t = texto.strip().upper()
    if not t:
        return t
    if "." not in t and _PADRAO_B3.match(t):
        return f"{t}.SA"
    return t


def _sem_fuso(obj):
    obj = obj.copy()
    if getattr(obj.index, "tz", None) is not None:
        obj.index = obj.index.tz_localize(None)
    return obj.sort_index()


@dataclass
class Resultado:
    preco_atual: float
    variacao_dia: float | None
    data_ultimo: pd.Timestamp
    # 1 ano (extremos)
    minimo_1a: float
    maximo_1a: float
    fechamento_1a: float
    medio_1a: float
    # médias semanais de 52 semanas
    media_minimas: float
    media_maximas: float
    media_fechamentos: float
    # últimos 30 dias (extremos e médias diárias)
    minimo_30d: float
    maximo_30d: float
    fechamento_30d: float
    medio_30d: float
    media_min_30d: float
    media_max_30d: float
    media_fech_30d: float
    medio_media_30d: float
    ponto_medio: float   # ponto médio das médias de 52 semanas (linha da tabela)
    percentil: float     # posição do preço na faixa de 52 semanas, 0 a 100
    # tendência e força
    mm200: float | None
    inclinacao_mm200: float | None   # variação % da MM200 em ~3 meses
    ifr: float | None
    tendencia: str       # Alta / Baixa / Lateral / —
    # marcador de 7 pregões atrás, pra saber pra que lado a tendência/força está indo
    dist_mm200_7d: float | None   # (preço ÷ MM200 - 1) × 100 de 7 pregões atrás
    ifr_7d: float | None
    # ano corrente
    maxima_ano: float
    minima_ano: float
    # retornos em %
    retorno_1a: float | None
    retorno_3a: float | None
    retorno_5a: float | None
    # só preço, sem dividendos
    retorno_preco_1a: float | None
    retorno_preco_3a: float | None
    retorno_preco_5a: float | None
    # dividendos dos últimos 12 meses
    dividendo_12m: float
    dividend_yield: float
    fechamentos_1a: pd.Series
    semanal: pd.DataFrame
    # médias semanais de 3 e 5 anos (preço médio do período, usado na Faixa do Conservador)
    media_fech_3a: float | None
    media_fech_5a: float | None


def tem_historico(hist: pd.DataFrame, anos: int) -> bool:
    """O histórico cobre os últimos N anos? Tolerância de 30 dias: "quase completou" vale, código ou preço que mudou há pouco não."""
    return bool(hist.index[0] <= hist.index[-1] - pd.DateOffset(years=anos) + pd.Timedelta(days=30))


def _media_fechamento_semanal(hist: pd.DataFrame, fim: pd.Timestamp, anos: int) -> float | None:
    """Preço médio do período (fechamento semanal, mesmo jeito de media_fechamentos de 1 ano),
    usado como âncora da Faixa do Conservador. None sem histórico suficiente (tolerância de 30
    dias - evita confundir 'quase completou N anos' com 'ticker sem esse histórico')."""
    inicio_alvo = fim - pd.DateOffset(years=anos)
    if hist.index[0] > inicio_alvo + pd.Timedelta(days=30):
        return None
    janela = hist[hist.index > inicio_alvo]
    # Agrupamento/desdobramento e colapso: o Yahoo já entrega OHLC ajustado por
    # split/reverse split, então evento societário normal NÃO aparece como salto.
    # Se mesmo assim houver salto de um pregão para outro de 2x ou mais (ou queda
    # de metade ou mais), a janela mistura regimes incompatíveis: evento não
    # ajustado pela fonte ou ruptura como a da AMER3. Média longa atravessando
    # isso não é âncora confiável para faixa inferior - melhor sem referência
    # de 3/5 anos do que referência no lugar errado (bug AMER3, 13/12/2026).
    razoes = janela["Close"].pct_change().add(1)
    if bool(((razoes <= 0.5) | (razoes >= 2.0)).any()):
        return None
    semanal = janela["Close"].resample("W-FRI").last().dropna()
    return float(semanal.mean()) if len(semanal) else None


def _retorno(serie: pd.Series, anos: int) -> float | None:
    """Retorno total em % entre o pregão mais próximo de N anos atrás e hoje."""
    fim = serie.index[-1]
    inicio_alvo = fim - pd.DateOffset(years=anos)
    # exige histórico que cubra o período (tolerância de 10 dias)
    if serie.index[0] > inicio_alvo + pd.Timedelta(days=10):
        return None
    base = serie[serie.index <= inicio_alvo]
    valor_base = base.iloc[-1] if len(base) else serie.iloc[0]
    if not valor_base:
        return None
    return (serie.iloc[-1] / valor_base - 1) * 100


def retorno_em_dinheiro(retorno_preco: float | None, preco: float, dividendos: float) -> float | None:
    """Retorno em % de quem guardou os dividendos em dinheiro, sem reinvestir: (preço final + dividendos) ÷ preço inicial."""
    if retorno_preco is None or not preco or retorno_preco <= -100:
        return None
    inicial = preco / (1 + retorno_preco / 100)
    return retorno_preco + dividendos / inicial * 100


TOLERANCIA_BASE_LPA = 0.10   # diferença máxima entre a série trimestral e o LPA de 12 meses


def _pl_diario(fechamentos: pd.Series, lpa_trimestral: pd.Series | None,
               lpa_atual: float | None, desdobramentos: pd.Series | None) -> pd.Series | None:
    """P/L de cada pregão: preço ÷ LPA acumulado dos 4 trimestres já divulgados na data."""
    if lpa_trimestral is None or len(lpa_trimestral.dropna()) < 4:
        return None
    e = _sem_fuso(lpa_trimestral.dropna().astype(float))
    e.index = e.index.normalize()
    e = e[~e.index.duplicated(keep="last")]
    ttm = e.rolling(4).sum().dropna()
    ttm = ttm[ttm.index <= fechamentos.index[-1]]
    if ttm.empty:
        return None
    # o último LPA calculado tem de bater com o informado (moeda, ADR, desdobramento)
    # O LPA trimestral do Yahoo (earnings dates) pode vir em outra base que o LPA de 12 meses
    # (ex.: lucro AJUSTADO do banco contra lucro CONTÁBIL). Se o último valor da série não bate com o
    # LPA atual em até 10%, as bases são diferentes e comparar os dois P/L seria comparar coisas diferentes.
    if lpa_atual and lpa_atual > 0 and not (1 - TOLERANCIA_BASE_LPA) <= ttm.iloc[-1] / lpa_atual <= (1 + TOLERANCIA_BASE_LPA):
        return None
    diario = ttm.reindex(fechamentos.index, method="ffill")
    pl = (fechamentos / diario)[diario > 0].dropna()
    pl = pl[pl <= 150]  # lucro quase zero distorce a média
    if pl.empty:
        return None
    # desdobramento no período deixa lucros antigos em outra base: não confiar
    if desdobramentos is not None and len(desdobramentos):
        d = _sem_fuso(desdobramentos)
        if (d[d.index > pl.index[0]] != 0).any():
            return None
    return pl


def pl_medio_12m(fechamentos_1a: pd.Series, lpa_trimestral: pd.Series | None,
                 lpa_atual: float | None, desdobramentos: pd.Series | None = None
                 ) -> tuple[float | None, str | None]:
    """P/L médio dos últimos 12 meses.

    "trimestral": média do P/L de cada pregão, com o LPA divulgado até a data.
    "simplificado" (sem histórico de lucros): preço médio do ano ÷ LPA atual.
    """
    if fechamentos_1a is None or fechamentos_1a.empty:
        return None, None
    try:
        pl = _pl_diario(fechamentos_1a, lpa_trimestral, lpa_atual, desdobramentos)
        if pl is not None and len(pl) >= 0.6 * len(fechamentos_1a):
            return float(pl.mean()), "trimestral"
    except Exception:
        pass
    if lpa_atual and lpa_atual > 0:
        return float(fechamentos_1a.mean() / lpa_atual), "simplificado"
    return None, None


def lpa_contabil_ttm(lucro_tri: pd.Series | None, lpa_anual: pd.Series | None, acoes: float | None,
                     lpa_atual: float | None, datas_resultado=None) -> pd.Series | None:
    """LPA contábil de 12 meses em vigor a partir de cada balanço: série (data de divulgação -> LPA).

    Monta o lucro por ação de cada trimestre com o lucro líquido trimestral do Yahoo ÷ ações.
    Trimestre que falta sai do balanço anual (ano − os outros 3) ou, o mais recente, do LPA de 12
    meses (LPA atual − os 3 anteriores). Só devolve a série se o último valor bater com o LPA atual."""
    if lucro_tri is None or not acoes or acoes <= 0 or not lpa_atual or lpa_atual <= 0:
        return None
    q = _sem_fuso(lucro_tri.dropna().astype(float)) / acoes
    if q.empty:
        return None
    q.index = q.index.to_period("Q")
    q = q[~q.index.duplicated(keep="last")].to_dict()
    if lpa_anual is not None:
        for fim, valor in _sem_fuso(lpa_anual.dropna().astype(float)).items():
            tri = [pd.Timestamp(fim).to_period("Q") - k for k in range(4)]
            faltam = [t for t in tri if t not in q]
            if len(faltam) == 1:
                q[faltam[0]] = float(valor) - sum(q[t] for t in tri if t in q)
    datas = sorted(_sem_fuso(pd.Series(1, index=pd.DatetimeIndex(datas_resultado))).index) if datas_resultado is not None and len(datas_resultado) else []
    # balanço mais novo já divulgado e ainda fora do demonstrativo trimestral
    if datas:
        ult = max(q)
        novo = ult + 1
        if novo.end_time < datas[-1] <= novo.end_time + pd.Timedelta(days=120) and all(novo - k in q for k in (1, 2, 3)):
            q[novo] = lpa_atual - sum(q[novo - k] for k in (1, 2, 3))

    def divulgado(per):
        fim = per.end_time.normalize()
        prox = [t for t in datas if fim < t <= fim + pd.Timedelta(days=120)]
        return prox[0].normalize() if prox else fim + pd.Timedelta(days=45)

    pontos = {}
    for per in sorted(q):
        if all(per - k in q for k in range(4)):
            pontos[divulgado(per)] = sum(q[per - k] for k in range(4))
    if not pontos:
        return None
    serie = pd.Series(pontos).sort_index()
    if not (1 - TOLERANCIA_BASE_LPA) <= serie.iloc[-1] / lpa_atual <= (1 + TOLERANCIA_BASE_LPA):
        return None
    return serie


def pl_medio_contabil(fechamentos_1a: pd.Series, ttm: pd.Series | None, minimo: float = 0.5) -> dict | None:
    """P/L médio do último ano com o LPA contábil em vigor em cada pregão.

    Só usa os dias cobertos por algum balanço; exige `minimo` do ano coberto."""
    if ttm is None or fechamentos_1a is None or fechamentos_1a.empty:
        return None
    f = _sem_fuso(fechamentos_1a.dropna())
    lpa = ttm.reindex(ttm.index.union(f.index)).ffill().reindex(f.index)
    ok = lpa.notna() & (lpa > 0)
    if ok.sum() < minimo * len(f):
        return None
    pl = (f[ok] / lpa[ok])
    pl = pl[pl <= 150]
    if pl.empty:
        return None
    precos = f[pl.index]
    return {"pl": float(pl.mean()), "preco_medio": float(precos.mean()), "desde": pl.index[0],
            "meses": len(pl) / len(f) * 12}


def media_no_periodo(fechamentos_1a: pd.Series, ttm: pd.Series | None, minimo: float = 0.5) -> float | None:
    """Média de uma série de 12 meses (ex.: receita) em vigor nos pregões do último ano, só nos dias cobertos."""
    if ttm is None or fechamentos_1a is None or fechamentos_1a.empty:
        return None
    dias = _sem_fuso(fechamentos_1a.dropna()).index
    v = ttm.reindex(ttm.index.union(dias)).ffill().reindex(dias).dropna()
    if len(v) < minimo * len(dias):
        return None
    return float(v.mean())


def pl_medio_longo(fechamentos: pd.Series, lpa_trimestral: pd.Series | None,
                   lpa_atual: float | None, desdobramentos: pd.Series | None = None,
                   anos: int = 5) -> tuple[float | None, float | None]:
    """P/L médio de até `anos` anos. Devolve (média, anos cobertos); exige 2 anos de dados."""
    try:
        f = _sem_fuso(fechamentos).dropna()
        f = f[f.index > f.index[-1] - pd.DateOffset(years=anos)]
        pl = _pl_diario(f, lpa_trimestral, lpa_atual, desdobramentos)
        if pl is not None and len(pl) >= 504:
            return float(pl.mean()), len(pl) / 252
    except Exception:
        pass
    return None, None


# ------------------------------------------------------------ tendência
def indicadores(hist: pd.DataFrame) -> pd.DataFrame:
    """MM200, inclinação da MM200 em 63 pregões (~3 meses) e IFR de 14 dias (Wilder)."""
    c = hist["Close"]
    mm200 = c.rolling(200).mean()
    delta = c.diff()
    ganho = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    perda = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False, min_periods=14).mean()
    ifr = 100 - 100 / (1 + ganho / perda.replace(0, np.nan))
    ifr = ifr.where(perda != 0, 100.0).where(ganho.notna())
    return pd.DataFrame({"mm200": mm200, "incl": (mm200 / mm200.shift(63) - 1) * 100, "ifr": ifr})


def tendencia(preco: float, mm200: float | None, inclinacao: float | None) -> str:
    """Alta = MM200 subindo (>1% em 3 meses) e preço acima dela;
    Baixa = MM200 caindo (<-1%) e preço abaixo dela; senão Lateral."""
    if mm200 is None or inclinacao is None or pd.isna(mm200) or pd.isna(inclinacao):
        return "—"
    if inclinacao > 1 and preco > mm200:
        return "Alta"
    if inclinacao < -1 and preco < mm200:
        return "Baixa"
    return "Lateral"


# ------------------------------------------------------------ fundamentos
def dy_atual_e_medio(hist: pd.DataFrame) -> tuple[float | None, float | None]:
    """Dividend yield de hoje e a média do DY diário dos últimos 12 meses.

    DY de cada dia = proventos pagos nos 365 dias anteriores ÷ preço do dia."""
    if "Dividends" not in hist:
        return None, None
    h = _sem_fuso(hist)
    pagos = h["Dividends"].fillna(0).rolling("365D").sum()
    dy = (pagos / h["Close"] * 100).dropna()
    if dy.empty:
        return None, None
    ano = dy[dy.index > dy.index[-1] - pd.DateOffset(years=1)]
    # sem um ano inteiro de proventos antes da janela, a média ficaria subestimada
    if h.index[0] > ano.index[0] - pd.Timedelta(days=360):
        return float(dy.iloc[-1]), None
    return float(dy.iloc[-1]), float(ano.mean())


def crescimento_lpa(lpa_trimestral: pd.Series | None, lpa_anual: pd.Series | None
                    ) -> tuple[float | None, float | None, str]:
    """LPA atual e o de 12 meses antes. Devolve (atual, anterior, base usada).

    Preferência: soma dos 4 últimos trimestres contra os 4 anteriores.
    Sem 8 trimestres, usa os dois últimos anos fiscais."""
    if lpa_trimestral is not None:
        e = _sem_fuso(lpa_trimestral.dropna().astype(float))
        e = e[~e.index.duplicated(keep="last")]
        if len(e) >= 8:
            return float(e.iloc[-4:].sum()), float(e.iloc[-8:-4].sum()), "últimos 4 trimestres"
    if lpa_anual is not None:
        a = _sem_fuso(lpa_anual.dropna().astype(float))
        if len(a) >= 2:
            return float(a.iloc[-1]), float(a.iloc[-2]), "último ano fiscal"
    return None, None, ""


# ------------------------------------------------------------ preço justo
def dividendos_por_ano(hist: pd.DataFrame, anos: int = 5) -> list[dict]:
    """Dividendos por ação somados em cada ano do calendário (data ex), os últimos `anos`; o ano em curso vem marcado. Ano em que o
    histórico começa no meio não entra: a soma sairia menor que a real. Sem nenhum pagamento, ou com um ano só: lista vazia."""
    if hist is None or not len(hist) or "Dividends" not in hist:
        return []
    inicio, fim = hist.index[0], hist.index[-1]
    primeiro = inicio.year if (inicio.month, inicio.day) <= (1, 10) else inicio.year + 1
    soma = hist["Dividends"].fillna(0).groupby(hist.index.year).sum()
    pontos = [{"ano": int(a), "valor": round(float(soma.get(a, 0)), 4), "emCurso": a == fim.year}
              for a in range(max(primeiro, fim.year - anos + 1), fim.year + 1)]
    return pontos if len(pontos) > 1 and any(p["valor"] > 0 for p in pontos) else []


def ultimos_dividendos(hist: pd.DataFrame, quantos: int = 4) -> list[dict]:
    """Os últimos pagamentos anunciados, do mais novo para o mais velho: {"dia", "valor"}. `dia` é o último pregão com direito: o anterior à
    data ex do Yahoo. Buraco no histórico antes da data ex: o dia não é certo, e a lista para ali."""
    if hist is None or not len(hist) or "Dividends" not in hist:
        return []
    valores, saida = hist["Dividends"].fillna(0), []
    for i in reversed(range(1, len(hist))):
        if valores.iloc[i] <= 0:
            continue
        if len(saida) == quantos or (hist.index[i] - hist.index[i - 1]).days > 7:
            break
        saida.append({"dia": hist.index[i - 1].strftime("%d/%m/%Y"), "valor": round(float(valores.iloc[i]), 4)})
    return saida


def preco_teto_bazin(dividendos: pd.Series | None, inicio_hist: pd.Timestamp,
                     fim: pd.Timestamp, taxa: float = 0.06, anos: int = 5
                     ) -> tuple[float | None, float | None]:
    """Bazin: dividendo médio anual (até 5 anos) ÷ 6%. Devolve (preço-teto, dividendo médio)."""
    if dividendos is None or not len(dividendos):
        return None, None
    d = _sem_fuso(dividendos)
    somas = []
    for k in range(anos):
        a, b = fim - pd.DateOffset(years=k + 1), fim - pd.DateOffset(years=k)
        if a < inicio_hist - pd.Timedelta(days=10):
            break
        somas.append(float(d[(d.index > a) & (d.index <= b)].sum()))
    if not somas or sum(somas) <= 0:
        return None, None
    media = sum(somas) / len(somas)
    return media / taxa, media


def graham_duas_versoes(lpa_ttm: float | None, lpa_media_3a: float | None,
                        vpa: float | None) -> dict:
    """Graham com o lucro dos últimos 12 meses e com o lucro médio de 3 anos.

    Graham_atual = √(22,5 × LPA_TTM × VPA)        (não existe se LPA_TTM <= 0)
    Graham_media = √(22,5 × LPA_medio_3a × VPA)   (não existe sem média; regra de prejuízo)
    Graham_usado = o MENOR dos dois; se só um existir, esse.
    Aviso quando LPA_TTM < 60% da média de 3 anos: o valor pode estar otimista.
    """
    atual = preco_justo_graham(lpa_ttm, vpa)
    media = preco_justo_graham(lpa_media_3a, vpa)
    if atual is not None and media is not None:
        usado, base = (atual, "atual") if atual <= media else (media, "media")
    elif atual is not None:
        usado, base = atual, "atual"
    elif media is not None:
        usado, base = media, "media"
    else:
        usado, base = None, None
    aviso = (lpa_ttm is not None and lpa_media_3a is not None and lpa_media_3a > 0
             and lpa_ttm < lpa_media_3a * 0.60)
    return {"atual": atual, "media": media, "usado": usado, "base": base, "aviso": bool(aviso)}


def preco_justo_graham(lpa: float | None, vpa: float | None) -> float | None:
    """Graham: raiz de (22,5 × LPA × VPA). Só vale com lucro e patrimônio positivos."""
    if lpa and vpa and lpa > 0 and vpa > 0:
        return float((22.5 * lpa * vpa) ** 0.5)
    return None


def teto_valuation_conservador(media_1a: float | None, media_3a: float | None,
                               media_5a: float | None) -> dict:
    """Preço teto da Faixa de preço do modo Conservador: ÂNCORA = preço médio dos últimos 1 ano
    (fechamento semanal) — substitui o Número de Graham (LPA médio × VPA), que ficava "Sem dado"
    sempre que faltava LPA/VPA confiável (ex. ano de supercycle distorcendo a mediana de anos).
    Preço histórico quase nunca falta (diferente de LPA/VPA), então a Faixa deixa de cair pra
    "sem teto" na maioria dos casos.

    Margem de segurança de 30% sobre a âncora de 1 ano, igual à margem já usada em todo o app
    (ver decidir_estado_conservador): Oportunidade até 0,70 × âncora; Neutra até a âncora; Cara
    acima. As médias de 3 anos (margem de 40%: limite = 0,60 × média) e 5 anos (margem de 50%:
    limite = 0,50 × média) NÃO travam a decisão - são só referência extra mostrada na tela.

    Sem 1 ano de histórico de preço (ticker recém-listado): sem teto, o chamador usa a faixa de
    52 semanas como alternativa, como antes."""
    if not media_1a or media_1a <= 0:
        return {"teto": None, "ancora1a": None, "limite3a": None, "limite5a": None}
    oportunidade_ate = media_1a * 0.70
    limite3a = media_3a * 0.60 if media_3a and media_3a > 0 else None
    limite5a = media_5a * 0.50 if media_5a and media_5a > 0 else None
    # Faixa inferior 2/3 só existe se ficar ABAIXO da faixa inferior 1. Em ativo que
    # desabou ou fez agrupamento (ex. AMER3, 13/12/2026: média de 5 anos contaminada
    # por preço pré-agrupamento), a média longa pode gerar limite acima da zona neutra
    # e até acima do preço - desenhar isso como "faixa inferior" inverte o sentido da
    # tela. Nesse caso a referência longa é descartada, nunca mostrada no lugar errado.
    if limite3a is not None and limite3a >= oportunidade_ate:
        limite3a = None
    if limite5a is not None and limite5a >= oportunidade_ate:
        limite5a = None
    if limite3a is not None and limite5a is not None and limite5a >= limite3a:
        limite5a = None
    return {"teto": media_1a, "ancora1a": media_1a, "limite3a": limite3a, "limite5a": limite5a}




def cotacao_do_grafico(meta: dict | None) -> dict:
    """Preço oficial e cadastro que vêm junto do gráfico do Yahoo (`history_metadata`), nos nomes da ficha."""
    meta = meta or {}
    saida = {k: meta[k] for k in ("regularMarketPrice", "exchangeTimezoneName", "currency", "shortName", "longName",
                                  "fullExchangeName") if meta.get(k)}
    if meta.get("exchangeName"):                # código da bolsa (NMS, NYQ...): na ficha chama `exchange`
        saida["exchange"] = meta["exchangeName"]
    hora = meta.get("regularMarketTime")
    if hora is not None:
        saida["regularMarketTime"] = int(hora.timestamp()) if hasattr(hora, "timestamp") else int(hora)
    return saida


def fora_do_pregao_do_grafico(barras: pd.DataFrame | None, meta: dict | None) -> dict:
    """Última barra de 5 min do gráfico com pré e after, nos nomes da consulta de cotação (a hora é a do início da barra).
    Dentro do pregão regular: {}. Não usa `lastTrade` dos metadados: o Yahoo nem sempre manda."""
    regular = (meta or {}).get("regularMarketPrice")
    fechos = barras["Close"].dropna() if barras is not None and "Close" in barras else pd.Series(dtype=float)
    if fechos.empty or not regular:
        return {}
    preco, hora = float(fechos.iloc[-1]), fechos.index[-1]
    minutos = hora.hour * 60 + hora.minute
    campo = "preMarket" if minutos < 9 * 60 + 30 else "postMarket" if minutos >= 16 * 60 else None
    if not campo:
        return {}
    return {f"{campo}Price": preco, f"{campo}ChangePercent": (preco / regular - 1) * 100,
            f"{campo}Time": int(hora.timestamp()), "exchangeTimezoneName": meta.get("exchangeTimezoneName") or "America/New_York"}


def _barra_que_faltou(hist: pd.DataFrame, info: dict, intraday: pd.DataFrame | None) -> pd.DataFrame:
    """B3 à noite: o Yahoo manda o último dia zerado (PETR4) ou nem manda (VALE3, ITUB4), mas a cotação e o gráfico de
    5 min já são dele (caso real, 22/12/2026: PETR4 41,57 na tela em vez de 40,80). Monta a barra com o preço regular
    + abertura, mínima, máxima e volume dos 5 min, só se os dois forem do mesmo dia e baterem em até 2%. O último
    preço dos 5 min não serve de fechamento: não traz o leilão final (40,64 x 40,80)."""
    if intraday is None or not {"High", "Low", "Close"} <= set(intraday.columns) or hist.index.tz is None:
        return hist
    try:
        preco = float(info["regularMarketPrice"])
        dia = pd.Timestamp(info["regularMarketTime"], unit="s", tz="UTC").tz_convert(hist.index.tz).date()
    except (KeyError, TypeError, ValueError):
        return hist
    ultima, fim = hist.iloc[-1], hist.index[-1].date()
    if dia < fim or (dia == fim and not (ultima["High"] == 0 and ultima["Low"] == 0)):
        return hist
    barras = intraday[(intraday["High"] > 0) & (intraday["Low"] > 0)]
    if barras.empty or {i.date() for i in barras.index.tz_convert(hist.index.tz)} != {dia}:
        return hist
    alta, baixa = float(barras["High"].max()), float(barras["Low"].min())
    if not baixa * 0.98 <= preco <= alta * 1.02:
        return hist
    if dia > fim:         # faltando mais de um pregão, a variação do dia sairia contra o dia errado
        anterior = pd.to_numeric(info.get("regularMarketPreviousClose"), errors="coerce")
        if fim != (pd.Timestamp(dia) - pd.offsets.BDay(1)).date() and not (
                pd.notna(ultima["Close"]) and abs(anterior / ultima["Close"] - 1) <= 0.001):
            return hist
    # o leilão final pode sair da faixa dos 5 min: a mínima e a máxima incluem o fechamento
    novos = {"Open": float(barras["Open"].iloc[0]) if "Open" in barras else preco, "High": max(alta, preco),
             "Low": min(baixa, preco), "Close": preco, "Adj Close": preco,
             "Volume": float(barras["Volume"].sum()) if "Volume" in barras else 0.0}
    if dia == fim:                                          # dividendo e desdobramento do dia ficam como vieram
        hist = hist.copy()
        for coluna in novos.keys() & set(hist.columns):
            hist[coluna] = hist[coluna].astype(float)
            hist.iloc[-1, hist.columns.get_loc(coluna)] = novos[coluna]
        return hist
    nova = pd.DataFrame([[novos.get(k, 0.0) for k in hist.columns]], columns=hist.columns,
                        index=pd.DatetimeIndex([pd.Timestamp(dia)]).tz_localize(hist.index.tz))
    return pd.concat([hist, nova])


SALTO_IMPOSSIVEL = 10.0      # vezes, de um fechamento para o seguinte


def cortar_outra_escala(hist: pd.DataFrame) -> pd.DataFrame:
    """Histórico só a partir do último salto impossível. Quando o Yahoo não registra um grupamento ou desdobramento, os preços antigos ficam
    em outra escala (AZUL3: R$ 32 milhões por ação num dia, R$ 30,54 no seguinte) e estragam média, mínima, máxima e retorno. Aqui não se
    adivinha o fator: o trecho antigo sai, e a conta que precisar dele fica sem dado."""
    if hist is None or "Close" not in hist:
        return hist
    c = hist["Close"][hist["Close"] > 0]
    vezes = c / c.shift()
    saltos = vezes.index[(vezes >= SALTO_IMPOSSIVEL) | (vezes <= 1 / SALTO_IMPOSSIVEL)]
    return hist[hist.index >= saltos[-1]] if len(saltos) else hist


def completar_ultimo_pregao(hist: pd.DataFrame, info: dict | None, intraday: pd.DataFrame | None = None) -> pd.DataFrame:
    """Depois do fechamento o Yahoo manda a barra do dia com Close vazio (Open/High/Low/Volume vêm certos):
    sem isto a barra era descartada e a tela mostrava o preço do pregão ANTERIOR (caso real MU, 22/12/2026:
    800,00 em vez de 773,92). Preenche só o Close que falta na última barra, com o preço regular do próprio
    Yahoo (`regularMarketPrice`) ou, sem ele, o último preço do gráfico de 5 min - os dois exigem o MESMO dia da
    barra e preço dentro da mínima/máxima dela. Sem confirmação, devolve `hist` igual (nada é estimado)."""
    if hist is None or hist.empty or not {"High", "Low", "Close"} <= set(hist.columns):
        return hist
    hist = _barra_que_faltou(hist, info or {}, intraday)
    ultima = hist.iloc[-1]
    if pd.notna(ultima["Close"]) or pd.isna(ultima["High"]) or pd.isna(ultima["Low"]):
        return hist
    info, dia = info or {}, hist.index[-1].date()
    fuso = hist.index.tz or info.get("exchangeTimezoneName")

    def _serve(preco, data) -> bool:
        # 0,1% de folga: o Yahoo arredonda preço e mínima/máxima com casas diferentes
        return data == dia and ultima["Low"] * 0.999 <= preco <= ultima["High"] * 1.001

    preco = None
    try:
        p = float(info["regularMarketPrice"])
        if _serve(p, pd.Timestamp(info["regularMarketTime"], unit="s", tz="UTC").tz_convert(fuso).date()):
            preco = p
    except (KeyError, TypeError, ValueError):
        pass
    if preco is None and intraday is not None and "Close" in intraday:
        c = intraday["Close"].dropna()
        if len(c) and _serve(float(c.iloc[-1]), c.index[-1].date()):
            preco = float(c.iloc[-1])
    if preco is None:
        return hist
    hist = hist.copy()
    for coluna in ("Close", "Adj Close"):       # na última barra o ajustado é o próprio fechamento
        if coluna in hist:
            hist.iloc[-1, hist.columns.get_loc(coluna)] = preco
    return hist


def calcular(hist: pd.DataFrame, dividendos: pd.Series | None) -> Resultado:
    """hist: histórico diário (colunas High, Low, Close e, se houver, Adj Close)."""
    hist = _sem_fuso(hist).dropna(subset=["High", "Low", "Close"])
    if hist.empty:
        raise ValueError("Sem histórico de preços para este ticker.")

    fim = hist.index[-1]
    preco = float(hist["Close"].iloc[-1])
    variacao = None
    if len(hist) > 1 and hist["Close"].iloc[-2]:
        variacao = (preco / float(hist["Close"].iloc[-2]) - 1) * 100

    # ---- janela de 1 ano
    um_ano = hist[hist.index > fim - pd.DateOffset(years=1)]
    minimo_1a = float(um_ano["Low"].min())
    maximo_1a = float(um_ano["High"].max())

    # ---- 52 semanas: mínima, máxima e fechamento de cada semana
    semanal = (
        um_ano.resample("W-FRI")
        .agg({"Low": "min", "High": "max", "Close": "last"})
        .dropna()
        .tail(52)
    )
    media_min = float(semanal["Low"].mean())
    media_max = float(semanal["High"].mean())
    media_fech = float(semanal["Close"].mean())

    # ---- últimos 30 dias corridos
    d30 = hist[hist.index > fim - pd.Timedelta(days=30)]
    minimo_30d = float(d30["Low"].min())
    maximo_30d = float(d30["High"].max())
    media_min_30d = float(d30["Low"].mean())
    media_max_30d = float(d30["High"].mean())
    media_fech_30d = float(d30["Close"].mean())

    ponto_medio = (media_min + media_max) / 2

    ind_full = indicadores(hist)
    ind = ind_full.iloc[-1]

    def _ou_none(v):
        return None if pd.isna(v) else float(v)

    # marcador de 7 pregões atrás (direção da Força da tendência/Força no gráfico): mesma distância
    # preço÷MM200 e o mesmo IFR, só que de 7 pregões antes do último - precisa do preço e da MM200
    # daquele pregão, não só do IFR (a distância não é guardada em "ind", é calculada na hora)
    ifr_7d = dist_mm200_7d = None
    if len(ind_full) > 7:
        linha7 = ind_full.iloc[-8]
        ifr_7d = _ou_none(linha7["ifr"])
        mm200_7 = linha7["mm200"]
        if pd.notna(mm200_7) and mm200_7:
            dist_mm200_7d = (float(hist["Close"].iloc[-8]) / float(mm200_7) - 1) * 100

    # ---- ano corrente
    do_ano = hist[hist.index >= pd.Timestamp(year=fim.year, month=1, day=1)]

    # ---- retornos (com dividendos reinvestidos quando houver Adj Close)
    serie_ret = hist["Adj Close"] if "Adj Close" in hist else hist["Close"]
    serie_ret = serie_ret.dropna()

    # ---- dividendos 12 meses
    div_12m = 0.0
    if dividendos is not None and len(dividendos):
        d = _sem_fuso(dividendos)
        div_12m = float(d[d.index > fim - pd.DateOffset(years=1)].sum())
    dy = div_12m / preco * 100 if preco else 0.0

    return Resultado(
        preco_atual=preco,
        variacao_dia=variacao,
        data_ultimo=fim,
        minimo_1a=minimo_1a,
        maximo_1a=maximo_1a,
        fechamento_1a=preco,
        medio_1a=(minimo_1a + maximo_1a) / 2,
        media_minimas=media_min,
        media_maximas=media_max,
        media_fechamentos=media_fech,
        minimo_30d=minimo_30d,
        maximo_30d=maximo_30d,
        fechamento_30d=preco,
        medio_30d=(minimo_30d + maximo_30d) / 2,
        media_min_30d=media_min_30d,
        media_max_30d=media_max_30d,
        media_fech_30d=media_fech_30d,
        medio_media_30d=(media_min_30d + media_max_30d) / 2,
        ponto_medio=ponto_medio,
        percentil=percentil_na_faixa(preco, minimo_1a, maximo_1a),
        mm200=_ou_none(ind["mm200"]),
        inclinacao_mm200=_ou_none(ind["incl"]),
        ifr=_ou_none(ind["ifr"]),
        tendencia=tendencia(preco, _ou_none(ind["mm200"]), _ou_none(ind["incl"])),
        dist_mm200_7d=dist_mm200_7d,
        ifr_7d=ifr_7d,
        maxima_ano=float(do_ano["High"].max()),
        minima_ano=float(do_ano["Low"].min()),
        retorno_1a=_retorno(serie_ret, 1),
        retorno_3a=_retorno(serie_ret, 3),
        retorno_5a=_retorno(serie_ret, 5),
        retorno_preco_1a=_retorno(hist["Close"], 1),
        retorno_preco_3a=_retorno(hist["Close"], 3),
        retorno_preco_5a=_retorno(hist["Close"], 5),
        dividendo_12m=div_12m,
        dividend_yield=dy,
        fechamentos_1a=um_ano["Close"],
        semanal=semanal,
        media_fech_3a=_media_fechamento_semanal(hist, fim, 3),
        media_fech_5a=_media_fechamento_semanal(hist, fim, 5),
    )
retorno_periodo = _retorno

