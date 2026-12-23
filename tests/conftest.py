"""Dados congelados (23/12/2026): teste que confere um número exato usa `tests/congelado/`, uma cópia de 22/12/2026, e não
os JSON de `utils/`. Os robôs atualizam esses JSON a cada balanço: com o número de hoje no teste, o balanço seguinte
derrubava o pytest e o robô não conseguia nem abrir o PR."""
from pathlib import Path

import pytest

CONGELADO = Path(__file__).resolve().parent / "congelado"


@pytest.fixture
def congelado(monkeypatch):
    """A tela lê contábil e guidance trimestral da cópia congelada durante o teste."""
    from tela import dados as td
    monkeypatch.setattr(td, "ARQ_CONTABIL_SEC", CONGELADO / "contabil_sec.json")
    monkeypatch.setattr(td, "ARQ_OUTLOOK_TRI", CONGELADO / "guidance_trimestral_eua.json")
    return CONGELADO
