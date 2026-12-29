"""Imposto a favor do banco no quadro do topo (29/12/2026, pedido do usuário: "Bbas3 não tem crédito tributário")."""
import datetime as dt

from tela.saude import imposto_do_banco
from utils.trimestre_cvm import doze_meses, imposto_a_favor, origem_do_imposto

LINK = "https://www.rad.cvm.gov.br/x"
HOJE = dt.date(2026, 12, 29)


def _doc(ini, fim, antes, imposto, lucro=None, link=LINK):
    linhas = {"3.05": ("resultado antes dos tributos sobre o lucro", antes), "3.06": ("imposto de renda e contribuição social sobre o lucro", imposto),
              "3.06.01": ("corrente", -1.0), "3.11": ("lucro ou prejuízo líquido consolidado do período", antes + imposto if lucro is None else lucro)}
    return {"link": link, "linhas": {("con", "atual", ini, fim, c): v for c, v in linhas.items()}}


def _docs(**k):
    return {("dfp", "2025-12-31"): _doc("2025-01-01", "2025-12-31", 5614e6, 11168e6), ("itr", "2025-09-30"): _doc("2025-01-01", "2025-09-30", 2573e6, 8194e6),
            ("itr", "2026-09-30"): _doc("2026-01-01", "2026-09-30", 576e6, 7557e6, **k)}


def test_doze_meses_do_banco_do_brasil():
    d = doze_meses(_docs())
    assert (d["antes_imposto"], d["imposto"], d["lucro"], d["fim"], len(d["urls"])) == (3617e6, 10531e6, 14148e6, "30/09/2026", 3)
    assert doze_meses({("dfp", "2025-12-31"): _doc("2025-01-01", "2025-12-31", 5e9, 2e9)})["imposto"] == 2e9


def test_sem_documento_ou_conta_que_nao_fecha_fica_sem_o_numero():
    for falta in (("dfp", "2025-12-31"), ("itr", "2025-09-30")):
        assert doze_meses({k: v for k, v in _docs().items() if k != falta}) is None
    assert doze_meses(_docs(lucro=1e9)) is None and doze_meses(_docs(link="")) is None


def test_so_avisa_quando_o_imposto_a_favor_e_grande():
    def f(antes, imposto, fim="30/09/2026", hoje=HOJE, url=LINK):
        r = {"fim": "30/09/2026", "doze_meses": {"antes_imposto": antes, "imposto": imposto, "lucro": antes + imposto, "fim": fim, "urls": [url]}}
        return imposto_a_favor("A.SA", {"A": r}, hoje)
    assert f(3617e6, 10531e6)["parte"] == 74 and f(70.0, 30.0)["parte"] == 30
    assert f(71.0, 29.0) is None and f(100.0, -20.0) is None and f(-50.0, 20.0) is None
    assert f(1.0, 9.0, fim="30/06/2026") is None and f(1.0, 9.0, hoje=dt.date(2028, 1, 1)) is None and f(1.0, 9.0, url="https://x.com") is None
    assert imposto_a_favor("B", {"A": {}}) is None


def test_texto_tem_valor_e_parte_e_nao_diz_que_nao_se_repete():
    x = imposto_do_banco({"valor": 10531e6, "parte": 74, "antes": 3617e6, "lucro": 14148e6, "fim": "30/09/2026", "url": LINK})
    assert x["texto"] == "R$ 10,53 bi · 74% do lucro" and "R$ 3,62 bi" in x["explica"] and "R$ 14,15 bi" in x["explica"] and "IFRS" in x["nota"]
    assert "repete" not in str(x) and imposto_do_banco(None) is None


def test_origem_so_com_fonte_completa_e_do_mesmo_balanco():
    o = {"fim": "30/09/2026", "texto": "t", "fonte": "f", "pagina": 94, "link": "https://filemanager-cdn.mziq.com/published/x"}
    f = lambda fim="30/09/2026", **k: origem_do_imposto("A.SA", fim, {"A": {**o, **k}})          # noqa: E731
    assert f() == {"texto": "t", "fonte": "f", "pagina": 94, "link": o["link"]}
    assert f(fim="31/12/2026") is None and f(pagina=None) is None and f(link="https://x.com") is None and origem_do_imposto("B", "30/09/2026", {}) is None
    x = {"valor": 1e9, "parte": 50, "antes": 1e9, "lucro": 2e9, "fim": "30/09/2026", "url": LINK}
    assert imposto_do_banco(x)["origem"] is None and imposto_do_banco({**x, "origem": f()})["origem"]["pagina"] == 94
