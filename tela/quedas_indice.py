"""Blocos "Quedas e altas de 4% contra o índice" e "Quando o índice cai ou sobe 1% ou mais" do Quantitativo (regras do usuário,
23/12/2026).

Conta os pregões fechados em que a ação foi pelo menos 4 pontos pior (ou melhor) que o índice da bolsa dela no mesmo dia, ano a ano,
e mostra o que veio 5 e 20 pregões depois ao lado de um dia qualquer. Só descreve o passado; não é sinal.

O provento do dia é somado de volta: sem isso, a data "ex" de um dividendo grande contaria como queda.
"""
from __future__ import annotations

from statistics import median

import pandas as pd

from tela.series import _fechamentos, _n, _sem_fuso

LIMITE = 4.0              # pontos percentuais
LIMITE_INDICE = 1.0       # variação do índice no dia, em %
ANOS = 5                  # o ano atual + 4
HORIZONTES = (5, 20)      # pregões
MINIMO = 10               # menos casos que isso: não mostra o depois
PREGOES_MINIMA = 10       # tarja da mínima
MIN_ANOS = 3              # anos fechados para saber a queda típica da ação
QUEDA_NOVA = -30.0        # sem esses anos (ação nova): queda mínima desde o topo, em %
PIOR_QUE_INDICE = 20.0    # pontos a mais de queda desde o topo que o índice


def _pregoes(hist: pd.DataFrame, ind_hist, dia_fechado) -> tuple[pd.DataFrame, dict] | None:
    """Pregões fechados que existem nos dois, com a variação % do dia de cada um, e os anos comparáveis.
    `dia_fechado(data)`: o pregão já acabou? O de hoje, aberto, não entra."""
    h, ind = _sem_fuso(hist).dropna(subset=["Close"]), _fechamentos(ind_hist)
    if h.empty or ind.empty:
        return None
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
    ano = int(d.index[-1].year)
    d["pa"], d["pi"] = (d["a"] * 100).round(2), (d["i"] * 100).round(2)
    d["dif"] = (d["pa"] - d["pi"]).round(2)
    # ano que a ação não pegou desde o começo fica fora da comparação (o atual entra, com a data de início)
    inicio = d.index[0]
    anos = [a for a in range(ano, ano - ANOS, -1) if a == ano or inicio <= pd.Timestamp(a, 1, 12)]
    return d, {"ano": ano, "desde": anos[-1], "ate": f"{d.index[-1]:%d/%m/%Y}", "anos": anos,
               "inicio": f"{inicio:%d/%m/%Y}" if inicio > pd.Timestamp(ano, 1, 12) else None}


def _dias(d: pd.DataFrame) -> list[dict]:
    """Do mais novo para o mais antigo."""
    # 4 casas como nas séries do gráfico: quem arredonda é a tela, senão o mesmo fechamento sai diferente nos dois blocos
    return [{"data": f"{i:%d/%m}", "preco": _n(x.c, 4), "acao": x.pa, "valorIndice": _n(x.ci, 4), "indice": x.pi, "dif": x.dif}
            for i, x in d.iloc[::-1].iterrows()]


def _media_anterior(por_ano: list[dict]) -> float | None:
    """Dias por ano, em média, nos anos antes do atual."""
    antes = [x["dias"] for x in por_ano[1:]]
    return _n(sum(antes) / len(antes), 1) if antes else None


def _contra_indice(d: pd.DataFrame, info: dict, alta: bool) -> dict:
    """Dias em que a ação foi 4 pontos ou mais melhor (`alta`) ou pior que o índice, e o que veio depois."""
    entra = (d["dif"] >= LIMITE) if alta else (d["dif"] <= -LIMITE)
    por_ano = [{"ano": a, "dias": int(entra[d.index.year == a].sum())} for a in info["anos"]]
    acum_a, acum_i = (1 + d["a"]).cumprod(), (1 + d["i"]).cumprod()
    janela = d.index.year >= info["desde"]
    depois = []
    for n in HORIZONTES:
        melhor = (acum_a.shift(-n) / acum_a - acum_i.shift(-n) / acum_i)[janela].dropna()
        casos = melhor[entra.reindex(melhor.index)]
        if len(casos) >= MINIMO:
            depois.append({"pregoes": n, "casos": len(casos), "pct": _n((casos > 0).mean() * 100, 0),
                           "geral": _n((melhor > 0).mean() * 100, 0)})
    return {"porAno": por_ano, "media": _media_anterior(por_ano), "dias": [_dias(d[entra & (d.index.year == a)]) for a in info["anos"]], "depois": depois}


def _dias_do_indice(d: pd.DataFrame, info: dict, alta: bool) -> dict:
    """Dias em que o ÍNDICE subiu (`alta`) ou caiu 1% ou mais e o que a ação fez neles, por ano."""
    q = d[d["pi"] >= LIMITE_INDICE] if alta else d[d["pi"] <= -LIMITE_INDICE]
    lado, por_ano = 1 if alta else -1, []
    for a in info["anos"]:
        x = q[q.index.year == a]
        media = lambda col: _n(x[col].mean(), 2) if len(x) else None
        # alem: a ação andou mais que o índice na mesma direção; contra: foi para o outro lado
        por_ano.append({"ano": a, "dias": len(x), "acao": media("pa"), "indice": media("pi"),
                        "alem": int((x["dif"] * lado > 0).sum()), "contra": int((x["pa"] * lado < 0).sum())})
    return {"porAno": por_ano, "media": _media_anterior(por_ano), "dias": [_dias(q[q.index.year == a]) for a in info["anos"]]}


def _maior_queda(s: pd.Series, ano: int) -> dict | None:
    """Maior queda do topo ao fundo dentro do ano e quantos pregões levou, do fundo, para voltar àquele topo (pode ser já no
    ano seguinte; None = ainda não voltou)."""
    x = s[s.index.year == ano]
    if len(x) < 2:
        return None
    baixo = x / x.cummax() - 1
    if not baixo.min() < 0:
        return None
    fundo = baixo.idxmin()
    topo = x[:fundo].idxmax()
    depois = s[s.index > fundo]
    voltou = depois[depois >= x[topo]]
    return {"pct": _n(baixo.min() * 100, 2), "topo": f"{topo:%d/%m}", "fundo": f"{fundo:%d/%m}",
            "pregoes": int((depois.index <= voltou.index[0]).sum()) if len(voltou) else None}


def queda_do_topo(hist: pd.DataFrame, ind_hist, anos: list[int]) -> dict | None:
    """Quanto a ação e o índice estão abaixo do maior fechamento de 52 semanas e a maior queda de cada ano (pedido do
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
    return {"ate": f"{d.index[-1]:%d/%m/%Y}", "hoje": hoje,
            "porAno": [{"ano": a, "acao": _maior_queda(d["acao"], a), "indice": _maior_queda(d["indice"], a)} for a in anos]}


def tarjas(d: pd.DataFrame, por_ano: list[dict]) -> dict | None:
    """As 4 tarjas do último pregão FECHADO (24/12/2026, pedido do usuário): mínima de 10 pregões, queda desde o topo, 4 pontos pior
    que o índice no dia e índice caindo 1% ou mais. As duas primeiras são o critério do Quantitativo no Estudo; as outras só informam."""
    ult, dia = d.iloc[-1], d.index[-1]
    if d.index[0] > dia - pd.Timedelta(days=360):       # sem 1 ano de pregões não há topo de 52 semanas
        return None
    ano = d[d.index >= dia - pd.Timedelta(days=365)]
    acao, indice = (_n((ano[c].iloc[-1] / ano[c].max() - 1) * 100, 2) for c in ("c", "ci"))
    quedas = [x["acao"]["pct"] for x in por_ano if x["ano"] != dia.year and x.get("acao")]
    tipica = len(quedas) >= MIN_ANOS
    limite, dif = _n(median(quedas), 2) if tipica else QUEDA_NOVA, _n(acao - indice, 2)
    na_minima = {c: bool(ult[c] <= d[c].iloc[-PREGOES_MINIMA:].min()) for c in ("c", "ci")}
    r = {"minima": {"acesa": na_minima["c"], "indice": na_minima["ci"], "preco": _n(ult["c"], 4)},
         "topo": {"acesa": bool(acao <= limite and dif <= -PIOR_QUE_INDICE), "acao": acao, "indice": indice, "dif": dif,
                  "limite": limite, "tipica": tipica},
         "contra": {"acesa": bool(ult["dif"] <= -LIMITE), "dif": _n(ult["dif"], 2)},
         "indice": {"acesa": bool(ult["pi"] <= -LIMITE_INDICE), "acao": _n(ult["pa"], 2), "indice": _n(ult["pi"], 2)}}
    return {"data": f"{dia:%d/%m}", "acesas": sum(x["acesa"] for x in r.values()), **r}


def blocos_do_indice(hist: pd.DataFrame, ind_hist, dia_fechado) -> dict | None:
    """Os dois blocos com queda e alta lado a lado e a queda desde o topo (pedidos do usuário, 23/12/2026)."""
    base = _pregoes(hist, ind_hist, dia_fechado)
    if base is None:
        return None
    d, info = base
    geral = {k: v for k, v in info.items() if k != "anos"}
    blocos = {nome: {**geral, "limite": limite, "queda": conta(d, info, False), "alta": conta(d, info, True)}
              for nome, limite, conta in (("contra", LIMITE, _contra_indice), ("indice", LIMITE_INDICE, _dias_do_indice))}
    topo = queda_do_topo(hist, ind_hist, info["anos"])
    return {**blocos, "topo": topo, "tarjas": tarjas(d, (topo or {}).get("porAno") or [])}
