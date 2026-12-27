"""Quadro visual do Estudo (27/12/2026, pedido do usuário): os quadros mostram os mesmos números e o mesmo resultado da regra."""
import itertools

from tela.estudo import avaliar
from tela.estudo_visual import html, quadros
from tests.test_estudo import _p


def _montar(p):
    a = avaliar(p)
    return {**a, "quadros": quadros(p, a["criterios"])}


def test_quadros_concordam_com_a_etapa():
    """Etapa que passa: nenhum quadro vermelho. Etapa que não passa: pelo menos um. Nunca uma cor contra a regra."""
    vistos = set()
    for peg, lucro, receita, virou, prejuizo, lpa in itertools.product((0.5, 1.2, None), (12.0, 0.0, -0.02, -9.0, None), (5.0, -3.0, None),
                                                                      (True, False), (True, False), (2.0, -1.0)):
        lynch = {"pegRealizado": {"peg": peg}, "lucroTrimestre": lucro, "receitaTrimestre": receita, "saiuDePrejuizo": virou, "trimestrePrejuizo": prejuizo}
        a = _montar(_p(lpa=lpa, lynch=lynch))
        c, itens = a["criterios"][0], a["quadros"]["Crescimento"]
        vistos.add(c["passa"])
        assert not (c["passa"] is True and any(q["ok"] is False for q in itens)), (lynch, itens)
        assert not (c["passa"] is False and not any(q["ok"] is False for q in itens)), (lynch, itens)
    assert vistos == {True, False, None}


def test_guidance_e_banco_concordam_com_a_etapa():
    base = {"lucroTrimestre": 9.0, "receitaTrimestre": 4.0, "pegRealizado": {}}
    for guia, passa in ((8.0, True), (12.0, False)):
        a = _montar(_p(pl=10.0, lynch={**base, "cardFuturo": {"plFuturo": guia}}))
        assert a["criterios"][0]["passa"] is passa and a["quadros"]["Crescimento"][-1]["ok"] is passa
    for alerta, passa in ((0, True), (2, False)):
        a = _montar(_p(semReceita=True, alertaBancario={"fundamentosEmAlerta": alerta}, lynch={"lucroTrimestre": 9.0, "pegRealizado": {}}))
        assert a["criterios"][0]["passa"] is passa and a["quadros"]["Crescimento"][-1]["ok"] is passa


def test_so_mostra_quadro_de_etapa_avaliada_e_quanto_falta():
    m = {"data": "24/12", "fecha": False, "acao": {"hoje": 90.0, "media": 100.0, "dist": -10.0, "abaixo": True}, "indice": {"hoje": 105.0, "media": 100.0, "dist": 5.0, "abaixo": False}}
    texto = html(_montar(_p(minimas=m)))
    assert "falta cair 4,8%" in texto and "↓ 10,0%" in texto and "↑ 5,0%" in texto and "Ação 15,0 pontos abaixo do" in texto
    a = _montar(_p(lpa=-1.0))
    assert a["quadros"]["Conservador"] == a["quadros"]["Quantitativo"] == [] and "Prejuízo" in html(a) and html(a).count("Não avaliada") == 2


def test_fundamentos_viram_blocos_e_texto_neutro_e_seguro():
    pontos = [{"label": "4T25", "valor": 5.17}, {"label": "3T26", "valor": 6.08}]
    inad = {"chave": "inadimplencia", "pontos": pontos, "comparavel": True, "emAlerta": True}
    banco = {"nivel": 3, "titulo": "Fundamentos em alerta", "inadimplencia": inad, "motivos": [inad, {"chave": "roe", "linha": "ROE em queda (6,6%)"}]}
    texto = html(_montar(_p(alertaBancario=banco)))
    assert "2 de 4 em alerta" in texto and "<b>Inadimplência em alta</b><small>6,08% no 3T26, contra 5,17% no 4T25</small>" in texto
    assert "<b>ROE em queda</b><small>6,6%</small>" in texto
    assert not any(x in texto.lower() for x in ("compr", "vend", "oportunidade", "barat"))
    assert "<script" not in html(_montar(_p(indiceGrafico="<script>")))
