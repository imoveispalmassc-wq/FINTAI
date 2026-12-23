"""Balanço estruturado da CVM para o Alerta de Risco (empresas não-financeiras).

Fonte dos 4 indicadores de `utils/risco_naofinanceiro.py` - SÓ dado estruturado da CVM (Balanço
Patrimonial + DRE + DFC dos ITR/DFP), nunca Brapi/Yahoo (CLAUDE.md 3.9, mesma regra de
`utils/dados_fixos.py`). Mesmo padrão de `utils/contabil_br.json`: 1 `fonte`/`url`/`data` por
TRIMESTRE (o release cobre o balanço inteiro, não faz sentido uma fonte por campo, diferente de
`utils/banco.json` que junta indicadores de documentos variados).

ESTADO ATUAL (07/12/2026): `utils/balanco_cvm.json` começa VAZIO. Preencher um ticker aqui exige
os 8 campos brutos abaixo por trimestre, com fonte oficial (CVM/RI) - à mão (mesmo processo que
`utils/banco.json` teve antes do `fetch_banco.py` automatizar bancos) ou por um robô futuro
equivalente a `utils/fetch_banco.py`, ainda não construído nesta sessão. Sem registro, o Alerta de
Risco simplesmente não aparece pra aquele ticker (regra 2.1: nunca inventa número pra preencher a
lacuna).

Campos brutos por trimestre (todos em R$, nunca ajustado):
    receita_liquida, lucro_bruto, lucro_operacional, depreciacao_amortizacao,
    divida_bruta, caixa_equivalentes, ativo_circulante, passivo_circulante, fco
Derivados (nunca gravados, sempre recalculados daqui):
    divida_liquida = divida_bruta - caixa_equivalentes (FOTO, data do trimestre)
    ebitda_aproximado = SOMA dos ÚLTIMOS 4 TRIMESTRES CONSECUTIVOS de
        (lucro_operacional + depreciacao_amortizacao) - TTM, nunca 1 trimestre isolado (correção
        07/12/2026, achada ao montar o robô da CVM: Dívida é uma FOTO e EBITDA é um FLUXO anual;
        comparar a foto com só 1 trimestre de fluxo inflava o múltiplo em ~4x). Precisa dos 3
        trimestres consecutivos ANTERIORES ao atual (mesmos campos completos); sem eles, sem dado
        - nunca estima/anualiza um trimestre só multiplicando por 4.
    divida_ebitda = divida_liquida / ebitda_aproximado (ebitda_aproximado <= 0 -> sem dado,
        nunca divide por zero/negativo pra não gerar um múltiplo sem sentido)
    margem_bruta = lucro_bruto / receita_liquida (fração, "x1"/"pct1" na tela já multiplicam)
    liquidez_corrente = ativo_circulante / passivo_circulante
    fco = direto do campo (já é um fluxo trimestral, não precisa de TTM)
"""

from __future__ import annotations

import json
from pathlib import Path

ARQ_BALANCO_CVM = Path(__file__).parent / "balanco_cvm.json"

CAMPOS_BRUTOS = (
    "receita_liquida", "lucro_bruto", "lucro_operacional", "depreciacao_amortizacao",
    "divida_bruta", "caixa_equivalentes", "ativo_circulante", "passivo_circulante", "fco",
)


def carregar(caminho: Path = ARQ_BALANCO_CVM) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v


def _trimestre_valido(t: dict) -> bool:
    if not isinstance(t, dict) or not str(t.get("tri") or "").strip():
        return False
    if not str(t.get("fonte") or "").strip() or not str(t.get("link") or "").strip():
        return False
    return any(_numero(t.get(c)) for c in CAMPOS_BRUTOS)


def _ebitda_ttm(trimestres: list[dict], indice: int) -> float | None:
    """Soma de (lucro_operacional + depreciacao_amortizacao) dos 4 trimestres CONSECUTIVOS
    terminando em `trimestres[indice]` (incluso). Precisa dos 3 anteriores no array completo -
    por isso quem chama passa todo o histórico válido, não só a janela de 8 que vai exibir."""
    if indice < 3:
        return None
    soma = 0.0
    for t in trimestres[indice - 3: indice + 1]:
        lucro_op, dep_am = t.get("lucro_operacional"), t.get("depreciacao_amortizacao")
        if not (_numero(lucro_op) and _numero(dep_am)):
            return None
        soma += lucro_op + dep_am
    return soma


def _derivar(trimestres: list[dict], indice: int) -> dict:
    """`trimestres[indice]` -> {chave_indicador: valor|None}. Só calcula quando TODOS os campos
    que aquele indicador precisa são números reais - faltou um, o indicador fica None pra esse
    trimestre (regra 2.3: dado ausente some, nunca vira 0 nem é estimado)."""
    t = trimestres[indice]
    r = {chave: None for chave in ("divida_ebitda", "fco", "margem_bruta", "liquidez_corrente")}
    r["divida_ebitda_composicao"] = None
    divida_bruta, caixa = t.get("divida_bruta"), t.get("caixa_equivalentes")
    if _numero(divida_bruta) and _numero(caixa):
        ebitda_ttm = _ebitda_ttm(trimestres, indice)
        if ebitda_ttm is not None and ebitda_ttm > 0:
            r["divida_ebitda"] = (divida_bruta - caixa) / ebitda_ttm
            # Composição (empréstimo x arrendamento IFRS 16) pra tela nunca esconder num número só
            # (pedido do usuário, 07/12/2026, achado com LREN3) - só anexada quando o indicador
            # em si deu pra calcular, nunca inventada à parte.
            r["divida_ebitda_composicao"] = t.get("divida_bruta_composicao")
    if _numero(t.get("fco")):
        r["fco"] = t["fco"]
    lucro_bruto, receita = t.get("lucro_bruto"), t.get("receita_liquida")
    if _numero(lucro_bruto) and _numero(receita) and receita > 0:
        r["margem_bruta"] = lucro_bruto / receita * 100
    ativo_c, passivo_c = t.get("ativo_circulante"), t.get("passivo_circulante")
    if _numero(ativo_c) and _numero(passivo_c) and passivo_c > 0:
        r["liquidez_corrente"] = ativo_c / passivo_c
    return r


def indicadores_do_ticker(ticker_curto: str, base: dict | None = None) -> dict[str, list[dict]]:
    """{chave_indicador: [{"tri","valor"}, ...]} em ordem cronológica, pronto pra
    `utils.risco_naofinanceiro.montar_alerta_risco`. Ticker sem registro -> todas as listas
    vazias (o chamador trata isso como "sem dado nenhum", devolvendo None).

    Usa TODO o histórico válido (não só os últimos 8) pra poder calcular o EBITDA TTM do mais
    antigo dos 8 exibidos - só a SAÍDA é cortada pros últimos 8 trimestres."""
    base = carregar() if base is None else base
    reg = base.get(ticker_curto.upper()) or {}
    trimestres = [t for t in (reg.get("trimestres") or []) if _trimestre_valido(t)]
    saida: dict[str, list[dict]] = {"divida_ebitda": [], "fco": [], "margem_bruta": [], "liquidez_corrente": []}
    inicio_janela = max(0, len(trimestres) - 8)
    for i in range(inicio_janela, len(trimestres)):
        derivados = _derivar(trimestres, i)
        for chave in saida:
            valor = derivados.get(chave)
            if valor is None:
                continue
            ponto = {"tri": trimestres[i]["tri"], "valor": valor}
            if chave == "divida_ebitda":
                ponto["composicao"] = derivados.get("divida_ebitda_composicao")
            saida[chave].append(ponto)
    return saida


def indicadores_12m(ticker_curto: str, lucro_12m: float | None = None, lucro_ate: str | None = None, base: dict | None = None) -> dict | None:
    """Cards "Margem líquida" e "Dívida líquida ÷ EBITDA" (pedido do usuário, 23/12/2026), dos últimos 4 trimestres SEGUIDOS.
    `lucro_12m`/`lucro_ate` (DD/MM/AAAA) = lucro oficial do card "Lucro líquido (12 meses)": a margem só sai se for do mesmo
    período da receita. Mesma conta de dívida do alerta de risco (`_derivar`). Nada calculável: None."""
    base = carregar() if base is None else base
    reg = base.get(ticker_curto.upper()) or {}
    trimestres = [t for t in (reg.get("trimestres") or []) if _trimestre_valido(t)]
    fins = [str(t.get("fim") or "") for t in trimestres[-4:]]
    try:
        meses = [int(f[:4]) * 12 + int(f[5:7]) for f in fins]
    except ValueError:
        return None
    if len(fins) < 4 or [m - meses[0] for m in meses] != [0, 3, 6, 9]:
        return None
    ultimo, ate = trimestres[-1], "/".join(reversed(fins[-1].split("-")))
    r = {"ate": ate, "fonte": ultimo["fonte"], "link": str(ultimo["link"]).replace("http://", "https://"),
         "margem": None, "receita": None, "dividaEbitda": None, "dividaLiquida": None, "ebitda": None}
    receitas = [t.get("receita_liquida") for t in trimestres[-4:]]
    if all(_numero(v) for v in receitas) and sum(receitas) > 0 and _numero(lucro_12m) and lucro_ate == ate:
        r.update(receita=sum(receitas), margem=lucro_12m / sum(receitas) * 100)
    multiplo = _derivar(trimestres, len(trimestres) - 1)["divida_ebitda"]
    if multiplo is not None:
        r.update(dividaEbitda=multiplo, dividaLiquida=ultimo["divida_bruta"] - ultimo["caixa_equivalentes"],
                 ebitda=_ebitda_ttm(trimestres, len(trimestres) - 1))
    return r if r["margem"] is not None or r["dividaEbitda"] is not None else None
