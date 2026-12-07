import pytest

from utils.fetch_balanco_cvm import TICKERS_APROVADOS, _fatos_conta, _fatos_por_texto, _isolar, montar_trimestres


def _row(cd_conta, ds_conta, ini, fim, val, ordem="ÚLTIMO", versao="1"):
    return {
        "CD_CONTA": cd_conta, "DS_CONTA": ds_conta, "DT_INI_EXERC": ini, "DT_FIM_EXERC": fim,
        "VL_CONTA": str(val), "ORDEM_EXERC": ordem, "VERSAO": versao,
    }


def test_ticker_fora_da_lista_aprovada_e_recusado_sem_rodar():
    """Trava pedida pelo usuário (07/12/2026): robô em pausa, fechado em PETR4/WEGE3/AURA33 - um
    ticker novo nunca pode rodar sozinho, mesmo que o CNPJ exista em algum outro dict do projeto.
    Recusa ANTES de qualquer busca de rede (nenhum request.get chega a ser chamado) e a mensagem
    mostra a lista aprovada, pra deixar claro que não é erro de digitação."""
    assert TICKERS_APROVADOS == ("PETR4", "WEGE3", "AURA33")
    with pytest.raises(ValueError) as exc:
        montar_trimestres("VALE3")
    assert "VALE3" in str(exc.value)
    for aprovado in TICKERS_APROVADOS:
        assert aprovado in str(exc.value)


def test_metodo_de_dfc_e_por_trimestre_md_e_mi_juntos_nunca_perdem_trimestre():
    """Caso real AURA33 (07/12/2026): 1T publica em método DIRETO, 2T/3T em INDIRETO, todo ano -
    decidir o método pro ANO inteiro perderia 2T/3T (que só existem no arquivo indireto). O robô
    concatena as linhas de DFC_MD e DFC_MI sem escolher - este teste prova que os 3 trimestres (1
    só no "MD", 2 só no "MI") aparecem todos juntos pra uma mesma conta (6.01 = FCO), como se
    viesse de 1 arquivo só."""
    linhas_md = [_row("6.01", "Caixa Líquido Atividades Operacionais", "2026-01-01", "2026-03-31", 100)]
    linhas_mi = [
        _row("6.01", "Caixa Líquido Atividades Operacionais", "2026-01-01", "2026-06-30", 260),
        _row("6.01", "Caixa Líquido Atividades Operacionais", "2026-01-01", "2026-09-30", 450),
    ]
    linhas_dfc = linhas_md + linhas_mi  # exatamente o que `montar_trimestres` faz: md += mi, sem escolher
    fco = _isolar(_fatos_conta(linhas_dfc, "6.01"))
    assert fco["2026-03-31"]["val"] == 100.0  # 1T, só existia no MD
    assert fco["2026-06-30"]["val"] == 160.0  # 2T = 260 (MI acumulado) - 100 (1T, da cadeia)
    assert fco["2026-09-30"]["val"] == 190.0  # 3T = 450 - 260


def test_depreciacao_ausente_quando_empresa_nunca_quebra_em_subconta_nem_no_indireto():
    """Caso real AURA33 (07/12/2026): o indireto dela some a depreciação dentro de um balde único
    "Itens que não afetam caixa" (6.01.01.02), sem sub-conta nenhuma - diferente da WEGE3, que tem
    uma sub-conta própria com "Depreciação" no texto. `_fatos_por_texto` não pode inventar: sem
    nenhuma linha cujo texto bata, o trimestre fica fora do resultado (nunca um valor estimado)."""
    linhas = [
        _row("6.01.01", "Caixa Gerado nas Operações", "2026-01-01", "2026-06-30", 500),
        _row("6.01.01.01", "Prejuízo do período", "2026-01-01", "2026-06-30", -100),
        _row("6.01.01.02", "Itens que não afetam caixa", "2026-01-01", "2026-06-30", 300),
        _row("6.01.01.03", "Variações no capital de giro", "2026-01-01", "2026-06-30", 300),
    ]
    depreciacao = _isolar(_fatos_por_texto(linhas, ("deprecia", "amortiza", "exaust"), "6.01.01"))
    assert depreciacao == {}


def test_depreciacao_encontrada_quando_empresa_tem_subconta_propria_com_o_texto():
    """Contraste com o caso acima - caso real WEGE3 (07/12/2026): a empresa quebra a depreciação
    numa sub-conta própria, com "Depreciação" no texto, e o campo é extraído normalmente."""
    linhas = [
        _row("6.01.01.01", "Depreciação e amortização", "2026-01-01", "2026-06-30", 50),
        _row("6.01.01.02", "Variações no capital de giro", "2026-01-01", "2026-06-30", 300),
    ]
    depreciacao = _isolar(_fatos_por_texto(linhas, ("deprecia", "amortiza", "exaust"), "6.01.01"))
    assert depreciacao["2026-06-30"]["val"] == 50.0
