"""Validação na gravação da biblioteca do próximo resultado (19/12/2026): fonte obrigatória e data válida/futura.

Entrada gravada nunca é sobrescrita por estimativa nova; por isso o que entra tem que estar certo."""
import datetime as dt
import pathlib

import pytest
import yaml

from utils import proximo_resultado as pr

RAIZ = pathlib.Path(__file__).resolve().parents[1]
HOJE = dt.date(2026, 12, 19)        # fixa: nenhuma data de teste pode virar "passada" com o tempo
FONTE = "Yahoo Finance (calendário de resultados), coletado em 19/12/2026"


@pytest.fixture
def arq(tmp_path):
    return tmp_path / "pr.json"


# ---- 1. fonte obrigatória ----------------------------------------------------------------------------------
@pytest.mark.parametrize("fonte", ["", "   ", "\t\n", None])
def test_estimativa_com_fonte_vazia_ou_so_espacos_nao_grava(arq, fonte):
    assert pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", fonte, hoje=HOJE, arq=arq) is False
    assert not arq.exists() and pr.ler("MU", "2T FY2027", arq) is None


@pytest.mark.parametrize("fonte", ["", "   ", "\t\n", None])
def test_oficial_com_fonte_vazia_ou_so_espacos_nao_grava(arq, fonte):
    assert pr.gravar_oficial("MU", "2T FY2027", "24/03/2027", fonte, hoje=HOJE, arq=arq) is False
    assert not arq.exists()
    # e não troca uma estimativa existente
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=arq)
    assert pr.gravar_oficial("MU", "2T FY2027", "25/03/2027", "   ", hoje=HOJE, arq=arq) is False
    assert pr.ler("MU", "2T FY2027", arq)["oficial"] is False


def test_estimativa_exige_fonte_como_argumento():
    with pytest.raises(TypeError):
        pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027")      # sem o default genérico "Yahoo Finance"


def test_fonte_gravada_vai_sem_espacos_nas_pontas(arq):
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", f"  {FONTE}  ", hoje=HOJE, arq=arq)
    assert pr.ler("MU", "2T FY2027", arq)["fonte"] == FONTE


def test_robo_grava_fonte_identificavel_com_origem_e_data_da_coleta(arq):
    assert pr.registrar_estimativa("MU", "2T FY2027", lambda t: "24/03/2027", hoje=HOJE, arq=arq) is True
    f = pr.ler("MU", "2T FY2027", arq)["fonte"]
    assert "Yahoo Finance" in f and "19/12/2026" in f and f != "Yahoo Finance"


# ---- 2. data válida e futura -------------------------------------------------------------------------------
INVALIDAS = ["", "abc", "amanhã", "2027-03-24", "24/3/2027", "24-03-2027", "31/02/2027", "32/01/2027", "24/13/2027",
             "00/00/0000", " 24/03/2027", "24/03/2027 ", None, 20270324]
PASSADAS = ["18/12/2026", "01/01/2026", "19/11/2026", "24/03/2020"]


@pytest.mark.parametrize("data", INVALIDAS + PASSADAS)
def test_estimativa_com_data_invalida_ou_passada_nao_grava(arq, data):
    assert pr.gravar_estimativa("MU", "2T FY2027", data, FONTE, hoje=HOJE, arq=arq) is False
    assert not arq.exists() and pr.para_tela("MU", "2T FY2027", arq) is None


@pytest.mark.parametrize("data", INVALIDAS + PASSADAS)
def test_oficial_com_data_invalida_ou_passada_nao_grava(arq, data):
    assert pr.gravar_oficial("MU", "2T FY2027", data, "8-K da empresa", hoje=HOJE, arq=arq) is False
    assert not arq.exists()


def test_data_errada_nao_trava_a_entrada_para_sempre(arq):
    """O risco real: estimativa errada gravada não seria mais sobrescrita por estimativa certa."""
    assert pr.gravar_estimativa("MU", "2T FY2027", "24/03/2020", FONTE, hoje=HOJE, arq=arq) is False
    assert pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=arq) is True
    assert pr.ler("MU", "2T FY2027", arq)["data"] == "24/03/2027"


def test_oficial_invalida_nao_troca_a_estimativa(arq):
    pr.gravar_estimativa("MU", "2T FY2027", "24/03/2027", FONTE, hoje=HOJE, arq=arq)
    assert pr.gravar_oficial("MU", "2T FY2027", "10/01/2020", "8-K", hoje=HOJE, arq=arq) is False
    assert pr.ler("MU", "2T FY2027", arq)["data"] == "24/03/2027" and pr.ler("MU", "2T FY2027", arq)["oficial"] is False


def test_fronteiras_hoje_vale_e_janela_maxima(arq):
    amanha = (HOJE + dt.timedelta(days=1)).strftime("%d/%m/%Y")
    limite = (HOJE + dt.timedelta(days=pr.JANELA_MAX_DIAS)).strftime("%d/%m/%Y")
    longe = (HOJE + dt.timedelta(days=pr.JANELA_MAX_DIAS + 1)).strftime("%d/%m/%Y")
    assert pr.data_valida("19/12/2026", HOJE) and pr.data_valida(amanha, HOJE) and pr.data_valida(limite, HOJE)
    assert not pr.data_valida("18/12/2026", HOJE) and not pr.data_valida(longe, HOJE)
    assert pr.gravar_estimativa("AAA", "2T FY2027", longe, FONTE, hoje=HOJE, arq=arq) is False


def test_robo_nao_grava_data_invalida_do_yahoo(arq):
    for ruim in ("Invalid Date", "24/03/2020", "2027-03-24"):
        assert pr.registrar_estimativa("MU", "2T FY2027", lambda t, r=ruim: r, hoje=HOJE, arq=arq) is False
    assert not arq.exists()


def test_entradas_ja_gravadas_no_repo_continuam_validas():
    """Nada do que já está gravado é tocado, e a validação passaria (formato) para todas."""
    import json
    tab = json.loads((RAIZ / "utils" / "proximo_resultado.json").read_text(encoding="utf-8"))
    for t, trims in tab.items():
        for per, e in trims.items():
            assert pr._RE_DATA.match(e["data"]) and e["fonte"].strip(), (t, per)


# ---- 3. persistência pelo workflow -------------------------------------------------------------------------
def test_workflow_persiste_o_proximo_resultado_json_por_pr():
    """Sem este passo a biblioteca morre no runner (o arquivo mudaria só no working tree do job)."""
    y = yaml.safe_load((RAIZ / ".github/workflows/update-guidance.yml").read_text(encoding="utf-8"))
    passos = y["jobs"]["guidance"]["steps"]
    nomes = [p.get("name") or "" for p in passos]
    i = next(k for k, n in enumerate(nomes) if "datas do próximo resultado" in n)
    run = passos[i]["run"]
    assert 'arq="utils/proximo_resultado.json"' in run
    assert 'git add "$arq"' in run and "git commit" in run
    assert 'ramo="proximo-resultado/revisar"' in run and 'git push --force origin "$ramo"' in run
    assert "gh pr create" in run and "--base main" in run
    # roda depois do robô que grava e antes de qualquer passo que reescreve o working tree
    assert nomes.index("Buscar outlook trimestral (EUA)") < i < nomes.index("Abrir/atualizar pull request do que passou nas 4 travas")
    # nunca vai direto para a main
    todos = "\n".join(p.get("run", "") for p in passos)
    assert "proximo_resultado.json" not in passos[nomes.index("Abrir/atualizar pull request do que passou nas 4 travas")]["run"]
    assert "HEAD:main" not in run
    del todos
