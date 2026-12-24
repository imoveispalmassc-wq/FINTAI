"""Estudo dos 3 módulos (24/12/2026, pedido do usuário): até que etapa cada ação chega, e por quê.

É um funil, nesta ordem: Crescimento (o lucro), Conservador (o preço) e Quantitativo (a queda). Quem não passa numa etapa para nela, e
as seguintes nem são avaliadas: queda nunca é olhada antes do lucro.

Só lê o pacote que a tela já tem (nenhuma busca, nenhuma conta de lucro nova). Filtro de estudo, nunca sinal: cada critério é
True (passa), False (não passa) ou None (sem dado oficial), e sem dado NUNCA conta como passou.

- Conservador: preço na Faixa inferior (até 0,70 × âncora de 1 ano).
- Crescimento: com PEG oficial, PEG < 1. Sem PEG: lucro por ação E receita do trimestre maiores que os de um ano antes (SEC; na B3, CVM,
  com o lucro total) e, se houver P/L guidance, ele tem de ser menor que o P/L de 12 meses. O P/L sozinho não decide (não é justo entre setores).
- Quantitativo: ação E índice abaixo da média das 12 mínimas mensais de cada um (`tela.quedas_indice.media_dos_extremos`), no último
  pregão fechado."""
from __future__ import annotations

MODULOS = ("Crescimento", "Conservador", "Quantitativo")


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
    m, nome = p.get("minimas"), p.get("indiceGrafico") or "índice"
    if not m:
        return None, "sem 12 meses de pregões ou sem o índice para comparar"
    def lado(x):
        return f"{_f(abs(x['dist']), 1)}% {'abaixo' if x['abaixo'] else 'acima'} ({_f(x['hoje'])} x {_f(x['media'])})"
    return m["fecha"], (f"média das mínimas de 12 meses, no fechamento de {m['data']}: ação {lado(m['acao'])}; "
                        f"{nome} {lado(m['indice'])}; precisa dos dois abaixo")


def avaliar(p: dict) -> dict:
    """{"passa": etapas passadas em sequência, "criterios": [{"modulo", "avaliado", "passa", "motivo"}], "alerta": título do selo de
    fundamentos ou None}. Sem dado também para o funil."""
    criterios, parou = [], None
    for modulo, regra in zip(MODULOS, (crescimento, conservador, quantitativo)):
        passa, motivo = regra(p) if parou is None else (None, f"parou no {parou}")
        criterios.append({"modulo": modulo, "avaliado": parou is None, "passa": passa, "motivo": motivo})
        if parou is None and passa is not True:
            parou = modulo
    selo = p.get("seloFundamentos") or {}
    alerta = selo.get("titulo") if (selo.get("nivel") or 0) >= 2 else None
    return {"passa": sum(c["passa"] is True for c in criterios), "criterios": criterios, "alerta": alerta}


def ordenar(avaliados: list[tuple[str, dict]]) -> list[tuple[str, dict]]:
    """Das que chegam mais longe para as que param antes; na mesma etapa, "sem dado" por último."""
    return sorted(avaliados, key=lambda x: (-x[1]["passa"], any(c["avaliado"] and c["passa"] is None for c in x[1]["criterios"])))


def linhas_da_tabela(avaliados: list[tuple[str, dict]]) -> list[dict]:
    """1 = passa, 0 = não passa, -1 = sem dado, -2 = não avaliado (números, para a coluna ordenar; a tela troca por ✓, ✕, ? e –)."""
    return [{"Ticker": t, "Passa em": a["passa"], "_alerta": bool(a["alerta"]),
             **{c["modulo"]: -2 if not c["avaliado"] else -1 if c["passa"] is None else int(c["passa"]) for c in a["criterios"]}} for t, a in avaliados]


def motivos(avaliados: list[tuple[str, dict]]) -> list[tuple[str, str]]:
    """(título, texto em markdown) com o motivo de cada critério, por ação."""
    marca = {True: ":material/check_circle: **Passa**", False: ":material/cancel: Não passa", None: ":material/help: Sem dado"}
    saida = []
    for ticker, a in avaliados:
        linhas = [f"- {marca[c['passa']] if c['avaliado'] else ':material/remove: Não avaliado'} · {c['modulo']}: {c['motivo'].replace('[', chr(92) + '[')}" for c in a["criterios"]]
        titulo = f"{ticker.removesuffix('.SA')} · {a['passa']} de 3" + (f" · {a['alerta']}" if a["alerta"] else "")
        saida.append((titulo, "\n".join(linhas).replace("$", "\\$")))
    return saida
