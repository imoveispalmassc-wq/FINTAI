"""Texto de Issue/PR (escrito por qualquer pessoa) nunca entra direto num script do GitHub Actions (23/12/2026)."""
import re
import subprocess
from pathlib import Path

RAIZ = Path(__file__).parent.parent
PASTA = RAIZ / ".github" / "workflows"
TEXTO_DE_FORA = re.compile(r"\$\{\{[^}]*(?:\.title|\.body|head_ref|head\.ref|head\.label|user\.login|commits?\b[^}]*message)[^}]*\}\}")


def test_texto_de_fora_so_entra_como_variavel():
    for arq in PASTA.glob("*.yml"):
        for n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
            if TEXTO_DE_FORA.search(linha):
                # forma segura: "NOME: ${{ ... }}" sozinho na linha (bloco env)
                assert re.fullmatch(r"\s+\w+: \$\{\{[^}]*\}\}", linha), f"{arq.name}:{n}: {linha.strip()}"


def _extrair(titulo, pasta):
    yml = (PASTA / "biblioteca-tickers.yml").read_text(encoding="utf-8")
    script = yml.split("titulo: ${{ github.event.issue.title }}\n        run: |\n")[1].split("\n\n")[0]
    saida = pasta / "saida"
    saida.write_text("")
    r = subprocess.run(["bash", "-e", "-c", re.sub(r"^ {10}", "", script, flags=re.M)], cwd=pasta, capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "titulo": titulo, "GITHUB_OUTPUT": str(saida)})
    return r.returncode, saida.read_text().strip()


def test_titulo_malicioso_nao_vira_comando(tmp_path):
    assert _extrair("Biblioteca: petr4", tmp_path) == (0, "ticker=PETR4")
    for t in ('Biblioteca: AAPL"; touch invadido; echo "', "Biblioteca: AAPL$(touch invadido)", "Biblioteca: AAPL`touch invadido`"):
        assert _extrair(t, tmp_path) == (0, "ticker=AAPL")
    assert _extrair("$(touch invadido)", tmp_path)[0] == 1
    assert not (tmp_path / "invadido").exists()


def test_biblioteca_da_lista_salva_tem_versao_exata():
    assert re.search(r"^extra-streamlit-components==\d", (RAIZ / "requirements.txt").read_text(encoding="utf-8"), re.M)
