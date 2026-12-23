"""Bloco "Quedas de 4% contra o índice" do Quantitativo (regra do usuário, 23/12/2026).

Conta os pregões fechados em que a ação foi pelo menos 4 pontos pior que o índice da bolsa dela no mesmo dia, ano a ano,
e mostra o que veio 5 e 20 pregões depois ao lado de um dia qualquer. Só descreve o passado; não é sinal.

O provento do dia é somado de volta: sem isso, a data "ex" de um dividendo grande contaria como queda.
"""
from __future__ import annotations

import pandas as pd

from tela.series import _fechamentos, _n, _sem_fuso

LIMITE = 4.0              # pontos percentuais
ANOS = 5                  # o ano atual + 4
HORIZONTES = (5, 20)      # pregões
MINIMO = 10               # menos casos que isso: não mostra o depois


def quedas_contra_indice(hist: pd.DataFrame, ind_hist, dia_fechado) -> dict | None:
    """`dia_fechado(data)`: o pregão já acabou? O de hoje, aberto, não entra."""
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
    d["caiu"] = d["dif"] <= -LIMITE
    # ano que a ação não pegou desde o começo fica fora da comparação (o atual entra, com a data de início)
    inicio = d.index[0]
    anos = [a for a in range(ano, ano - ANOS, -1) if a == ano or inicio <= pd.Timestamp(a, 1, 12)]
    por_ano = [{"ano": a, "dias": int(d["caiu"][d.index.year == a].sum())} for a in anos]
    antes = [x["dias"] for x in por_ano[1:]]
    acum_a, acum_i = (1 + d["a"]).cumprod(), (1 + d["i"]).cumprod()
    janela = d.index.year >= anos[-1]
    depois = []
    for n in HORIZONTES:
        melhor = (acum_a.shift(-n) / acum_a - acum_i.shift(-n) / acum_i)[janela].dropna()
        casos = melhor[d["caiu"].reindex(melhor.index)]
        if len(casos) >= MINIMO:
            depois.append({"pregoes": n, "casos": len(casos), "pct": _n((casos > 0).mean() * 100, 0),
                           "geral": _n((melhor > 0).mean() * 100, 0)})
    deste = d[d["caiu"] & (d.index.year == ano)].iloc[::-1]
    return {"limite": LIMITE, "ano": ano, "desde": anos[-1], "inicio": f"{max(inicio, pd.Timestamp(ano, 1, 1)):%d/%m/%Y}" if inicio > pd.Timestamp(ano, 1, 12) else None,
            "ate": f"{d.index[-1]:%d/%m/%Y}", "porAno": por_ano, "media": _n(sum(antes) / len(antes), 1) if antes else None,
            "dias": [{"data": f"{i:%d/%m}", "preco": _n(x.c, 2), "acao": x.pa, "valorIndice": _n(x.ci, 2), "indice": x.pi, "dif": x.dif} for i, x in deste.iterrows()],
            "depois": depois}
