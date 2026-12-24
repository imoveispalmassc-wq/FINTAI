"""Formatação de números no padrão brasileiro."""
from __future__ import annotations

import math


def num(v, casas: int = 2) -> str:
    """1234.5 -> '1.234,50'. Valores ausentes viram '—'."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    s = f"{v:,.{casas}f}"
    if not s.strip("-0.,"):          # arredondou para zero: sem sinal ("-0,0" não existe)
        s = s.lstrip("-")
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def pct(v, casas: int = 2) -> str:
    """12.3 -> '+12,30%'."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    texto = num(v, casas)
    return f"{'+' if v > 0 and texto.strip('0,') else ''}{texto}%"


# rótulos do eixo dos gráficos nativos (Vega) no mesmo formato: 1,500.5 -> 1.500,5
EIXO = "replace(replace(replace(datum.label, /,/g, ';'), '.', ','), /;/g, '.')"
