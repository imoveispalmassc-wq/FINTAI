"""Alerta de Risco - Modo Conservador, para empresas NÃO-financeiras (ver CLAUDE.md).

Mesma ideia do Selo de Fundamentos/alerta bancário (seção 3.10/5.4), mas pra um problema
diferente: uma empresa pode estar na Faixa inferior de preço (modo Conservador) e mesmo assim
ser arriscada se os fundamentos do BALANÇO (não só o lucro) estiverem fora do padrão da própria
empresa. Nunca diz "compre"/"não compre" - só aponta o indicador fora do histórico.

4 indicadores, só de dado estruturado da CVM (nunca Brapi/Yahoo como fonte gravada - CLAUDE.md
3.9, mesma regra de `utils/dados_fixos.py`):
    - Dívida Líquida / EBITDA aproximado CVM (lucro operacional + depreciação/amortização -
      "aproximado" porque não é o EBITDA ajustado que a empresa divulga no release)
    - Fluxo de Caixa Operacional (FCO)
    - Margem Bruta
    - Liquidez Corrente (Ativo circulante / Passivo circulante)

Disparo: SEMPRE contra a própria série histórica da empresa (últimos 8 trimestres) - nunca um
número de corte fixo por setor (regra do usuário, para não inventar um "padrão de mercado" que a
CVM não valida por ativo):
    - Dívida Líq/EBITDA: valor atual acima do percentil 75 da própria série (mín. 4 trimestres).
    - FCO: negativo nos 2 trimestres mais recentes seguidos (mín. 2 trimestres).
    - Margem Bruta: abaixo de média(8T) - 1 desvio padrão (mín. 4 trimestres).
    - Liquidez Corrente: abaixo de média(8T) - 1 desvio padrão (mín. 4 trimestres) - TROCADO do
      limiar fixo <1,0 (achado real do usuário, 07/12/2026, testando com PETR4: Liquidez Corrente
      estruturalmente <1 pela natureza do negócio da empresa deixava o selo amarelo PRA SEMPRE,
      mesmo com a liquidez melhorando trimestre a trimestre - não é "fora do padrão da própria
      empresa", é só a empresa sendo ela mesma). Mesma regra dos outros 3: só dispara quando o
      indicador PIORA vs. o próprio histórico, nunca contra um número de corte fixo por setor.

Cor do badge: amarelo (1 indicador fora do padrão), vermelho (2+), sem selo (nenhum fora do
padrão) ou cinza "dado não validado". CINZA é a trava principal (bug corrigido, 07/12/2026,
achado pelo usuário comparando o print do teste com o JSON vazio): falta QUALQUER UM dos 4
indicadores OU qualquer um tem menos de 8 trimestres -> cinza, SEM bloco de motivos, mesmo que os
outros 3 já dessem pra avaliar. Nunca mistura "avalio com o que tenho" com "preciso dos 4
completos" - um resultado amarelo/vermelho parcial (ex. só Liquidez Corrente com 1 trimestre,
os outros 3 ausentes) passaria a impressão errada de que os outros 3 foram checados e estão OK,
quando na verdade nem entraram na conta. Registro vazio (`utils/balanco_cvm.json` com `{}` ou ticker sem entrada) também cai aqui - nunca
"some" (diferente da maioria dos dados do app: aqui a FALTA do dado é em si um aviso, "ainda não
dá pra confiar nesse ticker", que o usuário quer ver, não esconder).

Esta função NUNCA dispara por PDF do RI - ver `utils/risco_pdf_ri.py`, que só extrai contexto
(Backlog/Distratos/Estoque parado), mostrado abaixo do alerta, nunca como gatilho.
"""

from __future__ import annotations

import statistics
from typing import TypedDict


class Ponto(TypedDict):
    tri: str
    valor: float | None


CHAVES = ("divida_ebitda", "fco", "margem_bruta", "liquidez_corrente")

TITULOS_CURTOS = {
    "divida_ebitda": "Dívida Líq/EBITDA",
    "fco": "FCO",
    "margem_bruta": "Margem Bruta",
    "liquidez_corrente": "Liquidez Corrente",
}

# unidadePontos: chave lida por tela/detalhe.js (FMT_PONTOS) pra formatar cada barra.
UNIDADES_PONTOS = {
    "divida_ebitda": "x1",        # "2,1x"
    "fco": "bi",                  # "R$ 1,23 bi"
    "margem_bruta": "pct1",       # "34,5%"
    "liquidez_corrente": "dec2",  # "1,23"
}

MIN_TRIMESTRES_PERCENTIL = 4
MIN_TRIMESTRES_MEDIA = 4
MIN_TRIMESTRES_FCO = 2
PERCENTIL_CORTE_DIVIDA_EBITDA = 75
# Trava de cinza (07/12/2026): exige os 8 trimestres nos 4 indicadores pra avaliar QUALQUER UM -
# maior que os mínimos de cada `avaliar_*` acima (esses continuam valendo como segurança interna
# de cada função, caso chamada fora desta trava, mas nunca são o bastante sozinhos aqui).
MIN_TRIMESTRES_COMPLETO = 8


def _percentil_proprio(valor: float, serie: list[float]) -> float:
    """Percentil (0-100) do `valor` dentro da própria `serie` (inclui o valor atual nela)."""
    ordenada = sorted(serie)
    menores_iguais = sum(1 for v in ordenada if v <= valor)
    return menores_iguais / len(ordenada) * 100


def _media_desvio(serie: list[float]) -> tuple[float | None, float | None]:
    if len(serie) < 2:
        return None, None
    return statistics.mean(serie), statistics.pstdev(serie)


def avaliar_divida_ebitda(valores: list[float]) -> dict | None:
    """`valores`: série cronológica (mais recente por último). None = dado insuficiente.

    Trava de caixa líquido (achado real do usuário, 07/12/2026, testando com WEGE3): o EBITDA
    aproximado usado aqui (`utils.balanco_cvm._derivar`) já garante denominador > 0, então o SINAL
    da razão é só o sinal da Dívida Líquida. Atual <= 0 (empresa com caixa líquido, dívida menor
    que o caixa) NUNCA dispara, mesmo que o percentil dentro da própria série (que pode oscilar
    perto de zero por ruído, sem tendência real) passe de 75 - caixa líquido não é risco de
    alavancagem, não interessa se "subiu" dentro do próprio ruído estatístico."""
    if len(valores) < MIN_TRIMESTRES_PERCENTIL:
        return None
    atual = valores[-1]
    if atual <= 0:
        return {"disparou": False, "percentil": None, "atual": atual}
    p = _percentil_proprio(atual, valores)
    return {"disparou": p > PERCENTIL_CORTE_DIVIDA_EBITDA, "percentil": p, "atual": atual}


def avaliar_fco(valores: list[float]) -> dict | None:
    if len(valores) < MIN_TRIMESTRES_FCO:
        return None
    ultimos2 = valores[-2:]
    return {"disparou": all(v < 0 for v in ultimos2), "atual": valores[-1]}


def avaliar_margem_bruta(valores: list[float]) -> dict | None:
    if len(valores) < MIN_TRIMESTRES_MEDIA:
        return None
    atual = valores[-1]
    media, desvio = _media_desvio(valores)
    if media is None or desvio is None:
        return None
    limite = media - desvio
    return {"disparou": atual < limite, "atual": atual, "media": media, "desvio": desvio, "limite": limite}


QUEDA_FORTE_1_TRIMESTRE = 0.05  # 5% abaixo do próprio corte já dispara sem precisar do 2º trimestre


def avaliar_liquidez_corrente(valores: list[float]) -> dict | None:
    """Mesma régua de `avaliar_margem_bruta` (abaixo de média(8T) - 1 desvio) - trocado do limiar
    fixo <1,0 (achado real do usuário, 07/12/2026, testando com PETR4: empresa com Liquidez
    Corrente estruturalmente <1 pela natureza do negócio ficaria amarela PRA SEMPRE).

    Trava de ruído de 1 trimestre só (achado real do usuário, 07/12/2026, testando com WEGE3: série
    historicamente muito estável faz "1 desvio" ser um corte apertado, e uma oscilação normal de
    ~1% já cruzava) - dispara só com 2 trimestres CONSECUTIVOS abaixo do corte, OU 1 trimestre só
    se a queda for forte (mais de 5% abaixo do próprio corte, não só 1 ponto abaixo por pouco)."""
    if len(valores) < MIN_TRIMESTRES_MEDIA:
        return None
    atual = valores[-1]
    media, desvio = _media_desvio(valores)
    if media is None or desvio is None:
        return None
    limite = media - desvio
    penultimo = valores[-2] if len(valores) >= 2 else None
    dois_seguidos = atual < limite and penultimo is not None and penultimo < limite
    queda_forte = atual < limite - abs(limite) * QUEDA_FORTE_1_TRIMESTRE
    disparou = dois_seguidos or queda_forte
    return {"disparou": disparou, "atual": atual, "media": media, "desvio": desvio, "limite": limite}


_AVALIADORES = {
    "divida_ebitda": avaliar_divida_ebitda,
    "fco": avaliar_fco,
    "margem_bruta": avaliar_margem_bruta,
    "liquidez_corrente": avaliar_liquidez_corrente,
}


def _fmt_x(v: float) -> str:
    return f"{v:.1f}".replace(".", ",") + "x"


def _fmt_pct(v: float) -> str:
    return f"{v:.1f}".replace(".", ",") + "%"


def _fmt_bi(v: float) -> str:
    return f"R$ {v / 1e9:.2f}".replace(".", ",") + " bi"


def _fmt_dec(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def _frase_composicao(composicao: dict | None) -> str:
    """Detalhamento da Dívida Bruta (pedido do usuário, 07/12/2026, achado com LREN3: arrendamento
    IFRS 16 pode ser maior que o empréstimo tradicional) - nunca esconde a composição num número
    só, mesmo quando falta (empresa sem o dado de composição salvo)."""
    if not composicao:
        return ""
    emp, arr = composicao.get("emprestimos"), composicao.get("arrendamento")
    if emp is None or arr is None:
        return ""
    return f" Dívida Bruta: {_fmt_bi(emp)} empréstimos + {_fmt_bi(arr)} arrendamento (IFRS 16)."


def _frase(chave: str, pontos: list[Ponto], disparou: bool) -> str:
    ultimo = pontos[-1]
    primeiro = pontos[0]
    nota_ebitda = " EBITDA aproximado CVM, não é o EBITDA ajustado do release."
    if chave == "divida_ebitda":
        composicao = _frase_composicao(ultimo.get("composicao"))
        if disparou:
            return (f"Dívida Líquida / EBITDA em alta: {_fmt_x(ultimo['valor'])} no {ultimo['tri']}, "
                    f"acima dos {_fmt_x(primeiro['valor'])} do {primeiro['tri']}. Dívida crescendo mais "
                    f"que o lucro operacional.{nota_ebitda}{composicao}")
        return (f"Dívida Líquida / EBITDA: {_fmt_x(ultimo['valor'])} no {ultimo['tri']}, dentro do "
               f"padrão histórico da própria empresa.{nota_ebitda}{composicao}")
    if chave == "fco":
        if disparou:
            return (f"Fluxo de Caixa Operacional negativo por 2 trimestres seguidos: "
                    f"{_fmt_bi(ultimo['valor'])} no {ultimo['tri']}. Empresa queimando caixa na operação.")
        return (f"Fluxo de Caixa Operacional: {_fmt_bi(ultimo['valor'])} no {ultimo['tri']}, sem 2 "
               "trimestres seguidos negativos.")
    if chave == "margem_bruta":
        if disparou:
            return (f"Margem Bruta em queda: {_fmt_pct(ultimo['valor'])} no {ultimo['tri']}, abaixo do "
                    "padrão dos últimos 8 trimestres da própria empresa.")
        return (f"Margem Bruta: {_fmt_pct(ultimo['valor'])} no {ultimo['tri']}, dentro do padrão "
               "histórico da própria empresa.")
    if chave == "liquidez_corrente":
        if disparou:
            return (f"Liquidez Corrente em queda: {_fmt_dec(ultimo['valor'])} no {ultimo['tri']}, abaixo do "
                    "padrão dos últimos 8 trimestres da própria empresa.")
        return (f"Liquidez Corrente: {_fmt_dec(ultimo['valor'])} no {ultimo['tri']}, dentro do padrão "
               "histórico da própria empresa.")
    return ""


_CINZA = {"nivel": "cinza", "titulo": "Dado não validado",
         "subtexto": "Trimestres insuficientes da CVM para avaliar os 4 indicadores de risco.",
         "motivos": []}


def montar_alerta_risco(indicadores: dict[str, list[Ponto]]) -> dict:
    """`indicadores`: {chave: [{"tri","valor"}, ...]} em ordem cronológica (mais recente por
    último) - chaves ausentes ou vazias contam como "sem dado" pra aquele indicador (nunca
    inventa pontos que não existem).

    NUNCA devolve None (correção de bug, 07/12/2026: o usuário pegou um print com badge VERMELHO
    pedindo dado sintético que eu já tinha revertido do repo, e perguntou certo - "e se o JSON
    estiver vazio?" A versão anterior devolvia None nesse caso (a tela não mostrava nada), o que
    por si só já não era o pedido original de "cinza = dado não validado" sempre que faltar dado -
    só decidia cinza quando havia ALGUM ponto solto em algum indicador, um meio-termo que o
    usuário não pediu). Regra agora, única e sem exceção: falta QUALQUER UM dos 4 indicadores OU
    algum tem menos de `MIN_TRIMESTRES_COMPLETO` (8) trimestres -> cinza, SEM bloco de motivos,
    mesmo que os outros 3 já dessem pra avaliar - nunca um resultado amarelo/vermelho "parcial"
    que pareça ter checado os 4 quando só conferiu 1 ou 2."""
    pontos_validos: dict[str, list[Ponto]] = {
        chave: [p for p in (indicadores.get(chave) or []) if p.get("valor") is not None]
        for chave in CHAVES
    }
    if any(len(pontos_validos[c]) < MIN_TRIMESTRES_COMPLETO for c in CHAVES):
        return dict(_CINZA)

    avaliacoes = {chave: _AVALIADORES[chave]([p["valor"] for p in pontos_validos[chave]]) for chave in CHAVES}
    # Com os 8 trimestres garantidos acima, nenhuma `avaliar_*` deveria devolver None - mas por
    # segurança (ela tem seus próprios mínimos internos, menores), uma eventual None aqui também
    # vira cinza, nunca um "disparou" inventado.
    if any(av is None for av in avaliacoes.values()):
        return dict(_CINZA)

    disparados = [c for c in CHAVES if avaliacoes[c]["disparou"]]
    motivos = []
    for chave in CHAVES:
        if chave not in disparados:
            continue
        pontos = pontos_validos[chave][-4:]
        valores = [p["valor"] for p in pontos]
        motivos.append({
            "chave": chave,
            "tituloCurto": TITULOS_CURTOS[chave],
            "pontos": [{"label": p["tri"], "valor": p["valor"]} for p in pontos],
            "somaAntes": sum(valores[:2]) if len(valores) >= 2 else None,
            "somaDepois": sum(valores[-2:]) if len(valores) >= 2 else None,
            "unidadePontos": UNIDADES_PONTOS[chave],
            "frase": _frase(chave, pontos, True),
        })

    n = len(disparados)
    if n == 0:
        return {"nivel": None, "titulo": None, "subtexto": None, "motivos": []}
    if n == 1:
        rotulo = TITULOS_CURTOS[disparados[0]]
        nivel, titulo = "amarelo", f"Atenção: {rotulo} fora do padrão histórico"
        subtexto = "Indicador fora do padrão histórico da própria empresa."
    else:
        nivel, titulo = "vermelho", "Atenção: indicadores fora do padrão histórico"
        subtexto = f"{n} indicadores fora do padrão histórico da própria empresa."
    return {"nivel": nivel, "titulo": titulo, "subtexto": subtexto, "motivos": motivos}
