"""Robô da DATA OFICIAL do próximo resultado (pedido do usuário, 19/12/2026).

Roda na rodada diária do guidance, em passo próprio (`python -m utils.fetch_guidance datas-oficiais`), sem depender
dos outros passos. Para cada ticker com entrada ESTIMADA na biblioteca (`utils/proximo_resultado.json`) do trimestre do
guidance GAAP vigente, procura no 8-K/6-K (e exhibits) que a PRÓPRIA empresa arquivou na SEC depois do guidance se
ela já anunciou a data do resultado daquele trimestre. Achando, troca a estimada pela oficial
(`proximo_resultado.gravar_oficial`) com fonte + link. Não achando, a estimativa fica intacta.

Travas:
- Fonte oficial = documento da empresa na SEC (EUA). Yahoo e agregadores nunca valem nem atualizam a biblioteca
  (`fonte_oficial_valida`: só domínio sec.gov / cvm.gov.br, https).
- Data sem fonte identificável (link inválido ou sem acesso ao filing) não grava.
- Entrada já OFICIAL nunca é sobrescrita; estimativa nunca sobrescreve nada (regras de `proximo_resultado`).
- Oficial igual à estimada grava do mesmo jeito (o status muda, a data não).
- O texto precisa ligar a data ao MESMO trimestre do guidance (e ao ano fiscal, se citado) e usar verbo de
  futuro ("will announce/report..."): o "resultados divulgados em <data>" do próprio release não conta.

RI + confronto com a SEC (autorizado pelo usuário em 19/12/2026, `utils/ri_dominios.json`): muitos anúncios saem como
press release no site de RI, sem 8-K. Para o ticker com domínio de RI registrado, a busca tem 2 etapas: (a) ENCONTRAR
a data no domínio de RI (mesmo rigor de extração), que é só CANDIDATA; (b) CONFRONTAR com a SEC. SEC com a mesma data
-> oficial com as duas fontes; SEC com data diferente -> vale a da SEC e a divergência vai ao relatório; SEC sem nada ->
NÃO vira oficial: fica a estimativa, com a pendência marcada (`ri_pendente`) e registrada uma vez no relatório. Data só
de RI nunca é oficial. Só vale o domínio exato (ou subdomínio) do PRÓPRIO ticker; sem domínio registrado, só a SEC."""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
from pathlib import Path
from urllib.parse import urlparse

from utils import isolamento
from utils import proximo_resultado as pr

log = logging.getLogger("data_oficial")

DOMINIOS_OFICIAIS = ("sec.gov", "cvm.gov.br")
ARQ_RI = Path(__file__).resolve().parent / "ri_dominios.json"
MAX_PAGINAS_RI = 6
JANELA_MAX_DIAS = 200          # data anunciada além disso (após o documento) é descartada
MAX_DOCS_POR_TICKER = 4
ETAPA = "datas"
LIMITE_RI_S = 60               # limite de cada fonte, por ticker: RI travado não impede a SEC, nem o próximo ticker
LIMITE_SEC_S = 90
_MESES = {"january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
          "september": 9, "october": 10, "november": 11, "december": 12, "jan": 1, "feb": 2, "mar": 3, "apr": 4,
          "jun": 6, "jul": 7, "aug": 8, "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
_MES = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)"
_RE_MD = re.compile(rf"\b{_MES}\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s+(\d{{4}}))?\b", re.I)
_RE_DM = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+{_MES}\.?,?\s+(\d{{4}})\b", re.I)
_RE_FUTURO = re.compile(r"\b(?:will|to|plans? to|expects? to|intends? to|(?:is|are) scheduled to|scheduled to)\s+"
                        r"(?:\w+\s+){0,3}?(?:announce|report|release|publish|host|hold|discuss|webcast|present)\b", re.I)
_RE_INTRODUZ = re.compile(r"\b(?:on|for)\s+(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?$", re.I)
_RE_RESULTADO = re.compile(r"\b(?:results|earnings)\b", re.I)
_ORDINAIS = {"first": 1, "second": 2, "third": 3, "fourth": 4}


def fonte_oficial_valida(link: str | None) -> bool:
    """Só https em domínio oficial (sec.gov, cvm.gov.br e subdomínios). Yahoo, agregadores e domínios parecidos não."""
    try:
        u = urlparse((link or "").strip())
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and any(host == d or host.endswith("." + d) for d in DOMINIOS_OFICIAIS)


def dominios_ri(arq: Path | None = None) -> dict[str, str]:
    """{TICKER: domínio de RI} da configuração. Entrada sem domínio ou sem confirmação escrita não vale."""
    try:
        d = json.loads(Path(arq or ARQ_RI).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    saida = {}
    for t, v in (d.items() if isinstance(d, dict) else []):
        dom = (v.get("dominio") or "").strip().lower() if isinstance(v, dict) else ""
        if dom and (v.get("confirmacao") or "").strip() and re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,}", dom):
            saida[str(t).upper()] = dom
    return saida


def link_ri_valido(link: str | None, ticker: str, dominios: dict[str, str] | None = None) -> bool:
    """https no domínio EXATO de RI registrado para ESTE ticker (ou subdomínio dele). RI de outra empresa, domínio
    parecido (investors-micron.com.evil.com), Yahoo, agregador e rede social não valem, nem como candidata."""
    dom = (dominios if dominios is not None else dominios_ri()).get((ticker or "").upper())
    if not dom:
        return False
    try:
        u = urlparse((link or "").strip())
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host == dom or host.endswith("." + dom))


def comunicados_ri(ticker: str, dominio: str, *, get=None, max_paginas: int = MAX_PAGINAS_RI) -> list[tuple[str, str]]:
    """[(link, texto)] dos press releases mais recentes do domínio de RI do ticker. Melhor esforço: cada site de RI
    é montado de um jeito. Nunca sai do domínio registrado (links e redirecionamentos fora dele são descartados)."""
    import html as h
    from urllib.parse import urljoin

    import requests

    from utils.fetch_guidance import texto_de_html

    dominios = {ticker.upper(): dominio}

    def _get(url):
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (fintai; estudo)"}, timeout=(10, 20))
        r.raise_for_status()
        return r

    get = get or _get
    achados: list[str] = []
    erros: list[str] = []
    for caminho in ("/news-events/press-releases", "/news/press-releases", "/news-releases", "/"):
        base = f"https://{dominio}{caminho}"
        try:
            r = get(base)
        except Exception as e:  # noqa: BLE001
            erros.append(f"{caminho}: {_erro_curto(e)}")
            continue
        if not link_ri_valido(getattr(r, "url", base), ticker, dominios):
            erros.append(f"{caminho}: redirecionou para fora do domínio")
            continue
        for href in re.findall(r'href=["\']([^"\']+)["\']', r.text):
            url = urljoin(base, h.unescape(href)).split("#")[0]
            if link_ri_valido(url, ticker, dominios) and re.search(r"press-?release|news-?release|/news/", url, re.I) \
                    and url not in achados and url.rstrip("/") != base.rstrip("/"):
                achados.append(url)
        if achados:
            break
    saida = []
    for url in achados[:max_paginas]:
        try:
            r = get(url)
        except Exception as e:  # noqa: BLE001
            erros.append(_erro_curto(e))
            continue
        final = getattr(r, "url", url)
        if link_ri_valido(final, ticker, dominios):
            saida.append((final, texto_de_html(r.text)))
    if not saida:       # sem isto, RI bloqueado ou mudado de lugar pareceria "sem anúncio"
        isolamento.falha(ticker, ETAPA, f"RI {dominio}",
                         "nenhum comunicado lido: " + ("; ".join(erros) or "páginas abriram, mas sem link de comunicado"))
    return saida


def _erro_curto(e: Exception) -> str:
    codigo = getattr(getattr(e, "response", None), "status_code", None)
    return f"HTTP {codigo}" if codigo else e.__class__.__name__


def _periodo(periodo: str) -> tuple[int, int | None] | None:
    m = re.match(r"\s*(\d)T\s*(?:FY)?\s*(\d{4})?\s*$", periodo or "", re.I)
    return (int(m.group(1)), int(m.group(2)) if m.group(2) else None) if m else None


def _trimestres_citados(ctx: str) -> tuple[set[int], set[int]]:
    """(números de trimestre, anos fiscais) citados no trecho."""
    t = ctx.lower()
    qs = {n for w, n in _ORDINAIS.items() if re.search(rf"\b{w}\s+(?:fiscal\s+)?quarter\b|\bfiscal\s+{w}\s+quarter\b", t)}
    qs |= {int(x) for x in re.findall(r"\bf?q([1-4])\b", t)}
    anos = {int(x) for x in re.findall(r"\b(?:fiscal(?:\s+year)?|fy)\s*'?(20\d{2})\b", t)}
    anos |= {2000 + int(x) for x in re.findall(r"\bfy\s*'?(\d{2})\b", t)}
    return qs, anos


def _datas(texto: str, ref: dt.date):
    """Itera (posição, data) de datas em inglês; sem ano, usa o da referência (+1 se já passou)."""
    achadas = []
    for m in _RE_MD.finditer(texto):
        mes, dia, ano = _MESES[m.group(1).lower()], int(m.group(2)), m.group(3)
        achadas.append((m.start(), m.end(), mes, dia, int(ano) if ano else None))
    for m in _RE_DM.finditer(texto):
        achadas.append((m.start(), m.end(), _MESES[m.group(2).lower()], int(m.group(1)), int(m.group(3))))
    for ini, fim, mes, dia, ano in sorted(achadas):
        try:
            if ano is None:
                d = dt.date(ref.year, mes, dia)
                if d < ref:
                    d = dt.date(ref.year + 1, mes, dia)
            else:
                d = dt.date(ano, mes, dia)
        except ValueError:
            continue
        yield ini, fim, d


def extrair_data_anuncio(texto: str, periodo: str, doc_data: dt.date) -> tuple[str, str] | None:
    """Data (DD/MM/AAAA) que o texto ANUNCIA para o resultado do `periodo` (ex. "2T FY2027"), mais o trecho.

    Exige: verbo de futuro + "results/earnings" antes da data; trimestre citado igual ao do guidance (se citar
    outro, descarta; ano fiscal citado tem que bater); data depois do documento e em até JANELA_MAX_DIAS."""
    alvo = _periodo(periodo)
    if not texto or not alvo:
        return None
    t = re.sub(r"\s+", " ", texto)
    for ini, fim, d in _datas(t, doc_data):
        if not doc_data < d <= doc_data + dt.timedelta(days=JANELA_MAX_DIAS):
            continue
        antes = t[max(0, ini - 200):ini]
        ctx = t[max(0, ini - 300):fim + 60]
        # a data tem que ser a do evento ("on/for <data>"), não a de um replay ("through/until <data>")
        if not (_RE_INTRODUZ.search(antes) and _RE_FUTURO.search(antes) and _RE_RESULTADO.search(ctx)):
            continue
        qs, anos = _trimestres_citados(ctx)
        if qs != {alvo[0]} or (anos and alvo[1] and alvo[1] not in anos):
            continue
        return d.strftime("%d/%m/%Y"), ctx.strip()[-220:]
    return None


def candidatos(arq_prox: Path | None = None, arq_outlook: Path | None = None) -> list[dict]:
    """Tickers com entrada ESTIMADA do trimestre do guidance GAAP vigente (escopo inicial: os da biblioteca)."""
    from utils.outlook_trimestral_eua import base_lpa_outlook

    if arq_outlook is None:
        from tela.dados import ARQ_OUTLOOK_TRI as arq_outlook
    try:
        outlook = json.loads(Path(arq_outlook).read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    saida = []
    for t, c in sorted(outlook.items()):
        periodo = c.get("periodo") or ""
        base = c.get("lpa_base") or base_lpa_outlook(c.get("trecho"))
        e = pr.ler(t, periodo, arq_prox)
        if base == "GAAP" and e and not e.get("oficial"):
            saida.append({"ticker": t, "periodo": periodo, "doc_data": c.get("data") or "", "estimada": e["data"]})
    return saida


def _iso(br: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(br, "%d/%m/%Y").date()
    except ValueError:
        return None


def _achar_na_sec(docs, periodo, base, ler_anexo, cab, t, fg):
    """Primeiro anúncio do trimestre num 8-K/6-K da SEC: (data, trecho, link, doc) ou None."""
    lidos = 0
    for doc in docs:
        try:
            anexo = ler_anexo(doc, cab)
        except Exception as e:  # noqa: BLE001
            isolamento.falha(t, ETAPA, "SEC", f"não abriu {doc['form']} de {doc['data']} ({_erro_curto(e)})")
            continue
        lidos += 1
        if not anexo:
            continue
        link, texto = anexo
        achou = extrair_data_anuncio(texto, periodo, fg._data(doc["data"]) or base)
        if achou and fonte_oficial_valida(link):
            isolamento.leitura(t, ETAPA, "SEC", f"anúncio do {periodo}: {achou[0]}")
            return achou[0], achou[1], link, doc
        if achou:
            log.info("  data oficial %s: %s sem link oficial identificável - não gravada", t, achou[0])
    isolamento.leitura(t, ETAPA, "SEC", f"{lidos} de {len(docs)} documento(s) desde {base:%d/%m/%Y} lido(s), "
                                        f"sem anúncio da data do {periodo}")
    return None


def _achar_no_ri(t, periodo, base, dominios, comunicados):
    """Primeira data anunciada em press release do domínio de RI do ticker (só CANDIDATA): (data, link) ou None."""
    dom = dominios.get(t.upper())
    if not dom:
        return None
    itens = comunicados(t, dom)
    for link, texto in itens:
        if not link_ri_valido(link, t, dominios):
            continue
        achou = extrair_data_anuncio(texto, periodo, base)
        if achou:
            isolamento.leitura(t, ETAPA, f"RI {dom}", f"anúncio do {periodo}: {achou[0]} (candidata) em {link}")
            return achou[0], link
    if itens:
        isolamento.leitura(t, ETAPA, f"RI {dom}", f"{len(itens)} comunicado(s) lido(s), sem anúncio da data do {periodo}")
    return None


def atualizar(*, cabecalho=None, buscar_cik=None, buscar_docs=None, ler_anexo=None, arq_prox: Path | None = None,
              arq_outlook: Path | None = None, hoje: dt.date | None = None, max_docs: int = MAX_DOCS_POR_TICKER,
              prazo=None, dominios: dict[str, str] | None = None, comunicados=None) -> list[dict]:
    """Uma rodada. Devolve só o que merece relatório, cada item com `tipo`:
    "oficial" {ticker, periodo, data, estimada, fonte, link, trecho[, divergencia_ri]} (gravou oficial),
    "pendente" {ticker, periodo, data, estimada, link_ri} (data só no RI, SEC sem nada; anotada uma vez)."""
    import utils.fetch_guidance as fg

    cabecalho = cabecalho or fg.cabecalho_sec
    buscar_cik = buscar_cik or fg.cik_do_ticker
    buscar_docs = buscar_docs or fg.documentos_sec
    ler_anexo = ler_anexo or fg.anexo_sec
    comunicados = comunicados or comunicados_ri
    dominios = dominios_ri() if dominios is None else dominios
    cands = candidatos(arq_prox, arq_outlook)
    if not cands:
        return []
    cab = cabecalho()
    if not cab:
        isolamento.falha("todos", ETAPA, "SEC", "sem SEC_CONTACT_EMAIL (Secret do GitHub): datas não buscadas")
        return []
    limite = lambda s: s if prazo is None else min(s, prazo.restante())      # noqa: E731
    saida = []
    for c in cands:
        if prazo is not None and prazo.esgotado():
            isolamento.falha(c["ticker"], ETAPA, "todas", "prazo do passo esgotado: fica para a próxima rodada")
            continue
        t, periodo = c["ticker"], c["periodo"]
        base = _iso(c["doc_data"])
        if not base:
            continue
        # cada fonte com o seu limite: uma travada não impede a outra nem o próximo ticker
        try:                                      # etapa a: ENCONTRAR no RI (só candidata)
            ri = isolamento.rodar(limite(LIMITE_RI_S), lambda: _achar_no_ri(t, periodo, base, dominios, comunicados))
        except Exception as e:  # noqa: BLE001
            isolamento.falha(t, ETAPA, f"RI {dominios.get(t.upper(), '')}".strip(), e)
            ri = None

        def _na_sec():                            # etapa b: CONFRONTAR com a SEC
            empresa = buscar_cik(t, cab)
            if not empresa:
                raise LookupError("ticker não encontrado na SEC")
            cik, nome = empresa
            docs = [d for d in buscar_docs(cik, cab) if (fg._data(d["data"]) or dt.date.min) >= base][:max_docs]
            return nome, _achar_na_sec(docs, periodo, base, ler_anexo, cab, t, fg)

        try:
            nome, sec = isolamento.rodar(limite(LIMITE_SEC_S), _na_sec)
        except Exception as e:  # noqa: BLE001
            isolamento.falha(t, ETAPA, "SEC", e)
            continue      # SEC inacessível: não dá para confrontar, nada é afirmado
        if sec:
            data, trecho, link, doc = sec
            fonte = f"{nome}, Form {doc['form']} Exhibit 99.1 de {fg._data_br(doc['data'])} (SEC), acesso {doc['acc']}"
            diverg = None
            if ri and ri[0] == data:
                fonte += f"; confere com o press release do RI: {ri[1]}"
            elif ri:
                diverg = {"data_ri": ri[0], "link_ri": ri[1]}      # vale a SEC
            if pr.gravar_oficial(t, periodo, data, fonte, hoje=hoje, arq=arq_prox, link=link):
                item = {"tipo": "oficial", "ticker": t, "periodo": periodo, "data": data, "estimada": c["estimada"],
                        "fonte": fonte, "link": link, "trecho": trecho}
                if diverg:
                    item["divergencia_ri"] = diverg
                saida.append(item)
                log.info("  data oficial %s %s: %s (estimada era %s)", t, periodo, data, c["estimada"])
        elif ri and pr.marcar_ri_pendente(t, periodo, ri[0], ri[1], hoje=hoje, arq=arq_prox):
            saida.append({"tipo": "pendente", "ticker": t, "periodo": periodo, "data": ri[0],
                          "estimada": c["estimada"], "link_ri": ri[1]})
            log.info("  data %s %s: %s só no RI, aguardando a SEC", t, periodo, ri[0])
    return saida


def relatorio(itens: list[dict]) -> str:
    """Texto da rodada (vazio quando não houve novidade: nada de ruído)."""
    if not itens:
        return ""
    oficiais = [g for g in itens if g.get("tipo", "oficial") == "oficial"]
    pend = [g for g in itens if g.get("tipo") == "pendente"]
    linhas = []
    if oficiais:
        linhas += ["### Datas oficiais do próximo resultado gravadas nesta rodada", "",
                   "| Ticker | Trimestre | Data oficial | Estimada era | Fonte |", "|---|---|---|---|---|"]
        for g in oficiais:
            linhas.append(f"| {g['ticker']} | {g['periodo']} | {g['data']} | {g['estimada']} | [{g['fonte']}]({g['link']}) |")
        div = [g for g in oficiais if g.get("divergencia_ri")]
        if div:
            linhas += ["", "### Divergência SEC x RI (vale a data da SEC)", ""]
            for g in div:
                d = g["divergencia_ri"]
                linhas.append(f"- {g['ticker']} {g['periodo']}: SEC {g['data']}; RI {d['data_ri']} ([press release]({d['link_ri']}))")
    if pend:
        linhas += ["" if linhas else None, "### Data encontrada no RI, aguardando confirmação na SEC", ""]
        linhas = [x for x in linhas if x is not None]
        for g in pend:
            linhas.append(f"- {g['ticker']} {g['periodo']}: {g['data']} no [RI]({g['link_ri']}); segue a estimada "
                          f"({g['estimada']}) até a SEC confirmar")
    return "\n".join(linhas) + "\n"
