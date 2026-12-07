from utils.balanco_cvm import indicadores_do_ticker

FONTE = {"fonte": "Empresa X, Demonstrações Financeiras", "link": "https://www.rad.cvm.gov.br/doc"}


def _tri(tri, **campos):
    return {"tri": tri, "fim": "31/12/2025", **FONTE, **campos}


def test_sem_registro_devolve_listas_vazias():
    r = indicadores_do_ticker("NAOEXISTE3", base={})
    assert r == {"divida_ebitda": [], "fco": [], "margem_bruta": [], "liquidez_corrente": []}


def test_deriva_fco_margem_e_liquidez_de_um_trimestre_completo():
    base = {"ABCD3": {"trimestres": [_tri(
        "3T26", receita_liquida=100.0, lucro_bruto=40.0, lucro_operacional=20.0,
        depreciacao_amortizacao=5.0, divida_bruta=80.0, caixa_equivalentes=30.0,
        ativo_circulante=60.0, passivo_circulante=40.0, fco=15.0,
    )]}}
    r = indicadores_do_ticker("ABCD3", base=base)
    assert r["fco"] == [{"tri": "3T26", "valor": 15.0}]
    assert r["margem_bruta"] == [{"tri": "3T26", "valor": 40.0}]
    assert r["liquidez_corrente"] == [{"tri": "3T26", "valor": 1.5}]
    # 1 trimestre só não tem os 3 anteriores pra fazer o EBITDA TTM - sem dado, nunca anualiza
    # multiplicando por 4.
    assert r["divida_ebitda"] == []


def test_divida_ebitda_usa_ebitda_ttm_dos_4_trimestres_nunca_1_isolado():
    trimestres = [
        _tri("4T25", lucro_operacional=10.0, depreciacao_amortizacao=2.0, divida_bruta=100.0, caixa_equivalentes=20.0),
        _tri("1T26", lucro_operacional=10.0, depreciacao_amortizacao=2.0, divida_bruta=100.0, caixa_equivalentes=20.0),
        _tri("2T26", lucro_operacional=10.0, depreciacao_amortizacao=2.0, divida_bruta=100.0, caixa_equivalentes=20.0),
        _tri("3T26", lucro_operacional=10.0, depreciacao_amortizacao=2.0, divida_bruta=100.0, caixa_equivalentes=20.0),
    ]
    base = {"ABCD3": {"trimestres": trimestres}}
    r = indicadores_do_ticker("ABCD3", base=base)
    # EBITDA TTM = 4 x (10+2) = 48; Dívida Líquida = 100-20 = 80; 80/48 - NUNCA 80/12 (1 trimestre só)
    assert r["divida_ebitda"] == [{"tri": "3T26", "valor": 80.0 / 48.0}]


def test_trimestre_sem_fonte_ou_link_e_descartado_inteiro():
    base = {"ABCD3": {"trimestres": [{"tri": "3T26", "fim": "31/12/2025", "receita_liquida": 100.0,
                                      "lucro_bruto": 40.0, "fonte": "", "link": ""}]}}
    r = indicadores_do_ticker("ABCD3", base=base)
    assert r["margem_bruta"] == []


def test_campo_faltando_deixa_so_aquele_indicador_vazio_nao_o_trimestre_inteiro():
    base = {"ABCD3": {"trimestres": [_tri("3T26", receita_liquida=100.0, lucro_bruto=40.0,
                                          ativo_circulante=60.0, passivo_circulante=40.0)]}}
    r = indicadores_do_ticker("ABCD3", base=base)
    assert r["margem_bruta"] == [{"tri": "3T26", "valor": 40.0}]
    assert r["liquidez_corrente"] == [{"tri": "3T26", "valor": 1.5}]
    assert r["divida_ebitda"] == []
    assert r["fco"] == []


def test_ebitda_ttm_zero_ou_negativo_nao_calcula_divida_ebitda():
    trimestres = [
        _tri("4T25", lucro_operacional=-10.0, depreciacao_amortizacao=2.0, divida_bruta=80.0, caixa_equivalentes=30.0),
        _tri("1T26", lucro_operacional=-10.0, depreciacao_amortizacao=2.0, divida_bruta=80.0, caixa_equivalentes=30.0),
        _tri("2T26", lucro_operacional=-10.0, depreciacao_amortizacao=2.0, divida_bruta=80.0, caixa_equivalentes=30.0),
        _tri("3T26", lucro_operacional=-5.0, depreciacao_amortizacao=2.0, divida_bruta=80.0, caixa_equivalentes=30.0),
    ]
    base = {"ABCD3": {"trimestres": trimestres}}
    r = indicadores_do_ticker("ABCD3", base=base)
    assert r["divida_ebitda"] == []


def test_so_os_8_trimestres_mais_recentes():
    trimestres = [_tri(f"T{i}", fco=float(i)) for i in range(10)]
    base = {"ABCD3": {"trimestres": trimestres}}
    r = indicadores_do_ticker("ABCD3", base=base)
    assert [p["valor"] for p in r["fco"]] == [2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0]
