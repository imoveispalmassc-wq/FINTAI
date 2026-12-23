"""Biblioteca gravada da data do PRÓXIMO RESULTADO de cada ticker + trimestre (pedido do usuário, 19/12/2026).

Arquivo `utils/proximo_resultado.json`: `{TICKER: {PERIODO: {data, oficial, fonte, gravado_em}}}`.

Regras (CLAUDE.md, seção 3.3):
- A TELA só lê daqui (`ler`/`para_tela`): nunca busca o Yahoo ao vivo para esse dado. Sem entrada gravada, a
  linha "Próximo resultado" não aparece (sem busca de reserva e sem data inventada).
- Depois de gravada, a entrada de ticker+trimestre NÃO é sobrescrita por nova busca no Yahoo
  (`gravar_estimativa` devolve False se já existe qualquer entrada). A única troca permitida é a estimada
  virar OFICIAL (`gravar_oficial`, pelo robô, a partir da fonte oficial da empresa); uma entrada oficial
  também não é trocada.
- O Yahoo só é consultado pelo robô, e só quando ainda não há entrada (`registrar_estimativa`).
- Validação na GRAVAÇÃO (estimada e oficial): fonte identificável obrigatória (nada vazio ou só espaços; a estimativa
  do robô leva origem + data da coleta) e data válida: formato DD/MM/AAAA, data real, não passada e em até
  `JANELA_MAX_DIAS` dias. Como a entrada gravada nunca é sobrescrita por estimativa, uma data errada gravada ficaria
  travada para sempre e iria para a tela. Não existe calendário fiscal por empresa aqui: "outro trimestre" só é
  barrado quando cai fora dessa janela (passado ou longe demais)."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from utils.isolamento import gravar_texto

ARQ = Path(__file__).resolve().parent / "proximo_resultado.json"
JANELA_MAX_DIAS = 200          # data mais distante que isso não é a do próximo resultado
_RE_DATA = re.compile(r"^\d{2}/\d{2}/\d{4}$")


def _ler_tudo(arq: Path | None = None) -> dict:
    try:
        d = json.loads((arq or ARQ).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _gravar_tudo(tab: dict, arq: Path | None = None) -> None:
    # grava inteiro ou nada: arquivo pela metade seria lido como vazio e a próxima gravação perderia as entradas
    gravar_texto(arq or ARQ, json.dumps({k: tab[k] for k in sorted(tab)}, ensure_ascii=False, indent=2) + "\n")


def ler(ticker: str, periodo: str, arq: Path | None = None) -> dict | None:
    """Entrada gravada de ticker+trimestre, ou None. Só lê o arquivo (nenhuma rede)."""
    if not ticker or not periodo:
        return None
    e = (_ler_tudo(arq).get(ticker.upper()) or {}).get(periodo)
    return e if isinstance(e, dict) and e.get("data") else None


def todas(ticker: str | None, arq: Path | None = None) -> list[dict]:
    """Todas as entradas gravadas do ticker, de qualquer trimestre. Só lê o arquivo."""
    return [e for e in (_ler_tudo(arq).get((ticker or "").upper()) or {}).values() if isinstance(e, dict)]


def para_tela(ticker: str, periodo: str, arq: Path | None = None) -> dict | None:
    """{"data": "DD/MM/AAAA", "oficial": bool} para a tela, ou None (a linha some)."""
    e = ler(ticker, periodo, arq)
    return {"data": e["data"], "oficial": bool(e.get("oficial"))} if e else None


def _hoje(hoje: dt.date | None) -> str:
    return (hoje or dt.date.today()).strftime("%d/%m/%Y")


def data_valida(data: str | None, hoje: dt.date | None = None) -> bool:
    """DD/MM/AAAA de verdade, não passada (hoje vale) e em até JANELA_MAX_DIAS dias."""
    if not isinstance(data, str) or not _RE_DATA.match(data):
        return False
    try:
        d = dt.datetime.strptime(data, "%d/%m/%Y").date()
    except ValueError:
        return False
    ref = hoje or dt.date.today()
    return ref <= d <= ref + dt.timedelta(days=JANELA_MAX_DIAS)


def _fonte_ok(fonte: str | None) -> bool:
    return isinstance(fonte, str) and bool(fonte.strip())


def gravar_estimativa(ticker: str, periodo: str, data: str, fonte: str, *,
                      hoje: dt.date | None = None, arq: Path | None = None) -> bool:
    """Grava a data ESTIMADA só se ainda não há entrada de ticker+trimestre. Devolve False (sem gravar) se já há,
    se a fonte for vazia/só espaços ou se a data for inválida/passada/longe demais."""
    if not ticker or not periodo or not _fonte_ok(fonte) or not data_valida(data, hoje) or ler(ticker, periodo, arq):
        return False
    fonte = fonte.strip()
    tab = _ler_tudo(arq)
    tab.setdefault(ticker.upper(), {})[periodo] = {"data": data, "oficial": False, "fonte": fonte,
                                                   "gravado_em": _hoje(hoje)}
    _gravar_tudo(tab, arq)
    return True


def gravar_oficial(ticker: str, periodo: str, data: str, fonte: str, *, hoje: dt.date | None = None,
                   arq: Path | None = None, link: str | None = None) -> bool:
    """Troca a ESTIMADA pela data OFICIAL anunciada pela empresa (fonte obrigatória, não vazia nem só espaços; data
    válida e futura). Entrada já oficial não muda."""
    if not ticker or not periodo or not _fonte_ok(fonte) or not data_valida(data, hoje):
        return False
    fonte = fonte.strip()
    atual = ler(ticker, periodo, arq)
    if atual and atual.get("oficial"):
        return False
    tab = _ler_tudo(arq)
    entrada = {"data": data, "oficial": True, "fonte": fonte, "gravado_em": _hoje(hoje)}
    if link:
        entrada["link"] = link
    tab.setdefault(ticker.upper(), {})[periodo] = entrada
    _gravar_tudo(tab, arq)
    return True


def marcar_ri_pendente(ticker: str, periodo: str, data: str, link: str, *, hoje: dt.date | None = None,
                       arq: Path | None = None) -> bool:
    """Data achada só no RI, ainda sem confirmação na SEC: anota `ri_pendente` na entrada ESTIMADA (a data da tela não
    muda; nunca vira oficial por aqui). True só se a anotação é nova ou mudou (para o relatório não repetir)."""
    atual = ler(ticker, periodo, arq)
    if not atual or atual.get("oficial") or not data_valida(data, hoje) or not _fonte_ok(link):
        return False
    nova = {"data": data, "link": link.strip()}
    if (atual.get("ri_pendente") or {}).get("data") == data and (atual.get("ri_pendente") or {}).get("link") == nova["link"]:
        return False
    tab = _ler_tudo(arq)
    tab[ticker.upper()][periodo]["ri_pendente"] = {**nova, "visto_em": _hoje(hoje)}
    _gravar_tudo(tab, arq)
    return True


def registrar_estimativa(ticker: str, periodo: str, buscar, *, hoje: dt.date | None = None,
                         arq: Path | None = None) -> bool:
    """Uso do robô: só chama `buscar(ticker)` (Yahoo) se ainda NÃO há entrada gravada; nunca sobrescreve."""
    if not periodo or ler(ticker, periodo, arq):
        return False
    try:
        data = buscar(ticker)
    except Exception:  # noqa: BLE001
        return False
    if not data:
        return False
    fonte = f"Yahoo Finance (calendário de resultados), coletado em {_hoje(hoje)}"
    return gravar_estimativa(ticker, periodo, data, fonte, hoje=hoje, arq=arq)
