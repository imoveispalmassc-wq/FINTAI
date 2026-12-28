"""Teste do funil do Estudo no passado (auditoria, item 15, 24/12/2026): ações dos EUA, só com o que se sabia em cada dia.

Em cada pregão refaz as três etapas com as regras da tela: Crescimento (`tela.estudo.crescimento`, com os balanços já ENTREGUES à SEC antes
daquele dia), Conservador (0,70 × média semanal de 1 ano) e Quantitativo (média das 12 mínimas mensais da ação e do índice). Depois mede o
que o preço fez, da véspera seguinte em diante, contra o índice da bolsa da ação. Só descreve o passado; não é sinal.

Limites (vão escritos no relatório): a lista é a de hoje, então quem sumiu da bolsa não aparece; sem dividendos dos dois lados; o P/L guidance e
o alerta de fundamentos dos bancos não têm histórico, então bancos ficam de fora e a comparação com o guidance não entra.

    python tools/teste_do_funil.py --saida pasta [--sem-lucro] [TICKER ...]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from tela import estudo, modos  # noqa: E402
from tela.quedas_indice import DEGRAUS, LIMITE_INDICE, MESES  # noqa: E402
from utils import fetch_guidance as fg  # noqa: E402
from utils.juros_eua import FED_2_ANOS, FED_EFETIVA, MUDA as JURO_MUDA, serie_fed  # noqa: E402
from utils.lynch import peg_realizado  # noqa: E402

ANOS = 10
HORIZONTES = {"1 mês": 21, "3 meses": 63, "6 meses": 126, "1 ano": 252}
SEPARA = 63                    # pregões sem contar de novo a mesma ação: dias seguidos são o mesmo caso
FED = ("https://www.federalreserve.gov/datadownload/Output.aspx?rel=H15&series={}&lastobs=&from=01/01/{}&to=12/31/{}"
       "&filetype=csv&label=include&layout=seriescolumn&type=package")
FAIXAS = {"lucro": (0, 10, 25, 50, 100, 300), "receita": (0, 5, 15, 30, 60)}      # % em um ano; a última é aberta
GRUPOS = {"Só Crescimento": ("cresc",), "Crescimento e Conservador": ("cresc", "cons"), "Crescimento e Quantitativo": ("cresc", "quant"),
          "Crescimento e Quantitativo, fora da Faixa inferior": ("cresc", "quant", "fora"),      # quem subiria se o Quantitativo viesse antes (27/12/2026)
          # regras mais leves, só para comparar, sempre com Crescimento (27/12/2026, pedido do usuário); a tela segue com 30% e com o índice
          "Crescimento e queda de 25% ou mais": ("cresc", "queda25"), "Crescimento e queda de 20% ou mais": ("cresc", "queda20"),
          "Crescimento e queda entre 20% e 30%": ("cresc", "queda20", "fora"), "Crescimento e Quantitativo só pela ação": ("cresc", "quant_acao"),
          "As três etapas, Quantitativo só pela ação": ("cresc", "cons", "quant_acao"),
          # no lugar da queda do índice, a distância em pontos fora do padrão da própria ação (ideia do usuário, 27/12/2026)
          "As três etapas, com a média de pontos": ("cresc", "cons", "fora_do_padrao"),
          "Crescimento e Conservador, dentro do padrão de pontos": ("cresc", "cons", "no_padrao"),
          "Crescimento e média de pontos": ("cresc", "fora_do_padrao"),
          # quedas com o mercado esperando alta de juros do Fed (pedido do usuário, 27/12/2026), sempre ao lado das mesmas quedas sem isso
          "Crescimento e queda de 20%, mercado espera alta de juros": ("cresc", "queda20", "juro_alta"),
          "Crescimento e queda de 20%, mercado não espera alta": ("cresc", "queda20", "juro_sem_alta"),
          "Crescimento e queda de 20%, expectativa de juros subindo": ("cresc", "queda20", "juro_subindo"),
          "Crescimento e queda de 20%, expectativa sem subir": ("cresc", "queda20", "juro_sem_subir"),
          "Crescimento e Conservador, mercado espera alta de juros": ("cresc", "cons", "juro_alta"),
          "Crescimento e Conservador, mercado não espera alta": ("cresc", "cons", "juro_sem_alta"),
          "Crescimento e Conservador, expectativa de juros subindo": ("cresc", "cons", "juro_subindo"),
          "Crescimento e Conservador, expectativa sem subir": ("cresc", "cons", "juro_sem_subir"),
          # 3ª etapa pela média das quedas mais fundas, da ação contra o índice OU do índice (ideia do usuário, 28/12/2026)
          "As três etapas, ação tocou a linha das fundas": ("cresc", "cons", "fundas"),
          "As três etapas, índice tocou a linha das fundas": ("cresc", "cons", "ind_fundas"),
          "As três etapas, ação ou índice tocou a linha das fundas": ("cresc", "cons", "ou_fundas"),
          "Crescimento e Conservador, nenhum dos dois tocou a linha": ("cresc", "cons", "nem_fundas"),
          # a aprovação começa na média das 12 mínimas e vai até a linha das fundas (ideia do usuário, 28/12/2026)
          "As três etapas, ação da média das 12 para baixo": ("cresc", "cons", "zona"),
          "As três etapas, índice da média das 12 para baixo": ("cresc", "cons", "ind_zona"),
          "As três etapas, ação ou índice da média das 12 para baixo": ("cresc", "cons", "ou_zona"),
          "As três etapas, só na faixa entre a média e a linha das fundas": ("cresc", "cons", "faixa"),
          "Crescimento e Conservador, os dois acima da média das 12": ("cresc", "cons", "nem_zona"),
          # a mesma faixa cruzada com os juros dos EUA (ideia do usuário, 28/12/2026)
          "Na faixa ou abaixo, mercado espera alta de juros": ("cresc", "cons", "ou_zona", "juro_alta"),
          "Na faixa ou abaixo, mercado não espera alta": ("cresc", "cons", "ou_zona", "juro_sem_alta"),
          "Tocou a linha das fundas, mercado espera alta de juros": ("cresc", "cons", "ou_fundas", "juro_alta"),
          "Tocou a linha das fundas, mercado não espera alta": ("cresc", "cons", "ou_fundas", "juro_sem_alta"),
          "Crescimento com o índice na faixa, espera alta de juros": ("cresc", "ind_zona", "juro_alta"),
          "Crescimento com o índice na faixa, não espera alta": ("cresc", "ind_zona", "juro_sem_alta"),
          # desenho aprovado em 28/12/2026: entrada pela ação (linha das fundas) OU pelo índice (média das 12 mínimas dele); fundo, menor fechamento de 3 meses
          "As três etapas, entrada pela ação ou pelo índice": ("cresc", "cons", "entrada"),
          "As três etapas, entrada só pelo índice": ("cresc", "cons", "entrada_so_ind"),
          "As três etapas, entrada pelos dois juntos": ("cresc", "cons", "entrada_dois"),
          "Crescimento e Conservador, sem entrada": ("cresc", "cons", "nem_entrada"),
          "Entrada tocada e ação no fundo de 3 meses": ("cresc", "cons", "entrada", "fundo"),
          "Entrada tocada e índice no fundo de 3 meses": ("cresc", "cons", "entrada", "ind_fundo"),
          "Entrada tocada e nenhum dos dois no fundo": ("cresc", "cons", "entrada", "nem_fundo"),
          "As três etapas, ação tocou a linha de todas as quedas": ("cresc", "cons", "todas"),
          "As três etapas, índice tocou a linha de todas as quedas": ("cresc", "cons", "ind_todas"),
          "As três etapas, ação ou índice tocou a linha de todas": ("cresc", "cons", "ou_todas"),
          "Crescimento e Conservador, nenhum dos dois tocou a de todas": ("cresc", "cons", "nem_todas"),
          "Crescimento, ação ou índice tocou a linha das fundas": ("cresc", "ou_fundas"),
          "As três etapas": ("cresc", "cons", "quant"),
          # Crescimento em estudo (28/12/2026, pedido do usuário): lucro +10% e receita +5% no trimestre em um ano, sem o PEG decidir; a tela segue com a regra atual
          "Crescimento novo": ("novo",), "Crescimento atual que o novo reprova": ("cresc", "novo_nao"),
          "Crescimento novo que o atual reprova": ("novo", "cresc_nao"),
          "Crescimento novo, lucro acima de 300% (salto)": ("novo", "salto"), "Crescimento novo, sem salto": ("novo", "sem_salto"),
          "Crescimento novo e Conservador": ("novo", "cons"),
          "Crescimento novo e Conservador, entrada pelos dois juntos": ("novo", "cons", "entrada_dois"),
          # sem mínimo de crescimento (28/12/2026, pedido do usuário): qualquer alta, e nem isso; e as faixas, para ver se algum limite ajuda
          "Crescimento livre (qualquer alta de lucro e receita)": ("livre",), "Crescimento livre que o novo reprova (alta pequena)": ("livre", "novo_nao"),
          "Sem exigir crescimento, só sem prejuízo": ("sem_prejuizo",), "Sem prejuízo, lucro ou receita sem crescer": ("sem_prejuizo", "livre_nao"),
          "Crescimento livre e Conservador": ("livre", "cons"),
          "Crescimento livre e Conservador, entrada pelos dois juntos": ("livre", "cons", "entrada_dois"),
          "Sem prejuízo e Conservador": ("sem_prejuizo", "cons"),
          "Sem prejuízo e Conservador, entrada pelos dois juntos": ("sem_prejuizo", "cons", "entrada_dois"),
          **{f"Crescimento livre, {nome} {de}% a {ate}%" if ate else f"Crescimento livre, {nome} acima de {de}%": ("livre", f"{nome}_{de}")
             for nome, cortes in FAIXAS.items() for de, ate in zip(cortes, (*cortes[1:], None))},
          "Só preço (Conservador e Quantitativo)": ("cons", "quant")}
DO_LUCRO = {"cresc", "novo", "livre", "sem_prejuizo"}      # etapas que só existem com os balanços da SEC


LUCRO_MINIMO, RECEITA_MINIMA, SALTO = 10, 5, 300       # % em um ano, da regra em estudo
MINIMO_NO_MES, TOPO = 12, 20                           # menos ações que isso num mês não separa; tamanho da Lista FINTAI


# ------------------------------------------------------------ preço
def media_1a(c: pd.Series) -> pd.Series:
    """Média dos fechamentos semanais do último ano (`calculos`: W-FRI, 52 semanas, a semana em curso com o preço do dia); vazio sem 1 ano."""
    fechadas = c.resample("W-FRI").last().dropna()
    soma, n = fechadas.rolling(51).sum(), fechadas.rolling(51).count()
    anterior = c.index.to_series().apply(lambda d: (d + pd.offsets.Week(weekday=4) if d.weekday() != 4 else d) - pd.Timedelta(days=7))
    media = (soma.reindex(anterior.values, method="ffill").to_numpy() + c.to_numpy()) / 52
    cheio = n.reindex(anterior.values, method="ffill").to_numpy() >= 51
    return pd.Series(np.where(cheio, media, np.nan), c.index)


def conservador(c: pd.Series, limite: float = 0.70) -> pd.Series:
    """Preço até `limite` (na tela, 0,70) × `media_1a`."""
    return c <= limite * media_1a(c)


def _minimas(preco: np.ndarray, var: np.ndarray, mes: np.ndarray, degraus: tuple) -> np.ndarray:
    """Média das 12 mínimas mensais vista em cada pregão (o mês em curso só até aquele dia). Mesma regra de `quedas_indice._extremo`."""
    saida, fechados = np.full(len(preco), np.nan), []
    i = 0
    while i < len(preco):
        j = i
        menores = [np.inf] * (len(degraus) + 1)
        while j < len(preco) and mes[j] == mes[i]:
            for k, grau in enumerate(degraus):
                if var[j] <= -grau:
                    menores[k] = min(menores[k], preco[j])
            menores[-1] = min(menores[-1], preco[j])
            atual = next(m for m in menores if m < np.inf)
            if len(fechados) >= MESES - 1:
                saida[j] = (sum(fechados[-(MESES - 1):]) + atual) / MESES
            j += 1
        fechados.append(atual)
        i = j
    return saida


def _com_medias(c: pd.Series, prov: pd.Series, ind: pd.Series) -> tuple[pd.DataFrame, np.ndarray]:
    """Ação, índice e as médias das 12 mínimas mensais dos dois em cada pregão, e o número do mês."""
    d = pd.DataFrame({"a": (c + prov) / c.shift(1) - 1, "i": ind.pct_change(), "c": c, "ci": ind}).dropna()
    mes = d.index.year.to_numpy() * 12 + d.index.month.to_numpy()
    pa, pi = (d["a"] * 100).round(2).to_numpy(), (d["i"] * 100).round(2).to_numpy()
    d["ma"] = _minimas(d["c"].to_numpy(), (pa - pi).round(2), mes, DEGRAUS)
    d["mi"] = _minimas(d["ci"].to_numpy(), pi, mes, (LIMITE_INDICE,))
    return d, mes


def quantitativo(c: pd.Series, prov: pd.Series, ind: pd.Series, com_indice: bool = True) -> pd.Series:
    d, _ = _com_medias(c, prov, ind)
    passa = (d["c"] < d["ma"]) & d["mi"].notna() & ((d["ci"] < d["mi"]) | (not com_indice))        # NaN (menos de 12 meses) não passa
    return passa.reindex(c.index, fill_value=False)


def pontos(c: pd.Series, prov: pd.Series, ind: pd.Series) -> pd.DataFrame:
    """Ideia do usuário (27/12/2026): distância da ação até a média das mínimas dela menos a do índice, em pontos. `media`: a maior distância
    de cada um dos 12 últimos meses (o mês em curso só até aquele dia). `passa`: pior que o índice no dia E mais longe que essa média."""
    d, mes = _com_medias(c, prov, ind)
    d["pontos"] = (d["c"] / d["ma"] - d["ci"] / d["mi"]) * 100
    ate_hoje = d.groupby(mes)["pontos"].cummin()
    fechados = d.groupby(mes)["pontos"].min().rolling(MESES - 1, min_periods=MESES - 1).sum().shift(1)
    d["media"] = (pd.Series(mes, d.index).map(fechados) + ate_hoje) / MESES
    d["passa"] = (d["pontos"] < 0) & (d["pontos"] < d["media"])
    return d[["pontos", "media", "passa"]].reindex(c.index)


def marcas(preco: np.ndarray, var: np.ndarray, mes: np.ndarray, degraus: tuple) -> np.ndarray:
    """Posição das 12 quedas marcadas no gráfico (a mínima de cada mês, a mesma escolha de `_minimas`), vistas em cada pregão; -1 sem 12 meses."""
    saida, fechados, i = np.full((len(preco), MESES), -1), [], 0
    while i < len(preco):
        j, menores = i, [-1] * (len(degraus) + 1)
        while j < len(preco) and mes[j] == mes[i]:
            for k, entra in enumerate([var[j] <= -g for g in degraus] + [True]):
                if entra and (menores[k] < 0 or preco[j] < preco[menores[k]]):
                    menores[k] = j
            atual = next(m for m in menores if m >= 0)
            if len(fechados) >= MESES - 1:
                saida[j] = [*fechados[-(MESES - 1):], atual]
            j += 1
        fechados.append(atual)
        i = j
    return saida


def _media_das_fundas(v: np.ndarray) -> float:
    """Média só das quedas mais fundas que a média de todas."""
    return v[v <= v.mean()].mean()


def quedas_fundas(c: pd.Series, prov: pd.Series, ind: pd.Series) -> pd.DataFrame:
    """Ideia do usuário (28/12/2026): mede todas as quedas, separa as mais fundas que a média e tira a média só delas; a etapa aprova quando a
    distância de hoje toca essa linha. Na régua do gráfico (as médias de hoje) e só com as quedas vistas até a VÉSPERA.
    Ação: em pontos contra o índice no MESMO dia, e hoje pior que ele. Índice (`ind_`): a distância dele até a média das mínimas dele, e hoje
    abaixo dela. `fundas`: entre as 12 marcadas no gráfico. `todas`: entre todas as quedas fortes de 12 meses (ação, 4 pontos piores que o
    índice, ou 3, 2 e 1 se houver menos de 12 dias; índice, 1%). `zona`: a média das 12 marcadas, onde a faixa de aprovação começa; ela vai
    até a linha `fundas`."""
    d, mes = _com_medias(c, prov, ind)
    pc, pi, ma, mi = (d[k].to_numpy() for k in ("c", "ci", "ma", "mi"))
    var_i = (d["i"] * 100).round(2).to_numpy()
    dif = ((d["a"] * 100).round(2) - (d["i"] * 100).round(2)).round(2).to_numpy()
    lados = {"": (dif, DEGRAUS, lambda x, t: (pc[x] / ma[t] - pi[x] / mi[t]) * 100, marcas(pc, dif, mes, DEGRAUS)),
             "ind_": (var_i, (LIMITE_INDICE,), lambda x, t: (pi[x] / mi[t] - 1) * 100, marcas(pi, var_i, mes, (LIMITE_INDICE,)))}
    linhas = {f"{lado}{nome}": np.full(len(d), np.nan) for lado in lados for nome in ("fundas", "zona", "todas")}
    hoje = {lado: conta(np.arange(len(d)), np.arange(len(d))) for lado, (_, _, conta, _) in lados.items()}
    for t in range(1, len(d)):
        if np.isnan(ma[t]) or np.isnan(mi[t]):
            continue
        ini = max(0, t - 252)
        for lado, (var, degraus, conta, pos) in lados.items():
            if pos[t - 1, 0] >= 0:
                quedas = conta(pos[t - 1], t)
                linhas[f"{lado}fundas"][t], linhas[f"{lado}zona"][t] = _media_das_fundas(quedas), quedas.mean()
            dias = next((x for g in degraus if len(x := ini + np.flatnonzero(var[ini:t] <= -g)) >= MESES), None)
            if dias is not None:
                linhas[f"{lado}todas"][t] = _media_das_fundas(conta(dias, t))
    q = pd.DataFrame(linhas, d.index).add_prefix("linha_").assign(hoje=hoje[""], hoje_ind=hoje["ind_"])
    for k, linha in linhas.items():
        v = hoje["ind_" if k.startswith("ind_") else ""]
        q[k] = (v < 0) & (v <= linha)
    q["preco_entrada"] = ma * (linhas["fundas"] / 100 + pi / mi)         # preço em que a ação toca a linha das fundas, com o índice de hoje
    return q.reindex(c.index)


def fundo(c: pd.Series) -> pd.Series:
    """Menor fechamento dos 3 meses (SEPARA pregões) até a VÉSPERA."""
    return c.shift(1).rolling(SEPARA).min()


def em_partes(c: pd.Series, ind: pd.Series, sinal: pd.Series) -> pd.DataFrame:
    """Depois de cada entrada (compra no pregão seguinte): em quantos pregões, até 1 ano, a ação toca o fundo, e quanto rende em 1 ano contra o
    índice comprado inteiro na entrada: tudo na entrada, metade na entrada e metade no fundo, e tudo só no fundo. O que não foi usado fica
    parado, sem render. `fixo`: o fundo do dia da entrada. `movel`: o fundo de cada dia. Já no fundo na entrada: 0 pregão."""
    p, i, piso, ano = c.to_numpy(), ind.reindex(c.index).ffill().to_numpy(), fundo(c).to_numpy(), HORIZONTES["1 ano"]
    q = pd.DataFrame(np.nan, c.index, ["dias_fixo", "dias_movel", "p_entrada", "p_metade_fixo", "p_fundo_fixo", "p_metade_movel", "p_fundo_movel", "ano_cheio"])
    for t in np.flatnonzero(sinal.to_numpy()):
        fim = t + 1 + ano
        if np.isnan(piso[t]) or fim >= len(p):
            continue
        indice, na_entrada = i[fim] / i[t + 1] - 1, p[fim] / p[t + 1] - 1
        linha = {"ano_cheio": 1.0, "p_entrada": (na_entrada - indice) * 100}
        for nome, alvo in (("fixo", piso[t]), ("movel", piso[t:fim - 1])):
            achou = np.flatnonzero(p[t:fim - 1] <= alvo)
            no_fundo = p[fim] / p[t + achou[0] + 1] - 1 if len(achou) else 0.0
            linha |= {f"dias_{nome}": achou[0] if len(achou) else np.nan, f"p_metade_{nome}": ((na_entrada + no_fundo) / 2 - indice) * 100,
                      f"p_fundo_{nome}": (no_fundo - indice) * 100}
        q.iloc[t] = pd.Series(linha).reindex(q.columns)
    return q


def texto_partes(todos: pd.DataFrame) -> list[str]:
    t = todos[(todos["grupo"] == "As três etapas, entrada pela ação ou pelo índice") & todos["ano_cheio"].eq(1)] if "ano_cheio" in todos else todos[:0]
    if not len(t):
        return []
    n1 = lambda v: f"{v:+.1f}".replace(".", ",")      # noqa: E731
    linhas = [f"Entrada e fundo ({len(t)} entradas com 1 ano completo depois), 1 ano contra o índice comprado inteiro na entrada:", "",
              "| Como | Mediana | Média | Melhor que o índice | 10% piores casos |", "|---|---|---|---|---|"]
    for nome, col in (("Tudo na entrada", "p_entrada"), ("Metade na entrada, metade no fundo do dia da entrada", "p_metade_fixo"), ("Metade na entrada, metade no fundo de cada dia", "p_metade_movel"),
                      ("Tudo no fundo do dia da entrada", "p_fundo_fixo"), ("Tudo no fundo de cada dia", "p_fundo_movel")):
        v = t[col]
        linhas.append(f"| {nome} | {n1(v.median())} | {n1(v.mean())} | {(v > 0).mean() * 100:.0f}% | {n1(v.quantile(.1))} |")
    for nome, col in (("fundo do dia da entrada", "dias_fixo"), ("fundo de cada dia", "dias_movel")):
        d = t[col]
        linhas += ["", f"Tocou o {nome}: já na entrada {(d == 0).mean() * 100:.0f}%, em 1 mês {(d <= 21).mean() * 100:.0f}%, em 3 meses {(d <= 63).mean() * 100:.0f}%, "
                   f"em 1 ano {d.notna().mean() * 100:.0f}%; quem tocou depois da entrada esperou {d[d > 0].median():.0f} pregões (mediana)."]
    return linhas


def entregas(fatos: dict) -> list[str]:
    datas = {e.get("filed", "") for tag in (fg.TAG_LPA_TOTAL, fg.TAG_LPA_CONTINUAS)
             for e in ((((fatos.get("facts") or {}).get("us-gaap") or {}).get(tag) or {}).get("units") or {}).get("USD/shares", [])}
    return sorted(d for d in datas if d)


def fatos_ate(fatos: dict, dia: str) -> dict:
    """companyfacts como era no fim de `dia`: só o que já tinha sido entregue."""
    g = (fatos.get("facts") or {}).get("us-gaap") or {}
    tags = (fg.TAG_LPA_TOTAL, fg.TAG_LPA_CONTINUAS, *fg.TAGS_RECEITA, *fg.base_acoes.TAGS_ACOES)
    return {"facts": {"us-gaap": {t: {"units": {u: [e for e in xs if e.get("filed", "9") <= dia] for u, xs in g[t].get("units", {}).items()}}
                                  for t in tags if t in g}}}


def foto(fatos: dict, dia: str) -> dict:
    """O lucro que a tela teria depois da entrega de `dia`."""
    f = fatos_ate(fatos, dia)
    gaap = fg.lpa_ttm_sec(f, dt.date.fromisoformat(dia))
    if gaap.get("status") != "ok":
        return {}
    tri = modos.trimestre_oficial({**gaap, **fg.quinto_trimestre_sec(f, None, gaap)})
    return {"lpa": gaap["lpa_12m"], "anual": [(a["ano"], a["lpa"]) for a in fg.lpa_anual_sec(f) if not a["moeda"]], "entregue": dia,
            "tri": {**tri, "trimestrePrejuizo": gaap["trimestres"][-1]["lpa"] < 0}}


def crescimento_novo(lpa: float | None, tri: dict, lucro_minimo: float = LUCRO_MINIMO, receita_minima: float = RECEITA_MINIMA) -> bool | None:
    """Regra em estudo (28/12/2026): sem prejuízo, lucro do trimestre +10% (ou saiu de prejuízo) e receita +5% em um ano. O PEG não decide.
    Com os dois mínimos em 0, "livre": qualquer alta serve, e igual a um ano antes não passa."""
    lucro, receita = tri.get("lucroTrimestre"), tri.get("receitaTrimestre")
    if (lpa is not None and lpa <= 0) or tri.get("trimestrePrejuizo"):
        return False
    if lpa is None or receita is None or (lucro is None and not tri.get("saiuDePrejuizo")):
        return None
    chega = lambda v, minimo: v >= minimo and v > 0      # noqa: E731
    return (lucro is None or chega(lucro, lucro_minimo)) and chega(receita, receita_minima)


def crescimento(c: pd.Series, splits: pd.Series, fatos: dict) -> pd.Series:
    """A etapa da tela: True, False ou None em cada pregão."""
    return crescimentos(c, splits, fatos)["cresc"]


def crescimentos(c: pd.Series, splits: pd.Series, fatos: dict) -> pd.DataFrame:
    """A etapa da tela (`cresc`), a em estudo (`novo`) e o que as decide. O balanço entregue num dia só conta no pregão seguinte."""
    saida, datas, fotos = [(None,) * 7] * len(c), entregas(fatos), {}
    pos = np.searchsorted(np.array(datas), [f"{d:%Y-%m-%d}" for d in c.index], side="left") - 1
    for n, (dia, preco) in enumerate(c.items()):
        if pos[n] < 0:
            continue
        entrega = datas[pos[n]]
        if entrega not in fotos:
            x = fotos[entrega] = foto(fatos, entrega)
            if x:                      # preço do Yahoo vem na base de ações de hoje; o LPA, na base do dia da entrega
                x["fator"] = float(splits[splits.index > pd.Timestamp(entrega)].prod())
        x = fotos[entrega]
        if not x or (dia.date() - dt.date.fromisoformat(entrega)).days > fg.CONTABIL_IDADE_MAX:
            continue
        pl = preco * x["fator"] / x["lpa"] if x["lpa"] > 0 else None
        passa = estudo.crescimento({"lpa": x["lpa"], "pl": pl, "lynch": {"pegRealizado": peg_realizado(pl, x["anual"]), **x["tri"]}})[0]
        saida[n] = (passa, crescimento_novo(x["lpa"], x["tri"]), crescimento_novo(x["lpa"], x["tri"], 0, 0),
                    x["lpa"] > 0 and not x["tri"]["trimestrePrejuizo"], pl, x["tri"].get("lucroTrimestre"), x["tri"].get("receitaTrimestre"))
    d = pd.DataFrame(saida, c.index, ["cresc", "novo", "livre", "sem_prejuizo", "pl", "lucro", "receita"], dtype=object)
    return d.astype({"pl": float, "lucro": float, "receita": float})


# ------------------------------------------------------------ o que veio depois
def depois(c: pd.Series, ind: pd.Series) -> pd.DataFrame:
    """Retorno da ação e a diferença para o índice, comprando no fechamento do pregão SEGUINTE."""
    ind = ind.reindex(c.index).ffill()
    q = {}
    for nome, n in HORIZONTES.items():
        a, i = c.shift(-1 - n) / c.shift(-1) - 1, ind.shift(-1 - n) / ind.shift(-1) - 1
        q[nome], q[nome + " x"] = a * 100, (a - i) * 100
    return pd.DataFrame(q)


def casos(passa: np.ndarray) -> list[int]:
    """Primeiro dia de cada caso: o mesmo sinal da mesma ação só volta a contar depois de SEPARA pregões."""
    saida = []
    for i in np.flatnonzero(passa):
        if not saida or i - saida[-1] >= SEPARA:
            saida.append(int(i))
    return saida


def resumo(tab: pd.DataFrame) -> dict:
    r = {"casos": len(tab), "acoes": int(tab["ticker"].nunique()) if len(tab) else 0, "meses": int(tab["mes"].nunique()) if len(tab) else 0}
    for nome in HORIZONTES:
        v, x = tab[nome].dropna(), tab[nome + " x"].dropna()
        r[nome] = {"n": len(x), "retorno": round(v.median(), 1), "contra_indice": round(x.median(), 1), "media_contra": round(x.mean(), 1),
                   "bateu": round((x > 0).mean() * 100)} if len(x) else {"n": 0}
    return r


def classificacao(quadros: list[pd.DataFrame], regra: str = "novo") -> list[dict]:
    """O desempate da Lista FINTAI em estudo (28/12/2026, pedido do usuário): no 1º pregão de cada mês, ordena quem passa em `regra` e
    compara a metade de cima com a de baixo e as 20 primeiras com as outras, em 1 ano contra o índice. Posição em cada módulo: receita ÷ P/L,
    preço ÷ média de 1 ano e preço ÷ entrada da ação; `Etapas` antes: quem passou em mais etapas vem primeiro, como na lista.
    Só pela receita: a maior alta em um ano primeiro. `anos`: em quantos anos a mediana de cima foi maior que a de baixo (um acerto só não basta);
    `ações`: quantas ações diferentes estiveram em cima (se forem poucas, o resultado é delas, não da ordem)."""
    t = pd.concat([q.drop_duplicates("mes") for q in quadros])
    t = t[t[regra].eq(True) & t[["pl", "receita", "preco_media", "preco_entrada", "1 ano x"]].notna().all(axis=1)].copy()
    t = t[t.groupby("mes")["ticker"].transform("size") >= MINIMO_NO_MES]
    if not len(t):
        return []
    pos = lambda v: v.groupby(t["mes"]).rank(method="first")      # noqa: E731
    t = t.sort_values(["mes", "ticker"]).reset_index(drop=True)
    cresc, cons, quant = pos(-t["receita"] / t["pl"]), pos(t["preco_media"]), pos(t["preco_entrada"])
    com_salto = pos(-t["receita"] / t["pl"] + t["salto"] * 1e9)
    receita, lucro = pos(-t["receita"]), pos(-t["lucro"].astype(float).fillna(np.inf))      # sem % = saiu de prejuízo: vem na frente
    etapas = t["cons"].astype(int) + (t["cons"] & t["entrada_dois"]).astype(int)
    ordens = {"Só Crescimento (receita ÷ P/L)": cresc, "Só Conservador": cons, "Só Quantitativo": quant, "3 módulos, pesos iguais": cresc + cons + quant,
              "3 módulos, Crescimento em dobro": 2 * cresc + cons + quant, "3 módulos, salto no fim do Crescimento": com_salto + cons + quant,
              "Etapas antes, pesos iguais": cresc + cons + quant - etapas * 1e6, "Etapas antes, Crescimento em dobro": 2 * cresc + cons + quant - etapas * 1e6,
              "Só receita (a que mais cresceu)": receita, "Só lucro (o que mais cresceu)": lucro, "Receita e lucro, pesos iguais": receita + lucro,
              "Etapas antes, receita": receita - etapas * 1e6}
    saida, n = [], t.groupby("mes")["ticker"].transform("size")
    ano = t["mes"].astype(str).str[:4]
    for nome, nota in ordens.items():
        lugar = pos(nota)
        for corte, cima, vale in (("metade", lugar <= n / 2, n > 0), (f"{TOPO} primeiras", lugar <= TOPO, n >= TOPO * 1.25)):
            partes = {}
            for lado, quem in (("cima", cima & vale), ("baixo", ~cima & vale)):
                x = t.loc[quem, "1 ano x"]
                partes[lado] = {"n": len(x), "bateu": round((x > 0).mean() * 100), "mediana": round(x.median(), 1), "media": round(x.mean(), 1)} if len(x) else {"n": 0}
            medianas = t[vale].groupby([ano[vale], cima[vale]])["1 ano x"].median().unstack().reindex(columns=[True, False]).dropna()
            saida.append({"ordem": nome, "corte": corte, "meses": int(t.loc[vale, "mes"].nunique()), **partes, "acoes": int(t.loc[cima & vale, "ticker"].nunique()),
                          "anos": len(medianas), "anos_cima": int((medianas[True] > medianas[False]).sum())})
    return saida


def texto_classificacao(linhas: list[dict], regra: str = "Crescimento novo") -> list[str]:
    if not linhas:
        return []
    n1 = lambda v: f"{v:+.1f}".replace(".", ",")      # noqa: E731
    cel = lambda x: f"{x['bateu']}% ({n1(x['mediana'])}; média {n1(x['media'])}; {x['n']})" if x["n"] else "sem dado"      # noqa: E731
    return [f"Desempate em estudo, entre quem passa no {regra}, no 1º pregão de cada mês: em quantos % a ação foi melhor que o índice em 1 ano "
            "(mediana e média em pontos; quantas). Meses vizinhos olham quase o mesmo ano, não são provas separadas:", "",
            "| Ordem | Corte | Meses | De cima | De baixo | Anos em que a de cima foi melhor | Ações diferentes em cima |", "|---|---|---|---|---|---|---|",
            *(f"| {x['ordem']} | {x['corte']} | {x['meses']} | {cel(x['cima'])} | {cel(x['baixo'])} | {x['anos_cima']} de {x['anos']} | {x['acoes']} |" for x in linhas)]


# ------------------------------------------------------------ dados
def precos(ticker: str) -> pd.DataFrame:
    import yfinance as yf
    h = yf.Ticker(ticker).history(period=f"{ANOS + 1}y", auto_adjust=False)
    h.index = h.index.tz_localize(None).normalize()
    return h[~h.index.duplicated(keep="last")].dropna(subset=["Close"])


def expectativa(dois_anos: pd.Series, efetiva: pd.Series, dias: pd.DatetimeIndex) -> pd.DataFrame:
    """O que o mercado esperava dos juros na VÉSPERA de cada pregão. `juro_alta`: título de 2 anos 0,25 ponto ou mais acima do juro do Fed.
    `juro_subindo`: o de 2 anos 0,25 ponto ou mais acima de 3 meses antes. Dia sem dado fica fora dos dois lados."""
    y = dois_anos.reindex(dias.union(dois_anos.index)).ffill(limit=5).reindex(dias).shift(1)
    f = efetiva.reindex(dias.union(efetiva.index)).ffill(limit=10).reindex(dias).shift(1)
    acima, subiu = (y - f).round(4), (y - y.shift(SEPARA)).round(4)
    return pd.DataFrame({"juro_alta": acima >= JURO_MUDA, "juro_sem_alta": acima < JURO_MUDA,
                         "juro_subindo": subiu >= JURO_MUDA, "juro_sem_subir": subiu < JURO_MUDA})


def juros(dias: pd.DatetimeIndex) -> pd.DataFrame:
    import requests

    def baixar(serie, codigo):
        for n in range(4):                       # o site do Fed às vezes responde 200 com o arquivo vazio
            r = requests.get(FED.format(serie, dias[0].year - 1, dias[-1].year), timeout=60)
            r.raise_for_status()
            if codigo in r.text:
                return serie_fed(r.text, codigo)
            time.sleep(5 * (n + 1))
        raise RuntimeError(f"H.15 do Fed sem a série {codigo}")
    return expectativa(baixar(*FED_2_ANOS), baixar(*FED_EFETIVA), dias)


def uma(ticker: str, info: dict, indices: dict, cab: dict | None) -> tuple[pd.DataFrame, dict]:
    h = precos(ticker)
    ind = indices[info["indice"]]["Close"].reindex(h.index)
    c = h["Close"]
    d = pd.DataFrame({"cons": conservador(c), "quant": quantitativo(c, h["Dividends"], ind)})
    d["fora"], d["quant_acao"] = ~d["cons"], quantitativo(c, h["Dividends"], ind, com_indice=False)
    pts = pontos(c, h["Dividends"], ind)
    d["fora_do_padrao"], d["no_padrao"] = pts["passa"].eq(True), pts["media"].notna() & ~pts["passa"].eq(True)
    fundas = quedas_fundas(c, h["Dividends"], ind)
    d = d.join(fundas[["fundas", "zona", "todas", "ind_fundas", "ind_zona", "ind_todas"]].eq(True))
    for x in ("fundas", "zona", "todas"):
        d[f"ou_{x}"] = d[x] | d[f"ind_{x}"]
        d[f"nem_{x}"] = fundas[[f"linha_{x}", f"linha_ind_{x}"]].notna().all(axis=1) & ~d[f"ou_{x}"]
    d["faixa"] = d["ou_zona"] & ~d["ou_fundas"]
    d["entrada"], d["entrada_so_ind"] = d["fundas"] | d["ind_zona"], d["ind_zona"] & ~d["fundas"]
    d["entrada_dois"] = d["fundas"] & d["ind_zona"]
    d["nem_entrada"] = fundas[["linha_fundas", "linha_ind_zona"]].notna().all(axis=1) & ~d["entrada"]
    d["fundo"], d["ind_fundo"] = c <= fundo(c), ind <= fundo(ind)
    d["nem_fundo"] = fundo(c).notna() & ~d["fundo"] & ~d["ind_fundo"]
    d["queda25"], d["queda20"] = conservador(c, 0.75), conservador(c, 0.80)
    d = d.join(indices["juros"])
    if cab:
        cik = fg.cik_do_ticker(ticker, cab)[0]
        d = d.join(crescimentos(c, h.loc[h["Stock Splits"] > 0, "Stock Splits"], fg.fatos_sec(ticker, cik, cab)))
        for x in ("cresc", "novo", "livre"):
            d[f"{x}_nao"] = d[x].eq(False)
        for nome, cortes in FAIXAS.items():
            for de, ate in zip(cortes, (*cortes[1:], np.inf)):
                d[f"{nome}_{de}"] = d[nome].ge(de) & d[nome].lt(ate)
        d["salto"] = d["lucro"] > SALTO
        d["sem_salto"] = ~d["salto"]
        d["preco_media"], d["preco_entrada"] = c / media_1a(c), c / fundas["preco_entrada"]
    d = pd.concat([d, depois(c, ind), em_partes(c, ind, d["cons"] & d["entrada"])], axis=1).iloc[252:]
    d["ticker"], d["mes"], d["dia"] = ticker, d.index.strftime("%Y-%m"), d.index.strftime("%Y-%m-%d")
    return d.reset_index(drop=True), {"pregoes": len(d)}


def comparar(quadros: list[pd.DataFrame], tem_lucro: bool) -> tuple[dict, pd.DataFrame]:
    grupos, todos = {}, []
    for nome, etapas in GRUPOS.items():
        if not tem_lucro and DO_LUCRO & set(etapas):
            continue
        partes = [q.iloc[casos(np.logical_and.reduce([q[e].eq(True).to_numpy() for e in etapas]))].assign(grupo=nome) for q in quadros]
        t = pd.concat(partes, ignore_index=True)       # cada ação traz a própria numeração de linhas
        ano_cheio = t.dropna(subset=["1 ano x"])
        grupos[nome] = {**resumo(t), "por_ano": {str(k): int(v) for k, v in t["mes"].str[:4].value_counts().sort_index().items()},
                        "bateu_ano": {str(k): round((v > 0).mean() * 100) for k, v in ano_cheio.groupby(ano_cheio["mes"].str[:4])["1 ano x"]}}
        todos.append(t)
    base = pd.concat([q[q["cresc"].notna()] if tem_lucro else q for q in quadros])
    grupos["Qualquer dia (comparação)"] = resumo(base)
    return grupos, pd.concat(todos)


def texto(grupos: dict, meta: dict) -> str:
    n1 = lambda v: f"{v:+.1f}".replace(".", ",")      # noqa: E731
    linhas = [f"## Funil do Estudo no passado ({meta['acoes']} ações dos EUA, {meta['de']} a {meta['ate']})", "",
              "Mediana do que veio depois, em pontos contra o índice; entre parênteses, em quantos % dos casos a ação foi melhor que o índice.", "",
              "| Grupo | Casos | Ações | Meses | " + " | ".join(HORIZONTES) + " |", "|---" * (4 + len(HORIZONTES)) + "|"]
    for nome, r in grupos.items():
        cel = [f"{n1(r[h]['contra_indice'])} ({r[h]['bateu']}%)" if r[h]["n"] else "sem dado" for h in HORIZONTES]
        linhas.append(f"| {nome} | {r['casos']} | {r['acoes']} | {r['meses']} | " + " | ".join(cel) + " |")
    linhas += ["", "Casos por ano (muitos casos no mesmo mês são a mesma queda da bolsa, não provas separadas; entre parênteses, quantos % venceram o índice em 1 ano):", ""]
    linhas += [f"- {nome}: " + (", ".join(f"{ano}: {n}" + (f" ({r['bateu_ano'][ano]}%)" if ano in r["bateu_ano"] else "") for ano, n in r["por_ano"].items()) or "nenhum") for nome, r in grupos.items() if "por_ano" in r]
    return "\n".join([*linhas, "", "Juros: título americano de 2 anos e juro efetivo do Fed (H.15, Federal Reserve), sempre os da véspera.", "", "Limites: lista de ações de hoje (quem sumiu da bolsa não aparece); sem dividendos; sem P/L guidance; bancos fora. "
                      "Passado não garante o futuro; ferramenta de estudo, não é recomendação de investimento.",
                      *(["", "Não lidas: " + ", ".join(meta["falhas"])] if meta["falhas"] else [])])


def lista(tickers: list[str]) -> list[str]:
    from utils.lucro_eua import acompanhados
    return tickers or acompanhados()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tickers", nargs="*")
    ap.add_argument("--saida", required=True)
    ap.add_argument("--cadastro", default="../dados/fechamentos", help="pasta do ramo dados-fechamentos (setor e bolsa de cada ação)")
    ap.add_argument("--sem-lucro", action="store_true", help="só as etapas de preço (sem a SEC)")
    a = ap.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(message)s")
    cab = None if a.sem_lucro else fg.cabecalho_sec()
    if not cab and not a.sem_lucro:
        print("ERRO: sem SEC_CONTACT_EMAIL (Secret do GitHub).", file=sys.stderr)
        return 1
    import yfinance as yf
    from tela.series import INDICE_EUA
    indices, tickers = {s: precos(s) for s in ("^IXIC", "^GSPC")}, lista(a.tickers)
    indices["juros"] = juros(indices["^IXIC"].index)

    def ler(t):
        cad = fg._ler_json(Path(a.cadastro) / f"{t}.json", {}).get("cadastro") or yf.Ticker(t).get_info()
        if str(cad.get("industry") or "").startswith(("Banks", "Capital Markets")):
            return t, None, "banco"
        indice = INDICE_EUA.get(cad.get("exchange"))
        return (t, uma(t, {"indice": indice[0]}, indices, cab)[0], "") if indice else (t, None, "sem índice")

    quadros, falhas, bancos = [], [], []
    with ThreadPoolExecutor(4) as ex:
        for t, f in [(t, ex.submit(ler, t)) for t in tickers]:
            try:
                t, q, motivo = f.result()
            except Exception as e:  # noqa: BLE001 - uma ação com erro não derruba o teste
                falhas.append(f"{t} ({e.__class__.__name__})")
                continue
            if q is None:
                bancos.append(f"{t} ({motivo})")
            elif len(q):
                quadros.append(q)
            else:
                falhas.append(f"{t} (menos de 1 ano de preço)")
    grupos, todos = comparar(quadros, bool(cab))
    meta = {"acoes": len(quadros), "de": min(q["dia"].iloc[0] for q in quadros), "ate": max(q["dia"].iloc[-1] for q in quadros), "falhas": falhas,
            "fora": bancos}
    ordem = {nome: classificacao(quadros, regra) if cab else [] for nome, regra in (("Crescimento novo", "novo"), ("Crescimento livre", "livre"))}
    partes = [*texto_partes(todos), *(x for nome, linhas in ordem.items() for x in ("", *texto_classificacao(linhas, nome)))]
    pasta = Path(a.saida)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / "resumo.json").write_text(json.dumps({"meta": meta, "grupos": grupos, "classificacao": ordem}, ensure_ascii=False, indent=1), encoding="utf-8")
    todos.round(2).to_csv(pasta / "casos.csv", index=False)
    (pasta / "resumo.md").write_text("\n".join([texto(grupos, meta), "", *partes]) + "\n", encoding="utf-8")
    print("\n".join([texto(grupos, meta), "", *partes]))
    tres = todos[todos["grupo"] == "As três etapas"]
    if len(tres):                     # caso a caso, no log da rodada
        print("\n" + tres[["dia", "ticker", *(f"{h} x" for h in HORIZONTES)]].sort_values("dia").round(1).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
