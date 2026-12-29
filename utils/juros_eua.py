"""Bloco "Final: juros dos EUA" do Estudo (28/12/2026, pedido do usuário). Só informa: não aprova nem reprova.

- Juro hoje: a faixa em vigor na página do Fed (openmarket).
- Espera e expectativa: título americano de 2 anos contra o juro efetivo do Fed e contra ele mesmo 3 meses antes (H.15, Federal Reserve), com o
  mesmo corte de 0,25 ponto do teste de 10 anos (`tools/teste_do_funil.py`).
- Chance em cada reunião: conta do app com os contratos futuros de juros (ZQ, Yahoo Finance). Cada contrato vale 100 menos a média do juro
  efetivo no mês; a mudança esperada na reunião dividida por 0,25 é a chance de uma alta (ou de um corte, se for para baixo).
- Agenda: `utils/agenda_eua.json`, datas oficiais.
Parte que não veio some; nada é estimado no lugar."""
from __future__ import annotations

import calendar
import concurrent.futures as cf
import datetime as dt
import io
import json
import re
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

AGENDA = Path(__file__).with_name("agenda_eua.json")
FED = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series={}&lastobs=&from={}&to={}"
       "&filetype=csv&label=include&layout=seriescolumn&type=package")
FED_FAIXA = "https://www.federalreserve.gov/monetarypolicy/openmarket.htm"
FED_2_ANOS, FED_EFETIVA = ("bf17364827e38702b42a58cf8eaa3f78", "RIFLGFCY02_N.B"), ("8e83f7f17c5cea4d190d85ae6737639f", "RIFSPFF_N.WW")
MUDA = 0.25                    # uma alta do Fed: abaixo disso conta como parado
TRES_MESES = 63                # pregões
NOVA_YORK, BRASILIA = ZoneInfo("America/New_York"), ZoneInfo("America/Sao_Paulo")
NOMES = {"emprego": ("Emprego", dt.time(8, 30)), "cpi": ("Inflação (CPI)", dt.time(8, 30)), "pce": ("Inflação (PCE)", dt.time(8, 30)),
         "fed": ("Decisão do Fed", dt.time(14, 0))}
MES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
CODIGO = "FGHJKMNQUVXZ"        # letra de cada mês no contrato futuro


def serie_fed(texto_csv: str, codigo: str) -> pd.Series:
    """Uma coluna do CSV H.15 do Fed (as 5 primeiras linhas são descrição; "ND" é dia sem dado)."""
    t = pd.read_csv(io.StringIO(texto_csv), skiprows=5, index_col=0, parse_dates=True)
    return pd.to_numeric(t[codigo], errors="coerce").dropna()


def faixa_atual(html: str) -> tuple[float, float] | None:
    """A 1ª linha da 1ª tabela é a última mudança do Fed; a coluna "Level" traz a faixa."""
    m = re.search(r"Level \(%\).*?<tbody>.*?<tr>(.*?)</tr>", html, re.S)
    v = m and re.search(r">\s*(\d+\.\d+)\s*[-–]\s*(\d+\.\d+)\s*<", m.group(1))
    return (float(v.group(1)), float(v.group(2))) if v else None


def _lado(v: float, sobe: str, desce: str, parado: str) -> str:
    v = round(v, 4)
    return sobe if v >= MUDA else desce if v <= -MUDA else parado


def expectativa(dois_anos: pd.Series, efetiva: pd.Series) -> dict:
    if not len(dois_anos) or not len(efetiva):
        return {}
    r = {"espera": _lado(dois_anos.iloc[-1] - efetiva.iloc[-1], "alta", "corte", "nada")}
    if len(dois_anos) > TRES_MESES:
        r["doisAnos"], r["doisAnosAntes"] = float(dois_anos.iloc[-1]), float(dois_anos.iloc[-1 - TRES_MESES])
        r["rumo"] = _lado(dois_anos.iloc[-1] - dois_anos.iloc[-1 - TRES_MESES], "subiu", "caiu", "estável")
    return r


def contrato(ano: int, mes: int) -> str:
    return f"ZQ{CODIGO[mes - 1]}{ano % 100:02d}.CBT"


def _mes(ano: int, mes: int, soma: int = 0) -> tuple[int, int]:
    n = ano * 12 + mes - 1 + soma
    return n // 12, n % 12 + 1


def chances(futuros: dict[str, float], reunioes: list[dt.date], hoje: dt.date, quantas: int = 2) -> list[dict]:
    """Próximas reuniões: [{"mes", "tipo": "alta" | "corte", "pct"}]. Para na primeira que os contratos não permitem calcular.
    O mês do contrato mistura o juro de antes e o de depois da reunião, na proporção dos dias (a decisão vale a partir do dia seguinte)."""
    dia = {(d.year, d.month): d.day for d in reunioes}

    def media(am: tuple[int, int]) -> float | None:
        preco = futuros.get(contrato(*am))
        return None if preco is None else 100 - preco

    def peso(am: tuple[int, int]) -> float:
        return dia[am] / calendar.monthrange(*am)[1]

    def antes_de(am: tuple[int, int], depois: float | None) -> float | None:
        no_mes = media(am)
        return None if no_mes is None or depois is None or peso(am) < 0.25 else (no_mes - (1 - peso(am)) * depois) / peso(am)

    saida, antes = [], None
    for d in [d for d in sorted(reunioes) if d >= hoje][:quantas]:
        este = (d.year, d.month)
        anterior, seguinte = _mes(*este, -1), _mes(*este, 1)
        if seguinte not in dia:
            depois = media(seguinte)
        else:                                  # reunião também no mês seguinte: o que vale antes dela é o que ficou depois desta
            depois = antes_de(seguinte, media(_mes(*este, 2)))
        if antes is None:
            antes = media(anterior) if anterior not in dia and anterior >= (hoje.year, hoje.month) else antes_de(este, depois)
        if depois is None and antes is not None and media(este) is not None and peso(este) <= 0.7:
            depois = (media(este) - peso(este) * antes) / (1 - peso(este))
        if antes is None or depois is None:
            break
        v = round((depois - antes) / MUDA * 100)
        saida.append({"mes": MES[d.month - 1], "tipo": "corte" if v < 0 else "alta", "pct": min(abs(v), 100)})
        antes = depois
    return saida


def agenda(datas: dict, agora: dt.datetime, quantas: int = 3) -> list[dict]:
    """Os próximos avisos, na hora de Brasília (o horário de verão dos EUA muda a conta)."""
    todos = sorted((dt.datetime.combine(dt.date.fromisoformat(d), hora, NOVA_YORK), nome, k) for k, (nome, hora) in NOMES.items() for d in datas.get(k) or [])
    return [{"dia": f"{b:%d/%m}", "nome": nome, "hora": f"{b.hour}h" + (f"{b.minute:02d}" if b.minute else ""), "fed": k == "fed"}
            for q, nome, k in todos if q >= agora for b in [q.astimezone(BRASILIA)]][:quantas]


def _baixar(url: str) -> str:
    import requests
    r = requests.get(url, timeout=8)
    r.raise_for_status()
    return r.text


def _h15(serie: str, codigo: str, hoje: dt.date) -> pd.Series:
    for n in range(5):                         # o site do Fed às vezes responde 200 com o arquivo vazio
        time.sleep(0.4 * n)
        texto = _baixar(FED.format(serie, f"{hoje - dt.timedelta(days=150):%m/%d/%Y}", f"{hoje:%m/%d/%Y}"))
        if codigo in texto:
            return serie_fed(texto, codigo)
    raise RuntimeError(f"H.15 do Fed sem a série {codigo}")


def _futuro(codigo: str) -> float:
    import yfinance as yf
    return float(yf.Ticker(codigo).history(period="5d")["Close"].dropna().iloc[-1])


def quadro(agora: dt.datetime) -> dict:
    """{"faixa", "espera", "rumo", "doisAnos", "doisAnosAntes", "chances", "agenda"}, só com o que veio."""
    datas, hoje = json.loads(AGENDA.read_text(encoding="utf-8")), agora.astimezone(NOVA_YORK).date()
    reunioes = [dt.date.fromisoformat(d) for d in datas["fed"]]
    proximas = [d for d in reunioes if d >= hoje][:2]
    meses = sorted({_mes(d.year, d.month, s) for d in proximas for s in (-1, 0, 1, 2)} - {_mes(hoje.year, hoje.month, -1)})

    def tentar(funcao, *args):
        try:
            return funcao(*args)
        except Exception:  # noqa: BLE001 - parte que falhou some do bloco
            return None
    with cf.ThreadPoolExecutor(6) as ex:
        faixa = ex.submit(tentar, lambda: faixa_atual(_baixar(FED_FAIXA)))
        dois, efetiva = (ex.submit(tentar, _h15, *s, hoje) for s in (FED_2_ANOS, FED_EFETIVA))
        futuros = {c: ex.submit(tentar, _futuro, c) for c in (contrato(*m) for m in meses)}
    r = {"faixa": faixa.result(), "agenda": agenda(datas, agora),
         "chances": chances({c: f.result() for c, f in futuros.items() if f.result() is not None}, reunioes, hoje)}
    if dois.result() is not None and efetiva.result() is not None:
        r |= expectativa(dois.result(), efetiva.result())
    return r
