"""Biblioteca dos números que só o Yahoo fornece (lucro e receita sem fonte oficial, ações, dívida, estimativas), pedida pelo
usuário em 29/12/2026: "salva no final do pregão e revisa no dia seguinte". O preço fica em `utils/fechamentos.py`.

Onde fica: ramo `dados-fechamentos`, pasta `numeros/`, um arquivo por ticker. O robô `fechamentos.yml` grava; o app só lê, e só o
grupo que o Yahoo deixou de mandar naquela hora. Número oficial (CVM, SEC) continua na frente, como sempre.

Regras da gravação:
- salva no fim do pregão e lê de novo no dia seguinte: igual, fica conferido; diferente, vale o da revisão;
- valor já conferido só é trocado quando o novo aparece igual em duas leituras seguidas (ou insiste por 3 dias). Estimativa de
  analista muda sempre: vale a mais nova;
- grupo vazio ou lido pela metade nunca apaga o salvo;
- não guarda nada que dependa da cotação (P/L, valor de mercado, DY).
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import logging
import sys
import time
from pathlib import Path

import pandas as pd

from calculos import normalizar_ticker
from utils.fechamentos import FONTE, RAMO, nome_arquivo, tickers_acompanhados

URL = f"https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/{RAMO}/numeros"
NUMEROS_DA_FICHA = ("trailingEps", "epsTrailingTwelveMonths", "sharesOutstanding", "impliedSharesOutstanding", "bookValue", "totalRevenue",
                    "totalDebt", "totalCash", "ebitda", "earningsGrowth", "revenueGrowth")
FICHA = NUMEROS_DA_FICHA + ("mostRecentQuarter", "currency", "country", "industry", "industryKey", "exchange", "fullExchangeName",
                            "exchangeTimezoneName", "longName", "shortName")
GRUPOS = {"ficha": FICHA, "datas": ("lpa_tri",), "trimestres": ("lucro_tri", "receita_tri", "divida"),
          "anos": ("lpa_anual", "receita_anual"), "estimativas": ("est_lucro", "est_receita", "est_cresc"),
          "agenda": ("earningsTimestampStart", "dividendDate")}      # datas do botão "Agenda" (utils/agenda.py); vêm na ficha
DA_FICHA = ("ficha", "agenda")
SEMPRE_O_MAIS_NOVO = ("estimativas", "agenda")
TOLERANCIA = 0.005
INSISTIU = 3             # dias com valor diferente do conferido até ele ser aceito mesmo sem duas leituras iguais
VALIDADE = 45            # dias: salvo há mais tempo que isso não vai para a tela
DATA_VALE = 10           # dias: o mesmo, para data de balanço e de pagamento
SIMULTANEOS = 3
PRAZO = 14 * 60
RECUSAS = 12             # ações seguidas sem nada: o Yahoo está recusando, a rodada para


# ------------------------------------------------------------ formato
def _vazio(v) -> bool:
    if isinstance(v, (pd.Series, pd.DataFrame)):
        return v.empty
    return v is None or v == {} or v == "" or (isinstance(v, float) and v != v)


def _simples(v):
    """Valor do pandas -> JSON (NaN vira null)."""
    if v is None or (not isinstance(v, (str, bool, dict, list)) and pd.isna(v)):
        return None
    if isinstance(v, (bool, str, dict, list)):
        return v
    v = float(v)
    return int(v) if v.is_integer() and abs(v) < 1e18 else v


def para_json(v):
    if _vazio(v):
        return None
    if isinstance(v, pd.Series):
        return {"serie": [[f"{pd.Timestamp(i):%Y-%m-%d}", _simples(x)] for i, x in v.items()]}
    if isinstance(v, pd.DataFrame):
        return {"tabela": {"linhas": [str(i) for i in v.index], "colunas": [str(c) for c in v.columns],
                           "valores": [[_simples(x) for x in linha] for linha in v.astype(object).to_numpy()]}}
    return _simples(v)


def de_json(v):
    if isinstance(v, dict) and "serie" in v:
        return pd.Series([x for _, x in v["serie"]], index=pd.DatetimeIndex([d for d, _ in v["serie"]]), dtype=float)
    if isinstance(v, dict) and "tabela" in v:
        t = v["tabela"]
        return pd.DataFrame(t["valores"], index=t["linhas"], columns=t["colunas"])
    return v


def iguais(a, b) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(iguais(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(iguais(x, y) for x, y in zip(a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= TOLERANCIA * max(abs(a), abs(b))
    return a == b


def agrupar(info: dict | None, lentos: dict | None) -> dict:
    """O que o Yahoo respondeu, por grupo, em JSON. Grupo sem nada fica fora."""
    saida = {}
    for grupo, campos in GRUPOS.items():
        origem = (info if grupo in DA_FICHA else lentos) or {}
        valores = {c: x for c in campos if (x := para_json(origem.get(c))) is not None}
        if grupo == "ficha" and not valores.keys() & set(NUMEROS_DA_FICHA):
            continue
        if valores:
            saida[grupo] = valores
    return saida


# ------------------------------------------------------------ gravação (robô)
def juntar(reg: dict | None, lidos: dict, agora: dt.datetime, ticker: str = "", inteiro: bool = True) -> tuple[dict, list[str]]:
    """Registro com a leitura de agora. Devolve também o que mudou de valor, para o relatório. `inteiro=False` (alguma consulta
    falhou): grupo que veio sem um campo já salvo é ignorado, porque o Yahoo pode só não ter respondido."""
    reg = json.loads(json.dumps(reg)) if reg else {"ticker": ticker, "fonte": FONTE, "grupos": {}}
    quando, mudou = f"{agora:%Y-%m-%d}", []
    for grupo, v in lidos.items():
        salvo = reg["grupos"].get(grupo)
        if salvo and not inteiro and salvo["valores"].keys() - v.keys():
            continue
        novo = {"visto": quando, "conferido": False, "valores": v}
        if salvo is None:
            reg["grupos"][grupo] = novo
        elif iguais(salvo["valores"], v):
            reg["grupos"][grupo] = {"visto": quando, "conferido": True, "valores": salvo["valores"]}
        elif not salvo["conferido"] or grupo in SEMPRE_O_MAIS_NOVO:
            reg["grupos"][grupo] = novo
            if grupo not in SEMPRE_O_MAIS_NOVO:
                mudou.append(grupo)
        else:
            espera = salvo.get("espera")
            desde = (espera or {}).get("desde") or quando
            repetiu = bool(espera) and iguais(espera["valores"], v)
            if repetiu or (agora.date() - dt.date.fromisoformat(desde)).days >= INSISTIU:
                reg["grupos"][grupo] = {**novo, "conferido": repetiu}
                mudou.append(grupo)
            else:              # o salvo continua valendo; o Yahoo segue respondendo, então a data anda
                reg["grupos"][grupo] = {**salvo, "visto": quando, "espera": {"desde": desde, "valores": v}}
    return reg, mudou


def gravar(pasta: Path, ticker: str, reg: dict) -> bool:
    """Um grupo por linha, para o histórico do git guardar só o que mudou."""
    cab = json.dumps({k: v for k, v in reg.items() if k != "grupos"}, ensure_ascii=False)
    texto = (cab[:-1] + ', "grupos": {\n'
             + ",\n".join(f"{json.dumps(g)}: {json.dumps(reg['grupos'][g], ensure_ascii=False, separators=(',', ':'))}" for g in GRUPOS if g in reg["grupos"])
             + "\n}}\n")
    arq = pasta / nome_arquivo(ticker)
    if arq.exists() and arq.read_text(encoding="utf-8") == texto:
        return False
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(texto, encoding="utf-8")
    tmp.replace(arq)
    return True


def _do_yahoo(app):
    """As mesmas consultas da tela (`app._dados_lentos`) e a ficha."""
    def ler(ticker: str) -> tuple[dict, bool]:
        import yfinance as yf
        inteiro = True
        try:
            lentos = app._dados_lentos(ticker)
        except Exception as e:  # noqa: BLE001 - leitura parcial vem em `reserva`
            lentos, inteiro = getattr(e, "reserva", None), False
        try:
            info = dict(yf.Ticker(ticker).info or {})
        except Exception:  # noqa: BLE001
            info = {}
        return agrupar(info, lentos), inteiro
    return ler


def atualizar(pasta: Path, tickers: list[str], agora: dt.datetime, ler, *, prazo: float = PRAZO, relogio=time.monotonic) -> dict:
    """Quem está há mais tempo sem leitura vai primeiro: rodada interrompida continua na próxima."""
    pasta.mkdir(parents=True, exist_ok=True)
    regs, rel = {}, {"total": len(tickers), "lidas": 0, "mudaram": [], "sem_dado": [], "nao_lidas": [], "ilegiveis": []}
    for t in tickers:
        arq = pasta / nome_arquivo(t)
        if arq.exists():
            try:
                regs[t] = json.loads(arq.read_text(encoding="utf-8"))
            except ValueError:
                rel["ilegiveis"].append(t)         # nunca sobrescreve um arquivo que não conseguiu ler
    def ultima(t):
        return max((g["visto"] for g in (regs.get(t) or {}).get("grupos", {}).values()), default="")
    fila = sorted((t for t in tickers if t not in rel["ilegiveis"]), key=ultima)
    inicio, vazias = relogio(), 0
    with cf.ThreadPoolExecutor(SIMULTANEOS) as ex:
        for i in range(0, len(fila), SIMULTANEOS):
            lote = fila[i:i + SIMULTANEOS]
            if relogio() - inicio > prazo or vazias >= RECUSAS:
                rel["nao_lidas"] = fila[i:]
                break
            for t, (lidos, inteiro) in zip(lote, ex.map(ler, lote)):
                if not lidos:
                    rel["sem_dado"].append(t)
                    vazias += 1
                    continue
                vazias, rel["lidas"] = 0, rel["lidas"] + 1
                reg, mudou = juntar(regs.get(t), lidos, agora, t, inteiro)
                gravar(pasta, t, reg)
                if mudou:
                    rel["mudaram"].append(f"{t} ({', '.join(mudou)})")
    return rel


def relatorio(rel: dict) -> str:
    def lista(xs):
        return ", ".join(xs) or "nenhuma"
    return "\n".join(["## Biblioteca dos outros números do Yahoo", "", f"- Ações: {rel['total']} · lidas: {rel['lidas']}",
                      f"- Valor novo na revisão: {lista(rel['mudaram'])}", f"- Sem resposta: {lista(rel['sem_dado'])}",
                      f"- Ficaram para a próxima rodada: {lista(rel['nao_lidas'])}",
                      f"- Arquivo ilegível, não mexido: {lista(rel['ilegiveis'])}"]) + "\n"


# ------------------------------------------------------------ leitura (app)
def datas_salvas(salvo: dict | None, hoje: dt.date, fuso: str = "UTC") -> dict:
    """{"balanco", "pagamento"} do grupo "agenda", em AAAA-MM-DD. O Yahoo manda o instante: o balanço vai para o dia da bolsa, o pagamento é um dia.
    Data que o Yahoo não repete há mais de DATA_VALE dias não vai para a tela."""
    g = ((salvo or {}).get("grupos") or {}).get("agenda")
    if not g or (hoje - dt.date.fromisoformat(g["visto"])).days > DATA_VALE:
        return {}
    v = g["valores"]
    ficha = (((salvo or {}).get("grupos") or {}).get("ficha") or {}).get("valores") or {}
    zonas = {"earningsTimestampStart": ficha.get("exchangeTimezoneName") or fuso, "dividendDate": "UTC"}
    nomes = {"earningsTimestampStart": "balanco", "dividendDate": "pagamento"}
    return {nomes[c]: f"{pd.Timestamp(v[c], unit='s', tz='UTC').tz_convert(z):%Y-%m-%d}" for c, z in zonas.items() if isinstance(v.get(c), (int, float))}


def ler_salvo(ticker: str, *, get=None) -> dict | None:
    """None = ticker fora da biblioteca. Falha de rede levanta exceção, para não ficar guardada como "não existe"."""
    if get is None:
        import requests
        get = requests.get
    r = get(f"{URL}/{nome_arquivo(ticker)}", timeout=6)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def grupos_vazios(d: dict) -> list[str]:
    """Grupos em que o Yahoo não mandou nada agora. Um campo só faltando não conta: pode ser que o dado não exista mais (empresa que
    passou a ter prejuízo fica sem crescimento do lucro), e o salvo mostraria um número velho."""
    ficha = d.get("info") or {}
    vazios = ["ficha"] if not any(ficha.get(c) is not None for c in NUMEROS_DA_FICHA) else []
    return vazios + [g for g, campos in GRUPOS.items() if g not in DA_FICHA and all(_vazio(d.get(c)) for c in campos)]


def completar(d: dict, salvo: dict | None, hoje: dt.date, desdobrou_em: dt.date | None = None) -> dict:
    """Põe nos grupos vazios o último valor salvo e a data dele (`numeros_salvos_em`, a mais antiga entre os usados). Salvo há mais de
    VALIDADE dias, ou antes de um desdobramento (outra base de ações), não entra."""
    usados, d = [], dict(d)
    for grupo in grupos_vazios(d):
        g = ((salvo or {}).get("grupos") or {}).get(grupo)
        if not g:
            continue
        visto = dt.date.fromisoformat(g["visto"])
        if (hoje - visto).days > VALIDADE or (desdobrou_em and visto <= desdobrou_em):
            continue
        valores = {k: de_json(v) for k, v in g["valores"].items()}
        if grupo == "ficha":
            d["info"] = {**valores, **{k: v for k, v in (d.get("info") or {}).items() if v is not None}}
        else:
            d.update(valores)
        usados.append(visto)
    if usados:
        d["numeros_salvos_em"] = f"{min(usados):%d/%m/%Y}"
    return d


def main(argv: list[str] | None = None) -> int:
    from utils.registro_estudo import carregar_app
    p = argparse.ArgumentParser()
    p.add_argument("--pasta", required=True)
    p.add_argument("--tickers", default="", help="separados por vírgula; vazio = todos os acompanhados")
    p.add_argument("--relatorio", default="")
    a = p.parse_args(argv)
    logging.getLogger("streamlit").setLevel(logging.ERROR)
    tickers = [normalizar_ticker(t) for t in a.tickers.split(",") if t.strip()] or [t for t in tickers_acompanhados() if not t.startswith("^")]
    rel = atualizar(Path(a.pasta), tickers, dt.datetime.now(dt.timezone.utc), _do_yahoo(carregar_app()))
    texto = relatorio(rel)
    print(texto)
    if a.relatorio:
        with open(a.relatorio, "a", encoding="utf-8") as f:
            f.write(texto)
    return 2 if rel["lidas"] * 2 < rel["total"] else 0        # vermelho só depois de gravar o que foi lido


if __name__ == "__main__":
    sys.exit(main())
