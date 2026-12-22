"""Checagem barata de documento novo (pedido do usuário em 16/12/2026).

Antes de qualquer chamada paga (API do Claude, Perplexity), os robôs olham, para TODOS os tickers novos
da lista ampliada, se a empresa entregou documento de resultado/guidance nos últimos dias - só no
índice gratuito de cada fonte, sem abrir documento nenhum:

- **SEC**: `submissions/CIK##########.json` (1 pedido pequeno por empresa). Conta 8-K com item 2.02
  (resultado), 7.01 ou 8.01 (comunicado - os mesmos itens que o robô de guidance lê), 6-K, 10-Q,
  10-K, 20-F e 40-F.
- **CVM**: o arquivo IPE do ano (1 download para TODAS as empresas, com o cache da execução) filtrado
  pelo CNPJ e pelas mesmas palavras de resultado/projeção do robô de guidance.

Só quem divulgou na janela (`FINTAI_JANELA_DOC_DIAS`, padrão 4 dias - cobre fim de semana e um dia
de robô parado) entra no processamento pago. Erro na checagem de um ticker = "não checado": ele não é
processado hoje e aparece no log (nunca vira "divulgou" por engano). Tickers atuais não passam por
aqui: continuam com prioridade e o comportamento de sempre (utils/lotes.py).
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import re

from utils import isolamento
from utils.lotes import Prazo

log = logging.getLogger("checagem")

JANELA_PADRAO_DIAS = 4
LIMITE_CHECAGEM_S = 120      # por ticker (o 1º da B3 baixa os arquivos do ano da CVM para todos)
PRAZO_CHECAGEM_MIN = 5       # todos os tickers juntos (normal: menos de 1 min)
FORMS_SEC_RESULTADO = ("6-K", "10-Q", "10-K", "20-F", "40-F", "10-Q/A", "10-K/A", "20-F/A", "40-F/A")
ITENS_8K = ("2.02", "7.01", "8.01")
B3 = re.compile(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}")


def janela_dias() -> int:
    try:
        return max(1, int(os.environ.get("FINTAI_JANELA_DOC_DIAS", "") or JANELA_PADRAO_DIAS))
    except ValueError:
        return JANELA_PADRAO_DIAS


def filtrar_sec(submissions: dict, desde: dt.date) -> list[dict]:
    """Envios de resultado/guidance com data >= `desde`, do índice `submissions` da SEC."""
    rec = (submissions or {}).get("filings", {}).get("recent", {})
    n = len(rec.get("form", []))
    itens = rec.get("items") or [""] * n
    saida = []
    for i in range(n):
        form, data = rec["form"][i], rec.get("filingDate", [""] * n)[i]
        try:
            quando = dt.date.fromisoformat(data[:10])
        except (TypeError, ValueError):
            continue
        if quando < desde:
            continue
        if form == "8-K":
            if not any(x in (itens[i] or "") for x in ITENS_8K):
                continue
        elif form not in FORMS_SEC_RESULTADO:
            continue
        saida.append({"fonte": "SEC", "form": form, "data": quando.isoformat(),
                      "acc": (rec.get("accessionNumber") or [""] * n)[i]})
    return saida


def filtrar_cvm(documentos: list[dict], desde: dt.date) -> list[dict]:
    """Documentos IPE (já filtrados por resultado/projeção) com data >= `desde`."""
    saida = []
    for d in documentos or []:
        try:
            quando = dt.date.fromisoformat(str(d.get("data", ""))[:10])
        except ValueError:
            continue
        if quando >= desde:
            saida.append({"fonte": "CVM", "form": d.get("categoria") or d.get("tipo") or "IPE",
                          "data": quando.isoformat(), "link": d.get("link")})
    return saida


def _sec_padrao(ticker: str, hoje: dt.date, desde: dt.date) -> list[dict]:
    import utils.fetch_guidance as fg
    cab = fg.cabecalho_sec()
    if not cab:
        raise RuntimeError("sem SEC_CONTACT_EMAIL")
    empresa = fg.cik_do_ticker(ticker, cab)
    if not empresa:
        raise LookupError("ticker não encontrado na SEC")
    return filtrar_sec(fg.submissions_sec(empresa[0], cab), desde)


def _cvm_padrao(ticker: str, hoje: dt.date, desde: dt.date) -> list[dict]:
    import utils.fetch_guidance as fg
    empresa = fg.cnpj_do_ticker(ticker, hoje)
    if not empresa:
        raise LookupError("ticker não encontrado no cadastro da CVM (FCA)")
    return filtrar_cvm(fg.documentos_cvm(empresa[0], hoje), desde)


def quem_divulgou(tickers, hoje: dt.date, *, janela: int | None = None,
                  buscar_sec=None, buscar_cvm=None) -> tuple[dict[str, list[dict]], dict[str, str]]:
    """(divulgaram, falhas): ticker -> documentos novos na janela; ticker -> motivo da falha.
    Ticker sem documento novo não aparece em nenhum dos dois."""
    tickers = list(tickers)
    janela = janela_dias() if janela is None else janela
    desde = hoje - dt.timedelta(days=janela)
    padrao = buscar_sec is None or buscar_cvm is None
    buscar_sec = buscar_sec or _sec_padrao
    buscar_cvm = buscar_cvm or _cvm_padrao
    divulgaram, falhas = {}, {}
    prazo = Prazo(PRAZO_CHECAGEM_MIN)
    if padrao:   # fontes reais: lista da SEC, FCA e IPE da CVM baixados UMA vez para todos os tickers
        import utils.fetch_guidance as fg
        contexto = fg.cache_da_execucao()
    else:
        import contextlib
        contexto = contextlib.nullcontext()
    with contexto:
        for t in tickers:
            t = t.strip().upper()
            try:
                buscar = buscar_cvm if B3.fullmatch(t) else buscar_sec
                docs = isolamento.rodar(min(LIMITE_CHECAGEM_S, prazo.restante()), lambda b=buscar, t=t: b(t, hoje, desde))
            except Exception as e:  # noqa: BLE001 - 1 ticker com erro não derruba a checagem dos outros
                falhas[t] = f"{e.__class__.__name__}: {e}"
                if not isinstance(e, (LookupError, isolamento.FonteForaDoAr)):   # fonte fora: já registrada 1 vez
                    isolamento.falha(t, "checagem", "CVM" if B3.fullmatch(t) else "SEC", e)
                continue
            if docs:
                divulgaram[t] = docs
    log.info("checagem barata: %d ticker(s) novo(s) olhados, %d divulgaram nos últimos %d dias, %d não checados",
             len(tickers), len(divulgaram), janela, len(falhas))
    for t, motivo in falhas.items():
        log.info("  checagem %s: não checado (%s) - fica para amanhã", t, motivo)
    return divulgaram, falhas
