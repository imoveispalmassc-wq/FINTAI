"""Estudo dos 3 módulos (24/12/2026, pedido do usuário): em quantos dos 3 critérios cada ação passa, e por quê.

Só lê o pacote que a tela já tem (nenhuma busca, nenhuma conta de lucro nova). Filtro de estudo, nunca sinal: cada critério é
True (passa), False (não passa) ou None (sem dado oficial), e sem dado NUNCA conta como passou.

- Conservador: preço na Faixa inferior (até 0,70 × âncora de 1 ano).
- Crescimento: com PEG oficial, PEG < 1. Sem PEG: lucro por ação E receita do trimestre maiores que os de um ano antes (SEC; na B3, CVM,
  com o lucro total) e, se houver P/L guidance, ele tem de ser menor que o P/L de 12 meses. O P/L sozinho não decide (não é justo entre setores).
- Quantitativo: queda desde o topo de 52 semanas igual ou maior que a mediana da maior queda dos últimos 4 anos fechados
  (mínimo 3) E ação igual ou melhor que o índice no 1M."""
from __future__ import annotations

from statistics import median

MODULOS = ("Conservador", "Crescimento", "Quantitativo")
MIN_ANOS = 3


def _f(v: float, casas: int = 2, sinal: bool = False) -> str:
    return f"{v:{'+' if sinal else ''},.{casas}f}".translate(str.maketrans(",.", ".,"))


def conservador(p: dict) -> tuple[bool | None, str]:
    faixa, preco = p.get("conservadorFaixa") or {}, p.get("preco")
    ancora, limite = faixa.get("ancora1a"), faixa.get("oportunidadeAte")
    if not ancora or limite is None or preco is None:
        return None, "sem 1 ano de histórico de preço"
    return preco <= limite, f"preço em {_f(preco / ancora)} da âncora (limite 0,70)"


def crescimento(p: dict) -> tuple[bool | None, str]:
    lynch = p.get("lynch") or {}
    real = lynch.get("pegRealizado") or {}
    if real.get("peg") is not None:
        aviso = "; atenção: " + real["avisos"][0][:1].lower() + real["avisos"][0][1:] if real.get("avisos") else ""
        return real["peg"] < 1, f"PEG {_f(real['peg'])} (limite 1,00){aviso}"
    lucro, receita, pl = lynch.get("lucroTrimestre"), lynch.get("receitaTrimestre"), p.get("pl")
    if pl is not None and pl <= 0:
        return False, "sem PEG; prejuízo nos últimos 12 meses"
    if lynch.get("trimestrePrejuizo"):
        return False, "sem PEG; prejuízo no último trimestre"
    if lucro is None or receita is None:
        return None, "sem PEG; " + (lynch.get("trimestreMotivo") or "sem lucro e receita oficiais do mesmo trimestre do ano anterior")
    nome = "lucro" if lynch.get("trimestreRotulo") else "lucro por ação"
    texto = f"sem PEG; no trimestre, {nome} {_f(lucro, 1, True)}% e receita {_f(receita, 1, True)}% em um ano"
    card = lynch.get("cardFuturo") or {}
    ajustado = card.get("ajustado") or {}
    guia = card.get("plFuturo") if card.get("plFuturo") is not None else ajustado.get("plFuturo")
    passa = lucro > 0 and receita > 0
    if guia is not None and pl is not None:
        marca = "" if card.get("plFuturo") is not None else " sem o ajuste" if ajustado.get("descontado") else " [Ajustado]"
        texto += f"; P/L guidance{marca} {_f(guia)} x P/L {_f(pl)}"
        passa = passa and guia < pl
    return passa, texto


def quantitativo(p: dict) -> tuple[bool | None, str]:
    topo = p.get("quedaDoTopo") or {}
    hoje = ((topo.get("hoje") or {}).get("acao") or {}).get("pct")
    mes = (p.get("series") or {}).get("1m") or {}
    precos, indice = [x for x in mes.get("c") or [] if x is not None], mes.get("indice") or []
    if hoje is None or len(precos) < 2 or not precos[0] or not indice or indice[-1] is None:
        return None, "sem o índice para comparar"
    ano_atual = max((x["ano"] for x in topo.get("porAno") or []), default=None)
    quedas = [x["acao"]["pct"] for x in topo.get("porAno") or [] if x["ano"] != ano_atual and x.get("acao")]
    if len(quedas) < MIN_ANOS:
        return None, f"menos de {MIN_ANOS} anos fechados na bolsa para saber a queda típica"
    tipica, acao = median(quedas), (precos[-1] / precos[0] - 1) * 100
    return (hoje <= tipica and acao >= indice[-1],
            f"{_f(hoje, 1)}% desde o topo (queda típica {_f(tipica, 1)}%); em 1 mês, {_f(acao, 1, True)}% "
            f"x {_f(indice[-1], 1, True)}% do {p.get('indiceGrafico') or 'índice'}")


def avaliar(p: dict) -> dict:
    """{"passa": n, "criterios": [{"modulo", "passa", "motivo"}], "alerta": título do selo de fundamentos ou None}."""
    criterios = [{"modulo": m, "passa": r[0], "motivo": r[1]}
                 for m, r in zip(MODULOS, (conservador(p), crescimento(p), quantitativo(p)))]
    selo = p.get("seloFundamentos") or {}
    alerta = selo.get("titulo") if (selo.get("nivel") or 0) >= 2 else None
    return {"passa": sum(c["passa"] is True for c in criterios), "criterios": criterios, "alerta": alerta}


def ordenar(avaliados: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """Das que passam em mais módulos para as que passam em menos."""
    return sorted(avaliados, key=lambda x: -x[1]["passa"])


def linhas_da_tabela(avaliados: list[tuple[str, dict]]) -> list[dict]:
    """1 = passa, 0 = não passa, -1 = sem dado (números, para a coluna ordenar; a tela troca por ✓, ✕ e ?)."""
    return [{"Ticker": t, "Passa em": a["passa"], "_alerta": bool(a["alerta"]),
             **{c["modulo"]: -1 if c["passa"] is None else int(c["passa"]) for c in a["criterios"]}} for t, a in avaliados]


def motivos(avaliados: list[tuple[str, dict]]) -> list[tuple[str, str]]:
    """(título, texto em markdown) com o motivo de cada critério, por ação."""
    marca = {True: ":material/check_circle: **Passa**", False: ":material/cancel: Não passa", None: ":material/help: Sem dado"}
    saida = []
    for ticker, a in avaliados:
        linhas = [f"- {marca[c['passa']]} · {c['modulo']}: {c['motivo'].replace('[', chr(92) + '[')}" for c in a["criterios"]]
        titulo = f"{ticker.removesuffix('.SA')} · {a['passa']} de 3" + (f" · {a['alerta']}" if a["alerta"] else "")
        saida.append((titulo, "\n".join(linhas).replace("$", "\\$")))
    return saida
