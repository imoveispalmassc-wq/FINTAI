"""Fila de tickers novos pedidos por usuários do app público, guardada como Issues do GitHub.

O app (Streamlit Cloud) não tem permissão para gravar no repositório: só o robô, via GitHub
Actions, grava arquivo (utils/guidance_tickers.json, utils/queue_nao_validado.json etc.). Para
avisar o robô de um ticker novo sem tocar no conteúdo do repositório, o app abre (ou comenta, se
já existir) uma Issue com a label "fila-ticker" neste mesmo repositório — Issues são uma feature
do GitHub separada do conteúdo versionado, então isso não é "gravar no repositório".

Usa um token com permissão SÓ de "Issues: Read and write" (GITHUB_QUEUE_TOKEN), nunca com
permissão de conteúdo. O valor do token nunca aparece no código nem no log.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import ipaddress
import logging
import time

import requests

log = logging.getLogger("fila_tickers")

API = "https://api.github.com"
REPO = "imoveispalmassc-wq/fintai"
LABEL = "fila-ticker"
PREFIXO = "Fila: "
TIMEOUT = 8

# Limites (23/12/2026): cada ticker novo põe os robôs para trabalhar, inclusive com leitura paga. Pico real até aqui:
# 10 pedidos num dia, somando todo mundo.
JANELA = 24 * 3600
LIMITE_POR_PESSOA = 5
LIMITE_GERAL = 20
OK, LIMITE, FALHA = "ok", "limite", "falha"


def _cabecalho(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"}


def _buscar_issue(ticker: str, token: str) -> dict | None:
    titulo = f"{PREFIXO}{ticker}"
    r = requests.get(f"{API}/search/issues", headers=_cabecalho(token), timeout=TIMEOUT,
                     params={"q": f'repo:{REPO} is:issue is:open label:{LABEL} in:title "{titulo}"'})
    r.raise_for_status()
    return next((i for i in r.json().get("items", []) if i["title"] == titulo), None)


def _criar_issue(ticker: str, token: str) -> dict:
    agora = f"{dt.datetime.now(dt.timezone.utc):%d/%m/%Y %H:%M UTC}"
    r = requests.post(f"{API}/repos/{REPO}/issues", headers=_cabecalho(token), timeout=TIMEOUT,
                      json={"title": f"{PREFIXO}{ticker}", "labels": [LABEL],
                            "body": f"Pedido automático do app: alguém digitou **{ticker}**, sem guidance "
                                    f"verificado ainda.\n\nPrimeiro pedido: {agora}."})
    r.raise_for_status()
    return r.json()


def _comentar_issue(numero: int, token: str, corpo: str = "+1 pedido.") -> None:
    r = requests.post(f"{API}/repos/{REPO}/issues/{numero}/comments", headers=_cabecalho(token),
                      timeout=TIMEOUT, json={"body": corpo})
    r.raise_for_status()


def _pedidos_na_janela(token: str) -> int:
    """Quantas Issues da fila foram abertas nas últimas 24 h (abertas ou já fechadas). A contagem mora no GitHub:
    vale para todos os usuários e não zera quando o app reinicia."""
    r = requests.get(f"{API}/repos/{REPO}/issues", headers=_cabecalho(token), timeout=TIMEOUT,
                     params={"state": "all", "labels": LABEL, "sort": "created", "direction": "desc",
                             "per_page": LIMITE_GERAL})
    r.raise_for_status()
    corte = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=JANELA)
    return sum(dt.datetime.fromisoformat(i["created_at"].replace("Z", "+00:00")) >= corte for i in r.json())


def quem_pede(ip: str | None, sessao: str) -> str:
    """Identifica a pessoa pelo endereço de rede público ou, sem ele, pela sessão. Só o código embaralhado fica, e só
    na memória do app: nunca vai para Issue, arquivo ou log. IP privado é o do servidor da frente, igual para todo
    mundo, então não serve."""
    try:
        base = ip if ip and ipaddress.ip_address(ip).is_global else sessao
    except ValueError:
        base = sessao
    return hashlib.sha256(base.encode()).hexdigest()[:16]


def pessoa_pode(quem: str, ticker: str, memoria: dict, *, agora=time.time) -> bool:
    """Até LIMITE_POR_PESSOA tickers diferentes por pessoa em 24 h. Repetir o mesmo ticker não gasta outro."""
    corte = agora() - JANELA
    for p in list(memoria):
        memoria[p] = {t: q for t, q in memoria[p].items() if q >= corte}
        if not memoria[p]:
            del memoria[p]
    feitos = memoria.get(quem, {})
    return ticker in feitos or len(feitos) < LIMITE_POR_PESSOA


def anotar_pedido(quem: str, ticker: str, memoria: dict, *, agora=time.time) -> None:
    memoria.setdefault(quem, {}).setdefault(ticker, agora())


def pedir_ticker(ticker: str, token: str | None, *, buscar=None, criar=None, comentar=None, contar=None) -> str:
    """Registra um pedido de `ticker` na fila (abre a Issue, ou comenta numa já aberta para dar dedup
    e contar quantas vezes foi pedido). Nunca levanta exceção — uma falha na fila não pode travar a
    tela do usuário. OK se registrou; LIMITE se a fila já recebeu LIMITE_GERAL tickers novos em 24 h (não abre
    outra); FALHA se faltou token ou a API falhou."""
    if not token:
        return FALHA
    buscar, criar, comentar = buscar or _buscar_issue, criar or _criar_issue, comentar or _comentar_issue
    try:
        issue = buscar(ticker, token)
        if issue:
            comentar(issue["number"], token)
            return OK
        if (contar or _pedidos_na_janela)(token) >= LIMITE_GERAL:
            log.warning("fila: limite de %d tickers novos em 24 h atingido, %s ficou de fora", LIMITE_GERAL, ticker)
            return LIMITE
        criar(ticker, token)
        return OK
    except Exception as e:  # noqa: BLE001
        log.warning("fila: não consegui registrar %s (%s: %s)", ticker, e.__class__.__name__, e)
        return FALHA


def _listar_issues_abertas(token: str) -> list[dict]:
    issues, pagina = [], 1
    while True:
        r = requests.get(f"{API}/repos/{REPO}/issues", headers=_cabecalho(token), timeout=TIMEOUT,
                         params={"state": "open", "labels": LABEL, "per_page": 100, "page": pagina})
        r.raise_for_status()
        lote = r.json()
        issues += lote
        if len(lote) < 100:
            return issues
        pagina += 1


def listar_fila(token: str, *, buscar=None) -> list[dict]:
    """Issues abertas da fila: {"ticker", "numero", "pedidos" (1 + comentários), "criada_em"},
    da mais pedida para a menos pedida. Duplicatas (mesmo ticker) não existem: dedup já é feito
    na hora de pedir (pedir_ticker só cria issue nova se não achar uma aberta com o mesmo título)."""
    issues = (buscar or _listar_issues_abertas)(token)
    fila = [{"ticker": i["title"][len(PREFIXO):].strip(), "numero": i["number"],
            "pedidos": 1 + i.get("comments", 0), "criada_em": i.get("created_at")}
           for i in issues if i.get("title", "").startswith(PREFIXO)]
    return sorted(fila, key=lambda x: x["pedidos"], reverse=True)


def fechar_issue(numero: int, token: str, comentario: str, *, comentar=None, fechar=None) -> None:
    """Fecha a issue da fila, com um comentário explicando o resultado (validado ou travado)."""
    (comentar or _comentar_issue)(numero, token, comentario)
    r = (fechar or (lambda n, t: requests.patch(f"{API}/repos/{REPO}/issues/{n}", headers=_cabecalho(t),
                                                 timeout=TIMEOUT, json={"state": "closed"})))(numero, token)
    if r is not None:
        r.raise_for_status()
