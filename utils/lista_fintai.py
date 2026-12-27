"""Lista FINTAI (27/12/2026, pedido do usuário): até 10 ações dos EUA e 10 do Brasil que passam em mais etapas do Estudo.

Quem monta é o robô do registro diário (`utils/registro_estudo.py`), com a MESMA ordem do toque em "Ticker" (`tela.estudo.chave_de_ordem`), e
grava em `estudo/lista.json` no ramo `dados-estudo`. A tela só lê os tickers: preço, etapas e tudo o mais ela calcula na hora."""
from __future__ import annotations

import datetime as dt
import json
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/dados-estudo/estudo/lista.json"
POR_PAIS = 10
VALIDADE = 10       # dias: com o robô parado, a lista velha some em vez de passar por atual


def _cik() -> dict:
    return json.loads((Path(__file__).parent / "empresas_codigos.json").read_text(encoding="utf-8"))["sec"]


def _empresa(ticker: str, cik: dict) -> str:
    """Ações da mesma empresa: mesma raiz na B3 (BBDC3 e BBDC4), mesmo CIK nos EUA."""
    return ticker[:4] if ticker.endswith(".SA") else (cik.get(ticker) or {}).get("cik") or ticker


def montar(avaliadas: list[dict]) -> dict:
    """`avaliadas`: ticker, pregao, passa e ordem (chave_de_ordem). Só entra quem passou na 1ª etapa, Crescimento
    (o funil para nela, então `passa` 0 = reprovada ou sem dado nela), uma ação por empresa; se
    sobrar vaga, a lista fica menor, nunca completa com reprovada."""
    lista, cik = {}, _cik()
    for pais, da_b3 in (("eua", False), ("brasil", True)):
        do_pais = [a for a in avaliadas if a["ticker"].endswith(".SA") == da_b3]
        escolhidas, empresas = [], set()
        for a in sorted(do_pais, key=lambda a: (a["ordem"], a["ticker"])):
            if a["passa"] < 1 or len(escolhidas) == POR_PAIS or (empresa := _empresa(a["ticker"], cik)) in empresas:
                continue
            escolhidas.append(a["ticker"])
            empresas.add(empresa)
        if escolhidas:
            lista[pais] = {"pregao": max(a["pregao"] for a in do_pais), "tickers": escolhidas}
    return lista


def conferir(lista, hoje: dt.date) -> dict | None:
    """{"tickers", "eua", "brasil", "pregao"} ou None (formato estranho, faltando um país ou velha): sem lista boa, o botão não aparece."""
    try:
        paises = [lista[p] for p in ("eua", "brasil")]
        pregao = min(dt.date.fromisoformat(p["pregao"]) for p in paises)
        eua, brasil = (p["tickers"][:POR_PAIS] for p in paises)
        certos = all(isinstance(t, str) and t for t in eua + brasil) and all(t.endswith(".SA") for t in brasil)
    except (KeyError, TypeError, ValueError):
        return None
    if not (eua and brasil and certos) or (hoje - pregao).days > VALIDADE:
        return None
    return {"tickers": list(dict.fromkeys(eua + brasil)), "eua": len(eua), "brasil": len(brasil), "pregao": pregao}


def baixar(espera: float = 3) -> dict | None:
    try:
        with urllib.request.urlopen(URL, timeout=espera) as r:
            return conferir(json.loads(r.read(20_000)), dt.date.today())
    except (OSError, ValueError):
        return None
