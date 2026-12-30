"""Quadro visual do Estudo (27/12/2026, pedido do usuário): os quadros mostram os mesmos números e o mesmo resultado da regra."""
import itertools
import re
from pathlib import Path

from tela.estudo import avaliar
from tela.estudo_visual import html, informa, notas, pagina, quadros
from tela.montagem_js import js_da_tela
from tests.test_estudo import _p, b3, eua


def _montar(p):
    a = avaliar(p)
    return {**a, "quadros": quadros(p, a["criterios"]), "notas": notas(p, a["criterios"]), "informa": informa(p)}


def test_quadros_concordam_com_a_etapa():
    """Etapa que passa: nenhum quadro vermelho. Etapa que não passa: pelo menos um. Nunca uma cor contra a regra."""
    vistos = set()
    for peg, lucro, receita, virou, prejuizo, lpa in itertools.product((0.5, 1.2, None), (12.0, 0.0, -0.02, -9.0, None), (5.0, 1.0, -3.0, None),
                                                                      (True, False), (True, False), (2.0, -1.0)):
        lynch = {"pegRealizado": {"peg": peg}, "lucroTrimestre": lucro, "receitaTrimestre": receita, "saiuDePrejuizo": virou, "trimestrePrejuizo": prejuizo}
        a = _montar(_p(lpa=lpa, lynch=lynch))
        c, itens = a["criterios"][0], a["quadros"]["Crescimento"]
        vistos.add(c["passa"])
        assert not (c["passa"] is True and any(q["ok"] is False for q in itens)), (lynch, itens)
        assert not (c["passa"] is False and not any(q["ok"] is False for q in itens)), (lynch, itens)
    assert vistos == {True, False, None}


def test_guidance_e_banco_concordam_com_a_etapa():
    base = {"lucroTrimestre": 12.0, "receitaTrimestre": 6.0, "pegRealizado": {}}
    for guia, passa in ((8.0, True), (12.0, False)):
        a = _montar(_p(pl=10.0, lynch={**base, "cardFuturo": {"plFuturo": guia}}))
        assert a["criterios"][0]["passa"] is passa and a["quadros"]["Crescimento"][-1]["ok"] is passa
    for alerta, passa in ((0, True), (2, False)):
        a = _montar(_p(semReceita=True, alertaBancario={"fundamentosEmAlerta": alerta}, lynch={"lucroTrimestre": 9.0, "pegRealizado": {}}))
        assert a["criterios"][0]["passa"] is passa and a["quadros"]["Crescimento"][-1]["ok"] is passa


def test_quadro_mostra_quanto_falta_e_etapa_nao_avaliada_fica_sem_cor():
    m = {"data": "24/12", "fecha": False, "acao": {"hoje": 90.0, "media": 100.0, "dist": -10.0, "abaixo": True}, "indice": {"hoje": 105.0, "media": 100.0, "dist": 5.0, "abaixo": False}}
    texto = html(_montar(_p(minimas=m)))
    assert "falta cair 4,8%" in texto and "↓ 10,0%" in texto and "↑ 5,0%" in texto and "Ação 15,0 pontos abaixo do" in texto
    a = _montar(_p(lpa=-1.0))
    assert a["quadros"]["Conservador"] and all(q["ok"] is None for m in ("Conservador", "Quantitativo") for q in a["quadros"][m]) and "Prejuízo" in html(a) and html(a).count("Não avaliada") == 2


def test_fundamentos_viram_blocos_e_texto_neutro_e_seguro():
    pontos = [{"label": "4T25", "valor": 5.17}, {"label": "3T26", "valor": 6.08}]
    inad = {"chave": "inadimplencia", "pontos": pontos, "comparavel": True, "emAlerta": True}
    banco = {"nivel": 3, "titulo": "Fundamentos em alerta", "inadimplencia": inad, "motivos": [inad, {"chave": "roe", "linha": "ROE em queda (6,6%)"}]}
    texto = html(_montar(_p(alertaBancario=banco)))
    assert "2 de 4 em alerta" in texto and "<b>Inadimplência em alta</b><small>6,08% no 3T26, contra 5,17% no 4T25</small>" in texto
    assert "<b>ROE em queda</b><small>6,6%</small>" in texto
    assert not any(x in texto.lower() for x in ("compr", "vend", "oportunidade", "barat"))
    assert "<script" not in html(_montar(_p(indiceGrafico="<script>")))


def test_reprovada_diz_que_as_proximas_nao_sao_avaliadas():
    """27/12/2026, pedido do usuário. Sem dado nunca vira "Não atendida"; quem passa nas 3 não tem aviso."""
    um = html(_montar(_p(lpa=-1.0)))
    assert "Não atendida" in um and "Etapa 1 não atendida. Não segue para as próximas." in um
    assert "Etapa 2 não atendida. Não segue para a próxima." in html(_montar(_p(preco=90.0)))
    m = _p()["minimas"]
    tres = html(_montar(_p(minimas={**m, "fecha": False, "indice": {**m["indice"], "dist": 5.0, "abaixo": False}})))
    assert "Não atendida" in tres and "Não segue" not in tres
    sem = html(_montar(_p(lynch={})))
    assert "Não atendida" not in sem and "Sem dado para a etapa 1. Não segue" in sem and "Sem lucro e receita oficiais" in sem
    passa = html(_montar(_p()))
    assert "Não atendida" not in passa and "Não segue" not in passa


def test_ressalva_salto_e_peg_que_so_informa_aparecem_na_tela():
    """O que só estava no motivo por extenso veio para a etapa."""
    lynch = {"pegRealizado": {"peg": 0.24, "oscilou": "lucro caiu 23% em 2023"}, "lucroTrimestre": -11.8, "receitaTrimestre": -1.2}
    assert "<div class='ev-q neutro curto'><span>PEG</span><b>0,24</b><small>só informa</small>" in html(_montar(_p(lynch=lynch)))
    mu = _montar(_p(lynch={"lucroTrimestre": 795.4, "receitaTrimestre": 366.3}))
    assert pagina([("MU", mu)]).count("salto: lucro mais de 4x o de 1 ano antes</span></h3>") == 1
    assert "salto: lucro" not in pagina([("NVDA", _montar(_p()))])
    a = html(_montar(_p(avisosLucro=[{"variacaoSemGanho": -12.0}])))
    assert "Atendida com ressalva" in a and "Só passa com os ganhos pontuais: sem eles, a empresa informa lucro 12% menor em um ano." in a


def test_lucro_e_dividendo_em_alerta_trazem_o_numero():
    """27/12/2026, pedido do usuário (BBAS3): os mesmos 2 trimestres contra 2 que decidem o alerta; sem os valores, só o nome."""
    prova = {"lucro": {"somaAntes": 8.062e9, "somaDepois": 4.391e9}, "dividendo": {"somaAntes": 0.41, "somaDepois": 0.2}, "roe": {"atual": 0.0655}, "lucroPorAcao": False}
    selo = {"nivel": 3, "titulo": "Fundamentos deteriorados", "motivos": ["Lucro em queda", "ROE em queda (6,6%)", "Dividendo reduzido"], "prova": prova}
    texto = html(_montar(_p(seloFundamentos=selo)))
    assert "<b>Lucro em queda</b><small>R$ 4,39 bi em 2 trimestres, contra R$ 8,06 bi nos 2 anteriores</small>" in texto
    assert "<b>Dividendo reduzido</b><small>R$ 0,20 por ação em 2 trimestres, contra R$ 0,41 nos 2 anteriores</small>" in texto
    assert "<b>ROE em queda</b><small>6,6% em 12 meses</small>" in texto
    eua = {**selo, "motivos": ["Lucro em queda", "ROE: sem dado"], "prova": {"lucro": {"somaAntes": 3.1, "somaDepois": 2.4, "anoAnterior": True}, "lucroPorAcao": True}}
    texto = html(_montar(_p(seloFundamentos=eua)))
    assert "US$ 2,40 por ação em 2 trimestres, contra US$ 3,10 nos mesmos 2 de um ano antes" in texto and "ev-f neutro'><b>ROE: sem dado" in texto
    assert "<b>Lucro em queda</b></div>" in html(_montar(_p(seloFundamentos={**selo, "prova": None})))


def test_uma_acao_por_vez_e_botoes_so_com_mais_de_uma():
    """27/12/2026, pedido do usuário: a lista fica só no Comparativo; o Estudo é sempre o da ação aberta."""
    a = _montar(_p())
    uma, duas = pagina([("BBAS3.SA", a)]), pagina([("BBAS3.SA", a), ("BRK-B", a)])
    assert "<button" not in uma and "html:not([data-fintai-estudo=\"BBAS3\"]) .ev-ind.primeira" in uma
    assert duas.count("<section") == 2 and "data-estudo='BBAS3'>BBAS3</button>" in duas and "data-ticker='BRK-B'" in duas
    assert 'html[data-fintai-estudo="BRK-B"] .ev-ind[data-ticker="BRK-B"]' in duas
    raiz = Path(__file__).parent.parent
    assert "dataset.fintaiEstudo = d.ticker" in js_da_tela("detalhe") and ".ev-troca button[data-estudo]" in (raiz / "tela" / "abrir_aba.js").read_text(encoding="utf-8")


def test_toque_vale_mesmo_com_o_app_aberto_durante_a_atualizacao():
    """A página guarda o `window` da versão antiga: o ouvinte é trocado a cada carga, nunca só na primeira."""
    tela = Path(__file__).parent.parent / "tela"
    abrir, manter = ((tela / n).read_text(encoding="utf-8") for n in ("abrir_aba.js", "manter_aba.js"))
    assert "removeEventListener('click', estado.aoTocar, true)" in abrir and "removeEventListener(tipo, guarda.parar, true)" in manter
    assert "ouvindo" not in abrir + manter


def test_barras_dos_eua_estado_e_posicao_real():
    """28/12/2026, pedido do usuário: ticker e índice em duas barras, com entrada, fundo e 7 dias atrás."""
    dois, um, nenhum = (html(_montar(p)) for p in (eua(), eua(indice=850.0), eua(60.0, 850.0)))
    assert dois.count("Atendida") == 3 and dois.count("já tocou a entrada") == 2 and "Tocou por um lado" in um and "Falta tocar a entrada" in nenhum
    for t in (dois, um, nenhum):
        assert "Não atendida" not in t and "Não segue" not in t and "<em>só informa</em>" not in t and t.count("7 dias atrás") == 2
        assert "XYZ está <b>3,8 pontos</b> atrás do Nasdaq" in t
        assert not any(x in t.lower() for x in ("compr", "vend", "oportunidade", "barat"))
    # cada barra na sua escala; quem ainda não tocou fica antes do risco, quem tocou, depois
    for t, passou in ((dois, (True, True)), (um, (True, False)), (nenhum, (False, False))):
        riscos, bolas = re.findall(r"</u><s style='left:([\d.]+)%", t), re.findall(r"<i style='left:([\d.]+)%", t)
        assert len(riscos) == 2 and tuple(float(b) >= float(r) for b, r in zip(bolas, riscos)) == passou
        assert all(0 <= float(x) <= 100 for x in re.findall(r"<[siq] style='left:([\d.-]+)%", t))
    assert "<script" not in html(_montar({**eua(), "ticker": "<script>", "indiceGrafico": "<script>"}))


def test_nomes_de_entrada_e_fundo_ficam_em_cima_do_risco():
    """28/12/2026, pedido do usuário (prints da CIEN e da NFLX): cada barra tem a sua escala e o número fica centrado no risco dele."""
    p = eua()
    t = html(_montar(p))
    assert "translateX(calc(" not in t and t.count(">Entrada<b>") == t.count(">Fundo 12 meses<b>") == 2
    riscos = lambda texto: [[float(v) for v in re.findall(r"<s style='left:([\d.]+)%", b)] for b in texto.split("class='ev-tr'")[1:3]]      # noqa: E731
    indice = riscos(t)[1]
    p["minimas"]["entrada"]["acao"]["antes"] = 200.0                               # a ação vai longe: a barra do índice não se espreme
    assert riscos(html(_montar(p)))[1] == indice and abs(indice[0] - indice[1]) > 15
    p["minimas"]["entrada"]["acao"]["fundo"] = 70.5                                # fundo acima da entrada: aparece antes
    t = html(_montar(p))
    assert t.index(">Fundo 12 meses<b>70,50") < t.index(">Entrada<b>70,00") and t.count("<u style='left:min(") == 4


def test_quadro_do_brasil():
    """28/12/2026, pedido do usuário: Dividendos aprova ou reprova; Conservador e juros do Brasil só informam; nada dos juros dos EUA."""
    juros = {"selic": 13.75, "inflacao": 4.82, "mes": "nov/26"}
    t = html({**_montar(b3()), "juros": juros})
    ordem = [t.index(x) for x in ("1. Crescimento", "2. Quantitativo", "3. Dividendos", "<b>Conservador</b>", "Juros do Brasil")]
    assert ordem == sorted(ordem) and t.count("Atendida") == 3 and t.count("Só informa") == 2 and "juros dos EUA" not in t
    assert all(x in t for x in ("5,0% em 12 meses", "passou dos 4%", "4,00 por ação, antes do imposto", "13,75%", "4,82%", "Inflação até nov/26"))
    pouco = html(_montar(b3(dividendo=1.6)))
    assert "Não atendida" in pouco and "precisa de 4%" in pouco and "Não segue" not in pouco
    assert "não pagou em 12 meses" in html(_montar(b3(dividendo=0.0))) and "Sem dado" in html(_montar(b3(dividendo=None)))
    espera = html(_montar(b3(60.0)))
    assert "Ainda não segue para a próxima etapa" in espera and "Não atendida" not in espera and espera.count("Não avaliada") == 1 and "passou dos 4%" in espera
    reprovada = html({**_montar(b3(lpa=-1.0)), "juros": juros})        # mesmo desenho para quem parou no Crescimento
    assert "<b>Conservador</b>" in reprovada and "Juros do Brasil" in reprovada and "Juros do Brasil" not in html(_montar(b3()))
    for texto in (t, pouco, espera):
        assert not any(x in texto.lower() for x in ("compr", "vend", "oportunidade", "barat"))


def test_topo_do_estudo_mostra_a_cotacao_e_se_renova():
    from pathlib import Path

    from tela.estudo_visual import CSS, cotacao, cotacao_viva
    p = {**_p(), "moeda": "US$", "preco": 87.53, "varDia": -0.41, "after": {"tipo": "pos", "preco": 88.1, "variacao": 0.65}}
    topo = cotacao(p)
    assert "<strong class='cai'>US$ 87,53</strong>" in topo and "▼ -0,41%" in topo and "After 88,10" in topo and "▲ +0,65%" in topo
    assert "Pré 88,10" in cotacao({**p, "after": {**p["after"], "tipo": "pre"}})
    so_preco = cotacao({**p, "varDia": None, "after": None})
    assert "87,53" in so_preco and "%" not in so_preco and "After" not in so_preco and cotacao({**p, "preco": None}) == ""
    assert topo in pagina([("MU", {**_montar(p), "cotacao": topo})])
    viva = cotacao_viva({**p, "conservadorFaixa": {"ancora1a": 143.0, "oportunidadeAte": 100.1}})
    assert viva["topo"] == topo and "data-vivo" in viva["preco"] and "87,53" in viva["preco"]
    assert cotacao_viva({**p, "conservadorFaixa": None})["preco"] == ""
    js = (Path(__file__).resolve().parent.parent / "tela" / "cotacao.js").read_text(encoding="utf-8")
    assert ".ev-topo > div" in js and "[data-vivo]" in js and "position:sticky" in CSS


def test_bolinhas_no_preco_de_agora_e_etapa_pelo_fechamento():
    from tela.estudo_visual import cotacao_viva

    def lados(acao, indice, data):
        lado = lambda hoje: {"hoje": hoje, "media": 100.0, "dist": hoje - 100, "abaixo": hoje < 100}      # noqa: E731
        return {"data": data, "fecha": True, "acao": lado(acao), "indice": lado(indice), "entrada": {k: {"entrada": 80.0, "fundo": 70.0, "antes": 95.0} for k in ("acao", "indice")}}
    def montar(ontem, agora, preco):
        p = {**_p(minimas=lados(*ontem, "24/12")), "preco": preco, "ticker": "SNDK", "conservadorFaixa": {"ancora1a": 200.0, "oportunidadeAte": 140.0}}
        p |= {"minimasAgora": agora and lados(*agora, "28/12")}
        return p, html(_montar(p))
    p, aberto = montar((90.0, 90.0), (85.86, 88.0), 85.88)
    assert "85,88</strong>" in aberto and "85,86" not in aberto and "Falta tocar a entrada" in aberto and "A etapa vale pelo fechamento de 24/12." in aberto
    viva = cotacao_viva(p)
    assert viva["titulo"] == "2 de 3 etapas" and len(viva["etapas"]) == 3 and "data-etapa='3'" in viva["etapas"][2] and "85,88</strong>" in viva["etapas"][2]
    # tocou agora, mas o fechamento ainda não: a etapa espera
    p, texto = montar((90.0, 90.0), (79.0, 79.0), 79.0)
    assert "Falta fechar na entrada" in texto and texto.count("já tocou a entrada") == 2 and avaliar(p)["passa"] == 2
    # fechou na entrada e agora voltou: continua valendo o fechamento
    p, texto = montar((79.0, 79.0), (85.0, 85.0), 85.0)
    assert texto.count("Atendida") == 3 and "falta cair" in texto and avaliar(p)["passa"] == 3
    assert "Preço de agora" not in montar((90.0, 90.0), None, 90.0)[1]


def test_indice_na_faixa_do_topo_em_todas_as_abas():
    import pandas as pd

    from tela.estudo_visual import cotacao
    from tela.series import cotacao_do_indice
    dias = pd.DataFrame({"Close": [100.0, 200.0, 190.0]}, pd.to_datetime(["2026-12-23", "2026-12-24", "2026-12-28"]).tz_localize("America/New_York"))
    hoje = pd.DataFrame({"Close": [195.0, 198.0]}, pd.to_datetime(["2026-12-28 10:00", "2026-12-28 11:00"]).tz_localize("America/New_York"))
    aberto, fechado = (lambda d: d.day < 28), (lambda d: True)
    assert cotacao_do_indice("Nasdaq", dias, hoje, aberto) == {"nome": "Nasdaq", "valor": 198.0, "varDia": -1.0}        # aberto: o preço de agora
    assert cotacao_do_indice("Nasdaq", dias, hoje, fechado)["valor"] == 190.0                                           # fechado: o oficial
    assert cotacao_do_indice("Nasdaq", dias.iloc[:2], hoje, fechado)["varDia"] == -1.0                                  # diário ainda sem o dia
    assert cotacao_do_indice("Nasdaq", dias, None, aberto)["varDia"] == -5.0 and cotacao_do_indice("Nasdaq", None, hoje, aberto) is None
    p = {"preco": 85.71, "moeda": "US$", "varDia": -1.96, "indiceCotacao": {"nome": "S&P 500", "valor": 6842.4, "varDia": -0.93}}
    assert "<span>S&amp;P 500 6.842 <span class='cai'>▼ -0,93%</span></span>" in cotacao(p) and "<small>" not in cotacao({**p, "indiceCotacao": None})
    js = js_da_tela("detalhe")
    assert "I = d.indiceCotacao" in js and "lado(I.nome" in js
    assert '"indiceCotacao"' in Path("app.py").read_text(encoding="utf-8").split("CAMPOS_COTACAO = ")[1].split(")")[0]


def test_etapa_nao_avaliada_mostra_os_numeros_sem_julgar():
    """28/12/2026, pedido do usuário (print da CIEN): as barras aparecem em todas; quem parou antes continua "Não avaliada"."""
    lynch = {"lucroTrimestre": -9.0, "receitaTrimestre": 8.0}
    for p in ({**eua(), "lynch": lynch}, {**b3(), "lynch": lynch}):
        a = _montar(p)
        t = html(a)
        assert a["passa"] == 0 and t.count("Não avaliada") == 2 and t.count("Não atendida") >= 1 and "Atendida" not in t
        assert t.count("7 dias atrás") == 2 and "Falta tocar" not in t and "Tocou por" not in t and "Falta fechar" not in t
        assert all(q["ok"] is None for m in ("Conservador",) for q in a["quadros"].get(m, []))
        assert "Distância até a média dos preços baixos" not in t             # a barra já traz a comparação com o índice


def test_preco_de_agora_fica_ao_lado_do_nome_e_nao_entre_a_barra_e_os_riscos():
    """28/12/2026, pedido do usuário (print da CIEN): Entrada e Fundo ficam logo acima da barra."""
    t = html(_montar(eua()))
    assert "XYZ <strong>69,00</strong>" in t and "Nasdaq <strong>900</strong>" in t and "ev-hj" not in t
    assert len(re.findall(r"</u></div><div class='ev-tr'>", t)) == 2


def test_etapas_compactas_para_caberem_em_uma_tela():
    """28/12/2026, pedido do usuário (print das 3 etapas): três quadros lado a lado, sem perguntas e com os avisos em uma linha."""
    t = html(_montar(_p(lynch={"lucroTrimestre": 20.0, "receitaTrimestre": 8.0, "pegRealizado": {"peg": 0.24}})))
    assert "<div class='ev-qs tres'>" in t and "Lucro em 1 ano" in t and "mínimo 10%" in t and "está crescendo?" not in t


def test_ponto_de_7_dias_atras_fica_por_cima_da_bolinha_de_hoje():
    """28/12/2026, relato do usuário (RENT3: 28,22 hoje e 28,29 há 7 dias): o ponto antigo sumia atrás da bolinha."""
    import re
    from pathlib import Path
    css = (Path(__file__).parents[1] / "tela" / "estudo_visual.py").read_text(encoding="utf-8")
    nivel = lambda alvo: int((re.search(r"z-index:(\d+)", re.search(rf"\.ev-tr {alvo} \{{([^}}]*)\}}", css).group(1)) or [0, 0])[1])      # noqa: E731
    assert nivel("q") > nivel("i")


def test_conservador_do_brasil_ao_vivo_so_informa():
    """28/12/2026: a atualização ao vivo pintava o preço de verde, como se a etapa valesse no Brasil."""
    from pathlib import Path

    from tela.estudo_visual import cotacao_viva
    viva = cotacao_viva(b3())["informa"]
    assert "data-vivo" in viva and "ev-q sim" not in viva and "ev-q nao" not in viva and "Só informa" in viva
    assert cotacao_viva(eua())["informa"] == ""
    assert "soInforma.outerHTML = e.informa" in (Path(__file__).resolve().parent.parent / "tela" / "cotacao.js").read_text(encoding="utf-8")


def test_estudo_diz_o_que_aconteceu_e_nunca_da_nota():
    """29/12/2026, pedido do usuário: "Aprovada/Reprovada" soa como nota; o Estudo usa as mesmas palavras da tela da ação."""
    from pathlib import Path
    fonte = Path("tela/estudo_visual.py").read_text(encoding="utf-8")
    assert '"Aprovada' not in fonte and '"Reprovada' not in fonte and '"Atendida com ressalva"' in fonte
