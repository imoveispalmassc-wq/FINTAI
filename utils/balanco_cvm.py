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
    divida_liquida = divida_bruta - caixa_equivalentes
    ebitda_aproximado = lucro_operacional + depreciacao_amortizacao
    divida_ebitda = divida_liquida / ebitda_aproximado (ebitda_aproximado <= 0 -> sem dado,
        nunca divide por zero/negativo pra não gerar um múltiplo sem sentido)
    margem_bruta = lucro_bruto / receita_liquida (fração, "x1"/"pct1" na tela já multiplicam)
    liquidez_corrente = ativo_circulante / passivo_circulante
    fco = direto do campo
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


def _derivar(t: dict) -> dict:
    """1 trimestre bruto -> {chave_indicador: valor|None}. Só calcula quando TODOS os campos que
    aquele indicador precisa são números reais - faltou um, o indicador fica None pra esse
    trimestre (regra 2.3: dado ausente some, nunca vira 0 nem é estimado)."""
    r = {chave: None for chave in ("divida_ebitda", "fco", "margem_bruta", "liquidez_corrente")}
    divida_bruta, caixa = t.get("divida_bruta"), t.get("caixa_equivalentes")
    lucro_op, dep_am = t.get("lucro_operacional"), t.get("depreciacao_amortizacao")
    if _numero(divida_bruta) and _numero(caixa) and _numero(lucro_op) and _numero(dep_am):
        ebitda_aprox = lucro_op + dep_am
        if ebitda_aprox > 0:
            r["divida_ebitda"] = (divida_bruta - caixa) / ebitda_aprox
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
    vazias (o chamador trata isso como "sem dado nenhum", devolvendo None)."""
    base = carregar() if base is None else base
    reg = base.get(ticker_curto.upper()) or {}
    trimestres = [t for t in (reg.get("trimestres") or []) if _trimestre_valido(t)]
    saida: dict[str, list[dict]] = {"divida_ebitda": [], "fco": [], "margem_bruta": [], "liquidez_corrente": []}
    for t in trimestres[-8:]:
        derivados = _derivar(t)
        for chave, valor in derivados.items():
            if valor is not None:
                saida[chave].append({"tri": t["tri"], "valor": valor})
    return saida
