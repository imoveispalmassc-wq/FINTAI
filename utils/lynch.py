"""Regra de prejuízo (válida para os modos Graham e Lynch) e cálculos do modo Lynch."""
from __future__ import annotations

import math


def regra_prejuizo(lpas: list[float]) -> dict:
    """Aplica a regra aos LPAs anuais dos últimos 3 anos (do mais antigo ao mais novo).

    - nenhum ano negativo: média dos anos              -> status "ok"
    - 1 ano negativo: sai da média                      -> status "excluido"
    - 2 ou mais anos negativos: não calcula             -> status "recorrente"
    - sem dados                                         -> status "sem_dados"
    """
    vals = [float(x) for x in lpas if x is not None and not math.isnan(float(x))][-3:]
    if not vals:
        return {"status": "sem_dados", "media": None, "mensagem": "Dados indisponíveis"}
    negativos = [x for x in vals if x < 0]
    if len(negativos) >= 2:
        return {"status": "recorrente", "media": None,
                "mensagem": "Sem cálculo - Empresa com prejuízo recorrente"}
    positivos = [x for x in vals if x >= 0]
    if len(negativos) == 1:
        media = sum(positivos) / len(positivos) if positivos else None
        return {"status": "excluido" if positivos else "recorrente", "media": media,
                "mensagem": "Ano de prejuízo excluído" if positivos
                else "Sem cálculo - Empresa com prejuízo recorrente"}
    return {"status": "ok", "media": sum(vals) / len(vals), "mensagem": ""}


def cagr(inicio: float, fim: float, anos: float) -> float | None:
    """Crescimento composto ao ano, em %. None se algum valor não for positivo."""
    if inicio is None or fim is None or anos is None or anos <= 0 or inicio <= 0 or fim <= 0:
        return None
    return ((fim / inicio) ** (1 / anos) - 1) * 100


def crescimento_anual(pontos: list[tuple[int, float]], excluir_negativos: bool = False
                      ) -> tuple[float | None, int]:
    """Crescimento ao ano entre o primeiro e o último ano da lista [(ano, valor), ...].

    Com excluir_negativos, anos de prejuízo saem antes da conta (regra de prejuízo).
    Devolve (crescimento % a.a., número de anos entre as pontas)."""
    p = sorted((int(a), float(v)) for a, v in pontos if v is not None and not math.isnan(float(v)))
    if excluir_negativos:
        p = [x for x in p if x[1] >= 0]
    if len(p) < 2:
        return None, 0
    anos = p[-1][0] - p[0][0]
    return cagr(p[0][1], p[-1][1], anos), anos


def peg(pl: float | None, crescimento: float | None) -> float | None:
    """PEG = P/L ÷ crescimento do lucro (em % ao ano). Só existe com os dois positivos."""
    if pl is None or crescimento is None or pl <= 0 or crescimento <= 0:
        return None
    return pl / crescimento


# ------------------------------------------------------------ PEG realizado (só dado oficial)
# PEG = P/L contábil (TTM) ÷ crescimento composto do LPA anual JÁ REALIZADO, ambos de fonte
# oficial (SEC 10-K/20-F nos EUA; CVM na B3). Sem estimativa de analista e sem Yahoo.
PEG_JANELA_ANOS = 5      # últimos 5 anos fiscais fechados (4 intervalos)
PEG_MIN_ANOS = 3         # menos que isso: sem PEG
CICLICA_QUEDA = 20.0     # queda de 20% ou mais de um ano para o outro, dentro da janela
CICLICA_CRESC = 50.0     # crescimento médio acima disso: lucro saindo de base baixa / pico de ciclo
PEG_CRESC_MAX = 100.0    # acima disso o crescimento ao ano não serve para comparar (base quase zero)


def peg_realizado(pl: float | None, pontos: list[tuple[int, float]],
                  proximo: tuple[int, float] | None = None) -> dict:
    """PEG com lucro realizado: P/L ÷ CAGR do LPA anual oficial dos últimos `PEG_JANELA_ANOS`.

    `pontos` = [(ano fiscal, LPA anual oficial), ...]. `proximo` = (ano, LPA) do guidance OFICIAL e
    contábil da empresa para o ano fiscal seguinte ao último realizado (quem chama já filtrou -
    `tela.modos.guidance_proximo_ano`); entra como último ponto da janela de 5.
    Até 1 ano de prejuízo na janela sai da conta (mesma ideia da regra 3.6); 2 ou mais: sem PEG.
    Devolve sempre o período usado e, quando não calcula, o motivo. `ciclica` + `avisos` marcam
    lucro que oscila (o ano excluído conta como oscilação). `oscilou` diz em que ano o lucro caiu 20% ou
    mais ou virou prejuízo: aí o PEG não decide a etapa do Estudo (só crescer rápido não conta)."""
    p = sorted((int(a), float(v)) for a, v in pontos if v is not None and not math.isnan(float(v)))
    saida = {"peg": None, "crescimento": None, "anoIni": None, "anoFim": None, "anos": 0,
             "lpaIni": None, "lpaFim": None, "ciclica": False, "oscilou": "", "avisos": [], "motivo": "",
             "excluidos": [], "comGuidance": False, "serie": []}
    com_guia = bool(p and proximo and proximo[1] is not None and proximo[1] > 0 and int(proximo[0]) == p[-1][0] + 1)
    serie = (p + [(int(proximo[0]), float(proximo[1]))]) if com_guia else p
    janela = serie[-PEG_JANELA_ANOS:]
    if len(janela) < PEG_MIN_ANOS:
        return {**saida, "motivo": f"Menos de {PEG_MIN_ANOS} anos fiscais fechados na fonte oficial"}
    # a série da janela vai inteira para a tela (cada ano usado, o excluído e o guidance marcados)
    ult_real = p[-1][0] if p else None
    saida["serie"] = [{"ano": a, "lpa": v, "guidance": com_guia and a > ult_real, "excluido": v <= 0}
                      for a, v in janela]
    prejuizo = [a for a, v in janela if v <= 0]
    if len(prejuizo) >= 2:
        anos_txt = " e ".join(str(a) for a in prejuizo)
        return {**saida, "ciclica": True, "excluidos": prejuizo,
                "avisos": [f"Prejuízo em {anos_txt}: lucro oscila entre lucro e prejuízo"],
                "motivo": f"Prejuízo em {anos_txt} no período (mais de 1 ano): crescimento do lucro não se calcula"}
    usados = [(a, v) for a, v in janela if v > 0]
    avisos = [f"Prejuízo em {prejuizo[0]} excluído da conta"] if prejuizo else []
    saida.update(excluidos=prejuizo, comGuidance=com_guia and usados[-1][0] == serie[-1][0])
    if len(usados) < PEG_MIN_ANOS:
        return {**saida, "ciclica": bool(prejuizo), "avisos": avisos,
                "motivo": f"Menos de {PEG_MIN_ANOS} anos com lucro no período"}
    saida.update(anoIni=usados[0][0], anoFim=usados[-1][0], anos=usados[-1][0] - usados[0][0],
                 lpaIni=usados[0][1], lpaFim=usados[-1][1])
    quedas = [(b[0], (b[1] / a[1] - 1) * 100) for a, b in zip(usados, usados[1:]) if (b[1] / a[1] - 1) * 100 <= -CICLICA_QUEDA]
    avisos += [f"Lucro caiu {abs(q):.0f}% em {ano}".replace(".", ",") for ano, q in quedas]
    g = cagr(usados[0][1], usados[-1][1], saida["anos"])
    saida["crescimento"] = g
    if g is not None and g > CICLICA_CRESC:
        avisos.append(f"Crescimento médio acima de {CICLICA_CRESC:.0f}% ao ano: lucro saindo de base baixa ou no pico do ciclo")
    saida.update(ciclica=bool(avisos), avisos=avisos,
                 oscilou=f"prejuízo em {prejuizo[0]}" if prejuizo else f"lucro caiu {abs(quedas[0][1]):.0f}% em {quedas[0][0]}" if quedas else "")
    if g is None or g <= 0:
        return {**saida, "motivo": "Lucro não cresceu no período: PEG não se aplica"}
    if g > PEG_CRESC_MAX:
        vezes = f"{usados[-1][1] / usados[0][1]:.1f}".replace(".", ",")
        return {**saida, "motivo": f"Base inicial muito baixa: o lucro multiplicou {vezes}x no período, e o crescimento ao ano não serve para o PEG"}
    if pl is None or pl <= 0:
        return {**saida, "motivo": "Sem P/L contábil de fonte oficial"}
    return {**saida, "peg": pl / g}


def peg_trimestre(pl: float | None, lpa_guia: float | None, lpa_ano_antes: float | None) -> dict:
    """PEG futuro do trimestre: P/L contábil ÷ crescimento do LPA GAAP do próximo trimestre (ponto médio
    do guidance oficial) contra o MESMO trimestre do ano anterior (realizado, SEC). Sem anualizar nem
    estimar nada: é a comparação de 1 trimestre com o mesmo trimestre 12 meses antes."""
    saida = {"peg": None, "crescimento": None, "motivo": ""}
    if lpa_guia is None or lpa_ano_antes is None:
        return {**saida, "motivo": "Sem guidance ou sem o mesmo trimestre do ano anterior"}
    if lpa_ano_antes <= 0:
        return {**saida, "motivo": "Mesmo trimestre do ano anterior com prejuízo: crescimento não se calcula"}
    if lpa_guia <= 0:
        return {**saida, "motivo": "Guidance com prejuízo no trimestre: PEG não se aplica"}
    g = (lpa_guia / lpa_ano_antes - 1) * 100
    saida["crescimento"] = g
    if g <= 0:
        return {**saida, "motivo": "Lucro previsto menor que no mesmo trimestre do ano anterior: PEG não se aplica"}
    if g > PEG_CRESC_MAX:
        vezes = f"{lpa_guia / lpa_ano_antes:.1f}".replace(".", ",")
        return {**saida, "motivo": f"Base muito baixa: o lucro previsto é {vezes}x o do mesmo trimestre do ano anterior, e o crescimento não serve para o PEG"}
    if pl is None or pl <= 0:
        return {**saida, "motivo": "Sem P/L contábil de fonte oficial"}
    return {**saida, "peg": pl / g}


def veredito(peg_futuro: float | None, receita: float | None, status_prejuizo: str,
             lucro_futuro: float | None = None, ciclica: bool = False) -> dict:
    """Cor e frase do modo Lynch.

    `ciclica` (lucro oscilando no período do PEG realizado): PEG baixo pode ser pico de ciclo, então
    nunca fica verde - cai para amarelo com esse motivo.

    Vermelho: PEG > 2, receita caindo, lucro estimado em queda ou prejuízo recorrente.
    Verde:    PEG < 1 e receita crescendo mais de 10%.
    Amarelo:  o resto (PEG entre 1 e 2, ou receita crescendo pouco).
    """
    if status_prejuizo == "recorrente":
        return {"cor": "vermelho", "titulo": "Sem PEG - Lynch não compra empresa sem lucro", "motivo": ""}
    if receita is not None and receita < 0:
        return {"cor": "vermelho", "titulo": "Lynch não compra", "motivo": "Receita caindo."}
    if peg_futuro is None:
        if lucro_futuro is not None and lucro_futuro <= 0:
            return {"cor": "vermelho", "titulo": "Lynch não compra",
                    "motivo": "Os analistas estimam lucro em queda, então não há PEG."}
        return {"cor": "cinza", "titulo": "Sem PEG - Sem estimativa no Yahoo para este ativo", "motivo": ""}
    if peg_futuro > 2:
        return {"cor": "vermelho", "titulo": "Lynch não compra", "motivo": "PEG maior que 2."}
    if peg_futuro < 1 and receita is not None and receita > 10 and ciclica:
        return {"cor": "amarelo", "titulo": "Lynch fica de olho",
                "motivo": "PEG menor que 1, mas o lucro é cíclico: PEG baixo pode ser pico do ciclo."}
    if peg_futuro < 1 and receita is not None and receita > 10:
        return {"cor": "verde", "titulo": "Lynch aprova", "motivo": "PEG menor que 1 e receita crescendo mais de 10%."}
    motivo = "PEG entre 1 e 2." if peg_futuro >= 1 else "PEG menor que 1, mas a receita cresce pouco."
    if receita is None:
        motivo = "PEG calculado, mas sem dado de crescimento da receita."
    return {"cor": "amarelo", "titulo": "Lynch fica de olho", "motivo": motivo}


# ------------------------------------------------------------ preço no modo Lynch: só pela MM200 (ignora a faixa 30/70)
LYNCH_BEM_ABAIXO = -10.0   # abaixo de MM200 -10%: "Bem abaixo da MM200", mostrado à parte
LYNCH_OPORTUNIDADE = 5.0   # oportunidade: MM200 -10% até MM200 +5%
LYNCH_CARO = 15.0          # caro: +15% ou mais acima da MM200


def preco_lynch(preco: float, mm200: float | None, simbolo: str = "R$") -> dict | None:
    """Bem abaixo (< -10%) e Faixa inferior (-10% a +5%) = COMPRAR; Neutro (+5% a +15%); Faixa
    superior (+15% ou mais). `rotulo` sem palavra de julgamento nem verbo de recomendação (mesma
    regra de `utils.signals.decidir_estado` - `codigo` continua interno, só pra cor/classe CSS).
    `texto` descreve o limite da PRÓPRIA zona em que o preço está, mesma regra travada de
    `utils.signals.decidir_estado` ("Faixa inferior até"/"Faixa neutra a partir de"/"Faixa superior
    acima de" - nunca o limite de uma zona diferente da que o preço está)."""
    if not mm200 or mm200 <= 0 or preco is None:
        return None
    dist = round((preco / mm200 - 1) * 100, 2)   # arredonda como na tela (evita 14,9999...)
    ate = mm200 * (1 + LYNCH_OPORTUNIDADE / 100)
    cara = mm200 * (1 + LYNCH_CARO / 100)
    num = lambda v: f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if dist >= LYNCH_CARO:
        codigo, rotulo, zona = "CARO", "Faixa superior", "Faixa superior"
        texto = f"Faixa superior acima de {simbolo} {num(cara)}"
    elif dist > LYNCH_OPORTUNIDADE:
        codigo, rotulo, zona = "AGUARDAR", "Neutro", "Zona neutra"
        texto = f"Faixa neutra a partir de {simbolo} {num(ate)}"
    elif dist >= LYNCH_BEM_ABAIXO:
        codigo, rotulo, zona = "COMPRAR", "Faixa inferior", "Faixa inferior"
        texto = f"Faixa inferior até {simbolo} {num(ate)}"
    else:
        codigo, rotulo, zona = "COMPRAR", "Bem abaixo da MM200", "Bem abaixo da MM200"
        texto = f"Faixa inferior até {simbolo} {num(ate)}"
    return {"codigo": codigo, "rotulo": rotulo, "zona": zona, "dist": dist,
            "bemAbaixoAte": mm200 * (1 + LYNCH_BEM_ABAIXO / 100), "oportunidadeAte": ate,
            "caroAcima": cara, "texto": texto}
