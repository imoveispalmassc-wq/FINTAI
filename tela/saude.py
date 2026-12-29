"""Quadro "Fundamentos" antes do gráfico, para empresa que não é banco brasileiro (pedido do usuário, 24/12/2026: reforçar nas
outras empresas o que o banco já tem, a inadimplência e mais 3 itens).

Antes só aparecia algo quando havia queda: sem alerta ou sem dado, a tela ficava igual. Aqui os itens aparecem sempre, cada um com
o seu estado: "ok", "queda", "info", "neutro" ou "sem" (sem dado). Usa só o que a tela já tem (SEC, CVM e o dividendo pago e os balanços do Yahoo); não
busca nem calcula número novo. Banco da B3 continua no alerta próprio (TRAVA_ALERTA.md)."""
from __future__ import annotations

import datetime as dt

from utils.formato import pct

CAIXA_E_APLICACOES = "Cash Cash Equivalents And Short Term Investments"
NIVEIS = {0: None, 1: 1, 2: 2}        # 3 ou mais = 3 (mesmas cores da escada do banco)


def _pct(v: float) -> str:
    return pct(v, 1)


def _um_ano(v: float) -> str:
    return "igual a um ano antes" if abs(v) < 0.05 else f"{_pct(v)} em um ano"      # nunca "-0,0%" (BBSE3)


def _item(nome: str, estado: str, texto: str) -> dict:
    return {"nome": nome, "estado": estado, "texto": texto}


def _lucro(p: dict) -> dict:
    lynch, nome = p.get("lynch") or {}, "Lucro no trimestre"
    dois = next((m for m in (p.get("alertaBancario") or {}).get("motivos") or [] if m.get("chave") == "lucro"), None)
    tri = lynch.get("trimestres5") or []
    if lynch.get("trimestrePrejuizo") or (tri and tri[-1]["lpa"] < 0):
        return _item(nome, "queda", "prejuízo")
    v = lynch.get("lucroTrimestre")
    if v is not None and v <= -0.05:
        return _item(nome, "queda", _um_ano(v))
    if dois:      # o último trimestre pode ter subido, mas a soma dos dois últimos caiu: vale o aviso que já existia
        return _item("Lucro, 2 trimestres", "queda", "menor que um ano antes" if dois.get("anoAnterior") else "menor que os 2 anteriores")
    if v is not None:
        return _item(nome, "ok", _um_ano(v))
    if (tri and tri[0].get("anoAntes")) or lynch.get("trimestrePrejuizo") is False and "prejuízo" in (lynch.get("trimestreMotivo") or ""):
        return _item(nome, "ok", "lucro; um ano antes, prejuízo")
    return _item(nome, "sem", "sem dado oficial")


def _receita(p: dict) -> dict:
    v = (p.get("lynch") or {}).get("receitaTrimestre")
    return _item("Receita no trimestre", "sem", "sem dado oficial") if v is None else \
        _item("Receita no trimestre", "queda" if v <= -0.05 else "ok", _um_ano(v))


def _doze_meses(p: dict) -> dict:
    v = p.get("lpa")
    return _item("Lucro em 12 meses", "sem", "sem dado") if v is None else \
        _item("Lucro em 12 meses", "queda" if v <= 0 else "ok", "prejuízo" if v <= 0 else "positivo")


def _dividendo(p: dict) -> dict:
    agora, antes, nome = p.get("dividendo"), p.get("dividendo12Atras"), "Dividendo em 12 meses"
    if agora is None or antes is None:
        return _item(nome, "sem", "sem dado")
    if not agora and not antes:
        return _item(nome, "neutro", "não paga")
    if not antes:
        return _item(nome, "ok", "voltou ou começou a pagar")
    v = (agora / antes - 1) * 100
    # queda fica só como informação, sem contar: em dezembro/2025 muitas empresas anteciparam dividendo extraordinário (WEGE3: -83,7%)
    return _item(nome, "neutro" if v < -5 else "ok", _um_ano(v))


def divida_dos_balancos(balanco, resultado, hoje: dt.date | None = None, aplicacoes: bool = False) -> dict | None:
    """Dívida líquida ÷ EBITDA pelos balanços do Yahoo, na mesma conta da CVM (`utils.balanco_cvm`): dívida menos caixa e
    equivalentes, sobre lucro operacional + depreciação dos 4 trimestres seguidos que terminam na data do balanço. Os dois lados
    vêm na mesma moeda, então vale para empresa que publica em outra. Faltou uma parte (banco e seguradora não têm): None.
    `aplicacoes` (fora da B3, 26/12/2026): o caixa inclui as aplicações de curto prazo; sem elas, a NVDA aparecia com dívida líquida."""
    if balanco is None or resultado is None or balanco.empty or resultado.empty:
        return None
    if not {"Total Debt", "Cash And Cash Equivalents"} <= set(balanco.index) or not {"Operating Income", "Reconciled Depreciation"} <= set(resultado.index):
        return None
    saldo = balanco.loc[["Total Debt", "Cash And Cash Equivalents"]].dropna(axis=1)
    tri = resultado.loc[["Operating Income", "Reconciled Depreciation"]].dropna(axis=1).sort_index(axis=1, ascending=False)
    hoje = hoje or dt.date.today()
    for i, fim in enumerate(tri.columns):
        quatro = list(tri.columns[i:i + 4])
        if fim not in saldo.columns or len(quatro) < 4 or (hoje - fim.date()).days > 220:
            continue
        if not 255 <= (fim - quatro[-1]).days <= 290:       # falta um trimestre no meio
            continue
        ebitda = float(tri[quatro].to_numpy().sum())
        com_aplicacoes = balanco.at[CAIXA_E_APLICACOES, fim] if aplicacoes and CAIXA_E_APLICACOES in balanco.index else None
        caixa = saldo.at["Cash And Cash Equivalents", fim] if com_aplicacoes is None or com_aplicacoes != com_aplicacoes else com_aplicacoes
        liquida = float(saldo.at["Total Debt", fim] - caixa)
        return {"liquida": liquida, "ebitda": ebitda, "vezes": liquida / ebitda if ebitda > 0 else None,
                "ate": f"{fim:%d/%m/%Y}", "fonte": "Yahoo Finance"}
    return None


def divida_mais_nova(dos_balancos: dict | None, info: dict) -> dict | None:
    """Fora da B3: o resumo do Yahoo (`info`: dívida, caixa com aplicações e EBITDA de 12 meses) costuma sair semanas antes do balanço
    completo dele. Vale só quando é de um trimestre mais novo e está inteiro; quem não tem balanço completo continua sem dado."""
    partes = [info.get(k) for k in ("totalDebt", "totalCash", "ebitda", "mostRecentQuarter")]
    if not dos_balancos or any(x is None for x in partes):
        return dos_balancos
    divida, caixa, ebitda, fim = partes
    fim = dt.datetime.fromtimestamp(fim, dt.timezone.utc).date()
    if (fim - dt.datetime.strptime(dos_balancos["ate"], "%d/%m/%Y").date()).days <= 45:      # o mesmo trimestre, com outra data de corte
        return dos_balancos
    return {"liquida": float(divida - caixa), "ebitda": float(ebitda), "vezes": (divida - caixa) / ebitda if ebitda > 0 else None,
            "ate": f"{fim:%d/%m/%Y}", "fonte": "Yahoo Finance"}


def _divida(p: dict, do_yahoo: dict | None) -> dict:
    """Primeiro item de quem não é banco, no lugar da inadimplência (pedido do usuário, 24/12/2026). Só informação: não conta na
    cor, porque energia e saneamento trabalham com dívida alta por natureza."""
    nome, cvm = "Dívida", p.get("balanco12m") or {}
    if cvm.get("dividaEbitda") is not None:
        r = {"liquida": cvm["dividaLiquida"], "ebitda": cvm["ebitda"], "vezes": cvm["dividaEbitda"], "ate": cvm["ate"], "fonte": "CVM"}
    elif do_yahoo:
        r = do_yahoo
    else:
        return _item(nome, "sem", "sem dado")
    texto = "caixa maior que a dívida" if r["liquida"] <= 0 else "operação no prejuízo" if r["ebitda"] <= 0 else f"{r['vezes']:.1f} vezes o resultado do ano".replace(".", ",")
    return {**_item(nome, "info", texto), "fonte": f"Dívida menos caixa, dividida pelo resultado da operação em 12 meses (EBITDA). Fonte: {r['fonte']}, {r['ate']}"}


def _balanco(risco: dict | None) -> list[dict]:
    """Dívida, caixa, margem e liquidez (CVM). Fora da B3 não existe registro: a linha não aparece."""
    if risco is None:
        return []
    n = len(risco.get("motivos") or [])
    if risco.get("nivel") == "cinza":
        return [_item("Balanço contra o histórico", "sem", "sem dado validado")]
    return [_item("Balanço contra o histórico", "queda" if n else "ok", f"{n} de 4 fora do padrão" if n else "no padrão da empresa")]


def prejuizo(p: dict) -> dict | None:
    """Faixa vermelha do topo, em todas as abas e para qualquer empresa (pedido do usuário, 24/12/2026). None = sem prejuízo
    conhecido; falta de dado nunca vira prejuízo nem lucro (o quadro mostra "sem dado")."""
    lynch, lpa = p.get("lynch") or {}, p.get("lpa")
    tri = lynch.get("trimestres5") or []
    no_tri = bool(lynch.get("trimestrePrejuizo") or (tri and tri[-1]["lpa"] < 0))
    doze = lpa is not None and lpa <= 0
    if not doze and not no_tri:
        return None
    anos = [str(a["ano"]) for a in p.get("lpaAnos") or [] if a.get("lpa") is not None and a["lpa"] < 0]
    partes = []
    if doze:
        partes.append(f"Lucro por ação de {p.get('moeda') or ''} {lpa:.2f}".replace(".", ",") + " nos últimos 12 meses.")
        if no_tri:
            partes.append("O último trimestre também foi de prejuízo.")
        elif lynch.get("lucroTrimestre") is not None or tri or lynch.get("trimestrePrejuizo") is False:
            partes.append("O último trimestre foi de lucro.")
    elif lpa is not None:
        limpo = p.get("plLimpo") or {}            # AZUL3 (29/12/2026): o ano só fica positivo pelo item pontual já conferido
        partes.append(f"Nos últimos 12 meses, só há lucro por causa de {limpo['oQue']}." if limpo.get("lpa") is not None and limpo["lpa"] <= 0
                      else "Nos últimos 12 meses, o resultado ainda é positivo.")
    if anos:
        partes.append(("Anos" if len(anos) > 1 else "Ano") + " com prejuízo: " + ", ".join(anos) + ".")
    return {"titulo": "Empresa com prejuízo em 12 meses" if doze else "Prejuízo no último trimestre", "texto": " ".join(partes), "doze": doze}


SIMBOLO = {"BRL": "R$", "USD": "US$", "EUR": "€", "TWD": "NT$"}


def _dinheiro(v: float, simbolo: str) -> str:
    return f"{simbolo} " + (f"{v / 1e9:.2f} bi" if abs(v) >= 1e9 else f"{v / 1e6:.0f} mi").replace(".", ",")


def itens_pontuais(p: dict, b3: bool) -> list[dict]:
    """Ganho que não se repete dentro do lucro (29/12/2026, pedido do usuário: no quadro do topo, com valor e %). UMA linha só: com dois ou
    mais, o total; cada um fica em "Entenda". Valor e parte são os do P/L real (`tela.dados.pl_limpo`), já sem o imposto; onde ele não existe
    (EUA), só o valor do balanço. Avisa, não conta como queda."""
    limpo = p.get("plLimpo") or {}
    if limpo.get("itens"):
        nomes, parte = [i["oQue"] for i in limpo["itens"]], limpo["parte"]
        texto = _dinheiro(limpo["tirado"], "R$") + (" · maior que todo o lucro" if parte > 100 else f" · {parte}% do lucro")
    else:
        avisos = [a for a in p.get("avisosLucro") or [] if a.get("oQue") and a.get("valor") and not a.get("tirarDoAno")]
        if not avisos:
            return []
        nomes = list(dict.fromkeys(a["oQue"] for a in avisos))
        texto = _dinheiro(sum(a["valor"] for a in avisos), SIMBOLO[avisos[0].get("moeda") or ("BRL" if b3 else "USD")])
    nome = nomes[0][:1].upper() + nomes[0][1:] if len(nomes) == 1 else "Ganhos que não se repetem"
    return [_item(nome, "atencao", texto)]


def imposto_do_banco(x: dict | None) -> dict | None:
    """Linha "Imposto a favor do banco" do quadro do topo (29/12/2026, pedido do usuário, BBAS3), de `utils.trimestre_cvm.imposto_a_favor`.
    Não diz que o ganho não se repete: no BBAS3 ele vem em todos os trimestres. Só informa: fora da contagem de alertas e de toda conta."""
    if not x:
        return None
    bi = lambda v: _dinheiro(v, "R$")          # noqa: E731
    return {"nome": "Imposto a favor do banco", "texto": f"{bi(x['valor'])} · {x['parte']}% do lucro",
            "explica": f"Em 12 meses, o banco teve {bi(x['antes'])} de resultado antes do imposto e {bi(x['lucro'])} de lucro. A diferença é imposto a favor "
                       "(crédito tributário), não resultado do negócio.",
            "nota": "Lucro do balanço internacional (IFRS), com a parte dos sócios minoritários: por isso difere do lucro usado no P/L.",
            "fonte": f"CVM, balanço de {x['fim']}", "url": x["url"], "origem": x.get("origem")}


def montar(p: dict, b3: bool, divida: dict | None = None) -> dict | None:
    banco = p.get("banco") is not None or bool((p.get("alertaBancario") or {}).get("cards"))
    if banco and b3:
        return None
    itens = [_item("Inadimplência > 90 dias", "sem", "sem dado oficial")] if banco else [] if p.get("semReceita") else [_divida(p, divida)]
    itens += [_lucro(p)] + ([] if banco or p.get("semReceita") else [_receita(p)]) + [_doze_meses(p), _dividendo(p)] + _balanco(p.get("alertaRisco"))
    ruins, sem = [i for i in itens if i["estado"] == "queda"], sum(i["estado"] == "sem" for i in itens)
    if len(ruins) == 1:
        titulo = "Observar: " + ruins[0]["nome"][:1].lower() + ruins[0]["nome"][1:]
    elif ruins:
        titulo = "Fundamentos em alerta"
    else:
        titulo = "Fundamentos: sem dado" if sem == len(itens) else "Fundamentos: nenhum em queda"
    if (pontuais := itens_pontuais(p, b3)) and not ruins:
        titulo = "Atenção: parte do lucro não se repete"
    partes = ([f"{len(ruins)} de {len(itens)} em alerta"] if ruins else []) + ([f"{sem} sem dado"] if sem else [])
    depois = next(k for k, i in enumerate(itens) if i["nome"] == "Lucro em 12 meses") + 1      # não entra na contagem de quedas
    return {"nivel": NIVEIS.get(len(ruins), 3), "titulo": titulo, "subtexto": " · ".join(partes), "fontes": [i["fonte"] for i in itens if i.get("fonte")], "itens": itens[:depois] + pontuais + itens[depois:]}
