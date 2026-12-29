"""Últimos dados prontos de cada ação, na memória do servidor: a tela abre com eles e se atualiza em seguida.

Pedido do usuário, 24/12/2026 (o app refazia tudo a cada abertura). Regras:
- só valem no MESMO pregão em que foram feitos: abriu um pregão novo, o app espera os dados novos, como antes;
- só para a B3, as bolsas dos EUA e as da lista Ásia, cujo horário de abertura está aqui; nas demais, nunca;
- mudou a versão do app, não valem mais;
- dado de reserva (Yahoo fora do ar) nunca entra no lugar de um bom.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import pickle
import threading
from zoneinfo import ZoneInfo

RECENTE = dt.timedelta(seconds=90)      # mais novo que isto: usa sem refazer (a cotação viva já renova o preço a cada 60 s)
MAXIMO = 120                            # ações guardadas (as 2 listas FINTAI cheias e mais 2 de pessoas); passou disso, sai a mais antiga
ABRE = {"America/New_York": dt.time(9, 30), "America/Sao_Paulo": dt.time(10, 0),
        "Asia/Tokyo": dt.time(9, 0), "Asia/Seoul": dt.time(9, 0), "Asia/Taipei": dt.time(9, 0), "Asia/Hong_Kong": dt.time(9, 30)}
ASIA = {".T": "Asia/Tokyo", ".KS": "Asia/Seoul", ".TW": "Asia/Taipei", ".HK": "Asia/Hong_Kong"}


def fuso_da_bolsa(ticker: str) -> str | None:
    t = ticker.upper()
    if t.endswith(".SA"):
        return "America/Sao_Paulo"
    for sufixo, fuso in ASIA.items():
        if t.endswith(sufixo):
            return fuso
    return None if "." in t or "^" in t or "=" in t else "America/New_York"


def pregao(ticker: str, agora: dt.datetime) -> dt.date | None:
    """Dia do último pregão que já abriu naquele momento (fim de semana conta como a sexta). Feriado conta como dia de pregão:
    o pior que acontece é refazer os dados uma vez a mais."""
    fuso = fuso_da_bolsa(ticker)
    if not fuso:
        return None
    local = agora.astimezone(ZoneInfo(fuso))
    dia = local.date() if local.time() >= ABRE[fuso] else local.date() - dt.timedelta(days=1)
    while dia.weekday() >= 5:
        dia -= dt.timedelta(days=1)
    return dia


class Guardados:
    def __init__(self, maximo: int = MAXIMO):
        self._itens: dict[str, tuple[dt.datetime, str, bytes]] = {}
        self._andamento: dict[str, object] = {}
        self._maximo, self._trava, self._listas_abrindo = maximo, threading.Lock(), 0

    def guardar(self, ticker: str, versao: str, dados: dict, agora: dt.datetime) -> None:
        if dados.get("soBiblioteca") or not fuso_da_bolsa(ticker):
            return
        pacote = pickle.dumps(dados)            # cópia fechada: uma tela nunca mexe nos dados da outra
        with self._trava:
            self._itens.pop(ticker, None)
            self._itens[ticker] = (agora, versao, pacote)
            while len(self._itens) > self._maximo:
                self._itens.pop(next(iter(self._itens)))

    def ler(self, ticker: str, versao: str, agora: dt.datetime) -> tuple[dict, dt.datetime] | None:
        """(dados, quando foram feitos), ou None se não há nada que sirva agora."""
        item = self._itens.get(ticker)
        if not item or item[1] != versao or pregao(ticker, item[0]) != pregao(ticker, agora):
            return None
        return pickle.loads(item[2]), item[0]

    def refazer(self, ticker: str, versao: str, fila, funcao):
        """Refaz em segundo plano, uma vez só por ação, mesmo que várias pessoas abram ao mesmo tempo."""
        with self._trava:
            f = self._andamento.get((ticker, versao))
            if f is None or f.done():
                f = self._andamento[(ticker, versao)] = fila.submit(funcao, ticker)
            return f

    @contextlib.contextmanager
    def na_tela(self):
        """Enquanto uma lista abre na tela de alguém, a preparação em segundo plano espera (`ocupado`)."""
        with self._trava:
            self._listas_abrindo += 1
        try:
            yield
        finally:
            with self._trava:
                self._listas_abrindo -= 1

    def ocupado(self) -> bool:
        """Há ação de alguém sendo refeita, ou lista sendo aberta, agora?"""
        with self._trava:
            return self._listas_abrindo > 0 or any(not f.done() for f in self._andamento.values())


def mudou(antes: dict, depois: dict) -> bool:
    """Algum dado da tela mudou? A hora da leitura sozinha não conta."""
    limpo = lambda d: json.dumps({k: v for k, v in d.items() if k != "atualizado"}, sort_keys=True, default=str)      # noqa: E731
    return limpo(antes) != limpo(depois)
