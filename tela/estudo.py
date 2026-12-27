"""Estudo dos 3 módulos (24/12/2026, pedido do usuário): até que etapa cada ação chega, e por quê.

É um funil, nesta ordem: Crescimento (o lucro), Conservador (o preço) e Quantitativo (a queda). Quem não passa numa etapa para nela, e
as seguintes nem são avaliadas: queda nunca é olhada antes do lucro.

Só lê o pacote que a tela já tem (nenhuma busca, nenhuma conta de lucro nova). Filtro de estudo, nunca sinal: cada critério é
True (passa), False (não passa) ou None (sem dado oficial), e sem dado NUNCA conta como passou.

- Conservador: preço na Faixa inferior (até 0,70 × âncora de 1 ano).
- Crescimento: com PEG oficial, PEG < 1 e lucro do último trimestre sem queda em um ano (o PEG usa anos fechados e não vê a queda
  recente; VIVA3, 24/12/2026). Sem PEG: lucro por ação E receita do trimestre maiores que os de um ano antes (SEC; na B3, CVM,
  com o lucro total) e, se houver P/L guidance, ele tem de ser menor que o P/L de 12 meses. O P/L sozinho não decide (não é justo entre setores).
  Lucro oscilante (24/12/2026, pedido do usuário): se na janela do PEG o lucro anual caiu 20% ou mais, ou houve ano de prejuízo, o PEG
  depende do ano em que a conta começa (PETR4). Ele só informa, e quem decide é o trimestre, como nas ações sem PEG.
  Saiu de prejuízo para lucro (24/12/2026, pedido do usuário; B3 e EUA; AXIA3): não há porcentagem sobre um prejuízo, mas o lucro é maior que
  um ano antes, então conta como alta. A receita e o lucro de 12 meses continuam exigidos (USIM5: a receita caiu, não passa).
- Quantitativo: ação E índice abaixo da média das 12 mínimas mensais de cada um (`tela.quedas_indice.media_dos_extremos`), no último
  pregão fechado."""
from __future__ import annotations

from utils.formato import num

MODULOS = ("Crescimento", "Conservador", "Quantitativo")


def _f(v: float, casas: int = 2, sinal: bool = False) -> str:
    texto = num(v, casas)
    return f"+{texto}" if sinal and v > 0 and texto.strip("0,") else texto


def conservador(p: dict) -> tuple[bool | None, str]:
    faixa, preco = p.get("conservadorFaixa") or {}, p.get("preco")
    ancora, limite = faixa.get("ancora1a"), faixa.get("oportunidadeAte")
    if not ancora or limite is None or preco is None:
        return None, "sem 1 ano de histórico de preço"
    # os nomes e o valor da régua e do gráfico, nunca os múltiplos da âncora (0,70), que são conta interna (25/12/2026, pedido do usuário)
    dist = round((preco / ancora - 1) * 100)
    media = "igual ao preço médio de 1 ano" if not dist else f"{abs(dist)}% {'abaixo' if dist < 0 else 'acima'} do preço médio de 1 ano"
    if preco <= limite:
        return True, f"preço na Faixa inferior (até {_f(limite)}), {media}"
    zona = "Faixa superior" if preco > (faixa.get("caroAcima") or ancora * 1.30) else "Zona neutra"
    return False, f"preço na {zona}, {media}; a Faixa inferior vai até {_f(limite)}"


def _peg_que_decide(lynch: dict) -> float | None:
    """O PEG, ou None se ele não existe ou se o lucro oscilou no período (`utils.lynch.peg_realizado`, `oscilou`)."""
    real = lynch.get("pegRealizado") or {}
    return None if real.get("oscilou") else real.get("peg")


def queda_sem_ganho(p: dict) -> float | None:
    """Queda (%) do lucro do trimestre em um ano sem os ganhos pontuais, dita pela própria empresa (24/12/2026, PSSA3), ou None."""
    v = next((a["variacaoSemGanho"] for a in p.get("avisosLucro") or [] if a.get("variacaoSemGanho") is not None), None)
    return -v if v is not None and v <= -0.05 else None


def so_com_ganho(p: dict) -> str:
    """Ressalva de quem só passa por ganho pontual no lucro do último trimestre; vazio se não é o caso."""
    if any(a.get("operacaoPrejuizo") for a in p.get("avisosLucro") or []):      # IONQ, 24/12/2026
        return "Só passa com ganho pontual: a operação da empresa teve prejuízo no trimestre"
    imposto = next((a["variacaoAntesImposto"] for a in p.get("avisosLucro") or [] if a.get("variacaoAntesImposto") is not None), 0)
    if imposto <= -0.05:                                                       # PANW, 24/12/2026
        return f"Só passa com benefício de imposto: antes do imposto, o lucro do trimestre caiu {num(-imposto, 0)}% em um ano"
    queda = queda_sem_ganho(p)
    return "" if queda is None else f"Só passa com os ganhos pontuais: sem eles, a empresa informa lucro {num(queda, 0)}% menor em um ano"


def inadimplencia(p: dict) -> tuple[bool, str]:
    """(está em alta, texto) do banco; (False, "") para as outras empresas. "Em alta" é a mesma regra do alerta da tela
    (`tela.alerta_fundamentos`). Só avisa, nunca tira a ação da etapa (26/12/2026, pedido do usuário): poucos bancos têm a série oficial."""
    m = (p.get("alertaBancario") or {}).get("inadimplencia")
    if not m:                                  # corretora e gestora também vêm sem receita, mas não são banco (HOOD, 26/12/2026)
        return False, ""
    pontos = m.get("pontos") or []
    if not m.get("comparavel") or not pontos:
        if p.get("sedeEua"):                   # JPM e WFC não publicam atraso de 90 dias sobre a carteira total (SEC, 26/12/2026)
            return False, "Sem inadimplência comparável à dos bancos brasileiros"
        return False, "Sem inadimplência oficial de 4 trimestres para comparar"
    antes, hoje = pontos[0], pontos[-1]
    numeros = f"{_f(hoje['valor'])}% no {hoje['label']}, contra {_f(antes['valor'])}% no {antes['label']}"
    if m["emAlerta"]:
        return True, f"Atenção: inadimplência em alta, {numeros}"
    return False, f"Inadimplência {'em queda' if ' em queda' in (m.get('linha') or '') else 'estável'}, {numeros}"


def fundamentos(p: dict) -> dict:
    """{"titulo": "Fundamentos em alerta" ou None, "conta": "4 de 4 em alerta", "itens": [...]}: os itens que estão no alerta da tela da ação,
    um por um (27/12/2026, pedido do usuário). Banco da B3 conta 4, com a inadimplência em 1º, e ela aparece mesmo fora do alerta."""
    selo, banco = p.get("seloFundamentos") or {}, p.get("alertaBancario") or {}
    if not banco.get("inadimplencia"):
        em_alerta = (selo.get("nivel") or 0) >= 2
        return {"titulo": selo.get("titulo") if em_alerta else None, "conta": "em alerta", "itens": list(selo.get("motivos") or []) if em_alerta else []}
    texto = inadimplencia(p)[1].removeprefix("Atenção: ")
    outros = [m["linha"] for m in banco.get("motivos") or [] if m.get("chave") != "inadimplencia" and m.get("linha")]
    em_alta = bool(banco["inadimplencia"].get("emAlerta"))
    total = 4 if banco["inadimplencia"].get("comparavel") else 3
    return {"titulo": banco.get("titulo") if (banco.get("nivel") or 0) >= 2 else None, "conta": f"{len(outros) + em_alta} de {total} em alerta",
            "itens": [texto[:1].upper() + texto[1:], *outros]}


def crescimento(p: dict) -> tuple[bool | None, str]:
    """A regra usa o lucro oficial; quem só passa com ganho pontual, ou é banco com inadimplência em alta, continua passando, com a
    ressalva no motivo e a marca na tabela."""
    passa, motivo = _crescimento(p)
    if passa:
        motivo = ". ".join(t for t in (motivo, so_com_ganho(p), inadimplencia(p)[1]) if t)
    return passa, motivo


def _crescimento(p: dict) -> tuple[bool | None, str]:
    # pelo LPA, nunca pelo P/L: com prejuízo o P/L vem vazio (a HAPV3 passava por isso, 24/12/2026)
    if p.get("lpa") is not None and p["lpa"] <= 0:
        return False, f"prejuízo nos últimos 12 meses (lucro por ação {_f(p['lpa'])})"
    lynch = p.get("lynch") or {}
    real = lynch.get("pegRealizado") or {}
    if _peg_que_decide(lynch) is not None:
        aviso = "; atenção: " + real["avisos"][0][:1].lower() + real["avisos"][0][1:] if real.get("avisos") else ""
        texto, tri = f"PEG {_f(real['peg'])} (limite 1,00)", lynch.get("lucroTrimestre")
        if real["peg"] >= 1:
            return False, texto + aviso
        if lynch.get("trimestrePrejuizo"):
            return False, texto + ", mas prejuízo no último trimestre" + aviso
        if tri is None and lynch.get("saiuDePrejuizo"):
            return True, texto + " e, no trimestre, saiu de prejuízo para lucro em um ano" + aviso
        if tri is None:
            return True, texto + "; sem o lucro do trimestre para conferir" + aviso
        if tri <= -0.05:                       # menos que isso é "igual a um ano antes", como no quadro de fundamentos
            return False, texto + f", mas o lucro do trimestre caiu {_f(-tri, 1)}% em um ano" + aviso
        return True, texto + (f" e lucro do trimestre {_f(tri, 1, True)}% em um ano" if tri >= 0.05 else " e lucro do trimestre igual ao de um ano antes") + aviso
    sem = "sem PEG" if real.get("peg") is None else f"PEG {_f(real['peg'])} não decide ({real['oscilou']})"
    lucro, receita, pl = lynch.get("lucroTrimestre"), lynch.get("receitaTrimestre"), p.get("pl")
    if lynch.get("trimestrePrejuizo"):
        return False, sem + "; prejuízo no último trimestre"
    voltou = lucro is None and bool(lynch.get("saiuDePrejuizo"))
    if lucro is not None and receita is None and p.get("semReceita"):
        # banco não divulga receita como as outras: lucro maior que um ano antes e nenhum fundamento em alerta (pedido do usuário)
        # no alerta bancário a inadimplência em alta conta (25/12/2026); aqui ela só avisa (`inadimplencia`), então lê só lucro, ROE e dividendo
        quadro = p.get("saude") or p.get("alertaBancario") or {}
        alerta = quadro.get("fundamentosEmAlerta", quadro.get("nivel"))
        texto = f"{sem}; banco: lucro {_f(lucro, 1, True)}% em um ano e " + ("fundamentos em alerta" if alerta else "nenhum fundamento em alerta")
        return (lucro > 0 and not alerta) if p.get("lpa") is not None else None, texto
    if (lucro is None and not voltou) or receita is None:
        return None, sem + "; " + (lynch.get("trimestreMotivo") or "sem lucro e receita oficiais do mesmo trimestre do ano anterior")
    nome = "lucro" if lynch.get("trimestreRotulo") else "lucro por ação"
    texto = f"{sem}; no trimestre, " + ("saiu de prejuízo para lucro" if voltou else f"{nome} {_f(lucro, 1, True)}%") + f" e receita {_f(receita, 1, True)}% em um ano"
    card = lynch.get("cardFuturo") or {}
    ajustado = card.get("ajustado") or {}
    guia = card.get("plFuturo") if card.get("plFuturo") is not None else ajustado.get("plFuturo")
    passa = (voltou or lucro > 0) and receita > 0
    if guia is not None and pl is not None:
        marca = "" if card.get("plFuturo") is not None else " sem o ajuste" if ajustado.get("descontado") else " [Ajustado]"
        texto += f"; P/L guidance{marca} {_f(guia)} x P/L {_f(pl)}"
        passa = passa and guia < pl
    if passa and p.get("lpa") is None:      # sem o lucro de 12 meses não dá para saber se ela tem prejuízo (HAPV3 com o Yahoo fora do ar)
        return None, texto + "; falta o lucro de 12 meses"
    return passa, texto


def quantitativo(p: dict) -> tuple[bool | None, str]:
    m, nome = p.get("minimas"), p.get("indiceGrafico") or "índice"
    if not m:
        return None, "sem 12 meses de pregões ou sem o índice para comparar"
    def lado(x):
        return f"{_f(abs(x['dist']), 1)}% {'abaixo' if x['abaixo'] else 'acima'} ({_f(x['hoje'])} x {_f(x['media'])})"
    return m["fecha"], (f"média das mínimas de 12 meses, no fechamento de {m['data']}: ação {lado(m['acao'])}; "
                        f"{nome} {lado(m['indice'])}; precisa dos dois abaixo")


def _ate(hoje: float, alvo: float) -> str:
    """Queda que levaria `hoje` até `alvo` (os dois critérios de preço pedem valor menor)."""
    v = (1 - alvo / hoje) * 100
    return f"{_f(v, 1)}%" if v >= 0.05 else "menos de 0,1%"


def falta(p: dict, modulo: str, passa: bool | None) -> str:
    """O que falta na etapa em que a ação parou (auditoria, 24/12/2026), curto, para a tabela. Só distância ou o dado que reprovou, com
    os mesmos números da regra; nunca previsão. "cair" = o que falta; "caiu" = o que reprovou."""
    if passa is None:
        return "sem dado"
    if modulo == "Conservador":
        return "preço cair " + _ate(p["preco"], p["conservadorFaixa"]["oportunidadeAte"])
    if modulo == "Quantitativo":
        m = p["minimas"]
        acao, indice = (None if x["abaixo"] else _ate(x["hoje"], x["media"]) for x in (m["acao"], m["indice"]))
        return f"cair {acao}, índice {indice}" if acao and indice else f"preço cair {acao}" if acao else f"índice cair {indice}"
    lynch = p.get("lynch") or {}
    peg, lucro, receita = _peg_que_decide(lynch), lynch.get("lucroTrimestre"), lynch.get("receitaTrimestre")
    if p.get("lpa") is not None and p["lpa"] <= 0:
        return "prejuízo 12m"
    if peg is not None and peg >= 1:
        return f"PEG {_f(peg)} → 1"
    if lynch.get("trimestrePrejuizo"):
        return "prejuízo no tri."
    if lucro is not None and lucro <= 0:
        return f"lucro caiu {_f(-lucro, 1)}%" if lucro <= -0.05 else "lucro não cresceu"
    if peg is None and p.get("semReceita") and receita is None:
        return "fundamentos"
    if peg is None and receita is not None and receita <= 0:
        return f"receita caiu {_f(-receita, 1)}%" if receita <= -0.05 else "receita não cresceu"
    return "P/L guidance"


def forca(p: dict) -> dict | None:
    """Ação contra o índice (26/12/2026, pedido do usuário; antes era a variação de 12 meses de cada um): a distância da ação até a média das
    12 mínimas dela menos a do índice até a dele, em pontos. Os mesmos números do Quantitativo. Só informa, não conta como etapa."""
    m, nome = p.get("minimas"), p.get("indiceGrafico") or "índice"
    if not m:
        return None
    a, i = m["acao"]["dist"], m["indice"]["dist"]
    dif = round(a - i, 1) + 0.0
    # o leitor não sabe que a média é conta do app: cada passo numa linha (27/12/2026, pedido do usuário)
    onde = lambda x, dono: (f"está {_f(abs(x), 1)}% {'acima' if x > 0 else 'abaixo'} da" if round(x, 1) else "está na") + f" média {dono}"      # noqa: E731
    quanto = f"{_f(abs(dif), 1)} {'ponto' if abs(dif) < 2 else 'pontos'}"
    return {"dif": dif, "acao": a, "indice": i, "nome": nome, "titulo": f"Comparação com o {nome}: só informa, não conta nas etapas",
            "itens": [f"A ação {onde(a, 'dela')}", f"O {nome} {onde(i, 'dele')}",
                      f"Resultado: a ação está {quanto} {'acima' if dif > 0 else 'abaixo'} do {nome}" if dif else f"Resultado: a ação está igual ao {nome}",
                      f"Essa média é uma conta do app: junta 12 preços baixos, um de cada mês, dos últimos 12 meses. Fechamento de {m['data']}"]}


def avaliar(p: dict) -> dict:
    """{"passa": etapas passadas em sequência, "falta": o que falta na etapa em que parou ou None, "criterios": [{"modulo", "avaliado", "passa", "motivo"}], "alerta": título do selo de
    fundamentos ou None}. Sem dado também para o funil."""
    criterios, parou, resta = [], None, None
    for modulo, regra in zip(MODULOS, (crescimento, conservador, quantitativo)):
        passa, motivo = regra(p) if parou is None else (None, f"parou no {parou}")
        criterios.append({"modulo": modulo, "avaliado": parou is None, "passa": passa, "motivo": motivo})
        if parou is None and passa is not True:
            parou, resta = modulo, falta(p, modulo, passa)
    quadro = fundamentos(p)
    return {"passa": sum(c["passa"] is True for c in criterios), "ressalva": criterios[0]["passa"] is True and (bool(so_com_ganho(p)) or inadimplencia(p)[0]), "falta": resta, "criterios": criterios, "alerta": quadro["titulo"], "fundamentos": quadro,
            "forca": forca(p)}


def etapas(p: dict) -> dict:
    """Linha no topo de cada aba da ação: a etapa, o resultado da regra DELA (a mesma do Estudo) e, se o funil já tinha parado antes,
    onde. {modo da tela: {"n", "modulo", "estado": "sim" | "nao" | "sem", "motivo", "parou": texto ou None}}."""
    saida, parou = {}, None
    for n, (modo, modulo, regra) in enumerate(zip(("lynch", "graham", "simons"), MODULOS, (crescimento, conservador, quantitativo)), 1):
        passa, motivo = regra(p)
        m = p.get("minimas")
        if modo == "simons" and m:             # curto: os números completos estão no card do preço, logo abaixo
            lado = lambda x: f"{_f(abs(x['dist']), 1)}% {'abaixo' if x['abaixo'] else 'acima'}"      # noqa: E731
            motivo = f"ação {lado(m['acao'])} e {p.get('indiceGrafico') or 'índice'} {lado(m['indice'])} da média das mínimas (precisa dos dois abaixo)"
        com = m.get("comDividendos") if modo == "simons" and m else None
        saida[modo] = {"n": n, "modulo": modulo, "estado": {True: "sim", False: "nao", None: "sem"}[passa],
                       "motivo": motivo[:1].upper() + motivo[1:],
                       "nota": com and f"Com os dividendos, a ação está {f'{_f(com['dist'], 1)}% acima da' if com['dist'] else 'na'} média.",
                       "parou": f"No Estudo, a ação parou na etapa {parou[0]} ({parou[1]})." if parou else None}
        if parou is None and passa is not True:
            parou = (n, modulo)
    return saida


def ordenar(avaliados: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """Das que chegam mais longe para as que param antes; na mesma etapa, "sem dado" por último."""
    return sorted(avaliados, key=lambda x: (-x[1]["passa"], any(c["avaliado"] and c["passa"] is None for c in x[1]["criterios"])))


def falta_cair(a: dict) -> str:
    """Quem precisa cair, quanto e para qual módulo: "Preço 4,2% · Conservador", "Índice 4,8% · Quantitativo". Quem parou no
    Crescimento não depende de queda: "–"; o número que reprovou fica no motivo. Passou nas 3: "Nada"."""
    if a["falta"] == "sem dado":
        return "Sem dado"
    parou = next((c["modulo"] for c in a["criterios"] if c["avaliado"] and c["passa"] is not True), None)
    if parou is None:
        return "Nada"
    if parou == MODULOS[0]:
        return "–"
    if a["falta"].startswith("cair "):         # Quantitativo com a ação e o índice acima: os dois números ficam no motivo
        return f"Preço e índice · {parou}"
    quem, quanto = a["falta"].split(" cair ")
    return f"{quem.capitalize()} {quanto.replace('menos de 0,1%', '< 0,1%')} · {parou}"


def linhas_da_tabela(avaliados: list[tuple[str, dict]]) -> list[dict]:
    """1 = passa, 0,5 = passa com ressalva (ganho pontual ou inadimplência em alta), 0 = não passa, -1 = sem dado, -2 = não avaliado (números, para a coluna ordenar; a tela troca por ✓, ✕, ? e –)."""
    return [{"Ticker": t, "Passa em": a["passa"], "Falta cair": falta_cair(a), "Ação x índice": (a.get("forca") or {}).get("dif"), "_alerta": bool(a["alerta"]),
             **{c["modulo"]: -2 if not c["avaliado"] else -1 if c["passa"] is None else 0.5 if a.get("ressalva") and c["modulo"] == "Crescimento" else int(c["passa"])
                for c in a["criterios"]}} for t, a in avaliados]


def motivos(avaliados: list[tuple[str, dict]]) -> list[tuple[str, str]]:
    """(título, texto em markdown) com o motivo de cada critério, por ação."""
    marca = {True: ":material/check_circle: **Passa**", False: ":material/cancel: Não passa", None: ":material/help: Sem dado"}
    saida = []
    for ticker, a in avaliados:
        linhas = [f"- {marca[c['passa']] if c['avaliado'] else ':material/remove: Não avaliado'} · {c['modulo']}: {c['motivo'].replace('[', chr(92) + '[')}" for c in a["criterios"]]
        f = a.get("fundamentos") or {}
        itens = [i for i in f.get("itens") or [] if i.lower() not in a["criterios"][0]["motivo"].lower()]       # quem passa já traz a inadimplência na 1ª linha
        if itens:
            linhas += [f"- {':material/warning:' if a['alerta'] else ':material/info:'} Fundamentos: {f['conta']}", *(f"    - {i}" for i in itens)]
        if a.get("forca"):
            linhas += [f"- :material/info: {a['forca']['titulo']}", *(f"    - {i}" for i in a["forca"]["itens"])]
        titulo = f"{ticker.removesuffix('.SA')} · {a['passa']} de 3" + (f" · {a['alerta']}" if a["alerta"] else "")
        saida.append((titulo, "\n".join(linhas).replace("$", "\\$")))
    return saida
