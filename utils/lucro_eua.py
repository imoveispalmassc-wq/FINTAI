"""Lucro por ação oficial (SEC, 12 meses) das ações dos EUA que o robô de guidance não lê (24/12/2026).

Caso real (print do usuário, 23/12/2026): P/L vazio no Comparativo em AMD, QCOM, DELL... O contábil só era lido dentro
do robô de guidance, que na lista ampliada pega quem divulgou nos últimos dias; fora disso a tela dependia do Yahoo.
Aqui a leitura é só do índice gratuito da SEC (mesmo cálculo: `fetch_guidance.contabil_eua`), sem chamada paga.

Quem entra: ações dos EUA de `guidance_tickers.json` + `lucro_eua_tickers.json` (só lucro, sem guidance). Ordem:
1. sem registro bom; 2. último trimestre velho o bastante para já existir outro (`DIAS_TRIMESTRE_NOVO`); 3. registro bom sem a comparação
com o ano anterior (`CAMPOS_COMPARACAO`; ORCL, UNH, 24/12/2026): só completa o campo que falta, nada gravado muda.
Trimestre já divulgado e ainda sem 10-Q/10-K entra pelo comunicado (`lucro_do_comunicado`), marcado com `do_comunicado`; o balanço o substitui.
Só entra leitura completa e em dia (`DIAS_VENCIDO`); registro bom só muda quando aparece trimestre mais novo.
Grava em `contabil_sec.json` da pasta de trabalho; quem publica é o PR do TTM (nunca direto na main).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import re

from utils import fetch_guidance as fg
from utils import isolamento
from utils.base_acoes import ENTRE_TRIMESTRES
from utils.lotes import Prazo

log = logging.getLogger("lucro_eua")

ARQ_LISTA = fg.RAIZ / "utils" / "lucro_eua_tickers.json"
DIAS_TRIMESTRE_NOVO = 100      # fim do último trimestre + 1 trimestre + ~10 dias: os primeiros comunicados (bancos, em janeiro)
DIAS_VENCIDO = 140             # depois disso o 10-Q seguinte já saiu: a leitura está atrasada, não entra (CEG, 24/12/2026)
CAMPOS_COMPARACAO = (*fg.CAMPOS_ANO_ANTES, "receita_trimestres", "lucro_limpo", "lucro_12m_total")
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
    velhos += [t for t in tickers if t in bom and t not in velhos and tabela[t].get("do_comunicado")]      # troca pelo 10-Q/10-K
    faltando = [t for t in tickers if t in bom and t not in velhos and _faltam(tabela[t])]
    return [t for t in tickers if t not in bom] + velhos + faltando


def _faltam(registro: dict) -> list[str]:
    return [c for c in CAMPOS_COMPARACAO if not registro.get(c)]


def completar(ticker: str, atual: dict | None, novo: dict) -> list[str]:
    """Grava só os campos de comparação que faltam. A leitura tem de ser da mesma janela e do mesmo LPA; senão, nada."""
    if (atual or {}).get("status") != "ok":
        return []
    if novo.get("status") == "ok":
        origem = novo if _fim(novo) == _fim(atual) and fg._mesmo_lpa(atual, novo, "lpa_12m") else {}
    else:
        origem = novo.get("completar") or {}
    campos = [c for c in _faltam(atual) if origem.get(c)]
    if campos:
        tabela = fg._ler_json(fg.ARQ_CONTABIL, {})
        tabela[ticker] = {**tabela[ticker], **{c: origem[c] for c in campos}}
        if "receita_trimestres" in campos and origem.get("receita_fonte"):
            tabela[ticker]["receita_fonte"] = origem["receita_fonte"]
        fg.ARQ_CONTABIL.write_text(json.dumps(dict(sorted(tabela.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return campos


def _novidade(atual: dict | None, novo: dict, hoje: dt.date) -> bool:
    fim = _fim(novo)
    if novo.get("status") != "ok" or fim is None or (hoje - fim).days > DIAS_VENCIDO:
        return False
    if (atual or {}).get("status") != "ok" or _fim(atual) is None or fim > _fim(atual):
        return True
    return fim == _fim(atual) and bool(atual.get("do_comunicado")) and not novo.get("do_comunicado")      # saiu o 10-Q/10-K


def saiu_documento(ticker: str, atual: dict | None, hoje: dt.date) -> bool:
    """Só o índice da SEC, sem abrir nada: há resultado (8-K 2.02) ou balanço depois do último trimestre gravado?
    Registro que já é do comunicado espera só o balanço. Sem índice, responde que sim: a leitura completa decide."""
    if (atual or {}).get("status") != "ok" or not _fim(atual):
        return True
    cab = fg.cabecalho_sec()
    empresa = fg.cik_do_ticker(ticker, cab)
    if not empresa:
        return True
    comunicado = atual.get("do_comunicado")
    desde = _fim(atual) + dt.timedelta(days=5 if comunicado else ENTRE_TRIMESTRES[0])
    rec = fg.submissions_sec(empresa[0], cab).get("filings", {}).get("recent", {})
    itens = rec.get("items") or [""] * len(rec.get("form", []))
    return any(f in ("10-Q", "10-K", "6-K", "20-F") or (f == "8-K" and "2.02" in (i or "") and not comunicado)
               for f, d, i in zip(rec.get("form", []), rec.get("filingDate", []), itens) if (fg._data(d) or dt.date.min) >= desde)


def atualizar(hoje: dt.date | None = None, *, buscar=None, porta=None, prazo: Prazo | None = None) -> dict[str, dict]:
    """Lê e grava; devolve o que foi lido. Falha de rede não grava nada (a ação volta na próxima rodada)."""
    hoje = hoje or dt.date.today()
    buscar, porta, prazo = buscar or fg.contabil_eua, porta or (None if buscar else saiu_documento), prazo or Prazo(PRAZO_MIN)
    if buscar is fg.contabil_eua and not fg.cabecalho_sec():
        log.warning("lucro EUA: sem SEC_CONTACT_EMAIL (Secret do GitHub): pulado")
        return {}
    tabela = fg._ler_json(fg.ARQ_CONTABIL, {})
    fila, lidos, sem_novidade = na_ordem(acompanhados(), tabela, hoje), {}, 0
    for n, t in enumerate(fila):
        if prazo.esgotado():
            log.info("lucro EUA: prazo esgotado, %d ação(ões) ficam para a próxima rodada", len(fila) - n)
            break
        try:
            # registro completo só é relido se a SEC recebeu documento novo: em janeiro são dezenas de ações esperando o resultado
            if porta and not _faltam(tabela.get(t) or {}) and not isolamento.rodar(min(fg.LIMITE_CONTABIL_EUA_S, prazo.restante()),
                                                                                   lambda t=t: porta(t, tabela.get(t), hoje)):
                sem_novidade += 1
                continue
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
        elif campos := completar(t, tabela.get(t), c):
            log.info("  %s: completou %s", t, ", ".join(campos))
    log.info("lucro EUA: %d lida(s), %d completa(s), %d sem documento novo na SEC", len(lidos), sum(c.get("status") == "ok" for c in lidos.values()), sem_novidade)
    return lidos


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    with fg.cache_da_execucao():
        atualizar()
