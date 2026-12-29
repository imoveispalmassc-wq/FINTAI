"""Biblioteca de fechamentos: o app deixa de quebrar quando o Yahoo falha ou manda o dia incompleto.

Onde fica: ramo `dados-fechamentos` (nunca a `main`), um arquivo por ticker em `fechamentos/`. O robô
(`.github/workflows/fechamentos.yml`) grava; o app só lê, e só quando precisa.

Regras da gravação (na dúvida, não grava e avisa):
- fonte: Yahoo Finance, a mesma cotação da tela. Nada é estimado;
- dia sem fechamento, com valor zerado ou com fechamento fora da mínima/máxima não entra;
- B3 à noite: o Yahoo demora horas para mandar a barra do dia. O fechamento oficial vem da ficha, com a mínima e a
  máxima do gráfico de 5 min do mesmo dia (`calculos.completar_ultimo_pregao`), e fica provisório até a barra chegar;
- pregão ainda aberto não entra. O dia gravado na mesma noite fica provisório (marca 1) e é confirmado na
  rodada seguinte;
- fechamento já confirmado nunca é trocado: diferença acima de TOLERANCIA vai para o relatório;
- desdobramento novo: o Yahoo refaz a série inteira, então o histórico é regravado, mas só se a mudança for
  exatamente a do fator anunciado.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import datetime as dt
import json
import math
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd

from calculos import completar_ultimo_pregao, cotacao_do_grafico, normalizar_ticker
from utils.busca_nome import codigo_que_negocia

RAMO = "dados-fechamentos"
URL = f"https://raw.githubusercontent.com/imoveispalmassc-wq/fintai/{RAMO}/fechamentos"
FONTE = "Yahoo Finance"
INDICES = ("^BVSP", "^IXIC", "^XCMP", "^GSPC", "^SP500TR")
CAMPOS = ("Open", "High", "Low", "Close", "Volume", "Dividends", "Stock Splits")
CADASTRO = ("currency", "exchange", "fullExchangeName", "longName", "shortName", "industry", "industryKey",
            "exchangeTimezoneName")            # só identificação: nenhum número financeiro
TOLERANCIA = 0.005       # diferença aceita entre o salvo e o Yahoo de hoje (0,5%)
SALTO = 0.60             # variação de um dia para o outro que só entra quando o pregão seguinte confirma
ANOS = 5
JANELA = 10              # últimas barras olhadas na tela
FECHA = {"America/New_York": dt.time(16, 30), "America/Sao_Paulo": dt.time(18, 30),      # com 30 min de folga
         "Asia/Tokyo": dt.time(16, 0), "Asia/Seoul": dt.time(16, 0), "Asia/Taipei": dt.time(14, 0), "Asia/Hong_Kong": dt.time(16, 40)}


# ------------------------------------------------------------ formato
def nome_arquivo(ticker: str) -> str:
    return ticker.upper().replace("^", "IDX_") + ".json"


def fuso_do(ticker: str) -> str:
    return "America/Sao_Paulo" if ticker.endswith(".SA") or ticker == "^BVSP" else "America/New_York"


def _num(v) -> float:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return math.nan
    return v if math.isfinite(v) else math.nan


def barra_boa(b) -> bool:
    """Fechamento, mínima e máxima presentes, positivos e coerentes entre si."""
    c, h, m = (_num(b.get(k)) for k in ("Close", "High", "Low"))
    return c > 0 and h > 0 and m > 0 and m * 0.999 <= c <= h * 1.001


def _linha(dia: dt.date, b, provisorio: bool) -> list:
    def r(k):
        v = _num(b.get(k))
        v = 0 if math.isnan(v) else float(f"{v:.7g}")      # o Yahoo entrega 7 algarismos de precisão
        return int(v) if v == int(v) else v
    abertura = r("Open") or r("Close")
    linha = [f"{dia:%Y-%m-%d}", abertura, r("High"), r("Low"), r("Close"), int(r("Volume")), r("Dividends"),
             r("Stock Splits")]
    return linha + [1] if provisorio else linha


def para_df(reg: dict | None) -> pd.DataFrame:
    """Registro salvo -> mesmo formato do Yahoo. O fechamento ajustado sai da conta padrão: cada dividendo
    desconta dividendo ÷ fechamento da véspera de todos os dias anteriores."""
    dias = (reg or {}).get("dias") or []
    if not dias:
        return pd.DataFrame()
    df = pd.DataFrame([x[1:8] for x in dias], columns=list(CAMPOS),
                      index=pd.DatetimeIndex([x[0] for x in dias]).tz_localize(reg.get("fuso") or "America/New_York"))
    df = df.astype(float)
    fator = (1 - df["Dividends"] / df["Close"].shift(1)).fillna(1.0)
    acumulado = fator[::-1].cumprod()[::-1].shift(-1).fillna(1.0)
    df.insert(4, "Adj Close", df["Close"] * acumulado)
    return df


# ------------------------------------------------------------ leitura (app)
def ler_salvo(ticker: str, *, get=None) -> dict | None:
    """Registro do ramo de dados. None = ticker não está na biblioteca. Falha de rede levanta exceção (quem
    chama decide), para o erro nunca ficar guardado no cache como se fosse "não existe"."""
    if get is None:
        import requests
        get = requests.get
    r = get(f"{URL}/{nome_arquivo(ticker)}", timeout=6)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return r.json()


def _hoje(fuso) -> dt.date:
    return dt.datetime.now(fuso).date()


def pregoes_que_faltam(hist: pd.DataFrame) -> list[dt.date]:
    """Dias úteis sem barra entre as últimas do Yahoo (caso real, 23/12/2026: ele deixou de mandar 22/12 em MU, Nasdaq
    e Ibovespa, e a variação do dia saiu contra 21/12). Pode ser feriado: só vira barra com fechamento comprovado."""
    dias = [i.date() for i in hist.index[-JANELA - 1:]]
    fim = max(dias[-1], _hoje(hist.index.tz) - dt.timedelta(days=1))
    if (fim - dias[-1]).days > 5:                 # papel parado há dias: não é falha de um pregão
        fim = dias[-1]
    return [d.date() for d in pd.bdate_range(dias[0], fim) if d.date() not in set(dias)]


def _repor_pregoes(hist: pd.DataFrame, por_dia: dict, semana: pd.DataFrame | None, anterior) -> pd.DataFrame:
    """Recoloca o pregão que falta: barra da biblioteca ou, sem ela, o fechamento anterior oficial do Yahoo com a
    abertura, mínima e máxima do gráfico de 30 min daquele dia (só para a véspera da última barra)."""
    novas = {}
    for dia in pregoes_que_faltam(hist):
        antes = hist[[i.date() < dia for i in hist.index]]
        vizinho, guardada = antes.index[-1].date(), por_dia.get(dia)
        if guardada is not None:                   # mesma escala de preço (desdobramento novo muda a série do Yahoo)
            mesmo = por_dia.get(vizinho)
            if mesmo is None or not barra_boa(guardada) or abs(mesmo["Close"] / antes["Close"].iloc[-1] - 1) > TOLERANCIA:
                continue
            novas[dia] = {k: guardada[k] for k in CAMPOS if k in hist.columns}
            continue
        c = _num(anterior)
        if len(antes) != len(hist) - 1 or not c > 0 or semana is None or semana.empty or not {"High", "Low"} <= set(semana.columns):
            continue
        b = semana[[i.date() == dia for i in semana.index]].dropna(subset=["High", "Low"])
        if b.empty or not b["Low"].min() * 0.98 <= c <= b["High"].max() * 1.02:
            continue
        nova = {"Open": b["Open"].iloc[0] if "Open" in b else c, "High": max(b["High"].max(), c), "Low": min(b["Low"].min(), c),
                "Close": c, "Volume": b["Volume"].sum() if "Volume" in b else 0, "Dividends": 0, "Stock Splits": 0}
        novas[dia] = {k: v for k, v in nova.items() if k in hist.columns}
    if not novas:
        return hist
    extra = pd.DataFrame(list(novas.values()), index=pd.DatetimeIndex([pd.Timestamp(d, tz=hist.index.tz) for d in novas]))
    return pd.concat([hist, extra.astype(float)]).sort_index()


def precisa_da_biblioteca(hist: pd.DataFrame | None) -> bool:
    if hist is None or hist.empty:
        return True
    return bool(pregoes_que_faltam(hist)) or any(not barra_boa(b) for _, b in hist.tail(JANELA).iterrows())


def completar(hist: pd.DataFrame | None, salvo: pd.DataFrame | None, intraday: pd.DataFrame | None = None,
              semana: pd.DataFrame | None = None, anterior=None) -> pd.DataFrame:
    """Conserta as últimas barras do Yahoo com a biblioteca. Barra ruim: usa a salva do mesmo dia; sem ela, a
    mínima/máxima do gráfico de 5 min do mesmo dia (se o fechamento veio certo); sem nenhuma das duas, a barra
    sai e vale o pregão anterior. Pregão que nem veio: `_repor_pregoes` (`semana` = 30 min de 5 dias, `anterior` =
    fechamento anterior oficial). Yahoo vazio: devolve a biblioteca."""
    salvo = salvo if salvo is not None else pd.DataFrame()
    if hist is None or hist.empty:
        return salvo
    if not precisa_da_biblioteca(hist):
        return hist
    hist, por_dia = hist.copy(), {i.date(): b for i, b in salvo.tail(JANELA * 3).iterrows()}
    sair = []
    for i in hist.index[-JANELA:]:
        if barra_boa(hist.loc[i]):
            continue
        nova, guardada = hist.loc[i].copy(), por_dia.get(i.date())
        if guardada is not None:
            for k in ("Open", "High", "Low", "Close", "Volume"):
                nova[k] = guardada[k]
        elif intraday is not None and len(intraday) and {"High", "Low"} <= set(intraday.columns):
            do_dia = intraday[[x.date() == i.date() for x in intraday.index]].dropna(subset=["High", "Low"])
            if len(do_dia) and _num(nova["Close"]) > 0:
                nova["High"] = max(do_dia["High"].max(), nova["Close"])
                nova["Low"] = min(do_dia["Low"].min(), nova["Close"])
                if not _num(nova.get("Open")) > 0 and "Open" in do_dia:
                    nova["Open"] = do_dia["Open"].iloc[0]
        if barra_boa(nova):
            hist.loc[i] = nova
        else:
            sair.append(i)
    hist = hist.drop(index=sair)
    if hist.empty:
        return salvo
    hist = _repor_pregoes(hist, por_dia, semana, anterior)
    if "Adj Close" in hist:                       # ajustado que faltou: mesmo fator do dia seguinte
        fator = (hist["Adj Close"] / hist["Close"])
        fator.iloc[-1] = 1.0
        hist["Adj Close"] = hist["Adj Close"].fillna(hist["Close"] * fator.bfill())
    return hist


# ------------------------------------------------------------ gravação (robô)
def dia_fechado(dia: dt.date, fuso: str, agora: dt.datetime) -> bool:
    local = agora.astimezone(ZoneInfo(fuso))
    return dia < local.date() or (dia == local.date() and local.time() >= FECHA.get(fuso, dt.time(20)))


def ultimo_dia_util_fechado(fuso: str, agora: dt.datetime) -> dt.date:
    """Último dia útil já encerrado na bolsa. Não conhece feriado: serve para perguntar ao Yahoo, nunca para afirmar que houve pregão."""
    dia = agora.astimezone(ZoneInfo(fuso)).date()
    while dia.weekday() >= 5 or not dia_fechado(dia, fuso, agora):
        dia -= dt.timedelta(days=1)
    return dia


def _ultima_boa(hist: pd.DataFrame) -> dt.date | None:
    return next((i.date() for i in reversed(hist.index) if barra_boa(hist.loc[i])), None)


def juntar(reg: dict, hist: pd.DataFrame, agora: dt.datetime, montado: dt.date | None = None) -> tuple[dict, list[str], bool]:
    """Soma os dias novos ao registro. Devolve (registro, avisos, precisa_recarregar). `montado`: dia que não veio pronto do
    Yahoo (ver `completar_ultimo_pregao`); fica provisório, para a barra oficial entrar no lugar quando chegar."""
    fuso = reg["fuso"]
    hoje = agora.astimezone(ZoneInfo(fuso)).date()
    dias = {x[0]: x for x in reg.get("dias") or []}
    confirmado = {d for d, x in dias.items() if len(x) == 8}
    avisos, tinha = [], bool(dias)
    hist = hist.sort_index()
    boas = [(i, float(b["Close"])) for i, b in hist.iterrows() if barra_boa(b)]
    for i, b in hist.iterrows():
        dia, chave = i.date(), f"{i:%Y-%m-%d}"
        if not dia_fechado(dia, fuso, agora) or not barra_boa(b):
            continue
        if tinha and _num(b.get("Stock Splits")) > 0 and not (chave in dias and dias[chave][7]):
            return reg, [], True
        if chave in confirmado:
            antes, agora_v = dias[chave][4], float(b["Close"])
            if abs(agora_v / antes - 1) > TOLERANCIA:
                avisos.append(f"{chave}: salvo {antes:g}, Yahoo agora {agora_v:g} - mantido o salvo")
            continue
        anteriores = [d for d in dias if d < chave]
        if tinha and anteriores:           # carga inicial entra inteira: a série do Yahoo confirma a si mesma
            base, c = dias[max(anteriores)][4], float(b["Close"])
            depois = next((v for j, v in boas if j > i), None)
            if abs(c / base - 1) > SALTO and not (depois and abs(depois / c - 1) <= SALTO):
                avisos.append(f"{chave}: {base:g} -> {c:g} de um pregão para o outro - espera o próximo pregão confirmar")
                break                      # os dias seguintes também esperam: nunca deixa buraco no meio
        dias[chave] = _linha(dia, b, provisorio=dia in (hoje, montado))
    return {**reg, "dias": [dias[d] for d in sorted(dias)]}, avisos, False


def recarregar(reg: dict, completo: pd.DataFrame, agora: dt.datetime) -> tuple[dict, list[str]]:
    """Histórico inteiro de novo depois de um desdobramento, só se bater com o fator anunciado."""
    velho = {x[0]: x for x in reg["dias"]}
    ultimo = max(velho)
    novo, avisos, _ = juntar({**reg, "dias": []}, completo, agora)
    fator = 1.0
    for i, v in completo["Stock Splits"].items():
        chave = f"{i:%Y-%m-%d}"
        if _num(v) > 0 and chave >= min(velho) and not (chave in velho and velho[chave][7]):
            fator *= float(v)
    comuns = [velho[x[0]][4] / x[4] for x in novo["dias"] if x[0] in velho and not x[7]]
    # dia já gravado depois do desdobramento está na base nova: a conferência usa a mediana dos antigos
    if not comuns or abs(pd.Series(comuns).median() / fator - 1) > 0.02:
        return reg, [f"desdobramento de fator {fator:g} não bate com a série nova do Yahoo - mantido o salvo até {ultimo}"]
    primeiro = novo["dias"][0][0]
    antigos = [[x[0], *(round(v / fator, 6) for v in x[1:5]), int(x[5] * fator), round(x[6] / fator, 6), x[7]]
               for d, x in sorted(velho.items()) if d < primeiro]
    return {**novo, "dias": antigos + novo["dias"]}, avisos


def gravar(pasta: Path, ticker: str, reg: dict) -> bool:
    """Um pregão por linha: o histórico do git guarda só o que mudou. Devolve se o arquivo mudou."""
    cab = {k: v for k, v in reg.items() if k != "dias"}
    texto = (json.dumps(cab, ensure_ascii=False)[:-1] + ', "dias": [\n'
             + ",\n".join(json.dumps(x, separators=(",", ":")) for x in reg["dias"]) + "\n]}\n")
    arq = pasta / nome_arquivo(ticker)
    if arq.exists() and arq.read_text(encoding="utf-8") == texto:
        return False
    tmp = arq.with_suffix(".tmp")
    tmp.write_text(texto, encoding="utf-8")
    tmp.replace(arq)
    return True


def tickers_acompanhados(raiz: Path | None = None) -> list[str]:
    """Mesmas listas do app: acompanhamento do guidance + os que as pessoas já pediram + os índices."""
    raiz = raiz or Path(__file__).parent
    vistos: dict[str, None] = {}
    for nome in ("guidance_tickers.json", "queue_nao_validado.json"):
        for t in json.loads((raiz / nome).read_text(encoding="utf-8")):
            vistos[codigo_que_negocia(normalizar_ticker(t))] = None
    return [*vistos, *INDICES]


def _baixar_lote(tickers: list[str], **quando) -> dict[str, pd.DataFrame]:
    import yfinance as yf
    if not tickers:
        return {}
    bruto = yf.download(tickers, interval="1d", group_by="ticker", auto_adjust=False, actions=True, progress=False,
                        threads=8, timeout=20, **quando)
    saida = {}
    for t in tickers:
        try:
            df = bruto[t].dropna(subset=["High", "Low"], how="all")
        except KeyError:
            continue
        if len(df):
            saida[t] = df
    return saida


def _info(ticker: str) -> dict:
    import yfinance as yf
    try:
        return dict(yf.Ticker(ticker).info or {})
    except Exception:  # noqa: BLE001 - sem cadastro o preço continua valendo
        return {}


def _minutos(ticker: str) -> tuple[pd.DataFrame | None, dict]:
    """Gráfico de 5 min do último pregão e a cotação oficial que vem junto dele."""
    import yfinance as yf
    try:
        tk = yf.Ticker(ticker)
        barras = tk.history(period="1d", interval="5m", auto_adjust=False)
        return barras, cotacao_do_grafico(tk.history_metadata)
    except Exception:  # noqa: BLE001 - sem o gráfico o dia espera a próxima rodada
        return None, {}


def atualizar(pasta: Path, tickers: list[str], agora: dt.datetime, *, baixar=_baixar_lote, info=_info, minutos=_minutos) -> dict:
    pasta.mkdir(parents=True, exist_ok=True)
    regs, corrompidos = {}, []
    for t in tickers:
        arq = pasta / nome_arquivo(t)
        if arq.exists():
            try:
                regs[t] = json.loads(arq.read_text(encoding="utf-8"))
            except ValueError:
                corrompidos.append(t)          # nunca sobrescreve um arquivo que não conseguiu ler
    novos = [t for t in tickers if t not in regs and t not in corrompidos]
    inicio = f"{agora.date() - dt.timedelta(days=ANOS * 366 + 60):%Y-%m-%d}"
    rel = {"mudaram": 0, "avisos": [(t, "arquivo ilegível, não mexido") for t in corrompidos], "sem_dado": [],
           "ultimos": {}, "total": len(tickers), "atrasados": []}

    def em_lotes(lista, **quando):
        for fuso in ("America/Sao_Paulo", "America/New_York"):
            grupo = [t for t in lista if fuso_do(t) == fuso]
            for i in range(0, len(grupo), 50):
                lote = baixar(grupo[i:i + 50], **quando)
                # ficha e gráfico de 5 min só de quem precisa: sem cadastro ainda, ou sem o último dia útil encerrado
                esperado = ultimo_dia_util_fechado(fuso, agora)
                faltando = [t for t, h in lote.items() if (_ultima_boa(h) or dt.date.min) < esperado]
                pedir = [t for t in lote if t in faltando or not (regs.get(t) or {}).get("cadastro")]
                with cf.ThreadPoolExecutor(8) as ex:
                    fichas.update(zip(pedir, ex.map(info, pedir)))
                    graficos.update(zip(faltando, ex.map(minutos, faltando)))
                yield from lote.items()

    recarga, vistos, fichas, graficos, negociou = [], set(), {}, {}, {}

    def aplicar(t, hist, reg):
        ficha = fichas.get(t) or {}
        if not reg.get("cadastro") and ficha:
            reg = {**reg, "cadastro": {k: ficha[k] for k in CADASTRO if ficha.get(k)}}
        hist, barras, montado = hist.sort_index(), None, None
        if t in graficos:
            barras, cotacao = graficos[t]
            ficha = {**cotacao, **{k: v for k, v in ficha.items() if v is not None}}
            if hist.index.tz is None:
                hist = hist.tz_localize(reg["fuso"])
            if ficha.get("regularMarketTime"):
                negociou[t] = pd.Timestamp(ficha["regularMarketTime"], unit="s", tz="UTC").tz_convert(reg["fuso"]).date()
        if t in graficos or dia_fechado(hist.index[-1].date(), reg["fuso"], agora):
            antes, hist = _ultima_boa(hist), completar_ultimo_pregao(hist, ficha, barras)
            montado = _ultima_boa(hist) if t in graficos and _ultima_boa(hist) != antes else None
        reg, avisos, precisa = juntar(reg, hist, agora, montado)
        rel["avisos"] += [(t, a) for a in avisos]
        if precisa:
            recarga.append(t)
        elif reg.get("dias"):
            regs[t] = reg
            rel["mudaram"] += gravar(pasta, t, reg)

    # robô parado por mais de uma semana: a janela curta deixaria buraco, então baixa o período inteiro
    limite = f"{agora.date() - dt.timedelta(days=7):%Y-%m-%d}"
    em_dia = [t for t in tickers if t in regs and regs[t]["dias"][-1][0] >= limite]
    atrasados = [t for t in tickers if t in regs and t not in em_dia]
    for lista, quando in ((em_dia, {"period": "10d"}), (atrasados, {"start": inicio})):
        for t, hist in em_lotes(lista, **quando):
            vistos.add(t)
            aplicar(t, hist, regs[t])
    for t, hist in em_lotes(novos, start=inicio):
        vistos.add(t)
        aplicar(t, hist, {"ticker": t, "fonte": FONTE, "fuso": fuso_do(t)})
    for t, hist in em_lotes(list(recarga), start=inicio):
        reg, avisos = recarregar(regs[t], hist, agora)
        rel["avisos"] += [(t, a) for a in avisos]
        regs[t] = reg
        rel["mudaram"] += gravar(pasta, t, reg)
    rel["sem_dado"] = [t for t in tickers if t not in vistos]
    for t in tickers:
        if (regs.get(t) or {}).get("dias"):
            u = regs[t]["dias"][-1][0]
            rel["ultimos"][u] = rel["ultimos"].get(u, 0) + 1
            # a cotação prova que houve pregão (feriado não entra aqui), e ele não foi salvo
            if t in negociou and u < f"{negociou[t]:%Y-%m-%d}" and dia_fechado(negociou[t], regs[t]["fuso"], agora):
                rel["atrasados"].append(t)
    return rel


def relatorio(rel: dict) -> str:
    linhas = ["## Biblioteca de fechamentos", "", f"- Tickers: {rel['total']} · arquivos que mudaram: {rel['mudaram']}",
              "- Último pregão salvo: " + (", ".join(f"{d} ({n})" for d, n in sorted(rel["ultimos"].items(), reverse=True)[:5]) or "nenhum"),
              "- Sem resposta do Yahoo hoje: " + (", ".join(rel["sem_dado"]) or "nenhum"),
              "- Com pregão mais novo ainda não salvo: " + (", ".join(rel["atrasados"]) or "nenhum")]
    if rel["avisos"]:
        linhas += ["", "### Conferir (nada foi trocado)", ""] + [f"- **{t}**: {a}" for t, a in rel["avisos"]]
    return "\n".join(linhas) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--pasta", required=True)
    p.add_argument("--tickers", default="", help="separados por vírgula; vazio = todos os acompanhados")
    p.add_argument("--relatorio", default="")
    a = p.parse_args(argv)
    tickers = [normalizar_ticker(t) for t in a.tickers.split(",") if t.strip()] or tickers_acompanhados()
    rel = atualizar(Path(a.pasta), tickers, dt.datetime.now(dt.timezone.utc))
    texto = relatorio(rel)
    print(texto)
    if a.relatorio:
        with open(a.relatorio, "a", encoding="utf-8") as f:
            f.write(texto)
    # vermelho só depois de tudo salvo: valor para conferir, metade dos tickers sem resposta (Yahoo fora) ou muitos sem o último pregão
    return 2 if rel["avisos"] or len(rel["sem_dado"]) * 2 > rel["total"] or len(rel["atrasados"]) * 5 > rel["total"] else 0


if __name__ == "__main__":
    sys.exit(main())
