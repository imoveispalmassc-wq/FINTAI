"""Bloco "Juros do Brasil" do Estudo (28/12/2026, pedido do usuário). Só informa: não aprova nem reprova.

Banco Central: Selic meta (SGS 432), IPCA em 12 meses (13522), meta de inflação (13521) e a previsão do mercado (Focus: Selic por reunião e IPCA dos
próximos 12 meses, medianas). Os juros futuros da B3 não entram: o site dela recusa leitura automática. De 2016 a 2026, a direção prevista no Focus
acertou 91% para a reunião seguinte e 83% para 4 reuniões à frente ("parada" a 4 reuniões, só 57%), mas não separou quem venceu o Ibovespa, por
isso não é regra. Parte que não veio some; nada é estimado no lugar. Datas: `utils/agenda_copom.json`, oficiais."""
from __future__ import annotations

import concurrent.futures as cf
import json
import time
from pathlib import Path

import pandas as pd
import requests

from utils.benchmarks import buscar_sgs

SELIC, IPCA_12M, META = 432, 13522, 13521
# Resolução CMN 5.141/2024: 3,00%, com 1,50 ponto para cada lado (bcb.gov.br/controleinflacao/metainflacao; mudança só com 36 meses de aviso).
# O SGS não traz a banda: ela só vale para esta meta. Meta diferente na série: a banda some até ser conferida.
BANDA = {3.0: (1.5, 4.5)}
MES = "jan fev mar abr mai jun jul ago set out nov dez".split()
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
FOCUS = "https://olinda.bcb.gov.br/olinda/servico/Expectativas/versao/v1/odata/"
AGENDA = Path(__file__).with_name("agenda_copom.json")


def reunioes() -> list[tuple[str, pd.Timestamp]]:
    """(nome no Focus, dia da decisão), em ordem."""
    a = json.loads(AGENDA.read_text(encoding="utf-8"))
    return [(f"R{i}/{ano}", pd.Timestamp(d)) for ano in sorted(k for k in a if k.isdigit()) for i, d in enumerate(a[ano], 1)]


def _focus(tabela: str, filtro: str) -> list[dict]:
    for tentativa in range(3):          # às vezes o Banco Central falha uma vez e responde na seguinte
        try:
            r = requests.get(f"{FOCUS}{tabela}?$top=5000&$filter={filtro} and baseCalculo eq 0&$orderby=Data&$format=json", timeout=15)
            r.raise_for_status()
            if linhas := r.json()["value"]:
                return linhas
            raise ValueError("Focus sem linhas")
        except Exception:  # noqa: BLE001
            if tentativa == 2:
                raise
            time.sleep(1 + tentativa)


def selic(serie: pd.Series, hoje: pd.Timestamp) -> dict:
    s = serie.sort_index()[lambda x: x.index <= hoje]
    if not len(s):
        return {}
    r, trocas = {"selic": float(s.iloc[-1])}, s[s.diff().fillna(0) != 0]
    if len(trocas):                      # quanto era antes da última mudança, e desde quando vale a de hoje
        r |= {"selicAntes": float(s[s.index < trocas.index[-1]].iloc[-1]), "selicDesde": f"{trocas.index[-1]:%d/%m/%Y}"}
    return r


def meta(centro: float) -> dict:
    return {"meta": centro, **({"banda": BANDA[centro]} if centro in BANDA else {})}


def inflacao(serie: pd.Series) -> dict:
    """O último IPCA de 12 meses e o do mês anterior, para comparar (pedido do usuário, 28/12/2026)."""
    s = serie.sort_index()
    nome = lambda d: f"{MES[d.month - 1]}/{d:%y}"      # noqa: E731
    r = {"inflacao": float(s.iloc[-1]), "mes": nome(s.index[-1])} if len(s) else {}
    if len(s) > 1 and s.index[-2] == s.index[-1] - pd.DateOffset(months=1):
        r |= {"inflacaoAntes": float(s.iloc[-2]), "mesAntes": nome(s.index[-2])}
    return r


def _quando(linhas: list[dict], ate: pd.Timestamp) -> dict[str, float]:
    """Mediana por reunião na última pesquisa até `ate`."""
    dias = [x["Data"] for x in linhas if x["Data"] <= f"{ate:%Y-%m-%d}"]
    return {x["Reuniao"]: float(x["Mediana"]) for x in linhas if dias and x["Data"] == max(dias)}


def previsao(linhas: list[dict], serie: pd.Series, hoje: pd.Timestamp) -> dict:
    """A última decisão contra o que se previa na véspera; as próximas reuniões; e o fim do ano, hoje e 3 meses atrás."""
    s = serie.sort_index()
    agora = selic(s, hoje).get("selic")
    previsto = _quando(linhas, hoje)
    if agora is None or not previsto:
        return {}
    pesquisa = max(x["Data"] for x in linhas if x["Data"] <= f"{hoje:%Y-%m-%d}")
    r, todas = {"decisoes": [], "pesquisa": f"{pd.Timestamp(pesquisa):%d/%m/%Y}"}, reunioes()
    if passadas := [(n, d) for n, d in todas if d < hoje]:
        n, d = passadas[-1]
        antes, depois = s[s.index <= d], s[(s.index > d) & (s.index <= hoje)]
        if len(antes) and len(depois):
            vespera = _quando(linhas, d - pd.Timedelta(days=1)).get(n)
            r["decisoes"].append({"dia": f"{d:%d/%m/%Y}", "selic": float(depois.iloc[0]), "mudou": round(float(depois.iloc[0] - antes.iloc[-1]), 2), "previsto": vespera})
    futuras = [(n, d, previsto[n]) for n, d in todas if d >= hoje and n in previsto]
    anterior, mudancas = agora, []
    for n, d, v in futuras:
        mudancas.append({"dia": f"{d:%d/%m/%Y}", "selic": v, "mudou": round(v - anterior, 2), "futura": True, "mes": MESES[d.month - 1], "ano": d.year})
        anterior = v
    primeira = next((m for m in mudancas if m["mudou"]), None)
    r["decisoes"] += mudancas[:2] + ([primeira] if primeira and primeira not in mudancas[:2] else [])
    if mudancas:
        r["primeira"] = {"tipo": "alta" if primeira["mudou"] > 0 else "queda", "mes": primeira["mes"]} if primeira else None
        fim = [(n, d, v) for n, d, v in futuras if d.year == futuras[-1][1].year][-1]
        r["fim"] = {"ano": fim[1].year, "selic": fim[2], "antes": _quando(linhas, hoje - pd.DateOffset(months=3)).get(fim[0])}
    return r


def completo(r: dict) -> bool:
    return all(k in r for k in ("selic", "inflacao", "meta", "ipcaPrevisto", "decisoes"))


def quadro(hoje: pd.Timestamp) -> dict:
    ha = lambda meses: hoje - pd.DateOffset(months=meses)      # noqa: E731
    pedidos = {
        "selic": lambda: buscar_sgs(SELIC, ha(24), hoje),
        "ipca": lambda: buscar_sgs(IPCA_12M, ha(4), hoje),
        "meta": lambda: buscar_sgs(META, ha(30), hoje),
        "focus": lambda: _focus("ExpectativasMercadoSelic", f"Data ge '{ha(4):%Y-%m-%d}'"),
        "ipca_previsto": lambda: _focus("ExpectativasMercadoInflacao12Meses", f"Data ge '{ha(1):%Y-%m-%d}' and Indicador eq 'IPCA' and Suavizada eq 'S'"),
    }
    veio = {}
    with cf.ThreadPoolExecutor(len(pedidos)) as ex:
        for nome, futuro in {n: ex.submit(f) for n, f in pedidos.items()}.items():
            try:
                veio[nome] = futuro.result()
            except Exception:  # noqa: BLE001, S112 - parte que falhou some da tela
                continue
    contas = (("selic", lambda v: selic(v, hoje)), ("ipca", inflacao), ("meta", lambda v: meta(float(v.sort_index().iloc[-1]))),
              ("ipca_previsto", lambda v: {"ipcaPrevisto": float(v[-1]["Mediana"])}), ("focus", lambda v: previsao(v, veio["selic"], hoje)))
    r = {}
    for nome, conta in contas:
        try:
            r |= conta(veio[nome])
        except Exception:  # noqa: BLE001, S112 - idem
            continue
    return r
