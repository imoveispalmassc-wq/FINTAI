"""Botão "Agenda" da Minha lista: o que vem por aí nas ações da pessoa (30/12/2026, pedido do usuário). Só datas, nunca opinião; sem data, a linha não existe.

- Juros e inflação: `agenda_copom.json` (Banco Central) e `agenda_eua.json` (Fed e governo dos EUA), oficiais. Copom para quem tem ação da B3;
  Fed e inflação dos EUA para quem tem ação de fora.
- Balanço: data oficial primeiro (`proximo_resultado.json` e, na B3, o calendário que a empresa entregou à CVM, `calendario_br.json`); sem ela, a
  estimada gravada e, por último, a que o robô da noite salvou do Yahoo. Data que não veio da empresa leva "prevista".
- Pagamento de dividendo ou JCP: ações da B3, a data escrita no resumo do documento da CVM. Ações de fora, a data salva do Yahoo, como "prevista"."""
from __future__ import annotations

import datetime as dt
import html
import json
import re
from pathlib import Path

from utils.formato import num

PASTA = Path(__file__).parent
JANELA = 60          # dias
DIAS = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
MESES = ("Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro")
_DATA = r"(\d{2}/\d{2}/\d{4})"
_PROVENTO = re.compile(r"dividendo|juros sobre (o )?capital próprio|\bJCP\b", re.I)
# "O pagamento será em 14/01/2027", "Paga em 21/01/2027", "vai pagar R$ 110 milhões, ou R$ 0,2690 por ação, em 11/01/2027": a data depois de
# "pagar/pagamento" na mesma frase, sem passar por outra data nem por quem tem direito
_PAGA = re.compile(r"\bpag(?:a|ar|amento)\b(?:(?!\d{2}/\d{2}/\d{4}|quem|direito|\. ).)*?\b(em|até) " + _DATA, re.I)


def _ler(nome: str) -> dict:
    return json.loads((PASTA / nome).read_text(encoding="utf-8"))


def _data(texto) -> dt.date | None:
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return dt.datetime.strptime(str(texto), formato).date()
        except ValueError:
            pass
    return None


def pagamento(resumo: str, titulo: str = "") -> tuple[dt.date, bool] | None:
    """(data, é "até") do provento, só quando o resumo traz uma única data de pagamento. "Juros sobre capital próprio" pode estar só no título."""
    if not _PROVENTO.search(f"{titulo} {resumo}"):
        return None
    achados = {(_data(d), modo.lower() == "até") for modo, d in _PAGA.findall(resumo)}
    return achados.pop() if len(achados) == 1 else None


def _gerais(tickers: list[str]) -> list[dict]:
    copom, eua, saida = _ler("agenda_copom.json"), _ler("agenda_eua.json"), []
    if any(t.endswith(".SA") for t in tickers):
        saida += [{"dia": d, "titulo": "Copom", "texto": "decide os juros do Brasil"} for ano, ds in copom.items() if ano.isdigit() for d in ds]
    if any(not t.endswith(".SA") for t in tickers):
        saida += [{"dia": d, "titulo": "Fed", "texto": "decide os juros dos EUA"} for d in eua["fed"]]
        saida += [{"dia": d, "titulo": "Inflação dos EUA", "texto": f"sai o número de {MESES[int(d[5:7]) - 2].lower()}"} for d in eua["cpi"]]      # sai no mês seguinte
    return [{**x, "dia": _data(x["dia"]), "geral": True, "prevista": False} for x in saida]


def _do_calendario(ticker: str, calendario: dict, hoje: dt.date) -> list[tuple[dt.date, bool]]:
    """Datas que a empresa entregou à CVM. Uma entrada por empresa: BBDC3 usa a de BBDC4."""
    anos = next((v for t, v in calendario.items() if ticker.endswith(".SA") and t[:4] == ticker[:4]), {})
    return [(d, False) for a in anos.values() for c in ("anual", "1T", "2T", "3T") if (d := _data(a.get(c))) and d >= hoje]


def _balanco(ticker: str, gravadas: dict, salvo: dict, calendario: dict, hoje: dt.date) -> dict | None:
    datas = [(d, not x.get("oficial")) for x in (gravadas.get(ticker) or {}).values() if (d := _data(x.get("data"))) and d >= hoje]
    if all(prevista for _, prevista in datas):
        datas = _do_calendario(ticker, calendario, hoje) or datas
    if not datas and (d := _data(salvo.get("balanco"))) and d >= hoje:
        datas = [(d, True)]
    if not datas:
        return None
    dia, prevista = min(datas)
    return {"dia": dia, "titulo": ticker.removesuffix(".SA"), "texto": "balanço do trimestre", "prevista": prevista}


def da_lista(tickers: list[str], hoje: dt.date, resumos: list[dict] = (), salvos: dict | None = None, gravadas: dict | None = None,
             calendario: dict | None = None) -> list[dict]:
    """O que vem nos próximos `JANELA` dias, do mais perto para o mais longe. `salvos`: {ticker: {"balanco", "pagamento"}} do robô da noite."""
    salvos, gravadas = salvos or {}, _ler("proximo_resultado.json") if gravadas is None else gravadas
    calendario = _ler("calendario_br.json") if calendario is None else calendario
    itens, vistas = _gerais(tickers), set()
    for t in tickers:
        nome, salvo = t.removesuffix(".SA"), salvos.get(t) or {}
        if x := _balanco(t, gravadas, salvo, calendario, hoje):
            itens.append(x)
        if not t.endswith(".SA"):
            if d := _data(salvo.get("pagamento")):
                itens.append({"dia": d, "titulo": nome, "texto": "paga dividendo", "prevista": True})
            continue
        if nome[:4] in vistas:          # BBDC3 e BBDC4: o documento é um só
            continue
        vistas.add(nome[:4])
        pagos = {}
        for r in resumos:
            if r["ticker"][:4] == nome[:4] and (p := pagamento(r["resumo"], r.get("titulo") or "")):
                pagos.setdefault(p, {"dia": p[0], "titulo": nome, "texto": "prazo final para pagar dividendo ou JCP" if p[1] else "paga dividendo ou JCP", "prevista": False})
        itens += pagos.values()
    ate = hoje + dt.timedelta(days=JANELA)
    return sorted((x for x in itens if hoje <= x["dia"] <= ate), key=lambda x: (x["dia"], not x.get("geral"), x["titulo"]))


def proximo_pagamento(ticker: str, hoje: dt.date, resumos: list[dict] = (), salvo: dict | None = None) -> dict | None:
    """O pagamento de dividendo mais perto desta ação, com as mesmas regras da Agenda: {"dia", "ate", "prevista"}."""
    if not ticker.endswith(".SA"):
        datas = [(d, False, True)] if (d := _data((salvo or {}).get("pagamento"))) else []
    else:
        datas = [(*p, False) for r in resumos if r["ticker"][:4] == ticker[:4] and (p := pagamento(r["resumo"], r.get("titulo") or ""))]
    datas = sorted(d for d in datas if d[0] >= hoje)
    return dict(zip(("dia", "ate", "prevista"), datas[0])) if datas else None


CSS_DIVIDENDOS = """<style>
.divs { font-size:15px; color:#f1f5f9; } .divs > div { display:flex; justify-content:space-between; gap:12px; padding:9px 0; border-bottom:1px solid #1f2a3d; }
.divs b { font-weight:600; font-variant-numeric:tabular-nums; } .divs .cab { font-size:13px; color:#94a3b8; padding-top:0; }
.divs .prox { background:#161e31; border:0; border-radius:10px; padding:11px 12px; margin-bottom:12px; } .divs p { margin:8px 0 0; font-size:12px; color:#94a3b8; }
</style>"""


def dividendos_em_html(ultimos: list[dict], proximo: dict | None, moeda: str) -> str:
    """Abaixo das barras de dividendos por ano: o próximo pagamento e os últimos, com quem teve direito e o valor por ação."""
    if not ultimos and not proximo:
        return ""
    def valor(v):
        duas = round(v, 2) == v
        return num(v, 2 if duas else 4)
    partes = []
    if proximo:
        quando = f"{'até ' if proximo['ate'] else ''}{proximo['dia']:%d/%m/%Y}{' (prevista)' if proximo['prevista'] else ''}"
        partes.append(f"<div class='prox'><span>Próximo pagamento</span><b>{quando}</b></div>")
    if ultimos:
        partes.append("<div class='cab'><span>Quem tinha a ação em</span><span>Valor por ação</span></div>")
        partes += [f"<div><span>{x['dia']}</span><b>{html.escape(moeda)} {valor(x['valor'])}</b></div>" for x in ultimos]
    fontes = (["Yahoo Finance"] if ultimos or proximo["prevista"] else []) + (["CVM"] if proximo and not proximo["prevista"] else [])
    return f"{CSS_DIVIDENDOS}<div class='divs'>{''.join(partes)}<p>Antes do imposto. Fonte: {' e '.join(fontes)}.</p></div>"


CSS = """<style>
.agd { display:grid; gap:6px; } .agd h4 { margin:10px 0 2px; padding:0; font-size:14px; font-weight:600; color:#94a3b8; } .agd h4:first-child { margin-top:0; }
.agd > div { display:grid; grid-template-columns:46px 1fr auto; align-items:center; gap:12px; background:#161e31; border-radius:10px; padding:9px 12px; }
.agd .dia { text-align:center; line-height:1.15; } .agd .dia b { display:block; font-size:19px; color:#f1f5f9; } .agd .dia span { font-size:12px; color:#94a3b8; }
.agd .oque b { display:block; font-size:15px; color:#f1f5f9; } .agd .oque span { font-size:14px; color:#b6c2d4; } .agd .geral .oque b { color:#7dd3fc; }
.agd em { font-style:normal; font-size:12px; color:#94a3b8; border:1px solid #334155; border-radius:999px; padding:2px 8px; } .agd-fonte { font-size:12px; color:#94a3b8; margin:10px 0 0; line-height:1.4; }
</style>"""


def em_html(itens: list[dict]) -> str:
    esc, partes, mes = html.escape, [], None
    for x in itens:
        d = x["dia"]
        if mes != (d.year, d.month):
            mes = (d.year, d.month)
            partes.append(f"<h4>{MESES[d.month - 1]} de {d.year}</h4>")
        partes.append(f"<div{' class=geral' if x.get('geral') else ''}><div class='dia'><b>{d.day:02d}</b><span>{DIAS[d.weekday()]}</span></div>"
                      f"<div class='oque'><b>{esc(x['titulo'])}</b><span>{esc(x['texto'])}</span></div>{'<em>prevista</em>' if x['prevista'] else ''}</div>")
    prevista = " Prevista: data do Yahoo, ainda não confirmada pela empresa." if any(x["prevista"] for x in itens) else ""
    return f"{CSS}<div class='agd'>{''.join(partes)}</div><p class='agd-fonte'>Fontes: Banco Central, Fed, governo dos EUA e CVM.{prevista}</p>"
