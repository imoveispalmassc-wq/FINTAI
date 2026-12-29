"""Preço em outra escala com documento oficial (29/12/2026, pedido do usuário): empresa antiga que mudou o lote da cotação ou agrupou ações
sem o Yahoo corrigir os preços de antes (AZUL3, RAIZ55). `utils/escala_preco.json` guarda o fator, a conta, a fonte e o link. Salto sem
documento aqui continua cortado por `calculos.cortar_outra_escala`: o fator nunca é adivinhado."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd

ARQUIVO = Path(__file__).with_name("escala_preco.json")
PRECOS = ["Open", "High", "Low", "Close", "Adj Close"]


@lru_cache(maxsize=1)
def registros() -> dict[str, dict]:
    try:
        return json.loads(ARQUIVO.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _do(ticker: str | None) -> dict:
    return registros().get((ticker or "").upper().removesuffix(".SA"), {})


def acoes_por_cotacao(ticker: str | None) -> int:
    """De quantas ações é o preço da tela: 1 em quase todas, 100 na RAIZ55."""
    return int(_do(ticker).get("acoes_por_cotacao") or 1)


def corrigir(hist: pd.DataFrame, ticker: str) -> pd.DataFrame:
    """Histórico com os trechos antigos na escala de hoje. Do trecho mais novo para o mais antigo, e só se a conta APROXIMA o trecho do pregão
    seguinte: se um dia o Yahoo corrigir os preços, nada é multiplicado de novo."""
    reg = _do(ticker)
    if not reg or hist is None or hist.empty or "Close" not in hist:
        return hist
    dia = pd.Series([i.date().isoformat() for i in hist.index], index=hist.index)
    fica = dia >= reg.get("comeca_em", "")
    if fora := reg.get("fora"):
        fica &= ~dia.between(fora["de"], fora["ate"])
    hist, dia = hist[fica].copy(), dia[fica]
    colunas = [c for c in PRECOS if c in hist]
    for t in reg.get("trechos", []):
        trecho = dia.between(t["de"], t["ate"])
        antes, depois = hist.loc[trecho, "Close"].dropna(), hist.loc[dia > t["ate"], "Close"].dropna()
        if antes.empty or depois.empty:
            continue
        salto = np.log(depois.iloc[0] / antes.iloc[-1])
        if abs(salto - np.log(t["vezes"])) < abs(salto):
            hist[colunas] = hist[colunas].astype(float)
            hist.loc[trecho, colunas] *= t["vezes"]
    if "Dividends" in hist and acoes_por_cotacao(ticker) > 1:
        hist["Dividends"] = hist["Dividends"] * acoes_por_cotacao(ticker)      # o provento é por ação; o preço, pelo lote
    return hist
