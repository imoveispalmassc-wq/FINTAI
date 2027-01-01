"""Registro diário do Estudo (auditoria, item 15, 24/12/2026): em que etapa do funil cada ação acompanhada estava no fechamento.

Serve para, daqui para a frente, testar o filtro com o que a tela realmente mostrou em cada dia, inclusive na B3, onde não dá para voltar no
tempo. Usa as funções do próprio app (`app.pacote` + `tela.estudo`), sem refazer conta. Grava um CSV por mês, só acrescentando: linha de um
pregão já gravado nunca é trocada nem apagada. Vai para o ramo `dados-estudo`, nunca para a `main`; a tela não lê este arquivo.

    python -m utils.registro_estudo --pasta ../estudo/estudo [--tickers MU,PETR4] [--relatorio arquivo]
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import datetime as dt
import json
import logging
import sys
import time
import types
from pathlib import Path

from utils import fechamentos, lista_fintai, setores

RAIZ = Path(__file__).resolve().parent.parent
CAMPOS = ["pregao", "ticker", "passa", "crescimento", "conservador", "quantitativo", "falta", "preco", "moeda", "lpa_12m", "pl", "peg",
          "lucro_tri_pct", "receita_tri_pct", "ancora_1a", "limite_inferior", "media_minimas", "indice", "indice_fechamento",
          "indice_media_minimas", "alerta", "biblioteca", "versao"]
PRAZO = 15 * 60                # segundos: depois disso nenhuma ação nova começa, e o que foi lido é gravado
SIMULTANEOS = 4
# (pregão, é da B3?) -> por que essas linhas ficam fora de qualquer teste das regras. A linha segue no arquivo (nunca se troca nem se apaga).
RESSALVAS = {("2026-12-28", True): "lucro oficial da CVM perdido na leitura em paralelo: LPA, P/L e etapas podem ter usado o Yahoo (corrigido em 29/12/2026, PR 495)"}


def carregar_app():
    """As funções de app.py sem abrir a página: o módulo é executado e para quando a tela começa a ser montada."""
    app = types.ModuleType("app_do_registro")
    app.__file__ = str(RAIZ / "app.py")
    sys.modules[app.__name__] = app
    try:
        exec(compile((RAIZ / "app.py").read_text(encoding="utf-8"), app.__file__, "exec"), app.__dict__)
    except BaseException as e:  # noqa: BLE001 - a página não roda fora do Streamlit; as funções já existem
        logging.info("página não montada (%s)", e.__class__.__name__)
    if not hasattr(app, "pacote") or not hasattr(app, "VERSAO_CALCULO"):
        raise RuntimeError("app.py mudou: não achei pacote() e VERSAO_CALCULO")
    return app


def linha(ticker: str, p: dict, avaliado: dict, versao: str) -> dict:
    """Uma linha do CSV. Cada etapa vai com o resultado da regra DELA (sim, nao, sem), mesmo quando o funil parou antes: `passa` já diz até
    onde o funil foi. Dado que falta fica vazio, nunca 0."""
    lynch, faixa, m = p.get("lynch") or {}, p.get("conservadorFaixa") or {}, p.get("minimas") or {}
    estado = {modo: e["estado"] for modo, e in p["etapas"].items()}
    acao, indice = m.get("acao") or {}, m.get("indice") or {}
    r = {"pregao": f"{dt.datetime.strptime(p['data'], '%d/%m/%Y'):%Y-%m-%d}", "ticker": ticker, "passa": avaliado["passa"],
         "crescimento": estado["lynch"], "conservador": estado["graham"], "quantitativo": estado["simons"], "falta": avaliado["falta"],
         "preco": p.get("preco"), "moeda": p.get("codMoeda"), "lpa_12m": p.get("lpa"), "pl": p.get("pl"),
         "peg": (lynch.get("pegRealizado") or {}).get("peg"), "lucro_tri_pct": lynch.get("lucroTrimestre"),
         "receita_tri_pct": lynch.get("receitaTrimestre"), "ancora_1a": faixa.get("ancora1a"), "limite_inferior": faixa.get("oportunidadeAte"),
         "media_minimas": acao.get("media"), "indice": p.get("indiceGrafico"), "indice_fechamento": indice.get("hoje"),
         "indice_media_minimas": indice.get("media"), "alerta": avaliado["alerta"], "biblioteca": "sim" if p.get("soBiblioteca") or p.get("numerosSalvosEm") else "",
         "versao": versao}
    return {k: "" if r[k] is None else round(r[k], 4) if isinstance(r[k], float) else r[k] for k in CAMPOS}


def motivo_para_nao_gravar(ticker: str, p: dict, agora: dt.datetime) -> str | None:
    """Só entra pregão encerrado e leitura inteira: registro errado não se corrige depois."""
    if not fechamentos.dia_fechado(dt.datetime.strptime(p["data"], "%d/%m/%Y").date(), fechamentos.fuso_do(ticker), agora):
        return "pregão aberto"
    if any(x in (p.get("lpaAnualSecMotivo") or "") for x in ("falhou", "sem e-mail")):        # sem o lucro anual a regra cairia no caminho "sem PEG" por engano
        return "SEC falhou"
    return None


def acrescentar(pasta: Path, linhas: list[dict]) -> int:
    """Grava só os pares (pregão, ticker) que ainda não existem. Devolve quantas linhas entraram."""
    novas, por_mes = 0, {}
    for x in linhas:
        por_mes.setdefault(x["pregao"][:7], []).append(x)
    pasta.mkdir(parents=True, exist_ok=True)
    for mes, xs in sorted(por_mes.items()):
        arq = pasta / f"{mes}.csv"
        salvas = []
        if arq.exists():
            with arq.open(encoding="utf-8", newline="") as f:
                leitor = csv.DictReader(f)
                salvas = list(leitor)
                if leitor.fieldnames != CAMPOS:
                    raise RuntimeError(f"{arq.name}: colunas diferentes das atuais; nada foi gravado")
        ja = {(x["pregao"], x["ticker"]) for x in salvas}
        entram = sorted({(x["pregao"], x["ticker"]): x for x in xs if (x["pregao"], x["ticker"]) not in ja}.items())
        if not entram:
            continue
        with arq.open("a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, CAMPOS, lineterminator="\n")
            if not salvas and arq.stat().st_size == 0:
                w.writeheader()
            w.writerows(x for _, x in entram)
        novas += len(entram)
    return novas


def ressalva(x: dict) -> str | None:
    """Motivo para não usar a linha em teste das regras, ou None."""
    return RESSALVAS.get((x["pregao"], x["ticker"].endswith(".SA")))


def linhas_confiaveis(pasta: Path) -> list[dict]:
    """O registro inteiro, sem as linhas com ressalva. Todo teste das regras com o registro lê por aqui."""
    linhas = []
    for arq in sorted(pasta.glob("*.csv")):
        with arq.open(encoding="utf-8", newline="") as f:
            linhas += [x for x in csv.DictReader(f) if not ressalva(x)]
    return linhas


def gravar_lista(pasta: Path, avaliadas: list[dict], total: int) -> bool:
    """Listas FINTAI do dia, EUA e Brasil (utils/lista_fintai.py). Com menos de metade das ações lida ou sem um dos países, fica a de ontem."""
    lista = lista_fintai.montar(avaliadas)
    if len(avaliadas) * 2 < total or len(lista) < 2:
        return False
    (pasta / "lista.json").write_text(json.dumps(lista, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return True


def gravar_setores(pasta: Path, avaliadas: list[dict]) -> int:
    """Resumo de cada ação para o quadro "Mesmo setor" (utils/setores.py). A que não foi lida hoje fica com o resumo de antes; a tela confere a idade."""
    arq = pasta / "setores.json"
    salvos = json.loads(arq.read_text(encoding="utf-8")) if arq.exists() else {}
    salvos |= {a["ticker"]: a["setor"] for a in avaliadas if a.get("setor")}
    if salvos:
        linhas = ",\n".join(f"{json.dumps(t)}: {json.dumps(x, ensure_ascii=False)}" for t, x in sorted(salvos.items()))
        arq.write_text("{\n" + linhas + "\n}\n", encoding="utf-8")
    return len(salvos)


def ler(tickers: list[str], app, agora: dt.datetime, prazo: float = PRAZO, avaliadas: list[dict] | None = None) -> tuple[list[dict], dict[str, str]]:
    """`avaliadas` recebe o que a Lista FINTAI precisa de cada ação lida."""
    import tela.estudo
    inicio = time.monotonic()

    def uma(t):
        if time.monotonic() - inicio > prazo:
            return "prazo da rodada"
        p = app.pacote(t, app.VERSAO_CALCULO)
        if motivo := motivo_para_nao_gravar(t, p, agora):
            return motivo
        avaliado = tela.estudo.avaliar(p)
        r = linha(t, p, avaliado, app.VERSAO_CALCULO[:8])
        if avaliadas is not None:
            avaliadas.append({"ticker": t, "pregao": r["pregao"], "passa": avaliado["passa"], "ordem": tela.estudo.dados_de_ordem(p, avaliado),
                              "bolsa": p.get("bolsa"), "giro": lista_fintai.giro(p),
                              "setor": setores.resumo(p, avaliado, r["pregao"]) if setores.grupo(t) else None})
        return r

    linhas, fora = [], {}
    with cf.ThreadPoolExecutor(SIMULTANEOS) as ex:
        for f, t in {ex.submit(uma, t): t for t in tickers}.items():
            try:
                r = f.result()
            except Exception as e:  # noqa: BLE001 - uma ação com erro não derruba o registro
                r = f"erro ({e.__class__.__name__})"
            if isinstance(r, str):
                fora[t] = r
            else:
                linhas.append(r)
    return linhas, fora


def relatorio(total: int, linhas: list[dict], novas: int, fora: dict[str, str]) -> str:
    dias = {}
    for x in linhas:
        dias[x["pregao"]] = dias.get(x["pregao"], 0) + 1
    contagem = [sum(x["passa"] == n for x in linhas) for n in range(4)]
    return "\n".join(["## Registro diário do Estudo", "", f"- Ações: {total} · lidas: {len(linhas)} · linhas novas: {novas}",
                      "- Pregão: " + (", ".join(f"{d} ({n})" for d, n in sorted(dias.items(), reverse=True)[:4]) or "nenhum"),
                      f"- Etapas passadas: nenhuma {contagem[0]}, uma {contagem[1]}, duas {contagem[2]}, três {contagem[3]}",
                      "- Nas três: " + (", ".join(sorted(x["ticker"] for x in linhas if x["passa"] == 3)) or "nenhuma"),
                      "- Não gravadas hoje: " + (", ".join(f"{t} ({m})" for t, m in sorted(fora.items())) or "nenhuma")]) + "\n"


def main(argv: list[str] | None = None) -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--pasta", required=True)
    a.add_argument("--tickers", default="", help="separados por vírgula; vazio = todas as ações acompanhadas")
    a.add_argument("--relatorio", default="")
    a = a.parse_args(argv)
    tickers = [fechamentos.normalizar_ticker(t) for t in a.tickers.split(",") if t.strip()] or \
        [t for t in fechamentos.tickers_acompanhados() if not t.startswith("^")]
    logging.getLogger("streamlit").setLevel(logging.ERROR)
    avaliadas: list[dict] = []
    linhas, fora = ler(tickers, carregar_app(), dt.datetime.now(dt.timezone.utc), avaliadas=avaliadas)
    texto = relatorio(len(tickers), linhas, acrescentar(Path(a.pasta), linhas), fora)
    if not a.tickers:
        texto += f"- Listas FINTAI: {'atualizadas' if gravar_lista(Path(a.pasta), avaliadas, len(tickers)) else 'não trocadas hoje (leitura incompleta)'}\n"
        texto += f"- Quadro Mesmo setor: {gravar_setores(Path(a.pasta), avaliadas)} ações\n"
    print(texto)
    if a.relatorio:
        with open(a.relatorio, "a", encoding="utf-8") as f:
            f.write(texto)
    return 2 if len(fora) * 2 > len(tickers) else 0       # vermelho só depois de gravar o que foi lido


if __name__ == "__main__":
    sys.exit(main())
