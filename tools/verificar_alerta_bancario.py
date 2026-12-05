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
st.tabs = lambda labels: [_FakeCtx() for _ in labels]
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
    fundamentos = [c for c in cards if c.get("chave") != "inadimplencia"]
    afetados = len(fundamentos)
    cores_fund = {c.get("cor") for c in fundamentos}
    if len(cores_fund) > 1:
        erros.append(f"cards de fundamentos com cores diferentes: {cores_fund}")
    if afetados == 0:
        if A.get("nivel") is not None:
            erros.append(f"0 de 3 fundamentos mas nivel={A['nivel']!r} (devia ser None)")
        if (A.get("titulo") or "").startswith("Observar:"):
            erros.append('0 de 3 fundamentos mas titulo começa com "Observar:" (Inadimplência não conta na escada)')
        inad = next((c for c in cards if c.get("chave") == "inadimplencia"), None)
        if inad and inad.get("cor") is not None:
            erros.append(f"0 de 3 fundamentos mas o card de Inadimplência tem cor={inad['cor']!r} (devia ser None)")
    elif afetados == 1:
        if A.get("nivel") != 1:
            erros.append(f"1 de 3 fundamentos mas nivel={A.get('nivel')!r} (devia ser 1)")
        if not (A.get("titulo") or "").startswith("Observar:"):
            erros.append(f'1 de 3 fundamentos mas titulo não começa com "Observar:": {A.get("titulo")!r}')
        if A.get("subtexto") != "1 fundamento em alerta":
            erros.append(f'1 de 3 fundamentos mas subtexto={A.get("subtexto")!r} (devia ser "1 fundamento em alerta")')
    else:
        nivel_esperado = 2 if afetados == 2 else 3
        if A.get("nivel") != nivel_esperado:
            erros.append(f"{afetados} de 3 fundamentos mas nivel={A.get('nivel')!r} (devia ser {nivel_esperado})")
        if A.get("titulo") != "Fundamentos em alerta":
            erros.append(f'titulo={A.get("titulo")!r} (devia ser "Fundamentos em alerta")')
        esperado = f"{afetados} fundamentos em alerta"
        if A.get("subtexto") != esperado:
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
            print(f"✅ {t.ljust(largura)}  sem card (sem dado de Inadimplência e 0 de 3 fundamentos)")
            continue
        cards = A.get("cards") or []
        bullets = " | ".join(m.get("resumoLinha") or "" for m in (A.get("motivos") or []) if m.get("resumoLinha"))
        cor = next((c.get("cor") for c in cards if c.get("chave") != "inadimplencia"), None) or "neutro"
        print(f"✅ {t.ljust(largura)}  nivel={A.get('nivel')!r:>5}  cor={cor:<9}  titulo={A.get('titulo')!r}")
        print(f"   {' ' * largura}  subtexto={A.get('subtexto')!r}")
        print(f"   {' ' * largura}  bullets: {bullets}")
    return 1 if falhou else 0


if __name__ == "__main__":
    tks = sys.argv[1:] or tickers_bancos()
    raise SystemExit(main(tks))
