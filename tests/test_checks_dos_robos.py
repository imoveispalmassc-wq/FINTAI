"""PR aberto por robô precisa ganhar os checks (23/12/2026: ficavam em "action_required" e o PR aparecia sem nenhum)."""
import re
from pathlib import Path

PASTA = Path(__file__).parent.parent / ".github" / "workflows"
# lido como texto: pyyaml não está nas dependências do projeto
CHECKS = (PASTA / "checks-dos-robos.yml").read_text(encoding="utf-8")


def test_todo_robo_que_abre_pr_esta_na_lista():
    bloco = CHECKS.split("    workflows:\n")[1].split("    types:")[0]
    lista = set(re.findall(r'^      - "(.+)"$', bloco, re.M))
    robos = set()
    for arq in PASTA.glob("*.yml"):
        texto = arq.read_text(encoding="utf-8")
        # quem abre PR precisa desta permissão; alguns abrem por dentro do Python (fila-tickers -> fetch_banco)
        if re.search(r"^\s*pull-requests: write", texto, re.M):
            robos.add(re.search(r"^name: (.+)$", texto, re.M).group(1).strip())
    assert len(robos) >= 7 and lista == robos


def test_os_tres_checks_podem_ser_disparados_e_tem_o_nome_esperado():
    for nome, arquivo in (("pytest", "testes.yml"), ("ruff", "qualidade.yml"), ("revisao-gate", "review.yml")):
        texto = (PASTA / arquivo).read_text(encoding="utf-8")
        assert re.search(r"^  workflow_dispatch:", texto, re.M) and re.search(rf"^  {nome}:$", texto, re.M)
        assert f"{nome}:{arquivo}" in CHECKS


def test_so_dispara_checks_nunca_escreve_no_repositorio():
    permissoes = re.findall(r"^  (\S+): (read|write)$", CHECKS, re.M)
    assert [p for p, v in permissoes if v == "write"] == ["actions"]
    assert not any(x in CHECKS for x in ("pr merge", "/merge", "/approve", "pr review", "git push"))
