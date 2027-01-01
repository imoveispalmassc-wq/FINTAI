"""Quadro "Mesmo setor" da tela da ação (01/01/2027, pedido do usuário): a empresa aberta e outras do mesmo negócio, classificadas pelas regras do
Estudo, com o P/L real, o lucro limpo e a receita do trimestre contra um ano antes.

- Grupos: `setores.json`, montados à mão pela atividade principal. Empresa sem par fica sem o quadro.
- Classificação: `tela.estudo.ordenar`, a mesma das Listas FINTAI (etapas, ressalva, alerta e o desempate do país). Nenhuma regra própria aqui.
- Números: da empresa aberta, os da tela; das outras, o resumo que o robô da noite grava (`utils/registro_estudo.py`)."""
from __future__ import annotations

import datetime as dt
import html
import json
from pathlib import Path

from utils.formato import num

URL = "https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/dados-estudo/estudo/setores.json"
LINHAS = 5
VALE = 7                                    # dias: feriados emendados cabem
CAMPOS = {"pregao", "ordem", "passa", "sem_dado", "ressalva", "pl", "prejuizo", "lucro", "limpo", "perda", "voltou", "receita"}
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


def resumo(p: dict, avaliado: dict, pregao: str) -> dict:
    """O que o quadro usa de cada ação, pelas regras do Estudo. O robô da noite grava um por ação (`estudo/setores.json`); o da aberta sai da tela."""
    from tela.estudo import dados_de_ordem
    ordem, lynch = dados_de_ordem(p, avaliado), p.get("lynch") or {}
    limpo = lynch.get("lucroLimpo")          # sem itens pontuais e antes do imposto: o que decide a etapa Crescimento
    lucro = limpo["pct"] if limpo else lynch.get("lucroTrimestre")
    perda = limpo["atual"] <= 0 if limpo else bool(lynch.get("trimestrePrejuizo")) or (lucro is not None and lucro < -100)
    return {"pregao": pregao, "ordem": ordem, "passa": avaliado["passa"], "sem_dado": bool(avaliado.get("sem_dado")), "ressalva": bool(avaliado["ressalva"]),
            "pl": ordem["pl"], "prejuizo": p.get("lpa") is not None and p["lpa"] < 0, "lucro": lucro, "limpo": bool(limpo), "perda": perda,
            "voltou": not perda and lucro is None and bool(limpo or lynch.get("saiuDePrejuizo")), "receita": lynch.get("receitaTrimestre")}


def conferir(salvos, hoje: dt.date) -> dict[str, dict]:
    """Só os resumos inteiros e dos últimos `VALE` dias: com o robô parado, o quadro some em vez de passar por atual."""
    bons = {}
    for t, x in (salvos or {}).items():
        try:
            if 0 <= (hoje - dt.date.fromisoformat(x["pregao"])).days <= VALE and len(x["ordem"]["antes"]) == 4 and CAMPOS <= set(x):
                bons[t] = {**x, "ordem": {**x["ordem"], "antes": tuple(x["ordem"]["antes"])}}
        except (KeyError, TypeError, ValueError):
            continue
    return bons


def buscar(hoje: dt.date, baixar=None) -> dict[str, dict]:
    from utils.novidades import _baixar          # aqui: novidades importa o registro, que importa este módulo
    bruto = (baixar or _baixar)(URL)
    return conferir(json.loads(bruto), hoje) if bruto else {}


def quadro(ticker: str, aberta: dict, salvas: dict[str, dict]) -> dict | None:
    """{"setor", "linhas", "dia", "colunas"} ou None. `aberta`: o resumo da ação da tela. Classifica o setor inteiro com `tela.estudo.ordenar`, a
    regra das Listas FINTAI, e mostra as primeiras; a aberta aparece sempre, no lugar dela ou por último."""
    from tela.estudo import ordenar
    setores = _ler()
    if not (g := grupo(ticker, setores)):
        return None
    todas = {ticker: aberta, **{t: salvas[t] for t in g[1] if t in salvas}}
    if len(todas) < 2:
        return None
    ordem = ordenar({t: x["ordem"] for t, x in todas.items()})
    mostra = ordem[:LINHAS] if ticker in ordem[:LINHAS] else [*ordem[:LINHAS - 1], ticker]
    linhas = [{**todas[t], "ticker": t, "lugar": ordem.index(t) + 1, "esta": t == ticker, "nome": setores["nomes"].get(t.removesuffix(".SA"), "")} for t in mostra]
    # coluna em que só uma empresa tem número não compara nada
    colunas = [c for c in ("pl", "lucro", "receita") if (c != "receita" or g[0] not in SEM_RECEITA) and sum(_celula(c, x)[0] != "—" for x in linhas) > 1]
    return {"setor": g[0], "linhas": linhas, "total": len(ordem), "dia": min(x["pregao"] for x in linhas if not x["esta"]), "colunas": colunas}


CSS = """<style>
.setor { display:grid; align-items:stretch; font-size:15px; color:#f1f5f9; font-variant-numeric:tabular-nums; }
.setor > span { padding:9px 4px; border-bottom:1px solid #1f2a3d; text-align:right; min-height:52px; white-space:nowrap; display:flex; flex-direction:column; justify-content:center; box-sizing:border-box; }
.setor > .emp { text-align:left; padding-left:10px; } .setor .emp b { font-weight:600; } .setor .emp i { font-style:normal; font-size:12px; color:#94a3b8; }
.setor > .cab { font-size:13px; color:#94a3b8; min-height:0; padding-top:0; } .setor > .esta { background:#161e31; }
.setor .sobe { color:#4ade80; } .setor .cai { color:#f87171; } .setor .curto { font-size:13px; line-height:1.25; } .setor .sem { color:#94a3b8; font-size:13px; }
.setor-nota { margin:8px 0 0; font-size:12px; color:#94a3b8; line-height:1.45; }
</style>"""
TITULOS = {"pl": "P/L real", "lucro": "Lucro limpo", "receita": "Receita"}


def _celula(coluna: str, x: dict) -> tuple[str, str]:
    v = x[coluna]
    if coluna == "pl":
        return ("prejuízo", "sem") if x["prejuizo"] else ("—", "sem") if v is None else (num(v, 1), "")
    if coluna == "lucro" and x["perda"]:
        return "prejuízo", "cai"
    if coluna == "lucro" and x["voltou"]:
        return "saiu do<br>prejuízo", "sobe curto"
    if v is None:
        return "—", "sem"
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
        etapas = "sem dado" if x["sem_dado"] else f"{x['passa']} de 3 etapas{' *' if x['ressalva'] else ''}"
        partes.append(f"<span class='emp{esta}'><b>{x['lugar']}º {esc(x['ticker'].removesuffix('.SA'))}</b><i>{esc(x['nome'])}</i><i>{etapas}</i></span>")
        for c in colunas:
            texto, cor = _celula(c, x)
            partes.append(f"<span class='{cor}{esta}'>{texto}</span>")
    corpo = "".join(partes)
    oficiais = [x for x in q["linhas"] if not x["limpo"] and _celula("lucro", x)[0] != "—"]
    nota = ["Classificação pelas regras do Estudo FINTAI. Não é recomendação."]
    nota += ["P/L real: sem ganho extra."] if "pl" in colunas else []
    nota += ["Lucro limpo: antes do imposto e sem ganho extra."] if "lucro" in colunas else []
    nota += [f"Sem esse dado, vale o lucro oficial: {', '.join(x['ticker'].removesuffix('.SA') for x in oficiais)}."] if "lucro" in colunas and oficiais else []
    nota += [f"{'Lucro e receita' if 'lucro' in colunas and 'receita' in colunas else 'Lucro' if 'lucro' in colunas else 'Receita'}: trimestre contra um ano antes."] if set(colunas) - {"pl"} else []
    nota += ["* Atendida com ressalva."] if any(x["ressalva"] for x in q["linhas"]) else []
    nota += ["—: sem base para comparar."] if ">—<" in corpo else []
    nota.append(f"Outras empresas: fechamento de {dt.date.fromisoformat(q['dia']):%d/%m/%Y}.")
    return f"{CSS}<div class='setor' style='grid-template-columns:1.4fr{' 1fr' * len(colunas)}'>{corpo}</div><p class='setor-nota'>{' '.join(nota)}</p>"
