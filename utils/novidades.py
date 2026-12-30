"""Botão "Notícias" da Minha lista (30/12/2026, pedido do usuário). Só fatos, só das ações da lista da pessoa, e some quando não há nada.

- Etapas: o registro diário do Estudo (ramo `dados-estudo`) nos 2 últimos pregões. Só compara dias da MESMA versão das regras (`versao`): de 24 para
  28/12/2026, 23 ações mudaram de etapa porque nós mudamos as regras, não por causa delas. Linha com ressalva ou sem dado não entra.
- Documentos: fato relevante e aviso aos acionistas do índice oficial da CVM (IPE), que ela atualiza uma vez por semana.
- Resumos: `resumos_documentos.json`, escritos a partir do PDF da empresa e revisados antes de entrar (PR). Cobrem também os dias em que o índice
  da CVM ainda não foi atualizado. Sem resumo, aparece só o assunto que a própria empresa informou.
- Do dia (30/12/2026, pedido do usuário: "para o usuário você envia todos"): o coletor do n8n, por um endereço só de leitura, traz os documentos dos
  últimos 7 dias, sem limite por ação. Os resumos novos vêm do ramo `dados-noticias`.
- Tela inicial: os fatos relevantes de TODAS as empresas acompanhadas, para todo mundo. Manchete de site não entra: qualquer um acha de graça.
Ações de fora da B3 só têm a parte das etapas."""
from __future__ import annotations

import csv
import datetime as dt
import html
import io
import json
import re
import urllib.request
import zipfile
from pathlib import Path

from utils import fixos_cvm
from utils.registro_estudo import ressalva

REGISTRO = "https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/dados-estudo/estudo/{mes}.csv"
CATEGORIAS = ("Fato Relevante", "Aviso aos Acionistas")
ATA = "Reunião da Administração"
JANELA = 15          # dias
POR_ACAO = 2         # só nos documentos com mais de DO_DIA dias
DO_DIA = 7
RESUMOS_DO_DIA = "https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/dados-noticias/noticias/resumos.json"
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


def _json(bruto: bytes | None) -> dict:
    try:
        r = json.loads(bruto or b"{}")
    except ValueError:
        return {}
    return r if isinstance(r, dict) else {}


def buscar_agora(url: str | None, baixar=_baixar) -> dict:
    """O que muda durante o dia: documentos e resumos do robô (n8n) e os resumos feitos na conversa. Parte que não veio, ou veio torta, fica vazia."""
    coletores, resumos = _json(baixar(url, 20)) if url else {}, _json(baixar(RESUMOS_DO_DIA))
    campos = ("ticker", "categoria", "titulo", "data", "link")
    bom = lambda x, cs: isinstance(x, dict) and all(isinstance(x.get(c), str) and x[c] for c in cs)      # noqa: E731
    return {"documentos": [{**{c: x[c] for c in campos}, "hora": str(x.get("hora") or ""), "titulo": _titulo(x["titulo"], str(x.get("empresa") or ""))} for x in coletores.get("documentos") or [] if bom(x, campos)],
            "resumos": _um_por_documento(x for x in [*(resumos.get("resumos") or []), *(coletores.get("resumos") or [])]
                                         if bom(x, (*campos, "resumo", "protocolo")) and _link_oficial(x["link"]))}


def _um_por_documento(resumos) -> list[dict]:
    """O primeiro resumo de cada documento vale: o conferido na conversa vem antes do robô. Os que já estão no repositório não repetem."""
    vistos, bons = {str(r["protocolo"]) for r in _resumos() if r.get("protocolo")}, []
    for r in resumos:
        if r["protocolo"] not in vistos:
            vistos.add(r["protocolo"])
            bons.append(r)
    return bons


def _protocolo(link: str) -> str | None:
    m = re.search(r"protocolo(?:entrega)?=(\d+)", link, re.I)
    return m and m[1]


def fatos(agora: dict | None, hoje: dt.date, resumos: list[dict] | None = None) -> list[dict]:
    """Fatos relevantes dos últimos dias de todas as empresas acompanhadas, do mais novo para o mais antigo; o resumo toma o lugar do documento dele."""
    agora, desde, fato = agora or {}, f"{hoje - dt.timedelta(days=DO_DIA)}", CATEGORIAS[0]
    prontos = {r.get("protocolo") or (r["ticker"], r["data"], r["titulo"]): r for r in [*(_resumos() if resumos is None else resumos), *(agora.get("resumos") or [])]}.values()
    meus = [r for r in prontos if (r["categoria"] == fato or _dos_eua(r)) and desde <= r["data"] <= f"{hoje}"]
    ja, com_resumo = {str(r.get("protocolo")) for r in meus}, {(r["ticker"][:4], r["data"]) for r in meus if not r.get("protocolo") and not _dos_eua(r)}
    outros = [d for d in agora.get("documentos") or [] if d["categoria"] == fato and d["data"] >= desde and (d["ticker"][:4], d["data"]) not in com_resumo and _protocolo(d["link"]) not in ja]
    return sorted([*meus, *outros], key=lambda d: (d["data"], d.get("hora") or ""), reverse=True)


_PROVENTO = re.compile(r"dividendo|juros sobre (o )?capital próprio|\bJCP\b", re.I)
_VALOR = re.compile(r"R\$ ?\d[\d.]*(?:,\d+)?(?: (?:mil|milhão|milhões|bilhão|bilhões)\b)?")


def com_atas(docs: list[dict]) -> list[dict]:
    """A ata da reunião que repete o provento de outro documento da empresa (o mesmo valor em R$) vira um segundo link no cartão dele
    (30/12/2026: PRIO3 aparecia 3 vezes). Nenhum documento se perde; ata com assunto ou valor próprio continua sozinha."""
    def valores(d):
        return set(_VALOR.findall(d["resumo"])) if d.get("resumo") and _PROVENTO.search(f"{d['titulo']} {d['resumo']}") else set()
    donos, saida = [d for d in docs if d["categoria"] != ATA and valores(d)], []
    atas = {id(d): next((n for n, o in enumerate(donos) if valores(o) & valores(d)), None) for d in docs if d["categoria"] == ATA}
    for d in docs:
        if atas.get(id(d)) is None:
            links = [a["link"] for a in docs if d in donos and atas.get(id(a)) == donos.index(d)]
            saida.append({**d, "atas": links} if links else d)
    return saida


def _resumos() -> list[dict]:
    return json.loads(RESUMOS.read_text(encoding="utf-8"))["resumos"]


def da_lista(tickers: list[str], base: dict | None, hoje: dt.date, resumos: list[dict] | None = None, agora: dict | None = None) -> list[dict]:
    """O que mudou nas ações da lista: primeiro as etapas, depois os documentos, do mais novo para o mais antigo."""
    base, agora, desde = base or {}, agora or {}, f"{hoje - dt.timedelta(days=JANELA)}"
    do_dia = f"{hoje - dt.timedelta(days=DO_DIA)}"
    prontos = {r.get("protocolo") or (r["ticker"], r["data"], r["titulo"]): r for r in [*(_resumos() if resumos is None else resumos), *(agora.get("resumos") or [])]}.values()
    etapas, papeis, vistas = [], [], set()
    for t in tickers:
        nome = t.removesuffix(".SA")
        if m := (base.get("etapas") or {}).get(t):
            etapas.append({"ticker": nome, "etapas": m})
        if not t.endswith(".SA"):                                # EUA: só o documento da SEC já resumido em português
            papeis += [{**r, "ticker": nome} for r in prontos if r["ticker"] == nome and _dos_eua(r) and desde <= r["data"] <= f"{hoje}"]
            continue
        if nome[:4] in vistas:          # BBDC3 e BBDC4: o documento é um só
            continue
        vistas.add(nome[:4])
        meus = [{**r, "ticker": nome} for r in prontos if r["ticker"][:4] == nome[:4] and not _dos_eua(r) and desde <= r["data"] <= f"{hoje}"]
        ja = {str(r["protocolo"]) for r in meus if r.get("protocolo")}           # com o número do documento, o resumo substitui só ele
        com_resumo = {(r["data"], r["categoria"]) for r in meus if not r.get("protocolo")}
        cnpj = (base.get("cnpj") or {}).get(nome)
        outros = []
        for d in [*(d for d in agora.get("documentos") or [] if d["ticker"][:4] == nome[:4]), *(d for d in base.get("documentos") or [] if cnpj and d["cnpj"] == cnpj)]:
            numero = _protocolo(d["link"])
            if desde <= d["data"] and (d["data"], d["categoria"]) not in com_resumo and not (numero and numero in ja):
                outros.append({**d, "ticker": nome})
                ja.add(numero)
        todos = sorted(com_atas(meus) + outros, key=lambda d: (d["data"], "resumo" in d), reverse=True)
        papeis += [d for n, d in enumerate(todos) if d["data"] >= do_dia or n < POR_ACAO]
    return etapas + sorted(papeis, key=lambda d: d["data"], reverse=True)


CSS = """<style>
.nov { display:grid; gap:8px; } .nov > div { background:#161e31; border-left:3px solid #475569; border-radius:10px; padding:10px 12px; }
.nov .topo { display:flex; justify-content:space-between; font-size:13px; color:#94a3b8; } .nov b { color:#f1f5f9; font-size:15px; }
.nov p { margin:3px 0 0; font-size:15px; line-height:1.4; color:#e2e8f0; } .nov p.res { color:#b6c2d4; font-size:14px; }
.nov a { display:inline-block; margin-top:4px; font-size:14px; color:#7dd3fc; text-decoration:none; } .nov a.ata { margin-left:18px; } .nov-fonte { font-size:12px; color:#94a3b8; margin:8px 0 0; }
.nov-titulo { font-size:19px; font-weight:600; color:#f1f5f9; margin:14px 0 0; text-align:center; } .nov-titulo b { font-weight:800; color:#fff; letter-spacing:.02em; } .nov-titulo i { font-style:normal; color:#22f07a; }
.nov-titulo + .nov { gap:18px; margin-top:16px; } .nov-titulo + .nov > div { padding:15px 16px; }
.nov-titulo + .nov p { margin-top:8px; } .nov-titulo + .nov p.res { line-height:1.5; } .nov-titulo + .nov a { margin-top:12px; }
</style>"""


def _dos_eua(d: dict) -> bool:
    return d["link"].startswith("https://www.sec.gov/Archives/")


def _link_oficial(link: str) -> bool:
    return link.startswith(("https://www.sec.gov/Archives/", "https://www.rad.cvm.gov.br/", "https://filemanager-cdn.mziq.com/", "https://api.mziq.com/"))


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
        atas = [x for x in i.get("atas", ()) if _link_oficial(x)]
        link += "".join(f"<a class='ata' href='{esc(x, quote=True)}' target='_blank' rel='noopener'>Ver ata{f' {n}' if len(atas) > 1 else ''} ›</a>" for n, x in enumerate(atas, 1))
        partes.append(f"<div><div class='topo'><b>{esc(i['ticker'])}</b><span>{esc(i['categoria'])}, {dia:%d/%m}</span></div>"
                      f"<p>{esc(i['titulo'])}</p>{resumo}{link}</div>")
    origens = [o for o, tem in (("CVM e site de investidores da empresa", any("titulo" in i and not _dos_eua(i) for i in itens)), ("SEC, em inglês", any("titulo" in i and _dos_eua(i) for i in itens))) if tem]
    fonte = f"Documentos: {'; '.join(origens)}. Resumos do FINTAI." if any("titulo" in i for i in itens) else "Etapas: conta do app no fechamento."
    corpo = re.sub(r"\$ (?=\d)", "$\u00a0", "".join(partes))          # o cifrão nunca se separa do número na virada da linha
    return f"{CSS}<div class='nov'>{corpo}</div><p class='nov-fonte'>{fonte}</p>"


# "FINTAI Resumos" é o nome do serviço (30/12/2026, decisão do usuário): fato relevante é o documento público; o resumo é nosso
TITULO = "<div class='nov-titulo'><b>FINT<i>AI</i></b> Resumos</div>"


def fatos_em_html(itens: list[dict]) -> str:
    """Tela inicial, para todos. O botão de rolar é tela/rolar.js."""
    return em_html(itens).replace(f"<span>{CATEGORIAS[0]}, ", "<span>").replace("<div class='nov'>", f"{TITULO}<div class='nov'>", 1)
