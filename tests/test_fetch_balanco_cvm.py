import pytest

from utils.fetch_balanco_cvm import (
    TICKERS_APROVADOS, ErroAmbiguidade, _fatos_conta, _fatos_por_texto, _isolar, montar_trimestres,
    valor_divida_bruta,
)


def _row(cd_conta, ds_conta, ini, fim, val, ordem="ÚLTIMO", versao="1"):
    return {
        "CD_CONTA": cd_conta, "DS_CONTA": ds_conta, "DT_INI_EXERC": ini, "DT_FIM_EXERC": fim,
        "VL_CONTA": str(val), "ORDEM_EXERC": ordem, "VERSAO": versao,
    }


def test_divida_bruta_soma_emprestimos_mais_arrendamento_com_composicao():
    """Regra nova pedida pelo usuário (07/12/2026, achado real com LREN3): Dívida Bruta =
    Empréstimos e Financiamentos + Arrendamentos a pagar (IFRS 16) - a 2ª linha fica numa árvore
    separada ("Outras Obrigações"), não dentro de "Empréstimos e Financiamentos". A composição
    devolvida separa os 2, pra tela nunca escondê-la num número só."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),
        _row("2.01.05.02.09", "Arrendamentos a pagar", "2026-09-30", "2026-09-30", 300),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 50),
        _row("2.02.02.02.05", "Arrendamentos a pagar", "2026-09-30", "2026-09-30", 200),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert total == 650.0  # 100+50 (empréstimos) + 300+200 (arrendamento)
    assert composicao == {"emprestimos": 150.0, "arrendamento": 500.0}
    assert set(usados) == {"2.01.04", "2.01.05.02.09", "2.02.01", "2.02.02.02.05"}


def test_divida_bruta_sem_arrendamento_soma_so_emprestimos_sem_travar():
    """Empresa sem passivo de arrendamento relevante (não é erro - nem toda empresa arrenda) -
    "arrendamentos a pagar" ausente conta como 0, nunca trava a Dívida Bruta inteira."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 50),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert total == 150.0
    assert composicao == {"emprestimos": 150.0, "arrendamento": 0.0}


def test_divida_bruta_sem_emprestimos_trava_tudo_em_none_mesmo_com_arrendamento():
    """"Empréstimos e Financiamentos" continua OBRIGATÓRIO - estrutura desconhecida sem essa linha
    não pode ser "adivinhada" só porque achou arrendamento."""
    linhas = [
        _row("2.01.05.02.09", "Arrendamentos a pagar", "2026-09-30", "2026-09-30", 300),
        _row("2.02.02.02.05", "Arrendamentos a pagar", "2026-09-30", "2026-09-30", 200),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert total is None and usados == [] and composicao is None


def test_divida_bruta_arrendamento_sem_a_pagar_e_captado_mesmo_assim():
    """Achado real WEGE3 (07/12/2026): a empresa chama a linha só de "Arrendamentos", sem "a
    pagar" - "arrendamentos a pagar" sozinho perderia esse valor. A busca usa só o plural
    "arrendamentos", sem exigir "a pagar"."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),
        _row("2.01.05.02.07", "Arrendamentos", "2026-09-30", "2026-09-30", 193),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 50),
        _row("2.02.02.02.05", "Arrendamentos", "2026-09-30", "2026-09-30", 599),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert composicao == {"emprestimos": 150.0, "arrendamento": 792.0}
    assert total == 942.0


def test_divida_bruta_financiamento_por_arrendamento_singular_nunca_duplica():
    """Achado real PETR4/AURA33 (07/12/2026): "Financiamento por Arrendamento" (SINGULAR) é uma
    sub-conta DENTRO da árvore "Empréstimos e Financiamentos" - o valor já está incluído na conta
    PAI (2.01.04/2.02.01) que a busca por "Empréstimos e Financiamentos" pega. Buscar arrendamento
    no singular também somaria esse valor de novo, por fora - a busca usa só o PLURAL
    ("arrendamentos"), que nunca bate em "Arrendamento" (singular), evitando a duplicação."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),  # já inclui o filho abaixo
        _row("2.01.04.03", "Financiamento por Arrendamento", "2026-09-30", "2026-09-30", 30),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 50),
        _row("2.02.01.03", "Financiamento por Arrendamento", "2026-09-30", "2026-09-30", 15),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    # só a conta-pai (nível mais raso) é usada - nunca 100+30 ou 50+15 (pai+filho)
    assert composicao == {"emprestimos": 150.0, "arrendamento": 0.0}
    assert total == 150.0
    assert set(usados) == {"2.01.04", "2.02.01"}


def test_divida_bruta_passivo_de_arrendamento_singular_e_captado_mesmo_assim():
    """Achado real AMER3 (07/12/2026): a empresa chama a linha separada só de "Passivo de
    arrendamento" (SINGULAR, mas é uma conta separada, fora da árvore de Empréstimos) - nem
    "arrendamentos a pagar" nem "arrendamentos" (plural) bateriam nela. A distinção real não é
    singular/plural - é o texto exato de cada caso."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),
        _row("2.01.05.02.07", "Passivo de arrendamento", "2026-09-30", "2026-09-30", 1),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 50),
        _row("2.02.02.02.05", "Passivo de arrendamento", "2026-09-30", "2026-09-30", 3),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert composicao == {"emprestimos": 150.0, "arrendamento": 4.0}
    assert total == 154.0


def test_divida_bruta_financiamento_por_arrendamento_singular_generico_nunca_bate():
    """"Financiamento por Arrendamento" (sub-conta dentro da árvore de Empréstimos, já incluída na
    conta-pai) nunca deve bater nem em "arrendamentos" nem em "passivo de arrendamento" - são
    textos distintos, sem sobreposição de substring."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),  # já inclui o filho abaixo
        _row("2.01.04.03", "Financiamento por Arrendamento", "2026-09-30", "2026-09-30", 30),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 20),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert composicao["arrendamento"] == 0.0


def test_divida_bruta_mesma_conta_batendo_em_2_termos_conta_1_vez_so():
    """Uma conta cujo texto bate em "arrendamentos" E "passivo de arrendamento" ao mesmo tempo
    (hipotético: "Passivo de arrendamentos") não pode ser somada 2x - dedup por CD_CONTA."""
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),
        _row("2.01.05.02.07", "Passivo de arrendamentos", "2026-09-30", "2026-09-30", 50),
        _row("2.02.01", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 20),
    ]
    total, usados, composicao = valor_divida_bruta(linhas, "2026-09-30")
    assert composicao == {"emprestimos": 120.0, "arrendamento": 50.0}
    assert total == 170.0


def test_divida_bruta_2_contas_arrendamento_no_mesmo_nivel_trava_ambiguidade():
    linhas = [
        _row("2.01.04", "Empréstimos e Financiamentos", "2026-09-30", "2026-09-30", 100),
        _row("2.01.05.01", "Arrendamentos a pagar - Lojas", "2026-09-30", "2026-09-30", 300),
        _row("2.01.05.02", "Arrendamentos a pagar - CDs", "2026-09-30", "2026-09-30", 50),
    ]
    with pytest.raises(ErroAmbiguidade):
        valor_divida_bruta(linhas, "2026-09-30")


def test_ticker_fora_da_lista_aprovada_e_recusado_sem_rodar():
    """Trava pedida pelo usuário (07/12/2026): robô em pausa, fechado em PETR4/WEGE3/AURA33 - um
    ticker novo nunca pode rodar sozinho, mesmo que o CNPJ exista em algum outro dict do projeto.
    Recusa ANTES de qualquer busca de rede (nenhum request.get chega a ser chamado) e a mensagem
    mostra a lista aprovada, pra deixar claro que não é erro de digitação."""
    assert TICKERS_APROVADOS == ("PETR4", "WEGE3", "AURA33", "LREN3", "AMER3")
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
