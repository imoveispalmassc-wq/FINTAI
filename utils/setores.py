"""Quadro "Mesmo setor" da tela da ação (01/01/2027, pedido do usuário): a empresa aberta ao lado de até 4 do mesmo negócio, com P/L, lucro e
receita do trimestre contra um ano antes. Só informa: não ordena por número nem diz qual é melhor.

- Grupos: `setores.json`, montados à mão pela atividade principal. Empresa sem par fica sem o quadro.
- Números: os do próprio app. Da empresa aberta, os da tela; das outras, o que o robô da noite gravou no último fechamento (`utils/previa.py`)."""
from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path

from utils.formato import num

OUTRAS = 4
TETO = 300                                  # acima disso a base era pequena demais: "+ de 300%", o mesmo corte do aviso de salto do Estudo
SEM_RECEITA = ("Bancos", "Seguradoras")     # receita de banco não se compara com a de outro: só lucro e P/L, como no Estudo


def _ler() -> dict:
    return json.loads((Path(__file__).parent / "setores.json").read_text(encoding="utf-8"))


def grupo(ticker: str, setores: dict | None = None) -> tuple[str, list[str]] | None:
    """(nome do setor, outras ações). Uma ação por empresa: na BBDC3, a BBDC4 não entra."""
    setores = setores or _ler()
    br = ticker.endswith(".SA")
    curto = ticker.removesuffix(".SA")
    for nome, acoes in setores["brasil" if br else "eua"].items():
        if curto in acoes:
            vistas, outras = {curto[:4] if br else curto}, []
            for a in acoes:
                if (chave := a[:4] if br else a) not in vistas:
                    vistas.add(chave)
                    outras.append(f"{a}.SA" if br else a)
            return nome, outras
    return None


def _n(v) -> float | None:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def quadro(ticker: str, dados: dict, salvas: dict[str, dict]) -> dict | None:
    """{"setor", "linhas", "dia", "colunas"} ou None. Empresa sem nenhum número gravado dá lugar à seguinte do grupo."""
    setores = _ler()
    if not (g := grupo(ticker, setores)):
        return None
    lynch = dados.get("lynch") or {}
    linhas = [{"ticker": ticker, "pl": _n(dados.get("pl")), "prejuizo": (_n(dados.get("lpa")) or 0) < 0,
               "lucro": _n(lynch.get("lucroTrimestre")), "receita": _n(lynch.get("receitaTrimestre")), "esta": True}]
    dias = []
    for t in g[1]:
        x = salvas.get(t)
        if len(linhas) > OUTRAS or not x:
            continue
        linha = {"ticker": t, "pl": _n(x["pl"]), "prejuizo": (_n(x["lpa_12m"]) or 0) < 0, "lucro": _n(x["lucro_tri_pct"]), "receita": _n(x["receita_tri_pct"]), "esta": False}
        if linha["pl"] is None and not linha["prejuizo"] and linha["lucro"] is None and linha["receita"] is None:
            continue
        linhas.append(linha)
        dias.append(x["pregao"])
    if len(linhas) < 2:
        return None
    for x in linhas:
        x["nome"] = setores["nomes"].get(x["ticker"].removesuffix(".SA"), "")
    # coluna em que só uma empresa tem número não compara nada
    colunas = [c for c in ("pl", "lucro", "receita") if (c != "receita" or g[0] not in SEM_RECEITA)
               and sum(x[c] is not None or (c == "pl" and x["prejuizo"]) for x in linhas) > 1]
    return {"setor": g[0], "linhas": linhas, "dia": min(dias), "colunas": colunas} if colunas else None


CSS = """<style>
.setor { display:grid; align-items:stretch; font-size:15px; color:#f1f5f9; font-variant-numeric:tabular-nums; }
.setor > span { padding:9px 4px; border-bottom:1px solid #1f2a3d; text-align:right; min-height:52px; white-space:nowrap; display:flex; flex-direction:column; justify-content:center; box-sizing:border-box; }
.setor > .emp { text-align:left; padding-left:10px; } .setor .emp b { font-weight:600; } .setor .emp i { font-style:normal; font-size:12px; color:#94a3b8; }
.setor > .cab { font-size:13px; color:#94a3b8; min-height:0; padding-top:0; } .setor > .esta { background:#161e31; }
.setor .sobe { color:#4ade80; } .setor .cai { color:#f87171; } .setor .sem { color:#94a3b8; font-size:13px; }
.setor-nota { margin:8px 0 0; font-size:12px; color:#94a3b8; line-height:1.45; }
</style>"""
TITULOS = {"pl": "P/L", "lucro": "Lucro", "receita": "Receita"}


def _celula(coluna: str, x: dict) -> tuple[str, str]:
    v = x[coluna]
    if coluna == "pl":
        return ("prejuízo", "sem") if x["prejuizo"] else ("—", "sem") if v is None else (num(v, 1), "")
    if v is None:
        return "—", "sem"      # prejuízo um ano antes ou número que não veio: não há conta
    if coluna == "lucro" and v < -100:          # caiu mais de 100%: o lucro virou prejuízo
        return "prejuízo", "cai"
    if v > TETO:
        return f"+ de {TETO}%", "sobe"
    texto = num(v, 1)
    sinal = texto.strip("-0,") != ""
    return f"{'+' if v > 0 and sinal else ''}{texto}%", "sobe" if v > 0 and sinal else "cai" if v < 0 and sinal else ""


def em_html(q: dict) -> str:
    colunas, esc = q["colunas"], html.escape
    partes = ["<span class='cab emp'>Empresa</span>", *(f"<span class='cab'>{TITULOS[c]}</span>" for c in colunas)]
    for x in q["linhas"]:
        esta = " esta" if x["esta"] else ""
        partes.append(f"<span class='emp{esta}'><b>{esc(x['ticker'].removesuffix('.SA'))}</b><i>{esc(x['nome'])}</i></span>")
        for c in colunas:
            texto, cor = _celula(c, x)
            partes.append(f"<span class='{cor}{esta}'>{texto}</span>")
    cresceu = " e ".join(TITULOS[c] for c in colunas if c != "pl")
    nota = (f"{cresceu}: último trimestre contra o mesmo de um ano antes. " if cresceu else "") + ("P/L: preço dividido pelo lucro de 12 meses. " if "pl" in colunas else "")
    nota += "—: sem base para comparar. " if ">—<" in "".join(partes) else ""
    dia = dt.date.fromisoformat(q["dia"])
    return (f"{CSS}<div class='setor' style='grid-template-columns:1.5fr{' 1fr' * len(colunas)}'>{''.join(partes)}</div>"
            f"<p class='setor-nota'>{nota}Outras empresas: números do fechamento de {dia:%d/%m/%Y}. A ordem não indica qual é melhor.</p>")
