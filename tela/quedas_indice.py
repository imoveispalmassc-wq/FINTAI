"""Blocos "Quedas e altas de 4% contra o índice" e "Quando o índice cai ou sobe 1% ou mais" do Quantitativo (regras do usuário,
23/12/2026).

Conta os pregões fechados em que a ação foi pelo menos 4 pontos pior (ou melhor) que o índice da bolsa dela no mesmo dia, nos
últimos 12 meses (o atual + 11; pedido do usuário, 24/12/2026: sem anos antigos),
e mostra o que veio 5 e 20 pregões depois ao lado de um dia qualquer. Só descreve o passado; não é sinal.

O provento do dia é somado de volta: sem isso, a data "ex" de um dividendo grande contaria como queda.
"""
from __future__ import annotations

import pandas as pd

from tela.series import _fechamentos, _n, _sem_fuso

LIMITE = 4.0              # pontos percentuais
LIMITE_INDICE = 1.0       # variação do índice no dia, em %
MESES = 12                # o mês atual + 11
HORIZONTES = (5, 20)      # pregões
ATRAS = 7                 # pregões do ponto "7 dias atrás", como na Força da tendência
MINIMO = 10               # menos casos que isso: não mostra o depois
DEGRAUS = (4, 3, 2, 1)    # mês sem queda de 4 pontos usa a de 3, 2 ou 1; sem nenhuma, o menor fechamento do mês
NOME_MES = "jan fev mar abr mai jun jul ago set out nov dez".split()


def _pregoes(hist: pd.DataFrame, ind_hist, dia_fechado, meses: int = MESES) -> tuple[pd.DataFrame, dict] | None:
    """Pregões fechados que existem nos dois, com a variação % do dia de cada um, só dos últimos `meses`.
    `dia_fechado(data)`: o pregão já acabou? O de hoje, aberto, não entra."""
    h, ind = _sem_fuso(hist).dropna(subset=["Close"]), _fechamentos(ind_hist)
    if h.empty or ind.empty:
        return None
    # só o pedaço usado: a conta no histórico inteiro, várias vezes por ação, era boa parte da espera da lista (29/12/2026)
    corte = (min(h.index[-1], ind.index[-1]).to_period("M") - (meses + 1)).start_time
    r = _juntar_pregoes(h[h.index >= corte], ind[ind.index >= corte], dia_fechado, meses)
    if r is None or r[2] <= corte:             # o último pregão em comum é bem mais antigo: precisa do histórico todo
        r = _juntar_pregoes(h, ind, dia_fechado, meses)
    return r and r[:2]


def _juntar_pregoes(h: pd.DataFrame, ind: pd.Series, dia_fechado, meses: int) -> tuple[pd.DataFrame, dict, pd.Timestamp] | None:
    h, ind = h.copy(), ind.copy()
    h.index, ind.index = h.index.normalize(), ind.index.normalize()
    h, ind = h[~h.index.duplicated(keep="last")], ind[~ind.index.duplicated(keep="last")]
    prov = h["Dividends"].fillna(0) if "Dividends" in h else 0
    acao = (h["Close"] + prov) / h["Close"].shift(1) - 1
    # só dia que existe nos dois, com a véspera também nos dois: senão um lado somaria dois pregões
    vesp_a, vesp_i = pd.Series(h.index, h.index).shift(1), pd.Series(ind.index, ind.index).shift(1)
    d = pd.DataFrame({"a": acao, "i": ind.pct_change(), "va": vesp_a, "vi": vesp_i, "c": h["Close"], "ci": ind}).dropna()
    d = d[(d["va"] == d["vi"]) & pd.Series([dia_fechado(x.date()) for x in d.index], d.index, dtype=bool)]
    if d.empty:
        return None
    comeco = (d.index[-1].to_period("M") - (meses - 1)).start_time
    d = d[d.index >= comeco].copy()
    d["pa"], d["pi"] = (d["a"] * 100).round(2), (d["i"] * 100).round(2)
    d["dif"] = (d["pa"] - d["pi"]).round(2)
    return d, {"ate": f"{d.index[-1]:%d/%m/%Y}", "inicio": f"{d.index[0]:%d/%m/%Y}"}, comeco


def _dias(d: pd.DataFrame) -> list[dict]:
    """Do mais novo para o mais antigo."""
    # 4 casas como nas séries do gráfico: quem arredonda é a tela, senão o mesmo fechamento sai diferente nos dois blocos
    return [{"data": f"{i:%d/%m}", "preco": _n(x.c, 4), "acao": x.pa, "valorIndice": _n(x.ci, 4), "indice": x.pi, "dif": x.dif}
            for i, x in d.iloc[::-1].iterrows()]


def _contra_indice(d: pd.DataFrame, alta: bool) -> dict:
    """Dias em que a ação foi 4 pontos ou mais melhor (`alta`) ou pior que o índice, e o que veio depois."""
    entra = (d["dif"] >= LIMITE) if alta else (d["dif"] <= -LIMITE)
    acum_a, acum_i = (1 + d["a"]).cumprod(), (1 + d["i"]).cumprod()
    depois = []
    for n in HORIZONTES:
        melhor = (acum_a.shift(-n) / acum_a - acum_i.shift(-n) / acum_i).dropna()
        casos = melhor[entra.reindex(melhor.index)]
        if len(casos) >= MINIMO:
            depois.append({"pregoes": n, "casos": len(casos), "pct": _n((casos > 0).mean() * 100, 0),
                           "geral": _n((melhor > 0).mean() * 100, 0)})
    return {"dias": int(entra.sum()), "lista": _dias(d[entra]), "depois": depois}


def _dias_do_indice(d: pd.DataFrame, alta: bool) -> dict:
    """Dias em que o ÍNDICE subiu (`alta`) ou caiu 1% ou mais e o que a ação fez neles."""
    q = d[d["pi"] >= LIMITE_INDICE] if alta else d[d["pi"] <= -LIMITE_INDICE]
    lado = 1 if alta else -1
    # alem: a ação andou mais que o índice na mesma direção; contra: foi para o outro lado
    return {"dias": len(q), "acao": _n(q["pa"].mean(), 2) if len(q) else None, "indice": _n(q["pi"].mean(), 2) if len(q) else None,
            "alem": int((q["dif"] * lado > 0).sum()), "contra": int((q["pa"] * lado < 0).sum()), "lista": _dias(q)}


def queda_do_topo(hist: pd.DataFrame, ind_hist) -> dict | None:
    """Quanto a ação e o índice estão abaixo do maior fechamento de 52 semanas (pedido do
    usuário, 23/12/2026). Só preço, nos dias que existem nos dois; o último ponto é o preço atual."""
    h, ind = _sem_fuso(hist).dropna(subset=["Close"])["Close"], _fechamentos(ind_hist)
    h.index, ind.index = h.index.normalize(), ind.index.normalize()
    d = pd.DataFrame({"acao": h[~h.index.duplicated(keep="last")], "indice": ind[~ind.index.duplicated(keep="last")]}).dropna()
    if len(d) < 2:
        return None
    ano_52 = d[d.index >= d.index[-1] - pd.Timedelta(days=365)]
    hoje = {}
    for lado in ("acao", "indice"):
        topo = ano_52[lado].idxmax()
        hoje[lado] = {"pct": _n((d[lado].iloc[-1] / ano_52[lado][topo] - 1) * 100, 2), "topo": _n(ano_52[lado][topo], 4), "data": f"{topo:%d/%m/%Y}"}
    return {"ate": f"{d.index[-1]:%d/%m/%Y}", "hoje": hoje}


def _extremo(mes: pd.DataFrame, dias: pd.Index, preco: str, var: str, degraus: tuple, alta: bool) -> dict:
    """Menor (ou, na `alta`, maior) fechamento do mês entre os dias do primeiro degrau que existir; sem nenhum, o do mês inteiro."""
    for grau in degraus:
        marcados = mes[mes[var] >= grau] if alta else mes[mes[var] <= -grau]
        if len(marcados):
            break
    else:
        grau, marcados = None, mes
    dia = marcados[preco].idxmax() if alta else marcados[preco].idxmin()
    return {"dia": f"{dia:%d/%m}", "valor": _n(marcados[preco][dia], 4), "grau": grau, "i": int(dias.get_loc(dia))}


def media_dos_extremos(d: pd.DataFrame, alta: bool) -> dict | None:
    """Regra do usuário (24/12/2026): a mínima (na `alta`, a máxima) de cada um dos 12 últimos meses, da ação (dias 4 pontos piores ou
    melhores que o índice) e do índice (dias de queda ou alta de 1%), e a média das 12. "fecha", só nas mínimas: ação E índice abaixo da
    própria média no último pregão fechado."""
    grupos = [(p, g) for p, g in d.groupby(d.index.to_period("M"))]
    if len(grupos) < MESES:
        return None
    meses = [{"mes": f"{NOME_MES[p.month - 1]}/{p.year % 100}", "acao": _extremo(g, d.index, "c", "dif", DEGRAUS, alta),
              "indice": _extremo(g, d.index, "ci", "pi", (LIMITE_INDICE,), alta)} for p, g in grupos]
    r = {"data": f"{d.index[-1]:%d/%m}", "meses": meses, "serie": {}}
    for lado, col in (("acao", "c"), ("indice", "ci")):
        media, hoje = sum(m[lado]["valor"] for m in meses) / MESES, d[col].iloc[-1]
        r[lado] = {"media": _n(media, 4), "hoje": _n(hoje, 4), "dist": _n((hoje / media - 1) * 100, 1), "abaixo": bool(hoje < media)}
        r["serie"][lado] = [_n((x / media - 1) * 100, 2) for x in d[col]]
    return r if alta else {**r, "fecha": r["acao"]["abaixo"] and r["indice"]["abaixo"]}


def entrada_e_fundo(d: pd.DataFrame, minimas: dict) -> dict:
    """Entrada e fundo do Quantitativo no Estudo (28/12/2026, pedido do usuário; medido em `tools/teste_do_funil.py`).
    Ação: das 12 mínimas marcadas até a VÉSPERA, em pontos contra o índice no mesmo dia, a média só das mais fundas que a média; a entrada é
    o preço em que a distância de hoje toca essa linha (sempre pior que o índice). Índice: a média das 12 mínimas dele. Fundo: menor
    fechamento de 12 meses, o mesmo período da entrada (30/12/2026, pedido do usuário; era de 3). `d`: um mês a mais que as mínimas, para a véspera ter 12 meses no primeiro pregão do mês."""
    ma, mi = (sum(m[lado]["valor"] for m in minimas["meses"]) / MESES for lado in ("acao", "indice"))
    vespera = [g for _, g in d.iloc[:-1].groupby(d.index[:-1].to_period("M"))][-MESES:]
    if len(vespera) < MESES:                   # ação com 12 meses exatos: as mínimas de hoje
        vespera = [g for _, g in d.groupby(d.index.to_period("M"))][-MESES:]
    marcas = d.iloc[[_extremo(g, d.index, "c", "dif", DEGRAUS, False)["i"] for g in vespera]]
    quedas = (marcas["c"] / ma - marcas["ci"] / mi) * 100
    linha = min(quedas[quedas <= quedas.mean()].mean(), 0.0)
    recente = d[d.index > d.index[-1] - pd.DateOffset(months=MESES)]
    lado = lambda col, entrada: {"entrada": _n(entrada, 4), "fundo": _n(recente[col].min(), 4), "antes": _n(d[col].iloc[-1 - ATRAS], 4)}      # noqa: E731
    return {"acao": lado("c", ma * (d["ci"].iloc[-1] / mi + linha / 100)), "indice": lado("ci", mi)}


def _entrada_brasil(hist: pd.DataFrame, ind_hist, dia_fechado) -> dict | None:
    """Entrada e fundo na B3 (28/12/2026, pedido do usuário; medido em 10 anos): a mesma conta dos EUA, com o preço da ação ajustado pelos
    dividendos, porque o Ibovespa já os inclui. A entrada volta ao preço da tela; o fundo e o dia anterior são fechamentos reais."""
    ajustado = hist.assign(Close=hist["Adj Close"] if "Adj Close" in hist else hist["Close"], Dividends=0.0)
    base, longa, real = _pregoes(ajustado, ind_hist, dia_fechado), _pregoes(ajustado, ind_hist, dia_fechado, MESES + 1), _pregoes(hist, ind_hist, dia_fechado)
    com = base and media_dos_extremos(base[0], False)
    if not com or not real:
        return None
    e, d = entrada_e_fundo(longa[0], com), real[0]
    recente = d["c"][d.index > d.index[-1] - pd.DateOffset(months=MESES)]
    e["acao"] = {"entrada": _n(e["acao"]["entrada"] * d["c"].iloc[-1] / base[0]["c"].iloc[-1], 4), "fundo": _n(recente.min(), 4), "antes": _n(d["c"].iloc[-1 - ATRAS], 4)}
    return e


def _minimas_com_entrada(hist: pd.DataFrame, ind_hist, dia_fechado, proventos: bool, d: pd.DataFrame) -> dict | None:
    minimas = media_dos_extremos(d, False)
    if minimas and proventos:
        if e := _entrada_brasil(hist, ind_hist, dia_fechado):
            minimas |= {"entrada": e, "semLimite": True}          # B3: a Faixa inferior não limita a entrada
    elif minimas:
        minimas["entrada"] = entrada_e_fundo(_pregoes(hist, ind_hist, dia_fechado, MESES + 1)[0], minimas)
    return minimas


def minimas_agora(hist: pd.DataFrame, ind_hist, ind_hoje, dia_fechado, proventos: bool = False) -> dict | None:
    """Com o pregão aberto, as mesmas contas como se ele fechasse agora: posição das barras do Estudo (28/12/2026, pedido do usuário). A
    etapa continua decidida pelo fechamento. `ind_hoje`: gráfico do índice de hoje. None com o pregão fechado ou sem o preço dos dois."""
    agora, ind = _fechamentos(ind_hoje), _fechamentos(ind_hist)
    if agora.empty or ind.empty or dia_fechado(agora.index[-1].date()):
        return None
    dia = agora.index[-1].normalize()
    ind = pd.concat([ind[ind.index.normalize() < dia], pd.Series([agora.iloc[-1]], [dia])]).to_frame("Close")
    base = _pregoes(hist, ind, lambda _: True)
    if base is None or base[0].index[-1] != dia:
        return None
    m = _minimas_com_entrada(hist, ind, lambda _: True, proventos, base[0])
    return {k: v for k, v in m.items() if k not in ("meses", "serie")} if m else None


def blocos_do_indice(hist: pd.DataFrame, ind_hist, dia_fechado, proventos: bool = False) -> dict | None:
    """Os blocos do índice no Quantitativo, todos dos últimos 12 meses (pedidos do usuário, 23 e 24/12/2026).
    `proventos`: o índice é o Ibovespa, que já inclui dividendos; aí a entrada da ação usa o preço ajustado por eles."""
    base = _pregoes(hist, ind_hist, dia_fechado)
    if base is None:
        return None
    d, info = base
    blocos = {nome: {**info, "limite": limite, "queda": conta(d, False), "alta": conta(d, True)}
              for nome, limite, conta in (("contra", LIMITE, _contra_indice), ("indice", LIMITE_INDICE, _dias_do_indice))}
    minimas = _minimas_com_entrada(hist, ind_hist, dia_fechado, proventos, d)
    return {**blocos, "topo": queda_do_topo(hist, ind_hist), "minimas": minimas, "maximas": media_dos_extremos(d, True)}
