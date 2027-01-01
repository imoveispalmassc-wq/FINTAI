"""Tela do índice, do Brent e do dólar (29/12/2026, pedido do usuário): tocar na faixa do Comparativo abre o gráfico com Hoje, 1S, 1M, 1A, 5A e Máx."""
from __future__ import annotations

import pandas as pd

from calculos import tem_historico
from tela.series import _n
import utils.lista_asia


def _fechamentos(df, fuso: str | None) -> pd.Series:
    if df is None or getattr(df, "empty", True):
        return pd.Series(dtype=float, index=pd.DatetimeIndex([]))
    s = df["Close"].dropna().sort_index()
    if s.index.tz is not None:
        s.index = (s.index.tz_convert(fuso) if fuso else s.index).tz_localize(None)
    return s


FUTUROS = {"^GSPC": ("ES=F", "S&P 500"), "^IXIC": ("NQ=F", "Nasdaq 100")}      # Ibovespa: o Yahoo não tem
BRENT, DOLAR = "BZ=F", "BRL=X"
SEM_HORA_CERTA = ("^VIX", BRENT, DOLAR)      # o "aberto" do Yahoo não vale em feriado: confere a hora do último preço
MOEDA = {BRENT: "US$ ", DOLAR: "R$ "}
TITULOS = {BRENT: "Petróleo Brent (barril, em dólares)", DOLAR: "Dólar (US$ 1 em reais)"}
NOTAS = {BRENT: "Brent: o petróleo usado como referência de preço no mundo. É o contrato futuro mais próximo; todo mês ele é trocado pelo "
                "seguinte, e a troca pode criar um pequeno degrau no gráfico."}


def fechou_as(bruta: dict, hora) -> pd.Timestamp | None:
    """Hora em que a bolsa dos EUA fechou, pela cotação do índice: 16:00, ou 13:00 nos dias de meio pregão. Pregão aberto: None."""
    if hora is None or (bruta or {}).get("marketState") in (None, "REGULAR"):
        return None
    ultimo = hora.tz_convert("America/New_York")
    return ultimo.normalize() + pd.Timedelta(hours=16 if ultimo.hour >= 15 else 13)


def fechamento_anterior(bruta: dict | None) -> float | None:
    """Fechamento anterior de um índice: preço menos a variação do dia, as duas da mesma resposta do Yahoo. O campo `regularMarketPreviousClose` fica
    um pregão atrás depois que Taiwan, China e Hong Kong fecham (31/12/2026: Taiwan +0,16% na tela, -0,62% de verdade); só serve sem a variação."""
    bruta = bruta or {}
    preco, variou = bruta.get("regularMarketPrice"), bruta.get("regularMarketChange")
    return preco - variou if preco and variou is not None else bruta.get("regularMarketPreviousClose")


PARADO = pd.Timedelta(hours=1)


def bolsa(cot: dict, agora: pd.Timestamp, confere_hora: bool = False) -> str | None:
    """Estado da bolsa de uma cotação (30/12/2026, pedido do usuário): 🟢 pregão aberto ou 🔴 fechado, e a hora do último preço em Brasília (de outro dia, a data).
    O estado vem do Yahoo, na mesma resposta do preço: vale para feriado e meio pregão. Pré-mercado e after são pregão fechado.
    Leitura com mais de 5 minutos (o Yahoo parou de responder): sem estado, porque a bolsa pode ter aberto ou fechado.
    confere_hora: no VIX e no dólar o Yahoo diz "aberto" também em feriado (visto em 01/01/2027); sem preço novo há mais de 1 hora, é fechado."""
    hora, estado = cot.get("hora"), (cot.get("bruta") or {}).get("marketState")
    if hora is None or not estado or agora.timestamp() - cot.get("lida", 0) > 300:
        return None
    aberta = estado == "REGULAR" and not (confere_hora and agora - hora > PARADO)
    hora, agora = hora.tz_convert("America/Sao_Paulo"), agora.tz_convert("America/Sao_Paulo")
    return f"{'🟢' if aberta else '🔴'} {hora:{'%H:%M' if hora.date() == agora.date() else '%d/%m'}}"


def bolinha(estado: str | None) -> str | None:
    return estado and estado.split(" ")[0]


def com_bolinha(ticker: str, estado: str | None) -> str:
    return f"{bolinha(estado)} {ticker}" if estado else ticker


def _mercado(ticker: str) -> str:
    return "B3" if ticker.endswith(".SA") else "Ásia" if ticker in utils.lista_asia.ACOES else "EUA"


def nota_bolsa(estados: dict[str, str]) -> str:
    """Legenda embaixo da tabela: o que é a bolinha e a hora do último preço, uma vez por mercado (a mais repetida entre as ações dele)."""
    horas: dict[str, list] = {}
    for ticker, estado in estados.items():
        horas.setdefault(_mercado(ticker), []).append(estado.split(" ")[1])
    textos = [f"{m} {max(hs, key=hs.count)}" for m in ("B3", "EUA", "Ásia") if (hs := horas.get(m))]
    return f"🟢 Bolsa aberta, 🔴 fechada. Último preço: {', '.join(textos)} (Brasília)." if textos else ""


def futuro_no_fechamento(df: pd.DataFrame | None, fechou: pd.Timestamp) -> float | None:
    """Preço do futuro na hora em que a bolsa fechou (barras de 5 minutos, datadas pelo começo). Sem negócio na última meia hora, None."""
    if df is None or df.empty:
        return None
    s = df["Close"].dropna()
    s = s[(s.index < fechou) & (s.index >= fechou - pd.Timedelta(minutes=30))]
    return float(s.iloc[-1]) if len(s) else None


VOLTA = 0.10      # quanto o preço precisa voltar, da distância entre a mínima e a máxima do período, para contar que parou ali
PERTO = 0.05      # paradas a até esta distância umas das outras são o mesmo nível
TOQUES = 2


def _paradas(c: list[float]) -> tuple[list, list]:
    """(fundos, topos): (posição, preço) de onde o preço parou de cair e voltou a subir, e o contrário. A última perna, ainda aberta, não conta."""
    volta = (max(c) - min(c)) * VOLTA
    fundos, topos, i_min, i_max, sentido = [], [], 0, 0, 0
    if not volta:
        return fundos, topos
    for i, v in enumerate(c):
        i_min, i_max = (i if v < c[i_min] else i_min), (i if v > c[i_max] else i_max)
        if sentido >= 0 and c[i_max] - v >= volta:
            if sentido:          # o começo do gráfico não é uma parada
                topos.append((i_max, c[i_max]))
            sentido, i_min = -1, i
        elif sentido <= 0 and v - c[i_min] >= volta:
            if sentido:
                fundos.append((i_min, c[i_min]))
            sentido, i_max = 1, i
    return fundos, topos


def _mais_tocado(paradas: list, perto: float) -> dict | None:
    """O nível com mais paradas; no empate, o que foi tocado por último. Só uma parada não é nível."""
    grupos = [[p for p in paradas if 0 <= p[1] - base <= perto] for _, base in paradas]
    grupo = max(grupos, key=lambda g: (len(g), max(i for i, _ in g)), default=[])
    return {"preco": _n(sum(v for _, v in grupo) / len(grupo), 4), "toques": len(grupo)} if len(grupo) >= TOQUES else None


def niveis(c: list[float]) -> dict:
    """Suporte e resistência do período (29/12/2026, pedido do usuário): fundos abaixo e topos acima do preço de agora. Conta do app sobre o que
    já aconteceu; não diz para onde o preço vai."""
    fundos, topos = _paradas(c)
    perto = (max(c) - min(c)) * PERTO
    achados = {"suporte": _mais_tocado([p for p in fundos if p[1] < c[-1]], perto), "resistencia": _mais_tocado([p for p in topos if p[1] > c[-1]], perto)}
    return {k: v for k, v in achados.items() if v}


def _pontos(s: pd.Series, preco: float, desde: str, base: float | None = None) -> dict | None:
    """Os instantes vão como horário local tratado como UTC, igual ao gráfico da ação. O último ponto é o preço de agora, o mesmo da faixa."""
    if len(s) < 2:
        return None
    base = base or float(s.iloc[0])
    c = [_n(x, 4) for x in s.iloc[:-1]] + [_n(preco, 4)]
    return {"t": ((s.index - pd.Timestamp(0)) // pd.Timedelta(milliseconds=1)).tolist(), "c": c, "niveis": niveis(c),
            "base": _n(base, 4), "variacao": _n((preco / base - 1) * 100, 4), "desde": desde}


ABRE, FECHA = 9, 18       # dólar no Brasil, horário de Brasília (29/12/2026, pedido do usuário: "seguir a abertura das 9:00")


def _pregao_do_dolar(hoje: pd.Series, *longos: pd.Series) -> list[pd.Series]:
    """O Yahoo traz o dólar as 24 horas. "Hoje" começa às 9:00 (antes disso, mostra o que há desde a meia-noite); 1S e 1M ficam só com o
    horário daqui, mais o ponto de agora."""
    desde = hoje[hoje.index.hour >= ABRE]
    dentro = [s[((s.index.hour >= ABRE) & (s.index.hour < FECHA)) | (s.index == s.index.max())] if len(s) else s for s in longos]
    return [desde if len(desde) >= 2 else hoje, *dentro]


def series(diario, intraday: dict, preco: float, anterior: float | None, fuso: str | None = None, dia_todo: bool = False) -> dict:
    """`anterior`: fechamento anterior da faixa, para "Hoje" dar a mesma variação dela. `fuso`: no dólar, que o Yahoo data em Londres e traz
    as 24 horas, e no Brent, datado em Nova York. `dia_todo`: o Brent negocia quase 24 horas, e o gráfico mostra todas. Período sem dado não entra, e o botão dele não aparece."""
    hoje, semana, mes = (_fechamentos(intraday.get(k), fuso) for k in ("hoje", "1s", "1m"))
    if len(hoje):
        hoje = hoje[hoje.index.date == hoje.index[-1].date()]
    if fuso and not dia_todo:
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
