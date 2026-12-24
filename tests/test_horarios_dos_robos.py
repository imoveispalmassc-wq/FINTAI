"""Agenda dos robôs (auditoria, item 13, 24/12/2026): o GitHub atrasa horas; hora cheia e agenda de poucos minutos pioram."""
import re
from pathlib import Path

import pytest

PASTA = Path(__file__).resolve().parent.parent / ".github" / "workflows"
AGENDAS = [(a.name, c) for a in sorted(PASTA.glob("*.yml")) for c in re.findall(r'^\s*- cron: "([^"]+)"', a.read_text(encoding="utf-8"), re.M)]


@pytest.mark.parametrize("nome, cron", AGENDAS)
def test_minuto_quebrado_e_nunca_a_cada_poucos_minutos(nome, cron):
    minuto = cron.split()[0]
    assert minuto.isdigit() and int(minuto) % 15, f"{nome}: {cron}"


def test_diarios_na_ordem_e_de_madrugada():
    hora = {n: int(c.split()[1]) * 60 + int(c.split()[0]) for n, c in AGENDAS if c.endswith("* * *") and "," not in c}
    assert hora["ttm_diario.yml"] < hora["update-guidance.yml"] < hora["biblioteca-perplexity.yml"] < 6 * 60


def test_robo_que_roda_os_testes_instala_as_dependencias_do_app():
    """23/12/2026: os dois robôs da biblioteca passaram a falhar por falta do jinja2, que só vem no requirements.txt."""
    for a in PASTA.glob("*.yml"):
        t = a.read_text(encoding="utf-8")
        if re.search(r"^[^#\n]*python -m pytest", t, re.M):
            assert re.search(r"pip install[^\n]*-r requirements\.txt", t), a.name
