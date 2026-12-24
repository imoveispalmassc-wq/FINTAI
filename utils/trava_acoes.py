"""Trava do número de ações FIXO (utils/contabil_br_config.json).

Alguns tickers da B3 usam um número de ações cadastrado à mão, válido para a data do balanço em `acoes_em`.
Quando chega um trimestre mais novo, o capital pode ter mudado (caso real: Bradesco, aumento de capital
homologado em 08/10/2026). Antes de dividir o lucro novo pelo número fixo, o robô compara o capital que a
empresa informou à CVM (ITR/DFP) nas DUAS datas. Só segue se não mudou; sem prova, não calcula o LPA.

Compara CVM com CVM, nunca o número cadastrado com a CVM: ele pode estar em outra base (Units do BPAC11,
total sem tesouraria do ITUB4) e a comparação direta acusaria diferença que não existe.
"""
from __future__ import annotations

import datetime as dt
import re

TOLERANCIA = 0.001          # 0,1%: arredondamento e pequenas variações da tesouraria
INICIO = "número de ações a revisar"       # começo de todo motivo: o resumo do PR procura por ele


def _data(texto) -> dt.date | None:
    try:
        return dt.datetime.strptime(str(texto), "%d/%m/%Y").date()
    except ValueError:
        return None


def capital_na_data(cnpj: str, fim: dt.date, ler_csv) -> tuple[float, float] | None:
    """(capital integralizado, tesouraria) do ITR/DFP daquela data; reapresentação: vale a maior versão."""
    tipo = "dfp" if fim.month == 12 else "itr"
    url = f"https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/{tipo.upper()}/DADOS/{tipo}_cia_aberta_{fim.year}.zip"
    so_digitos = lambda s: re.sub(r"\D", "", s or "")                          # noqa: E731
    linhas = [r for r in ler_csv(url, "composicao_capital")
              if so_digitos(r.get("cnpj_cia")) == so_digitos(cnpj) and r.get("dt_refer") == fim.isoformat()]
    if not linhas:
        return None
    r = max(linhas, key=lambda x: int(x.get("versao") or 0))
    total = float(r.get("qt_acao_total_cap_integr") or 0)
    return (total, float(r.get("qt_acao_total_tesouro") or 0)) if total > 0 else None


def _variacao(antes: float, depois: float) -> float:
    """Variação relativa. A mesma empresa pode informar ora em unidades, ora em milhares: descarta esse fator."""
    r = depois / antes
    r = r / 1000 if r > 500 else r * 1000 if r < 0.002 else r
    return r - 1


def motivo_para_nao_usar(cnpj: str, cfg: dict, fim: dt.date, ler_csv) -> str | None:
    """None = o número fixo vale para o balanço de `fim`. Senão, o motivo (o LPA não é calculado)."""
    base = _data(cfg.get("acoes_em"))
    if not base:
        return f"{INICIO}: o cadastro não diz de que balanço é (acoes_em)"
    if fim <= base:
        return None
    if cfg.get("acoes_derivadas"):
        return f"{INICIO}: o número foi calculado para o balanço de {base:%d/%m/%Y} e precisa ser refeito para {fim:%d/%m/%Y}"
    try:
        antes, depois = capital_na_data(cnpj, base, ler_csv), capital_na_data(cnpj, fim, ler_csv)
    except Exception as e:  # noqa: BLE001 - fonte fora do ar: não calcula sem prova
        return f"{INICIO}: não deu para conferir o capital na CVM ({e.__class__.__name__})"
    if not antes or not depois:
        falta = base if not antes else fim
        return f"{INICIO}: a CVM ainda não traz o capital do balanço de {falta:%d/%m/%Y}"
    pares = [("capital", antes[0], depois[0])]
    if cfg.get("acoes_sem_tesouraria"):
        pares.append(("capital sem tesouraria", antes[0] - antes[1], depois[0] - depois[1]))
    for nome, a, d in pares:
        v = _variacao(a, d)
        if abs(v) > TOLERANCIA:
            return (f"{INICIO}: o {nome} na CVM mudou {f'{v * 100:+.2f}'.replace('.', ',')}% entre os balanços de "
                    f"{base:%d/%m/%Y} e {fim:%d/%m/%Y}")
    return None
