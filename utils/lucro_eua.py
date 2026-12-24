"""Lucro por ação oficial (SEC, 12 meses) das ações dos EUA que o robô de guidance não lê (24/12/2026).

Caso real (print do usuário, 23/12/2026): P/L vazio no Comparativo em AMD, QCOM, DELL... O contábil só era lido dentro
do robô de guidance, que na lista ampliada pega quem divulgou nos últimos dias; fora disso a tela dependia do Yahoo.
Aqui a leitura é só do índice gratuito da SEC (mesmo cálculo: `fetch_guidance.contabil_eua`), sem chamada paga.

Quem entra: ações dos EUA de `guidance_tickers.json` + `lucro_eua_tickers.json` (só lucro, sem guidance). Ordem:
1. sem registro bom; 2. último trimestre velho o bastante para já existir outro (`DIAS_TRIMESTRE_NOVO`).
Só entra leitura completa e em dia (`DIAS_VENCIDO`); registro bom só muda quando aparece trimestre mais novo.
Grava em `contabil_sec.json` da pasta de trabalho; quem publica é o PR do TTM (nunca direto na main).
"""
from __future__ import annotations

import datetime as dt
import logging
import re

from utils import fetch_guidance as fg
from utils import isolamento
from utils.lotes import Prazo

log = logging.getLogger("lucro_eua")

ARQ_LISTA = fg.RAIZ / "utils" / "lucro_eua_tickers.json"
DIAS_TRIMESTRE_NOVO = 110      # fim do último trimestre + 1 trimestre + ~20 dias até o próximo balanço
DIAS_VENCIDO = 140             # depois disso o 10-Q seguinte já saiu: a leitura está atrasada, não entra (CEG, 24/12/2026)
PRAZO_MIN = 9                  # o passo do workflow tem 12


def acompanhados() -> list[str]:
    todos = {str(t).strip().upper() for t in [*fg._ler_json(fg.ARQ_TICKERS, []), *fg._ler_json(ARQ_LISTA, [])]}
    return sorted(t for t in todos if not re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", t))


def _fim(registro: dict | None) -> dt.date | None:
    ultimo = ((registro or {}).get("trimestres") or [{}])[-1]
    return fg._data(ultimo["fim"]) if ultimo.get("fim") else None


def na_ordem(tickers: list[str], tabela: dict, hoje: dt.date) -> list[str]:
    bom = {t for t in tickers if (tabela.get(t) or {}).get("status") == "ok"}
    velhos = [t for t in tickers if t in bom and (_fim(tabela[t]) is None or (hoje - _fim(tabela[t])).days > DIAS_TRIMESTRE_NOVO)]
    return [t for t in tickers if t not in bom] + velhos


def _novidade(atual: dict | None, novo: dict, hoje: dt.date) -> bool:
    fim = _fim(novo)
    if novo.get("status") != "ok" or fim is None or (hoje - fim).days > DIAS_VENCIDO:
        return False
    return (atual or {}).get("status") != "ok" or _fim(atual) is None or fim > _fim(atual)


def atualizar(hoje: dt.date | None = None, *, buscar=None, prazo: Prazo | None = None) -> dict[str, dict]:
    """Lê e grava; devolve o que foi lido. Falha de rede não grava nada (a ação volta na próxima rodada)."""
    hoje = hoje or dt.date.today()
    buscar, prazo = buscar or fg.contabil_eua, prazo or Prazo(PRAZO_MIN)
    if buscar is fg.contabil_eua and not fg.cabecalho_sec():
        log.warning("lucro EUA: sem SEC_CONTACT_EMAIL (Secret do GitHub): pulado")
        return {}
    tabela = fg._ler_json(fg.ARQ_CONTABIL, {})
    fila, lidos = na_ordem(acompanhados(), tabela, hoje), {}
    for n, t in enumerate(fila):
        if prazo.esgotado():
            log.info("lucro EUA: prazo esgotado, %d ação(ões) ficam para a próxima rodada", len(fila) - n)
            break
        try:
            c = isolamento.rodar(min(fg.LIMITE_CONTABIL_EUA_S, prazo.restante()),
                                 lambda t=t: buscar(t, hoje, anterior=tabela.get(t)))
        except Exception as e:  # noqa: BLE001
            isolamento.falha(t, "lucro 12 meses", "SEC", e)
            continue
        ultimo = (c.get("trimestres") or [{}])[-1].get("fim")
        log.info("  %s: %s", t, f"{c.get('lpa_12m')} (até {ultimo})" if c.get("status") == "ok" else c.get("motivo"))
        lidos[t] = c
        if _novidade(tabela.get(t), c, hoje):
            fg.aplicar_contabil([{"ticker": t, "contabil": c}])      # uma a uma: o que já leu sobrevive a um corte
    log.info("lucro EUA: %d lida(s), %d completa(s)", len(lidos), sum(c.get("status") == "ok" for c in lidos.values()))
    return lidos


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with fg.cache_da_execucao():
        atualizar()
