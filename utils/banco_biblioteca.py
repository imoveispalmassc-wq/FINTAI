"""Bloco "Banco - Biblioteca": Alerta + Cards, e os 6 indicadores de banco sem inadimplência
(custo do crédito, cobertura, carteira, margem financeira, Basileia, capital principal).

Decisão explícita do usuário (04/12/2026, resolvendo 2 conflitos com o CLAUDE.md antes de
implementar):
1. Este módulo lê SÓ `utils/biblioteca.json` - nunca `utils/banco.json` nem `utils/override.py`.
   O Bloco Banco existente (`utils/banco.py`, só banco.json) continua exatamente como está, sem
   nenhuma mudança; os dois blocos coexistem, independentes.
2. O bloco "Alerta + Cards" é novo e independente do Selo de Fundamentos (`utils/signals.py`,
   `tela/dados._fundamentos_selo`) - o Selo continua funcionando para todo mundo (banco ou não)
   exatamente como hoje, sem mudança nenhuma. Nenhuma lógica foi compartilhada entre os dois de
   propósito (são pipelines de dado diferentes: Selo usa contabil_br/sec.json + dados_fixos.json;
   este módulo usa biblioteca.json).

Detecção de banco reusa `utils.banco.eh_banco` (mesmo critério: setor/indústria do Yahoo) - nunca
duplicada.

Campos lidos de `biblioteca.json` (ticker -> campo -> registro, mesmo padrão do resto do projeto),
todos com `fonte` + `link` https oficial + `pagina` (REGRA TRAVADA de todo o projeto - sem os 3,
a linha/card correspondente simplesmente não aparece, nunca "Sem dado" solto):

Grupo 1 (Alerta + Cards, com série de 4 trimestres quando a tendência importa):
    banco_inadimplencia_90d   -> {valor, unidade, periodo}  (ponto único; fonte/link/pagina no
                                 nível do registro, como todo o resto do projeto)
    banco_lucro_trimestral    -> {serie: {"4T25": {valor, fonte, link, pagina}, ...}}
    banco_roe                 -> {serie: {...mesma forma...}}
    banco_dividendo_por_acao  -> {serie: {...mesma forma...}}

    Decisão do usuário (04/12/2026, Etapa 1 - parte de dados): cada trimestre da série vem de um
    release DIFERENTE do banco (o BB cita o lucro/ROE/dividendo de cada trimestre só no release
    daquele trimestre) - por isso fonte/link/pagina são por trimestre, dentro de cada ponto da
    série, nunca um único link no nível do registro pra série inteira (regra 2 da tarefa: cada
    valor+trimestre precisa do seu próprio link https oficial + página exata). Um ponto da série
    sem os 3 (fonte/link/pagina completos) não é usado - nunca usa o link de outro trimestre como
    fallback. Série salva no formato antigo (número solto, sem fonte) é tratada como sem fonte:
    some, nunca inventa um link.

Grupo 2 (6 indicadores sem inadimplência - `montar_banco_biblioteca`, mantida mas não mais chamada
por `app.py`/layout desde 04/12/2026: a aba "Banco - Biblioteca" foi removida; `utils/banco.json`
passou a ser atualizado com os valores/fonte detalhada de biblioteca.json nos campos onde havia
divergência, então a aba "Banco" (utils/banco.py) já cobre esses indicadores):
    banco_custo_credito, banco_cobertura, banco_carteira_credito, banco_margem_financeira,
    banco_basileia, banco_capital_principal -> {valor, unidade, periodo}  (ponto único)

Nenhum destes campos é calculado por este módulo - só lidos, formatados e (no caso do Grupo 1)
comparados em tendência (2 trimestres mais recentes vs 2 anteriores - mesma filosofia de
`tela.dados._tendencia_detalhe`, replicada aqui de forma mínima e independente, igual decidido
pelo usuário: este módulo não importa de `tela.dados`)."""

from __future__ import annotations

import datetime as dt

from utils.banco import eh_banco
from utils.biblioteca import buscar_na_biblioteca

ORDEM_TRIMESTRES = ("4T25", "1T26", "2T26", "3T26")  # mais antigo -> mais novo (série travada no pedido)

INDICADORES_GRUPO2 = (
    ("banco_custo_credito", "Custo do crédito"),
    ("banco_cobertura", "Índice de cobertura"),
    ("banco_carteira_credito", "Carteira de crédito"),
    ("banco_margem_financeira", "Margem financeira"),
    ("banco_basileia", "Índice de Basileia"),
    ("banco_capital_principal", "Capital principal"),
)


def _registro(ticker: str, campo: str, hoje: dt.date, dados: dict | None) -> dict | None:
    return buscar_na_biblioteca(ticker, campo, hoje, dados=dados)


def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _fonte_completa(reg: dict | None) -> bool:
    """Mesma regra travada do Bloco Banco (utils/banco.py): sem fonte + link + página completos,
    o registro não é usado - nunca um card/linha com fonte faltando."""
    return bool(str((reg or {}).get("fonte") or "").strip()) \
        and bool(str((reg or {}).get("link") or "").strip()) \
        and bool(str((reg or {}).get("pagina") or "").strip())


def _fonte_completa_ponto(ponto: dict) -> bool:
    """Mesma regra de _fonte_completa, mas por PONTO da série (cada trimestre tem seu próprio
    release/página - regra 2 da tarefa). Ponto no formato antigo (número solto) não é dict:
    cai aqui como sem fonte, nunca usa fallback."""
    return isinstance(ponto, dict) and bool(str(ponto.get("fonte") or "").strip()) \
        and bool(str(ponto.get("link") or "").strip()) and bool(str(ponto.get("pagina") or "").strip())


def _serie_em_ordem(valor: dict | None) -> list[tuple[str, float, str, str, str]]:
    """Devolve [(trimestre, valor, fonte, link, pagina), ...] na ordem travada (ORDEM_TRIMESTRES),
    só com os pontos que existem de verdade na série salva E têm fonte+link+página completos -
    nunca completa um trimestre faltante nem usa a fonte de outro trimestre."""
    serie = (valor or {}).get("serie") or {}
    pontos = []
    for tri in ORDEM_TRIMESTRES:
        ponto = serie.get(tri)
        if _fonte_completa_ponto(ponto) and _numero(ponto.get("valor")):
            pontos.append((tri, ponto["valor"], str(ponto["fonte"]), str(ponto["link"]), str(ponto["pagina"])))
    return pontos


def _tendencia(pontos: list[tuple[str, float]]) -> dict | None:
    """2 trimestres mais recentes vs 2 anteriores - precisa dos 4 pontos da série travada
    (ORDEM_TRIMESTRES); com menos que isso, não dá pra comparar tendência (devolve None, nunca
    inventa). Mesma filosofia de `tela.dados._tendencia_detalhe`, replicada aqui de forma mínima
    porque este módulo é independente do Selo de Fundamentos (decisão do usuário)."""
    if len(pontos) < 4:
        return None
    antes = pontos[0][1] + pontos[1][1]
    depois = pontos[2][1] + pontos[3][1]
    return {"pontos": pontos, "somaAntes": antes, "somaDepois": depois, "caindo": depois < antes}


def _fmt(v: float, casas: int = 2) -> str:
    return f"{v:.{casas}f}".replace(".", ",")


def _fmt_bi(v: float) -> str:
    return _fmt(v / 1e9)


def _card_inadimplencia(reg: dict | None) -> dict | None:
    """Evolução (04/12/2026, PR de layout): com os 4 trimestres completos em `valor.serie` (mesmo
    formato de Lucro/ROE/Dividendo), o card ganha `pontos`/`somaAntes`/`somaDepois` (reusando
    `_serie_em_ordem`/`_tendencia` deste módulo) - só quando a inadimplência está de fato subindo
    (soma dos 2 últimos > soma dos 2 primeiros), nunca quando está estável/caindo. Sem os 4 pontos
    completos, cai pro bloco de texto antigo (1 ponto) - nunca barra com ponto inventado.

    `chave`/`tituloCurto`/`unidadePontos` (04/12/2026, padronização do alerta - pedido do usuário):
    identificam a MÉTRICA pra `tela.dados._alerta_bancario` casar com o motivo do Selo de
    Fundamentos (nunca duplica a mesma métrica) e formatar os valores das barras do jeito certo -
    sem mudar nenhum valor/fonte/texto já existente."""
    v = (reg or {}).get("valor") or {}
    pontos = _serie_em_ordem(v)
    tend = _tendencia(pontos)
    if tend:
        if tend["caindo"]:
            return None  # inadimplência caindo nos últimos trimestres - não é motivo de alerta
        ultimo_tri, ultimo_val = pontos[-1][0], pontos[-1][1]
        pct = _fmt(ultimo_val)
        return {
            "chave": "inadimplencia", "tituloCurto": "Inadimplência",
            "titulo": f"Inadimplência 90 dias - {pct}% ({ultimo_tri})",
            "linhaAlerta": f"Inadimplência alta ({pct}%)",
            "texto": "Inadimplência alta: mais clientes deixando de pagar há mais de 90 dias. Isso aumenta "
                    "o custo do crédito e derruba o lucro, o ROE e o dividendo.",
            "fontes": _fontes_por_trimestre(pontos),
            "pontos": [{"label": tri, "valor": val} for tri, val, *_ in pontos],
            "somaAntes": tend["somaAntes"], "somaDepois": tend["somaDepois"], "unidadePontos": "pct",
        }
    if not _numero(v.get("valor")) or not _fonte_completa(reg):
        return None
    pct = _fmt(v["valor"])
    periodo = v.get("periodo") or ""
    return {
        "chave": "inadimplencia", "tituloCurto": "Inadimplência",
        "titulo": f"Inadimplência 90 dias - {pct}%" + (f" ({periodo})" if periodo else ""),
        "linhaAlerta": f"Inadimplência alta ({pct}%)",
        "texto": "Inadimplência alta: mais clientes deixando de pagar há mais de 90 dias. Isso aumenta "
                "o custo do crédito e derruba o lucro, o ROE e o dividendo.",
        "fontes": [{"trimestre": periodo or None, "fonte": reg["fonte"], "link": reg["link"], "pagina": reg["pagina"]}],
        "valorUnico": float(v["valor"]), "triUnico": periodo or None,
    }


def _fontes_por_trimestre(pontos: list[tuple[str, float, str, str, str]]) -> list[dict]:
    """1 entrada por trimestre usado no card, cada uma com a fonte/link/página PRÓPRIA daquele
    trimestre - nunca uma fonte única "representando" os 4 (regra 2 da tarefa)."""
    return [{"trimestre": tri, "fonte": fonte, "link": link, "pagina": pagina}
            for tri, _v, fonte, link, pagina in pontos]


def _card_lucro(reg: dict | None) -> dict | None:
    pontos = _serie_em_ordem((reg or {}).get("valor"))
    tend = _tendencia(pontos)
    if not tend or not tend["caindo"]:
        return None
    atual = pontos[-1][1]
    # a queda é decidida comparando a SOMA dos 2 trimestres mais recentes com a SOMA dos 2
    # anteriores (mesma conta de `_tendencia`/`caindo`) - o texto tem que usar a MESMA comparação,
    # nunca trimestre-contra-trimestre-anterior isolado (bug achado em produção com SANB11: 2T26
    # 2,67 bi -> 3T26 2,83 bi SUBIU, mas o texto antigo dizia "redução" porque usava abs() em cima
    # de só esses 2 pontos, escondendo que o sinal era positivo).
    variacao = (tend["somaDepois"] / tend["somaAntes"] - 1) * 100 if tend["somaAntes"] else None
    return {
        "chave": "lucro", "tituloCurto": "Lucro",
        "titulo": "Lucro - " + " → ".join(f"R$ {_fmt_bi(v)} bi ({tri})" for tri, v, *_ in pontos),
        "linhaAlerta": f"Lucro em queda (R$ {_fmt_bi(atual)} bi)",
        "texto": f"Lucro em queda: R$ {_fmt_bi(atual)} bi no {pontos[-1][0]}"
                + (f", queda de {_fmt(abs(variacao), 1)}% nos 2 trimestres mais recentes "
                   "em relação aos 2 anteriores." if variacao is not None else "."),
        "fontes": _fontes_por_trimestre(pontos),
        "pontos": [{"label": tri, "valor": val} for tri, val, *_ in pontos],
        "somaAntes": tend["somaAntes"], "somaDepois": tend["somaDepois"], "unidadePontos": "bi",
    }


def _card_roe(reg: dict | None) -> dict | None:
    pontos = _serie_em_ordem((reg or {}).get("valor"))
    tend = _tendencia(pontos)
    if not tend or not tend["caindo"]:
        return None
    primeiro_tri, primeiro_val = pontos[0][0], pontos[0][1]
    ultimo_tri, ultimo_val = pontos[-1][0], pontos[-1][1]
    return {
        "chave": "roe", "tituloCurto": "ROE",
        "titulo": f"ROE - {_fmt(ultimo_val, 1)}% ({ultimo_tri})",
        "linhaAlerta": f"ROE em queda ({_fmt(ultimo_val, 1)}%)",
        "texto": f"ROE em queda: {_fmt(ultimo_val, 1)}% no {ultimo_tri}, abaixo dos {_fmt(primeiro_val, 1)}% do "
                f"{primeiro_tri}. Lucro menor para o mesmo patrimônio.",
        "fontes": _fontes_por_trimestre(pontos),
        "pontos": [{"label": tri, "valor": val} for tri, val, *_ in pontos],
        "somaAntes": tend["somaAntes"], "somaDepois": tend["somaDepois"], "unidadePontos": "pct1",
    }


def _card_dividendo(reg: dict | None) -> dict | None:
    pontos = _serie_em_ordem((reg or {}).get("valor"))
    tend = _tendencia(pontos)
    if not tend or not tend["caindo"]:
        return None
    ultimo_tri, ultimo_val = pontos[-1][0], pontos[-1][1]
    return {
        "chave": "dividendo", "tituloCurto": "Dividendo",
        "titulo": "Dividendo - " + " → ".join(f"R$ {_fmt(v)} ({tri})" for tri, v, *_ in pontos),
        "linhaAlerta": f"Dividendo reduzido (R$ {_fmt(ultimo_val)})",
        "texto": f"Dividendo reduzido: R$ {_fmt(ultimo_val)} por ação no {ultimo_tri}. "
                "Lucro menor gera dividendo menor.",
        "fontes": _fontes_por_trimestre(pontos),
        "pontos": [{"label": tri, "valor": val} for tri, val, *_ in pontos],
        "somaAntes": tend["somaAntes"], "somaDepois": tend["somaDepois"], "unidadePontos": "reais",
    }


def _eh_banco_ou_tem_inadimplencia(ticker_curto: str, info: dict | None, hoje: dt.date,
                                   dados: dict | None) -> bool:
    """Mesmo fix de `tela.dados._eh_banco_ou_tem_inadimplencia` (04/12/2026, bug achado em
    produção: `eh_banco(info)` depende do Yahoo devolver sector/industry, que no Streamlit Cloud
    às vezes vem vazio) - duplicado aqui de propósito (módulo independente, não importa de
    tela.dados). Considera banco também quando já existe registro completo de
    banco_inadimplencia_90d - só banco de verdade tem esse campo salvo."""
    if eh_banco(info):
        return True
    reg = _registro(ticker_curto.upper(), "banco_inadimplencia_90d", hoje, dados)
    return bool(reg) and _fonte_completa(reg)


def montar_alerta(ticker_curto: str, nome_banco: str, info: dict | None, hoje: dt.date | None = None,
                  dados: dict | None = None) -> dict | None:
    """"Alerta - [Nome do Banco]" + os cards correspondentes - SÓ os critérios que realmente
    piora(ra)m (mesmo padrão do Selo de Fundamentos: nada ruim = bloco inteiro não aparece).
    Nunca lê banco.json/override.py; só utils/biblioteca.json. "Banco" aqui é
    `_eh_banco_ou_tem_inadimplencia` (04/12/2026) - não depende só do Yahoo."""
    hoje = hoje or dt.date.today()
    if not _eh_banco_ou_tem_inadimplencia(ticker_curto, info, hoje, dados):
        return None
    ticker = ticker_curto.upper()
    reg_inad = _registro(ticker, "banco_inadimplencia_90d", hoje, dados)
    reg_lucro = _registro(ticker, "banco_lucro_trimestral", hoje, dados)
    reg_roe = _registro(ticker, "banco_roe", hoje, dados)
    reg_div = _registro(ticker, "banco_dividendo_por_acao", hoje, dados)

    cards = [c for c in (
        _card_inadimplencia(reg_inad), _card_lucro(reg_lucro), _card_roe(reg_roe), _card_dividendo(reg_div),
    ) if c is not None]
    if not cards:
        return None
    return {"nomeBanco": nome_banco, "cards": cards}


def montar_banco_biblioteca(ticker_curto: str, info: dict | None, hoje: dt.date | None = None,
                            dados: dict | None = None) -> dict | None:
    """6 indicadores (sem inadimplência) lidos de `biblioteca.json`, cada um só com fonte+link+
    página - igual à regra do Bloco Banco existente, mas lendo de outro arquivo (decisão do
    usuário). Linha sem fonte/link/página some; sem nenhuma linha, bloco inteiro não aparece."""
    if not eh_banco(info):
        return None
    hoje = hoje or dt.date.today()
    ticker = ticker_curto.upper()
    linhas = []
    for campo, rotulo in INDICADORES_GRUPO2:
        reg = _registro(ticker, campo, hoje, dados)
        if not reg:
            continue
        v = reg.get("valor") or {}
        if not _numero(v.get("valor")) or not _fonte_completa(reg):
            continue
        linhas.append({
            "chave": campo, "rotulo": rotulo, "valor": float(v["valor"]),
            "unidade": str(v.get("unidade") or ""), "periodo": str(v.get("periodo") or ""),
            "fonte": str(reg["fonte"]), "link": str(reg["link"]), "pagina": str(reg["pagina"]),
        })
    if not linhas:
        return None
    return {"linhas": linhas}
