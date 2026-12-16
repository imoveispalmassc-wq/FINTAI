"""Monta o JS de uma tela a partir do arquivo de entrada + fragmentos incluídos.

O `tela/detalhe.js` é quase todo uma função só (`montar(root, d)`): todas as seções dividem as
mesmas variáveis (`root`, `d`, `$`, `modo`, `faixaK`...). Para quebrar o arquivo SEM mudar
comportamento (15/12/2026), cada seção vira um fragmento em `tela/detalhe/` e o arquivo de entrada
guarda, no lugar exato dela, uma linha `//@incluir detalhe/<arquivo>.js`. Este módulo troca cada
marca pelo fragmento, devolvendo o MESMO texto que o arquivo tinha antes da quebra (conferido byte
a byte no teste `tests/test_montagem_js.py`).

Quem precisa do JS da tela (app.py, tools/gerar_demo.py, testes) lê por `js_da_tela("detalhe")`,
nunca `tela/detalhe.js` direto: o arquivo de entrada sozinho não tem as seções.
"""
from __future__ import annotations

from pathlib import Path

PASTA = Path(__file__).resolve().parent
MARCA = "//@incluir "


def expandir(texto: str, pasta: Path = PASTA) -> str:
    """Troca cada linha `//@incluir caminho.js` (pode ter recuo) pelo conteúdo do arquivo, que já
    traz o próprio recuo e a quebra de linha final. Fragmento não pode incluir outro fragmento."""
    saida = []
    for linha in texto.splitlines(keepends=True):
        marca = linha.strip()
        if marca.startswith(MARCA):
            fragmento = (pasta / marca[len(MARCA):].strip()).read_text(encoding="utf-8")
            if MARCA in fragmento:
                raise ValueError(f"fragmento com inclusão aninhada: {marca}")
            saida.append(fragmento)
        else:
            saida.append(linha)
    return "".join(saida)


def js_da_tela(nome: str) -> str:
    """JS completo de `tela/<nome>.js`, com os fragmentos já incluídos."""
    return expandir((PASTA / f"{nome}.js").read_text(encoding="utf-8"))
