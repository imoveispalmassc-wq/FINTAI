"""Estudo dos 3 módulos (24/12/2026, pedido do usuário): até que etapa cada ação chega, e por quê.

É um funil, nesta ordem: Crescimento (o lucro), Conservador (o preço) e Quantitativo (a queda). Quem não passa numa etapa para nela, e
as seguintes nem são avaliadas: queda nunca é olhada antes do lucro.

Só lê o pacote que a tela já tem (nenhuma busca, nenhuma conta de lucro nova). Filtro de estudo, nunca sinal: cada critério é
True (passa), False (não passa) ou None (sem dado oficial), e sem dado NUNCA conta como passou.

- Conservador: preço na Faixa inferior (até 0,70 × âncora de 1 ano).
- Crescimento (28/12/2026, pedido do usuário, medido em 10 anos): sem prejuízo em 12 meses nem no trimestre; no trimestre, lucro 10% ou mais e
  receita 5% ou mais acima de um ano antes (SEC; na B3, CVM, com o lucro total). Banco e seguradora: só o lucro, 5% ou mais. Se houver P/L
  guidance, ele tem de ser menor que o P/L de 12 meses. O PEG só informa (depende do ano em que a conta começa) e o P/L sozinho não decide.
  Saiu de prejuízo para lucro (24/12/2026, pedido do usuário; B3 e EUA; AXIA3): não há porcentagem sobre um prejuízo, mas o lucro é maior que
  um ano antes, então o mínimo do lucro conta como atingido. A receita e o lucro de 12 meses continuam exigidos.
  Lucro limpo (28/12/2026, pedido do usuário; só B3 por enquanto): o lucro antes do imposto e sem itens pontuais também tem de subir o mínimo
  (`utils.trimestre_cvm.lucro_limpo`). Quem só cresce pelo imposto ou por ganho pontual reprova, com o motivo. Banco
  passa com ressalva: em 6 trimestres (2025 e 2026), 3 das 4 reprovações de banco foram do ITUB4, cujo imposto oscila muito de um tri para outro.
  Salto (lucro do trimestre mais de 300% maior): só um aviso, não muda etapa nem posição.
- Quantitativo, no último pregão fechado: ação E índice na ENTRADA de cada um (28/12/2026, pedido do usuário, medido em 10 anos;
  `tela.quedas_indice.entrada_e_fundo`). Nos EUA a da ação nunca fica acima da Faixa inferior. O fundo só informa.
- B3 (28/12/2026, pedido do usuário, medido em 10 anos): Crescimento, Quantitativo e Dividendos (4% do preço ou mais em 12 meses). Lá a queda de 30%
  costumou vir antes de o lucro piorar, então o Conservador só informa."""
from __future__ import annotations

from utils.formato import num, num_preco
from utils.lista_asia import ACOES as ACOES_ASIA

MODULOS = ("Crescimento", "Conservador", "Quantitativo")
MODULOS_BR = ("Crescimento", "Quantitativo", "Dividendos")       # B3 (28/12/2026, pedido do usuário): o Conservador só informa, no fim
MARCA_DIVIDENDO = 4      # % ao ano, medida em 10 anos nas ações da B3
LUCRO_MINIMO, RECEITA_MINIMA, LUCRO_FINANCEIRA, SALTO = 10, 5, 5, 300      # % do trimestre em um ano (28/12/2026, pedido do usuário)


def brasil(p: dict) -> bool:
    return p.get("codMoeda") == "BRL"


def _f(v: float, casas: int = 2, sinal: bool = False) -> str:
    texto = num(v, casas)
    return f"+{texto}" if sinal and v > 0 and texto.strip("0,") else texto


def conservador(p: dict) -> tuple[bool | None, str]:
    faixa, preco = p.get("conservadorFaixa") or {}, p.get("preco")
    ancora, limite = faixa.get("ancora1a"), faixa.get("oportunidadeAte")
    if not ancora or limite is None or preco is None:
        return None, "sem 1 ano de preços para comparar"      # nem sempre é empresa nova: AZUL3 e RAIZ55 mudaram de escala
    # os nomes e o valor da régua e do gráfico, nunca os múltiplos da âncora (0,70), que são conta interna (25/12/2026, pedido do usuário)
    dist = round((preco / ancora - 1) * 100)
    media = "igual ao preço médio de 1 ano" if not dist else f"{abs(dist)}% {'abaixo' if dist < 0 else 'acima'} do preço médio de 1 ano"
    if preco <= limite:
        return True, f"preço na Faixa inferior (até {num_preco(limite, p.get('codMoeda'))}), {media}"
    zona = "Faixa superior" if preco > (faixa.get("caroAcima") or ancora * 1.30) else "Zona neutra"
    return False, f"preço na {zona}, {media}; a Faixa inferior vai até {num_preco(limite, p.get('codMoeda'))}"


def dividendo_ano(p: dict) -> float | None:
    """Dividendos pagos em 12 meses sobre o preço, em % (antes do imposto): o mesmo DY do Comparativo."""
    pago, preco = p.get("dividendo"), p.get("preco")
    return None if pago is None or not preco else pago / preco * 100


def dividendos(p: dict) -> tuple[bool | None, str]:
    dy = dividendo_ano(p)
    if dy is None:
        return None, "sem os dividendos pagos em 12 meses"
    return dy >= MARCA_DIVIDENDO, f"dividendos de {_f(dy)}% do preço em 12 meses, antes do imposto; precisa de {MARCA_DIVIDENDO}% ou mais"


def modulos(p: dict) -> tuple[str, ...]:
    return MODULOS_BR if brasil(p) else MODULOS


def lucro_minimo(p: dict) -> float:
    return LUCRO_FINANCEIRA if financeira(p) else LUCRO_MINIMO


def financeira(p: dict) -> bool:
    """Banco, corretora ou seguradora: a receita não é comparável à das outras empresas, então só o lucro decide."""
    return bool(p.get("financeira", p.get("semReceita")))


def chega(v: float, minimo: float) -> bool:
    """Compara o número como a tela mostra (1 casa): "10,0%" nunca aparece reprovado por um mínimo de 10%."""
    return round(v, 1) >= minimo


def banco_em_alerta(p: dict) -> bool | None:
    """Banco sem receita oficial: algum fundamento em alerta reprova (pedido do usuário). None nas outras empresas. A inadimplência em alta só
    avisa (`inadimplencia`), então aqui vale só lucro, ROE e dividendo."""
    if not p.get("semReceita") or (p.get("lynch") or {}).get("receitaTrimestre") is not None:
        return None
    quadro = p.get("saude") or p.get("alertaBancario") or {}
    return bool(quadro.get("fundamentosEmAlerta", quadro.get("nivel")))


def pl_guidance(p: dict) -> tuple[float, str] | None:
    """(P/L guidance, marca do ajuste), ou None sem ele ou sem o P/L de 12 meses."""
    card = (p.get("lynch") or {}).get("cardFuturo") or {}
    ajustado = card.get("ajustado") or {}
    guia = card.get("plFuturo") if card.get("plFuturo") is not None else ajustado.get("plFuturo")
    if guia is None or p.get("pl") is None:
        return None
    return guia, "" if card.get("plFuturo") is not None else " sem o ajuste" if ajustado.get("descontado") else " [Ajustado]"


def lucro_limpo(p: dict) -> tuple[bool, str] | None:
    """(passa, número curto) do lucro antes do imposto e sem itens pontuais, contra um ano antes; None sem o dado (a etapa segue sem ele)."""
    x = (p.get("lynch") or {}).get("lucroLimpo")
    if not x:
        return None
    if x["atual"] <= 0:
        return False, "prejuízo"
    if x["pct"] is None:
        return True, "saiu do prejuízo"
    return chega(x["pct"], lucro_minimo(p)), f"{_f(x['pct'], 1, True)}%"


def limpo_reprova(p: dict) -> bool:
    limpo = lucro_limpo(p)
    return limpo is not None and not limpo[0] and not p.get("semReceita")


def salto(p: dict) -> bool:
    lynch = p.get("lynch") or {}
    limpo = (lynch.get("lucroLimpo") or {}).get("pct")
    return (lynch.get("lucroTrimestre") or 0) > SALTO and (limpo is None or limpo > SALTO)      # base fraca por perda pontual não é salto (RENT3)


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
    if (limpo := lucro_limpo(p)) and not limpo[0]:                             # só banco chega aqui: os outros reprovam
        resto = "houve prejuízo" if limpo[1] == "prejuízo" else f"lucro {limpo[1]}"
        if p["lynch"]["lucroLimpo"].get("soImposto"):       # EUA: a etapa usa o lucro POR AÇÃO, que também sobe com recompra de ações
            return f"Antes do imposto, {resto} (mínimo {lucro_minimo(p)}%)"
        return f"Só passa com imposto menor: sem ele, {resto}"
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


def _com_numero(linha: str, prova: dict | None, por_acao: bool) -> str:
    """"Lucro em queda" + os valores que decidiram o alerta: soma dos 2 últimos trimestres contra a dos 2 anteriores (27/12/2026, pedido do
    usuário). Sem os dois valores, só a linha."""
    chave = linha.split()[0]
    if chave == "ROE" and (prova or {}).get("atual") is not None and linha.endswith(")"):
        return linha[:-1].replace(" (", ", ") + " em 12 meses"
    if chave not in ("Lucro", "Dividendo") or "(" in linha or not prova or prova.get("somaAntes") is None or prova.get("somaDepois") is None:
        return linha
    moeda, total = "US$" if por_acao else "R$", chave == "Lucro" and not por_acao
    valor = lambda v: f"{moeda} {_f(v / 1e9 if total else v)}{' bi' if total else ''}"      # noqa: E731
    antes = "nos mesmos 2 de um ano antes" if prova.get("anoAnterior") else "nos 2 anteriores"
    return f"{linha}, {valor(prova['somaDepois'])}{'' if total else ' por ação'} em 2 trimestres, contra {valor(prova['somaAntes'])} {antes}"


def fundamentos(p: dict) -> dict:
    """{"titulo": "Fundamentos em alerta" ou None, "conta": "4 de 4 em alerta", "itens": [...]}: os itens que estão no alerta da tela da ação,
    um por um (27/12/2026, pedido do usuário). Banco da B3 conta 4, com a inadimplência em 1º, e ela aparece mesmo fora do alerta."""
    selo, banco = p.get("seloFundamentos") or {}, p.get("alertaBancario") or {}
    provas = selo.get("prova") or {}
    com_numero = lambda t: _com_numero(t, provas.get({"Lucro": "lucro", "ROE": "roe", "Dividendo": "dividendo"}.get(t.split()[0].strip(":"))), bool(provas.get("lucroPorAcao")))      # noqa: E731
    if not banco.get("inadimplencia"):
        em_alerta = (selo.get("nivel") or 0) >= 2
        return {"titulo": selo.get("titulo") if em_alerta else None, "conta": "em alerta", "itens": [com_numero(m) for m in selo.get("motivos") or []] if em_alerta else []}
    texto = inadimplencia(p)[1].removeprefix("Atenção: ")
    outros = [com_numero(m["linha"]) for m in banco.get("motivos") or [] if m.get("chave") != "inadimplencia" and m.get("linha")]
    em_alta = bool(banco["inadimplencia"].get("emAlerta"))
    total = 4 if banco["inadimplencia"].get("comparavel") else 3
    return {"titulo": banco.get("titulo") if (banco.get("nivel") or 0) >= 2 else None, "conta": f"{len(outros) + em_alta} de {total} em alerta",
            "itens": [texto[:1].upper() + texto[1:], *outros]}


def crescimento(p: dict) -> tuple[bool | None, str]:
    """A regra usa o lucro oficial; quem só passa com ganho pontual, ou é banco com inadimplência em alta, continua passando, com a
    ressalva no motivo e a marca na tabela."""
    if p.get("ticker") in ACOES_ASIA:                       # o app só lê balanço da CVM e da SEC; o lucro do Yahoo não decide
        return None, "o app lê o balanço oficial só de empresas do Brasil e dos EUA"
    passa, motivo = _crescimento(p)
    if passa:
        motivo = ". ".join(t for t in (motivo, so_com_ganho(p), inadimplencia(p)[1]) if t)
    return passa, motivo


def com_ressalva(p: dict, passa: bool | None) -> bool:
    """Atendeu o Crescimento só com ganho pontual, ou é banco com inadimplência em alta. O mesmo selo no Estudo e na aba da ação (30/12/2026)."""
    return passa is True and bool(so_com_ganho(p) or inadimplencia(p)[0])


def _crescimento(p: dict) -> tuple[bool | None, str]:
    # pelo LPA, nunca pelo P/L: com prejuízo o P/L vem vazio (a HAPV3 passava por isso, 24/12/2026)
    if p.get("lpa") is not None and p["lpa"] <= 0:
        return False, f"prejuízo nos últimos 12 meses (lucro por ação {_f(p['lpa'])})"
    lynch = p.get("lynch") or {}
    peg = (lynch.get("pegRealizado") or {}).get("peg")
    fim = "" if peg is None else f"; PEG {_f(peg)} só informa"
    lucro, receita, so_lucro = lynch.get("lucroTrimestre"), lynch.get("receitaTrimestre"), financeira(p)
    if lynch.get("trimestrePrejuizo"):
        return False, "prejuízo no último trimestre" + fim
    voltou = lucro is None and bool(lynch.get("saiuDePrejuizo"))
    baixo = lucro is not None and not chega(lucro, lucro_minimo(p))      # já reprova, mesmo sem a receita
    if (lucro is None and not voltou) or (receita is None and not so_lucro and not baixo):
        return None, (lynch.get("trimestreMotivo") or "sem lucro e receita oficiais do mesmo trimestre do ano anterior") + fim
    nome, minimo = "lucro" if lynch.get("trimestreRotulo") or so_lucro else "lucro por ação", lucro_minimo(p)
    texto = "no trimestre, " + ("saiu de prejuízo para lucro" if voltou else f"{nome} {_f(lucro, 1, True)}% (mínimo {minimo}%)")
    passa = not baixo
    if not so_lucro and receita is not None:
        texto += f" e receita {_f(receita, 1, True)}% (mínimo {RECEITA_MINIMA}%)"
        passa = passa and chega(receita, RECEITA_MINIMA)
    texto += " em um ano"
    if limpo := lucro_limpo(p):
        itens = "" if lynch["lucroLimpo"].get("soImposto") else " e sem itens pontuais"        # EUA: os itens pontuais não são lidos
        texto += f"; lucro limpo, antes do imposto{itens}: {limpo[1]}"
        passa = passa and not limpo_reprova(p)
    if (alerta := banco_em_alerta(p)) is not None:
        texto += "; " + ("fundamentos em alerta" if alerta else "nenhum fundamento em alerta")
        passa = passa and not alerta
    if guia := pl_guidance(p):
        texto += f"; P/L guidance{guia[1]} {_f(guia[0])} x P/L {_f(p['pl'])}"
        passa = passa and guia[0] < p["pl"]
    if passa and p.get("lpa") is None and not (lynch.get("lucro12mEmpresa") or 0) > 0:      # sem o lucro de 12 meses não dá para saber se ela tem prejuízo (HAPV3 com o Yahoo fora do ar)
        return None, texto + "; falta o lucro de 12 meses"
    return passa, texto + fim


def entrada(p: dict) -> dict | None:
    """{"acao" | "indice": {"hoje", "entrada", "fundo", "antes", "tocou"}}, ou None sem as mínimas."""
    m = p.get("minimas") or {}
    if not m.get("entrada"):
        return None
    lados, limite = {k: {"hoje": m[k]["hoje"], **m["entrada"][k]} for k in ("acao", "indice")}, (p.get("conservadorFaixa") or {}).get("oportunidadeAte")
    if limite is not None and not m.get("semLimite"):
        lados["acao"]["entrada"] = min(lados["acao"]["entrada"], limite)
    return {k: {**x, "tocou": x["hoje"] <= x["entrada"]} for k, x in lados.items()}


def pouco_historico(p: dict) -> str | None:
    """Ação com menos de 12 meses de pregões (AZUL3, código novo desde 10/02/2026): desde quando ela tem preço."""
    curto = ((p.get("faixas") or {}).get("1a") or {}).get("curto") or ""
    return f"menos de 12 meses de pregões, {curto}" if not p.get("minimas") and curto.startswith("desde ") else None


def quantitativo(p: dict) -> tuple[bool | None, str]:
    m, nome = p.get("minimas"), p.get("indiceGrafico") or "índice"
    if not m:
        return None, pouco_historico(p) or "sem 12 meses de pregões ou sem o índice para comparar"
    e = entrada(p)
    if brasil(p) and not e:
        return None, "sem a entrada da ação e do índice"
    if e:
        return e["acao"]["tocou"] and e["indice"]["tocou"], (f"no fechamento de {m['data']}: " + "; ".join(
            f"{n} {_f(x['hoje'])}, entrada {_f(x['entrada'])}" for n, x in (("ação", e["acao"]), (nome, e["indice"]))) + "; precisa dos dois na entrada")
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
    if modulo == "Dividendos":
        return f"dividendo {_f(dividendo_ano(p), 1)}% → {MARCA_DIVIDENDO}%"
    if modulo == "Quantitativo":
        m = p["minimas"]
        e = entrada(p)
        acao, indice = (None if x["tocou"] else _ate(x["hoje"], x["entrada"]) for x in e.values()) if e else (
            None if x["abaixo"] else _ate(x["hoje"], x["media"]) for x in (m["acao"], m["indice"]))
        return f"cair {acao}, índice {indice}" if acao and indice else f"preço cair {acao}" if acao else f"índice cair {indice}"
    lynch = p.get("lynch") or {}
    lucro, receita, minimo = lynch.get("lucroTrimestre"), lynch.get("receitaTrimestre"), lucro_minimo(p)
    if p.get("lpa") is not None and p["lpa"] <= 0:
        return "prejuízo 12m"
    if lynch.get("trimestrePrejuizo"):
        return "prejuízo no tri."
    if lucro is not None and not chega(lucro, minimo):
        return f"lucro caiu {_f(-lucro, 1)}%" if lucro <= -0.05 else f"lucro {_f(lucro, 1, True)}% → {minimo}%"
    if receita is not None and not financeira(p) and not chega(receita, RECEITA_MINIMA):
        return f"receita caiu {_f(-receita, 1)}%" if receita <= -0.05 else f"receita {_f(receita, 1, True)}% → {RECEITA_MINIMA}%"
    if limpo_reprova(p):
        limpo = lucro_limpo(p)
        return "prejuízo sem extras" if limpo[1] == "prejuízo" else f"lucro limpo {limpo[1]} → {minimo}%"
    return "fundamentos" if banco_em_alerta(p) else "P/L guidance"


def forca(p: dict) -> dict | None:
    """Ação contra o índice (26/12/2026, pedido do usuário; antes era a variação de 12 meses de cada um): a distância da ação até a média das
    12 mínimas dela menos a do índice até a dele, em pontos. Os mesmos números do Quantitativo. Só informa, não conta como etapa."""
    m, nome = p.get("minimas"), p.get("indiceGrafico") or "índice"
    if not m:
        return None
    a, i = m["acao"]["dist"], m["indice"]["dist"]
    dif = round(a - i, 1) + 0.0
    return {"dif": dif, "acao": a, "indice": i, "nome": nome, "data": m["data"]}


REGRAS = {"Crescimento": crescimento, "Conservador": conservador, "Quantitativo": quantitativo, "Dividendos": dividendos}


def avaliar(p: dict) -> dict:
    """{"passa": etapas passadas em sequência, "salto": aviso de lucro que saltou, "falta": o que falta na etapa em que parou ou None, "criterios": [{"modulo", "avaliado", "passa", "motivo"}], "alerta": título do selo de
    fundamentos ou None}. Sem dado também para o funil."""
    criterios, parou, resta = [], None, None
    for modulo in modulos(p):
        passa, motivo = REGRAS[modulo](p) if parou is None else (None, f"parou no {parou}")
        criterios.append({"modulo": modulo, "avaliado": parou is None, "passa": passa, "motivo": motivo})
        if parou is None and passa is not True:
            parou, resta = modulo, falta(p, modulo, passa)
    quadro = fundamentos(p)
    return {"passa": sum(c["passa"] is True for c in criterios), "brasil": brasil(p), "fora": p.get("ticker") in ACOES_ASIA, "sem_dado": criterios[0]["passa"] is None, "ressalva": com_ressalva(p, criterios[0]["passa"]), "salto": criterios[0]["passa"] is True and salto(p), "falta": resta, "criterios": criterios, "alerta": quadro["titulo"], "fundamentos": quadro,
            "forca": forca(p)}


def dados_de_ordem(p: dict, a: dict) -> dict:
    """O que `ordenar` precisa de cada ação. "cresce": alta da receita do trimestre em um ano (banco e seguradora: do lucro). "pl": o real,
    sem o ganho extra do lucro, quando existe (29/12/2026, pedido do usuário); se sem o extra não sobra lucro, fica sem P/L."""
    lynch = p.get("lynch") or {}
    return {"antes": (-a["passa"], bool(a["ressalva"]), bool(a["alerta"]), a["falta"] == "sem dado"), "brasil": brasil(p),
            "cresce": lynch.get("lucroTrimestre" if financeira(p) else "receitaTrimestre"), "pl": (p.get("plLimpo") or {"pl": p.get("pl")})["pl"], "dy": dividendo_ano(p)}


def ordenar(acoes: dict[str, dict]) -> list[str]:
    """Ordem das Listas FINTAI e do toque em "Ticker" no Comparativo (28/12/2026, pedido do usuário, medida em 10 anos): mais etapas, sem
    ressalva, fora de alerta e com dado. No empate, EUA: quem mais cresceu em receita; Brasil: a média de duas posições, a da receita
    comparada ao P/L e a dos dividendos. A posição é entre as ações do mesmo país; sem o dado, a última."""
    def posicoes(valores: dict[str, float | None]) -> dict[str, int]:
        return {t: len(valores) if v is None else 1 + sum(x is not None and x > v for x in valores.values()) for t, v in valores.items()}
    empate = {}
    for br in (False, True):
        pais = {t: x for t, x in acoes.items() if x["brasil"] is br}
        cresce = {t: None if x["cresce"] is None or (br and not (x["pl"] or 0) > 0) else x["cresce"] / x["pl"] if br else x["cresce"] for t, x in pais.items()}
        contas = [posicoes(cresce)] + ([posicoes({t: x["dy"] for t, x in pais.items()})] if br else [])
        empate |= {t: sum(c[t] for c in contas) / len(contas) / len(pais) for t in pais}
    return sorted(acoes, key=lambda t: (acoes[t]["antes"], empate[t], t))


def etapas(p: dict) -> dict:
    """Linha no topo de cada aba da ação: a etapa, o resultado da regra DELA (a mesma do Estudo) e, se o funil já tinha parado antes,
    onde. {modo da tela: {"n", "modulo", "estado": "sim" | "ressalva" | "nao" | "sem", "motivo", "parou": texto ou None}}. "n" None: fora do funil, só
    informa (o Conservador na B3; as abas de preço na Ásia). Os dividendos não têm aba: a etapa deles aparece só no Estudo."""
    saida, parou, asia = {}, None, p.get("ticker") in ACOES_ASIA
    modos, ordem = {"Crescimento": "lynch", "Conservador": "graham", "Quantitativo": "simons"}, modulos(p)
    for modulo in dict.fromkeys((*ordem, *MODULOS)):
        modo, n = modos.get(modulo), ordem.index(modulo) + 1 if modulo in ordem else None
        if modo is None:
            continue
        if asia and modulo != "Crescimento":   # o Estudo não avalia: "Não atendida" parecia reprovação (29/12/2026)
            n = None
        passa, motivo = REGRAS[modulo](p)
        m = p.get("minimas")
        if modo == "simons" and m:             # curto: os números completos estão no card do preço, logo abaixo
            lado = lambda x: f"{_f(abs(x['dist']), 1)}% {'abaixo' if x['abaixo'] else 'acima'}"      # noqa: E731
            motivo = f"ação {lado(m['acao'])} e {p.get('indiceGrafico') or 'índice'} {lado(m['indice'])} da média das mínimas (precisa dos dois abaixo)"
            if e := entrada(p):
                lado = lambda x: "tocou a entrada" if x["tocou"] else f"falta cair {_ate(x['hoje'], x['entrada'])} até a entrada"      # noqa: E731
                motivo = f"ação: {lado(e['acao'])}; {p.get('indiceGrafico') or 'índice'}: {lado(e['indice'])} (precisa dos dois)"
        saida[modo] = {"n": n, "modulo": modulo, "estado": "ressalva" if modulo == "Crescimento" and com_ressalva(p, passa) else {True: "sim", False: "nao", None: "sem"}[passa],
                       "motivo": motivo[:1].upper() + motivo[1:],
                       "parou": "O Estudo não avalia esta ação: falta o balanço oficial." if asia and modulo != "Crescimento" else f"No Estudo, a ação parou na etapa {parou[0]} ({parou[1]})." if parou and n else None}
        if n and parou is None and passa is not True:
            parou = (n, modulo)
    return saida


def titulo(a: dict) -> str:
    if a.get("fora"):                      # Ásia: "0 de 3" parecia reprovação (29/12/2026)
        return "Só preço, sem avaliação"
    return ("Sem dado para avaliar" if a.get("sem_dado") else f"{a['passa']} de 3 etapas") + (f" · {a['alerta']}" if a["alerta"] else "")
