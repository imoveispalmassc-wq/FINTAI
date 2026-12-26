"""Selo de Fundamentos (Lucro/ROE/Dividendo), inadimplência e alerta bancário da tela.

Extraído de tela/dados.py sem mudar comportamento. tela.dados reexporta todos os nomes
(fachada de compatibilidade).
"""
from __future__ import annotations

import datetime as dt

from utils.banco import eh_banco
from utils.biblioteca import buscar_na_biblioteca
from utils.signals import TOLERANCIA, avaliar_fundamentos


def _tendencia_detalhe(pontos: list[dict], tolerancia: float = 0.0) -> dict | None:
    """pontos: [{"label": str, "valor": float}, ...], do trimestre mais antigo pro mais novo, já
    alinhados/filtrados por quem chama. Últimos 2 somados vs. os 2 anteriores - o máximo que dá pra
    comparar com só 4 trimestres guardados (sem 5-8, não dá pra fazer "mesmo trimestre do ano
    anterior"). Menos rigoroso que isso, mas real: só soma números que já estão salvos, nunca
    inventa nem busca de novo. Precisa de pelo menos 4; usa só os 4 últimos. Com menos de 4,
    devolve None (sem dado) - também serve de base pra prova visual do selo (Item 11, 28/11/2026:
    os mesmos 4 pontos + as 2 somas aparecem na tela, não só o veredito "caindo"/"não caindo").

    `tolerancia` (05/12/2026, bug achado com BPAC11): sem ela, qualquer diferença de ponto flutuante
    entre as 2 somas já marca "caindo", mesmo quando os 2 valores exibidos (1 casa, ex. ROE "12,4%"
    -> "12,4%") são iguais pra quem olha a tela - não é queda real. Quem chama passa a tolerância na
    MESMA unidade de `pontos[i]["valor"]` (ex. ROE em fração: 0,3pp de queda média entre os 2 pares
    = 0,003 por trimestre = 0,006 na soma de 2). Default 0 preserva o comportamento exato de antes
    pra quem não passar (Lucro/Dividendo/Inadimplência - nenhum pedido de tolerância pra esses)."""
    if len(pontos) < 4:
        return None
    p = pontos[-4:]
    soma_antes, soma_depois = p[0]["valor"] + p[1]["valor"], p[2]["valor"] + p[3]["valor"]
    return {"pontos": p, "somaAntes": soma_antes, "somaDepois": soma_depois,
            "caindo": soma_depois < soma_antes - tolerancia}


def _data(texto: str | None) -> dt.date | None:
    try:
        return dt.datetime.strptime(texto or "", "%d/%m/%Y").date()
    except ValueError:
        return None


def _lucro_ano_a_ano(lpa_sec: dict) -> dict | None:
    """Lucro dos 2 últimos trimestres contra os MESMOS 2 do ano anterior (23/12/2026, decisão do usuário). Contra os 2
    trimestres imediatamente anteriores, empresa sazonal dava alarme falso (AAPL: o Natal sempre é maior).
    `pontos` = [2 do ano anterior, 2 atuais]. Sem os trimestres do ano anterior, ou fora de ~1 ano: None (sem veredito)."""
    atuais, antes = lpa_sec.get("trimestres") or [], lpa_sec.get("trimestres_anteriores") or []
    if len(atuais) < 4 or len(antes) != 4:
        return None
    pares = list(zip(antes[-2:], atuais[-2:]))
    for a, b in pares:
        fim_a, fim_b = _data(a.get("fim")), _data(b.get("fim"))
        if a.get("lpa") is None or b.get("lpa") is None or not fim_a or not fim_b or not 350 <= (fim_b - fim_a).days <= 380:
            return None
    detalhe = _tendencia_detalhe([{"label": t["fim"], "valor": t["lpa"]} for t in [p[0] for p in pares] + [p[1] for p in pares]])
    return {**detalhe, "anoAnterior": True}


def _roe_trimestral(lpa_sec: dict | None, dados_fixos: dict | None) -> tuple[dict | None, float | None]:
    """ROE trimestral (lucro do trimestre ÷ patrimônio líquido DO MESMO trimestre - Item 11,
    28/11/2026) - pareia pelo campo "tri" (ex. "4T25") dos trimestres de lucro
    (`utils/contabil_br.json`) com `dados_fixos.patrimonio_trimestres` (mesmo campo "trimestre").
    Devolve o detalhe de `_tendencia_detalhe` (ou None, sem os 4 pares lucro+patrimônio - nunca
    estima) e o ROE "atual" (TTM): lucro_12m/patrimonio_liquido (MESMA fórmula de
    `utils.dados_fixos.calcular_indicadores`, pra bater com o que "Indicadores" já mostra) - só
    pra texto, não entra na comparação de tendência. Hoje só a B3 tem patrimonio_trimestres (ver
    `utils.dados_fixos.buscar_fixos_br`) - EUA ainda não (SEC, outra issue)."""
    pats = {p["trimestre"]: p["valor"] for p in (dados_fixos or {}).get("patrimonio_trimestres") or [] if p.get("valor")}
    roe_atual = None
    lucro_12m, patrimonio_liquido = (dados_fixos or {}).get("lucro_12m"), (dados_fixos or {}).get("patrimonio_liquido")
    if lucro_12m is not None and patrimonio_liquido:
        roe_atual = lucro_12m / patrimonio_liquido
    pontos = [{"label": t["tri"], "valor": t["lucro"] / pats[t["tri"]]} for t in (lpa_sec or {}).get("trimestres") or []
             if t.get("tri") in pats and t.get("lucro") is not None]
    # tolerância de 0,3pp na MÉDIA dos 2 pares (ver `_tendencia_detalhe`) = 0,006 na soma de 2
    # trimestres em fração - bug achado com BPAC11 (05/12/2026): 12,4% -> 12,4% disparava "ROE em
    # queda" por uma diferença de ponto flutuante bem menor que 0,1pp (a própria casa decimal
    # exibida na tela). Só Lucro/Dividendo/Inadimplência continuam com tolerância 0 (não pedido).
    return _tendencia_detalhe(pontos, tolerancia=0.006), roe_atual


def _roe_texto(roe_caindo: bool | None, roe_atual: float | None) -> str | None:
    """Texto real pra substituir "ROE em queda"/"ROE: sem dado" genéricos no selo, com o valor -
    pedido do usuário (28/11/2026): nunca só "sem dado" quando já se sabe o ROE atual (Indicadores
    já mostra esse número), mesmo sem o histórico pra dizer se está caindo ou não."""
    if roe_atual is None:
        return None
    pct = f"{roe_atual * 100:.1f}".replace(".", ",") + "%"
    if roe_caindo is None:
        return f"ROE atual {pct} - sem histórico"
    return f"ROE em queda ({pct})" if roe_caindo else f"ROE estável ({pct})"


def _eh_banco_ou_tem_inadimplencia(ticker_curto: str | None, info: dict | None, *,
                                   dados: dict | None = None) -> bool:
    """Bug achado em produção (04/12/2026, Streamlit Cloud): `eh_banco(info)` depende do Yahoo
    devolver `sector`/`industry` preenchidos - no Streamlit Cloud, `tk.info` às vezes vem vazio
    (rate-limit/timeout do Yahoo, `app.py:baixar()` já engole a exceção e devolve `{}`), fazendo o
    motivo/card de Inadimplência sumir mesmo pra um banco de verdade, de forma consistente (não é
    só cache de 60s - confirmado com 3 recargas reais do usuário).

    Fix: SÓ pros 2 usos de Inadimplência (`_inadimplencia_banco_texto`/`_inadimplencia_banco_prova`),
    considera banco também quando `utils/biblioteca.json` já tem um registro `banco_inadimplencia_90d`
    completo (fonte+link+página) pra esse ticker - só banco de verdade tem esse campo salvo (quem
    grava já filtra por `eh_banco`), então o próprio registro é prova de que é banco, sem precisar
    do Yahoo. Não muda `eh_banco` em nenhum outro lugar do projeto (Bloco Banco, Banco-Biblioteca,
    etc. continuam exatamente como estão)."""
    if eh_banco(info):
        return True
    if not ticker_curto:
        return False
    reg = buscar_na_biblioteca(ticker_curto.upper(), "banco_inadimplencia_90d", dados=dados)
    return bool(reg) and all(str(reg.get(c) or "").strip() for c in ("fonte", "link", "pagina"))


ORDEM_TRIMESTRES_INADIMPLENCIA = ("4T25", "1T26", "2T26", "3T26")  # mesma janela travada de
# `utils/banco_biblioteca.py` (Lucro/ROE/Dividendo) - mais antigo -> mais novo.


# Escada do alerta bancário (25/12/2026, pedido do usuário: "para bancos a inadimplência é o primeiro alerta de todos"; substitui a
# regra de 05/12, em que ela aparecia mas não contava): quantos dos 4 itens (Inadimplência em alta, Lucro, ROE e Dividendo em queda)
# estão em alerta no resultado FINAL (Selo + bancoAlerta fundidos - nunca só o que o Selo via sozinho, bug real do SANB11).
_CORES_ESCADA = {0: None, 1: "amarelo", 2: "laranja"}      # 3 ou 4 = vermelho


def _cor_escada(afetados: int) -> str | None:
    return _CORES_ESCADA.get(afetados, "vermelho")


def _inadimplencia_variacao(pontos: list[dict] | None) -> float | None:
    """Variação (%) da média dos 2 últimos trimestres sobre a dos 2 anteriores, ou None sem os 4 trimestres oficiais. É taxa:
    compara médias, nunca soma. A partir de `TOLERANCIA` (5%) conta como alta ou queda; menos que isso é estável."""
    if not pontos or len(pontos) != 4:
        return None
    antes, depois = (sum(p["valor"] for p in par) / 2 for par in (pontos[:2], pontos[2:]))
    return round((depois / antes - 1) * 100, 6) if antes > 0 else None


def _inadimplencia_valor_atual(ticker_curto: str | None, info: dict | None, *,
                               dados: dict | None = None) -> dict | None:
    """Valor MAIS RECENTE de inadimplência >90 dias pra SEMPRE aparecer no card (decisão travada do
    usuário, 05/12/2026: "apagar de vez" o limite fixo de 4% e a lógica de tendência antigos - o
    número nunca esconde por tamanho ou tendência; o que muda com o valor é a cor/nível da escada,
    não se ele aparece).

    Devolve `None` SÓ quando não dá pra provar que é banco (nem `eh_banco(info)` nem um registro
    completo de `banco_inadimplencia_90d` na biblioteca - `_eh_banco_ou_tem_inadimplencia`). Sendo
    banco de verdade mas SEM esse registro ainda (2ª revisão, 05/12/2026 - bug real do BPAC11: a
    linha simplesmente desaparecia), devolve a sentinela `{"valor": None, ...}` - quem lê mostra
    "sem dado" em vez de esconder a linha inteira.

    Aceita os 2 formatos já salvos em `utils/biblioteca.json`: campo plano `valor.valor` (prioridade,
    formato do BBAS3/BBDC4) OU, sem ele, o trimestre mais recente de `valor.serie` na janela travada
    `ORDEM_TRIMESTRES_INADIMPLENCIA` (formato do ITUB4/SANB11) - nunca mistura trimestre com fonte de
    outro. Sem fonte+link+página completos (no registro, ou no ponto da série usado), cai na mesma
    sentinela de "sem dado"."""
    if not ticker_curto or not _eh_banco_ou_tem_inadimplencia(ticker_curto, info, dados=dados):
        return None
    sem_dado = {"valor": None, "periodo": None, "fonte": None, "link": None, "pagina": None}
    reg = buscar_na_biblioteca(ticker_curto.upper(), "banco_inadimplencia_90d", dados=dados)
    if not reg:
        return sem_dado
    v = reg.get("valor") or {}
    valor = v.get("valor")
    if isinstance(valor, (int, float)) and not isinstance(valor, bool) \
            and all(str(reg.get(c) or "").strip() for c in ("fonte", "link", "pagina")):
        return {"valor": float(valor), "periodo": v.get("periodo") or None,
                "fonte": str(reg["fonte"]), "link": str(reg["link"]), "pagina": str(reg["pagina"])}
    serie = v.get("serie") or {}
    for tri in reversed(ORDEM_TRIMESTRES_INADIMPLENCIA):
        ponto = serie.get(tri)
        if not isinstance(ponto, dict):
            continue
        valor_p = ponto.get("valor")
        if not isinstance(valor_p, (int, float)) or isinstance(valor_p, bool):
            continue
        if not all(str(ponto.get(c) or "").strip() for c in ("fonte", "link", "pagina")):
            continue
        return {"valor": float(valor_p), "periodo": tri, "fonte": str(ponto["fonte"]),
               "link": str(ponto["link"]), "pagina": str(ponto["pagina"])}
    return sem_dado


def _inadimplencia_pontos_serie(ticker_curto: str | None, *, dados: dict | None = None) -> list[dict]:
    """4 pontos (janela travada `ORDEM_TRIMESTRES_INADIMPLENCIA`) de `banco_inadimplencia_90d.
    valor.serie`, cada um com fonte própria completa - pros 4 gráficos de evolução (05/12/2026,
    pedido do usuário: Inadimplência também com barras, igual Lucro/ROE/Dividendo). Mesma regra de
    `utils/banco_biblioteca.py._serie_em_ordem` (um ponto sem fonte+link+página próprios nunca usa
    a fonte de outro trimestre), replicada aqui porque este módulo não importa de lá - decisão do
    usuário, 04/12/2026. Devolve [] com menos de 4 pontos válidos (nunca completa um 4º ponto
    inventado) - quem chama cai pro valor único mais recente."""
    if not ticker_curto:
        return []
    reg = buscar_na_biblioteca(ticker_curto.upper(), "banco_inadimplencia_90d", dados=dados)
    serie = ((reg or {}).get("valor") or {}).get("serie") or {}
    pontos = []
    for tri in ORDEM_TRIMESTRES_INADIMPLENCIA:
        ponto = serie.get(tri)
        if not isinstance(ponto, dict):
            continue
        valor = ponto.get("valor")
        if not isinstance(valor, (int, float)) or isinstance(valor, bool):
            continue
        if not all(str(ponto.get(c) or "").strip() for c in ("fonte", "link", "pagina")):
            continue
        pontos.append({"tri": tri, "valor": float(valor), "fonte": str(ponto["fonte"]),
                       "link": str(ponto["link"]), "pagina": str(ponto["pagina"])})
    return pontos if len(pontos) == 4 else []


def _fundamentos_selo(lpa_sec: dict | None, dados_fixos: dict | None, *,
                      ticker_curto: str | None = None, info: dict | None = None,
                      dados_biblioteca: dict | None = None) -> dict | None:
    """Selo de Fundamentos (issue #47, item 11) com dado REAL, sem fetch novo - reusa os mesmos 4
    trimestres que `utils/contabil_br.json`/`utils/contabil_sec.json` (via `lpa_sec`, já buscado
    pra tela de qualquer jeito) e `utils/dados_fixos.json` (via `dados_fixos`) já guardam.

    Lucro: EUA compara com os mesmos 2 trimestres do ano anterior (`_lucro_ano_a_ano`, 23/12/2026); B3 compara os 2
    trimestres mais recentes contra os 2 anteriores - BR usa o campo "lucro"
    de cada trimestre (contabil_br.json), EUA usa "lpa" direto (contabil_sec.json, já por ação).
    Dividendo: mesma conta, campo "dividendo" por trimestre em dados_fixos.json (só existe pra
    tickers com dados_fixos cadastrado, ex. BBAS3) - sem esse campo, o dividendo fica de fora do
    cálculo (equivalente a `paga_dividendo=False`, mas por falta de DADO, não porque a empresa não
    pague - documentado aqui pra não confundir os dois motivos).
    ROE (28/11/2026, ligado com dado real pra B3 - ver `_roe_trimestral`): mesmos 4 trimestres de
    lucro pareados com `dados_fixos.patrimonio_trimestres` (novo, `utils.dados_fixos.
    buscar_fixos_br`) - sem os 4 (ticker sem dados_fixos, ou patrimônio não encontrado em algum
    trimestre), `roe_disponivel=False` como antes (Nível 3 não dispara). O texto genérico do motivo
    ("ROE em queda"/"ROE estável"/"ROE: sem dado") é substituído pelo texto com o valor real
    (`_roe_texto`) sempre que o ROE atual (TTM) é conhecido, mesmo sem o histórico completo.

    `selo["prova"]` (28/11/2026, follow-up - "Por que está em alerta?"): os mesmos pontos/somas
    usados pra decidir, pra provar visualmente cada motivo (não só pedir pra acreditar no texto) -
    `{"lucro": _tendencia_detalhe, "roe": {...roe, "atual": roe_atual}, "dividendo":
    _tendencia_detalhe, "lucroPorAcao": bool}`, cada detalhe `None` quando aquele fundamento não tem
    dado suficiente (nunca mostra uma prova inventada). `lucroPorAcao` (28/11/2026, 2º follow-up -
    bug achado testando AAPL): diz se os pontos de "lucro" são LPA por ação (EUA, `contabil_sec.json`
    campo "lpa") ou lucro total em R$ (B3, `contabil_br.json` campo "lucro") - detectado pela
    PRÓPRIA FORMA do dado (nunca por ticker/bolsa travado no código), pra `tela/detalhe.js` escolher
    a formatação certa (bilhões x 2 casas decimais) e o texto de fonte certo (CVM x SEC EDGAR).

    Inadimplência (05/12/2026, 3ª revisão - decisão travada do usuário, substitui de vez a lógica
    antiga de limite fixo/tendência): SÓ pra banco (`_inadimplencia_valor_atual`), `selo["inadimplencia"]`
    SEMPRE traz o valor mais recente (ou a sentinela "sem dado" - nunca esconde a linha de um banco
    de verdade) + os 4 pontos de evolução (`_inadimplencia_pontos_serie`), quando a série tiver os 4
    completos. A cor/nível da escada (quantos dos 3 fundamentos afetou) NÃO é decidida aqui - só
    depois, em `tela.dados._alerta_bancario`, com a contagem FINAL (Selo + bancoAlerta já fundidos;
    bug real do SANB11: contar só o que o Selo via sozinho deixava a escada menor que o alerta de
    verdade). Não-banco: `selo["inadimplencia"]` é None. Quando os 3 fundamentos normais estão OK
    (selo de Lucro/ROE/Dividendo daria None) mas é banco, `_fundamentos_selo` ainda devolve um selo
    "vazio" (motivos=[], nivel=titulo=subtexto=None) só pra carregar a inadimplência - nunca some."""
    inad = _inadimplencia_valor_atual(ticker_curto, info, dados=dados_biblioteca)
    if inad is not None:
        pontos_serie = _inadimplencia_pontos_serie(ticker_curto, dados=dados_biblioteca)
        inad = {**inad, "pontos": pontos_serie or None}

    lucro_detalhe = lucro_por_acao = None
    if lpa_sec and lpa_sec.get("status") == "ok":
        trimestres = lpa_sec.get("trimestres") or []
        lucro_por_acao = any(t.get("lpa") is not None for t in trimestres)
        lucro_pontos = [{"label": t.get("tri") or t.get("fim"), "valor": t.get("lpa", t.get("lucro"))}
                       for t in trimestres if t.get("lpa") is not None or t.get("lucro") is not None]
        # EUA: mesmo trimestre do ano anterior; B3 ainda não guarda esse histórico e segue nos 4 trimestres salvos
        lucro_detalhe = _lucro_ano_a_ano(lpa_sec) if lucro_por_acao else _tendencia_detalhe(lucro_pontos)
    if lucro_detalhe is None:
        if inad is None:
            return None
        return {"nivel": None, "titulo": None, "motivos": [], "subtexto": None, "inadimplencia": inad,
               "prova": {"lucro": None, "roe": None, "dividendo": None, "lucroPorAcao": bool(lucro_por_acao)}}

    div_trimestres = (dados_fixos or {}).get("trimestres") or []
    div_pontos = [{"label": t.get("tri") or t.get("fim"), "valor": t.get("dividendo")}
                 for t in div_trimestres if t.get("dividendo") is not None]
    dividendo_detalhe = _tendencia_detalhe(div_pontos)
    roe_detalhe, roe_atual = _roe_trimestral(lpa_sec, dados_fixos)
    roe_caindo = roe_detalhe["caindo"] if roe_detalhe else None

    selo = avaliar_fundamentos(lucro_caindo=lucro_detalhe["caindo"], roe_disponivel=roe_caindo is not None,
                               roe_caindo=roe_caindo, paga_dividendo=dividendo_detalhe is not None,
                               dividendo_cortado=dividendo_detalhe["caindo"] if dividendo_detalhe else None)
    if not selo:
        if inad is None:
            return None
        selo = {"nivel": None, "titulo": None, "motivos": [], "subtexto": None}
    roe_texto = _roe_texto(roe_caindo, roe_atual)
    if roe_texto and selo.get("motivos"):
        selo = {**selo, "motivos": [roe_texto if m.startswith("ROE") else m for m in selo["motivos"]]}
    selo["inadimplencia"] = inad
    selo["prova"] = {
        "lucro": lucro_detalhe,
        "roe": {**roe_detalhe, "atual": roe_atual} if roe_detalhe else None,
        "dividendo": dividendo_detalhe,
        "lucroPorAcao": lucro_por_acao,
    }
    return selo


_ORDEM_ALERTA = ("lucro", "roe", "dividendo")


_FRASES_ALERTA = {
    "lucro": "Lucro Líquido Contábil caindo: empresa lucrando menos que antes.",
    "roe": "ROE caindo: gerando menos lucro pra cada R$ de patrimônio.",
    "dividendo": "Dividendo reduzido: pagando menos que antes.",
}


_UNIDADE_PONTOS_SELO = {"roe": "frac1", "dividendo": "reais4"}


_TITULOS_CURTOS = {"lucro": "Lucro", "roe": "ROE", "dividendo": "Dividendo"}


_FRASE_INADIMPLENCIA = ("Inadimplência >90 dias: parcela da carteira de crédito vencida há mais de "
                       "90 dias - quanto maior, mais clientes atrasados.")


def _fmt_pct_inad(v: float) -> str:
    return f"{v:.2f}".replace(".", ",") + "%"


def _fmt_pct_frac(v: float) -> str:
    """ROE em FRAÇÃO (0,117) -> "11,7%" - só pro bullet resumido do card compacto do topo (ver
    `resumoLinha` em `_alerta_bancario`); mesma conta de `_card_generico_selo`."""
    return f"{v * 100:.1f}".replace(".", ",") + "%"


def _card_generico_selo(chave: str, prova: dict, *, lucro_por_acao: bool | None) -> dict:
    """Card genérico pro bloco "Alerta - [Nome]" quando a métrica (Lucro/ROE/Dividendo) só tem
    dado do Selo (contabil_br.json/dados_fixos.json - fonte já oficial, CVM ou SEC EDGAR) e NÃO
    tem o detalhe por trimestre do bancoAlerta (biblioteca.json) - decisão travada do usuário,
    05/12/2026 (3ª revisão, modelo BRSR6): mostra o card mesmo assim, com "Fonte: CVM"/"Fonte: SEC
    EDGAR" (sem link por trimestre, só o selo da fonte oficial) - nunca deixa o card sumir só
    porque falta o detalhe por trimestre do bancoAlerta. `bancoAlerta`, quando existe pra essa
    métrica, continua tendo prioridade (sobrescreve este genérico - ver `_alerta_bancario`)."""
    fonte = "SEC EDGAR" if lucro_por_acao else "CVM"
    pontos = prova["pontos"]
    ultimo = pontos[-1]["valor"]
    if chave == "lucro":
        moeda = "US$" if lucro_por_acao else "R$"
        fmt = (lambda v: f"{v:.2f}".replace(".", ",")) if lucro_por_acao else \
            (lambda v: f"{v / 1e9:.2f}".replace(".", ",") + " bi")
        titulo = "Lucro - " + " → ".join(f"{moeda} {fmt(p['valor'])} ({p['label']})" for p in pontos)
        variacao = (prova["somaDepois"] / prova["somaAntes"] - 1) * 100 if prova["somaAntes"] > 0 else None     # sobre prejuízo, o % não diz nada
        base = "aos mesmos 2 do ano anterior" if prova.get("anoAnterior") else "aos 2 anteriores"
        texto = (f"Lucro em queda: {moeda} {fmt(ultimo)} no {pontos[-1]['label']}"
                + (f", queda de {f'{abs(variacao):.1f}'.replace('.', ',')}% nos 2 trimestres mais "
                   f"recentes em relação {base}." if variacao is not None else f". Comparação: 2 trimestres mais recentes em relação {base}."))
    elif chave == "roe":
        pct = lambda v: f"{v * 100:.1f}".replace(".", ",") + "%"
        primeiro = pontos[0]["valor"]
        titulo = f"ROE - {pct(ultimo)} ({pontos[-1]['label']})"
        texto = (f"ROE em queda: {pct(ultimo)} no {pontos[-1]['label']}, abaixo dos {pct(primeiro)} do "
                f"{pontos[0]['label']}. Lucro menor para o mesmo patrimônio.")
    else:
        fmt4 = lambda v: f"{v:.4f}".replace(".", ",")
        titulo = "Dividendo - " + " → ".join(f"R$ {fmt4(p['valor'])} ({p['label']})" for p in pontos)
        texto = (f"Dividendo reduzido: R$ {fmt4(ultimo)} por ação no {pontos[-1]['label']}. "
                "Lucro menor gera dividendo menor.")
    return {"titulo": titulo, "texto": texto,
           "fontes": [{"trimestre": None, "fonte": fonte, "link": None, "pagina": None}]}


def _inadimplencia_motivo(inad: dict | None, em_queda: list[str]) -> dict | None:
    """Motivo da Inadimplência >90 dias, sempre o 1º da lista de um banco. Só vira alerta (`emAlerta`) quando está subindo
    (`_inadimplencia_variacao` a partir de +5%); estável, em queda ou sem 4 trimestres, só informa o valor, sem chamar de "alta".
    `em_queda`: nomes dos outros fundamentos já fundidos (Selo + bancoAlerta), só para o texto do card. A cor vem depois, da escada.

    `None` só quando `inad` é None (não é banco). Sem valor oficial: "sem dado", sem cor nem fonte - nunca inventa número nem esconde."""
    if inad is None:
        return None
    valor, periodo, pontos_serie = inad.get("valor"), inad.get("periodo"), inad.get("pontos")
    sem_dado = valor is None
    variacao = None if sem_dado else _inadimplencia_variacao(pontos_serie)
    em_alerta = variacao is not None and variacao >= TOLERANCIA
    if sem_dado:
        linha = "Inadimplência >90 dias: sem dado"
        titulo = "Inadimplência >90 dias - sem dado"
        texto = "Ainda não há inadimplência >90 dias com fonte oficial confirmada para este banco."
        fontes: list[dict] = []
    else:
        periodo_txt = f" ({periodo})" if periodo else ""
        estado = "" if variacao is None else " em alta" if em_alerta else " em queda" if variacao <= -TOLERANCIA else " estável"
        linha = f"Inadimplência{estado} ({_fmt_pct_inad(valor)})" if estado else f"Inadimplência >90 dias: {_fmt_pct_inad(valor)}"
        compara = ("" if variacao is None else " A média dos 2 últimos trimestres está "
                   + (f"{f'{abs(variacao):.1f}'.replace('.', ',')}% {'acima' if variacao > 0 else 'abaixo'} da" if abs(variacao) >= 0.05 else "igual à") + " dos 2 anteriores.")
        titulo = f"Inadimplência >90 dias - {_fmt_pct_inad(valor)}{periodo_txt}"
        texto = (f"Inadimplência >90 dias: {_fmt_pct_inad(valor)}" + (f" no {periodo}." if periodo else ".")
                + compara + (f" Junto com queda em: {', '.join(em_queda)}." if em_queda
                   else " Nenhum dos outros fundamentos (Lucro, ROE, Dividendo) está em queda ao mesmo tempo."))
        fontes = [{"trimestre": periodo, "fonte": inad.get("fonte"), "link": inad.get("link"), "pagina": inad.get("pagina")}]
    m = {"chave": "inadimplencia", "tituloCurto": "Inadimplência", "linha": linha, "frase": _FRASE_INADIMPLENCIA,
        "resumoLinha": linha,
        "pontos": None, "somaAntes": None, "somaDepois": None, "unidadePontos": None,
        "atual": None, "valorUnico": None, "triUnico": None, "fonteUnico": None, "linkUnico": None, "paginaUnico": None,
        "titulo": titulo, "texto": texto, "fontes": fontes, "cor": None, "emAlerta": em_alerta, "comparavel": variacao is not None}
    if pontos_serie:
        m.update(pontos=[{"label": p["tri"], "valor": p["valor"]} for p in pontos_serie],
                 somaAntes=pontos_serie[0]["valor"] + pontos_serie[1]["valor"],
                 somaDepois=pontos_serie[2]["valor"] + pontos_serie[3]["valor"], unidadePontos="pct")
    elif not sem_dado:
        m.update(valorUnico=valor, triUnico=periodo, fonteUnico=inad.get("fonte"),
                 linkUnico=inad.get("link"), paginaUnico=inad.get("pagina"))
    return m


def _alerta_bancario(selo: dict | None, banco_alerta: dict | None, *, nome_banco: str | None = None) -> dict | None:
    """Fonte ÚNICA de alerta bancário pra render (04/12/2026, pedido do usuário: padronizar o
    alerta - PR #115 criou 2 visuais diferentes pra BBAS3 e BBDC4, "inaceitável, 3º banco seria um
    3º padrão"). Funde `d.seloFundamentos` (Lucro/ROE/Dividendo, `utils.signals.avaliar_fundamentos`)
    e `d.bancoAlerta` (`utils.banco_biblioteca.montar_alerta`, pipeline independente que só lê
    `biblioteca.json`) numa ÚNICA lista de motivos, ordem fixa Inadimplência -> Lucro -> ROE ->
    Dividendo, sem duplicar a mesma MÉTRICA quando os 2 sistemas concordam que ela piorou (quando
    os 2 têm a métrica, o Selo tem prioridade).

    ESCADA POR DADOS (05/12/2026, 7ª revisão, decisão travada do usuário, trava final - substitui
    de vez o `nivel`/`titulo`/`subtexto` do Selo sozinho pra BANCO; bug real do SANB11:
    `avaliar_fundamentos` só via "Lucro em queda" - 1 fundamento -, mas `bancoAlerta` somava o ROE
    depois, e a tela acabava mostrando título/nível de 1 fundamento com cor e subtexto de 2):
    SÓ PRA BANCO (`inad is not None`), `nivel`/`titulo`/`subtexto`/`cor` são SEMPRE recalculados aqui, juntos, da contagem FINAL
    `afetados` = Inadimplência em alta (25/12/2026, pedido do usuário) + Lucro/ROE/Dividendo em queda, já fundidos:
      - 1 = amarelo, "Observar: <item>"; 2 = laranja; 3 ou 4 = vermelho, "Fundamentos em alerta".
      - subtexto "N de 4 em alerta"; sem 4 trimestres de inadimplência para comparar, "N de 3" e a frase diz isso.
      - 0 = SEM cor (card neutro): título é só o da Inadimplência, nunca com "Observar:" (bug real do BBDC4/BBDC3).
    `fundamentosEmAlerta` guarda só Lucro/ROE/Dividendo: é o que a aba Estudo usa (lá a inadimplência não entra, CLAUDE.md 3.10).
    Não-banco (`inad is None`, nunca tem `bancoAlerta` pra fundir): `nivel`/`titulo`/`subtexto`
    continuam só do Selo (`avaliar_fundamentos`), sem mudança - a contagem nunca diverge aqui, mas
    o texto do badge geral (CLAUDE.md 3.10) não é o mesmo da escada de banco.

    Inadimplência (05/12/2026, 3ª revisão - decisão travada do usuário: "bloco único, sem
    duplicar"): 1 bloco só "Alerta - [Nome do Banco]" (`tela/detalhe_fundo.js`), com a
    Inadimplência como 1º card (`cards[0]`, sempre presente quando é banco - dado real ou "sem
    dado", nunca escondida) e os cards de Lucro/ROE/Dividendo embaixo - nunca repete a
    Inadimplência de novo nos cards de baixo. Cor ÚNICA pro bloco inteiro (correção pedida pelo
    usuário com BRSR6, mesmo dia: a Inadimplência e os fundamentos usavam 2 níveis DIFERENTES -
    a própria escada pra Inadimplência, o nível do Selo pros outros - e isso gerava inconsistência
    real, cards de cor diferente na mesma tela pro mesmo banco): TODOS os cards (Inadimplência +
    Lucro/ROE/Dividendo) usam a MESMA cor, a da escada de `afetados` (`_cor_escada`,
    NÍVEL 1/2/3 = quantos dos 3 fundamentos estão em queda ao mesmo tempo - NÃO o nível do Selo).
    Card compacto do topo (05/12/2026, 4ª revisão - decisão travada do usuário: NÃO duplica o
    bloco detalhado de 4 cards grandes no topo; o topo mostra 1 card resumido só, igual o padrão
    do selo geral de qualquer ativo - mesmo título/subtexto do Selo (`titulo`/`subtexto`), mesma
    cor ÚNICA da escada (`cards[0].cor`), com 1 bullet por `motivo` usando `resumoLinha` (texto
    curto com o valor real quando disponível - "Inadimplência em alta (4,60%)"/"ROE em queda
    (11,7%)" - só quando a métrica tem um ÚNICO valor atual pra mostrar; Lucro/Dividendo reusam
    `linha`, sem inventar % onde só há a série de 4 pontos). O bloco detalhado de 4 cards grandes
    continua existindo só embaixo (`tela/detalhe_fundo.js`, "Alerta - [Nome]"), nunca no topo -
    `tela/detalhe.js` decide entre o card resumido (banco) e o selo geral (`seloFundamentosTopoHtml`,
    qualquer ativo) no MESMO lugar, nunca os 2. As barras de evolução "Por que está em alerta?"
    (`tela/detalhe.js`) continuam lendo `motivos` (campo `linha`), que agora também traz a
    Inadimplência como 4º bloco de evolução (`_inadimplencia_motivo`).

    Cada motivo: `chave`, `tituloCurto` (rótulo curto da barra), `linha` (texto curto, já pronto),
    `resumoLinha` (bullet do card resumido do topo - igual `linha` quando não há valor único pra
    mostrar; com valor, mais específico: "Inadimplência em alta (X%)"/"ROE em queda (X%)"), `frase`
    (explicação embaixo das barras), `pontos`/`somaAntes`/`somaDepois`/`unidadePontos`
    (barras) quando há histórico de 4 trimestres. `titulo`/`texto`/`fontes` viram os cards de texto
    do bloco "Alerta - [Nome]". Pro banco (`inad is not None` - mesmo gate de
    `_eh_banco_ou_tem_inadimplencia`), um motivo SÓ do Selo (sem o detalhe por trimestre do
    bancoAlerta) ainda ganha um card genérico (`_card_generico_selo`, decisão travada do usuário,
    05/12/2026, 3ª revisão, modelo BRSR6: o card de fundamentos não pode sumir só porque o banco
    ainda não tem biblioteca.json completo) - fonte "CVM"/"SEC EDGAR", sem link por trimestre.
    Pra NÃO banco (PETR4 com
    Lucro em queda, por exemplo), o motivo aparece só nas barras de evolução, nunca ganha card -
    senão o bloco "Alerta - [Nome]" vazaria pra empresa comum."""
    motivos: dict[str, dict] = {}
    nome_banco_final = nome_banco
    inad = (selo or {}).get("inadimplencia")
    if selo and selo.get("motivos"):
        P = selo.get("prova") or {}
        for linha in selo.get("motivos") or []:
            if linha.startswith("Lucro"):
                chave, prova = "lucro", P.get("lucro")
            elif linha.startswith("ROE"):
                chave, prova = "roe", P.get("roe")
            elif linha.startswith("Dividendo"):
                chave, prova = "dividendo", P.get("dividendo")
            else:
                continue
            m = {"chave": chave, "tituloCurto": _TITULOS_CURTOS[chave],
                "linha": linha, "frase": _FRASES_ALERTA[chave], "resumoLinha": linha,
                "pontos": None, "somaAntes": None, "somaDepois": None, "unidadePontos": None,
                "atual": None, "valorUnico": None, "triUnico": None,
                "fonteUnico": None, "linkUnico": None, "paginaUnico": None,
                "titulo": None, "texto": None, "fontes": None,
                # moeda (05/12/2026, fix pro Nubank/ROXO34): None aqui porque este card vem do
                # Selo (ativo não-BDR ou dado contábil próprio) - mesma moeda da cotação, igual
                # sempre. Só o card vindo de bancoAlerta/biblioteca.json (abaixo) pode sobrescrever
                # com a moeda real da fonte, quando o ponto cadastrado informa uma diferente.
                "moeda": None}
            if chave == "lucro" and prova:
                # "lpa": EUA, LPA por ação (contabil_sec.json, campo "lpa") - 2 casas, nunca bi/mi
                # nem "%" (bug achado nesta revisão: unidade errada reaproveitava "pct1" do ROE).
                m.update(pontos=prova["pontos"], somaAntes=prova["somaAntes"], somaDepois=prova["somaDepois"],
                        unidadePontos="lpa" if P.get("lucroPorAcao") else "bi", anoAnterior=bool(prova.get("anoAnterior")))
            elif chave == "roe" and prova:
                # "frac1": ROE do Selo vem FRAÇÃO (lucro/patrimônio, ex. 0,028 - ver
                # tela.dados._roe_trimestral), precisa de ×100 pra virar "%" (bug achado em
                # produção, BBAS3 mostrando "0,0%": reusava "pct1" do bancoAlerta, que já vem em
                # PERCENTUAL - utils/banco_biblioteca.py lê direto de biblioteca.json - sem ×100).
                m.update(pontos=prova["pontos"], somaAntes=prova["somaAntes"], somaDepois=prova["somaDepois"],
                        unidadePontos=_UNIDADE_PONTOS_SELO["roe"], atual=prova.get("atual"))
                # resumoLinha (card compacto do topo, 05/12/2026, 4ª revisão): só o ROE tem valor
                # ATUAL disponível aqui (Lucro/Dividendo não - só a série de 4 pontos); com ele,
                # mostra "ROE em queda (11,7%)" no bullet resumido - sem inventar % onde não há dado.
                if prova.get("atual") is not None:
                    m["resumoLinha"] = f"ROE em queda ({_fmt_pct_frac(prova['atual'])})"
            elif chave == "dividendo" and prova:
                m.update(pontos=prova["pontos"], somaAntes=prova["somaAntes"], somaDepois=prova["somaDepois"],
                        unidadePontos=_UNIDADE_PONTOS_SELO["dividendo"])
            else:
                continue  # motivo no badge sem prova numérica correspondente - nunca deveria
                          # acontecer hoje (avaliar_fundamentos só decide com base na mesma prova),
                          # mas por segurança não inventa barra: pula, a linha já não tem de onde vir
            if inad is not None:
                # SÓ pra banco (inad só é não-None quando `_eh_banco_ou_tem_inadimplencia` já
                # confirmou isso) - card genérico do Selo, nunca pra empresa comum (PETR4 com
                # lucro em queda não pode ganhar um bloco "Alerta - Petrobras" que não existia,
                # bug que apareceria se este card fosse construído sem o gate de banco).
                m.update(_card_generico_selo(chave, prova, lucro_por_acao=P.get("lucroPorAcao")))
            motivos[chave] = m
    if banco_alerta and banco_alerta.get("cards"):
        nome_banco_final = banco_alerta.get("nomeBanco") or nome_banco_final
        for card in banco_alerta["cards"]:
            chave = card.get("chave")
            if not chave:
                continue
            if chave in motivos:
                # Selo já decide badge/barras pra essa métrica (prioridade, igual antes desta
                # mudança) - mas o CARD detalhado (título/texto/fonte+link+página por trimestre)
                # só existe em bancoAlerta (biblioteca.json), então entra mesmo assim no bloco
                # "Alerta - [Nome]" de baixo; nunca descarta uma fonte real já disponível.
                motivos[chave].update(titulo=card["titulo"], texto=card["texto"], fontes=card["fontes"])
                continue
            motivos[chave] = {
                "chave": chave, "tituloCurto": card.get("tituloCurto") or _TITULOS_CURTOS.get(chave, chave),
                "linha": card["linhaAlerta"], "frase": card["texto"], "resumoLinha": card["linhaAlerta"],
                "pontos": card.get("pontos"), "somaAntes": card.get("somaAntes"),
                "somaDepois": card.get("somaDepois"), "unidadePontos": card.get("unidadePontos"),
                "atual": None, "valorUnico": card.get("valorUnico"), "triUnico": card.get("triUnico"),
                "fonteUnico": (card.get("fontes") or [{}])[0].get("fonte") if card.get("valorUnico") is not None else None,
                "linkUnico": (card.get("fontes") or [{}])[0].get("link") if card.get("valorUnico") is not None else None,
                "paginaUnico": (card.get("fontes") or [{}])[0].get("pagina") if card.get("valorUnico") is not None else None,
                "titulo": card["titulo"], "texto": card["texto"], "fontes": card["fontes"],
                # moeda (05/12/2026, fix pro Nubank/ROXO34 - CLAUDE.md 2.1): vem do ponto
                # cadastrado em biblioteca.json (utils.banco_biblioteca); None = sem moeda
                # informada, front cai no fallback `d.moeda` de sempre (nenhuma mudança pros
                # bancos já cadastrados, que nunca tiveram esse campo).
                "moeda": card.get("moeda"),
            }
    if not motivos and inad is None:
        return None
    ordenados_fundamentos = [motivos[c] for c in _ORDEM_ALERTA if c in motivos]
    # contagem final (Selo + bancoAlerta já fundidos), nunca só o que o Selo via sozinho (bug real do SANB11)
    em_queda = len(ordenados_fundamentos)
    inad_motivo = _inadimplencia_motivo(inad, [m["tituloCurto"] for m in ordenados_fundamentos])
    ordenados = ([inad_motivo] if inad_motivo else []) + ordenados_fundamentos
    afetados = em_queda + int(bool(inad_motivo and inad_motivo["emAlerta"]))
    if inad_motivo and inad.get("valor") is not None:
        inad_motivo["cor"] = _cor_escada(afetados)
    if inad is not None:
        conta = (f"{afetados} de 4 em alerta" if inad_motivo["comparavel"]
                 else f"Lucro, ROE e dividendo: {afetados} de 3 em alerta. A inadimplência ainda não tem 4 trimestres para comparar.")
        if afetados == 1:
            primeiro = next(m for m in ordenados if m["chave"] != "inadimplencia" or m["emAlerta"])
            nivel, titulo, subtexto = 1, f"Observar: {primeiro['linha']}", conta
        elif afetados >= 2:
            nivel = 2 if afetados == 2 else 3
            titulo, subtexto = "Fundamentos em alerta", conta
        elif inad_motivo:
            # nada em alerta: card NEUTRO, só com a Inadimplência (valor real ou "sem dado"), sem cor e sem "Observar:"
            nivel, titulo = None, inad_motivo["resumoLinha"]
            subtexto = "Lucro, ROE e Dividendo não estão em queda."
        else:
            nivel = titulo = subtexto = None
    else:
        # Não-banco: nunca tem `bancoAlerta` pra fundir (gate de `_card_generico_selo`/`cards`
        # garante isso), então `afetados` nunca diverge do que o Selo já decidiu sozinho - usa o
        # nivel/titulo/subtexto dele direto, sem reinventar o texto geral (CLAUDE.md 3.10).
        nivel = selo.get("nivel") if selo else None
        titulo = selo.get("titulo") if selo else None
        subtexto = selo.get("subtexto") if selo else None
    cor_geral = _cor_escada(afetados)      # cor ÚNICA do bloco, a mesma da Inadimplência
    cards = []
    if inad_motivo and inad_motivo.get("titulo") and inad_motivo.get("texto"):
        cards.append(inad_motivo)
    cards += [{**m, "cor": cor_geral} for m in ordenados_fundamentos if m.get("titulo") and m.get("texto")]
    return {"nivel": nivel, "titulo": titulo, "subtexto": subtexto, "nomeBanco": nome_banco_final,
           "motivos": ordenados, "cards": cards, "inadimplencia": inad_motivo,
           "fundamentosEmAlerta": em_queda}
