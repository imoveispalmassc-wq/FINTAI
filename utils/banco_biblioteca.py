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
    banco_inadimplencia_90d   -> {valor, unidade, periodo}               (ponto único)
    banco_lucro_trimestral    -> {serie: {"4T25": v, ...}, periodoAtual} (série de 4 trimestres)
    banco_roe                 -> {serie: {...}, periodoAtual}            (série de 4 trimestres)
    banco_dividendo_por_acao  -> {serie: {...}, periodoAtual}            (série de 4 trimestres)

Grupo 2 (Banco - Biblioteca, 6 indicadores, sem inadimplência):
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


def _serie_em_ordem(valor: dict | None) -> list[tuple[str, float]]:
    """Devolve [(trimestre, valor), ...] na ordem travada (ORDEM_TRIMESTRES), só com os pontos
    que existem de verdade na série salva - nunca completa um trimestre faltante."""
    serie = (valor or {}).get("serie") or {}
    return [(tri, serie[tri]) for tri in ORDEM_TRIMESTRES if _numero(serie.get(tri))]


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
    v = (reg or {}).get("valor") or {}
    if not _numero(v.get("valor")) or not _fonte_completa(reg):
        return None
    pct = _fmt(v["valor"])
    periodo = v.get("periodo") or ""
    # Sem série de 4 trimestres pra comparar tendência (pedida só pra lucro/ROE/dividendo): o
    # card é um ALERTA informativo sempre que o dado existir com fonte - o próprio texto já
    # explica o efeito, nunca inventa uma tendência sem os pontos pra provar.
    return {
        "titulo": f"Inadimplência 90 dias - {pct}%" + (f" ({periodo})" if periodo else ""),
        "linhaAlerta": f"Inadimplência alta ({pct}%)",
        "texto": "Inadimplência alta: mais clientes deixando de pagar há mais de 90 dias. Isso aumenta "
                "o custo do crédito e derruba o lucro, o ROE e o dividendo.",
        "fonte": reg.get("fonte"), "link": reg.get("link"), "pagina": reg.get("pagina"),
    }


def _card_lucro(reg: dict | None) -> dict | None:
    if not _fonte_completa(reg):
        return None
    pontos = _serie_em_ordem((reg or {}).get("valor"))
    tend = _tendencia(pontos)
    if not tend or not tend["caindo"]:
        return None
    anterior, atual = pontos[-2][1], pontos[-1][1]
    variacao = (atual / anterior - 1) * 100 if anterior else None
    return {
        "titulo": "Lucro - " + " → ".join(f"R$ {_fmt_bi(v)} bi ({tri})" for tri, v in pontos),
        "linhaAlerta": f"Lucro em queda (R$ {_fmt_bi(atual)} bi)",
        "texto": f"Lucro em queda: R$ {_fmt_bi(atual)} bi no {pontos[-1][0]}"
                + (f", redução de {_fmt(abs(variacao), 1)}% em relação ao trimestre anterior." if variacao is not None else "."),
        "fonte": (reg or {}).get("fonte"), "link": (reg or {}).get("link"), "pagina": (reg or {}).get("pagina"),
    }


def _card_roe(reg: dict | None) -> dict | None:
    if not _fonte_completa(reg):
        return None
    pontos = _serie_em_ordem((reg or {}).get("valor"))
    tend = _tendencia(pontos)
    if not tend or not tend["caindo"]:
        return None
    primeiro_tri, primeiro_val = pontos[0]
    ultimo_tri, ultimo_val = pontos[-1]
    return {
        "titulo": f"ROE - {_fmt(ultimo_val, 1)}% ({ultimo_tri})",
        "linhaAlerta": f"ROE em queda ({_fmt(ultimo_val, 1)}%)",
        "texto": f"ROE em queda: {_fmt(ultimo_val, 1)}% no {ultimo_tri}, abaixo dos {_fmt(primeiro_val, 1)}% do "
                f"{primeiro_tri}. Lucro menor para o mesmo patrimônio.",
        "fonte": (reg or {}).get("fonte"), "link": (reg or {}).get("link"), "pagina": (reg or {}).get("pagina"),
    }


def _card_dividendo(reg: dict | None) -> dict | None:
    if not _fonte_completa(reg):
        return None
    pontos = _serie_em_ordem((reg or {}).get("valor"))
    tend = _tendencia(pontos)
    if not tend or not tend["caindo"]:
        return None
    ultimo_tri, ultimo_val = pontos[-1]
    return {
        "titulo": "Dividendo - " + " → ".join(f"R$ {_fmt(v)} ({tri})" for tri, v in pontos),
        "linhaAlerta": f"Dividendo reduzido (R$ {_fmt(ultimo_val)})",
        "texto": f"Dividendo reduzido: R$ {_fmt(ultimo_val)} por ação no {ultimo_tri}. "
                "Lucro menor gera dividendo menor.",
        "fonte": (reg or {}).get("fonte"), "link": (reg or {}).get("link"), "pagina": (reg or {}).get("pagina"),
    }


def montar_alerta(ticker_curto: str, nome_banco: str, info: dict | None, hoje: dt.date | None = None,
                  dados: dict | None = None) -> dict | None:
    """"Alerta - [Nome do Banco]" + os cards correspondentes - SÓ os critérios que realmente
    piora(ra)m (mesmo padrão do Selo de Fundamentos: nada ruim = bloco inteiro não aparece).
    Nunca lê banco.json/override.py; só utils/biblioteca.json."""
    if not eh_banco(info):
        return None
    hoje = hoje or dt.date.today()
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
