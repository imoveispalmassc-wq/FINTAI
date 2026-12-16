"""Execução em lotes dos robôs diários (pedido do usuário em 16/12/2026, depois da lista ampliada).

Com a lista ampliada (utils/empresas_codigos.json), `guidance_tickers.json` passou de 19 para 177
tickers. Para nenhum robô estourar o tempo do job nem a conta das APIs pagas, todos seguem a mesma
regra, centralizada aqui:

1. **Atuais primeiro, sem limite novo**: ticker que NÃO entrou pela lista ampliada (sem `desde`)
   roda sempre, na ordem de antes, antes de qualquer ticker novo - para eles nada muda.
2. **Lote de novos**: ticker com `desde` entra numa fatia por dia (`FINTAI_LOTE_NOVOS`, padrão 20), em
   rodízio pela data - sem estado guardado entre execuções; com 158 novos, cada um volta a cada ~8 dias.
3. **Teto pago**: chamada paga (API do Claude, Perplexity) de ticker NOVO só acontece enquanto houver
   saldo (`FINTAI_TETO_PAGO`, padrão por robô). Atuais são contados mas nunca bloqueados.
4. **Prazo / salvar parcial**: passado o prazo do robô (`FINTAI_PRAZO_MIN`, padrão por robô, abaixo
   do timeout do job), nenhum ticker novo começa; o robô termina normalmente e grava o que já fez. O
   que ficou de fora volta no próximo lote, sem perder nada do que já foi gravado.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import time
from pathlib import Path

log = logging.getLogger("lotes")

ARQ_CODIGOS = Path(__file__).resolve().parent / "empresas_codigos.json"
LOTE_PADRAO = 20


def _inteiro_env(nome: str, padrao: int) -> int:
    try:
        return max(0, int(os.environ.get(nome, "") or padrao))
    except ValueError:
        return padrao


def novos_da_lista(caminho: Path = ARQ_CODIGOS) -> set[str]:
    """Tickers que entraram pela lista ampliada (têm `desde`)."""
    try:
        codigos = json.loads(caminho.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()
    return {t.strip().upper() for grupo in ("sec", "cvm") for t, r in (codigos.get(grupo) or {}).items()
            if (r or {}).get("desde")}


def lote_do_dia(novos: list[str], hoje: dt.date, tamanho: int) -> list[str]:
    """Fatia de `tamanho` tickers novos para `hoje`, em rodízio pela data (mesma fatia em todos os
    robôs no mesmo dia; dias seguidos pegam fatias seguidas e dão a volta na lista)."""
    if not novos or tamanho <= 0:
        return []
    if tamanho >= len(novos):
        return list(novos)
    inicio = (hoje.toordinal() * tamanho) % len(novos)
    return [novos[(inicio + i) % len(novos)] for i in range(tamanho)]


def ordem_de_execucao(tickers: list[str], hoje: dt.date, *, novos: set[str] | None = None,
                      tamanho: int | None = None) -> tuple[list[str], set[str]]:
    """(ordem, novos_do_lote): todos os atuais na ordem original, depois o lote de novos do dia.
    Ticker novo fora do lote não entra hoje."""
    novos = novos_da_lista() if novos is None else {n.upper() for n in novos}
    tamanho = _inteiro_env("FINTAI_LOTE_NOVOS", LOTE_PADRAO) if tamanho is None else tamanho
    atuais = [t for t in tickers if t.upper() not in novos]
    lote = lote_do_dia([t for t in tickers if t.upper() in novos], hoje, tamanho)
    if len(lote) < sum(1 for t in tickers if t.upper() in novos):
        log.info("lotes: %d atuais + %d de %d novos hoje", len(atuais), len(lote),
                 sum(1 for t in tickers if t.upper() in novos))
    return atuais + lote, {t.upper() for t in lote}


class Prazo:
    """Relógio do robô: depois de `minutos`, `esgotado()` vira True (0 = sem prazo)."""

    def __init__(self, minutos: float, *, relogio=time.monotonic):
        self.relogio = relogio
        self.fim = relogio() + minutos * 60 if minutos > 0 else None

    def esgotado(self) -> bool:
        return self.fim is not None and self.relogio() >= self.fim

    @classmethod
    def do_ambiente(cls, padrao_min: float, **kw) -> Prazo:
        return cls(_inteiro_env("FINTAI_PRAZO_MIN", int(padrao_min)), **kw)


class TetoPago:
    """Saldo de chamadas pagas da execução. `pode(novo)` diz se UMA chamada pode acontecer:
    atual sempre pode (só é contado); novo só com saldo. `usar(n)` desconta n chamadas."""

    def __init__(self, maximo: int):
        self.maximo, self.usadas = maximo, 0

    def pode(self, novo: bool, n: int = 1) -> bool:
        return (not novo) or self.usadas + n <= self.maximo

    def usar(self, n: int = 1) -> None:
        self.usadas += n

    @classmethod
    def do_ambiente(cls, padrao: int) -> TetoPago:
        return cls(_inteiro_env("FINTAI_TETO_PAGO", padrao))
