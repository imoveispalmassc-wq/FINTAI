"""Quadro "O que mudou na sua lista" (30/12/2026, pedido do usuário). Só fatos, só das ações da lista da pessoa, e some quando não há nada.

- Etapas: o registro diário do Estudo (ramo `dados-estudo`) nos 2 últimos pregões. Só compara dias da MESMA versão das regras (`versao`): de 24 para
  28/12/2026, 23 ações mudaram de etapa porque nós mudamos as regras, não por causa delas. Linha com ressalva ou sem dado não entra.
- Documentos: fato relevante e aviso aos acionistas do índice oficial da CVM (IPE), que ela atualiza uma vez por semana.
- Resumos: `resumos_documentos.json`, escritos a partir do PDF da empresa e revisados antes de entrar (PR). Cobrem também os dias em que o índice
  da CVM ainda não foi atualizado. Sem resumo, aparece só o assunto que a própria empresa informou.
Ações de fora da B3 só têm a parte das etapas."""
from __future__ import annotations

import csv
import datetime as dt
import html
import io
import json
import urllib.request
import zipfile
from pathlib import Path

from utils import fixos_cvm
from utils.registro_estudo import ressalva

REGISTRO = "https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/dados-estudo/estudo/{mes}.csv"
CATEGORIAS = ("Fato Relevante", "Aviso aos Acionistas")
JANELA = 15          # dias
POR_ACAO = 2
RESUMOS = Path(__file__).with_name("resumos_documentos.json")


def _baixar(url: str, espera: float = 8) -> bytes | None:
    try:
        with urllib.request.urlopen(url, timeout=espera) as r:
            return r.read()
    except OSError:
        return None


def mudancas(linhas: list[dict], hoje: dt.date) -> dict[str, dict]:
    """{ticker: {"antes", "agora", "dia"}} entre os 2 últimos pregões de cada ação."""
    por_acao, saida = {}, {}
    for x in linhas:
        por_acao.setdefault(x["ticker"], {})[x["pregao"]] = x
    for t, dias in por_acao.items():
        if len(dias) < 2:
            continue
        a, b = (dias[d] for d in sorted(dias)[-2:])
        dia = dt.date.fromisoformat(b["pregao"])
        if a["versao"] != b["versao"] or ressalva(a) or ressalva(b) or "sem" in (a["crescimento"], b["crescimento"]) or (hoje - dia).days > 5:
            continue
        if a["passa"] != b["passa"]:
            saida[t] = {"antes": int(a["passa"]), "agora": int(b["passa"]), "dia": dia}
    return saida


def _titulo(assunto: str, empresa: str) -> str:
    """Assunto como a empresa escreveu; todo em maiúsculas vira frase comum, com o nome dela preservado."""
    assunto = " ".join(assunto.split())
    if not assunto.isupper():
        return assunto
    nomes = {p.lower() for p in empresa.split() if len(p) > 3}
    return " ".join(p.capitalize() if p.strip(".,;") in nomes else p for p in assunto.capitalize().split())


def ler_ipe(bruto: bytes, desde: dt.date) -> list[dict]:
    """Documentos das CATEGORIAS entregues a partir de `desde`. O arquivo do ano tem 19 MB: só as linhas que interessam viram dicionário."""
    with zipfile.ZipFile(io.BytesIO(bruto)) as z, z.open(z.namelist()[0]) as f:
        texto = io.TextIOWrapper(f, encoding="latin-1", newline="")
        titulo = next(texto)
        linhas = csv.DictReader([titulo, *(x for x in texto if any(c in x for c in CATEGORIAS))], delimiter=";")
        return [{"cnpj": "".join(c for c in x["CNPJ_Companhia"] if c.isdigit()), "categoria": x["Categoria"], "titulo": _titulo(x["Assunto"], x["Nome_Companhia"]),
                 "data": x["Data_Entrega"], "link": x["Link_Download"]}
                for x in linhas if x["Categoria"] in CATEGORIAS and x["Data_Entrega"] >= f"{desde}" and x["Assunto"].strip()]


def buscar(hoje: dt.date, baixar=_baixar) -> dict:
    """Tudo o que não depende da pessoa, uma vez para todos. Parte que não veio fica vazia."""
    desde, r = hoje - dt.timedelta(days=JANELA), {"etapas": {}, "documentos": [], "cnpj": {}}
    linhas = []
    for mes in sorted({f"{desde:%Y-%m}", f"{hoje:%Y-%m}"}):
        if bruto := baixar(REGISTRO.format(mes=mes)):
            linhas += csv.DictReader(io.StringIO(bruto.decode("utf-8")))
    r["etapas"] = mudancas(linhas, hoje)
    for ano in sorted({desde.year, hoje.year}):
        if bruto := baixar(f"{fixos_cvm.BASE}/IPE/DADOS/ipe_cia_aberta_{ano}.zip"):
            r["documentos"] += ler_ipe(bruto, desde)
    if r["documentos"]:
        r["cnpj"] = fixos_cvm.cnpj_por_ticker(hoje, baixar=baixar)
    return r


def completo(r: dict) -> bool:
    return bool(r["documentos"] and r["cnpj"])


def _resumos() -> list[dict]:
    return json.loads(RESUMOS.read_text(encoding="utf-8"))["resumos"]


def da_lista(tickers: list[str], base: dict | None, hoje: dt.date, resumos: list[dict] | None = None) -> list[dict]:
    """O que mudou nas ações da lista: primeiro as etapas, depois os documentos, do mais novo para o mais antigo."""
    base, desde = base or {}, f"{hoje - dt.timedelta(days=JANELA)}"
    etapas, papeis, vistas = [], [], set()
    for t in tickers:
        nome = t.removesuffix(".SA")
        if m := (base.get("etapas") or {}).get(t):
            etapas.append({"ticker": nome, "etapas": m})
        if not t.endswith(".SA") or nome[:4] in vistas:          # BBDC3 e BBDC4: o documento é um só
            continue
        vistas.add(nome[:4])
        meus = [{**r, "ticker": nome} for r in (_resumos() if resumos is None else resumos) if r["ticker"][:4] == nome[:4] and desde <= r["data"] <= f"{hoje}"]
        com_resumo = {(r["data"], r["categoria"]) for r in meus}
        cnpj = (base.get("cnpj") or {}).get(nome)
        outros = [{**d, "ticker": nome} for d in base.get("documentos") or [] if cnpj and d["cnpj"] == cnpj and d["data"] >= desde and (d["data"], d["categoria"]) not in com_resumo]
        papeis += sorted(meus + outros, key=lambda d: (d["data"], "resumo" in d), reverse=True)[:POR_ACAO]
    return etapas + sorted(papeis, key=lambda d: d["data"], reverse=True)


CSS = """<style>
.nov { display:grid; gap:8px; } .nov > div { background:#161e31; border-left:3px solid #475569; border-radius:10px; padding:10px 12px; }
.nov .topo { display:flex; justify-content:space-between; font-size:13px; color:#94a3b8; } .nov b { color:#f1f5f9; font-size:15px; }
.nov p { margin:3px 0 0; font-size:15px; line-height:1.4; color:#e2e8f0; } .nov p.res { color:#b6c2d4; font-size:14px; }
.nov a { display:inline-block; margin-top:4px; font-size:14px; color:#7dd3fc; text-decoration:none; } .nov-fonte { font-size:12px; color:#94a3b8; margin:8px 0 0; }
</style>"""


def _link_oficial(link: str) -> bool:
    return link.startswith(("https://www.rad.cvm.gov.br/", "https://filemanager-cdn.mziq.com/", "https://api.mziq.com/"))


def em_html(itens: list[dict]) -> str:
    esc, partes = html.escape, []
    for i in itens:
        if m := i.get("etapas"):
            partes.append(f"<div><div class='topo'><b>{esc(i['ticker'])}</b><span>{m['dia']:%d/%m}</span></div>"
                          f"<p>Passou de {m['antes']} para {m['agora']} {'etapa atendida' if m['agora'] == 1 else 'etapas atendidas'} no Estudo</p></div>")
            continue
        dia = dt.date.fromisoformat(i["data"])
        resumo = f"<p class='res'>{esc(i['resumo'])}</p>" if i.get("resumo") else ""
        link = f"<a href='{esc(i['link'], quote=True)}' target='_blank' rel='noopener'>Ver documento ›</a>" if _link_oficial(i["link"]) else ""
        partes.append(f"<div><div class='topo'><b>{esc(i['ticker'])}</b><span>{esc(i['categoria'])}, {dia:%d/%m}</span></div>"
                      f"<p>{esc(i['titulo'])}</p>{resumo}{link}</div>")
    fonte = "Documentos: CVM e site de investidores da empresa. Resumos do FINTAI." if any("titulo" in i for i in itens) else "Etapas: conta do app no fechamento."
    return f"{CSS}<div class='nov'>{''.join(partes)}</div><p class='nov-fonte'>{fonte}</p>"
