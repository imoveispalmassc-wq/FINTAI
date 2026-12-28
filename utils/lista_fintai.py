"""Listas FINTAI EUA e FINTAI Brasil (28/12/2026, pedido do usuário): até 20 ações de cada país, as que passam em mais etapas do Estudo dele.
São separadas porque a regra do Estudo não é a mesma nos dois (`tela.estudo.modulos`).

Critérios (28/12/2026, pedido do usuário): 1) bolsa principal (NYSE, Nasdaq ou B3); 2) liquidez, porque sem ela não se consegue vender: pelo menos
100 milhões por dia, em dólar ou em real, na mediana de 60 pregões; 3) passar no Crescimento. Ordem: mais etapas, sem ressalva, fora de alerta e, no
empate, a mais negociada (a distância até a Faixa inferior deixava ações como MU de fora por não terem caído).

Quem monta é o robô do registro diário (`utils/registro_estudo.py`), que grava em `estudo/lista.json` no ramo `dados-estudo`. A tela só lê os tickers: preço, etapas e tudo o mais ela calcula na hora."""
from __future__ import annotations

import datetime as dt
import json
import statistics
import urllib.request
from pathlib import Path

URL = "https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/dados-estudo/estudo/lista.json"
PAISES = {"eua": "EUA", "brasil": "Brasil"}
POR_PAIS = 20       # o mesmo limite de ações abertas do app
GIRO_MINIMO = 100e6     # por dia, na moeda da ação
PREGOES = 60
BOLSAS = ("NYSE", "Nasdaq", "São Paulo")       # nomes do Yahoo; "NasdaqGS" e afins contam, balcão (OTC) não
VALIDADE = 10       # dias: com o robô parado, a lista velha some em vez de passar por atual


def _cik() -> dict:
    return json.loads((Path(__file__).parent / "empresas_codigos.json").read_text(encoding="utf-8"))["sec"]


def _empresa(ticker: str, cik: dict) -> str:
    """Ações da mesma empresa: mesma raiz na B3 (BBDC3 e BBDC4), mesmo CIK nos EUA."""
    return ticker[:4] if ticker.endswith(".SA") else (cik.get(ticker) or {}).get("cik") or ticker


def giro(p: dict) -> float | None:
    """Quanto a ação negocia por dia (preço x quantidade), na mediana dos últimos 60 pregões: um dia fora do normal não muda a conta."""
    s = (p.get("series") or {}).get("1a") or {}
    dias = [c * v for c, v in zip(s.get("c") or [], s.get("v") or []) if c is not None and v is not None][-PREGOES:]
    return statistics.median(dias) if len(dias) == PREGOES else None


def negociavel(a: dict) -> bool:
    return (a.get("bolsa") or "").startswith(BOLSAS) and (a.get("giro") or 0) >= GIRO_MINIMO


def montar(avaliadas: list[dict]) -> dict:
    """`avaliadas`: ticker, pregao, passa, ordem (chave_de_ordem), bolsa e giro. Só entra quem passou na 1ª etapa, Crescimento
    (o funil para nela, então `passa` 0 = reprovada ou sem dado nela), uma ação por empresa; se
    sobrar vaga, a lista fica menor, nunca completa com reprovada."""
    lista, cik = {}, _cik()
    for pais in PAISES:
        do_pais = [a for a in avaliadas if a["ticker"].endswith(".SA") == (pais == "brasil")]
        escolhidas, empresas = [], set()
        for a in sorted(do_pais, key=lambda a: (a["ordem"][:4], -(a.get("giro") or 0), a["ticker"])):
            if a["passa"] < 1 or not negociavel(a) or len(escolhidas) == POR_PAIS or (empresa := _empresa(a["ticker"], cik)) in empresas:
                continue
            escolhidas.append(a["ticker"])
            empresas.add(empresa)
        if escolhidas:
            lista[pais] = {"pregao": max(a["pregao"] for a in do_pais), "tickers": escolhidas}
    return lista


def conferir(lista, hoje: dt.date) -> dict:
    """{"eua": {"tickers", "pregao"}, "brasil": {...}}, só com as listas boas: formato estranho ou velha, o botão daquele país não aparece."""
    boas = {}
    for pais in PAISES:
        try:
            tickers, pregao = list(dict.fromkeys(lista[pais]["tickers"]))[:POR_PAIS], dt.date.fromisoformat(lista[pais]["pregao"])
            certos = all(isinstance(t, str) and t and t.endswith(".SA") == (pais == "brasil") for t in tickers)
        except (KeyError, TypeError, ValueError):
            continue
        if tickers and certos and (hoje - pregao).days <= VALIDADE:
            boas[pais] = {"tickers": tickers, "pregao": pregao}
    return boas


def baixar(espera: float = 3) -> dict:
    try:
        with urllib.request.urlopen(URL, timeout=espera) as r:
            return conferir(json.loads(r.read(20_000)), dt.date.today())
    except (OSError, ValueError):
        return {}
