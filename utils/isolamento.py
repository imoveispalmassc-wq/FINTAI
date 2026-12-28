"""Isolamento das etapas dos robôs (22/12/2026): uma fonte travada nunca cancela a rodada.

Caso real (19 e 20/12/2026): www.rad.cvm.gov.br sem responder. Cada documento da BBAS3 gastava 6 minutos em
tentativas, o passo do guidance estourou os 30 minutos do job e tudo o que vinha depois (inclusive as datas do
próximo resultado) foi pulado. Três proteções, da menor para a maior:

1. `Disjuntor`: fonte (host) que não responde `FALHAS_SEGUIDAS` vezes seguidas fica de fora no resto da execução -
   as próximas leituras nela falham na hora, sem esperar. Fonte que recusa por excesso de pedidos (429) descansa
   `DESCANSO_S`: insistir renova o bloqueio (28/12/2026: 245 pedidos recusados pela SEC numa rodada).
2. `rodar(segundos, fn)`: limite de tempo de UMA etapa de UM ticker, mesmo que ela esteja presa na rede.
   Estourou: `EtapaTravada` (erro comum), quem chamou registra e segue para o próximo.
3. `timeout-minutes` de cada passo no workflow, para o que nem o limite acima interrompe (código nativo preso).

Toda falha vai para o relatório da rodada (`falha`): log, aviso amarelo do GitHub e o arquivo de `FINTAI_FALHAS`,
de onde `python -m utils.isolamento` monta o resumo no fim, mesmo que um passo tenha morrido no meio."""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import threading
import time
from pathlib import Path

log = logging.getLogger("isolamento")

FALHAS_SEGUIDAS = 3          # sem resposta seguidas até a fonte ficar de fora no resto da execução
DESCANSO_S = 600             # a SEC libera de novo uns 10 minutos depois do último excesso
_REPETE_S = 5                # o alarme repete: se uma biblioteca engolir o primeiro, o próximo interrompe


class _TempoEsgotado(BaseException):
    """BaseException de propósito: os robôs têm muitos `except Exception: continue`, que engoliriam o corte."""


class EtapaTravada(RuntimeError):
    """A etapa passou do limite e foi interrompida."""


class FonteForaDoAr(RuntimeError):
    """Fonte que já não respondeu várias vezes seguidas nesta execução: nem tenta de novo."""


def rodar(segundos: float, fn):
    """Devolve `fn()`; passando de `segundos`, interrompe e levanta EtapaTravada. Não aninhar.
    Só no fio principal de um sistema com SIGALRM (GitHub Actions); fora disso (app no Streamlit), roda sem limite."""
    if segundos <= 0:
        raise EtapaTravada("sem tempo restante na rodada")
    if segundos == float("inf") or not hasattr(signal, "SIGALRM") \
            or threading.current_thread() is not threading.main_thread():
        return fn()

    def _corta(*_):
        raise _TempoEsgotado

    anterior = signal.signal(signal.SIGALRM, _corta)
    try:
        try:
            signal.setitimer(signal.ITIMER_REAL, segundos, _REPETE_S)
            return fn()
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    except _TempoEsgotado:
        raise EtapaTravada(f"passou do limite de {segundos:.0f}s e foi interrompida") from None
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)      # se o corte caiu dentro do finally de cima
        signal.signal(signal.SIGALRM, anterior)


class Disjuntor:
    """Conta, por host, as falhas de conexão seguidas da execução."""

    def __init__(self, limite: int = FALHAS_SEGUIDAS):
        self.limite, self.seguidas, self.fora, self.descanso = limite, {}, set(), {}

    def checar(self, host: str) -> None:
        if host in self.fora:
            raise FonteForaDoAr(f"{host} fora do ar nesta rodada")
        if time.monotonic() < self.descanso.get(host, 0):
            raise FonteForaDoAr(f"{host} recusou por excesso de pedidos: em pausa")

    def recusou(self, host: str, segundos: float | None = None) -> None:
        """429: nenhum pedido a este host até o fim da pausa; depois, tenta normalmente."""
        segundos = segundos or DESCANSO_S
        self.descanso[host] = time.monotonic() + segundos
        falha("todos", "rede", host, f"recusou por excesso de pedidos (429); pausa de {segundos / 60:.0f} min")

    def ok(self, host: str) -> None:
        self.seguidas.pop(host, None)

    def falhou(self, host: str, motivo: str, *, definitivo: bool = False) -> None:
        self.seguidas[host] = self.seguidas.get(host, 0) + 1
        if (definitivo or self.seguidas[host] >= self.limite) and host not in self.fora:
            self.fora.add(host)
            falha("todos", "rede", host, f"sem resposta ({motivo}); fonte pulada no resto deste passo")


# ------------------------------------------------------------ relatório da rodada
_avisadas: set[tuple] = set()


def _anotar(tipo: str, ticker: str, etapa: str, fonte: str, texto: str) -> None:
    arq = os.environ.get("FINTAI_FALHAS")
    if not arq:
        return
    linha = {"tipo": tipo, "ticker": ticker, "etapa": etapa, "fonte": fonte, "texto": texto}
    try:
        with open(arq, "a", encoding="utf-8") as f:       # na hora: sobrevive se o passo morrer depois
            f.write(json.dumps(linha, ensure_ascii=False) + "\n")
    except OSError as e:
        log.warning("relatório da rodada: não gravou (%s)", e.__class__.__name__)


def falha(ticker: str, etapa: str, fonte: str, motivo: object) -> None:
    """Registra uma falha e devolve o controle: quem chama segue para o próximo."""
    if isinstance(motivo, BaseException):
        motivo = f"{motivo.__class__.__name__}: {motivo}"
    texto = " ".join(str(motivo).split())[:200]
    _anotar("falha", ticker, etapa, fonte, texto)
    chave = (ticker, etapa, fonte)
    if chave not in _avisadas:
        _avisadas.add(chave)
        log.warning("  FALHA %s / %s / %s: %s", ticker, etapa, fonte, texto)
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning title=Falha isolada {ticker} ({etapa})::{fonte}: {texto}", flush=True)


def leitura(ticker: str, etapa: str, fonte: str, texto: str) -> None:
    """Registra o que foi lido de uma fonte (prova de que a leitura aconteceu), com ou sem novidade."""
    log.info("  %s %s / %s: %s", etapa, ticker, fonte, texto)
    _anotar("leitura", ticker, etapa, fonte, texto)


def _tabela(itens: list[dict], coluna: str) -> list[str]:
    juntos: dict[tuple, list[str]] = {}
    for i in itens:
        juntos.setdefault((i["ticker"], i["etapa"], i["fonte"]), []).append(i["texto"])
    limpo = lambda s: str(s).replace("|", "/")      # noqa: E731
    return [f"| Ticker | Etapa | Fonte | {coluna} |", "|---|---|---|---|",
            *(f"| {limpo(t)} | {limpo(e)} | {limpo(f)} | {limpo(x[-1])}{f' ({len(x)} vezes)' if len(x) > 1 else ''} |"
              for (t, e, f), x in juntos.items())]


def relatorio(arq: str | Path | None, passos: dict[str, str] | None = None) -> str:
    """Resumo da rodada em markdown, a partir do arquivo de falhas e do resultado de cada passo."""
    itens = []
    try:
        for linha in Path(arq or "").read_text(encoding="utf-8").splitlines():
            try:
                itens.append(json.loads(linha))
            except json.JSONDecodeError:
                continue                            # linha cortada no meio por um passo interrompido
    except OSError:
        pass
    falhas = [i for i in itens if i["tipo"] == "falha"]
    leituras = [i for i in itens if i["tipo"] == "leitura"]
    linhas = ["## Relatório da rodada", ""]
    if passos:
        linhas += ["| Passo | Resultado |", "|---|---|", *(f"| {n} | {r or 'não rodou'} |" for n, r in passos.items()), ""]
    linhas += ["### Falhas isoladas (a rodada continuou)", "", *(_tabela(falhas, "Motivo") if falhas else ["Nenhuma."])]
    if leituras:
        linhas += ["", "### Datas do próximo resultado: o que foi lido", "", *_tabela(leituras, "Leitura")]
    return "\n".join(linhas) + "\n"


def gravar_texto(arq: Path, texto: str) -> None:
    """Grava inteiro ou não grava: um passo interrompido no meio nunca deixa arquivo pela metade."""
    tmp = arq.with_name(arq.name + ".tmp")
    tmp.write_text(texto, encoding="utf-8")
    os.replace(tmp, arq)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Relatório da rodada; sai com 1 se algum passo não terminou bem")
    p.add_argument("--falhas", default=os.environ.get("FINTAI_FALHAS", ""))
    p.add_argument("--saida", default=os.environ.get("GITHUB_STEP_SUMMARY", ""))
    p.add_argument("--passo", action="append", default=[], metavar="NOME=RESULTADO")
    a = p.parse_args(argv)
    passos = dict(x.rsplit("=", 1) for x in a.passo)
    texto = relatorio(a.falhas, passos)
    print(texto)
    if a.saida:
        with open(a.saida, "a", encoding="utf-8") as f:
            f.write(texto)
    return 1 if any(r not in ("success", "skipped") for r in passos.values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
