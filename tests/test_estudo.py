"""Estudo dos 3 módulos (pedido do usuário, 24/12/2026)."""
from tela.estudo import MODULOS, avaliar, conservador, crescimento, etapas, linhas_da_tabela, motivos, ordenar, quantitativo
from tela.montagem_js import js_da_tela
from utils.lynch import peg_realizado


def _p(**k):
    return {"preco": 69.0, "pl": 10.0, "lpa": 6.9, "conservadorFaixa": {"ancora1a": 100.0, "oportunidadeAte": 70.0},
            "lynch": {"pegRealizado": {"peg": 0.8, "avisos": []}}, "indiceGrafico": "Nasdaq",
            "minimas": {"data": "20/11", "fecha": True, "acao": {"hoje": 69.0, "media": 80.0, "dist": -13.75, "abaixo": True},
                        "indice": {"hoje": 900.0, "media": 1000.0, "dist": -10.0, "abaixo": True}}, **k}


def test_passa_nos_tres_e_limites():
    a = avaliar(_p())
    assert a["passa"] == 3 and a["alerta"] is None
    assert conservador(_p(preco=70.0))[0] is True and conservador(_p(preco=70.01))[0] is False
    assert crescimento(_p(lynch={"pegRealizado": {"peg": 1.0}}))[0] is False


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
    sem = {"pegRealizado": {"peg": None}, "lucroTrimestre": 5.0, "receitaTrimestre": 5.0}
    casos = {"PEG 2,04 → 1": {"pegRealizado": {"peg": 2.04}}, "lucro caiu 39,5%": {"pegRealizado": {"peg": 0.3}, "lucroTrimestre": -39.5},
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


def test_peg_baixo_com_lucro_do_trimestre_em_queda_nao_passa():
    """VIVA3, 24/12/2026: PEG 0,32 com o lucro do trimestre 39,5% menor que um ano antes."""
    peg = {"pegRealizado": {"peg": 0.32, "avisos": []}}
    ok, texto = crescimento(_p(lynch={**peg, "lucroTrimestre": -39.5}))
    assert ok is False and texto == "PEG 0,32 (limite 1,00), mas o lucro do trimestre caiu 39,5% em um ano"
    assert crescimento(_p(lynch={**peg, "trimestrePrejuizo": True}))[0] is False
    assert crescimento(_p(lynch={**peg, "lucroTrimestre": 3.4}))[0] is True
    assert crescimento(_p(lynch={**peg, "lucroTrimestre": -0.02}))[0] is True               # igual a um ano antes (BBSE3)
    ok, texto = crescimento(_p(lynch=peg))
    assert ok is True and "sem o lucro do trimestre para conferir" in texto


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
    lista = ordenar([("AAA.SA", a), ("BBB", avaliar(_p()))])
    blocos = motivos(lista)
    assert blocos[0][0] == "BBB · 3 de 3" and blocos[1][0] == "AAA · 0 de 3 · Fundamentos em alerta"
    tab = linhas_da_tabela(lista)
    assert tab[0]["Conservador"] == 1 and tab[1]["Crescimento"] == -1 and tab[1]["Quantitativo"] == -2 and tab[1]["_alerta"] and not tab[0]["_alerta"]
    junto = " ".join(t + x for t, x in blocos).lower()
    assert not any(x in junto for x in ("compr", "vend", "oportunidade", "barat"))


def test_funil_crescimento_primeiro_e_queda_por_ultimo():
    """Pedido do usuário (24/12/2026): a queda nunca é avaliada antes do lucro e do preço."""
    assert MODULOS == ("Crescimento", "Conservador", "Quantitativo")
    cara = avaliar(_p(lynch={"pegRealizado": {"peg": 1.5}}))
    assert cara["passa"] == 0 and [c["avaliado"] for c in cara["criterios"]] == [True, False, False]     # preço e queda bons não salvam
    preco = avaliar(_p(preco=90.0))
    assert preco["passa"] == 1 and preco["criterios"][2]["motivo"] == "parou no Conservador"
    assert [t for t, _ in ordenar([("semdado", avaliar(_p(lynch={}))), ("cara", cara), ("preco", preco)])] == ["preco", "cara", "semdado"]


def test_tela_abre_no_crescimento_e_os_botoes_seguem_a_ordem():
    html = open("tela/detalhe.html", encoding="utf-8").read()
    assert html.index('data-modo="lynch"') < html.index('data-modo="graham"') < html.index('data-modo="simons"')
    assert all("getItem('fintai-modo') || 'lynch'" in js_da_tela(t) for t in ("detalhe", "detalhe_fundo"))


def test_lucro_oscilante_quem_decide_e_o_trimestre():
    """Pedido do usuário, 24/12/2026: na PETR4 o PEG depende do ano em que a conta começa."""
    petr = peg_realizado(3.8, [(2021, 8.18), (2022, 14.44), (2023, 9.57), (2024, 2.84), (2025, 8.54)])
    assert petr["peg"] > 1 and petr["oscilou"] == "lucro caiu 34% em 2023"
    ok, texto = crescimento(_p(lynch={"pegRealizado": petr, "lucroTrimestre": 21.5, "receitaTrimestre": 32.4}))
    assert ok is True and texto.startswith("PEG 3,") and "não decide (lucro caiu 34% em 2023); no trimestre, lucro por ação +21,5%" in texto
    lren = peg_realizado(5.9, [(2021, .604), (2022, 1.206), (2023, .926), (2024, 1.138), (2025, 1.442)])
    assert lren["peg"] < 1                                                                 # PEG baixo também não basta
    a = avaliar(_p(lynch={"pegRealizado": lren, "lucroTrimestre": 5.0, "receitaTrimestre": -1.2}))
    assert a["passa"] == 0 and a["falta"] == "receita caiu 1,2%"
    assert crescimento(_p(lynch={"pegRealizado": lren}))[0] is None                        # sem o trimestre: sem dado, nunca "passa"
    assert crescimento(_p(lynch={"pegRealizado": lren, "trimestrePrejuizo": True}))[0] is False


def test_o_que_conta_como_lucro_oscilante():
    assert peg_realizado(10.0, [(2023, 2.0), (2024, -1.0), (2025, 3.0), (2026, 4.0)])["oscilou"] == "prejuízo em 2024"
    assert peg_realizado(10.0, [(2023, 2.0), (2024, 1.61), (2025, 3.0)])["oscilou"] == ""   # caiu 19,5%
    rapido = peg_realizado(10.0, [(2023, 1.0), (2024, 1.6), (2025, 2.5)])                    # só cresceu rápido: o PEG continua decidindo
    assert rapido["ciclica"] and rapido["oscilou"] == "" and crescimento(_p(lynch={"pegRealizado": rapido}))[0] is True


def test_marca_quem_so_passa_com_ganho_pontual():
    """PSSA3, 24/12/2026: lucro oficial +0,8%, mas 14% menor sem os ganhos pontuais. Continua passando, só que marcada."""
    com = {"avisosLucro": [{"texto": "x"}, {"variacaoSemGanho": -14}]}
    a = avaliar(_p(**com))
    assert a["passa"] == 3 and a["ressalva"] and "14% menor" in a["criterios"][0]["motivo"]
    assert linhas_da_tabela([("AAAA3.SA", a)])[0]["Crescimento"] == 0.5
    assert not avaliar(_p())["ressalva"] and linhas_da_tabela([("A", avaliar(_p()))])[0]["Crescimento"] == 1
    assert not avaliar(_p(avisosLucro=[{"variacaoSemGanho": 5}]))["ressalva"]
    ja_nao_passa = avaliar(_p(lpa=-1.0, **com))
    assert not ja_nao_passa["ressalva"] and "pontuais" not in ja_nao_passa["criterios"][0]["motivo"]


def test_saiu_de_prejuizo_para_lucro_conta_como_alta():
    """AXIA3 e USIM5 (24/12/2026): sem porcentagem sobre prejuízo, mas receita e lucro de 12 meses continuam exigidos."""
    lynch = {"pegRealizado": {"peg": None}, "lucroTrimestre": None, "receitaTrimestre": 0.3, "saiuDePrejuizo": True, "trimestreRotulo": "Lucro no trimestre"}
    ok, texto = crescimento(_p(lynch=lynch))
    assert ok is True and "no trimestre, saiu de prejuízo para lucro e receita" in texto and "receita +0,3%" in texto
    a = avaliar(_p(lynch={**lynch, "receitaTrimestre": -6.1}))
    assert a["passa"] == 0 and a["falta"] == "receita caiu 6,1%"
    assert crescimento(_p(lynch={**lynch, "receitaTrimestre": None}))[0] is None
    assert crescimento(_p(lpa=-1.0, lynch=lynch))[0] is False
    assert crescimento(_p(lynch={**lynch, "saiuDePrejuizo": False}))[0] is None
    assert "saiu de prejuízo" in crescimento(_p(lynch={**lynch, "pegRealizado": {"peg": 0.8}}))[1]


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
    linhas = linhas_da_tabela([("A", com), ("B", sem)])
    assert linhas[0]["Ação x índice"] == -28.5 and linhas[1]["Ação x índice"] is None
    (_, texto), (_, outro) = motivos([("A", com), ("B", sem)])
    assert "Comparação com o Nasdaq: só informa, não conta nas etapas\n    - A ação está 23,4% abaixo da média dela\n    - O Nasdaq está 5,1% acima da média dele\n" \
           "    - Resultado: a ação está 28,5 pontos abaixo do Nasdaq\n    - Essa média é uma conta do app: " in texto and "Fechamento de 24/12" in texto
    assert "só informa" not in outro


def test_tabela_uma_informacao_por_coluna():
    """Pedido do usuário (26/12/2026): "Falta cair" só preço ou índice, e para qual módulo. Lucro e PEG ficam no motivo."""
    def f(**k):
        linha = linhas_da_tabela([("A", avaliar(_p(**k)))])[0]
        return linha["Passa em"], linha["Falta cair"]
    acima, m = {"hoje": 1040.0, "media": 1000.0, "dist": 4.0, "abaixo": False}, _p()["minimas"]
    assert f() == (3, "Nada") and f(lpa=-1.0) == (0, "–")
    assert f(preco=84.0) == (1, "Preço 16,7% · Conservador") and f(preco=70.01) == (1, "Preço < 0,1% · Conservador")
    assert f(minimas={**m, "fecha": False, "indice": acima}) == (2, "Índice 3,8% · Quantitativo")
    assert f(minimas={**m, "fecha": False, "acao": acima}) == (2, "Preço 3,8% · Quantitativo")
    assert f(minimas={**m, "fecha": False, "acao": acima, "indice": acima}) == (2, "Preço e índice · Quantitativo")
    assert f(minimas=None) == (2, "Sem dado")


def test_nota_do_dividendo_so_na_etapa_3():
    m = _p()["minimas"]
    e = etapas(_p(minimas={**m, "comDividendos": {"dist": 3.5}}))
    assert e["simons"]["nota"] == "Com os dividendos, a ação está 3,5% acima da média." and e["simons"]["estado"] == "sim"
    assert e["lynch"]["nota"] is None and e["graham"]["nota"] is None and etapas(_p())["simons"]["nota"] is None
    assert etapas(_p(minimas={**m, "comDividendos": {"dist": 0.0}}))["simons"]["nota"] == "Com os dividendos, a ação está na média."
    assert "E.nota" in js_da_tela("detalhe")


def test_inadimplencia_do_banco_so_avisa():
    """26/12/2026, pedido do usuário: em alta não tira da etapa, só marca (BBDC4: 4,1% -> 4,6%)."""
    def banco(valores, alerta):
        pontos = [{"label": t, "valor": v} for t, v in zip(("4T25", "1T26", "2T26", "3T26"), valores)]
        return _p(alertaBancario={"inadimplencia": {"pontos": pontos or None, "comparavel": bool(pontos), "emAlerta": alerta}})
    sobe, estavel, sem = (avaliar(banco(*x)) for x in (((4.1, 4.2, 4.3, 4.6), True), ((1.9, 1.9, 1.9, 2.0), False), ((), False)))
    assert [a["passa"] for a in (sobe, estavel, sem)] == [avaliar(_p())["passa"]] * 3
    assert [a["ressalva"] for a in (sobe, estavel, sem)] == [True, False, False]
    assert linhas_da_tabela([("A", sobe)])[0]["Crescimento"] == 0.5 and linhas_da_tabela([("A", sem)])[0]["Crescimento"] == 1
    texto = [a["criterios"][0]["motivo"] for a in (sobe, estavel, sem)]
    assert "inadimplência em alta, 4,60% no 3T26, contra 4,10% no 4T25" in texto[0]
    assert "Inadimplência estável, 2,00% no 3T26" in texto[1] and "Sem inadimplência oficial" in texto[2]
    assert "nadimplência" not in avaliar(_p())["criterios"][0]["motivo"]                      # quem não é banco
    assert "nadimplência" not in avaliar(_p(semReceita=True))["criterios"][0]["motivo"]       # corretora também não
    eua = avaliar({**banco((), False), "sedeEua": True})["criterios"][0]["motivo"]            # JPM, WFC
    assert "Sem inadimplência comparável à dos bancos brasileiros" in eua


def test_motivo_lista_cada_fundamento_em_alerta():
    """27/12/2026: a BBAS3 tem 4 itens em alerta e o Estudo só dizia "Fundamentos em alerta"."""
    from tela.estudo import motivos
    pontos = [{"label": "4T25", "valor": 5.17}, {"label": "3T26", "valor": 6.08}]
    inad = {"chave": "inadimplencia", "linha": "Inadimplência em alta", "pontos": pontos, "comparavel": True, "emAlerta": True}
    outros = [{"chave": c, "linha": t} for c, t in (("lucro", "Lucro em queda"), ("roe", "ROE em queda (6,6%)"), ("dividendo", "Dividendo reduzido"))]
    a = avaliar(_p(lpa=-1.0, alertaBancario={"nivel": 3, "titulo": "Fundamentos em alerta", "inadimplencia": inad, "motivos": [inad, *outros]}))
    titulo, texto = motivos([("BBAS3.SA", a)])[0]
    assert titulo == "BBAS3 · 0 de 3 · Fundamentos em alerta" and "Fundamentos: 4 de 4 em alerta" in texto
    ordem = [texto.index(t) for t in ("Inadimplência em alta, 6,08% no 3T26, contra 5,17% no 4T25", "Lucro em queda", "ROE em queda (6,6%)", "Dividendo reduzido")]
    assert ordem == sorted(ordem)
    a = avaliar(_p(seloFundamentos={"nivel": 2, "titulo": "Fundamentos em alerta", "motivos": ["Lucro em queda", "Dividendo reduzido"]}))
    assert "    - Lucro em queda\n    - Dividendo reduzido" in motivos([("X", a)])[0][1]
    assert "Fundamentos" not in motivos([("X", avaliar(_p()))])[0][1]
    calmo = {**inad, "emAlerta": False, "linha": "Inadimplência estável"}
    texto = motivos([("ITUB4.SA", avaliar(_p(alertaBancario={"nivel": 1, "titulo": "Observar", "inadimplencia": calmo, "motivos": [calmo, outros[1]]})))])[0][1]
    assert "Fundamentos: 1 de 4 em alerta\n    - ROE em queda (6,6%)" in texto and texto.count("nadimplência estável") == 1
