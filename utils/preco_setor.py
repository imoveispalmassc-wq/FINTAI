"""A ação aberta no tempo (1 mês a 5 anos) com outras do mesmo setor (01/01/2027, pedido do usuário): a pessoa toca e vai adicionando.

Variação em % desde o mesmo dia, com ou sem dividendos, cada um na sua moeda, sem conversão. Nas petroleiras entra também o Brent.
Não é previsão nem diz que um puxa o outro.
"""
from __future__ import annotations

import pandas as pd

import utils.setores
from utils.formato import num, pct

MINIMO = 120      # pregões: com menos que isso, não são 12 meses
MAIS = 4          # outras linhas ao mesmo tempo, além da ação aberta
BRENT = "Petróleo Brent"
PERIODOS = {"1M": 1, "6M": 6, "1A": 12, "5A": 60}      # meses; o 1A é o da tela (o mesmo do gráfico e do Retorno)


def opcoes(ticker: str) -> list[str]:
    """O que pode entrar no gráfico: as outras empresas do setor (utils/setores.json) e, no petróleo, o Brent antes delas."""
    br, dados = ticker.endswith(".SA"), utils.setores._ler()
    curto = ticker.removesuffix(".SA")
    def empresa(t):
        return t[:4] if br else t
    for nome, acoes in dados["brasil" if br else "eua"].items():
        if empresa(curto) in {empresa(a) for a in acoes}:
            vistas, outras = {empresa(curto)}, []
            for a in acoes:
                if empresa(a) not in vistas:
                    vistas.add(empresa(a))
                    outras.append(f"{a}.SA" if br else a)
            return ([BRENT] if nome == "Petróleo" else []) + outras if outras else []
    return []


def _coluna(df: pd.DataFrame | None, nome: str) -> pd.Series | None:
    if df is None or df.empty or nome not in df:
        return None
    dias = pd.DatetimeIndex(df.index)
    s = pd.Series(df[nome].to_numpy(), index=(dias.tz_localize(None) if dias.tz is not None else dias).normalize(), dtype="float64").dropna()
    return s[~s.index.duplicated(keep="last")].sort_index()


def no_periodo(serie: dict | None, periodo: str, historico: pd.DataFrame | None = None) -> dict | None:
    """A série da ação aberta no período tocado, a partir do último pregão até N meses atrás. 1M e 6M saem da série de 12 meses da tela; 5A, do
    `historico`. Ação com menos tempo de bolsa começa no primeiro preço dela, e a nota mostra a data."""
    if not serie or periodo == "1A":
        return serie
    def corte(dias):
        antes = [i for i, d in enumerate(dias) if d <= dias[-1] - pd.DateOffset(months=PERIODOS[periodo])]
        return antes[-1] if antes else 0
    if PERIODOS[periodo] < 12:
        i = corte(pd.to_datetime(serie["t"], unit="ms").normalize())
        saida = {"t": serie["t"][i:], "c": serie["c"][i:]}
        if (acao := serie.get("acao")) and acao[i] is not None:
            saida["acao"] = [None if v is None else ((1 + v / 100) / (1 + acao[i] / 100) - 1) * 100 for v in acao[i:]]
        return saida
    preco = _coluna(historico, "Close")
    if preco is None:
        return None
    preco = preco[corte(preco.index):]
    return {"t": [int(d.timestamp() * 1000) for d in preco.index], "c": preco.tolist()}


def comparar(serie: dict | None, nome: str, moeda: str, outras: dict[str, pd.DataFrame | None], dividendos: bool = False, propria: pd.DataFrame | None = None,
             minimo: int = MINIMO) -> dict | None:
    """`serie`: a do período, de `no_periodo` ("t" em ms, "c" fechamento). As outras entram no dia da ação, ou no último antes dele (até 5 dias);
    quem não tem preço desde o começo fica em `sem`, e não numa linha que começa depois.
    `dividendos`: a variação com eles reinvestidos (fechamento ajustado), a mesma conta do Retorno. A da ação aberta já vem na série da tela
    ("acao", nas da B3); nas outras, sai de `propria`. Quem não tem o ajustado também fica em `sem`. O Brent não paga nada."""
    if not serie:
        return None
    dias = pd.to_datetime(serie["t"], unit="ms").normalize()
    acao = pd.Series(serie["c"], index=dias, dtype="float64").dropna()
    acao = acao[~acao.index.duplicated(keep="last")]
    if len(acao) < minimo or acao.iloc[0] <= 0:
        return None
    def no_calendario(s):
        s = s.reindex(acao.index, method="ffill", tolerance=pd.Timedelta(days=5)) if s is not None else None
        return None if s is None or pd.isna(s.iloc[0]) or s.iloc[0] <= 0 or s.notna().sum() < min(MINIMO, len(acao) / 2) else s.dropna()
    def variacao(s):
        return None if s is None else (s / s.iloc[0] - 1) * 100
    linhas, pontos, sem = [], [], []
    # 5 anos: um ponto por semana no desenho, com o primeiro e o último dia; as contas usam todos os dias
    desenho = set(acao.index[::-5]) | {acao.index[0]} if len(acao) > 400 else set(acao.index)
    for n, df in {nome: None, **outras}.items():
        preco = acao if n == nome else no_calendario(_coluna(df, "Close"))
        var = variacao(preco)
        if dividendos and n == nome and serie.get("acao"):
            var = pd.Series(serie["acao"], index=dias, dtype="float64").dropna()
            var = var[~var.index.duplicated(keep="last")]
        elif dividendos and n != BRENT:
            var = variacao(no_calendario(_coluna(propria if n == nome else df, "Adj Close")))
        if preco is None or var is None or var.empty:
            sem.append(n)
            continue
        linhas.append({"nome": n, "moeda": "US$" if n == BRENT else moeda, "de": float(preco.iloc[0]), "ate": float(preco.iloc[-1]),
                       "pct": float(var.iloc[-1]), "soPreco": float(variacao(preco).iloc[-1])})
        pontos += [{"dia": d, "nome": n, "valor": float(v)} for d, v in var.items() if d in desenho]
    if nome in sem:
        return None
    return {"desde": acao.index[0].strftime("%d/%m/%Y"), "fim": acao.index[-1].strftime("%d/%m/%Y"), "linhas": linhas, "sem": sem, "pontos": pontos, "dividendos": dividendos}


CSS = """<style>
.precos { display:grid; grid-template-columns:1fr 1fr; gap:8px; font-variant-numeric:tabular-nums; }
.precos div { background:#151d2e; border-radius:10px; padding:9px 13px; border-left:4px solid var(--cor); }
.precos small { display:flex; justify-content:space-between; align-items:baseline; font-size:14px; color:#cbd5e1; }
.precos b { font-size:18px; color:#f1f5f9; }
.precos span { font-size:13px; color:#94a3b8; white-space:nowrap; }
</style>"""


def quadros_em_html(c: dict, cores: dict[str, str]) -> str:
    def um(x):
        nome = "Brent" if x["nome"] == BRENT else x["nome"]
        embaixo = f"{x['moeda']} {num(x['de'])} → {num(x['ate'])}"
        if c["dividendos"]:
            embaixo = "não paga dividendo" if x["nome"] == BRENT else f"só o preço {pct(x['soPreco'], 1)}"
        return f"<div style='--cor:{cores[x['nome']]}'><small>{nome}<b>{pct(x['pct'], 1)}</b></small><span>{embaixo}</span></div>"
    return CSS + f"<div class='precos'>{''.join(um(x) for x in c['linhas'])}</div>"


def nota(c: dict) -> str:
    brent = any(x["nome"] == BRENT for x in c["linhas"])
    return (f"De {c['desde']} a {c['fim']}. {'Com os dividendos reinvestidos na própria ação, antes do imposto' if c['dividendos'] else 'Só o preço, sem dividendos'}"
            f"{', cada um na sua moeda' if brent else ''}. " + ("Brent: contrato futuro mais próximo, trocado todo mês. " if brent else "") + "Fonte: Yahoo Finance.")
