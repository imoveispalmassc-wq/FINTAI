"""Tela do índice e do dólar (29/12/2026, pedido do usuário): tocar na faixa do Comparativo abre o gráfico com Hoje, 1S, 1M, 1A, 5A e Máx."""
from __future__ import annotations

import pandas as pd

from calculos import tem_historico
from tela.series import _n


def _fechamentos(df, fuso: str | None) -> pd.Series:
    if df is None or getattr(df, "empty", True):
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    s = df["Close"].dropna().sort_index()
    if s.index.tz is not None:
        s.index = (s.index.tz_convert(fuso) if fuso else s.index).tz_localize(None)
    return s


def _pontos(s: pd.Series, preco: float, desde: str, base: float | None = None) -> dict | None:
    """Os instantes vão como horário local tratado como UTC, igual ao gráfico da ação. O último ponto é o preço de agora, o mesmo da faixa."""
    if len(s) < 2:
        return None
    base = base or float(s.iloc[0])
    return {"t": ((s.index - pd.Timestamp(0)) // pd.Timedelta(milliseconds=1)).tolist(), "c": [_n(x, 4) for x in s.iloc[:-1]] + [_n(preco, 4)],
            "base": _n(base, 4), "variacao": _n((preco / base - 1) * 100, 4), "desde": desde}


ABRE, FECHA = 9, 18       # dólar no Brasil, horário de Brasília (29/12/2026, pedido do usuário: "seguir a abertura das 9:00")


def _pregao_do_dolar(hoje: pd.Series, *longos: pd.Series) -> list[pd.Series]:
    """O Yahoo traz o dólar as 24 horas. "Hoje" começa às 9:00 (antes disso, mostra o que há desde a meia-noite); 1S e 1M ficam só com o
    horário daqui, mais o ponto de agora."""
    desde = hoje[hoje.index.hour >= ABRE]
    dentro = [s[((s.index.hour >= ABRE) & (s.index.hour < FECHA)) | (s.index == s.index.max())] if len(s) else s for s in longos]
    return [desde if len(desde) >= 2 else hoje, *dentro]


def series(diario, intraday: dict, preco: float, anterior: float | None, fuso: str | None = None) -> dict:
    """`anterior`: fechamento anterior da faixa, para "Hoje" dar a mesma variação dela. `fuso`: só no dólar, que o Yahoo data em Londres e traz
    as 24 horas. Período sem dado não entra, e o botão dele não aparece."""
    hoje, semana, mes = (_fechamentos(intraday.get(k), fuso) for k in ("hoje", "1s", "1m"))
    if len(hoje):
        hoje = hoje[hoje.index.date == hoje.index[-1].date()]
    if fuso:
        hoje, semana, mes = _pregao_do_dolar(hoje, semana, mes)
    dia = _fechamentos(diario, None)
    desde = lambda s: f"desde {s.index[0]:%d/%m/%Y}" if len(s) else ""

    def anos(n):
        """Do último pregão até `n` anos antes, com o fechamento-base; sem histórico para isso, None (o Máx. já mostra tudo)."""
        if not len(dia) or not tem_historico(dia.to_frame("Close"), n):
            return dia.iloc[:0]
        antes = dia[dia.index <= dia.index[-1] - pd.DateOffset(years=n)]
        return dia[dia.index >= antes.index[-1]] if len(antes) else dia

    def ultimo_de_cada(s, regra):
        """Um ponto por semana ou mês (o último, com a data dele), mais o primeiro de todos e os dias do menor e do maior preço."""
        if not len(s):
            return s
        finais = s.groupby(s.index.to_period(regra)).tail(1).index
        return s[s.index.isin([*finais, s.index[0], s.idxmin(), s.idxmax()])]

    um, cinco, tudo = anos(1), ultimo_de_cada(anos(5), "W-FRI"), ultimo_de_cada(dia, "M")
    prontas = {"hoje": _pontos(hoje, preco, "no dia", anterior) if anterior else None,
               **{k: _pontos(s, preco, desde(s)) for k, s in (("1s", semana), ("1m", mes), ("1a", um), ("5a", cinco), ("max", tudo))}}
    return {k: v for k, v in prontas.items() if v}
