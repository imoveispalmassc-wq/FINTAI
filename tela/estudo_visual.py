"""Quadro visual do Estudo (27/12/2026, pedido do usuário: "muito texto, precisava ser mais visual para leigo").

Mostra as 3 etapas em linha do tempo, com o número que decidiu cada uma, os fundamentos e a comparação com o índice. Nenhuma conta nova: os
números são os de `tela.estudo`. Etapa não atendida diz que não segue para as próximas; ressalva do lucro, salto e falta de dado aparecem
em uma linha curta na própria etapa."""
from __future__ import annotations

import re
from html import escape

from tela.estudo import (
    MARCA_DIVIDENDO, MODULOS, RECEITA_MINIMA, _ate, _f, avaliar, banco_em_alerta, brasil, chega,
    dividendo_ano, entrada, financeira, forca, inadimplencia, limpo_reprova, lucro_limpo, lucro_minimo,
    pl_guidance, pouco_historico, salto, so_com_ganho, titulo,
)
from utils.formato import casas_do_preco, num_preco
from utils.lista_asia import nome as nome_na_lista


def _quadro(rotulo: str, valor: str, ok: bool | None = None, nota: str = "") -> dict:
    return {"rotulo": rotulo, "valor": valor, "ok": ok, "nota": nota}


def _seta(v: float, casas: int = 1) -> str:
    texto = _f(abs(v), casas)
    return f"{'' if not texto.strip('0,') else '↑ ' if v > 0 else '↓ '}{texto}%"


def cotacao(p: dict) -> str:
    """Preço, variação do dia, índice e pré/after no topo do quadro: os mesmos números do cabeçalho das outras abas (`tela/detalhe.js`)."""
    if p.get("preco") is None:
        return ""
    def variacao(v: float) -> str:
        texto = _f(abs(v))
        sinal = "" if not texto.strip("0,") else "+" if v > 0 else "-"
        return f"<span class='{'sobe' if v >= 0 else 'cai'}'>{'▲' if v >= 0 else '▼'} {sinal}{texto}%</span>"
    var, fora, ind = p.get("varDia"), p.get("after"), p.get("indiceCotacao")
    partes = [f"<strong class='{'' if var is None else 'sobe' if var >= 0 else 'cai'}'>{escape(p.get('moeda') or '')} {num_preco(p['preco'], p.get('codMoeda'))}</strong>"]
    if var is not None:
        partes.append(variacao(var))
    lado = [f"<span>{escape(ind['nome'])} {_f(ind['valor'], 0)} {variacao(ind['varDia'])}</span>"] if ind else []
    if fora:
        lado.append(f"<span>{'Pré' if fora['tipo'] == 'pre' else 'After'} {_f(fora['preco'])} {variacao(fora['variacao'])}</span>")
    if lado:
        partes.append(f"<small>{''.join(lado)}</small>")
    return "".join(partes)


def cotacao_viva(p: dict) -> dict:
    """O que muda no Estudo com a cotação de cada minuto (`tela/cotacao.js`): o topo, as etapas e o quadro "Preço hoje"."""
    hoje, a = _conservador(p), avaliar(p)
    a |= {"quadros": quadros(p, a["criterios"]), "notas": notas(p, a["criterios"])}
    return {"topo": cotacao(p), "preco": _html_quadro(hoje[0]) if hoje else "", "informa": informa(p), "titulo": titulo(a), "etapas": _etapas(a)}


def _crescimento(p: dict) -> list[dict]:
    if p.get("lpa") is not None and p["lpa"] <= 0:
        return [_quadro("Lucro em 12 meses", "Prejuízo", False)]
    lynch = p.get("lynch") or {}
    peg, lucro, receita = (lynch.get("pegRealizado") or {}).get("peg"), lynch.get("lucroTrimestre"), lynch.get("receitaTrimestre")
    minimo, saida = lucro_minimo(p), []
    if lynch.get("trimestrePrejuizo"):
        saida.append(_quadro("Lucro", "Prejuízo", False, "no último trimestre"))
    elif lucro is not None:
        saida.append(_quadro("Lucro em 1 ano", _seta(lucro), chega(lucro, minimo), f"mínimo {minimo}%"))
    elif lynch.get("saiuDePrejuizo"):
        saida.append(_quadro("Lucro", "Saiu do prejuízo", True, "em um ano"))
    if limpo := lucro_limpo(p):
        pct = p["lynch"]["lucroLimpo"]["pct"]
        saida.append(_quadro("Lucro limpo", _seta(pct) if pct is not None and limpo[1] != "prejuízo" else limpo[1].capitalize(), limpo[0] or (False if limpo_reprova(p) else None), "antes do imposto"))
    if receita is not None and not financeira(p):
        saida.append(_quadro("Receita em 1 ano", _seta(receita), chega(receita, RECEITA_MINIMA), f"mínimo {RECEITA_MINIMA}%"))
    if lucro is not None and (alerta := banco_em_alerta(p)) is not None:
        saida.append(_quadro("Lucro, ROE e dividendo", "Em alerta" if alerta else "Sem alerta", not alerta))
    if guia := pl_guidance(p):
        saida.append(_quadro(f"P/L guidance{guia[1]}", _f(guia[0]), guia[0] < p["pl"], f"menor que o P/L, {_f(p['pl'])}"))
    if peg is not None and len(saida) < 3:       # com 3 quadros o PEG vai para a linha de baixo (`_notas`): o Estudo cabe num print
        saida.append(_quadro("PEG", _f(peg), None, "só informa"))
    return saida


def _conservador(p: dict) -> list[dict]:
    faixa, preco = p.get("conservadorFaixa") or {}, p.get("preco")
    limite = faixa.get("oportunidadeAte")
    if not faixa.get("ancora1a") or limite is None or preco is None:
        return []
    return [{**_quadro("Preço hoje", num_preco(preco, p.get("codMoeda")), preco <= limite, "" if preco <= limite else f"falta cair {_ate(preco, limite)}"), "vivo": True}, _quadro("Faixa inferior", f"até {num_preco(limite, p.get('codMoeda'))}")]


def _barra(nome: str, x: dict, cor: str, casas: int) -> str:
    """Uma barra da 3ª etapa, no formato da Força da tendência: o preço cai da esquerda para a direita. Bolinha, riscos e ponto antigo ficam
    sempre na posição real, na escala da própria barra (28/12/2026, pedido do usuário: na escala comum os riscos do índice se encostavam).
    O ponto de 7 dias atrás fica por cima da bolinha de hoje: com preços quase iguais, ele sumia atrás dela.
    Entrada e Fundo ficam centrados em cima do risco; só se afastam se não couberem lado a lado, com um traço ligando o número ao risco."""
    longe = [(x[k] / x["entrada"] - 1) * 100 for k in ("entrada", "hoje", "fundo", "antes")]
    folga = max((max(longe) - min(longe)) * 0.12, 0.5)
    topo, base = max(longe) + folga, min(longe) - folga
    pos = lambda v: (topo - (v / x["entrada"] - 1) * 100) / (topo - base) * 100      # noqa: E731
    texto = lambda v, m: f"left:clamp({m}px,{pos(v):.1f}%,calc(100% - {m}px))"      # noqa: E731
    lados = sorted((("Entrada", x["entrada"], 45), ("Fundo 12 meses", x["fundo"], 92)), key=lambda r: pos(r[1]))
    largura = [max(n, 7.7 * len(_f(v, casas))) for _, v, n in lados]
    a, b = pos(lados[0][1]), pos(lados[1][1])
    vao, sobra = f"{sum(largura) / 2 + 7:.0f}px", 13                              # `sobra`: o nome pode passar da ponta da barra, até a borda do bloco
    fim = f"min({b:.1f}%,100% + {sobra - largura[1] / 2:.0f}px)"
    inicio = f"max({largura[0] / 2 - sobra:.0f}px,min({a:.1f}%,{fim} - {vao}))"
    nomes = ""
    for (r, v, _), onde, risco in zip(lados, (inicio, f"max({fim},{inicio} + {vao})"), (a, b)):
        nomes += (f"<span style='left:{onde}'>{r}<b>{_f(v, casas)}</b></span>"
                  f"<u style='left:min({onde},{risco:.1f}%);width:calc(max({onde},{risco:.1f}%) - min({onde},{risco:.1f}%) - 2px)'></u>")
    lado = "já tocou a entrada" if x["tocou"] else f"falta cair <b>{_ate(x['hoje'], x['entrada'])}</b>"
    x1, x2 = pos(x["entrada"]), pos(min(x["entrada"], x["fundo"]))
    return (f"<div class='ev-b {cor}'><div class='ev-bt'><b>{escape(nome)} <strong>{_f(x['hoje'], casas)}</strong></b><span class='{'sim' if x['tocou'] else ''}'>{lado}</span></div>"
            f"<div class='ev-leg'>{nomes}</div>"
            f"<div class='ev-tr'><u style='left:{x1:.1f}%;width:{x2 - x1:.1f}%'></u><u class='fim' style='left:{x2:.1f}%'></u>"
            f"<s style='left:{x1:.1f}%'></s><s style='left:{pos(x['fundo']):.1f}%'></s><q style='left:{pos(x['antes']):.1f}%'></q><i style='left:{pos(x['hoje']):.1f}%'></i></div>"
            f"<div class='ev-leg era'><span style='{texto(x['antes'], 72)}'><q></q>7 dias atrás <b>{_f(x['antes'], casas)}</b></span></div></div>")


def _regua(p: dict, e: dict, fechou: str = "") -> str:
    """As duas barras e a distância entre ação e índice."""
    acao, nome, f = nome_na_lista(p.get("ticker") or "Ação"), p.get("indiceGrafico") or "Índice", forca(p)
    sinal = lambda v: ("+" if v > 0 else "−" if v < 0 else "") + _f(abs(v), 1)      # noqa: E731
    dif = f"<b>{_f(abs(f['dif']), 1)} {'ponto' if abs(f['dif']) < 2 else 'pontos'}</b> {'à frente' if f['dif'] > 0 else 'atrás'} do" if f["dif"] else "igual ao"
    aviso = f"<div class='ev-agora'>Preço de agora. A etapa vale pelo fechamento de {escape(fechou)}.</div>" if fechou else ""
    return (f"<div class='ev-regua'>{_barra(acao, e['acao'], 'acao', casas_do_preco(e['acao']['hoje'], p.get('codMoeda')))}{_barra(nome, e['indice'], 'indice', 0)}"
            f"<div class='ev-dist'>{escape(acao)} está {dif} {escape(nome)}<div><span class='acao'>{escape(acao)} <b>{sinal(f['acao'])}%</b></span>"
            f"<span class='indice'>{escape(nome)} <b>{sinal(f['indice'])}%</b></span></div><small>contra a média das mínimas de 12 meses</small></div>"
            f"{aviso}</div>")


def _quantitativo(p: dict) -> list[dict]:
    m = p.get("minimas")
    if not m:
        return []
    agora = p.get("minimasAgora")
    if agora and p.get("preco"):               # a bolinha da ação no mesmo preço do topo, centavo por centavo
        agora = {**agora, "acao": {**agora["acao"], "hoje": p["preco"], "dist": round((p["preco"] / agora["acao"]["media"] - 1) * 100, 1)}}
    if entrada(p) and agora and (e := entrada(q := {**p, "minimas": agora})):      # pregão aberto: preço de agora
        return [{"regua": _regua(q, e, m["data"]), "tocou": e["acao"]["tocou"] + e["indice"]["tocou"]}]
    if e := entrada(p):
        return [{"regua": _regua(p, e), "tocou": e["acao"]["tocou"] + e["indice"]["tocou"]}]
    return [_quadro(nome, _seta(x["dist"]), x["abaixo"], "da média dos preços baixos" if x["abaixo"] else f"falta cair {_ate(x['hoje'], x['media'])}")
            for nome, x in (("Ação", m["acao"]), (p.get("indiceGrafico") or "Índice", m["indice"]))]


def _juros(j: dict) -> str:
    """Bloco final das ações dos EUA, em todas desde 28/12/2026 (`utils.juros_eua.quadro`): só informa, e o que não veio some."""
    espera = {"alta": "Alta esperada", "corte": "Corte esperado", "nada": "Sem mudança esperada"}.get(j.get("espera"), "Só informa")
    itens = []
    if j.get("faixa"):
        itens.append(("", "Juro hoje", f"{_f(j['faixa'][0])} a {_f(j['faixa'][1])}%", ""))
    if j.get("rumo"):                          # "Expectativa: Parada" parecia dizer que o mercado espera juro parado (29/12/2026, pergunta do usuário)
        itens.append(("", "Juro de 2 anos", f"{_f(j['doisAnos'])}%", f"{j['rumo']}: era {_f(j['doisAnosAntes'])}% há 3 meses"))
    itens += [("forte" if c["pct"] >= 50 else "", f"{'Alta' if c['tipo'] == 'alta' else 'Corte'} em {c['mes']}", f"{c['pct']}%", "de chance") for c in j.get("chances") or []]
    blocos = "".join(f"<div class='ev-q neutro {k}'><span>{r}</span><b>{v}</b>{f'<small>{n}</small>' if n else ''}</div>" for k, r, v, n in itens)
    avisos = "".join(f"<div{' class=fed' if a['fed'] else ''}><span>{a['dia']}</span><span>{escape(a['nome'])}</span><em>{a['hora']}</em></div>" for a in j.get("agenda") or [])
    if not blocos and not avisos:
        return ""
    return (f"<li class='juros'><i>%</i><div><div class='ev-t'><b>Final: juros dos EUA</b><em>{espera}</em></div><p>O mercado espera juro maior?</p>"
            + (f"<div class='ev-qs'>{blocos}</div>" if blocos else "")
            + (f"<div class='ev-ag'><small>Próximos avisos, hora de Brasília</small>{avisos}</div>" if avisos else "") + "</div></li>")


def _dividendos(p: dict) -> list[dict]:
    """O que a ação pagou em 12 meses sobre o preço, com a marca de 4%. Os valores são os do Comparativo (Yahoo, antes do imposto)."""
    dy, pago = dividendo_ano(p), p.get("dividendo")
    if dy is None:
        return []
    topo = max(dy, MARCA_DIVIDENDO) * 1.25
    pos, marca = dy / topo * 100, MARCA_DIVIDENDO / topo * 100
    passa = dy >= MARCA_DIVIDENDO
    lado = "não pagou em 12 meses" if not pago else f"{'passou dos' if passa else 'precisa de'} {MARCA_DIVIDENDO}%"
    onde = lambda v: f"left:clamp(36px,{v:.1f}%,calc(100% - 36px))"      # noqa: E731
    return [{"ok": passa, "barra": (f"<div class='ev-regua'><div class='ev-b acao'><div class='ev-bt'><b>{_f(dy, 1)}% em 12 meses</b><span class='{'sim' if passa else ''}'>{lado}</span></div>"
            f"<div class='ev-leg uma'><span style='{onde(marca)}'>Mínimo <b>{MARCA_DIVIDENDO}%</b></span></div>"
            f"<div class='ev-tr'><u style='left:{marca:.1f}%;width:{100 - marca:.1f}%;border-radius:0 8px 8px 0'></u><s style='left:{marca:.1f}%'></s><i style='left:{pos:.1f}%'></i></div>"
            f"<p style='padding-top:6px'>{_f(pago)} por ação, antes do imposto</p></div></div>")}]


def informa(p: dict) -> str:
    """Bloco final das ações da B3 (28/12/2026, pedido do usuário): onde o preço está na Faixa do Conservador, sem aprovar nem reprovar.
    Fora da faixa, o próprio quadro diz quanto falta cair. As folgas daqui e do CSS fazem o quadro inteiro caber num print do celular."""
    itens = _conservador(p) if brasil(p) else []
    if not itens:
        return ""
    dentro = itens[0]["ok"]
    itens = [{**q, "ok": None} for q in itens]
    return (f"<li class='juros informa'><i>i</i><div><div class='ev-t'><b>Conservador</b><em>Só informa{': na Faixa inferior' if dentro else ''}</em></div>"
            f"<div class='ev-qs'>{''.join(map(_html_quadro, itens))}</div></div></li>")


def _juros_brasil(j: dict) -> str:
    """Bloco final das ações da B3 (28/12/2026, pedido do usuário; `utils.juros_br.quadro`): só informa, e o que não veio some."""
    itens, fim = [], j.get("fim")
    if j.get("selic") is not None:
        antes = j.get("selicAntes")
        seta = "" if antes is None else "↑ " if j["selic"] > antes else "↓ "
        itens.append(("Selic hoje", f"{seta}{_f(j['selic'])}%", "ao ano" if antes is None else f"era {_f(antes)}% antes de {j['selicDesde']}"))
    if fim:
        seta = "" if j.get("selic") is None or fim["selic"] == j["selic"] else "↑ " if fim["selic"] > j["selic"] else "↓ "
        itens.append((f"Previsão, fim de {fim['ano']}", f"{seta}{_f(fim['selic'])}%", "" if fim["antes"] is None else f"há 3 meses era {_f(fim['antes'])}%"))
    if j.get("doisAnos") is not None:          # 29/12/2026, pedido do usuário: a referência dos juros futuros, como o título de 2 anos dos EUA
        antes = j.get("doisAnosAntes")
        muda = 0 if antes is None else round(j["doisAnos"] - antes, 2)
        rumo = "subiu" if muda >= 0.25 else "caiu" if muda <= -0.25 else "estável"
        itens.append(("Juro de 2 anos", f"{_f(j['doisAnos'])}%", "ao ano" if antes is None else f"{rumo}: era {_f(antes)}% há 3 meses"))
    if j.get("meta") is not None and len(itens) > 1:
        nota = "ao ano"
        if j.get("banda"):                     # pedido do usuário em 29/12/2026
            baixo, alto = j["banda"]
            hoje = j.get("inflacao")
            onde = "" if hoje is None else f": inflação {'acima' if hoje > alto else 'abaixo' if hoje < baixo else 'dentro'}"
            nota = f"banda de {_f(baixo)} a {_f(alto)}%{onde}"
        itens.append(("Meta de inflação", f"{_f(j['meta'])}%", nota))
    if j.get("inflacao") is not None:
        antes = j.get("inflacaoAntes")
        seta = "" if antes is None or antes == j["inflacao"] else "↑ " if j["inflacao"] > antes else "↓ "
        itens.append((f"Inflação até {j['mes']}", f"{seta}{_f(j['inflacao'])}%", "em 12 meses" if antes is None else f"em {j['mesAntes']} era {_f(antes)}%"))
    if j.get("ipcaPrevisto") is not None:
        itens.append(("Inflação prevista", f"{_f(j['ipcaPrevisto'])}%", "próximos 12 meses"))
    if not itens:
        return ""
    blocos = "".join(f"<div class='ev-q neutro'><span>{r}</span><b>{v}</b>{f'<small>{n}</small>' if n else ''}</div>" for r, v, n in itens)
    linhas = ""
    for d in j.get("decisoes") or []:
        futura, muda = d.get("futura"), d["mudou"]
        verbo = ("Subir" if muda > 0 else "Cair" if muda else "Manter") if futura else ("Subiu" if muda > 0 else "Caiu" if muda else "Manteve")
        resto = "previsão" if futura else "" if d.get("previsto") is None else "como previsto" if d["previsto"] == d["selic"] else f"previa {_f(d['previsto'])}%"
        linhas += f"<div{' class=fed' if futura and muda else ''}><span>{d['dia']}</span><span>{verbo}{f' <small>{resto}</small>' if resto else ''}</span><em>{_f(d['selic'])}%</em></div>"
    focus = f". Previsões: boletim Focus, pesquisa de {j['pesquisa']}" if j.get("pesquisa") else ""
    if j.get("doisAnos") is not None:
        focus += f". Juro de 2 anos: Tesouro Prefixado {j['doisAnosTitulo']}, em {j['doisAnosDia']} (Tesouro Nacional)"
    p = j.get("primeira")
    frase = f"O mercado prevê a próxima {p['tipo']} em {p['mes']}." if p else f"O mercado prevê a Selic parada até o fim de {fim['ano']}." if fim else "A Selic hoje."
    return (f"<li class='juros informa'><i>%</i><div><div class='ev-t'><b>Juros do Brasil</b><em>Só informa</em></div><p>{frase}</p><div class='ev-qs'>{blocos}</div>"
            + (f"<div class='ev-ag ano'><small>Decisões e previsões</small>{linhas}</div>" if linhas else "")
            + f"<p class='ev-fonte'>Fonte: Banco Central{focus}.</p></div></li>")


def _notas(p: dict, c: dict) -> list[str]:
    """O que os números não dizem: falta de dado, a ressalva de quem passa. O salto do lucro fica ao lado do título (`pagina`)."""
    saida = [c["motivo"]] if c["passa"] is None else []
    if c["modulo"] != MODULOS[0]:
        return saida
    if fora := ((p.get("lynch") or {}).get("lucroLimpo") or {}).get("fora"):
        saida.append("Fora da conta: " + " e ".join(fora))
    if c["passa"] and (p.get("lynch") or {}).get("lucroConferir"):
        saida.append("Lucro subiu bem mais que as vendas: motivo ainda não conferido no balanço")
    peg = ((p.get("lynch") or {}).get("pegRealizado") or {}).get("peg")
    if peg is not None and (feitos := _crescimento(p)) and feitos[-1]["rotulo"] != "PEG":
        saida.append(f"PEG {_f(peg)}, só informa")
    if c["passa"]:
        em_alta, texto = inadimplencia(p)
        saida += [so_com_ganho(p), texto.removeprefix("Atenção: ") if em_alta else ""]
    return [t[:1].upper() + t[1:] for t in saida if t]


def notas(p: dict, criterios: list[dict]) -> dict:
    """Etapa não avaliada não tem nota, menos a que ficaria vazia por falta de 12 meses de pregões (AZUL3, 29/12/2026)."""
    curta = [t[:1].upper() + t[1:]] if (t := pouco_historico(p)) else []
    return {c["modulo"]: _notas(p, c) if c["avaliado"] else curta if c["modulo"] == "Quantitativo" else [] for c in criterios}


def quadros(p: dict, criterios: list[dict]) -> dict:
    """{módulo: [quadros]} de todas as etapas, no mesmo desenho (28/12/2026, pedido do usuário). Na que não foi avaliada os números só
    informam, sem verde nem vermelho nos quadros."""
    regras = dict(zip(MODULOS, (_crescimento, _conservador, _quantitativo)), Dividendos=_dividendos)
    todos = {c["modulo"]: (c["avaliado"], regras[c["modulo"]](p)) for c in criterios}
    return {m: itens if avaliado else [q if "regua" in q or "barra" in q else {**q, "ok": None} for q in itens] for m, (avaliado, itens) in todos.items()}


def _cor(ok: bool | None) -> str:
    return "neutro" if ok is None else "sim" if ok else "nao"


def _html_quadro(q: dict) -> str:
    if "regua" in q or "barra" in q:
        return q.get("regua") or q["barra"]
    nota = f"<small>{escape(q['nota'])}</small>" if q["nota"] else ""
    return f"<div class='ev-q {_cor(q['ok'])}{' curto' if len(q['valor']) < 12 else ''}'{' data-vivo' if q.get('vivo') else ''}><span>{escape(q['rotulo'])}</span><b>{escape(q['valor'])}</b>{nota}</div>"


def _para_aqui(n: int, reprovada: bool, espera: bool = False) -> str:
    """Por que as próximas ficam cinza (27/12/2026, pedido do usuário)."""
    if n == len(MODULOS):
        return ""
    resto = "a próxima" if n == 2 else "as próximas"
    if espera:                                 # a entrada ainda pode ser tocada (28/12/2026)
        return f"<div class='ev-para espera'>Ainda não segue para {resto} etapa{'' if n == 2 else 's'}.</div>"
    return f"<div class='ev-para'>{f'Etapa {n} não atendida' if reprovada else f'Sem dado para a etapa {n}'}. Não segue para {resto}.</div>"


def _etapa(n: int, c: dict, itens: list[dict], avisos: list[str], ressalva: bool, fora: bool = False) -> str:
    if not c["avaliado"]:
        classe, marca, estado = "vazia", str(n), "Não avaliada"
    elif c["passa"] is None:
        classe, marca, estado = "vazia", "?", "Sem dado"
    elif c["passa"]:
        classe, marca, estado = ("ressalva", "✓*", "Atendida com ressalva") if ressalva else ("sim", "✓", "Atendida")
    else:
        classe, marca, estado = "nao", "✕", "Não atendida"
    regua = bool(itens) and "regua" in itens[0]
    if regua and c["avaliado"] and not c["passa"]:               # a entrada ainda pode ser tocada, não é reprovação (28/12/2026)
        classe, marca, estado = "ressalva", str(n), ("Falta tocar a entrada", "Tocou por um lado", "Falta fechar na entrada")[itens[0]["tocou"]]
    corpo = f"<div class='ev-qs{' tres' if len(itens) == 3 else ''}'>{''.join(map(_html_quadro, itens))}</div>" if itens else ""
    corpo += "".join(f"<p>{escape(t)}.</p>" for t in avisos)
    if c["avaliado"] and c["passa"] is not True:
        corpo += "<div class='ev-para'>Os preços abaixo só informam.</div>" if fora else _para_aqui(n, c["passa"] is False, regua)
    return (f"<li class='{classe}' data-etapa='{n}'><i>{marca}</i><div><div class='ev-t'><b>{n}. {c['modulo']}</b><em>{estado}</em></div>{corpo}</div></li>")


def _fundamentos(f: dict) -> str:
    if not f.get("itens"):
        return ""
    blocos = []
    for item in f["itens"]:
        nome, _, resto = item.partition(", ")
        if not resto and nome.endswith(")") and " (" in nome:
            nome, _, resto = nome[:-1].partition(" (")
        neutro = "estável" in nome or "sem dado" in nome or ("nadimplência" in nome and "em alta" not in nome)      # aparece, mas não está em alerta
        blocos.append(f"<div class='ev-f {'neutro' if neutro else 'nao'}'><b>{escape(nome)}</b>{f'<small>{escape(resto)}</small>' if resto else ''}</div>")
    return f"<h4>Fundamentos <em>{escape(f['conta'])}</em></h4><div class='ev-qs'>{''.join(blocos)}</div>"


def _comparacao(f: dict | None) -> str:
    if not f:
        return ""
    dif, nome = f["dif"], escape(f["nome"])
    lado = f"Ação {_f(abs(dif), 1)} {'ponto' if abs(dif) < 2 else 'pontos'} {'acima' if dif > 0 else 'abaixo'} do {nome}" if dif else f"Ação igual ao {nome}"
    itens = [_quadro("Ação", _seta(f["acao"])), _quadro(f["nome"], _seta(f["indice"]))]
    return (f"<h4>Ação x {nome} <em>só informa</em></h4><div class='ev-qs'>{''.join(map(_html_quadro, itens))}</div>"
            f"<p class='ev-r {'neutro' if not dif else 'sim' if dif > 0 else 'nao'}'>{lado}</p>"
            f"<p>Distância até a média dos preços baixos de 12 meses, uma conta do app. Fechamento de {escape(f['data'])}.</p>")


def _etapas(a: dict) -> list[str]:
    return [_etapa(n, c, (a.get("quadros") or {}).get(c["modulo"]) or [], (a.get("notas") or {}).get(c["modulo"]) or [], bool(a.get("ressalva")) and n == 1, bool(a.get("fora")))
            for n, c in enumerate(a["criterios"], 1)]


def html(a: dict) -> str:
    """O quadro de uma ação, a partir de `tela.estudo.avaliar` com os `quadros` dela."""
    etapas = "".join(_etapas(a))
    com_regua = any("regua" in q for itens in (a.get("quadros") or {}).values() for q in itens)      # ela já traz a comparação com o índice
    if com_regua:
        etapas += a.get("informa") or ""
    if (com_regua or a.get("brasil")) and a.get("juros"):      # na B3 a barra dos dividendos existe mesmo sem 12 meses de pregões
        etapas += (_juros_brasil if a.get("brasil") else _juros)(a["juros"])
    return f"<div class='ev'><ol>{etapas}</ol>{_fundamentos(a.get('fundamentos') or {})}{'' if com_regua else _comparacao(a.get('forca'))}</div>"


def pagina(estudos: list[tuple[str, dict]]) -> str:
    """Um quadro por ação, com só o da ação aberta à vista (`html[data-fintai-estudo]`, posto por `tela/detalhe.js`); sem ele, o primeiro. Com
    mais de uma, os botões do topo trocam de ação (`tela/abrir_aba.js`)."""
    nomes = [re.sub(r"[^\w.^=-]", "", t.removesuffix(".SA")) for t, _ in estudos]
    aberta = [f'html[data-fintai-estudo="{n}"]' for n in nomes]
    nenhuma = "html" + "".join(f':not([data-fintai-estudo="{n}"])' for n in nomes)
    mostra = ",".join([f'{a} .ev-ind[data-ticker="{n}"]' for a, n in zip(aberta, nomes)] + [f"{nenhuma} .ev-ind.primeira"])
    acende = ",".join([f'{a} .ev-troca button[data-estudo="{n}"]' for a, n in zip(aberta, nomes)] + [f"{nenhuma} .ev-troca button:first-child"])
    troca = "" if len(nomes) == 1 else "<div class='ev-troca'>" + "".join(
        f"<button type='button' data-estudo='{n}'>{escape(nome_na_lista(t))}</button>" for n, (t, _) in zip(nomes, estudos)) + "</div>"
    quadros_ = "".join(f"<section class='ev-ind{'' if i else ' primeira'}' data-ticker='{n}'><div class='ev-topo'><b>{escape(nome_na_lista(t))}</b><div>{a.get('cotacao') or ''}</div></div><h3><span data-titulo>{escape(titulo(a))}</span>{"<span class='ev-salto'>salto: lucro mais de 4x o de 1 ano antes</span>" if a.get("salto") else ""}</h3>{html(a)}</section>"
                       for i, (n, (t, a)) in enumerate(zip(nomes, estudos)))
    return f"<style>{mostra} {{ display:block; }} {acende} {{ background:#e6ebf5; color:#0e131d; }}</style>{troca}{quadros_}"


CSS = """<style>
.ev-ind { display:none; border:1px solid #2a3550; border-radius:12px; padding:0 16px 16px; }
.ev-topo { position:sticky; top:var(--altura-barra, 60px); z-index:5; display:flex; align-items:center; gap:10px; min-height:46px; margin:0 -16px; padding:6px 11px; background:#131a28; border-bottom:1px solid #2a3550; border-radius:12px 12px 0 0; color:#e6ebf5; }
.ev-topo > b { font-size:17px; font-weight:700; }
.ev-topo > div { flex:1; display:flex; flex-wrap:wrap; align-items:center; gap:0 7px; white-space:nowrap; font-size:13px; font-weight:700; }
.ev-topo strong { font-size:16px; font-weight:700; }
.ev-topo small { margin-left:auto; display:flex; flex-direction:column; text-align:right; font-size:11px; font-weight:400; line-height:1.35; color:#8c99b0; }
.ev-topo .sobe { color:#34d399; } .ev-topo .cai { color:#f87171; }
.ev-ind h3 { font-size:15px !important; font-weight:600; margin:0 -16px 6px !important; padding:4px 16px !important; border-bottom:1px solid #2a3550; background:#131a28; }
.ev-salto { margin-left:8px; padding:2px 8px; border-radius:8px; background:#fbbf2422; color:#fbbf24; font-size:12px; font-weight:600; white-space:nowrap; }
.ev-troca { display:flex; gap:8px; overflow-x:auto; margin-top:-6px; padding:6px 0 14px; scrollbar-width:none; }
.ev-troca button { flex:0 0 auto; min-height:40px; padding:0 14px; border:1px solid #2a3550; border-radius:10px; background:none; color:#c3ccdd; font:600 14px inherit; font-family:inherit; cursor:pointer; user-select:none; -webkit-user-select:none; -webkit-touch-callout:none; touch-action:manipulation; }
.ev-troca button.na-mao { position:relative; z-index:2; border-color:#7aa2ff; box-shadow:0 6px 18px rgba(0,0,0,.45); }
.ev { font-size:14px; line-height:1.35; color:#e6ebf5; }
.ev ol { list-style:none; margin:0 !important; padding:0 !important; }
.ev li { display:flex; gap:10px; margin:0 !important; padding:0 0 5px !important; position:relative; font-size:14px; }
.ev li:not(:last-child)::before { content:""; position:absolute; left:12px; top:26px; bottom:0; width:2px; background:#2a3550; }
.ev li > i { flex:0 0 26px; height:26px; box-sizing:border-box; font-size:12px; border-radius:50%; display:grid; place-items:center; font-style:normal; font-weight:700; border:2px solid #46536f; color:#8c99b0; }
.ev li > div { flex:1; min-width:0; padding-top:2px; }
.ev li.sim > i { border-color:#34d399; background:#34d39922; color:#34d399; }
.ev li.ressalva > i { border-color:#fbbf24; background:#fbbf2422; color:#fbbf24; }
.ev li.nao > i { border-color:#f87171; background:#f8717122; color:#f87171; }
.ev li.vazia .ev-t b { color:#8c99b0; }
.ev-t { display:flex; justify-content:space-between; gap:8px; align-items:baseline; }
.ev-t b { font-size:16px; }
.ev em { font-style:normal; font-size:13px; font-weight:400; color:#8c99b0; }
.ev li.sim em { color:#34d399; } .ev li.ressalva em { color:#fbbf24; } .ev li.nao em { color:#f87171; }
.ev p { margin:2px 0 0 !important; font-size:13px; line-height:1.35; color:#8c99b0; }
.ev-para { margin-top:6px; padding:6px 11px; border-radius:8px; background:#f8717118; color:#f8b4b4; font-size:12px; font-weight:600; }
.ev li .ev-para.espera { background:#fbbf241f; color:#fcd34d; }
.ev li.vazia .ev-para { background:#8c99b01f; color:#c3ccdd; }
.ev-qs { display:grid; grid-template-columns:1fr 1fr; gap:6px; margin-top:6px; } .ev-qs.tres { grid-template-columns:repeat(3, auto); } .ev-qs.tres .curto b { white-space:nowrap; }
.ev-q, .ev-f { background:#161f33; border-radius:10px; padding:6px 10px; border-left:3px solid #46536f; min-width:0; }
.ev-q span, .ev small { display:block; font-size:12px; color:#8c99b0; }
.ev-q b { display:block; font-size:18px; line-height:1.25; } .ev-qs.tres .ev-q { padding:6px 6px 6px 8px; } .ev-qs.tres .ev-q span, .ev-qs.tres small { font-size:11px; } .ev-qs.tres b { font-size:min(16px, 3.9vw); }
.ev-f b { font-size:14px; }
.ev-q.sim { border-color:#34d399; } .ev-q.sim b { color:#34d399; }
.ev-q.nao, .ev-f.nao { border-color:#f87171; } .ev-q.nao b { color:#f87171; }
.ev h4 { font-size:16px !important; font-weight:700; margin:6px 0 0 !important; padding:12px 0 0 !important; border-top:1px solid #2a3550; display:flex; justify-content:space-between; align-items:baseline; }
.ev .ev-qs + h4 { margin-top:16px !important; }
.ev li.juros > i { border-color:#fbbf24; background:#fbbf2422; color:#fbbf24; } .ev li.juros .ev-t em { color:#fbbf24; }
.ev-q.forte { border-color:#fbbf24; } .ev-q.forte b { color:#fbbf24; }
.ev-ag { margin-top:10px; background:#161f33; border-radius:10px; padding:9px 11px; }
.ev-ag > div { display:grid; grid-template-columns:52px 1fr auto; gap:8px; padding:5px 0; font-weight:600; } .ev-ag > div + div { border-top:1px solid #2a3550; } .ev-ag .fed { color:#fbbf24; } .ev p.ev-fonte { margin:10px 0 0 !important; font-size:12px; } .ev-ag.ano > div { grid-template-columns:88px 1fr auto; } .ev-ag > div small { display:inline; font-weight:400; opacity:.75; margin-left:4px; }
.ev li.informa > i { border-color:#8c99b0; background:#8c99b01f; color:#c3ccdd; } .ev li.informa .ev-t em { color:#c3ccdd; }
.ev-regua { grid-column:1 / -1; background:#161f33; border-radius:10px; padding:6px 14px; }
.ev-b + .ev-b, .ev-dist { border-top:1px solid #2a3550; padding-top:5px; margin-top:5px; }
.ev-b.acao .ev-bt > b, .ev-dist .acao b { color:#7aa2ff; } .ev-b.indice .ev-bt > b, .ev-dist .indice b { color:#c084fc; }
.ev-bt { display:flex; justify-content:space-between; align-items:baseline; font-size:14px; color:#c3ccdd; } .ev-bt b { font-size:15px; } .ev-bt strong { font-size:17px; margin-left:5px; } .ev-bt span b { color:#fff; } .ev-bt .sim { color:#34d399; font-weight:700; }
.ev-leg { position:relative; height:30px; margin-top:4px; font-size:12px; line-height:15px; color:#8c99b0; } .ev-leg b { display:block; color:#e6ebf5; font-size:13px; }
.ev-leg.era, .ev-leg.uma { height:15px; } .ev-leg.era { margin-top:6px; } .ev-leg.era b, .ev-leg.uma b { display:inline; }
.ev-leg u { position:absolute; bottom:-1px; height:2px; background:#e6ebf5; }
.ev-leg span { position:absolute; transform:translateX(-50%); text-align:center; white-space:nowrap; }
.ev-tr { position:relative; height:11px; margin-top:8px; border-radius:6px; background:#46536f; }
.ev-tr u { position:absolute; top:0; bottom:0; background:#a0e2c4; } .ev-tr u.fim { right:0; background:#3c7f5d; border-radius:0 6px 6px 0; }
.ev-tr s { position:absolute; top:-8px; width:3px; height:24px; margin-left:-1.5px; border-radius:2px; background:#e6ebf5; }
.ev-tr q { z-index:1; position:absolute; top:-2px; width:15px; height:15px; margin-left:-7.5px; }
.ev-tr q, .ev-leg.era q { border-radius:50%; background:#05070b; border:2px solid #fff; box-sizing:border-box; quotes:none; }
.ev-leg.era q { display:inline-block; width:11px; height:11px; margin-right:5px; vertical-align:-1px; }
.ev-tr i { position:absolute; top:-5px; width:21px; height:21px; margin-left:-10.5px; border-radius:50%; background:#e6ebf5; border:4px solid #7aa2ff; box-shadow:0 0 0 4px #7aa2ff2b; box-sizing:border-box; }
.ev-b.indice .ev-tr i { border-color:#c084fc; }
.ev-dist { text-align:center; font-size:13px; color:#c3ccdd; } .ev-dist b { font-size:14px; color:#e6ebf5; } .ev-dist > div { display:flex; justify-content:center; gap:22px; margin-top:1px; } .ev-agora { text-align:center; margin-top:4px; font-size:11.5px; color:#8c99b0; }
.ev p.ev-r { margin-top:10px !important; font-size:15px; font-weight:700; color:#e6ebf5; }
.ev p.ev-r.sim { color:#34d399; } .ev p.ev-r.nao { color:#f87171; }
</style>"""
