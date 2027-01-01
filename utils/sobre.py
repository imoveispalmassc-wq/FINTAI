"""O que a empresa faz, numa frase, e quanto ela vale na bolsa (01/01/2027, pedido do usuário), no cartão do preço.

A frase sai de `utils/sobre.json`; empresa fora do arquivo fica sem frase. Valor de mercado = todas as ações x preço:
- B3: ações do balanço (CVM), as mesmas do lucro por ação. Com ON e PN, cada uma entra com o seu preço (o Yahoo usa um preço só e dava
  R$ 571 bi pela PETR4 e R$ 607 bi pela PETR3). Unit: a quantidade em units. Desdobramento depois do balanço corrige a quantidade;
- EUA, BDR e as da lista da Ásia: total de ações de todas as classes do Yahoo, que já vem na medida do papel aberto.
Sem a quantidade ou sem o preço de uma das classes, a linha some.
"""
from __future__ import annotations

import datetime as dt
import json
import re
from functools import lru_cache
from pathlib import Path

import utils.lista_asia
from utils.formato import num

ARQUIVO = Path(__file__).with_name("sobre.json")
UNITS_DE_2 = {"SANB11"}            # os dados fixos trazem ON + PN; cada unit tem uma de cada


@lru_cache(maxsize=1)
def _ler() -> dict:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


def _curto(ticker: str) -> str:
    return ticker.removesuffix(".SA")


def frase(ticker: str) -> str | None:
    frases, t = _ler()["frases"], _curto(ticker)
    return frases.get(t) or (frases.get(t[:4]) if ticker.endswith(".SA") or t.startswith("SPCX") else None)


def outra_classe(ticker: str) -> str | None:
    """O outro papel da mesma empresa cujo preço entra na conta (PETR4 -> PETR3.SA)."""
    c = _ler()["classes"].get(ticker[:4]) if ticker.endswith(".SA") else None
    return next((f"{t}.SA" for t in c if t != _curto(ticker)), None) if c and _curto(ticker) in c else None


def _desdobrou(splits, desde: str | None) -> float:
    """Quantas ações cada ação do balanço virou depois dele."""
    try:
        dia, fator = dt.datetime.strptime(desde or "", "%d/%m/%Y").date(), 1.0
    except ValueError:
        return 1.0
    for quando, n in (splits.items() if splits is not None else ()):
        if n and n > 0 and quando.date() > dia:
            fator *= float(n)
    return fator


def _do_balanco(ticker: str) -> bool:
    """B3, menos BDR (final 31 a 39): a quantidade de ações é a da CVM."""
    return ticker.endswith(".SA") and not re.fullmatch(r"[A-Z0-9]{4}3[1-9]", _curto(ticker))


def valor(ticker: str, preco: float | None, info: dict, fixos: dict | None, preco_da_outra: float | None = None, splits=None) -> float | None:
    if not preco:
        return None
    t, d, fixos = _curto(ticker), _ler(), fixos or {}
    if not _do_balanco(ticker):
        if "." in ticker and not ticker.endswith(".SA") and ticker not in utils.lista_asia.ACOES:
            return None            # bolsa com preço em centavos da moeda (Londres): sem a medida certa, não calcula
        acoes = info.get("impliedSharesOutstanding") or info.get("sharesOutstanding")
        return acoes * preco if acoes else None
    if outra_classe(ticker):
        if not preco_da_outra:
            return None
        c = d["classes"][t[:4]]
        return sum(n * (preco if k == t else preco_da_outra) for k, n in c.items()) * _desdobrou(splits, d["acoes_em"])
    acoes, em = (fixos.get("acoes_total"), fixos.get("data_ultimo_balanco")) if fixos.get("acoes_total") else (d["total"].get(t), d["acoes_em"])
    return acoes / (2 if t in UNITS_DE_2 else 1) * preco * _desdobrou(splits, em) if acoes else None


def por_extenso(v: float, moeda: str) -> str:
    """578.411.000.000 -> 'R$ 578 bilhões'; abaixo de 100, uma casa."""
    for tamanho, um, varios in ((1e12, "trilhão", "trilhões"), (1e9, "bilhão", "bilhões"), (1e6, "milhão", "milhões")):
        if v >= tamanho * 0.9995:
            n = v / tamanho
            texto = num(n, 0 if n >= 100 else 1)
            return f"{moeda} {texto.removesuffix(',0')} {um if float(texto.replace('.', '').replace(',', '.')) < 2 else varios}"
    return f"{moeda} {num(v, 0)}"


def montar(ticker: str, moeda: str, preco: float | None, info: dict, fixos: dict | None, preco_da_outra: float | None = None, splits=None) -> dict | None:
    v = valor(ticker, preco, info, fixos, preco_da_outra, splits)
    saida = {"frase": frase(ticker), "valor": por_extenso(v, moeda) if v and v > 0 else None}
    return {**saida, "fonte": "CVM" if _do_balanco(ticker) else "Yahoo"} if any(saida.values()) else None
