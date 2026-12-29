"""Blocos dos modos Crescimento (Lynch) e Quantitativo (Simons), faixas por período e backtest.

Extraído de tela/dados.py sem mudar comportamento. tela.dados reexporta todos os nomes
(fachada de compatibilidade).
"""
from __future__ import annotations

import re

import pandas as pd

from calculos import Resultado, tem_historico
from tela.series import _n, _sem_fuso
from utils import base_acoes
from utils.lynch import PEG_CRESC_MAX, crescimento_anual, peg_realizado, peg_trimestre, veredito
from utils.percentile import percentil_na_faixa, zonas
from utils.signals import backtest_percentil, decidir_estado, selo_backtest
from utils.simons import SELO as SELO_SIMONS
from utils.simons import JANELA, classificar, historico, leitura, melhor_linha, queda_desde_topo, timing


def _pontos_anuais(serie) -> list[tuple[int, float]]:
    """Série anual -> [(ano, valor)], do mais antigo ao mais novo, sem cortar: o Yahoo já costuma
    trazer só ~4 anos por conta própria, mas a SEC (LPA anual dos EUA, ver app.lpa_anual_eua) pode
    trazer bem mais - cortar aqui também travaria "Média 5/10 anos" em "Sem dado" mesmo com a SEC
    tendo o histórico completo."""
    if serie is None or not len(serie):
        return []
    s = serie.dropna().sort_index()
    return [(int(ts.year), float(v)) for ts, v in s.items()]


def _media_n_anos(pontos: list[tuple[int, float]], n: int) -> float | None:
    """Média simples do LPA dos últimos n anos; None se o Yahoo não tiver os n anos (nunca estende
    com menos anos do que o pedido, nem mistura com dado trimestral)."""
    if len(pontos) < n:
        return None
    return sum(v for _, v in pontos[-n:]) / n


def _estimativa(df, linhas, coluna):
    """Crescimento estimado pelos analistas (fração no Yahoo -> %). Devolve (valor, linha usada)."""
    if df is None or getattr(df, "empty", True) or coluna not in df.columns:
        return None, None
    for linha in linhas:
        if linha in df.index:
            v = _n(df.loc[linha, coluna])
            if v is not None:
                return v * 100, linha
    return None, None


def _pl_oficial(pl, lpa_fonte: str | None):
    """P/L só quando o LPA contábil de 12 meses veio de fonte oficial (SEC/CVM/release), nunca do Yahoo."""
    if pl is None or not lpa_fonte or lpa_fonte.lower().startswith("yahoo") or "sem conversão" in lpa_fonte:
        return None
    return pl


_NAO_CONTABIL = ("ajustad", "não-gaap", "nao-gaap", "não gaap", "non-gaap", "non gaap", "adjusted", "recorrente")


def guidance_proximo_ano(g: dict | None, ultimo_ano: int | None) -> tuple[tuple[int, float] | None, dict | None, str]:
    """Ponto (ano, LPA) do guidance OFICIAL da empresa para o ano fiscal seguinte ao último realizado.

    Só entra guidance CONTÁBIL/GAAP dito explicitamente (`lucro_tipo`), com ano fiscal informado e igual
    ao último realizado + 1, e - se vier em lucro total - com ações do cadastro oficial (nunca do Yahoo).
    Ajustado nunca entra em conta (CLAUDE.md 2.4). Devolve (ponto, info para a tela, motivo de ficar fora)."""
    if not g or ultimo_ano is None:
        return None, None, ""
    tipo = (g.get("lucroTipo") or "").lower()
    rotulo = f"{g.get('fonte', '')}, {g.get('data', '')}".strip(", ")
    if any(x in tipo for x in _NAO_CONTABIL) or not ("contábil" in tipo or "contabil" in tipo or "gaap" in tipo):
        return None, None, f"Guidance da empresa ({g.get('lucroTipo') or 'tipo de lucro não informado'}) não entra: só guidance contábil/GAAP"
    m = re.search(r"(\d{4})", g.get("periodo") or "")
    if not m:
        return None, None, "Guidance da empresa sem ano fiscal informado: não entra"
    ano = int(m.group(1))
    if ano != ultimo_ano + 1:
        return None, None, f"Guidance da empresa é de {ano}, não do próximo ano fiscal ({ultimo_ano + 1}): não entra"
    if not g.get("porLpa") and (g.get("acoesFonte") or "").lower().startswith("yahoo"):
        return None, None, "Guidance da empresa em lucro total com ações do Yahoo: não entra"
    lpa = g.get("lpa")
    if lpa is None or lpa <= 0:
        return None, None, "Guidance da empresa sem lucro por ação positivo: não entra"
    return (ano, float(lpa)), {"ano": ano, "lpa": float(lpa), "fonte": rotulo, "tipo": g.get("lucroTipo")}, ""


def peg_oficial(d: dict, pl, lpa_fonte: str | None = None, guidance: dict | None = None) -> dict:
    """PEG realizado (CLAUDE.md 3.3): P/L contábil oficial ÷ crescimento do LPA anual oficial, com o
    guidance oficial contábil do próximo ano fiscal como último ponto quando existir.

    EUA: LPA anual da SEC (10-K/20-F, `lpa_anual_fonte`). B3: o app ainda não tem o histórico anual
    oficial da CVM (só os 4 trimestres do TTM) -> sem PEG, com o motivo. Nada do Yahoo nem de analista."""
    fonte_anual = d.get("lpa_anual_fonte") or ""
    base = {"fontePL": lpa_fonte or "", "fonteCrescimento": fonte_anual, "guidance": None, "guidanceMotivo": ""}
    if not fonte_anual:
        sec = d.get("lpa_anual_sec_motivo")   # só existe para ticker fora da B3 (app.pacote)
        motivo = (f"Sem lucro anual oficial da SEC ({sec})" if sec
                  else "Sem histórico anual oficial da CVM no app (só os 4 trimestres do lucro de 12 meses)")
        r = peg_realizado(None, [])
        return {**base, **r, "motivo": motivo}
    pontos = _pontos_anuais(d.get("lpa_anual"))
    ponto, info_g, motivo_g = guidance_proximo_ano(guidance, pontos[-1][0] if pontos else None)
    r = peg_realizado(_pl_oficial(pl, lpa_fonte), pontos, ponto)
    return {**base, **r, "guidance": info_g if r["comGuidance"] else None, "guidanceMotivo": motivo_g}


def _data_br(txt):
    try:
        return pd.to_datetime(txt, format="%d/%m/%Y")
    except (TypeError, ValueError):
        return None


def peg_futuro_trimestre(ot: dict | None, lpa_sec: dict | None, pl, lpa_fonte: str | None) -> dict:
    """PEG futuro do próximo trimestre (pedido do usuário, 16/12/2026), só com dado oficial:
    P/L contábil ÷ crescimento do LPA GAAP guiado pela empresa (ponto médio, 8-K/6-K na SEC) contra o
    mesmo trimestre do ano anterior realizado (`contabil_sec.json`, GAAP).

    Alinhamento pelas datas, sem adivinhar trimestre fiscal: o guidance tem de ter saído até 120 dias
    depois do último trimestre realizado (ou seja, é o do trimestre seguinte), e o mesmo trimestre do
    ano anterior é o 1º dos 4 trimestres do TTM (fim 250-290 dias antes do último)."""
    base = {"peg": None, "crescimento": None, "motivo": "", "periodo": "", "lpaGuia": None,
            "lpaGuiaMin": None, "lpaGuiaMax": None, "fonteGuia": "", "dataGuia": "", "urlGuia": "",
            "lpaAnoAntes": None, "fimAnoAntes": "", "fonteAnoAntes": ""}
    if not ot or ot.get("lpaMin") is None or ot.get("lpaMax") is None:
        return {**base, "motivo": "Sem guidance trimestral de lucro por ação da empresa"}
    base.update(periodo=ot.get("periodo") or "", lpaGuiaMin=ot["lpaMin"], lpaGuiaMax=ot["lpaMax"],
                lpaGuia=(ot["lpaMin"] + ot["lpaMax"]) / 2, fonteGuia=ot.get("fonte") or "",
                dataGuia=ot.get("data") or "", urlGuia=ot.get("url") or "")
    if ot.get("lpaBase") != "GAAP":
        tipo = "não-GAAP (ajustado)" if ot.get("lpaBase") == "não-GAAP" else "sem base contábil confirmada"
        return {**base, "motivo": f"Guidance trimestral {tipo}: só entra guidance contábil (GAAP)"}
    if ot.get("moedaOriginal"):
        return {**base, "motivo": "Guidance convertido de outra moeda: não entra"}
    tri = (lpa_sec or {}).get("trimestres") or []
    if not lpa_sec or lpa_sec.get("status") != "ok" or len(tri) < 4:
        return {**base, "motivo": "Sem os 4 trimestres contábeis da SEC deste ticker no app"}
    antes, ultimo = tri[-4], tri[-1]
    f_antes, f_ult, f_guia = _data_br(antes.get("fim")), _data_br(ultimo.get("fim")), _data_br(ot.get("data"))
    if f_antes is None or f_ult is None or f_guia is None or not 250 <= (f_ult - f_antes).days <= 290:
        return {**base, "motivo": "Trimestres da SEC sem datas consecutivas: não dá para achar o mesmo trimestre do ano anterior"}
    if not 0 < (f_guia - f_ult).days <= 120:
        return {**base, "motivo": "Guidance não é do trimestre seguinte ao último divulgado: não entra"}
    if (antes.get("tipo") or "GAAP") != "GAAP" or antes.get("lpa") is None:
        return {**base, "motivo": "Mesmo trimestre do ano anterior sem lucro por ação GAAP"}
    base.update(lpaAnoAntes=float(antes["lpa"]), fimAnoAntes=antes.get("fim") or "",
                fonteAnoAntes=antes.get("fonte") or "SEC (GAAP)")
    r = peg_trimestre(_pl_oficial(pl, lpa_fonte), base["lpaGuia"], base["lpaAnoAntes"])
    return {**base, **r}


def _motivo_curto(txt: str) -> str:
    """Só a 1ª parte do motivo (antes de ':'), para o card compacto."""
    return (txt or "").split(":")[0].strip()


def _ttm_ano_antes(lpa_sec: dict) -> tuple[dict | None, str]:
    """TTM terminado 12 meses antes do atual: os 4 trimestres GAAP de `trimestres_anteriores` (os 4
    imediatamente anteriores aos 4 do TTM, cada um com link da SEC). Nunca o LPA do ano fiscal (10-K):
    o ano fiscal termina em outra data e não é o TTM de 12 meses atrás."""
    tri = lpa_sec.get("trimestres") or []
    ant = lpa_sec.get("trimestres_anteriores") or []
    if len(tri) < 4 or len(ant) < 4:
        return None, "Sem 8 trimestres GAAP da SEC"
    ant = ant[-4:]
    if any((t.get("tipo") or "GAAP") != "GAAP" or t.get("lpa") is None for t in ant + tri[-4:]):
        return None, "Sem 8 trimestres GAAP da SEC"
    fins = [_data_br(t.get("fim")) for t in ant + tri[-4:]]
    if any(f is None for f in fins) or not base_acoes.consecutivos(fins):
        return None, "Trimestres da SEC sem datas consecutivas"
    antes = lpa_sec.get("trimestre_ano_antes") or {}
    if antes.get("fim") and (antes["fim"] != ant[-1].get("fim") or antes.get("lpa") != ant[-1].get("lpa")):
        return None, "Trimestres anteriores não batem com o mesmo trimestre do ano anterior gravado"
    return {"lpa": round(sum(float(t["lpa"]) for t in ant), 4), "fim": ant[-1].get("fim") or "",
            "inicio": ant[0].get("fim") or "", "fonte": ant[-1].get("fonte") or "SEC (GAAP)",
            "url": ant[-1].get("url") or ""}, ""


def guidance_ajustado(ot: dict | None, lpa_sec: dict | None, preco, pl, lpa_fonte: str | None) -> dict | None:
    """P/L guidance quando a empresa só dá previsão AJUSTADA (24/12/2026, pedido do usuário, caso SNDK). Nunca gera PEG nem
    entra no P/L principal. Mesmas travas de data da regra 1 e mesma conta (LPA 12m − trimestre que sai + previsão).

    `descontado`: a empresa informou quanto deixou de fora -> previsão − esse valor (conta do app, identificada na tela).
    Sem essa informação: o número da empresa, marcado [Ajustado]."""
    if not ot or ot.get("lpaBase") != "não-GAAP" or ot.get("lpaMin") is None or ot.get("lpaMax") is None:
        return None
    pt = peg_futuro_trimestre({**ot, "lpaBase": "GAAP"}, lpa_sec, pl, lpa_fonte)
    if pt["lpaGuia"] is None or pt["lpaAnoAntes"] is None or not preco or preco <= 0:
        return None
    tri = lpa_sec["trimestres"][-4:]
    if any(t.get("lpa") is None for t in tri):
        return None
    meio, a, b = pt["lpaGuia"], ot.get("lpaAjusteMin"), ot.get("lpaAjusteMax")
    desconto = (a + b) / 2 if a is not None and b is not None and 0 < a <= b < meio else None
    guia = meio - (desconto or 0)
    ttm = lpa_sec.get("lpa_12m")
    ttm = float(ttm) if ttm is not None else sum(float(t["lpa"]) for t in tri)
    pro_forma = ttm - pt["lpaAnoAntes"] + guia
    if guia <= 0 or pro_forma <= 0:
        return None
    return {"descontado": desconto is not None, "periodo": pt["periodo"], "lpaEmpresa": _n(meio, 4), "desconto": _n(desconto, 4),
            "lpaGuia": _n(guia, 4), "lpaProForma": _n(pro_forma, 4), "plFuturo": _n(preco / pro_forma, 4),
            "lpaGuiaAnual": _n(guia * 4, 4), "plGuiaAnual": _n(preco / (guia * 4), 4),
            "fonteGuia": pt["fonteGuia"], "urlGuia": pt["urlGuia"]}


def card_futuro(ot: dict | None, lpa_sec: dict | None, preco, pl, lpa_fonte: str | None) -> dict:
    """Cascata de `_card_futuro` + `ajustado` (guidance_ajustado): só quando não há guidance GAAP válido (regra 1)."""
    c = _card_futuro(ot, lpa_sec, preco, pl, lpa_fonte)
    return {**c, "ajustado": None if c["regra"] == 1 else guidance_ajustado(ot, lpa_sec, preco, pl, lpa_fonte)}


def _card_futuro(ot: dict | None, lpa_sec: dict | None, preco, pl, lpa_fonte: str | None) -> dict:
    """Card de futuro compacto (pedido do usuário, 19/12/2026), em cascata, nunca em branco:

    1. Com guidance GAAP oficial do próximo trimestre (mesmas travas de `peg_futuro_trimestre`):
       P/L Futuro (pro-forma) = cotação ÷ (LPA TTM − trimestre que sai + ponto médio do guidance).
       Sem anualizar. PEG futuro só com crescimento implícito (guidance x trimestre que sai, que é o
       mesmo trimestre do ano anterior) positivo até 100%; senão, o motivo curto.
    2. Sem guidance GAAP: crescimento realizado = LPA TTM atual x LPA TTM de 12 meses atrás (8
       trimestres GAAP da SEC); PEG realizado só com crescimento positivo até 100%.
    3. Nem isso: só o P/L TTM, com o motivo curto."""
    pl_of = _pl_oficial(pl, lpa_fonte)
    base = {"regra": 3, "pl": _n(pl_of, 4), "plFuturo": None, "peg": None, "pegMotivo": "", "crescimento": None,
            "motivo": "", "aviso": "", "preco": _n(preco, 4), "lpaTtm": None, "fimTtm": "",
            "lpaSai": None, "fimSai": "", "lpaGuia": None, "lpaGuiaMin": None, "lpaGuiaMax": None,
            "periodo": "", "lpaProForma": None, "lpaGuiaAnual": None, "plGuiaAnual": None,
            "fonteGuia": "", "urlGuia": "",
            "lpaTtmAntes": None, "fimTtmAntes": "", "fonteTtmAntes": "", "urlTtmAntes": "",
            "receitaGuia": None, "fonte": "SEC (GAAP)"}
    tri = (lpa_sec or {}).get("trimestres") or []
    ok_sec = bool(lpa_sec) and lpa_sec.get("status") == "ok" and len(tri) >= 4 \
        and all(t.get("lpa") is not None for t in tri[-4:])
    if ok_sec:
        lpa_ttm = lpa_sec.get("lpa_12m")
        lpa_ttm = float(lpa_ttm) if lpa_ttm is not None else round(sum(float(t["lpa"]) for t in tri[-4:]), 4)
        base.update(lpaTtm=_n(lpa_ttm, 4), fimTtm=tri[-1].get("fim") or "")
    motivos = []

    # ---- regra 1: guidance GAAP oficial do próximo trimestre
    pt = peg_futuro_trimestre(ot, lpa_sec, pl, lpa_fonte)
    if ok_sec and pt["lpaGuia"] is not None and pt["lpaAnoAntes"] is not None:
        lpa_pf = base["lpaTtm"] - pt["lpaAnoAntes"] + pt["lpaGuia"]
        dados_g = dict(lpaSai=_n(pt["lpaAnoAntes"], 4), fimSai=pt["fimAnoAntes"], lpaGuia=_n(pt["lpaGuia"], 4),
                       lpaGuiaMin=_n(pt["lpaGuiaMin"], 4), lpaGuiaMax=_n(pt["lpaGuiaMax"], 4),
                       periodo=pt["periodo"], lpaProForma=_n(lpa_pf, 4), fonteGuia=pt["fonteGuia"],
                       urlGuia=pt["urlGuia"])
        if lpa_pf <= 0:
            motivos.append("Lucro pro-forma negativo")
        elif preco is None or preco <= 0:
            motivos.append("Sem cotação")
        else:
            # Tile de referência (19/12/2026, pedido do usuário): ponto médio do guidance do trimestre × 4.
            # Conta nossa, não projeção anual da empresa; não muda a regra 1 nem o P/L pro-forma.
            lpa_anual = pt["lpaGuia"] * 4
            anual = dict(lpaGuiaAnual=_n(lpa_anual, 4),
                         plGuiaAnual=_n(preco / lpa_anual, 4) if lpa_anual > 0 else None)
            # 6ª linha do card "Últimos trimestres" (pedido do usuário, 19/12/2026): receita do guidance
            # (ponto médio), só como previsão; nunca entra no TTM
            rec = None
            if ot and ot.get("receitaMin") is not None and ot.get("receitaMax") is not None:
                rec = _n((ot["receitaMin"] + ot["receitaMax"]) / 2, 2)
            return {**base, **dados_g, **anual, "receitaGuia": rec, "regra": 1, "plFuturo": _n(preco / lpa_pf, 4),
                    "aviso": "usa previsão da empresa", "crescimento": _n(pt["crescimento"], 2),
                    "peg": _n(pt["peg"], 4), "pegMotivo": "" if pt["peg"] is not None else _motivo_curto(pt["motivo"])}
    else:
        motivos.append("Sem guidance GAAP")

    # ---- regra 2: crescimento realizado TTM x TTM de 12 meses atrás
    if ok_sec:
        antes, m = _ttm_ano_antes(lpa_sec)
        if antes is None:
            motivos.append(m)
        elif antes["lpa"] <= 0:
            motivos.append("TTM de 12 meses atrás com prejuízo")
        else:
            g = (base["lpaTtm"] / antes["lpa"] - 1) * 100
            r = {**base, "regra": 2, "crescimento": _n(g, 2), "lpaTtmAntes": _n(antes["lpa"], 4),
                 "fimTtmAntes": antes["fim"], "fonteTtmAntes": antes["fonte"], "urlTtmAntes": antes["url"]}
            if g <= 0:
                return {**r, "pegMotivo": "Lucro não cresceu"}
            if g > PEG_CRESC_MAX:
                return {**r, "pegMotivo": "Base muito baixa"}
            if pl_of is None or pl_of <= 0:
                return {**r, "pegMotivo": "Sem P/L oficial"}
            return {**r, "peg": _n(pl_of / g, 4)}
    else:
        motivos.append("Sem 8 trimestres GAAP da SEC")

    # ---- regra 3: só o P/L TTM, com o motivo curto
    m = list(dict.fromkeys(motivos))
    return {**base, "regra": 3, "motivo": " e ".join([m[0]] + [x if x[1:2].isupper() else x[:1].lower() + x[1:] for x in m[1:]])}


def _ano_antes_gravado(lpa_sec: dict) -> dict:
    """Mesmo trimestre do ano anterior ao último: `trimestre_ano_antes` ou, sem ele, o último de `trimestres_anteriores` (o mesmo
    dado, gravado pelo robô em outro campo: ORCL, UNH, 24/12/2026), só se terminar ~1 ano antes."""
    antes = lpa_sec.get("trimestre_ano_antes") or {}
    if antes.get("fim") or not lpa_sec.get("trimestres_anteriores"):
        return antes
    ant = lpa_sec["trimestres_anteriores"][-1]
    a, b = _data_br(ant.get("fim")), _data_br(lpa_sec["trimestres"][-1].get("fim"))
    return ant if a and b and 350 <= (b - a).days <= 380 and (ant.get("tipo") or "GAAP") == "GAAP" else {}


def lucro_limpo_sec(lpa_sec: dict) -> dict | None:
    """Lucro do último trimestre antes do imposto contra o de um ano antes (29/12/2026, pedido do usuário), no formato de
    `utils.trimestre_cvm.lucro_limpo`. Só com link da SEC, do MESMO trimestre do lucro por ação e ~1 ano entre os dois; senão None."""
    x = lpa_sec.get("lucro_limpo") or {}
    atual, antes = x.get("antes_imposto"), x.get("antes_imposto_antes")
    a, b = _data_br(x.get("fim_antes")), _data_br(x.get("fim"))
    if atual is None or antes is None or not (a and b and 350 <= (b - a).days <= 380) or x["fim"] != lpa_sec["trimestres"][-1].get("fim") \
            or not (x.get("url") or "").startswith("https://www.sec.gov/"):
        return None
    return {"pct": round((atual / antes - 1) * 100, 2) if antes > 0 else None, "atual": atual, "antes": antes, "fora": [], "soImposto": True}


def trimestre_oficial(lpa_sec: dict | None) -> dict:
    """Último trimestre contra o mesmo trimestre do ano anterior, só com dado oficial gravado pelo robô
    da SEC (`contabil_sec.json`: último dos 4 trimestres do TTM x `trimestre_ano_antes`; receita de
    `receita_trimestres`). Sem o dado, None - o quadrinho some (nunca cai no Yahoo)."""
    saida = {"lucroTrimestre": None, "receitaTrimestre": None, "trimestreFim": "", "trimestreAntes": "",
             "trimestreFonte": "", "trimestres5": []}
    if not lpa_sec or lpa_sec.get("status") != "ok" or not lpa_sec.get("trimestres"):
        return saida
    ult = lpa_sec["trimestres"][-1]
    antes = _ano_antes_gravado(lpa_sec)
    if antes.get("lpa") is not None and ult.get("lpa") is not None and antes["lpa"] > 0:
        saida.update(lucroTrimestre=_n((ult["lpa"] / antes["lpa"] - 1) * 100, 2),
                     trimestreFim=ult.get("fim", ""), trimestreAntes=antes.get("fim", ""))
    saida["saiuDePrejuizo"] = antes.get("lpa") is not None and ult.get("lpa") is not None and antes["lpa"] < 0 < ult["lpa"]
    # BA (29/12/2026): prejuízo hoje e um ano antes não tem percentual, e a 1ª etapa do Estudo ficava "Sem dado" em vez de reprovada
    if ult.get("lpa") is not None and ult["lpa"] < 0:
        saida["trimestrePrejuizo"] = True
    elif ult.get("lpa") == 0 and saida["lucroTrimestre"] is None:      # ESTC: 0,00 é arredondado, não diz se houve lucro ou prejuízo
        saida["trimestreMotivo"] = "lucro por ação de 0,00 no último trimestre: não dá para dizer se houve lucro"
    rec = lpa_sec.get("receita_trimestres") or []
    if len(rec) == 5 and rec[0].get("valor") and rec[-1].get("valor") is not None and rec[0]["valor"] > 0:
        saida.update(receitaTrimestre=_n((rec[-1]["valor"] / rec[0]["valor"] - 1) * 100, 2),
                     trimestreFim=rec[-1].get("fim", ""), trimestreAntes=rec[0].get("fim", ""))
    if saida["lucroTrimestre"] is not None or saida["receitaTrimestre"] is not None:
        saida["trimestreFonte"] = f"SEC 6-K ({lpa_sec['norma']})" if lpa_sec.get("norma") else "SEC 10-Q/10-K (GAAP)"
    saida["lucroLimpo"] = lucro_limpo_sec(lpa_sec)
    # card "Últimos trimestres" (pedido do usuário): o mesmo trimestre do ano anterior + os 4 do TTM,
    # com lucro por ação e receita de cada um - só números gravados pelo robô da SEC
    if all(t.get("lpa") is not None for t in lpa_sec["trimestres"]):
        rec_por_fim = {r.get("fim"): r.get("valor") for r in rec}
        linhas = ([{"fim": antes["fim"], "lpa": antes.get("lpa"), "anoAntes": True}] if antes.get("fim") else []) \
            + [{"fim": t["fim"], "lpa": t["lpa"], "anoAntes": False} for t in lpa_sec["trimestres"]]
        saida["trimestres5"] = [{**x, "lpa": _n(x["lpa"], 4), "receita": _n(rec_por_fim.get(x["fim"]), 2)}
                                for x in linhas]
    return saida


def trimestre_da_empresa(registro: dict) -> dict:
    """1ª etapa do Estudo para o papel da B3 de empresa estrangeira (TSMC34, ROXO34; 29/12/2026): o crescimento é da empresa, igual nos dois
    papéis. Só percentuais e o sinal do lucro de 12 meses: valor em dólar não vai para uma tela em reais (CLAUDE.md 2.1)."""
    return {**trimestre_oficial(registro), "trimestres5": [], "lucro12mEmpresa": registro.get("lpa_12m")}


def modo_lynch(d: dict, pl, regra: dict, lpa_fonte: str | None = None, guidance: dict | None = None,
               moeda: str | None = None) -> dict:
    """Passado (demonstrativos anuais), futuro (estimativas de analistas no Yahoo, só informativo) e
    PEG realizado (só dado oficial: P/L contábil ÷ crescimento do LPA anual da SEC/CVM)."""
    info = d["info"]
    # crescimento recente (não o histórico todo, que a SEC pode estender bem além de ~4 anos -
    # mudaria o sentido do indicador, de "crescimento recente" pra um CAGR de décadas)
    lpas, receitas = _pontos_anuais(d.get("lpa_anual"))[-4:], _pontos_anuais(d.get("receita_anual"))[-4:]
    lucro_pass, anos_lucro = (None, 0) if regra["status"] == "recorrente" else \
        crescimento_anual(lpas, excluir_negativos=regra["status"] == "excluido")
    rec_pass, anos_rec = crescimento_anual(receitas)
    # Futuro: só o que o Yahoo realmente fornece, cada linha com a sua base
    lucro_fut, _ = _estimativa(d.get("est_cresc"), ["LTG"], "stockTrend")      # longo prazo, ao ano
    rec_fut, _ = _estimativa(d.get("est_receita"), ["+1y"], "growth")          # próximo ano fiscal
    # LPA estimado do ano fiscal em curso: média do consenso, faixa e número de analistas
    lpa_este_ano = baixa = alta = analistas = None
    est = d.get("est_lucro")
    if est is not None and not getattr(est, "empty", True) and "avg" in est.columns and "0y" in est.index:
        linha = est.loc["0y"]
        analistas = _n(linha.get("numberOfAnalysts"), 0)
        # o consenso vem na moeda do balanço (XP em reais, BABA em yuan, EMBJ3 em dólar): outra moeda ou nenhum analista, fica fora
        do_consenso = linha.get("currency")
        outra = isinstance(do_consenso, str) and do_consenso and moeda and do_consenso != moeda
        if outra or analistas == 0:
            analistas = None
        else:
            lpa_este_ano = _n(linha.get("avg"), 4)
            baixa, alta = _n(linha.get("low"), 4), _n(linha.get("high"), 4)
    analistas_rec = None
    er = d.get("est_receita")
    if er is not None and not getattr(er, "empty", True) and "+1y" in er.index and "numberOfAnalysts" in er.columns:
        analistas_rec = _n(er.loc["+1y", "numberOfAnalysts"], 0)
    po = peg_oficial(d, pl, lpa_fonte, guidance)
    if regra["status"] == "recorrente":
        po = {**po, "peg": None}
    pr = {k: (_n(v, 4) if k in ("peg", "lpaIni", "lpaFim") else _n(v, 2) if k == "crescimento" else v)
          for k, v in po.items()}
    receita = rec_pass          # veredito só com o realizado (nunca estimativa de analista)
    fracao = lambda chave: None if info.get(chave) is None else _n(info[chave] * 100, 2)
    return {
        "passado": {"lucro": _n(lucro_pass, 2), "anosLucro": anos_lucro,
                    "receita": _n(rec_pass, 2), "anosReceita": anos_rec},
        "futuro": {"lucroLongo": _n(lucro_fut, 2), "receitaProx": _n(rec_fut, 2), "lpaEsteAno": lpa_este_ano,
                   "lpaBaixa": baixa, "lpaAlta": alta, "analistas": analistas, "analistasReceita": analistas_rec},
        "pegRealizado": pr,
        "lucroTrimestre": fracao("earningsGrowth"), "receitaTrimestre": fracao("revenueGrowth"),
        "veredito": _veredito_com_fonte(po, receita, regra["status"]),
    }


def _veredito_com_fonte(po: dict, receita, status) -> dict:
    """Veredito pelo PEG realizado; sem PEG, o título diz o motivo (dado oficial que falta)."""
    v = veredito(po.get("peg"), receita, status, ciclica=bool(po.get("ciclica")))
    if v["cor"] == "cinza":
        v = {**v, "titulo": "Sem PEG", "motivo": po.get("motivo") or ""}
    return v


def modo_simons(hist: pd.DataFrame, r: Resultado | None = None, faixa=None) -> dict:
    fech = _sem_fuso(hist)["Close"].dropna()
    q = queda_desde_topo(fech)
    janela = fech.tail(JANELA + 1)   # de -10 pregões até hoje
    topo_pos = q["topo_pos"] - (len(fech.tail(JANELA + 1)) - len(janela))
    hist_n = historico(fech)
    atual = hist_n.get(q["dias"]) if q["dias"] else None
    passo = {}
    if r is not None and faixa is not None:
        c = classificar(r.preco_atual, r.mm200, r.inclinacao_mm200, faixa.oportunidade_ate, faixa.cara_acima)
        t = timing(c["classe"], q["dias"], c["conservador"])
        passo = {"mm200": _n(r.mm200, 4), "distMM200": _n(c["distMM200"], 2), "mm200Caindo": c["mm200Caindo"], "mm200Incl": _n(r.inclinacao_mm200, 2),
                 "classe": c["classe"], "zona52": c["subzona"], "subzona": c["subzona"], "bemAbaixoAte": _n(c["bemAbaixoAte"], 4), "conservador": c["conservador"],
                 "parte": t["parte"], "entrada": t["acao"], "entradaDetalhe": t["detalhe"],
                 "oportunidadeAte": _n(c["oportunidadeAte"], 4), "caraAcima": _n(c["caroAcima"], 4),
                 "caraAcima52": _n(faixa.cara_acima, 4), "pelaMM200": c["pelaMM200"],
                 "min52": _n(faixa.minimo, 4), "max52": _n(faixa.maximo, 4)}
    return {**passo, "dias": q["dias"], "queda": _n(q["queda"], 2), "altas": q["altas"],
            **leitura(q["dias"], JANELA), "maximo": JANELA, "selo": SELO_SIMONS,
            "topo": _n(janela.iloc[topo_pos], 4) if q["dias"] else None,
            "topoData": f"{janela.index[topo_pos]:%d/%m/%Y}" if q["dias"] else None,
            "historico": [{"dias": n, "vezes": v["vezes"], "altas": v["altas"], "pct": _n(v["pct"], 1)} for n, v in hist_n.items()],
            "histAtual": None if not atual else {"vezes": atual["vezes"], "pct": _n(atual["pct"], 1)},
            "melhor": {k: (_n(v, 1) if isinstance(v, float) else v) for k, v in melhor_linha(hist_n).items()},
            "histDesde": f"{fech[fech.index > fech.index[-1] - pd.DateOffset(years=5)].index[0]:%d/%m/%Y}",
            "janelaDe": f"{janela.index[0]:%d/%m/%Y}", "janelaAte": f"{janela.index[-1]:%d/%m/%Y}",
            "pregoes": len(janela) - 1,
            "variacao10": _n((janela.iloc[-1] / janela.iloc[0] - 1) * 100, 2)}


def faixas_por_periodo(hist: pd.DataFrame, preco: float, *, compra_validada_52: bool,
                       quebrou: bool, motivo: str, simbolo: str, tendencia: str) -> dict:
    """Zonas e decisão calculadas com a mínima e a máxima de cada período do gráfico.

    "1a": últimas 52 semanas (padrão; é a faixa que o teste histórico valida); com menos de 1 ano de preços, "Desde DD/MM/AAAA".
    "5a": últimas 260 semanas. "max": todo o histórico.
    A mesma regra vale para todos: oportunidade = mínima + 30% da amplitude; fim da neutra = mínima + 70%.
    """
    h = _sem_fuso(hist).dropna(subset=["High", "Low", "Close"])
    fim = h.index[-1]
    periodos = {
        "1a": (h[h.index > fim - pd.DateOffset(years=1)], "Últimas 52 semanas", "52 semanas"),
        "5a": (h[h.index > fim - pd.DateOffset(years=5)], "Últimas 260 semanas (5 anos)", "5 anos"),
        "max": (h, f"Todo o histórico (desde {h.index[0]:%Y})", "todo o histórico"),
    }
    saida = {}
    for chave, (janela, rotulo, curto) in periodos.items():
        if janela.empty:
            continue
        anos = (fim - janela.index[0]).days / 365.25
        if chave != "max" and not tem_historico(h, 1):      # CBRS, AZUL3 (29/12/2026): menos de 1 ano de preços, diz desde quando
            curto = f"desde {h.index[0]:%d/%m/%Y}"
            rotulo = curto.capitalize()
        elif chave == "5a" and anos < 4.75:          # histórico menor que 5 anos: diz quanto cobre
            rotulo, curto = f"Últimos {anos:.1f} anos (histórico disponível)".replace(".", ","), f"{anos:.1f} anos".replace(".", ",")
        minimo, maximo = float(janela["Low"].min()), float(janela["High"].max())
        z = zonas(minimo, maximo)
        e = decidir_estado(percentil_na_faixa(preco, minimo, maximo), minimo, maximo,
                           compra_validada=compra_validada_52 if chave == "1a" else False,
                           quebrou=quebrou, motivo_quebra=motivo, simbolo=simbolo,
                           preco=preco, tendencia=tendencia)
        saida[chave] = {"min": _n(minimo, 4), "max": _n(maximo, 4),
                        "zOport": _n(z.oportunidade_ate, 4), "zCara": _n(z.cara_acima, 4),
                        "rotulo": rotulo, "curto": curto, "testada": chave == "1a",
                        "decisao": {"codigo": e.codigo, "rotulo": e.rotulo, "texto": e.texto, "zona": e.zona,
                                    "validado": e.validado, "alerta": e.alerta}}
    return saida


def _backtest(hist, anos, nome):
    try:
        b = backtest_percentil(hist, anos)
    except Exception:
        return None
    ref = b["referencia"]
    if not ref["casos"]:
        return None
    lado = lambda s: {"vezes": s["casos"], "retorno": _n(s["retorno_12m"], 2), "acerto": _n(s["acerto_12m"], 1)}
    return {
        "anos": _n(b["anos"], 2), "insuficiente": bool(b["insuficiente"]),
        "oportunidade": lado(b["compra"]), "cara": lado(b["venda"]),
        "referencia": {"retorno": _n(ref["retorno_12m"], 2), "subiu": _n(ref["acerto_12m"], 1)},
        "compraValidada": selo_backtest("compra", b["compra"]["acerto_12m"], b["compra"]["retorno_12m"],
                                        ref["retorno_12m"], b["compra"]["casos"], nome).validado,
        "vendaValidada": selo_backtest("venda", b["venda"]["acerto_12m"], b["venda"]["retorno_12m"],
                                       ref["retorno_12m"], b["venda"]["casos"], nome).validado,
    }
