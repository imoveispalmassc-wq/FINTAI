"""Estudo dos 3 módulos (pedido do usuário, 24/12/2026)."""
from tela.estudo import MODULOS, avaliar, conservador, crescimento, dados_de_ordem, entrada, etapas, ordenar, quantitativo, titulo
from tela.estudo_visual import html, notas
from tela.montagem_js import js_da_tela
from utils.lynch import peg_realizado


def _p(**k):
    return {"preco": 69.0, "pl": 10.0, "lpa": 6.9, "conservadorFaixa": {"ancora1a": 100.0, "oportunidadeAte": 70.0},
            "lynch": {"pegRealizado": {"peg": 0.8, "avisos": []}, "lucroTrimestre": 20.0, "receitaTrimestre": 8.0}, "indiceGrafico": "Nasdaq",
            "minimas": {"data": "20/11", "fecha": True, "acao": {"hoje": 69.0, "media": 80.0, "dist": -13.75, "abaixo": True},
                        "indice": {"hoje": 900.0, "media": 1000.0, "dist": -10.0, "abaixo": True}}, **k}


def test_passa_nos_tres_e_limites():
    a = avaliar(_p())
    assert a["passa"] == 3 and a["alerta"] is None
    assert conservador(_p(preco=70.0))[0] is True and conservador(_p(preco=70.01))[0] is False


def test_conservador_fala_a_lingua_da_regua():
    """Pedido do usuário (25/12/2026, BBAS3): "0,68 da âncora (limite 0,70)" era conta interna. Mesmos nomes e valor do gráfico."""
    bbas = {"conservadorFaixa": {"ancora1a": 21.13, "oportunidadeAte": 14.79, "caroAcima": 27.46}}
    assert conservador(_p(preco=14.44, **bbas)) == (True, "preço na Faixa inferior (até 14,79), 32% abaixo do preço médio de 1 ano")
    assert conservador(_p(preco=20.0, **bbas)) == (False, "preço na Zona neutra, 5% abaixo do preço médio de 1 ano; a Faixa inferior vai até 14,79")
    assert conservador(_p(preco=21.13, **bbas))[1].startswith("preço na Zona neutra, igual ao preço médio de 1 ano;")
    assert conservador(_p(preco=27.46, **bbas))[1].startswith("preço na Zona neutra, 30% acima")
    assert conservador(_p(preco=28.0, **bbas))[1].startswith("preço na Faixa superior, 33% acima")


def test_sem_peg_usa_lucro_e_receita_e_nunca_o_pl_sozinho():
    sem = {"pegRealizado": {"peg": None, "motivo": "x"}}
    assert crescimento(_p(pl=2.0, lynch=sem))[0] is None                                   # P/L baixo não basta
    sobe = {**sem, "lucroTrimestre": 20.0, "receitaTrimestre": 5.0}
    assert crescimento(_p(lynch=sobe))[0] is True
    assert crescimento(_p(lynch={**sobe, "receitaTrimestre": -1.0}))[0] is False
    assert crescimento(_p(lynch={**sobe, "cardFuturo": {"plFuturo": 12.0}}))[0] is False    # guidance menor que o lucro atual
    ok, texto = crescimento(_p(lynch={**sobe, "cardFuturo": {"plFuturo": None, "ajustado": {"plFuturo": 4.0, "descontado": True}}}))
    assert ok is True and "P/L guidance sem o ajuste 4,00" in texto
    assert crescimento(_p(pl=None, lpa=-0.33, lynch=sobe))[0] is False                      # HAPV3: com prejuízo o P/L vem vazio
    ok, texto = crescimento(_p(pl=None, lpa=None, lynch=sobe))
    assert ok is None and "falta o lucro de 12 meses" in texto                              # Yahoo fora do ar não vira "passa"


def test_coluna_falta_na_etapa_em_que_parou():
    def f(**k):
        return avaliar(_p(**k))["falta"]
    assert f() is None
    assert f(preco=84.0) == "preço cair 16,7%" and f(preco=70.01) == "preço cair menos de 0,1%"
    acima, m = {"hoje": 1040.0, "media": 1000.0, "dist": 4.0, "abaixo": False}, _p()["minimas"]
    assert f(minimas={**m, "fecha": False, "indice": acima}) == "índice cair 3,8%"
    assert f(minimas={**m, "fecha": False, "indice": acima, "acao": {**acima, "hoje": 1250.0}}) == "cair 20,0%, índice 3,8%"
    assert f(minimas=None) == "sem dado" and f(lpa=-1.0) == "prejuízo 12m"
    sem = {"pegRealizado": {"peg": None}, "lucroTrimestre": 12.0, "receitaTrimestre": 5.0}
    casos = {"lucro +2,8% → 10%": {**sem, "lucroTrimestre": 2.8}, "receita +0,2% → 5%": {**sem, "receitaTrimestre": 0.2}, "lucro caiu 39,5%": {"pegRealizado": {"peg": 0.3}, "lucroTrimestre": -39.5},
             "receita caiu 4,0%": {**sem, "receitaTrimestre": -4.0}, "lucro caiu 8,0%": {**sem, "lucroTrimestre": -8.0},
             "prejuízo no tri.": {**sem, "trimestrePrejuizo": True}, "P/L guidance": {**sem, "cardFuturo": {"plFuturo": 12.0}}}
    assert {f(lynch=v) for v in casos.values()} == set(casos) and all(f(lynch=v) == k for k, v in casos.items())


def test_linha_da_etapa_em_cada_aba():
    e = etapas(_p())
    assert [(k, v["n"], v["estado"], v["parou"]) for k, v in e.items()] == [("lynch", 1, "sim", None), ("graham", 2, "sim", None), ("simons", 3, "sim", None)]
    assert e["simons"]["motivo"] == "Ação 13,8% abaixo e Nasdaq 10,0% abaixo da média das mínimas (precisa dos dois abaixo)"
    e = etapas(_p(lpa=-1.0))                    # parou no Crescimento: a regra das outras abas aparece, com o aviso
    assert e["lynch"]["estado"] == "nao" and e["lynch"]["parou"] is None and e["graham"]["estado"] == "sim"
    assert e["graham"]["parou"] == e["simons"]["parou"] == "No Estudo, a ação parou na etapa 1 (Crescimento)."
    assert etapas(_p(minimas=None))["simons"]["estado"] == "sem"
    js = js_da_tela("detalhe")
    assert js.count("$('etapa').innerHTML = etapaHtml()") == 2                              # troca de aba e cotação nova
    assert '"etapas")' in open("app.py", encoding="utf-8").read()


def test_minimos_do_lucro_e_da_receita_e_o_peg_so_informa():
    """28/12/2026, pedido do usuário, medido em 10 anos: lucro +10% e receita +5%; o PEG não aprova nem reprova."""
    def f(lucro, receita, **k):
        return crescimento(_p(lynch={"lucroTrimestre": lucro, "receitaTrimestre": receita, **k}))
    assert f(10.0, 5.0)[0] is True and f(9.96, 4.96)[0] is True                             # na tela aparecem 10,0% e 5,0%
    assert f(9.9, 5.0)[0] is False and f(10.0, 4.9)[0] is False
    alto, baixo = {"pegRealizado": {"peg": 1.45}}, {"pegRealizado": {"peg": 0.32}}
    assert f(32.3, 18.8, **alto) == (True, "no trimestre, lucro por ação +32,3% (mínimo 10%) e receita +18,8% (mínimo 5%) em um ano; PEG 1,45 só informa")
    assert f(-39.5, 20.0, **baixo)[0] is False and f(None, None, **baixo)[0] is None        # VIVA3; sem o trimestre, "sem dado"


def test_banco_e_seguradora_so_o_lucro():
    def f(lucro, receita=None, **k):
        return avaliar(_p(financeira=True, lynch={"lucroTrimestre": lucro, "receitaTrimestre": receita}, **k))
    assert f(5.0)["passa"] == 3 and f(13.7, -17.9)["passa"] == 3                            # BPAC11: a receita de banco não decide
    assert f(0.8)["falta"] == "lucro +0,8% → 5%" and f(None, 30.0)["falta"] == "sem dado"
    assert f(20.0, semReceita=True, alertaBancario={"fundamentosEmAlerta": 2})["falta"] == "fundamentos"
    assert "receita" not in f(5.0)["criterios"][0]["motivo"]


def test_salto_no_lucro_so_avisa():
    """MU e SNDK (28/12/2026, pedido do usuário): "deixe o salto como aviso"."""
    def f(lucro, **k):
        return avaliar(_p(lynch={"lucroTrimestre": lucro, "receitaTrimestre": 366.0}, **k))
    assert f(795.4)["salto"] and not f(300.0)["salto"] and not f(795.4, lpa=-1.0)["salto"]
    assert f(795.4)["passa"] == f(300.0)["passa"] == 3 and not f(795.4)["ressalva"]


def test_quantitativo_exige_acao_e_indice_abaixo_da_media():
    ok, texto = quantitativo(_p())
    assert ok is True and "ação 13,8% abaixo (69,00 x 80,00)" in texto and "Nasdaq 10,0% abaixo" in texto
    m = _p()["minimas"]
    ok, texto = quantitativo(_p(minimas={**m, "fecha": False, "indice": {**m["indice"], "dist": 4.4, "abaixo": False}}))
    assert ok is False and "Nasdaq 4,4% acima" in texto
    assert quantitativo(_p(minimas=None))[0] is None


def test_sem_dado_nao_conta_alerta_aparece_e_texto_neutro():
    a = avaliar({"preco": 10.0, "seloFundamentos": {"nivel": 2, "titulo": "Fundamentos em alerta"}})
    assert a["passa"] == 0 and [c["avaliado"] for c in a["criterios"]] == [True, False, False]
    lista = [("BBB", avaliar(_p())), ("AAA.SA", a)]
    blocos = [(titulo(x), " ".join(c["motivo"] for c in x["criterios"])) for t, x in lista]
    assert blocos[0][0] == "3 de 3 etapas" and blocos[1][0] == "Sem dado para avaliar · Fundamentos em alerta"
    assert a["criterios"][0]["passa"] is None and a["alerta"] and not lista[0][1]["alerta"]
    junto = " ".join(t + x for t, x in blocos).lower()
    assert not any(x in junto for x in ("compr", "vend", "oportunidade", "barat"))


def test_funil_crescimento_primeiro_e_queda_por_ultimo():
    """Pedido do usuário (24/12/2026): a queda nunca é avaliada antes do lucro e do preço."""
    assert MODULOS == ("Crescimento", "Conservador", "Quantitativo")
    cara = avaliar(_p(lynch={"lucroTrimestre": -1.0, "receitaTrimestre": 8.0}))
    assert cara["passa"] == 0 and [c["avaliado"] for c in cara["criterios"]] == [True, False, False]     # preço e queda bons não salvam
    preco = avaliar(_p(preco=90.0))
    assert preco["passa"] == 1 and preco["criterios"][2]["motivo"] == "parou no Conservador"


def test_tela_abre_no_crescimento_e_os_botoes_seguem_a_ordem():
    html = open("tela/detalhe.html", encoding="utf-8").read()
    assert html.index('data-modo="lynch"') < html.index('data-modo="simons"') < html.index('data-modo="graham"')
    assert all("getItem('fintai-modo') || 'lynch'" in js_da_tela(t) for t in ("detalhe", "detalhe_fundo"))


def test_o_que_conta_como_lucro_oscilante():
    assert peg_realizado(10.0, [(2023, 2.0), (2024, -1.0), (2025, 3.0), (2026, 4.0)])["oscilou"] == "prejuízo em 2024"
    assert peg_realizado(10.0, [(2023, 2.0), (2024, 1.61), (2025, 3.0)])["oscilou"] == ""   # caiu 19,5%
    rapido = peg_realizado(10.0, [(2023, 1.0), (2024, 1.6), (2025, 2.5)])                    # só cresceu rápido
    assert rapido["ciclica"] and rapido["oscilou"] == ""


def test_marca_quem_so_passa_com_ganho_pontual():
    """PSSA3, 24/12/2026: lucro oficial +0,8%, mas 14% menor sem os ganhos pontuais. Continua passando, só que marcada."""
    com = {"avisosLucro": [{"texto": "x"}, {"variacaoSemGanho": -14}]}
    a = avaliar(_p(**com))
    assert a["passa"] == 3 and a["ressalva"] and "14% menor" in a["criterios"][0]["motivo"]
    assert "Atendida com ressalva" in html(a)
    assert (etapas(_p(**com))["lynch"]["estado"], etapas(_p())["lynch"]["estado"]) == ("ressalva", "sim")       # a aba da ação diz o mesmo (ITUB4, 30/12/2026)
    assert etapas(_p(**com))["graham"]["estado"] == "sim"
    assert not avaliar(_p())["ressalva"] and "ressalva'" not in html(avaliar(_p()))
    assert not avaliar(_p(avisosLucro=[{"variacaoSemGanho": 5}]))["ressalva"]
    ja_nao_passa = avaliar(_p(lpa=-1.0, **com))
    assert not ja_nao_passa["ressalva"] and "pontuais" not in ja_nao_passa["criterios"][0]["motivo"]


def test_saiu_de_prejuizo_para_lucro_conta_como_alta():
    """AXIA3 e USIM5 (24/12/2026): sem porcentagem sobre prejuízo, mas receita e lucro de 12 meses continuam exigidos."""
    lynch = {"pegRealizado": {"peg": None}, "lucroTrimestre": None, "receitaTrimestre": 5.3, "saiuDePrejuizo": True, "trimestreRotulo": "Lucro no trimestre"}
    ok, texto = crescimento(_p(lynch=lynch))
    assert ok is True and "no trimestre, saiu de prejuízo para lucro e receita" in texto and "receita +5,3%" in texto
    a = avaliar(_p(lynch={**lynch, "receitaTrimestre": -6.1}))
    assert a["passa"] == 0 and a["falta"] == "receita caiu 6,1%"
    assert crescimento(_p(lynch={**lynch, "receitaTrimestre": None}))[0] is None
    assert crescimento(_p(lpa=-1.0, lynch=lynch))[0] is False
    assert crescimento(_p(lynch={**lynch, "saiuDePrejuizo": False}))[0] is None
    assert avaliar(_p(lynch={**lynch, "receitaTrimestre": 0.3}))["falta"] == "receita +0,3% → 5%"                       # AXIA3


def test_quando_marca_que_saiu_de_prejuizo():
    from tela.modos import trimestre_oficial
    from utils.trimestre_cvm import para_tela
    import datetime as dt
    r = {"fim": "30/09/2026", "fim_antes": "30/09/2025", "fonte": "x", "url": "x", "receita": 2.0, "receita_antes": 1.0}
    for lucro, antes, saiu in ((5.0, -3.0, True), (-1.0, -3.0, False), (5.0, 3.0, False)):
        assert para_tela("A", dt.date(2026, 12, 24), {"A": {**r, "lucro": lucro, "lucro_antes": antes}})["saiuDePrejuizo"] is saiu
        tri = [{"fim": f"t{i}", "lpa": lucro} for i in range(4)]
        assert trimestre_oficial({"status": "ok", "trimestres": tri, "trimestre_ano_antes": {"fim": "t", "lpa": antes}})["saiuDePrejuizo"] is saiu


def test_lucro_que_so_existe_pelo_ganho_pontual_leva_a_marca():
    """IONQ (24/12/2026): a operação teve prejuízo e o lucro veio do valor dos bônus de subscrição. Passa, só que marcada."""
    a = avaliar(_p(avisosLucro=[{"texto": "x"}, {"operacaoPrejuizo": True}]))
    assert a["ressalva"] and "a operação da empresa teve prejuízo no trimestre" in a["criterios"][0]["motivo"]
    from tela.dados import avisos_lucro
    tri = lambda *fins: {"trimestres": [{"fim": f} for f in fins]}        # noqa: E731
    assert avisos_lucro("IONQ", tri("30/06/2026", "30/09/2026"))[0]["operacaoPrejuizo"]
    assert "operacaoPrejuizo" not in avisos_lucro("IONQ", tri("30/09/2026", "31/12/2026"))[0]


def test_lucro_que_so_subiu_pelo_imposto_leva_a_marca():
    """PANW (24/12/2026): antes do imposto o lucro caiu 94%; o benefício de imposto fez o lucro oficial subir."""
    a = avaliar(_p(avisosLucro=[{"variacaoAntesImposto": -94}]))
    assert a["ressalva"] and "antes do imposto, o lucro do trimestre caiu 94%" in a["criterios"][0]["motivo"]
    assert not avaliar(_p(avisosLucro=[{"variacaoAntesImposto": 10}]))["ressalva"]
    from tela.dados import avisos_lucro
    tri = lambda *fins: {"trimestres": [{"fim": f} for f in fins]}        # noqa: E731
    assert avisos_lucro("PANW", tri("31/07/2026", "31/10/2026"))[0]["variacaoAntesImposto"] == -94
    assert "variacaoAntesImposto" not in avisos_lucro("PANW", tri("31/10/2026", "31/01/2027"))[0]


def test_acao_x_indice_so_informa():
    """Caso NVDA (26/12/2026): 23,4% abaixo da própria média e o Nasdaq 5,1% acima = -28,5 pontos. Não muda etapa; sem dado, vazia."""
    m = {"data": "24/12", "fecha": False, "acao": {"hoje": 141.83, "media": 185.12, "dist": -23.4, "abaixo": True},
         "indice": {"hoje": 25187.0, "media": 23971.02, "dist": 5.1, "abaixo": False}}
    com, sem = avaliar(_p(minimas=m)), avaliar(_p(minimas=None))
    assert com["passa"] == sem["passa"] == 2 and avaliar(_p())["passa"] == 3
    assert com["forca"]["dif"] == -28.5 and sem["forca"] is None
    texto, outro = html(com), html(sem)
    assert "↓ 23,4%" in texto and "↑ 5,1%" in texto and "Ação 28,5 pontos abaixo do Nasdaq" in texto and "só informa" in texto
    assert "uma conta do app. Fechamento de 24/12." in texto and "só informa" not in outro


def b3(acao=80.0, indice=950.0, dividendo=4.0, **k):
    p = eua(acao, indice, **{"codMoeda": "BRL", "indiceGrafico": "Ibovespa", "dividendo": dividendo, "preco": 80.0, **k})
    p["minimas"]["semLimite"] = True
    return p


def test_brasil_tem_quantitativo_e_dividendos_e_o_conservador_so_informa():
    """28/12/2026, pedido do usuário, medido em 10 anos: na B3 a queda de 30% não aprova nem reprova."""
    a = avaliar(b3())
    assert [c["modulo"] for c in a["criterios"]] == ["Crescimento", "Quantitativo", "Dividendos"] and a["passa"] == 3 and a["brasil"]
    assert conservador(b3())[0] is False and entrada(b3())["acao"]["entrada"] == 80.0        # fora da Faixa inferior, e ela não limita a entrada
    assert avaliar(b3(dividendo=3.19))["passa"] == 2 and avaliar(b3(dividendo=3.2))["passa"] == 3           # 4% do preço de 80
    assert avaliar(b3(dividendo=1.6))["falta"] == "dividendo 2,0% → 4%" and avaliar(b3(dividendo=None))["falta"] == "sem dado"
    parada = avaliar(b3(60.0))
    assert parada["passa"] == 1 and parada["falta"] == "preço cair 13,0%" and parada["criterios"][2]["avaliado"] is False
    assert [c["modulo"] for c in avaliar(eua())["criterios"]] == list(MODULOS)                # EUA não mudam
    sem = b3()
    del sem["minimas"]["entrada"]
    assert quantitativo(sem)[0] is None


def test_linha_da_aba_no_brasil():
    e = etapas(b3(60.0))
    assert [e[m]["n"] for m in ("lynch", "simons", "graham")] == [1, 2, None] and e["graham"]["parou"] is None and e["graham"]["estado"] == "nao"
    assert [etapas(eua())[m]["n"] for m in ("lynch", "graham", "simons")] == [1, 2, 3]
    assert "'Só informa'" in js_da_tela("detalhe") and "M.semLimite" in js_da_tela("detalhe")


def test_inadimplencia_do_banco_so_avisa():
    """26/12/2026, pedido do usuário: em alta não tira da etapa, só marca (BBDC4: 4,1% -> 4,6%)."""
    def banco(valores, alerta):
        pontos = [{"label": t, "valor": v} for t, v in zip(("4T25", "1T26", "2T26", "3T26"), valores)]
        return _p(alertaBancario={"inadimplencia": {"pontos": pontos or None, "comparavel": bool(pontos), "emAlerta": alerta}})
    sobe, estavel, sem = (avaliar(banco(*x)) for x in (((4.1, 4.2, 4.3, 4.6), True), ((1.9, 1.9, 1.9, 2.0), False), ((), False)))
    assert [a["passa"] for a in (sobe, estavel, sem)] == [avaliar(_p())["passa"]] * 3
    assert [a["ressalva"] for a in (sobe, estavel, sem)] == [True, False, False]
    assert "Atendida com ressalva" in html(sobe) and "Atendida com ressalva" not in html(sem)
    texto = [a["criterios"][0]["motivo"] for a in (sobe, estavel, sem)]
    assert "inadimplência em alta, 4,60% no 3T26, contra 4,10% no 4T25" in texto[0]
    assert "Inadimplência estável, 2,00% no 3T26" in texto[1] and "Sem inadimplência oficial" in texto[2]
    assert "nadimplência" not in avaliar(_p())["criterios"][0]["motivo"]                      # quem não é banco
    assert "nadimplência" not in avaliar(_p(semReceita=True))["criterios"][0]["motivo"]       # corretora também não
    eua = avaliar({**banco((), False), "sedeEua": True})["criterios"][0]["motivo"]            # JPM, WFC
    assert "Sem inadimplência comparável à dos bancos brasileiros" in eua


def test_motivo_lista_cada_fundamento_em_alerta():
    """27/12/2026: a BBAS3 tem 4 itens em alerta e o Estudo só dizia "Fundamentos em alerta"."""
    pontos = [{"label": "4T25", "valor": 5.17}, {"label": "3T26", "valor": 6.08}]
    inad = {"chave": "inadimplencia", "linha": "Inadimplência em alta", "pontos": pontos, "comparavel": True, "emAlerta": True}
    outros = [{"chave": c, "linha": t} for c, t in (("lucro", "Lucro em queda"), ("roe", "ROE em queda (6,6%)"), ("dividendo", "Dividendo reduzido"))]
    a = avaliar(_p(lpa=-1.0, alertaBancario={"nivel": 3, "titulo": "Fundamentos em alerta", "inadimplencia": inad, "motivos": [inad, *outros]}))
    texto = html(a)
    assert titulo(a) == "0 de 3 etapas · Fundamentos em alerta" and "4 de 4 em alerta" in texto
    ordem = [texto.index(t) for t in ("Inadimplência em alta</b><small>6,08% no 3T26, contra 5,17% no 4T25", "Lucro em queda", "ROE em queda</b><small>6,6%", "Dividendo reduzido")]
    assert ordem == sorted(ordem)
    a = avaliar(_p(seloFundamentos={"nivel": 2, "titulo": "Fundamentos em alerta", "motivos": ["Lucro em queda", "Dividendo reduzido"]}))
    assert html(a).index("Lucro em queda") < html(a).index("Dividendo reduzido")
    assert "Fundamentos" not in html(avaliar(_p()))
    calmo = {**inad, "emAlerta": False, "linha": "Inadimplência estável"}
    texto = html(avaliar(_p(alertaBancario={"nivel": 1, "titulo": "Observar", "inadimplencia": calmo, "motivos": [calmo, outros[1]]})))
    assert "1 de 4 em alerta" in texto and "ev-f neutro'><b>Inadimplência estável" in texto and "ev-f nao'><b>ROE em queda" in texto


def eua(acao=80.0, indice=950.0, **k):
    """`_p` com a entrada dos EUA: ação hoje 69, índice hoje 900."""
    lado = lambda v: {"entrada": v, "fundo": v * .9, "antes": v * 1.1}      # noqa: E731
    return _p(ticker="XYZ", minimas={**_p()["minimas"], "entrada": {"acao": lado(acao), "indice": lado(indice)}}, **k)


def test_eua_pede_acao_e_indice_na_entrada():
    """28/12/2026, pedido do usuário: um só não aprova; a entrada da ação nunca fica acima da Faixa inferior."""
    assert entrada(_p()) is None and entrada(eua())["acao"]["entrada"] == 70.0 and avaliar(eua())["passa"] == 3
    assert "ação 69,00, entrada 70,00; Nasdaq 900,00, entrada 950,00; precisa dos dois" in quantitativo(eua())[1]
    for p, falta in ((eua(60.0), "preço cair 13,0%"), (eua(indice=850.0), "índice cair 5,6%"), (eua(60.0, 850.0), "cair 13,0%, índice 5,6%")):
        a = avaliar(p)
        assert a["passa"] == 2 and a["falta"] == falta
    e = etapas(eua(indice=850.0))["simons"]
    assert e["estado"] == "nao" and e["motivo"] == "Ação: tocou a entrada; Nasdaq: falta cair 5,6% até a entrada (precisa dos dois)"


def test_ordem_de_cada_pais_no_empate():
    """28/12/2026, pedido do usuário, medido em 10 anos: EUA pela receita; Brasil por receita ÷ P/L e dividendos. Banco usa o lucro."""
    def x(passa=1, brasil=False, **k):
        return {"antes": (-passa, False, False, False), "brasil": brasil, "cresce": None, "pl": 10.0, "dy": None, **k}
    eua_ = {"MU": x(cresce=366.0), "ZETA": x(cresce=46.0, pl=266.0), "SNDK": x(2, cresce=50.0), "NADA": x()}
    assert ordenar(eua_) == ["SNDK", "MU", "ZETA", "NADA"]                                   # o P/L não muda a ordem nos EUA
    br = {"A": x(brasil=True, cresce=30.0, pl=5.0, dy=1.0), "B": x(brasil=True, cresce=20.0, pl=5.0, dy=9.0), "C": x(brasil=True, cresce=60.0, pl=60.0, dy=5.0)}
    assert ordenar(br) == ["B", "A", "C"]                                                   # posições: A (1, 3), B (2, 1), C (3, 2)
    assert set(ordenar({**eua_, **br})) == {*eua_, *br} and ordenar({}) == []
    a = avaliar(_p())
    assert dados_de_ordem(_p(), a)["cresce"] == 8.0 and dados_de_ordem(_p(financeira=True), a)["cresce"] == 20.0


def test_americana_com_prejuizo_no_trimestre_e_reprovada_e_nunca_sem_dado():
    """BA (29/12/2026): -0,26 contra -7,14 um ano antes não tem percentual; 12 meses positivos escondiam o prejuízo."""
    from tela.modos import trimestre_oficial
    def lynch(ult, antes):
        tri = [{"fim": f"t{i}", "lpa": 3.0} for i in range(3)] + [{"fim": "t4", "lpa": ult}]
        rec = [{"fim": f"r{i}", "valor": 100.0 + 10 * i} for i in range(5)]
        return trimestre_oficial({"status": "ok", "trimestres": tri, "trimestre_ano_antes": {"fim": "t", "lpa": antes}, "receita_trimestres": rec})
    for antes in (-7.14, 2.0):
        passa, motivo = crescimento(_p(lynch=lynch(-0.26, antes)))
        assert passa is False and motivo.startswith("prejuízo no último trimestre")
    passa, motivo = crescimento(_p(lynch=lynch(0.0, -0.48)))      # ESTC: arredondado, não se afirma nada
    assert passa is None and "0,00" in motivo
    assert "trimestrePrejuizo" not in lynch(2.5, 2.0) and crescimento(_p(lynch=lynch(2.5, -1.0)))[0] is True


def test_acao_com_menos_de_12_meses_diz_o_motivo_no_quantitativo():
    """AZUL3, 29/12/2026: código novo desde 10/02/2026; a etapa aparecia vazia, sem dizer por quê."""
    nova = {**_p(minimas=None), "faixas": {"1a": {"curto": "desde 10/02/2026"}}}
    assert quantitativo(nova) == (None, "menos de 12 meses de pregões, desde 10/02/2026")
    parou = [{"modulo": "Crescimento", "avaliado": True, "passa": False, "motivo": "x"}, {"modulo": "Quantitativo", "avaliado": False, "passa": None, "motivo": "parou"}]
    assert notas(nova, parou)["Quantitativo"] == ["Menos de 12 meses de pregões, desde 10/02/2026"]
    antiga = {**nova, "faixas": {"1a": {"curto": "52 semanas"}}}
    assert notas(antiga, parou)["Quantitativo"] == [] and "sem 12 meses" in quantitativo(antiga)[1]
    juros = {"selic": 13.75, "fim": None}
    quadro = {"brasil": True, "criterios": parou, "quadros": {}, "notas": notas(nova, parou), "juros": juros}
    assert "Menos de 12 meses de pregões, desde 10/02/2026." in html(quadro) and "Juros do Brasil" in html(quadro)
