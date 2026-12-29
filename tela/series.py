"""Séries do gráfico de preço e helpers numéricos da tela (NaN/inf -> None, sem fuso, último balanço).

Extraído de tela/dados.py sem mudar comportamento. tela.dados reexporta todos os nomes
(fachada de compatibilidade).
"""
from __future__ import annotations

import math

import pandas as pd

from calculos import tem_historico
from utils import lista_asia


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


def _com_fechamento(df, dia, preco):
    """Último ponto do intraday = preço oficial do MESMO dia: o último de 5 min não tem o leilão de fechamento."""
    if df is None or df.empty or preco is None or df.index[-1].date() != dia:
        return df
    df = df.copy()
    df.iloc[-1, df.columns.get_loc("Close")] = preco
    for col, junta in (("High", max), ("Low", min)):
        if col in df:
            df.iloc[-1, df.columns.get_loc(col)] = junta(df[col].iloc[-1], preco)
    return df


def series_do_grafico(hist: pd.DataFrame, intraday: dict) -> dict:
    h = _sem_fuso(hist).dropna(subset=["Close"])
    fim = h.index[-1]
    regra = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
    anterior = h["Close"].iloc[-2] if len(h) > 1 else None

    # a variação do período tem que terminar no preço do card
    intraday = {k: _com_fechamento(v.dropna(subset=["Close"]) if v is not None and len(v) else v, fim.date(), h["Close"].iloc[-1])
                for k, v in intraday.items()}

    def desde(anos):
        """Do último pregão até `anos` atrás, incluindo o fechamento-base (o mesmo que o
        cálculo de retorno usa), para gráfico e retorno darem o mesmo número."""
        antes = h[h.index <= fim - pd.DateOffset(years=anos)]
        return h[h.index >= antes.index[-1]] if len(antes) else h

    def periodo(anos, texto):
        """"em 12 meses" só com os 12 meses (tolerância de 30 dias, `calculos.tem_historico`); senão, desde quando há preço."""
        return texto if tem_historico(h, anos) else f"desde {h.index[0]:%d/%m/%Y}"

    um_ano = desde(1)
    cinco_d = desde(5)
    cinco = cinco_d.resample("W-FRI").agg(regra).dropna(subset=["Close"])
    tudo = h.resample("MS").agg(regra).dropna(subset=["Close"])
    return {
        "hoje": _serie(intraday.get("hoje"), "hora", "no dia", base=anterior),
        "1s": _serie(intraday.get("1s"), "dia", "em 7 dias"),
        "1m": _serie(intraday.get("1m"), "dia", "em 30 dias"),
        "1a": _serie(um_ano, "mes", periodo(1, "em 12 meses"), casas=1, soPreco=True),
        "5a": _serie(cinco, "ano", periodo(5, "em 5 anos"), base=cinco_d["Close"].iloc[0]),
        "max": _serie(tudo, "ano", "em todo o histórico"),
    }


# Índice da bolsa em que o ticker está listado (códigos `exchange` do Yahoo). Outra bolsa: sem linha.
INDICE_EUA = {**dict.fromkeys(("NMS", "NGM", "NCM"), ("^IXIC", "Nasdaq")),
              **dict.fromkeys(("NYQ", "ASE", "PCX", "BTS"), ("^GSPC", "S&P 500"))}


def indice_da_bolsa(ticker: str, info: dict) -> tuple[str, str] | None:
    """(símbolo, nome) do índice que acompanha o ticker no gráfico do Quantitativo."""
    if ticker.startswith("^"):
        return None
    if ticker.endswith(".SA"):
        return "^BVSP", "Ibovespa"
    return lista_asia.indice(ticker) or INDICE_EUA.get((info or {}).get("exchange"))


def _fechamentos(df) -> pd.Series:
    if df is None or getattr(df, "empty", True):
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    return _sem_fuso(df)["Close"].dropna()


def cotacao_do_indice(nome: str, diario, hoje, dia_fechado) -> dict | None:
    """Índice na faixa do topo (28/12/2026, pedido do usuário): valor de agora (ou o último fechamento) e variação do dia."""
    dias, agora = _fechamentos(diario), _fechamentos(hoje)
    if dias.empty:
        return None
    if not agora.empty:
        dia = agora.index[-1].normalize()
        if not (dia_fechado(dia.date()) and dias.index[-1].normalize() >= dia):      # fechado e já na série diária: vale o fechamento oficial
            dias = pd.concat([dias[dias.index.normalize() < dia], pd.Series([agora.iloc[-1]], [dia])])
    if len(dias) < 2:
        return None
    return {"nome": nome, "valor": _n(dias.iloc[-1], 2), "varDia": _n((dias.iloc[-1] / dias.iloc[-2] - 1) * 100, 2)}


def _fator_proventos(hist: pd.DataFrame) -> pd.Series | None:
    """Por dia, quanto do fechamento sobra no ajustado (Adj Close ÷ Close): o mesmo ajuste do Retorno com dividendos."""
    if "Adj Close" not in hist:
        return None
    h = _sem_fuso(hist).dropna(subset=["Close", "Adj Close"])
    fator = h["Adj Close"] / h["Close"]
    fator.index = fator.index.normalize()
    fator = fator[~fator.index.duplicated(keep="last")]
    return fator if len(fator) and (fator > 0).all() else None


def indice_nas_series(series: dict, hist: pd.DataFrame, ind_hist, ind_intraday: dict, dia_fechado=None,
                      proventos: bool = False) -> dict:
    """Junta a cada período `indice`: variação % do índice desde o MESMO começo da variação do ticker.

    Só preço nos dois lados. Cada ponto usa o último fechamento do índice até aquele instante, com limite de
    idade: sem índice recente o ponto fica None. Sem o ponto de partida, o período inteiro fica sem a linha.
    `indiceFim`: o último nível do índice, em pontos, para pôr a média das mínimas na mesma escala.
    `dia_fechado(data)`: pregão encerrado usa o fechamento oficial do índice, nunca o último preço de 5 minutos.
    `proventos` (Ibovespa, 26/12/2026): o índice é de retorno total, então o ticker também ganha `acao`, a variação % com
    dividendos reinvestidos. S&P 500 e Nasdaq são índices de preço: ficam só preço nos dois lados."""
    fator = _fator_proventos(hist) if proventos else None
    dia, intra = _fechamentos(ind_hist), {k: _fechamentos(v) for k, v in (ind_intraday or {}).items()}
    dia.index = dia.index.normalize()
    dia = dia[~dia.index.duplicated(keep="last")]
    hoje = intra.get("hoje")
    oficial = dia.index[-1] if len(dia) and dia_fechado and dia_fechado(dia.index[-1].date()) else None
    if oficial is not None:
        for v in intra.values():
            if len(v) and v.index[-1].normalize() == oficial:
                v.iloc[-1] = dia.iloc[-1]
    if hoje is not None and len(hoje) and (dia.empty or hoje.index[-1].normalize() >= dia.index[-1]):
        dia.loc[hoje.index[-1].normalize()] = hoje.iloc[-1]      # o diário pode estar minutos atrás do intraday
    datas = _sem_fuso(hist).dropna(subset=["Close"]).index.normalize()

    def ate(serie, quando, idade):
        antes = serie[serie.index <= quando]
        return float(antes.iloc[-1]) if len(antes) and quando - antes.index[-1] <= pd.Timedelta(idade) else None

    def com(chave, serie, idade, partida=None):
        s = series.get(chave)
        if not s or serie is None or serie.empty:
            return s
        v = serie.reindex(pd.to_datetime(s["t"], unit="ms"), method="ffill", tolerance=pd.Timedelta(idade))
        p = v.iloc[0] if partida is None else partida()
        if p is None or pd.isna(p) or p <= 0:
            return s
        return {**s, "indice": [_n((x / p - 1) * 100, 4) for x in v], "indiceFim": _n(v.iloc[-1], 4), **com_proventos(chave, s)}

    def com_proventos(chave, s):
        if fator is None:
            return {}
        t = pd.to_datetime(s["t"], unit="ms").normalize()
        # o ponto mensal leva a data do dia 1, mas o fechamento é o do fim do mês
        fs = fator.resample("MS").last().reindex(t) if chave == "max" else fator.reindex(t, method="ffill")
        base, fb = s["base"], None
        if base is None:
            base, fb = s["c"][0], fs.iloc[0]
        elif chave == "hoje":
            antes = fator[fator.index < t[-1]]
            fb = antes.iloc[-1] if len(antes) else None
        else:
            antes = fator[fator.index <= datas[-1] - pd.DateOffset(years=5)]
            fb = antes.iloc[-1] if len(antes) else fator.iloc[0]
        if not base or fb is None or pd.isna(fb) or fs.isna().any():
            return {}
        return {"acao": [_n((c * f / (base * fb) - 1) * 100, 4) for c, f in zip(s["c"], fs)]}

    def base_5a():
        antes = datas[datas <= datas[-1] - pd.DateOffset(years=5)]
        return ate(dia, antes[-1] if len(antes) else datas[0], "7D")

    def base_hoje():
        d0 = pd.Timestamp(series["hoje"]["t"][-1], unit="ms").normalize()
        antes = datas[datas < d0]
        return ate(dia, antes[-1], "7D") if len(antes) else None

    return {**series,
            "1a": com("1a", dia, "7D"),
            "hoje": com("hoje", hoje, "30min", base_hoje),
            "1s": com("1s", intra.get("1s"), "2h"), "1m": com("1m", intra.get("1m"), "3h"),
            "5a": com("5a", dia.resample("W-FRI").last().dropna(), "7D", base_5a),
            "max": com("max", dia.resample("MS").last().dropna(), "0D")}


def ultimo_balanco(lpa_tri) -> dict | None:
    """Data do último balanço divulgado (datas de resultado do Yahoo com lucro informado)."""
    if lpa_tri is None or not len(lpa_tri.dropna()):
        return None
    return {"data": f"{_sem_fuso(lpa_tri.dropna()).index.max():%d/%m/%Y}"}
