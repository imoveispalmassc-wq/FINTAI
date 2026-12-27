"""Lucro por ação da SEC sempre na quantidade de ações ATUAL (desdobramento e grupamento).

Caso real (23/12/2026, KLAC, 10:1 em junho/2026): o ano veio no 10-K já na base nova (3,66) e os 9 meses só
existiam na base antiga (26,26). A conta "ano - 9 meses" dava 4º trimestre de -22,60 e LPA de 12 meses negativo,
com a empresa lucrando US$ 5,3 bilhões.

O fator sai dos próprios documentos: o MESMO período aparece num filing antigo e num novo com outra quantidade
média de ações (KLAC 132 mi -> 1.320 mi). A quantidade é exata; o LPA vem arredondado em centavos (CRWD -0,14 ->
-0,03 parece 5:1, mas foi 4:1), então ele só serve para confirmar que o lucro por ação mudou junto. Sem rede.
"""
from __future__ import annotations

import datetime as dt

TAGS_ACOES = ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted")
# só relatório periódico: DEF 14A repete o lucro do ano em milhões (ANET, 3.511 em vez de 3.511.400.000)
FORMS_PERIODICOS = ("10-Q", "10-K", "20-F", "40-F", "6-K")
# de onde sai o trimestre (27/12/2026): a estrangeira que publica em dólar e GAAP (ARM) entrega 6-K e 20-F, com os mesmos dados do 10-Q/10-K
FORMS_BALANCO = ("10-Q", "10-K", "10-Q/A", "10-K/A", "6-K", "20-F", "6-K/A", "20-F/A")
FATOR_MAXIMO = 50          # acima disso é troca de unidade (mil x unidade), não desdobramento


def periodico(fato: dict) -> bool:
    """Fato sem `form` (CVM) passa; da SEC, só o que veio em balanço."""
    return not fato.get("form") or str(fato["form"]).startswith(FORMS_PERIODICOS)


def _versoes(fatos: list[dict]) -> dict[tuple[str, str], list[tuple[str, float]]]:
    saida: dict[tuple[str, str], list[tuple[str, float]]] = {}
    for f in fatos or []:
        if f.get("start") and f.get("end") and f.get("filed") and f.get("val") and periodico(f):
            saida.setdefault((f["start"][:10], f["end"][:10]), []).append((f["filed"][:10], float(f["val"])))
    return {k: sorted(v) for k, v in saida.items()}


def _fator(antes: float, depois: float) -> float | None:
    """n (desdobramento n:1) ou 1/n (grupamento 1:n). Recompra e correção pequena não são múltiplo exato: None."""
    if antes <= 0 or depois <= 0:
        return None
    for r, inverso in ((depois / antes, False), (antes / depois, True)):
        for n in (round(r), 1.5):
            if 1.5 <= n <= FATOR_MAXIMO and abs(r / n - 1) <= 0.01:
                return 1 / n if inverso else float(n)
    return None


def _confirma(lpa: dict, filed: str, fator: float) -> bool:
    """Algum período teve o LPA dividido pelo mesmo fator no mesmo filing (tolerância do centavo arredondado)."""
    for vs in lpa.values():
        antes, depois = [v for f, v in vs if f < filed], [v for f, v in vs if f >= filed]
        if antes and depois and abs(antes[-1] - depois[0] * fator) <= fator * 0.005 + 0.005:
            return True
    return False


def desdobramentos(lpa: list[dict], acoes: list[dict]) -> list[tuple[str, float]]:
    """[(data do 1º filing já na base nova, fator)], do mais antigo para o mais novo."""
    achados: dict[float, list[str]] = {}
    for vs in _versoes(acoes).values():
        for (_fa, a), (fb, b) in zip(vs, vs[1:]):
            fator = _fator(a, b)
            if fator:
                achados.setdefault(fator, []).append(fb)
    por_periodo, eventos = _versoes(lpa), []
    for fator, datas in achados.items():
        ultimo = None
        for fb in sorted(datas):
            # o mesmo desdobramento reaparece por cerca de 1 ano, a cada comparativo reapresentado
            if ultimo and (int(fb[:4]) * 12 + int(fb[5:7])) - (int(ultimo[:4]) * 12 + int(ultimo[5:7])) <= 13:
                continue
            ultimo = fb
            if _confirma(por_periodo, fb, fator):
                eventos.append((fb, fator))
    return sorted(eventos)


def lpa_na_base_atual(lpa: list[dict], acoes: list[dict]) -> list[dict]:
    """Cópia dos fatos de LPA com o valor de cada filing anterior ao desdobramento dividido pelo fator."""
    eventos = desdobramentos(lpa, acoes)
    if not eventos:
        return lpa
    saida = []
    for f in lpa:
        fator = 1.0
        for data, x in eventos:
            if str(f.get("filed", ""))[:10] < data:
                fator *= x
        saida.append(f if fator == 1 or f.get("val") is None else {**f, "val": round(float(f["val"]) / fator, 6)})
    return saida


def versao_da_epoca(versoes: list[dict], filed: str) -> dict | None:
    """Dos 9 meses, a versão que valia quando o balanço do ano saiu. Se a empresa corrigiu os 9 meses depois, subtrair
    a versão nova de um ano antigo mistura dois critérios (CRWD: 4º tri de 38,7 mi em vez de 59,4 mi)."""
    if not versoes:
        return None
    ordem = sorted(versoes, key=lambda f: str(f.get("filed", "")))
    antes = [f for f in ordem if str(f.get("filed", "")) <= str(filed)]
    return antes[-1] if antes else ordem[-1]


def _difere(a: float, b: float) -> bool:
    """Mais que arredondamento e troca da média de ações: 3% e 5 centavos."""
    return abs(a - b) > max(0.05, 0.03 * max(abs(a), abs(b)))


def continuas_misturadas(fatos: list[dict], fins: list[str]) -> bool:
    """LPA de operações contínuas com só parte dos trimestres reapresentada: a soma junta empresas diferentes.

    Caso real (HON, 23/12/2026): depois de separar negócios, o 10-Q do 3º tri trouxe 9 meses de 19,19, mas os trimestres
    publicados somam 22,81. `fatos` já na base atual de ações; `fins` = fim (AAAA-MM-DD) dos 4 trimestres da janela."""
    vs = _versoes(fatos)
    dur = lambda k: (dt.date.fromisoformat(k[1]) - dt.date.fromisoformat(k[0])).days
    if any(fim == fins[-1] and 350 <= dur((ini, fim)) <= 380 for ini, fim in vs):
        return False                                  # ano fiscal completo: vale o anual do 10-K, não a soma
    tri = {k: v[-1][1] for k, v in vs.items() if 80 <= dur(k) <= 100 and k[1] in fins}
    for k, v in vs.items():
        if k[1] in fins and 170 <= dur(k) <= 285:     # acumulado do ano x soma dos trimestres dele
            dentro = [x for (ini, fim), x in tri.items() if ini >= k[0] and fim <= k[1]]
            if len(dentro) == round(dur(k) / 91) and _difere(sum(dentro), v[-1][1]):
                return True
    for (ini, fim), v in vs.items():
        if fim in fins and 350 <= dur((ini, fim)) <= 380:     # 4º tri vem deste ano: ele foi reapresentado depois?
            for k, w in vs.items():
                epoca = [x for f, x in w if f <= v[-1][0]]
                if k != (ini, fim) and k[0] >= ini and k[1] <= fim and epoca and w[-1][0] > v[-1][0] and _difere(epoca[-1], w[-1][1]):
                    return True
    return False


# ---------------------------------------------------- desdobramento DEPOIS do último documento
_POR_ACAO = {"q4_calculado", "q4_release", "q4_usado", "soma_trimestres"}


def desdobramentos_do_preco(hist) -> list[tuple[dt.date, float]]:
    """[(dia, fator)] da coluna "Stock Splits" do histórico de preço (Yahoo ou biblioteca de fechamentos). Fator entre
    0,67 e 1,5 fica de fora: é ajuste de cisão (HON 0,9535, CMCSA 1,067), que não muda a quantidade de ações."""
    if hist is None or "Stock Splits" not in hist:
        return []
    s = hist["Stock Splits"].dropna()
    return [(i.date(), float(v)) for i, v in s[s > 0].items() if v >= 1.5 or v <= 0.67]


def _depois_de(documento: str | None, splits: list[tuple[dt.date, float]]) -> tuple[float, list[str]]:
    """(fator, textos) dos desdobramentos posteriores ao dia `documento` (DD/MM/AAAA). Sem data: nada."""
    try:
        dia = dt.datetime.strptime(documento or "", "%d/%m/%Y").date()
    except ValueError:
        return 1.0, []
    fator, textos = 1.0, []
    for quando, f in splits:
        if quando > dia:
            fator *= f
            textos.append(f"ajustado ao desdobramento de {f:g} para 1 em {quando:%d/%m/%Y}" if f > 1
                          else f"ajustado ao grupamento de {1 / f:g} para 1 em {quando:%d/%m/%Y}")
    return fator, textos


def na_base_de_hoje(registro: dict | None, documento: str | None, splits: list[tuple[dt.date, float]]) -> dict | None:
    """Valores por ação do registro divididos pelos desdobramentos posteriores ao `documento` (DD/MM/AAAA).

    Caso real (24/12/2026, SNDK): 8:1 em 20/11, último 10-Q de 30/10. O preço já vinha dividido e o lucro oficial não:
    125,12 por ação para um preço de 87,31. O próximo documento da empresa já traz tudo na base nova, e aí nada muda."""
    fator, textos = _depois_de(documento, splits)
    if not registro or not textos:
        return registro

    def dividir(o):
        if isinstance(o, list):
            return [dividir(x) for x in o]
        if not isinstance(o, dict):
            return o
        return {k: round(v / fator, 4) if isinstance(v, (int, float)) and not isinstance(v, bool)
                and (k.startswith("lpa") or k in _POR_ACAO) else dividir(v) for k, v in o.items()}

    novo = dividir(registro)
    if novo.get("fonte"):
        novo["fonte"] = ", ".join([novo["fonte"], *textos])
    return novo


def fixos_na_base_de_hoje(fixos: dict | None, splits: list[tuple[dt.date, float]]) -> dict | None:
    """Dados fixos da SEC (utils/dados_fixos.py): quantidade de ações x fator e dividendo por ação ÷ fator.

    Caso real (24/12/2026, print do usuário): a capa do 10-Q da SNDK traz 142,29 milhões de ações; com o 8:1 de 20/11
    são 1,14 bilhão. Lucro e patrimônio são totais da empresa e não mudam."""
    if not fixos or not fixos.get("acoes_total"):
        return fixos
    balanco = fixos.get("data_ultimo_balanco")
    fator, textos = _depois_de(fixos.get("acoes_em") or balanco, splits)
    fator_div, _ = _depois_de(fixos.get("dividendo_em") or balanco, splits)
    novo = dict(fixos)
    if textos:
        novo["acoes_total"] = fixos["acoes_total"] * fator
        novo["fonte_oficial"] = ", ".join([fixos.get("fonte_oficial") or "SEC EDGAR", *textos])
    if fator_div != 1 and fixos.get("dividendo_12m") is not None:
        novo["dividendo_12m"] = round(fixos["dividendo_12m"] / fator_div, 6)
    return novo


# ------------------------------------------------------------ calendário e empresa sucessora na SEC (auditoria, 24/12/2026)
# Costco e PepsiCo têm 3 trimestres de 12 semanas e um de 16 (17 no ano de 53 semanas): os 9 meses somam ~251 dias e o fim do
# 4º tri fica ~112 dias depois do 3º. Um trimestre faltando daria mais de 160 dias, então a folga não esconde buraco.
NOVE_MESES = (245, 285)
ENTRE_TRIMESTRES = (80, 125)

# Empresa que passou a entregar balanço por outro cadastro na SEC: {CIK atual: CIK anterior}. Só com a sucessão declarada em 8-K12B.
# ExxonMobil Holdings Corp (2115436) sucedeu a Exxon Mobil Corp (34088): 8-K12B de 01/07/2026, accession 0001193125-26-291990.
CIK_ANTERIOR = {"0002115436": "0000034088"}


def consecutivos(fins: list[dt.date]) -> bool:
    return all(ENTRE_TRIMESTRES[0] <= (b - a).days <= ENTRE_TRIMESTRES[1] for a, b in zip(fins, fins[1:]))


def cik_do_documento(cik: str, accn: str) -> str:
    """Cadastro em que o documento está guardado: o anterior, quando foi ele que entregou (início do número do documento)."""
    antigo = CIK_ANTERIOR.get(f"{int(cik):010d}")
    return antigo if antigo and str(accn).replace("-", "")[:10] == antigo else cik


def juntar_fatos(atual: dict, anterior: dict) -> dict:
    """Fatos (companyfacts) da empresa atual somados aos do cadastro anterior; nenhum valor é alterado."""
    junto = {**atual, "facts": {}}
    for origem in (anterior, atual):
        for grupo, tags in (origem.get("facts") or {}).items():
            for tag, corpo in tags.items():
                destino = junto["facts"].setdefault(grupo, {}).setdefault(tag, {**corpo, "units": {}})
                for unidade, lista in (corpo.get("units") or {}).items():
                    destino["units"][unidade] = destino["units"].get(unidade, []) + list(lista)
    return junto


def fatos_da_empresa(cik: str, buscar) -> dict:
    """`buscar(cik)` devolve o companyfacts. Com cadastro anterior, junta os dois; se o anterior falhar, o erro sobe (a rodada mantém o
    que já estava gravado) em vez de calcular com histórico pela metade."""
    antigo = CIK_ANTERIOR.get(f"{int(cik):010d}")
    return juntar_fatos(buscar(cik), buscar(antigo)) if antigo else buscar(cik)
