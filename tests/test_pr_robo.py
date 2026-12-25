"""Robô nenhum grava direto na main, e o que espera aprovação num PR não se perde na rodada seguinte (23/12/2026)."""
import json
import re
import subprocess
from pathlib import Path

import pytest

import utils.pr_robo as pr
from utils.revisao_pr import revisar

RAIZ = Path(__file__).parent.parent
PASTA = RAIZ / ".github" / "workflows"
A, F = pr.AUSENTE, "utils/lista.json"


def test_nenhum_workflow_empurra_para_a_main():
    for arq in PASTA.glob("*.yml"):
        for linha in arq.read_text(encoding="utf-8").splitlines():
            if "git push" in linha:
                assert not re.search(r"(HEAD:|:|origin |\s)(refs/heads/)?main\b", linha), f"{arq.name}: {linha.strip()}"


@pytest.mark.parametrize("arq, ramo", [("update-guidance.yml", "guidance/publicar"), ("fila-tickers.yml", "fila/revisar"),
                                       ("biblioteca-tickers.yml", "biblioteca/lista")])
def test_robo_traz_o_pendente_antes_e_abre_o_pr_depois(arq, ramo):
    t = (PASTA / arq).read_text(encoding="utf-8")
    robo = re.search(r"python -m utils\.(fetch_guidance|biblioteca) ", t).start()
    assert "fetch-depth: 0" in t
    assert t.index(f"trazer --ramo {ramo}") < robo < t.index(f"abrir --ramo {ramo}")


# ------------------------------------------------------------ junção
def test_juntar_registros():
    base = {"A": {"lpa": 1, "url": "a"}, "B": {"lpa": 2}}
    main = {"A": {"lpa": 1, "url": "a"}, "B": {"lpa": 3}}
    novo = {"A": {"lpa": 9, "url": "z"}, "B": {"lpa": 2}, "AA": {"lpa": 5}}
    assert pr.juntar(base, main, novo) == {"A": {"lpa": 9, "url": "z"}, "AA": {"lpa": 5}, "B": {"lpa": 3}}


def test_mesmo_registro_mudado_dos_dois_lados_vale_a_main_sem_misturar_campos():
    base, main, novo = {"A": {"lpa": 1, "url": "a"}}, {"A": {"lpa": 2, "url": "a"}}, {"A": {"lpa": 1, "url": "b"}, "B": {"lpa": 7}}
    assert pr.juntar(base, main, novo) == {"A": {"lpa": 2, "url": "a"}, "B": {"lpa": 7}}


def test_juntar_por_ano_retirada_listas_e_arquivo_novo():
    assert pr.juntar({"A": {"2025": {"x": 1}}}, {"A": {"2025": {"x": 1}, "2026": {"x": 2}}}, {"A": {"2025": {"x": 1}, "2027": {"x": 3}}}) \
        == {"A": {"2025": {"x": 1}, "2026": {"x": 2}, "2027": {"x": 3}}}
    assert pr.juntar({"A": {"m": 1}, "B": {"m": 1}}, {"A": {"m": 1}, "B": {"m": 1}, "C": {"m": 1}}, {"B": {"m": 1}}) == {"B": {"m": 1}, "C": {"m": 1}}
    assert pr.juntar(["A", "B"], ["B", "A", "C"], ["A", "B", "D"]) == ["B", "A", "C", "D"]
    assert pr.juntar(A, A, {"A": "BR"}) == {"A": "BR"}
    assert pr.juntar({"A": {"m": 1}}, {"A": {"m": 1}}, A) is A


# ------------------------------------------------------------ rodadas de verdade, com git local
class Mundo:
    """Repositório "GitHub" local; `gh` simulado guarda o PR aberto."""

    def __init__(self, tmp, monkeypatch):
        self.tmp, self.mp, self.pr, self.corpo, self.n = tmp, monkeypatch, None, "", 0
        self.git(tmp, "init", "-q", "--bare", "-b", "main", "origem")
        self.git(tmp, "clone", "-q", "origem", "pessoa")
        self.pessoa = tmp / "pessoa"
        self.config(self.pessoa)
        self.main_grava({"A": {"lpa": 1, "url": "https://www.sec.gov/a"}})
        real = pr._rodar
        monkeypatch.setattr(pr, "_rodar", lambda *c, cwd=None: self.gh(*c) if c[0] == "gh" else real(*c, cwd=cwd or pr.RAIZ))
        monkeypatch.setattr(pr.time, "sleep", lambda s: None)

    @staticmethod
    def git(cwd, *a):
        return subprocess.run(["git", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout

    def config(self, d):
        self.git(d, "config", "user.name", "t")
        self.git(d, "config", "user.email", "t@t")

    def gh(self, *c):
        if c[2] == "list":
            return json.dumps([{"number": 9, "isCrossRepository": False}] if self.pr else [])
        self.corpo = Path(c[c.index("--body-file") + 1]).read_text(encoding="utf-8")
        self.pr = True
        return "https://pr"

    def main_grava(self, dado):
        self.git(self.pessoa, "pull", "-q", "origin", "main") if (self.pessoa / F).exists() else None
        (self.pessoa / "utils").mkdir(exist_ok=True)
        pr._gravar(self.pessoa / F, dado)
        self.git(self.pessoa, "add", F)
        self.git(self.pessoa, "commit", "-qm", "main")
        self.git(self.pessoa, "push", "-q", "origin", "HEAD:main")

    def rodada(self, muda, no_meio=lambda: None):
        """Um job novo do zero: clona, traz o pendente, o robô muda o arquivo, abre o PR."""
        self.n += 1
        d = self.tmp / f"job{self.n}"
        self.git(self.tmp, "clone", "-q", "origem", d.name)
        self.config(d)
        self.mp.setattr(pr, "RAIZ", d)
        pr.trazer("fila/revisar", [F])
        dado = json.loads((d / F).read_text(encoding="utf-8"))
        muda(dado)
        pr._gravar(d / F, dado)
        no_meio()
        return pr.abrir("fila/revisar", "Fila", [F])

    def le(self, ramo):
        return json.loads(self.git(self.tmp / "origem", "show", f"{ramo}:{F}"))

    def merge(self):
        self.git(self.pessoa, "fetch", "-q", "origin")
        self.git(self.pessoa, "checkout", "-q", "-B", "main", "origin/main")
        self.git(self.pessoa, "merge", "-q", "--no-ff", "-m", "merge", "origin/fila/revisar")
        self.git(self.pessoa, "push", "-q", "origin", "main")
        self.pr = None


@pytest.fixture
def mundo(tmp_path, monkeypatch):
    return Mundo(tmp_path, monkeypatch)


def poe(k, v):
    return lambda d: d.__setitem__(k, {"lpa": v, "url": f"https://www.sec.gov/{k}"})


def test_pendente_soma_a_cada_rodada_e_a_main_nao_muda(mundo):
    assert mundo.rodada(poe("B", 2)) == "aberto"
    assert mundo.rodada(poe("C", 3)) == "atualizado"
    assert list(mundo.le("fila/revisar")) == ["A", "B", "C"] and list(mundo.le("main")) == ["A"]
    assert "| B | lpa: 2 | [documento](https://www.sec.gov/B) |" in mundo.corpo and "| C |" in mundo.corpo
    assert mundo.rodada(lambda d: None) == "igual"
    mundo.merge()
    assert list(mundo.le("main")) == ["A", "B", "C"]
    assert mundo.rodada(lambda d: None) == "sem mudança"


def test_so_a_hora_da_consulta_nao_abre_nem_mexe_no_pr(mundo):
    hora = lambda k, h: lambda d: d[k].__setitem__("atualizado_em", h)  # noqa: E731
    assert mundo.rodada(hora("A", "22/12 14:47")) == "sem mudança" and mundo.pr is None
    mundo.rodada(poe("B", 2))
    assert mundo.rodada(hora("B", "23/12 14:47")) == "igual"
    assert mundo.rodada(lambda d: (hora("A", "24/12")(d), poe("B", 7)(d))) == "atualizado"
    assert "atualizado_em" not in mundo.le("fila/revisar")["A"] and mundo.le("fila/revisar")["B"]["lpa"] == 7


def test_main_que_anda_com_o_pr_aberto_entra_no_ramo(mundo):
    mundo.rodada(poe("B", 2))
    mundo.main_grava({"A": {"lpa": 1, "url": "https://www.sec.gov/a"}, "M": {"lpa": 8, "url": "m"}})
    assert mundo.rodada(poe("C", 3), no_meio=lambda: mundo.main_grava(
        {"A": {"lpa": 1, "url": "https://www.sec.gov/a"}, "M": {"lpa": 8, "url": "m"}, "N": {"lpa": 9, "url": "n"}})) == "atualizado"
    assert list(mundo.le("fila/revisar")) == ["A", "B", "C", "M", "N"]


def test_pendente_corrigido_pela_rodada_nova_e_pr_recusado_nao_volta(mundo):
    mundo.rodada(poe("B", 2))
    mundo.rodada(poe("B", 5))
    assert mundo.le("fila/revisar")["B"]["lpa"] == 5
    mundo.rodada(lambda d: d.pop("B"))          # nada mais a propor: a main segue como está
    assert list(mundo.le("main")) == ["A"]
    mundo.pr = None                             # fechado sem merge
    assert mundo.rodada(poe("C", 3)) == "aberto"
    assert list(mundo.le("fila/revisar")) == ["A", "C"]


def test_github_fora_do_ar_para_antes_de_mexer(mundo, monkeypatch):
    mundo.rodada(poe("B", 2))
    monkeypatch.setattr(mundo, "gh", lambda *c: (_ for _ in ()).throw(RuntimeError("fora")))
    with pytest.raises(RuntimeError):
        mundo.rodada(poe("C", 3))
    assert list(mundo.le("fila/revisar")) == ["A", "B"]


def test_texto_de_documento_nao_quebra_a_tabela_nem_notifica():
    t = pr.texto_pr({F: ({}, {"A": {"motivo": "x | y\n@fulano `z`", "url": "javascript:x"}})})
    assert "motivo: x / y (a)fulano 'z' | sem link |" in t and "@fulano" not in t


# ------------------------------------------------------------ travas
def test_aviso_sem_numero_nao_exige_fonte_mas_numero_exige():
    aviso = {"MU": {"2026": {"status": "sem projeção inicial encontrada"}}}
    assert revisar({}, aviso, arquivo="guidance_inicial.json")["passou"]
    assert not revisar({}, {"MU": {"2026": {"lpa_min": 1.0}}}, arquivo="guidance_inicial.json")["passou"]
    assert not revisar({}, {"MU": {"2026": {"status": "x", "lpa_min": 1.0}}}, arquivo="guidance_inicial.json")["passou"]


# ------------------------------------------------------------ marcação de quem conferiu (caso MU, PR 370 de 25/12/2026)
_MU = {"lpa_min": 42.15, "url": "https://www.sec.gov/mu", "trecho": "conferido", "atualizado_em": "18/12 17:30",
       "last_updated": "18/12/2026 às 17:30", "updated_by": "revisor", "source_date": "17/12/2026"}
_MU_RELIDA = {"lpa_min": 42.15, "url": "https://www.sec.gov/mu", "trecho": "outro recorte", "atualizado_em": "25/12 08:31"}


def test_releitura_sem_marcacao_volta_ao_registro_conferido():
    assert pr.sem_so_hora({"MU": _MU}, {"MU": _MU_RELIDA}) == {"MU": _MU}
    # o PR aberto já sem as marcações não as apaga de novo: o registro conferido (da main) prevalece
    assert pr.sem_so_hora({"MU": _MU_RELIDA}, {"MU": _MU}) == {"MU": _MU}


def test_numero_novo_nao_e_releitura():
    outro = {**_MU_RELIDA, "lpa_min": 50.0}
    assert pr.sem_so_hora({"MU": _MU}, {"MU": outro}) == {"MU": outro}
    # sem marcação, trecho diferente continua sendo mudança
    a, b = {"X": {"lpa_min": 1.0, "trecho": "a"}}, {"X": {"lpa_min": 1.0, "trecho": "b"}}
    assert pr.sem_so_hora(a, b) == b
