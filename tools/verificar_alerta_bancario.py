"""Confere o alerta bancário (tela.dados._alerta_bancario) com DADO REAL, ticker por ticker.

Diferente de `tests/test_dados.py` (fixtures sintéticas), este script roda o pipeline de verdade
(`app.pacote`) pra cada banco cadastrado em `utils/banco.json` e confere se nivel/titulo/subtexto/
cor obedecem a escada travada (ver TRAVA_ALERTA.md): nunca precisa mais caçar print manualmente
pra validar essa regra depois de uma mudança em `tela/dados.py` ou `utils/banco_biblioteca.py`.

Uso:  python tools/verificar_alerta_bancario.py [TICKER ...]
Sem argumento, confere todos os tickers de `utils/banco.json`. Sai com código 1 se achar alguma
inconsistência (e imprime qual regra quebrou); 0 se todos baterem com a escada.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

import streamlit as st  # noqa: E402


class _FakeCtx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


# app.py tem código de UI no nível do módulo (st.text_input/st.tabs) - precisa desses stubs pra
# importar sem precisar de `streamlit run` (mesma técnica usada pra debugar com dado real).
st.tabs = lambda labels, **_k: [_FakeCtx() for _ in labels]
st.text_input = lambda *a, **k: ""

import app as appmod  # noqa: E402


def tickers_bancos() -> list[str]:
    reg = json.loads((RAIZ / "utils" / "banco.json").read_text(encoding="utf-8"))
    return sorted(reg.keys())


def _conferir(ticker: str, A: dict | None) -> list[str]:
    """Devolve a lista de erros (vazia = tudo certo) pra 1 ticker."""
    erros = []
    if A is None:
        return erros  # sem alerta nenhum é válido (ex. BPAC11 sem Inadimplência e 0 de 3)
    cards = A.get("cards") or []
    if not cards:
        return erros
    if not A.get("titulo"):
        erros.append("tem cards mas titulo é None")
    # regra em TRAVA_ALERTA.md: Inadimplência em alta + Lucro, ROE e Dividendo em queda
    inad = next((c for c in cards if c.get("chave") == "inadimplencia"), {})
    fundamentos = [c for c in cards if c.get("chave") != "inadimplencia"]
    pontos = [x["valor"] for x in inad.get("pontos") or []]
    comparavel = len(pontos) == 4
    subiu = comparavel and round(sum(pontos[2:]) / sum(pontos[:2]), 8) >= 1.05
    afetados = len(fundamentos) + int(subiu)
    if A.get("fundamentosEmAlerta") != len(fundamentos):
        erros.append(f"fundamentosEmAlerta={A.get('fundamentosEmAlerta')!r} (devia ser {len(fundamentos)})")
    if ("em alta" in (inad.get("linha") or "")) != subiu:
        erros.append(f"linha da Inadimplência não bate com a série {pontos}: {inad.get('linha')!r}")
    nivel, cor = {0: (None, None), 1: (1, "amarelo"), 2: (2, "laranja")}.get(afetados, (3, "vermelho"))
    if A.get("nivel") != nivel:
        erros.append(f"{afetados} em alerta mas nivel={A.get('nivel')!r} (devia ser {nivel})")
    cores = {c.get("cor") for c in cards if c.get("valorUnico") is not None or c.get("pontos") or c.get("chave") != "inadimplencia"}
    if cores - {cor}:
        erros.append(f"cores {cores} (devia ser só {cor!r})")
    titulo = A.get("titulo") or ""
    if (afetados == 1) != titulo.startswith("Observar:") or (afetados >= 2 and titulo != "Fundamentos em alerta"):
        erros.append(f"{afetados} em alerta mas titulo={titulo!r}")
    esperado = (f"{afetados} de 4 em alerta" if comparavel
                else f"Lucro, ROE e dividendo: {afetados} de 3 em alerta. A inadimplência ainda não tem 4 trimestres para comparar.")
    if afetados and A.get("subtexto") != esperado:
        erros.append(f"subtexto={A.get('subtexto')!r} (devia ser {esperado!r})")
    return erros


def main(tickers: list[str]) -> int:
    falhou = False
    largura = max(len(t) for t in tickers) if tickers else 6
    for t in tickers:
        d = appmod.pacote(f"{t}.SA")
        A = d.get("alertaBancario")
        erros = _conferir(t, A)
        if erros:
            falhou = True
            print(f"❌ {t.ljust(largura)}  {len(erros)} problema(s):")
            for e in erros:
                print(f"     - {e}")
            continue
        if A is None:
            print(f"✅ {t.ljust(largura)}  sem card (sem dado de Inadimplência e nada em alerta)")
            continue
        cards = A.get("cards") or []
        bullets = " | ".join(m.get("resumoLinha") or "" for m in (A.get("motivos") or []) if m.get("resumoLinha"))
        cor = cards[0].get("cor") or "neutro"
        print(f"✅ {t.ljust(largura)}  nivel={A.get('nivel')!r:>5}  cor={cor:<9}  titulo={A.get('titulo')!r}")
        print(f"   {' ' * largura}  subtexto={A.get('subtexto')!r}")
        print(f"   {' ' * largura}  bullets: {bullets}")
    return 1 if falhou else 0


if __name__ == "__main__":
    tks = sys.argv[1:] or tickers_bancos()
    raise SystemExit(main(tks))
