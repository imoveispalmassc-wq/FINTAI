"""Lucro por ação de cada ano das empresas da B3, das demonstrações anuais (DFP) da CVM. Pedido do usuário em 23/12/2026:
o Yahoo não traz esse dado para nenhuma ação da B3, e o card "Histórico de lucro" ficava vazio.

O robô (`fixos-cvm.yml`, semanal) grava em `utils/lucro_anual_br.json` por PR; a tela só lê. Regras:
- valor = lucro BÁSICO por ação que a própria empresa informou (conta 3.99.01), na classe do ticker (3 = ON, 4 = PN);
  nunca lucro ÷ ações calculado aqui;
- cada DFP repete o ano anterior já na quantidade nova de ações: vale essa versão, a mais recente;
- desdobramento/bonificação: o fator só entra se a MESMA conta, em dois documentos seguidos, mostrar a mudança E ela
  bater com o evento do Yahoo (que só confirma). Dois documentos que se contradizem (BBDC4 2021: 2,50 x 1,69 com o
  mesmo lucro): aquele ano e os anteriores ficam de fora;
- bonificação que a empresa não levou para os anos antigos (BRAP4 2020, KLBN4 2023, FIQE3): as ações que o LPA supõe são
  comparadas com as da empresa (composição do capital, CVM); o fator só entra se bater com o evento (`_bonificacao`);
- operação descontinuada (2.4): nas empresas de `SO_CONTINUAS`, o ano fica só com o que continua, pela proporção do balanço
  individual (a parte da controladora), e o total vai em `lpa_total`; sem essa separação, fica o total e o ano em `descontinuadas`;
- lucro ÷ lucro por ação tem que dar um número de ações plausível (pega valor em milhares, caso ITUB4 2019);
- o último ano, ainda sem DFP seguinte, precisa bater com o ITR do ano (ENEV3 informou 1,00 em 2025; seria 0,60);
- só anos seguidos até o último exercício; menos de 3 anos, unit, BDR ou desdobramento novo sem prova: não grava.
"""
from __future__ import annotations

import collections
import datetime as dt
import io
import json
import re
import zipfile
from math import prod
from pathlib import Path

from utils import fixos_cvm as fx

ARQ = Path(__file__).parent / "lucro_anual_br.json"
ANOS = 10
MIN_ANOS = 3
CLASSE = {"3": "ON", "4": "PN", "5": "PNA", "6": "PNB"}
# 29/12/2026, pedido do usuário. MOTV3 e EQTL3 ficam fora: só 2024 e 2025 vêm separados, e a série misturaria as duas bases.
SO_CONTINUAS = {"CPLE3", "CXSE3", "TOTS3", "UGPA3"}
FONTE = "CVM, demonstrações anuais (DFP), lucro básico por ação"


# ------------------------------------------------------------ leitura das tabelas
def _doc() -> dict:
    return {"versao": 0, "link": "", "ult": {}, "pen": {}, "acoes": {}}


def ler_tabelas(cnpjs: set[str], hoje: dt.date, *, baixar=fx._baixar) -> tuple[dict, dict]:
    """(DFPs, ITRs): cnpj -> data do balanço -> {versao, link, ult, pen}. `ult`/`pen` = exercício do documento / anterior:
    {"lpa": {"ON": 1.23}, "lucro": {"con": x, "ind": y}, "ini", "fim", "desc": operações descontinuadas}."""
    docs = {"dfp": collections.defaultdict(lambda: collections.defaultdict(_doc)),
            "itr": collections.defaultdict(lambda: collections.defaultdict(_doc))}
    pedidos = [("dfp", a) for a in range(hoje.year - ANOS, hoje.year)] + [("itr", hoje.year - 1), ("itr", hoje.year)]
    for tipo, ano in pedidos:
        bruto = baixar(f"{fx.BASE}/{tipo.upper()}/DADOS/{tipo}_cia_aberta_{ano}.zip")
        if not bruto:
            continue
        with zipfile.ZipFile(io.BytesIO(bruto)) as z:
            meu = lambda r: fx._so_digitos(r.get("CNPJ_CIA")) in cnpjs          # noqa: E731
            for r in filter(meu, fx._csv(z, f"{tipo}_cia_aberta_{ano}.csv")):
                d = docs[tipo][fx._so_digitos(r["CNPJ_CIA"])][r["DT_REFER"]]
                if int(r["VERSAO"]) >= d["versao"]:
                    d.update(versao=int(r["VERSAO"]), link=r.get("LINK_DOC", "").replace("http://", "https://"))
            for r in filter(meu, fx._csv(z, f"_composicao_capital_{ano}.csv")):          # a CVM tem esta tabela da DFP de 2020 em diante
                d = docs[tipo][fx._so_digitos(r["CNPJ_CIA"])][r["DT_REFER"]]
                if int(r["VERSAO"]) == d["versao"]:
                    d["acoes"] = {c: float(r[f"QT_ACAO_{n}_CAP_INTEGR"] or 0) - float(r[f"QT_ACAO_{n}_TESOURO"] or 0)
                                  for c, n in (("ON", "ORDIN"), ("PN", "PREF"))}
            for base in ("con", "ind"):
                for r in filter(meu, fx._csv(z, f"_DRE_{base}_{ano}.csv")):
                    d = docs[tipo][fx._so_digitos(r["CNPJ_CIA"])][r["DT_REFER"]]
                    if int(r["VERSAO"]) == d["versao"]:
                        _linha(d["pen" if "PEN" in r["ORDEM_EXERC"].upper() else "ult"], base, r)
    return docs["dfp"], docs["itr"]


def _linha(p: dict, base: str, r: dict) -> None:
    ini, fim = r["DT_INI_EXERC"], r["DT_FIM_EXERC"]
    if p.get("ini") and ini > p["ini"]:
        return                                      # ITR traz o trimestre e o acumulado: vale o acumulado
    if p.get("ini") != ini:
        p.clear()
        p.update(ini=ini, fim=fim, lpa={}, lucro={}, desc=0.0, desc_base={})
    conta, nome, valor = r["CD_CONTA"], r["DS_CONTA"].strip(), float(r["VL_CONTA"])
    if not valor:
        return
    if re.fullmatch(r"3\.99\.01\.\d+", conta):
        classe = re.sub(r"[^A-Z]", "", nome.upper())
        if (base, classe) not in p["lpa"]:
            p["lpa"][(base, classe)] = valor                                    # LPA não tem escala
    elif conta == "3.99":
        p["lpa"][(base, "")] = valor
    elif conta.count(".") == 2 and re.match(r"atribu\S+ a\S* s[óo]cios d\S+ (empresa )?controladora", nome.lower()):
        p["lucro"][base] = fx._valor(r)
    elif base == "ind" and conta.count(".") == 1 and re.fullmatch(r"lucro/preju[ií]zo do per[ií]odo", nome.lower()):
        p["lucro"][base] = fx._valor(r)
    elif conta.count(".") == 1 and "operações descontinuadas" in nome.lower():
        p["desc"] = p["desc"] or fx._valor(r)
        p["desc_base"].setdefault(base, fx._valor(r))


# ------------------------------------------------------------ montagem (pura)
def _lpa(p: dict, ticker: str) -> float | None:
    """Lucro por ação da classe do ticker; consolidado antes do individual."""
    quer = CLASSE[ticker[4]]
    for base in ("con", "ind"):
        v = {c: x for (b, c), x in p.get("lpa", {}).items() if b == base}
        achado = v.get(quer) or (next((x for c, x in v.items() if c.startswith("PN")), None) if quer == "PN" else
                                 v.get("PN") if quer in ("PNA", "PNB") else None)
        if not achado and quer == "ON" and set(v) == {""}:
            achado = v[""]                          # BBAS3 2025: uma classe só, valor na linha "Lucro por Ação"
        if achado:
            return achado
    return None


def _lucro(p: dict) -> float | None:
    return p.get("lucro", {}).get("con") or p.get("lucro", {}).get("ind")


def _escala(valor: float | None, lucro: float | None, acoes: float) -> float | None:
    """O valor informado, ou ÷ 1.000 quando só assim lucro ÷ LPA dá um número de ações plausível. None = não dá."""
    if valor is None or not lucro:
        return valor
    for v in (valor, valor / 1000):
        if 0.2 <= lucro / v / acoes <= 5:
            return v
    return None


def _fator(velho: float, novo: float, l_velho: float | None, l_novo: float | None, eventos: list[float],
           extra: float = 0.0) -> float | None:
    """Quantas vezes o número de ações cresceu entre dois documentos, pela mesma conta. 1.0 = nada mudou; None = mudou
    e nenhum desdobramento conhecido explica."""
    if velho * novo <= 0:
        return None
    lucro = l_novo / l_velho if l_velho and l_novo and l_velho * l_novo > 0 else 1.0
    medido = velho / novo * lucro
    folga = extra + (0.01 if eventos else 0.025) + 0.006 / min(abs(velho), abs(novo))                           # 2 casas; sem evento, revisão pequena da média de ações
    opcoes = {1.0} | {prod(eventos[i:j]) for i in range(len(eventos)) for j in range(i + 1, len(eventos) + 1)}
    perto = sorted(opcoes, key=lambda f: abs(medido / f - 1))
    return perto[0] if abs(medido / perto[0] - 1) <= folga else None


def montar(ticker: str, dfp: dict, itr: dict, hoje: dt.date, *, yahoo: dict) -> dict:
    """Entrada de lucro_anual_br.json. `yahoo` = {"acoes", "desdobramentos": {data: fator}}, só conferência."""
    if ticker[4:] not in CLASSE:
        raise fx.Fora("unit, BDR ou fundo: 1 papel não é 1 ação")
    if not yahoo.get("acoes") or "desdobramentos" not in yahoo:
        raise fx.Fora("não deu para conferir ações e desdobramentos")
    splits = sorted(yahoo["desdobramentos"].items())
    docs = {int(ref[:4]): d for ref, d in dfp.items() if d["ult"].get("fim") == ref and d["ult"]["ini"][5:] == "01-01" and ref[5:] == "12-31"}
    if not docs:
        raise fx.Fora("sem demonstração anual com ano civil completo")
    ultimo = max(docs)
    if ultimo < hoje.year - (1 if hoje.month > 4 else 2):
        raise fx.Fora(f"última demonstração anual é de {ultimo}")

    def acoes_em(ano: int) -> float:                 # ações de hoje desfazendo os desdobramentos posteriores ao ano
        return yahoo["acoes"] / prod(f for d, f in splits if d > f"{ano}-12-31")

    def ler(ano: int, qual: str) -> tuple[float | None, float | None]:
        p = docs[ano][qual] if ano in docs else {}
        return _escala(_lpa(p, ticker), _lucro(p), acoes_em(ano)), _lucro(p)

    acum = _fator_depois(ticker, docs[ultimo]["ult"], itr, splits, ultimo, yahoo["acoes"])
    valor, _ = ler(ultimo, "ult")
    if valor is None:
        raise fx.Fora(f"lucro por ação de {ultimo} em branco ou incoerente no documento da CVM")
    _confirmar_ultimo(ticker, valor, _lucro(docs[ultimo]["ult"]), itr, ultimo, acum, splits, yahoo["acoes"])
    anos = [{"ano": ultimo, "lpa": valor / acum, "documento": ultimo, "fator": acum}]
    parou = ""
    for ano in range(ultimo - 1, min(docs) - 1, -1):
        novo, l_novo = ler(ano + 1, "pen")           # o ano, como repetido no documento do ano seguinte
        if novo is None:
            parou = f"{ano}: em branco ou incoerente no documento de {ano + 1}"
            break
        velho, l_velho = ler(ano, "ult")
        if velho is None:
            parou = f"{ano}: documento do próprio ano sem lucro por ação para conferir"
            break
        f = _fator(velho, novo, l_velho, l_novo, [x for d, x in splits if f"{ano}-12-31" < d <= f"{ano + 2}-04-30"])
        if f is None:
            parou = f"{ano}: {velho:g} no documento do ano e {novo:g} no seguinte, sem desdobramento que explique"
            break
        anos.append({"ano": ano, "lpa": novo / acum, "documento": ano + 1, "fator": acum})
        acum *= f
    falta = _bonificacao(_razoes(ticker, anos, docs, splits), [a["ano"] for a in anos], splits)
    for a in anos:
        a.update(lpa=a["lpa"] / falta[a["ano"]], fator=a["fator"] * falta[a["ano"]], falta=falta[a["ano"]])
        doc = docs[a["documento"]]["ult" if a["documento"] == a["ano"] else "pen"]
        parte = _parte_que_continua(doc) if ticker in SO_CONTINUAS else 1.0
        if parte != 1:
            a.update(lpa_total=a["lpa"], lpa=a["lpa"] * parte)
    anos = sorted(anos, key=lambda a: a["ano"])[-ANOS:]
    if len(anos) < MIN_ANOS:
        raise fx.Fora(f"só {len(anos)} ano(s) confirmado(s) ({parou})")
    if any(not docs[a["documento"]]["link"] for a in anos):
        raise fx.Fora("falta o link de algum documento")
    return {
        "fonte": FONTE, "classe": CLASSE[ticker[4]],
        "anos": [{"ano": a["ano"], "fim": f"31/12/{a['ano']}", "lpa": round(a["lpa"], 6), "ajuste_acoes": round(a["fator"], 6),
                  "documento": f"DFP {a['documento']}", "url": docs[a["documento"]]["link"],
                  **({"bonificacao": round(a["falta"], 6)} if a["falta"] != 1 else {}),
                  **({"lpa_total": round(a["lpa_total"], 6)} if "lpa_total" in a else {})} for a in anos],
        "descontinuadas": [a["ano"] for a in anos if docs.get(a["ano"], {}).get("ult", {}).get("desc")],
        "parou_em": parou, "url": docs[ultimo]["link"], "base_acoes_em": hoje.isoformat(),
        "last_updated": hoje.isoformat(), "updated_by": "utils/lucro_anual_cvm.py",
    }


def _na_classe(p: dict, acoes: dict, ticker: str) -> float:
    """Ações da empresa, contadas na classe do ticker: se a PN ganha 10% a mais, cada PN vale 1,1 ON."""
    v = {c: x for (b, c), x in p.get("lpa", {}).items() if b == ("con" if p.get("lucro", {}).get("con") else "ind")}
    on, pn, meu = v.get("ON"), next((x for c, x in v.items() if c.startswith("PN")), None), _lpa(p, ticker)
    if not (on and pn and meu and acoes.get("PN")):
        return sum(acoes.values())
    return (acoes["ON"] * on + acoes["PN"] * pn) / meu


def _parte_que_continua(p: dict) -> float:
    """Parte do lucro da controladora que vem das operações que continuam (CPLE3 2021: 0,76). 1.0 = nada a tirar ou sem prova:
    precisa da linha nas duas demonstrações, e o lucro do individual tem que ser o atribuído no consolidado."""
    d, lucro = p.get("desc_base") or {}, p.get("lucro", {})
    if not d.get("con") or not d.get("ind") or not lucro.get("con") or not lucro.get("ind") or d["con"] * d["ind"] < 0:
        return 1.0
    return 1 - d["ind"] / lucro["ind"] if abs(lucro["ind"] / lucro["con"] - 1) <= 0.005 else 1.0


def _razoes(ticker: str, anos: list[dict], docs: dict, splits: list) -> dict[int, float]:
    """Ano -> ações que o lucro por ação gravado supõe (lucro ÷ LPA) ÷ ações da empresa no ano, trazidas para hoje pelos eventos.
    1,00 = o número já está na quantidade atual; 0,91 com uma bonificação de 10% = falta descontá-la."""
    out, seguinte = {}, None
    for a in sorted(anos, key=lambda a: -a["ano"]):
        y, d = a["ano"], docs.get(a["ano"], {})
        lucro, fim = _lucro(d.get("ult", {})), _na_classe(d.get("ult", {}), d.get("acoes") or {}, ticker)
        if not fim and seguinte:                        # antes de 2020 a CVM não tem a quantidade: a do ano seguinte, sem os eventos dele
            fim = seguinte / prod(f for x, f in splits if x[:4] == str(y + 1))
        seguinte = fim
        if not lucro or not fim or not a["lpa"]:
            continue
        no_ano, depois = prod(f for x, f in splits if x[:4] == str(y)), prod(f for x, f in splits if x > f"{y}-12-31")
        antes = docs.get(y - 1, {})
        inicio = _na_classe(antes.get("ult", {}), antes.get("acoes") or {}, ticker) * no_ano
        r = lucro / a["lpa"] / ((inicio + fim) / 2 if inicio and 0.5 < inicio / fim < 2 else fim) / depois
        while r > 30:
            r /= 1000                                   # quantidade de ações informada em milhares
        out[y] = r
    return out


def _bonificacao(razoes: dict[int, float], anos: list[int], splits: list) -> dict[int, float]:
    """Ano -> fator de bonificação/desdobramento que falta descontar (1.0 = nada). Só entra fator de evento conhecido que
    explique a razão em até 1%. Ano sem medida limpa (emissão no meio do ano) segue o vizinho do mesmo documento-base:
    a base só pode mudar em ano que teve evento."""
    ev = [f for d, f in splits if d >= str(min(anos))]
    com_evento = {int(d[:4]) for d, _ in splits}
    opcoes = {1.0} | {round(prod(ev[i:j]), 8) for i in range(len(ev)) for j in range(i + 1, len(ev) + 1)}
    medido = {}
    for y, r in razoes.items():
        f = min(opcoes, key=lambda f: abs(r * f - 1))
        if abs(r * f - 1) <= 0.01:
            medido[y] = f
    out = {}
    for y in sorted(anos, reverse=True):
        if y in medido:
            out[y] = medido[y]
        elif y + 1 not in com_evento or y in com_evento:
            out[y] = out.get(y + 1, 1.0)
        else:                                           # evento no ano seguinte: vale a base do ano anterior
            out[y] = medido.get(y - 1, out.get(y + 1, 1.0))
    return out


def _confirmar_ultimo(ticker: str, valor: float, lucro: float | None, itr: dict, ultimo: int, acum: float, splits: list, acoes: float) -> None:
    """O último ano ainda não foi repetido em outra DFP. Prova: o ITR seguinte, que repete parte do mesmo ano."""
    ref = max((d for d in itr if d[:4] == str(ultimo + 1)), default="")
    novo = itr[ref]["pen"] if ref else {}
    v2, l2 = _lpa(novo, ticker), _lucro(novo)
    if lucro and v2 and l2:
        n1, n2 = lucro / valor * acum, l2 / v2       # ações médias do ano inteiro x de parte dele
        if not 0.9 <= n1 / n2 <= 1.1:
            raise fx.Fora(f"lucro por ação de {ultimo} ({valor:g}) não bate com o ITR de {ref}")
        # o ITR seguinte refez a quantidade de ações sem desdobramento conhecido (CYRE3: bonificação em PN): os anos
        # antigos da DFP podem estar na quantidade velha
        velho = itr.get(f"{ultimo}{ref[4:]}", {}).get("ult", {})
        v1, l1 = _lpa(velho, ticker), _lucro(velho)
        eventos = [f for d, f in splits if d > f"{ultimo}{ref[4:]}"]
        if v1 and l1 and _fator(v1, v2, l1, l2, eventos, extra=0.04) is None:
            raise fx.Fora(f"o ITR de {ref} mudou a quantidade de ações de {ultimo} sem desdobramento que explique")
    elif not lucro or not 0.85 <= lucro / valor * acum / acoes <= 1.15:
        raise fx.Fora(f"lucro por ação de {ultimo} ({valor:g}) sem segunda prova")


def _fator_depois(ticker: str, ult: dict, itr: dict, splits: list, ultimo: int, acoes: float) -> float:
    """Desdobramento depois do último exercício: o ITR do ano repete o mesmo período do ano passado já na quantidade
    nova de ações, e o DFP pode ou não ter saído depois do evento. Compara o número de ações implícito nos dois."""
    eventos = [(d, f) for d, f in splits if d > f"{ultimo}-12-31"]
    if not eventos:
        return 1.0
    ref = max(itr, default=None)
    if ref is None or eventos[-1][0] > ref:
        raise fx.Fora(f"desdobramento/bonificação em {eventos[-1][0]}, sem balanço posterior que confirme")
    pen = itr[ref]["pen"]
    v1, l1, v2, l2 = _lpa(ult, ticker), _lucro(ult), _lpa(pen, ticker), _lucro(pen)
    if not (v1 and l1 and v2 and l2):
        raise fx.Fora(f"desdobramento/bonificação em {eventos[-1][0]}: balanços sem o dado para confirmar")
    medido = (l2 / v2) / (l1 / v1)
    opcoes = sorted({prod(f for _, f in eventos[i:]) for i in range(len(eventos) + 1)}, key=lambda f: abs(medido / f - 1))
    if abs(medido / opcoes[0] - 1) > 0.02 or abs(medido / opcoes[1] - 1) < 0.02:
        raise fx.Fora(f"desdobramento/bonificação em {eventos[-1][0]}: não dá para saber se o balanço já inclui")
    return opcoes[0]


# ------------------------------------------------------------ tela
def ler(arquivo: Path = ARQ) -> dict:
    try:
        return json.loads(arquivo.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def anos_para_tela(ticker: str, desdobramentos: list[str], tabela: dict | None = None) -> tuple[dict[str, float], str]:
    """({data: LPA}, fonte). Desdobramento posterior à gravação: vazio, até o robô regravar na nova quantidade de ações."""
    reg = (ler() if tabela is None else tabela).get(ticker.upper().removesuffix(".SA"))
    if not reg or any(d > reg["base_acoes_em"] for d in desdobramentos):
        return {}, ""
    extra = ", já com a bonificação de ações" if any(a.get("bonificacao") for a in reg["anos"]) else ""
    extra += ", só do que continua na empresa" if any("lpa_total" in a for a in reg["anos"]) else ""
    return {f"{a['ano']}-12-31": a["lpa"] for a in reg["anos"]}, reg["fonte"] + extra


# ------------------------------------------------------------ robô
def _yahoo(ticker: str) -> dict:
    """Só conferência. Falhou = {} (não grava)."""
    import yfinance as yf
    try:
        t = yf.Ticker(ticker + ".SA")
        s = t.history(period="max", auto_adjust=False)["Stock Splits"]
        info = t.info or {}
        return {"acoes": info.get("impliedSharesOutstanding") or info.get("sharesOutstanding"),
                "desdobramentos": {f"{d:%Y-%m-%d}": float(f) for d, f in s[s > 0].items()}} if len(s) else {}
    except Exception:  # noqa: BLE001
        return {}


def atualizar(tickers: list[str], hoje: dt.date, tabela: dict, *, baixar=fx._baixar, yahoo=_yahoo) -> tuple[dict, dict]:
    """(tabela nova, relatório). Quem falha fica com o que já estava salvo."""
    from concurrent.futures import ThreadPoolExecutor
    fora = {t: "unit, BDR ou fundo: 1 papel não é 1 ação" for t in tickers if t[4:] not in CLASSE}
    cnpjs = fx.cnpj_por_ticker(hoje, baixar=baixar)
    fila = []
    for t in (t for t in tickers if t not in fora):
        if cnpjs.get(t):
            fila.append(t)
        else:
            fora[t] = "código não encontrado no cadastro da CVM (FCA)"
    dfp, itr = ler_tabelas({cnpjs[t] for t in fila}, hoje, baixar=baixar) if fila else ({}, {})
    with ThreadPoolExecutor(6) as ex:
        conf = dict(zip(fila, ex.map(yahoo, fila)))
    nova, gravados = dict(tabela), []
    datas = {"last_updated", "base_acoes_em"}
    for t in fila:
        try:
            reg = montar(t, dfp.get(cnpjs[t], {}), itr.get(cnpjs[t], {}), hoje, yahoo=conf[t])
        except fx.Fora as e:
            fora[t] = str(e)
            continue
        velho = tabela.get(t)
        if velho and {k: v for k, v in velho.items() if k not in datas} == {k: v for k, v in reg.items() if k not in datas}:
            # igual: só regrava se houve desdobramento desde a gravação (senão a tela esconderia para sempre)
            if not any(d > velho["base_acoes_em"] for d in conf[t]["desdobramentos"]):
                continue
        nova[t] = reg
        gravados.append(t)
    return nova, {"gravados": gravados, "fora": fora}


def gravar(tabela: dict, arquivo: Path = ARQ) -> None:
    arquivo.write_text(json.dumps(tabela, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def relatorio(rel: dict, tabela: dict) -> str:
    n = lambda v: f"{v:.2f}".replace(".", ",")                                   # noqa: E731
    linhas = ["", f"## Lucro por ação de cada ano (DFP da CVM): {len(rel['gravados'])} novos ou atualizados", ""]
    if rel["gravados"]:
        linhas += ["| Ticker | Lucro por ação (R$), na quantidade atual de ações | Anos antigos de fora | Documento |", "|---|---|---|---|"]
    for t in rel["gravados"]:
        r = tabela[t]
        anos = " · ".join(f"{a['ano']}: {n(a['lpa'])}" for a in r["anos"])
        linhas.append(f"| {t} | {anos} | {r['parou_em'] or '-'} | [CVM]({r['url']}) |")
    if rel["fora"]:
        linhas += ["", "**Sem lucro anual (nada inventado):**", ""] + [f"- {t}: {m}" for t, m in sorted(rel["fora"].items())]
    return "\n".join(linhas) + "\n"
