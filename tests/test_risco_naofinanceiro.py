from utils.risco_naofinanceiro import avaliar_divida_ebitda, avaliar_liquidez_corrente, montar_alerta_risco

TRIS_8 = ["1T24", "2T24", "3T24", "4T24", "1T25", "2T25", "3T25", "4T25"]


def _pontos(valores, tris=TRIS_8):
    return [{"tri": t, "valor": v} for t, v in zip(tris, valores)]


# Baselines de 8 trimestres que NUNCA disparam sozinhos - usados pros 3 indicadores que não estão
# sob teste em cada caso, pra isolar o efeito de só 1 indicador (ou provar que nenhum dispara).
BASE_DIVIDA_EBITDA = [2.0, 2.5, 1.8, 2.2, 1.9, 2.3, 2.1, 2.0]       # atual no percentil 50
BASE_FCO = [5e9, 4e9, 6e9, 5e9, 4e9, 6e9, 5e9, 4e9]                 # sempre positivo
BASE_MARGEM_BRUTA = [40.0, 41.0, 39.0, 40.0, 41.0, 39.0, 40.0, 41.0]  # estável, sem outlier
BASE_LIQUIDEZ = [1.5, 1.6, 1.4, 1.55, 1.45, 1.6, 1.4, 1.5]           # estável, sem outlier


def _base(**overrides):
    indic = {
        "divida_ebitda": _pontos(BASE_DIVIDA_EBITDA),
        "fco": _pontos(BASE_FCO),
        "margem_bruta": _pontos(BASE_MARGEM_BRUTA),
        "liquidez_corrente": _pontos(BASE_LIQUIDEZ),
    }
    indic.update(overrides)
    return indic


def test_sem_nenhum_dado_vira_cinza_nunca_none_nunca_cor():
    vazio = {"divida_ebitda": [], "fco": [], "margem_bruta": [], "liquidez_corrente": []}
    r = montar_alerta_risco(vazio)
    assert r is not None
    assert r["nivel"] == "cinza"
    assert r["titulo"] == "Dado não validado"
    assert r["motivos"] == []


def test_1_indicador_com_so_1_trimestre_os_outros_completos_ainda_vira_cinza():
    """Bug corrigido 07/12/2026: faltar QUALQUER UM dos 4 (mesmo com os outros 3 completos) tem
    que virar cinza inteiro - nunca um amarelo/vermelho "parcial" que pareça ter checado os 4."""
    indic = _base(divida_ebitda=[{"tri": "4T25", "valor": 2.0}])
    r = montar_alerta_risco(indic)
    assert r["nivel"] == "cinza"
    assert r["motivos"] == []


def test_menos_de_8_trimestres_em_1_indicador_vira_cinza_mesmo_que_desse_pra_calcular():
    # liquidez_corrente dispara com 1 trimestre só matematicamente (limiar absoluto), mas a trava
    # de 8 trimestres tem prioridade - cinza, nunca amarelo.
    indic = _base(liquidez_corrente=_pontos([0.8] * 3, tris=TRIS_8[:3]))
    r = montar_alerta_risco(indic)
    assert r["nivel"] == "cinza"


def test_empresa_sem_depreciacao_em_nenhum_trimestre_vira_cinza_inteiro_nao_parcial():
    """Caso real AURA33 (07/12/2026): a empresa nunca divulga Depreciação separada, nem no método
    direto (só mostra o lucro líquido, sem reconciliação) nem no indireto (some dentro de um balde
    único "Itens que não afetam caixa", sem sub-conta). Isso faz `divida_ebitda` chegar aqui com 0
    pontos válidos (não 1, nem "menos de 8" - ZERO), enquanto os outros 3 indicadores (FCO, Margem
    Bruta, Liquidez Corrente) têm os 8 trimestres completos. Mesma regra da PETR4 (nenhum resultado
    parcial): o alerta inteiro fica cinza, nunca "3 calculados + 1 cinza"."""
    indic = _base(divida_ebitda=[])
    r = montar_alerta_risco(indic)
    assert r["nivel"] == "cinza"
    assert r["titulo"] == "Dado não validado"
    assert r["motivos"] == []


def test_nenhum_indicador_fora_do_padrao_sem_selo():
    r = montar_alerta_risco(_base())
    assert r["nivel"] is None
    assert r["motivos"] == []


def test_divida_ebitda_acima_do_percentil_75_dispara_amarelo():
    valores = [1.5, 1.6, 1.7, 1.9, 2.1, 2.3, 3.1, 3.8]
    r = montar_alerta_risco(_base(divida_ebitda=_pontos(valores)))
    assert r["nivel"] == "amarelo"
    assert "Dívida Líq/EBITDA" in r["titulo"]
    assert len(r["motivos"]) == 1
    m = r["motivos"][0]
    assert m["chave"] == "divida_ebitda"
    assert m["somaAntes"] == 4.4 and round(m["somaDepois"], 1) == 6.9
    assert "3,8x" in m["frase"] and "2,1x" in m["frase"]
    assert "EBITDA aproximado CVM" in m["frase"]


def test_divida_ebitda_disparado_mostra_composicao_emprestimo_e_arrendamento_na_frase():
    """Pedido do usuário (07/12/2026, achado com LREN3): quando Dívida Líq/EBITDA dispara, a frase
    mostrada na tela tem que detalhar quanto é empréstimo e quanto é arrendamento (IFRS 16) -
    nunca um número só escondendo a composição."""
    valores = [1.5, 1.6, 1.7, 1.9, 2.1, 2.3, 3.1, 3.8]
    pontos = _pontos(valores)
    pontos[-1]["composicao"] = {"emprestimos": 1e9, "arrendamento": 3e9}
    r = montar_alerta_risco(_base(divida_ebitda=pontos))
    assert r["nivel"] == "amarelo"
    frase = r["motivos"][0]["frase"]
    assert "Dívida Bruta" in frase
    assert "R$ 1,00 bi empréstimos" in frase
    assert "R$ 3,00 bi arrendamento (IFRS 16)" in frase


def test_divida_ebitda_disparado_sem_composicao_salva_nao_quebra_a_frase():
    """Dado antigo sem composição salva (trimestre gravado antes da regra nova) - a frase some a
    parte de composição, nunca quebra nem inventa número."""
    valores = [1.5, 1.6, 1.7, 1.9, 2.1, 2.3, 3.1, 3.8]
    r = montar_alerta_risco(_base(divida_ebitda=_pontos(valores)))
    assert r["nivel"] == "amarelo"
    assert "Dívida Bruta" not in r["motivos"][0]["frase"]


def test_divida_ebitda_caixa_liquido_nunca_dispara_mesmo_com_percentil_alto():
    # dados reais da WEGE3 (07/12/2026): empresa sempre com caixa líquido (dívida líquida < 0);
    # sem a trava, o percentil do atual bateria 87,5 (>75, "disparava"); com caixa líquido, nunca.
    valores = [-0.4413, -0.1969, -0.2653, -0.2821, -0.1895, -0.2540, -0.3021, -0.1932]
    av = avaliar_divida_ebitda(valores)
    assert av["percentil"] is None
    assert av["disparou"] is False
    r = montar_alerta_risco(_base(divida_ebitda=_pontos(valores)))
    assert r["nivel"] is None


def test_liquidez_corrente_oscilacao_pequena_de_1_trimestre_nao_dispara():
    # dados reais da WEGE3 (07/12/2026): queda de só ~0,9% abaixo do corte em 1 trimestre - ruído,
    # não "fora do padrão".
    valores = [1.7614, 1.7071, 1.7746, 1.7786, 1.5478, 1.5480, 1.5881, 1.5392]
    av = avaliar_liquidez_corrente(valores)
    assert av["disparou"] is False
    r = montar_alerta_risco(_base(liquidez_corrente=_pontos(valores)))
    assert r["nivel"] is None


def test_liquidez_corrente_2_trimestres_seguidos_abaixo_do_corte_dispara():
    # nenhum dos 2 últimos, isolado, seria "queda forte" (>5% abaixo do corte) - mas 2 seguidos já
    # é padrão suficiente pra disparar.
    valores = [1.70, 1.75, 1.72, 1.78, 1.74, 1.76, 1.50, 1.49]
    av = avaliar_liquidez_corrente(valores)
    assert av["disparou"] is True


def test_liquidez_corrente_1_trimestre_com_queda_forte_dispara_sem_precisar_do_2o():
    valores = [1.70, 1.75, 1.72, 1.78, 1.74, 1.76, 1.75, 1.00]
    av = avaliar_liquidez_corrente(valores)
    assert av["disparou"] is True


def test_fco_negativo_2_trimestres_seguidos_dispara():
    valores = [10e9, 9e9, 8e9, 9e9, 10e9, 9e9, -2e9, -5e9]
    r = montar_alerta_risco(_base(fco=_pontos(valores)))
    assert r["nivel"] == "amarelo"
    assert "queimando caixa" in r["motivos"][0]["frase"]


def test_fco_so_1_trimestre_negativo_nao_dispara():
    valores = [10e9, 9e9, 8e9, 9e9, 10e9, 9e9, 3e9, -5e9]
    r = montar_alerta_risco(_base(fco=_pontos(valores)))
    assert r["nivel"] is None


def test_margem_bruta_abaixo_media_menos_desvio_dispara():
    valores = [40.0, 41.0, 39.5, 40.5, 40.0, 39.0, 38.5, 25.0]
    r = montar_alerta_risco(_base(margem_bruta=_pontos(valores)))
    assert r["nivel"] == "amarelo"
    assert "Margem Bruta" in r["titulo"]


def test_liquidez_corrente_abaixo_da_media_menos_desvio_dispara():
    # mesma estrutura do teste de Margem Bruta: 8 valores estáveis + 1 outlier bem abaixo no fim.
    valores = [1.5, 1.6, 1.4, 1.55, 1.45, 1.6, 1.4, 0.3]
    r = montar_alerta_risco(_base(liquidez_corrente=_pontos(valores)))
    assert r["nivel"] == "amarelo"
    assert "Liquidez Corrente" in r["titulo"]


def test_liquidez_corrente_estruturalmente_abaixo_de_1_mas_estavel_nao_dispara():
    # bug corrigido 07/12/2026 (achado com PETR4 real): empresa com liquidez SEMPRE <1 por
    # natureza do negócio, mas estável/melhorando, não é "fora do padrão da própria empresa".
    valores = [0.70, 0.72, 0.76, 0.82, 0.71, 0.74, 0.85, 0.90]
    r = montar_alerta_risco(_base(liquidez_corrente=_pontos(valores)))
    assert r["nivel"] is None


def test_liquidez_corrente_dentro_do_padrao_nao_dispara():
    r = montar_alerta_risco(_base())
    assert r["nivel"] is None


def test_2_indicadores_disparados_vira_vermelho_so_com_os_que_dispararam():
    indic = _base(
        fco=_pontos([10e9, 9e9, 8e9, 9e9, 10e9, 9e9, -2e9, -5e9]),
        liquidez_corrente=_pontos([1.5, 1.5, 1.4, 1.3, 1.2, 1.1, 1.0, 0.8]),
    )
    r = montar_alerta_risco(indic)
    assert r["nivel"] == "vermelho"
    assert len(r["motivos"]) == 2
    assert {m["chave"] for m in r["motivos"]} == {"fco", "liquidez_corrente"}


def test_valores_ausentes_nao_viram_zero():
    # 9 trimestres brutos, 1 com valor None no meio - só os 8 válidos contam, e o None nunca vira
    # ponto 0 nas barras.
    pontos = _pontos([1.0] * 4 + [1.0] * 4, tris=TRIS_8)
    pontos.insert(4, {"tri": "X24", "valor": None})
    r = montar_alerta_risco(_base(liquidez_corrente=pontos))
    assert all(p["valor"] is not None for p in r.get("motivos") or [] for p in (p.get("pontos") or []))
    # com todos os valores reais = 1.0 (nunca abaixo de 1), não deveria disparar
    assert r["nivel"] is None
