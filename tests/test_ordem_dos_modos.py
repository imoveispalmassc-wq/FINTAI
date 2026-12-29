"""Aba Crescimento (24/12/2026): os números de crescimento vêm logo abaixo do preço."""
import re

from tela.montagem_js import js_da_tela


def test_faixa_e_tendencia_so_no_conservador():
    secoes = re.search(r"const SECOES = \{(.+?)\};", js_da_tela("detalhe"), re.S).group(1)
    modos = {k.strip("'"): re.findall(r"'(\w+)'", v) for k, v in re.findall(r"('?[\w-]+'?): \[(.*?)\]", secoes)}
    assert modos["faixa"] == modos["tendencia"] == modos["minmax"] == ["graham"] and modos["grafico"] == ["graham", "simons"] and modos["modo-bloco"] == ["graham", "lynch"]


def test_cada_aba_com_o_seu_assunto():
    """26/12/2026 (pedido do usuário): Crescimento = o negócio; Conservador = o preço. O que é de uma não se repete na outra."""
    fundo, app = js_da_tela("detalhe_fundo"), open("app.py", encoding="utf-8").read()
    assert "fundamentos: ['graham'], indicadores: ['graham'], 'banco-alerta': doNegocio, banco: doNegocio" in fundo
    esconde = lambda modo, bloco: f'html[data-fintai-modo="{modo}"] [class*="st-key-{bloco}_bloco_"]' in app
    assert esconde("lynch", "retorno") and not esconde("graham", "retorno")
    for bloco in ("lpa_evolucao", "trimestres"):
        assert esconde("graham", bloco) and not esconde("lynch", bloco)


def test_sem_a_aba_crescimento_o_conservador_mostra_o_que_e_dela():
    for tela in ("detalhe", "detalhe_fundo"):
        assert "crescimentoOk ? ['lynch'] : ['graham']" in js_da_tela(tela)
    assert "crescimentoOk ? null : lucroPorAcao()" in js_da_tela("detalhe")


def test_conservador_avisa_o_que_esta_em_queda():
    js = js_da_tela("detalhe")
    assert "if (!d.impostoBanco && (!S || !S.titulo || (!S.nivel && !pontual.length))) return '';" in js and "Detalhes na aba Crescimento." in js
    assert js.index("prejuizoHtml() + topoAlertaHtml()") > 0        # prejuízo continua inteiro nas 3 abas
