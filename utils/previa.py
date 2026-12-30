"""Lista que abre preenchida (30/12/2026, pedido do usuário por velocidade): enquanto cada ação carrega, a linha mostra o que o robô da noite
gravou no último fechamento (etapas, âncora e P/L, em `dados-estudo`) com o preço de agora. São os números do próprio app, da véspera; a linha é
trocada pela de agora assim que a ação termina. Registro velho, com ressalva ou de antes de um desdobramento: a célula espera, como antes."""
from __future__ import annotations

import csv
import datetime as dt
import io

import numpy as np

from utils.novidades import REGISTRO, _baixar
from utils.registro_estudo import ressalva

VALE = 7                    # dias: feriados emendados cabem; mais que isso, o robô parou
MESMA_ESCALA = (0.6, 1.6)     # preço de agora ÷ preço gravado; fora disso houve desdobramento ou grupamento


def _numero(texto: str | None) -> float | None:
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


def buscar(hoje: dt.date, baixar=_baixar) -> dict[str, dict]:
    """{ticker: última linha gravada}. Nos primeiros dias do mês, o último pregão ainda está no arquivo do mês anterior."""
    salvas: dict[str, dict] = {}
    for mes in sorted({f"{hoje - dt.timedelta(days=VALE):%Y-%m}", f"{hoje:%Y-%m}"}):
        if bruto := baixar(REGISTRO.format(mes=mes)):
            for x in csv.DictReader(io.StringIO(bruto.decode("utf-8"))):
                if not ressalva(x) and x["pregao"] >= salvas.get(x["ticker"], x)["pregao"]:
                    salvas[x["ticker"]] = x
    return salvas


def pacote(ticker: str, salva: dict | None, cot: dict, hoje: dt.date) -> dict | None:
    """O pedaço do pacote da ação que a linha do Comparativo usa, com os números do fechamento gravado. Yahoo não
    respondeu o preço de agora: vale o do fechamento, como o resto da linha. None: a linha espera a ação."""
    preco, agora, dia = _numero((salva or {}).get("preco")), cot.get("preco"), cot.get("data")
    if cot.get("erro", True) or not agora or dia is None:
        agora, dia = preco, hoje
    if not preco or not MESMA_ESCALA[0] < agora / preco < MESMA_ESCALA[1]:
        return None
    pregao = dt.date.fromisoformat(salva["pregao"])
    if not 0 <= (dia - pregao).days <= VALE:
        return None
    ancora, pl, lpa = _numero(salva["ancora_1a"]), _numero(salva["pl"]), _numero(salva["lpa_12m"])
    return {"ticker": ticker, "preco": preco, "varDia": None, "data": f"{pregao:%d/%m/%Y}", "after": None, "dividendo": None,
            "conservadorFaixa": {"ancora1a": ancora, "oportunidadeAte": ancora * 0.70, "caroAcima": ancora * 1.30} if ancora else {},
            "decisao": {"zona": None},
            # pregão pulado entre os dois (feriado ou falha do robô): sem a variação do dia, que sairia sobre o fechamento errado
            "vespera": bool(np.busday_count(pregao, dia) == 1),
            "etapas": None if salva["crescimento"] == "sem" else _numero(salva["passa"]),
            "pl": pl and pl * agora / preco, "prejuizo": lpa is not None and lpa < 0}


def fechamento(pacotes) -> str:
    """O dia dos números, para o aviso da tela: o mais antigo entre os usados."""
    dias = sorted(dt.datetime.strptime(p["data"], "%d/%m/%Y") for p in pacotes if p)
    return f"{dias[0]:%d/%m}" if dias else ""
