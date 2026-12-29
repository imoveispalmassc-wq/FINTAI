"""Robô dos dados fixos da B3 pelas tabelas prontas da CVM (ITR/DFP, dados abertos). Pedido do usuário em 23/12/2026.

Antes, a busca lia os PDFs da empresa na hora em que a tela abria: cerca de 2 minutos, quase sempre sem achar as
ações. As tabelas trazem lucro, patrimônio e ações de todas as empresas em segundos. O robô grava em
`utils/dados_fixos.json` por PR; a tela só lê.

Regras (na dúvida não grava, e o motivo vai para o relatório):
- lucro = sócios da controladora (empresa sem balanço consolidado: lucro do período); 4º tri = ano − 9 meses;
- várias empresas deixam a linha da controladora ZERADA em alguns formulários (CXSE3, SBSP3, AXIA3): zero ali é "não
  preenchido", nunca lucro zero. Vale o lucro do balanço individual do mesmo documento (é o da controladora). Os
  trimestres têm que somar o acumulado do ano informado pela empresa;
- patrimônio = total − participação de não controladores, conferido com o do balanço individual;
- ações = total emitido. A CVM recebe esse número ora em unidades, ora em milhares: a escala é conferida pelo lucro
  por ação do próprio ITR; empresa que não preenche o LPA, pela ordem de grandeza do Yahoo (só confere, não grava);
- linha da controladora que falta em parte dos balanços (TIMS3) também vale o individual, se os dois são iguais nos demais períodos;
- unit: a composição (1 ON + 4 PN...) vem do cadastro FCA. Ações e lucro ficam por UNIT, a mesma base da cotação; se a PN recebe mais
  que a ON (SAPR11, 10%), o lucro por unit usa a proporção que a própria empresa informa no lucro por ação. Vale também para a PN
  ou ON avulsa (BRAP4, USIM5);
- operação descontinuada (2.4): fora só se algum dos 4 trimestres tiver valor (CPLE3: encerrada no 3T25, os 4 seguintes são zero) ou, nas empresas
  de `CONTINUAS`, com o lucro só das operações que CONTINUAM (parte da controladora, pelo balanço individual; o que saiu fica como nota);
- fora: banco (convenção própria, CLAUDE.md 5.4), BDR (1 papel ≠ 1 ação),
  desdobramento depois do balanço e ticker já preenchido por outra via. Só regrava o que ele mesmo gravou (`origem`);
- ticker de `contabil_br.json`: lucro tem que bater (0,5%) e o número de ações é o de lá (3.9).
- dividendo por ação não existe nessas tabelas: fica vazio com o motivo, nunca estimado.
"""
from __future__ import annotations

import argparse
import collections
import csv
import datetime as dt
import io
import json
import re
import sys
import zipfile
from pathlib import Path

from utils import dados_fixos as df
from utils.ttm_auto import trimestres_de_fatos, ultimos_4_consecutivos

BASE = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"
RAIZ = Path(__file__).parent
ORIGEM = "cvm_tabelas"
IDADE_MAX = 230                 # dias entre o fim do último trimestre e hoje; mais velho = empresa parada
# ticker -> (CNPJ, começo do nome no ITR). No FCA de 2026 estas empresas não trazem o código de negociação: a CSN pôs "4030", o BTG
# "000000", a Marfrig (hoje MBRF3) "ADR", a Klabin só a unit, e a Aura (BDR) e a Raízen (RAIZ55) não listam o ticker.
EMPRESAS_SEM_CODIGO = {
    "AURA33": ("07857093000114", "AURA MINERALS"), "BPAC3": ("30306294000145", "BCO BTG PACTUAL"),
    "BPAC11": ("30306294000145", "BCO BTG PACTUAL"), "CSNA3": ("33042730000104", "CIA SIDERURGICA NACIONAL"),
    "KLBN3": ("89637490000145", "KLABIN"), "KLBN4": ("89637490000145", "KLABIN"),
    "JBSS32": ("49115815000105", "JBS N.V."), "MBRF3": ("03853896000140", "MARFRIG"), "RAIZ55": ("33453598000123", "RAÍZEN S.A."),
}
# Empresa com operação descontinuada em que a separação foi conferida nas notas do balanço (24/12/2026): ticker -> (ano do balanço anual
# conferido, o que saiu da conta). O 4º tri é ano − 9 meses, então só vale se o anual e o ITR seguinte separam os MESMOS negócios. RADL3
# (4Bio) e ENEV3 (Itaqui) só separaram em 2026, depois do anual de 2025: ficam fora até o 4T25 sair da janela.
CONTINUAS = {
    "MOTV3": (2025, "plataforma de aeroportos, vendida"), "EQTL3": (2025, "transmissão, vendida"),
    "UGPA3": (2025, "navegação de cabotagem (Hidrovias do Brasil), vendida"), "TOTS3": (2025, "Dimensa e RJ Participações"),
    "AMER3": (2025, "Hortifruti Natural da Terra e Uni.Co"),
}
MOTIVO_DIV = "dividendo por ação não consta das tabelas ITR/DFP da CVM"


class Fora(Exception):
    """Ticker que não deve ser gravado, com o motivo."""


# ------------------------------------------------------------ leitura das tabelas
def _baixar(url: str) -> bytes | None:
    import requests
    for tentativa in range(3):
        try:
            r = requests.get(url, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            return r.content
        except requests.RequestException:
            if tentativa == 2:
                raise
    return None


def _csv(z: zipfile.ZipFile, sufixo: str):
    nome = next((n for n in z.namelist() if n.lower().endswith(sufixo.lower())), None)
    if nome is None:
        return
    with z.open(nome) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")


def _so_digitos(s: str) -> str:
    return re.sub(r"\D", "", s or "")


def cnpj_por_ticker(hoje: dt.date, *, baixar=_baixar) -> dict[str, str]:
    """Código de negociação -> CNPJ, pelo cadastro FCA (ano atual e, para quem faltar, o anterior)."""
    saida: dict[str, str] = {}
    for ano in (hoje.year, hoje.year - 1):
        bruto = baixar(f"{BASE}/FCA/DADOS/fca_cia_aberta_{ano}.zip")
        if not bruto:
            continue
        with zipfile.ZipFile(io.BytesIO(bruto)) as z:
            for r in _csv(z, f"valor_mobiliario_{ano}.csv"):
                cod = (r.get("Codigo_Negociacao") or "").strip().upper()
                if cod:
                    saida.setdefault(cod, _so_digitos(r.get("CNPJ_Companhia") or r.get("CNPJ_CIA")))
    return {**saida, **{t: cnpj for t, (cnpj, _) in EMPRESAS_SEM_CODIGO.items()}}


def composicao_da_unit(texto: str) -> tuple[int, int] | None:
    """(ON, PN) de uma unit, do texto do FCA: "1 ação ordinária e 4 ações preferenciais", "1 ON E 2 PN", "1 KLBN3 + 4 KLBN4"."""
    on = pn = 0
    for n, tipo in re.findall(r"(\d+)\s+(?:a[çc](?:[ãa]o|[õo]es)\s+)?(ordin[áa]ri\w+|preferencia\w+|ON\b|PN[A-Z]?\b|[A-Z]{4}\d\b)", texto or "", re.I):
        if tipo.lower().startswith("ord") or tipo.upper() == "ON" or tipo.endswith("3"):
            on += int(n)
        else:
            pn += int(n)
    return (on, pn) if on + pn >= 2 else None


def units(hoje: dt.date, *, baixar=_baixar) -> dict[str, tuple[int, int]]:
    """Código da unit -> (ON, PN), pelo cadastro FCA mais recente. Composição que não dá para ler fica de fora."""
    saida: dict[str, tuple[int, int]] = {}
    for ano in (hoje.year, hoje.year - 1):
        bruto = baixar(f"{BASE}/FCA/DADOS/fca_cia_aberta_{ano}.zip")
        if not bruto:
            continue
        with zipfile.ZipFile(io.BytesIO(bruto)) as z:
            for r in _csv(z, f"valor_mobiliario_{ano}.csv"):
                cod, comp = (r.get("Codigo_Negociacao") or "").strip().upper(), composicao_da_unit(r.get("Composicao_BDR_Unit") or "")
                if cod.endswith("11") and comp:
                    saida.setdefault(cod, comp)
    return saida


def _valor(r: dict) -> float:
    return float(r["VL_CONTA"]) * (1000 if (r.get("ESCALA_MOEDA") or "").upper().startswith("MIL") else 1)


def _nova() -> dict:
    return {"dre": {"con": {}, "ind": {}}, "desc_antes": {"con": {}, "ind": {}}, "pl": {"con": {}, "ind": {}}, "lpa": {}, "lpa_classe": {}, "acoes": {}, "classes": {}, "links": {}, "banco": False}


def ler_tabelas(cnpjs: set[str], hoje: dt.date, *, baixar=_baixar) -> dict[str, dict]:
    """CNPJ -> fatos crus. Reapresentação: vale a maior VERSAO de cada período."""
    emp: dict[str, dict] = collections.defaultdict(_nova)
    anos = [hoje.year, hoje.year - 1] + ([hoje.year - 2] if hoje.month <= 5 else [])

    def guarda(tab: dict, chave, versao: int, valor):
        if chave not in tab or versao >= tab[chave][0]:
            tab[chave] = (versao, valor)

    for tipo in ("itr", "dfp"):
        for ano in anos:
            bruto = baixar(f"{BASE}/{tipo.upper()}/DADOS/{tipo}_cia_aberta_{ano}.zip")
            if not bruto:
                continue
            with zipfile.ZipFile(io.BytesIO(bruto)) as z:
                meu = lambda r: _so_digitos(r.get("CNPJ_CIA")) in cnpjs      # noqa: E731
                for r in filter(meu, _csv(z, f"{tipo}_cia_aberta_{ano}.csv")):
                    guarda(emp[_so_digitos(r["CNPJ_CIA"])]["links"], r["DT_REFER"], int(r["VERSAO"]),
                           (r.get("LINK_DOC", "").replace("http://", "https://"), r.get("DT_RECEB", "")))
                for r in filter(meu, _csv(z, f"_composicao_capital_{ano}.csv")):
                    guarda(emp[_so_digitos(r["CNPJ_CIA"])]["acoes"], r["DT_REFER"], int(r["VERSAO"]),
                           float(r["QT_ACAO_TOTAL_CAP_INTEGR"] or 0))
                    guarda(emp[_so_digitos(r["CNPJ_CIA"])]["classes"], r["DT_REFER"], int(r["VERSAO"]),
                           (float(r.get("QT_ACAO_ORDIN_CAP_INTEGR") or 0), float(r.get("QT_ACAO_PREF_CAP_INTEGR") or 0)))
                for base in ("con", "ind"):
                    for r in filter(meu, _csv(z, f"_DRE_{base}_{ano}.csv")):
                        e, conta, desc = emp[_so_digitos(r["CNPJ_CIA"])], r["CD_CONTA"], r["DS_CONTA"].lower()
                        per, v = (r["DT_INI_EXERC"], r["DT_FIM_EXERC"]), int(r["VERSAO"])
                        if not r["ORDEM_EXERC"].upper().endswith("LTIMO") or "PEN" in r["ORDEM_EXERC"].upper():
                            if "operações descontinuadas" in desc and conta.count(".") == 1:       # ano anterior, já reapresentado
                                guarda(e["desc_antes"][base], per, v, _valor(r))
                            continue
                        if conta == "3.01" and "intermedia" in desc:
                            e["banco"] = True
                        if "operações descontinuadas" in desc and conta.count(".") == 1:
                            guarda(e["dre"][base], ("desc", *per), v, _valor(r))
                        elif base == "con" and re.search(r"atribu[ií]do a s[óo]cios da empresa controladora", desc) and conta.count(".") == 2:
                            guarda(e["dre"][base], ("lucro", *per), v, _valor(r))
                        elif base == "ind" and re.fullmatch(r"lucro/preju[ií]zo do per[ií]odo", desc) and conta.count(".") == 1:
                            guarda(e["dre"][base], ("lucro", *per), v, _valor(r))
                        elif conta.startswith("3.99.01") and float(r["VL_CONTA"]):
                            guarda(e["lpa"], (*per, conta), v, float(r["VL_CONTA"]))       # LPA não tem escala
                            guarda(e["lpa_classe"], (*per, r["DS_CONTA"].strip().upper()), v, float(r["VL_CONTA"]))
                    for r in filter(meu, _csv(z, f"_BPP_{base}_{ano}.csv")):
                        if "PEN" in r["ORDEM_EXERC"].upper():
                            continue
                        conta, desc = r["CD_CONTA"], r["DS_CONTA"].lower()
                        qual = ("total" if conta.count(".") == 1 and desc.startswith("patrimônio líquido") else
                                "minoria" if conta.count(".") == 2 and re.search(r"participa.* n[ãa]o controlador", desc) else None)
                        if qual:
                            guarda(emp[_so_digitos(r["CNPJ_CIA"])]["pl"][base], (qual, r["DT_FIM_EXERC"]), int(r["VERSAO"]), _valor(r))
    return emp


# ------------------------------------------------------------ montagem (pura)
def escala_das_acoes(informado: float, lucro: float, lpas: list[float], acoes_yahoo: float | None) -> tuple[float, str]:
    """Número de ações em unidades + como a escala foi conferida. Sem prova, levanta `Fora`."""
    if informado <= 0:
        raise Fora("número de ações não informado no ITR")
    if lpas:
        for fator in (1, 1000):
            if any(abs(lucro / (informado * fator) / lpa - 1) <= 0.15 for lpa in lpas):
                return informado * fator, "conferido pelo lucro por ação do ITR"
        raise Fora("lucro ÷ ações não bate com o lucro por ação do próprio ITR")
    if acoes_yahoo:
        for fator in (1, 1000):
            if 0.25 <= informado * fator / acoes_yahoo <= 4:
                return informado * fator, "ordem de grandeza conferida (o ITR não traz lucro por ação)"
    raise Fora("sem lucro por ação no ITR nem outra prova da escala das ações")


def _completar_com_individual(con: dict, ind: dict) -> dict:
    """Lucro consolidado zerado ou ausente num período: vale o do balanço individual (é o da controladora). Período que nem existe no
    consolidado só entra se os dois balanços forem iguais em todos os outros (TIMS3); na ENEV3, por exemplo, não são.
    Mesmo valor com o sinal trocado (AMER3, 1T26: 329 na linha da controladora, -329 no resto do balanço) também vale o individual."""
    dre = {k: (ind.get(k) if k[0] == "lucro" and (not v or v == -(ind.get(k) or 0)) else v) for k, v in con.items()}
    comuns = [(v, ind[k]) for k, v in con.items() if k[0] == "lucro" and v and ind.get(k)]
    if comuns and all(abs(a - b) <= 0.005 * abs(b) for a, b in comuns):
        dre.update({k: v for k, v in ind.items() if k[0] == "lucro" and v and k not in dre})
    return dre


def _tem_descontinuada(dre: dict, quatro: list[dict]) -> bool:
    """Algum dos 4 trimestres tem resultado de operação descontinuada? Período sem a linha = zero; o 4º tri sai por diferença."""
    fatos = [{"start": k[1], "end": k[2], "val": dre.get(("desc", *k[1:])) or 0.0} for k in dre if k[0] == "lucro"]
    por_fim = {q["end"]: q["val"] for q in ultimos_4_consecutivos(trimestres_de_fatos(fatos)) or []}
    return any(por_fim.get(q["end"]) != 0 for q in quatro)


def _descontinuado_por_trimestre(ticker: str, e: dict, quatro: list[dict]) -> dict[str, float]:
    """Fim do trimestre -> resultado das operações descontinuadas que cabe à controladora (balanço individual). Sem prova, `Fora`."""
    ano, _ = CONTINUAS.get(ticker, (None, ""))
    anuais = {q["end"][:4] for q in quatro if q["end"].endswith("-12-31")}
    if anuais != {str(ano)} or quatro[-1]["end"][5:] != "09-30":        # os 9 meses do ano anterior só voltam reapresentados no ITR do 3º tri
        raise Fora("tem operações descontinuadas nos 4 trimestres")
    saida, atual = {}, str(ano + 1)
    for base in ("ind", "con"):
        d = {k[1:]: v[1] for k, v in e["dre"][base].items() if k[0] == "desc"}
        nove = (e["desc_antes"][base].get((f"{ano}-01-01", f"{ano}-09-30")) or (0, None))[1]
        anual = d.get((f"{ano}-01-01", f"{ano}-12-31"))
        if nove is None or not anual:
            raise Fora("operações descontinuadas: o balanço não separa o 4º trimestre")
        tri = {f"{ano}-12-31": anual - nove}
        for ini, fim in (("01-01", "03-31"), ("04-01", "06-30"), ("07-01", "09-30")):
            tri[f"{atual}-{fim}"] = d.get((f"{atual}-{ini}", f"{atual}-{fim}")) or 0.0
        total = d.get((f"{atual}-01-01", f"{atual}-09-30")) or 0.0
        if abs(sum(v for f, v in tri.items() if f[:4] == atual) - total) > max(0.005 * abs(total), 5e6):
            raise Fora("operações descontinuadas: os trimestres não somam os 9 meses informados")
        saida[base] = tri
    if any(abs(v) > 5e6 and not saida["ind"][f] for f, v in saida["con"].items()):
        raise Fora("operações descontinuadas: o balanço individual não separa a parte da controladora")
    return saida["ind"]


def _razao_pn(e: dict, periodo: tuple[str, str] | None = None) -> float | None:
    """Quantas vezes o lucro por ação da PN é o da ON, pelo próprio balanço. Lei das S.A., art. 17: igual ou 10% a mais; outra proporção = None.
    `periodo`: só o lucro por ação desse período (senão, a mediana de todos)."""
    razoes = [v[1] / o for (ini, f, classe), v in e["lpa_classe"].items() if classe.startswith("PN") and periodo in (None, (ini, f)) and (o := (e["lpa_classe"].get((ini, f, "ON")) or (0, 0))[1])]
    razao = sorted(razoes)[len(razoes) // 2] if razoes else 1.0
    return 1.0 if abs(razao - 1) <= 0.01 else 1.1 if abs(razao - 1.1) <= 0.01 else None


def _por_classe(ticker: str, e: dict, fim: str) -> dict:
    """Papel que não é unit (BRAP4, USIM5): só grava o fator quando a PN recebe 10% a mais e o ITR separa as ações ON e PN. Vale o período mais
    longo que termina no último balanço: na AXIA3 as PN de 10% acabaram em 2026, e a classe que ficou recebe igual à ON."""
    q_on, q_pn = ((e.get("classes") or {}).get(fim) or (0, (0.0, 0.0)))[1]
    inicios = [ini for ini, f, _ in e.get("lpa_classe") or {} if f == fim]
    if not inicios or _razao_pn(e, (min(inicios), fim)) != 1.1 or not q_on or not q_pn or abs((q_on + q_pn) / e["acoes"][fim][1] - 1) > 0.001:
        return {}
    fator = df.fator_da_classe(ticker, q_on, q_pn, 1.1)
    return {"lucro_por_papel_fator": fator, "papel": df.PN_MAIS} if abs(fator - 1) >= 0.001 else {}          # CPLE3: quase não há PN


def _por_unit(ticker: str, e: dict, fim: str, unit: tuple[int, int], acoes: float) -> dict:
    """Campos por unit: `acoes_total` = ações emitidas ÷ ações por unit, e `lucro_por_papel_fator` se a PN recebe mais que a ON."""
    on, pn = unit
    q_on, q_pn = (e["classes"].get(fim) or (0, (0.0, 0.0)))[1]
    if not q_on or not q_pn or abs((q_on + q_pn) / e["acoes"][fim][1] - 1) > 0.001:
        raise Fora("unit: o ITR não separa as ações ON e PN")
    razao = _razao_pn(e)
    if razao is None:
        raise Fora("unit: lucro por ação da PN e da ON em proporção que não dá para explicar")
    fator = (on + razao * pn) / (on + pn) * (q_on + q_pn) / (q_on + razao * q_pn)
    texto = f"{ticker} é uma unit: {on} ON + {pn} PN" + (" (a PN recebe 10% a mais que a ON)" if razao > 1 else "")
    return {"acoes_total": acoes / (on + pn), "acoes_emitidas": acoes, "acoes_por_unit": on + pn, "tipo_acao": "Units", "unit": texto,
            "lucro_por_papel_fator": round(fator, 6)}


def _conferir_acumulado(dre: dict, quatro: list[dict]) -> None:
    """Trimestres do exercício atual somados = acumulado informado (6, 9 ou 12 meses). Pega valor trocado ou não preenchido."""
    fim, por_fim = quatro[-1]["end"], {q["end"]: q["val"] for q in quatro}
    for (tipo, ini, ate), total in dre.items():
        if tipo != "lucro" or ate != fim:
            continue
        partes = [v for f, v in por_fim.items() if ini < f <= ate]
        meses = round((dt.date.fromisoformat(ate) - dt.date.fromisoformat(ini)).days / 30.4)
        if len(partes) == meses // 3 and abs(sum(partes) - total) > max(0.005 * abs(total), 5e6):
            raise Fora("trimestres não somam o acumulado informado à CVM")


def _patrimonio(pl: dict, base: str, fim: str) -> float | None:
    """Patrimônio da controladora. Consolidado sem a linha de minoritários preenchida: vale o do balanço individual."""
    ler = lambda b, q: (pl[b].get((q, fim)) or (0, None))[1]                    # noqa: E731
    total, minoria, individual = ler(base, "total"), ler(base, "minoria"), ler("ind", "total")
    if not total:
        return None
    if base == "ind":
        return total
    if not minoria and individual:
        return individual
    valor = total - (minoria or 0.0)
    if individual and abs(valor / individual - 1) > 0.02:
        raise Fora(f"patrimônio de {fim}: consolidado ({valor / 1e9:.3f} bi) e individual ({individual / 1e9:.3f} bi) não batem")
    return valor


def montar(ticker: str, e: dict, hoje: dt.date, *, yahoo: dict, contabil: dict | None = None,
           unit: tuple[int, int] | None = None) -> dict:
    """Entrada de dados_fixos.json. `yahoo` = {"acoes", "desdobramentos": [datas]} (só conferência) ou {} se falhou."""
    if e["banco"]:
        raise Fora("banco: convenção própria, preenchido por outra via")
    base = "con" if any(k[0] == "lucro" for k in e["dre"]["con"]) else "ind"
    dre = {k: v[1] for k, v in e["dre"][base].items()}
    if base == "con":
        individual = {k: v[1] for k, v in e["dre"]["ind"].items()}
        dre = _completar_com_individual(dre, individual)
    dre = {k: v for k, v in dre.items() if k[0] == "desc" or v}
    fatos = [{"start": k[1], "end": k[2], "val": v} for k, v in dre.items() if k[0] == "lucro"]
    quatro = ultimos_4_consecutivos(trimestres_de_fatos(fatos))
    if not quatro:
        raise Fora("4 trimestres seguidos de lucro não encontrados nas tabelas da CVM")
    fim = quatro[-1]["end"]
    if (hoje - dt.date.fromisoformat(fim)).days > IDADE_MAX:
        raise Fora(f"último balanço na CVM é de {fim}")
    saiu = _descontinuado_por_trimestre(ticker, e, quatro) if _tem_descontinuada(dre, quatro) else {}
    _conferir_acumulado(dre, quatro)
    patrimonio = {q["end"]: v for q in quatro if (v := _patrimonio(e["pl"], base, q["end"])) is not None}
    if fim not in patrimonio:
        raise Fora(f"patrimônio líquido de {fim} não encontrado")
    if any(q["end"] not in e["links"] or not e["links"][q["end"]][1][0] for q in quatro):
        raise Fora("falta o link do documento de algum trimestre")
    if "desdobramentos" not in yahoo:
        raise Fora("não deu para conferir se houve desdobramento depois do balanço")
    depois = [d for d in yahoo["desdobramentos"] if d > fim]
    if depois:
        raise Fora(f"desdobramento/bonificação em {depois[-1]}, depois do balanço")

    quatro = [{**q, "val": q["val"] - saiu.get(q["end"], 0.0)} for q in quatro]      # 2.4: só as operações que continuam
    lucro = sum(q["val"] for q in quatro)
    if contabil:
        ate = df._data((contabil.get("trimestres") or [{}])[-1].get("fim"))
        if ate and ate.isoformat() != fim:                      # o número de ações salvo é de outro balanço
            raise Fora(f"contábil salvo é do balanço de {ate:%d/%m/%Y}; o da CVM já é de {fim}")
        if abs(lucro / contabil["lucro_12m"] - 1) > 0.005:
            raise Fora(f"lucro da CVM ({lucro / 1e9:.3f} bi) diferente do contábil salvo ({contabil['lucro_12m'] / 1e9:.3f} bi)")
        acoes, prova = float(contabil["acoes"]), "mesmo total usado no LPA contábil"
    else:
        # o período mais longo que termina no último balanço (3, 6, 9 ou 12 meses) e o LPA do mesmo período
        ini = min(k[1] for k in dre if k[0] == "lucro" and k[2] == fim)
        lpas = [v[1] for k, v in e["lpa"].items() if k[:2] == (ini, fim)]
        acoes, prova = escala_das_acoes(e["acoes"].get(fim, (0, 0.0))[1], dre[("lucro", ini, fim)], lpas, None if unit else yahoo.get("acoes"))

    br = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"                       # noqa: E731
    tri = lambda iso: f"{(int(iso[5:7]) + 2) // 3}T{iso[2:4]}"                 # noqa: E731
    return {
        "acoes_total": acoes, "acoes_detalhe": prova, "tipo_acao": "Total emitido", "fator_adr": 1, "moeda_resultado": "BRL",
        "fonte_oficial": f"CVM, tabelas ITR/DFP ({'consolidado' if base == 'con' else 'individual'})",
        "origem": ORIGEM, "data_ultimo_balanco": br(fim), "lucro_12m": lucro,
        "dividendo_12m": None, "dividendo_motivo": MOTIVO_DIV,
        "patrimonio_liquido": patrimonio[fim], "patrimonio_motivo": None,
        "patrimonio_trimestres": [{"trimestre": tri(f), "fim": br(f), "valor": v} for f, v in patrimonio.items()],
        "trimestres": [{"tri": tri(q["end"]), "fim": br(q["end"]), "lucro": q["val"], "data": br(e["links"][q["end"]][1][1]),
                        "url": e["links"][q["end"]][1][0]} for q in quatro],
        "source_date": e["links"][fim][1][1], "last_updated": hoje.isoformat(), "updated_by": "utils/fixos_cvm.py",
        **(_por_unit(ticker, e, fim, unit, acoes) if unit else _por_classe(ticker, e, fim)),
        **({"descontinuado_12m": sum(saiu.values()), "descontinuado_o_que": CONTINUAS[ticker][1]} if saiu else {}),
    }


# ------------------------------------------------------------ robô
def tickers_b3(raiz: Path = RAIZ) -> list[str]:
    vistos: dict[str, None] = {}
    for nome in ("guidance_tickers.json", "queue_nao_validado.json"):
        for t in json.loads((raiz / nome).read_text(encoding="utf-8")):
            if df.eh_br(t):
                vistos[df.chave(t)] = None
    return list(vistos)


def _yahoo(ticker: str) -> dict:
    """Só conferência: ordem de grandeza das ações e desdobramentos. Falhou = {} (não grava)."""
    import yfinance as yf
    try:
        t = yf.Ticker(ticker + ".SA")
        hist = t.history(period="1y", auto_adjust=False)
        if hist.empty:
            return {}
        s = hist["Stock Splits"]
        return {"acoes": (t.info or {}).get("sharesOutstanding"), "desdobramentos": [f"{d:%Y-%m-%d}" for d in s[s > 0].index]}
    except Exception:  # noqa: BLE001
        return {}


def atualizar(tickers: list[str], hoje: dt.date, tabela: dict, *, baixar=_baixar, yahoo=_yahoo, contabeis: dict | None = None,
              codigos: dict | None = None, usd: dict | None = None) -> tuple[dict, dict]:
    """(tabela nova, relatório). Nunca mexe em entrada que não seja deste robô."""
    from concurrent.futures import ThreadPoolExecutor
    contabeis = contabeis if contabeis is not None else df._ler_json(df.ARQ_CONTABIL_BR)
    usd = usd if usd is not None else df._ler_usd()
    fora: dict[str, str] = {}
    fila = []
    composicao = units(hoje, baixar=baixar)
    for t in tickers:
        if t in tabela and tabela[t].get("origem") != ORIGEM:
            continue                                                       # já preenchido por outra via: não é falha
        if t in usd or (re.search(r"\d\d$", t) and t not in composicao):
            fora[t] = "BDR, fundo ou unit sem composição na CVM: 1 papel não é 1 ação"
        else:
            fila.append(t)
    cnpjs = cnpj_por_ticker(hoje, baixar=baixar)
    for t in [t for t in fila if not cnpjs.get(t)]:
        fora[t] = "código não encontrado no cadastro da CVM (FCA)"
        fila.remove(t)
    emp = ler_tabelas({cnpjs[t] for t in fila}, hoje, baixar=baixar) if fila else {}
    with ThreadPoolExecutor(6) as ex:
        conf = dict(zip(fila, ex.map(yahoo, fila)))
    nova, gravados = dict(tabela), []
    for t in fila:
        c = contabeis.get(t)
        c = c if c and c.get("status") == "ok" and c.get("lucro_12m") and c.get("acoes") else None
        try:
            reg = montar(t, emp[cnpjs[t]], hoje, yahoo=conf[t], contabil=c, unit=composicao.get(t))
        except Fora as e:
            fora[t] = str(e)
            continue
        velho = tabela.get(t)
        carimbo = lambda r: {k: v for k, v in r.items() if k != "last_updated"}      # noqa: E731
        if velho and carimbo(velho) == carimbo(reg):
            continue
        nova[t] = reg
        gravados.append(t)
    return nova, {"gravados": gravados, "fora": fora, "total": len(tickers)}


def atualizar_eua(hoje: dt.date, tabela: dict, *, buscar=df.buscar_fixos_eua) -> tuple[dict, dict]:
    """EUA já salvos em dados_fixos.json: refaz pela SEC só quando há trimestre mais novo. (tabela nova, {ticker: resultado})."""
    nova, rel = dict(tabela), {}
    for t in [t for t in tabela if not df.eh_br(t)]:
        try:
            r = buscar(t, hoje)
        except Exception as e:  # noqa: BLE001 - fonte fora do ar: fica o salvo
            r = {"motivo": e.__class__.__name__}
        fim, salvo = df._data(r.get("data_ultimo_balanco")), df._data(tabela[t].get("data_ultimo_balanco"))
        if r.get("status") != "ok" or not fim:
            rel[t] = f"não atualizado ({r.get('motivo')})"
        elif salvo and fim <= salvo:
            rel[t] = f"em dia ({r['data_ultimo_balanco']})"
        else:
            nova[t] = {**{k: v for k, v in r.items() if k != "status"}, "last_updated": hoje.isoformat(), "updated_by": "utils/fixos_cvm.py"}
            div = r.get("dividendo_12m")
            rel[t] = (f"ATUALIZADO para {r['data_ultimo_balanco']}: lucro 12m US$ {r['lucro_12m'] / 1e9:.3f} bi (era {tabela[t]['lucro_12m'] / 1e9:.3f}), "
                      f"ações {r['acoes_total'] / 1e6:.1f} mi, dividendo {'sem dado' if div is None else div}, "
                      f"trimestres {[(q['fim'], round(q['valor'] / 1e9, 3)) for q in r['trimestres']]}, fonte {r['link']}")
    return nova, rel


def relatorio(rel: dict, tabela: dict) -> str:
    n = lambda v, c=2: f"{v:,.{c}f}".replace(",", "_").replace(".", ",").replace("_", ".")      # noqa: E731
    linhas = [f"Dados fixos da B3 pelas tabelas ITR/DFP da CVM: {len(rel['gravados'])} tickers novos ou atualizados.", "",
              "| Ticker | Balanço | Lucro 12m (R$ bi) | Patrimônio (R$ bi) | Ações (mi) | Prova das ações | Documento |",
              "|---|---|---|---|---|---|---|"]
    for t in rel["gravados"]:
        r = tabela[t]
        linhas.append(f"| {t} | {r['data_ultimo_balanco']} | {n(r['lucro_12m'] / 1e9, 3)} | {n(r['patrimonio_liquido'] / 1e9, 3)} | "
                      f"{n(r['acoes_total'] / 1e6, 1)} | {r['acoes_detalhe']} | [CVM]({r['trimestres'][-1]['url']}) |")
    if rel["fora"]:
        linhas += ["", "**Não gravados (nada inventado):**", ""] + [f"- {t}: {m}" for t, m in sorted(rel["fora"].items())]
    return "\n".join(linhas) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--tickers", default="", help="separados por vírgula; vazio = todos os da B3 acompanhados")
    p.add_argument("--relatorio", default="")
    p.add_argument("--eua", action="store_true", help="também confere na SEC os americanos já salvos")
    a = p.parse_args(argv)
    tickers = [df.chave(t) for t in a.tickers.split(",") if t.strip()] or tickers_b3()
    nova, rel = atualizar(tickers, dt.date.today(), df._ler())
    texto = relatorio(rel, nova)
    mudou = bool(rel["gravados"])
    from utils import lucro_anual_cvm as anual                  # import aqui: aquele módulo usa este
    try:
        salvo = anual.ler()
        por_ano, rel_ano = anual.atualizar(tickers, dt.date.today(), salvo)
        if rel_ano["gravados"]:
            anual.gravar(por_ano)
        texto += anual.relatorio(rel_ano, por_ano)
    except Exception as e:  # noqa: BLE001 - o lucro anual nunca derruba os dados fixos
        texto += f"\n**Lucro anual não lido hoje:** {e.__class__.__name__}\n"
    from utils import trimestre_cvm as tri                      # idem
    try:
        por_tri, rel_tri = tri.atualizar(tickers, dt.date.today(), tri.ler())
        if rel_tri["gravados"]:
            tri.gravar(por_tri)
        texto += tri.relatorio(rel_tri, por_tri)
    except Exception as e:  # noqa: BLE001 - idem
        texto += f"\n**Trimestre x ano anterior não lido hoje:** {e.__class__.__name__}\n"
    if a.eua:
        antes = nova
        nova, eua = atualizar_eua(dt.date.today(), nova)
        mudou = mudou or nova != antes
        texto += "\n**EUA (SEC):**\n\n" + "".join(f"- {t}: {r}\n" for t, r in sorted(eua.items()))
    if mudou:
        df._gravar(nova)
    print(texto)
    if a.relatorio:
        Path(a.relatorio).write_text(texto, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
