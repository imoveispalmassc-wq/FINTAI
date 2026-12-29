"""Busca pelo nome da empresa na caixa de tickers (23/12/2026, pedido do usuário): "Petrobras" -> PETR4, PETR3, PBR...

Só acha o ticker (busca gratuita do Yahoo Finance): nenhum número da tela sai daqui, e o app nunca escolhe pela pessoa.
Ticker digitado direto continua abrindo como sempre, mesmo com a busca fora do ar.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from utils.lista_asia import procurar as na_asia

PASTA = Path(__file__).resolve().parent
MAX_OPCOES = 8
_B3 = re.compile(r"^[A-Z0-9]{4}\d{1,2}\.SA$")            # fora o fracionário e outros sufixos (PETR4F, AXIA3Q)
BOLSAS = {"SAO": "B3", "NYQ": "NYSE", "NMS": "Nasdaq", "NGM": "Nasdaq", "NCM": "Nasdaq", "ASE": "NYSE American",
          "PNK": "EUA, balcão"}
CLASSES = {"3": "ON", "4": "PN", "5": "PNA", "6": "PNB", "11": "Unit", "31": "BDR", "32": "BDR", "33": "BDR",
           "34": "BDR", "35": "BDR"}
# nome popular que o Yahoo não reconhece -> termo que ele reconhece (só o termo da busca; o resultado vem do Yahoo)
APELIDOS = {"nubank": "nu holdings", "mercado livre": "mercadolibre", "eletrobras": "axia energia", "magalu": "magazine luiza",
            "google": "alphabet", "natura": "natura &co", "vivo": "VIVT3", "inter": "INTR", "banco inter": "INTR",
            "droga raia": "raia drogasil", "drogasil": "raia drogasil", "rd saude": "raia drogasil",
            "rede dor": "rede d or", "mc donalds": "mcdonalds"}


def simplificar(texto: str) -> str:
    """Minúsculas, sem acento e sem espaço sobrando: o Yahoo acha "petrobras", mas não "Petrobrás"."""
    s = unicodedata.normalize("NFKD", texto)
    return " ".join("".join(c for c in s if not unicodedata.combining(c)).lower().split())


def conhecidos() -> set[str]:
    """Tickers que o app já acompanha: abrem direto, sem consultar a busca."""
    try:
        lista = json.loads((PASTA / "guidance_tickers.json").read_text(encoding="utf-8"))
        return {str(t).upper() for t in lista}
    except (OSError, ValueError):
        return set()


@lru_cache(maxsize=1)
def codigos_antigos() -> dict[str, dict]:
    """{"TRPL4": {"nome", "atuais"}}: códigos que não negociam mais e os atuais da MESMA empresa (mesmo CNPJ no cadastro da
    CVM). Empresa comprada por outra fica fora: lá o código novo é de outra companhia."""
    try:
        empresas = json.loads((PASTA / "codigos_antigos.json").read_text(encoding="utf-8"))["empresas"]
    except (OSError, ValueError, KeyError):
        return {}
    return {a: {"nome": e["nome"], "atuais": e["atuais"]} for e in empresas.values() for a in e["antigos"]}


@lru_cache(maxsize=1)
def _dados_em() -> dict[str, str]:
    try:
        empresas = json.loads((PASTA / "codigos_antigos.json").read_text(encoding="utf-8"))["empresas"]
    except (OSError, ValueError, KeyError):
        return {}
    return {n: e["dados_em"] for e in empresas.values() if e.get("dados_em") for n in e["atuais"]}


def codigo_dos_dados(ticker: str) -> str:
    """Código em que os dados oficiais estão gravados (INBR34.SA -> INBR32.SA); o próprio ticker nas demais. Só para troca de código 1 por 1:
    o que é "por ação" vale igual nos dois. O registro antigo fica onde está, e o robô da CVM continua achando a empresa por ele."""
    base = ticker.upper().removesuffix(".SA")
    return _dados_em()[base] + ticker[len(base):] if base in _dados_em() else ticker


def codigo_que_negocia(ticker: str) -> str:
    """O inverso, para os robôs de preço: INBR32.SA parou de negociar, o preço está em INBR34.SA."""
    base = ticker.upper().removesuffix(".SA")
    novo = next((n for n, velho in _dados_em().items() if velho == base), None)
    return novo + ticker[len(base):] if novo else ticker


def codigo_antigo(ticker: str) -> dict | None:
    """{"ticker", "nome", "opcoes"} se o código mudou; None nos demais. A pessoa escolhe o novo, o app nunca troca sozinho."""
    t = ticker.strip().upper().removesuffix(".SA")
    achado = codigos_antigos().get(t)
    return achado and {"ticker": t, "nome": achado["nome"], "opcoes": [
        {"ticker": n, "nome": "", "bolsa": "B3" + (f", {c}" if (c := CLASSES.get(n[4:])) else "")} 
        for n in sorted(achado["atuais"], key=lambda n: n[4:] != t[4:])]}         # a mesma classe da antiga vem na frente


def tipo(texto: str, sabidos: set[str]) -> str:
    """"ticker": abre direto. "nome": só pode ser nome. "duvida": letras que servem para os dois (VALE, WEG) ou o começo de um deles."""
    t = texto.strip().upper()
    if t in sabidos or re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}[A-Z]?", t):
        return "ticker"
    if re.search(r"\s|[^\x00-\x7f]|['&]", t):
        return "nome"
    if re.search(r"[.\-^=]", t):                         # PETR4.SA, BRK-B, ^BVSP; "coca-cola" é nome
        return "nome" if re.fullmatch(r"[A-Z]{3,}-[A-Z]{4,}", t) else "ticker"
    return "duvida" if len(t) <= 5 else "nome"


def separar(entrada: str, sabidos: set[str]) -> list[str]:
    """Cada ação digitada na caixa. A vírgula sempre separa; o espaço só separa tickers ("PETR4 MU"), nunca nome de empresa
    ("Banco do Brasil"). Com um ticker da B3 no meio, letras curtas também separam ("PETR4 vale")."""
    out = []
    for parte in (p.strip() for p in entrada.split(",")):
        palavras = parte.split()
        tipos = {tipo(p, sabidos) for p in palavras}
        tem_b3 = any(re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}(\.SA)?", p.upper()) for p in palavras)
        if len(palavras) > 1 and (tipos == {"ticker"} or (tem_b3 and "nome" not in tipos)):
            out.extend(palavras)
        elif parte:
            out.append(parte)
    return list(dict.fromkeys(out))


def _opcoes(achados: list[dict]) -> list[dict]:
    out, vistos = [], set()
    for a in achados:
        s, bolsa = str(a.get("symbol") or "").upper(), a.get("exchange")
        if a.get("quoteType") != "EQUITY" or bolsa not in BOLSAS or s in vistos or (bolsa == "SAO" and not _B3.match(s)):
            continue
        vistos.add(s)
        curto = s.removesuffix(".SA")
        classe = CLASSES.get(re.sub(r"^.{4}", "", curto)) if bolsa == "SAO" else None
        out.append({"ticker": curto, "nome": " ".join(str(a.get("longname") or a.get("shortname") or curto).split()),
                    "bolsa": BOLSAS[bolsa] + (f", {classe}" if classe else "")})
    ordem = lambda o: 0 if o["bolsa"].startswith("B3") else 2 if "balcão" in o["bolsa"] else 1  # noqa: E731
    return sorted(out, key=ordem)


def buscar(texto: str, consultar) -> list[dict]:
    """O que o Yahoo achou no Brasil e nos EUA e, no fim, a ação da lista Ásia com esse nome ("samsung"; 29/12/2026)."""
    da_asia = na_asia(simplificar(texto))
    try:
        achadas = _no_yahoo(texto, consultar)
    except Exception:
        if not da_asia:
            raise
        achadas = []
    return achadas[:MAX_OPCOES - len(da_asia)] + da_asia


def _no_yahoo(texto: str, consultar) -> list[dict]:
    """[{ticker, nome, bolsa}] para o nome digitado, B3 primeiro. `consultar(termo, aproximada)` devolve os achados do
    Yahoo; erro dele sobe para quem chama (busca fora do ar não é "nada encontrado")."""
    q = simplificar(texto)
    termo = APELIDOS.get(q, q)
    achadas = _opcoes(consultar(termo, False))
    if not achadas and termo.startswith("banco "):
        achadas = _opcoes(consultar(termo.removeprefix("banco "), False))
    if not achadas:
        achadas = _opcoes(consultar(termo, True))         # erro de digitação: "nvidea"
    if achadas and " " in termo and not any(o["bolsa"].startswith("B3") for o in achadas):
        # "itau unibanco" traz só a dos EUA: procura pela 1ª palavra e aceita só a MESMA empresa
        nomes = {o["nome"] for o in achadas}
        tem = {o["ticker"] for o in achadas}
        mais = [o for o in _opcoes(consultar(termo.split()[0], False)) if o["nome"] in nomes and o["ticker"] not in tem]
        achadas = [o for o in mais if o["bolsa"].startswith("B3")] + achadas
    return achadas


def resolver(texto: str, sabidos: set[str], procurar) -> dict:
    """`sabidos`: tickers da lista do app, da lista da pessoa e os já escolhidos nesta visita.
    {"ticker": abre este ou None, "opcoes": [...], "falhou": bool}. `procurar(texto)` = `buscar` com memória, ou None
    quando a busca está fora do ar."""
    if antigo := codigo_antigo(texto):
        return {"ticker": None, "opcoes": antigo["opcoes"], "falhou": False, "antigo": antigo}
    t, qual = texto.strip().upper(), tipo(texto, sabidos)
    if qual == "ticker":
        return {"ticker": t, "opcoes": [], "falhou": False}
    achadas = procurar(simplificar(texto))
    if qual == "duvida":
        # a caixa abre enquanto a pessoa digita: "VAL" pode ser a Valaris ou o começo de "VALE3". Letras soltas fora da
        # lista conhecida nunca abrem sozinhas (abrir também faz pedido na fila pública): viram opção para tocar
        achadas = sorted(achadas or [], key=lambda o: 0 if o["bolsa"].startswith("B3") else 1 if o["ticker"] == t else 2)
        if not any(o["ticker"] == t for o in achadas):    # a busca nem sempre traz o próprio ticker: dá para abrir assim mesmo
            achadas = [*achadas[:MAX_OPCOES - 1], {"ticker": t, "nome": "", "bolsa": ""}]
    return {"ticker": None, "opcoes": (achadas or [])[:MAX_OPCOES], "falhou": achadas is None}


def trocar(entrada: str, texto: str, ticker: str, sabidos: set[str] = frozenset()) -> str:
    """Troca o nome digitado pelo ticker escolhido, sem mexer no resto da caixa nem repetir ticker."""
    novos = [ticker if p == texto else p for p in separar(entrada, sabidos)]
    return ", ".join(dict.fromkeys(novos))
