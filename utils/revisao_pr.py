"""Revisão automática dos PRs do Automático (guidance/TTM/biblioteca) - Issue pedida pelo usuário
em 28/11/2026: "aplica esta trava de segurança em todos os PRs do Automático a partir de agora. Não
mergear se falhar 1 trava." Vale pra QUALQUER PR aberto pelos robôs (ttm/revisar,
ttm/contabil-revisar, ttm/robo-claude-*, biblioteca/revisar) - 4 travas, todas têm que passar:

TRAVA 1 - NENHUM TICKER APAGADO: todo ticker que já existia no arquivo (base) continua existindo
no PR (head). Some um ticker = bug do robô (sobrescreveu o arquivo em vez de atualizar), não uma
remoção intencional - o projeto não tem nenhum fluxo que apaga ticker por decisão automática.

TRAVA 2 - NENHUM VALOR APROVADO REGREDIDO: um valor já publicado (está no `main`, ou seja em
`antes`) pro MESMO período (mesma `trimestre_ref`/`periodo`/chave de período) não pode virar um
valor DIFERENTE no PR - isso seria o robô reescrevendo um número já revisado/aprovado por humano,
não uma atualização legítima (atualização legítima é um PERÍODO NOVO, não uma mudança no período
que já estava lá). Mudança de período (trimestre novo) nunca é regressão, mesmo que o valor numérico
caia (ex.: LPA trimestral pode ser menor que o trimestre anterior - isso é dado real, não bug).
Também cobre, DENTRO do registro de cada ticker, a marcação manual last_updated/updated_by/
source_date/correcao - achado em 29/11/2026 (PR #88): essas 4 chaves nunca podem sumir, mesma regra
já travada pro ttm_auto.py ("NUNCA apaga essas 3 marcações"), não detectado antes porque a trava
mecânica só olhava campos numéricos e link/url no nível raiz.

TRAVA 3 - REVISÃO CONTRA O DOCUMENTO OFICIAL: cada entrada tem que citar uma fonte oficial (RI da
empresa, SEC EDGAR, CVM/RAD) com link - sem fonte oficial rastreável (ou achando uma fonte que
claramente não é da empresa certa, ex. notícia/agregador), a trava falha. A CONFIRMAÇÃO de verdade
do número contra o texto do documento (ticker/período/valor/página batendo) é feita à parte (manual
ou via Perplexity/API do Claude, pela infra que já existe em `utils/biblioteca.py` e
`utils/fetch_guidance.py`) - esta função só verifica que a entrada TEM o que permite essa conferência
(fonte oficial reconhecível + link) e, quando a confirmação já foi feita, aceita o registro dela
(`pagina_conferida=True` por quem chama).

TRAVA 4 - NENHUMA TROCA DE TICKER: 2 tickers diferentes nunca podem compartilhar o MESMO link +
MESMO valor - isso é sinal de que o robô copiou o resultado de um ticker pro outro por engano
(ex.: GOOGL com o link e valor da MSFT).

Travou em qualquer uma: a PR vira DRAFT (não é fechada, não é mergeada) e o motivo vai num comentário
- decisão humana depois. Passou nas 4: pode mergear.
"""
from __future__ import annotations

import datetime as dt

FONTES_OFICIAIS_DOMINIOS = (
    "sec.gov", "cvm.gov.br", "rad.cvm.gov.br",
)

# marcação manual de revisão (ex.: correção de um ciclo anterior) - REGRA travada do TTM automático:
# "o ttm_auto.py NUNCA apaga essas 3 marcações" (vale pra qualquer robô, não só o ttm_auto.py - achado
# em 29/11/2026 quando o PR #88 apagou essas marcações de BBAS3/TGT sem a trava mecânica detectar,
# porque ela só olhava campos numéricos e link/url no nível raiz do registro, não essas marcações
# DENTRO do registro).
CAMPOS_MARCACAO_MANUAL = ("last_updated", "updated_by", "source_date", "correcao")

# allowlist EXPLÍCITA (não isenção genérica) de arquivos cujo registro nunca carrega link/url
# próprio por design - a fonte real do ticker fica em outro arquivo (ex.: contabil_br_config.json
# só guarda qual LINHA usar, a fonte com link está no contabil_br.json). Achado rodando a TRAVA 3
# pela 1a vez contra SANB11, PR #138: nenhum ticker já aprovado nesse arquivo (BBAS3/PETR4/BBDC4/
# ITUB4) tem link/url, então a trava nunca teria passado pra um ticker novo aqui.
ARQUIVOS_SEM_FONTE_PROPRIA = ("contabil_br_config.json",)


def _indexar_log(lista: list) -> dict:
    """Arquivo em formato LOG (lista de registros, ex. `ttm_diario.json`: 1 linha por ticker por
    dia) vira dict `"TICKER@data" -> registro`, pra as travas (que esperam dict por ticker) rodarem
    sem quebrar. Achado em 08/12/2026 (run #32 do "TTM diário", PR #170): `set(lista_de_dicts)`
    dava `TypeError: unhashable type: 'dict'` e o passo das travas morria sem veredito - todo dia,
    desde que a CLI passou a ser chamada com `--arquivo utils/ttm_diario.json`.
    Com a chave TICKER@data: TRAVA 1 = nenhuma linha do log apagada; TRAVA 2 = nenhuma linha de
    um dia já publicado reescrita (valor ou marcação)."""
    out: dict = {}
    for i, reg in enumerate(lista):
        if isinstance(reg, dict) and reg.get("ticker") and reg.get("data"):
            chave = f"{reg['ticker']}@{reg['data']}"
        else:
            chave = f"#{i}"
        while chave in out:  # linha repetida no log: não some na indexação
            chave += "+"
        out[chave] = reg
    return out


def _ticker_da_chave(chave: str) -> str:
    return chave.split("@", 1)[0]


def _publica_numero(registro: dict) -> bool:
    """Linha do log que carrega número (LPA ou lucro TTM). Linha só de pendência
    (status PENDENTE_*, lpa_ttm/lucro_ttm nulos) não publica número, então não precisa de link."""
    return registro.get("lpa_ttm") is not None or registro.get("lucro_ttm") is not None


def _so_aviso(registro: dict) -> bool:
    """guidance_inicial.json: {"2026": {"status": "sem projeção inicial encontrada"}} - o robô procurou e não achou.
    Não publica número nenhum, então não há fonte a exigir (23/12/2026: o guidance passou a ir por PR)."""
    return bool(registro) and all(isinstance(v, dict) and set(v) == {"status"} for v in registro.values())


def _ultimo_por_ticker(log: dict) -> dict:
    """Última linha (maior data) de cada ticker no log, com `base` = base ou lpa_tipo - pra TRAVA 5."""
    ultimos: dict = {}
    for chave, reg in log.items():
        if not isinstance(reg, dict):
            continue
        t = _ticker_da_chave(chave)
        if t not in ultimos or str(reg.get("data") or "") >= str(ultimos[t].get("data") or ""):
            ultimos[t] = reg
    return {t: {"base": r.get("base") or r.get("lpa_tipo")} for t, r in ultimos.items()}


def _dominio(url: str) -> str:
    if not url:
        return ""
    sem_protocolo = url.split("://", 1)[-1]
    return sem_protocolo.split("/", 1)[0].lower()


def tickers_removidos(antes: dict, depois: dict) -> list[str]:
    """TRAVA 1: tickers que estavam em `antes` (o que já está no main) e sumiram em `depois`
    (o que o PR propõe). Lista vazia = trava passou."""
    return sorted(set(antes) - set(depois))


def _periodos(registro: dict) -> dict:
    """Chave de período de um registro de ticker, pra comparar "mesmo período" entre antes/depois.
    Aceita os nomes de campo já usados nos vários JSONs do projeto (trimestre_ref, periodo, ano)."""
    chaves = ("trimestre_ref", "periodo", "ano", "trimestre_data", "data_ultimo_balanco")     # último: dados_fixos.json
    return {k: registro.get(k) for k in chaves if registro.get(k) is not None}


def _campos_numericos(registro: dict) -> dict:
    return {k: v for k, v in registro.items() if isinstance(v, (int, float)) and not isinstance(v, bool)}


def ajustado_corrigido(antes: dict, depois: dict) -> bool:
    """Exceção da TRAVA 2 (24/12/2026, pedida pelo usuário): corrigir o `lpa_ajustado` de 12 meses, que é só nota.
    Exige `correcao_ajustado` no registro com motivo, data e os valores exatos `de`/`para` (não serve para outra troca), os 4
    trimestres com o ajustado e link da SEC, e a soma deles batendo. Nenhum outro campo entra, muito menos o LPA oficial."""
    nota, tri = depois.get("correcao_ajustado"), depois.get("trimestres")
    if not isinstance(nota, dict) or not nota.get("motivo") or not nota.get("data"):
        return False
    if nota.get("de") != antes.get("lpa_ajustado") or nota.get("para") != depois.get("lpa_ajustado"):
        return False
    if not isinstance(tri, list) or len(tri) != 4 or not all(
            isinstance(t, dict) and isinstance(t.get("lpa_ajustado"), (int, float))
            and str(t.get("url_ajustado") or "").startswith("https://www.sec.gov/") for t in tri):
        return False
    return abs(sum(t["lpa_ajustado"] for t in tri) - depois["lpa_ajustado"]) < 0.005


def quarto_tri_do_release(antes: dict, depois: dict) -> bool:
    """Exceção da TRAVA 2 (26/12/2026, aprovada pelo usuário) em contabil_sec.json: trocar o 4º tri por conta (ano - 9 meses) pelo que a
    empresa divulgou (REGRA 3 do CLAUDE.md). Caso real: IONQ, 3,07 pela conta e 1,93 no comunicado. Vale uma vez por trimestre (sem
    comunicado antes), com link da SEC e a conta guardada em `q4_calculado`; os outros 3 trimestres iguais e a soma dos 4 batendo."""
    tri_a, tri_d, novo, link = antes.get("trimestres"), depois.get("trimestres"), depois.get("q4_release"), str(depois.get("q4_url") or "")
    if antes.get("q4_release") is not None or not isinstance(novo, (int, float)) or isinstance(novo, bool):
        return False
    if depois.get("q4_usado") != novo or not depois.get("q4_fonte") or not link.startswith("https://www.sec.gov/Archives/"):
        return False
    if any(antes.get(k) != depois.get(k) for k in ("q4_calculado", "q4_fim", "base")) or antes.get("q4_calculado") is None \
            or antes.get("q4_usado") != antes["q4_calculado"]:
        return False
    if not all(isinstance(x, list) and len(x) == 4 and all(isinstance(t, dict) and isinstance(t.get("lpa"), (int, float)) for t in x)
               for x in (tri_a, tri_d)):
        return False
    trocados = [(a, d) for a, d in zip(tri_a, tri_d) if a != d]
    if len(trocados) != 1:
        return False
    a, d = trocados[0]
    if not (a.get("fim") == d.get("fim") == depois.get("q4_fim") and a["lpa"] == antes["q4_calculado"] and d["lpa"] == novo and d.get("url") == link):
        return False
    return all(abs(sum(t["lpa"] for t in tri) - (reg.get("lpa_12m") or 0)) < 0.005 for tri, reg in ((tri_a, antes), (tri_d, depois)))


def valores_regredidos(antes: dict, depois: dict) -> list[dict]:
    """TRAVA 2: ticker presente nos 2 lados, MESMO período (mesma trimestre_ref/periodo/ano), mas
    um campo numérico mudou de valor - isso é o robô reescrevendo um número já publicado pro mesmo
    período, não uma atualização legítima (que seria um período NOVO). Lista vazia = trava passou.
    Cada item: {"ticker", "campo", "antes", "depois", "periodo"}."""
    achados = []
    for ticker in sorted(set(antes) & set(depois)):
        reg_antes, reg_depois = antes[ticker], depois[ticker]
        if not isinstance(reg_antes, dict) or not isinstance(reg_depois, dict):
            continue
        # campos aninhados (ex. biblioteca.json: ticker -> campo -> registro)
        if all(isinstance(v, dict) for v in reg_antes.values()) and reg_antes:
            for campo in sorted(set(reg_antes) & set(reg_depois)):
                achados.extend(
                    _diferenca_mesmo_periodo(ticker, campo, reg_antes[campo], reg_depois[campo]))
            continue
        achados.extend(_diferenca_mesmo_periodo(ticker, None, reg_antes, reg_depois))
    return achados


def _diferenca_mesmo_periodo(ticker: str, campo: str | None, a: dict, d: dict) -> list[dict]:
    if not isinstance(a, dict) or not isinstance(d, dict):
        return []
    periodo_a, periodo_d = _periodos(a), _periodos(d)
    if periodo_a != periodo_d:
        return []  # período mudou (trimestre novo) - atualização legítima, nunca regressão
    out = []
    num_a, num_d = _campos_numericos(a), _campos_numericos(d)
    for chave in sorted(set(num_a) & set(num_d)):
        aceito = campo is None and (chave == "lpa_ajustado" and ajustado_corrigido(a, d)
                                    or chave in ("lpa_12m", "q4_usado") and quarto_tri_do_release(a, d))
        if num_a[chave] != num_d[chave] and not aceito:
            out.append({"ticker": ticker, "campo": chave if not campo else f"{campo}.{chave}",
                        "antes": num_a[chave], "depois": num_d[chave], "periodo": periodo_a})
    return out


ARQ_GUIDANCE_TRIMESTRAL = "guidance_trimestral_eua.json"


def _data_doc(registro: dict) -> dt.date | None:
    try:
        return dt.datetime.strptime(str(registro.get("data") or ""), "%d/%m/%Y").date()
    except ValueError:
        return None


def guidance_trimestral_legitimo(campo: str, antes: dict, depois: dict) -> bool:
    """As 2 exceções da TRAVA 2 no guidance trimestral (25/12/2026, aprovadas pelo usuário), só para esse arquivo:
    1. Acerto de unidade: mesmo documento, receita mínima E máxima multiplicadas pelo mesmo mil, milhão ou bilhão exato
       (INTC, "Revenue ($B) $15.0 - $16.0" gravado como 15 e 16 dólares).
    2. Previsão revisada pela empresa: documento da SEC mais novo que o salvo, para o mesmo trimestre."""
    url_a, url_d = str(antes.get("url") or ""), str(depois.get("url") or "")
    if not url_a or not url_d.startswith("https://www.sec.gov/"):
        return False
    if url_a != url_d:
        data_a, data_d = _data_doc(antes), _data_doc(depois)
        return bool(data_a and data_d and data_d > data_a)
    receitas = ("receita_min", "receita_max")
    if campo not in receitas or not all(isinstance(r.get(c), (int, float)) and r[c] > 0 for r in (antes, depois) for c in receitas):
        return False
    return any(all(depois[c] == antes[c] * fator for c in receitas) for fator in (1e3, 1e6, 1e9))


def anos_alterados(antes: dict, depois: dict) -> list[dict]:
    """TRAVA 2 (lucro_anual_br.json): lucro por ação de um ano mudou lendo o MESMO documento, na mesma quantidade de
    ações. Documento mais novo ou desdobramento confirmado é atualização legítima, assim como tirar as operações descontinuadas (2.4)
    guardando em `lpa_total` exatamente o número que já estava aprovado."""
    achados = []
    for t in sorted(set(antes) & set(depois)):
        if not all(isinstance(r, dict) and isinstance(r.get("anos"), list) for r in (antes[t], depois[t])):
            continue
        novos = {x.get("ano"): x for x in depois[t]["anos"]}
        for x in antes[t]["anos"]:
            n = novos.get(x.get("ano"))
            mesmo = n and all(n.get(k) == x.get(k) for k in ("documento", "url", "ajuste_acoes"))
            if mesmo and n.get("lpa") != x.get("lpa") and not ("lpa_total" not in x and n.get("lpa_total") == x.get("lpa")):
                achados.append({"ticker": t, "campo": f"anos.{x['ano']}.lpa", "antes": x.get("lpa"), "depois": n.get("lpa")})
    return achados


def marcacoes_apagadas(antes: dict, depois: dict) -> list[dict]:
    """TRAVA 2 (dentro do registro): last_updated/updated_by/source_date/correcao presentes no
    registro em `antes` (o que já está no main) nunca podem sumir em `depois` (o que o PR propõe) -
    mesmo princípio da TRAVA 1 (nada apaga marcação aprovada), mas pra campos DENTRO do registro de
    cada ticker, não só pro ticker inteiro. Mudança de período não é desculpa: a marcação de quando/
    quem revisou o registro não deve desaparecer nunca. Lista vazia = trava passou."""
    achados = []
    for ticker in sorted(set(antes) & set(depois)):
        reg_antes, reg_depois = antes[ticker], depois[ticker]
        if not isinstance(reg_antes, dict) or not isinstance(reg_depois, dict):
            continue
        for campo in CAMPOS_MARCACAO_MANUAL:
            if campo in reg_antes and campo not in reg_depois:
                achados.append({"ticker": ticker, "campo": campo, "valor_apagado": reg_antes[campo]})
    return achados


def links_apagados(antes: dict, depois: dict) -> list[dict]:
    """TRAVA 3 (link que já existia): um link/url já aprovado no main, no nível raiz do registro ou
    num trimestre (mesmo `fim`/`tri`), nunca pode virar vazio no PR. Achado: PR #174 (15/12/2026)
    trocou o press release com link da NVDA (3T FY27) por "SEC 10-Q (GAAP)" com url vazia e as 5
    travas passaram, porque a TRAVA 3 só olhava ticker NOVO. Lista vazia = trava passou."""
    achados = []
    for ticker in sorted(set(antes) & set(depois)):
        a, d = antes[ticker], depois[ticker]
        if not isinstance(a, dict) or not isinstance(d, dict):
            continue
        for campo in ("link", "url", "link_oficial"):
            if a.get(campo) and not d.get(campo):
                achados.append({"ticker": ticker, "campo": campo, "link_apagado": a[campo]})
        tri_d = {(t.get("fim") or t.get("tri")): t for t in d.get("trimestres") or [] if isinstance(t, dict)}
        for t in a.get("trimestres") or []:
            if not isinstance(t, dict):
                continue
            chave = t.get("fim") or t.get("tri")
            novo = tri_d.get(chave)
            if novo is None:
                continue  # trimestre saiu da janela de 4: não é link apagado
            for campo in ("link", "url"):
                if t.get(campo) and not novo.get(campo):
                    achados.append({"ticker": ticker, "trimestre": chave, "campo": campo,
                                    "link_apagado": t[campo]})
    return achados


def fonte_oficial_rastreavel(registro: dict) -> bool:
    """TRAVA 3 (parte verificável sem rede): a entrada cita um link de domínio oficial reconhecido
    (SEC EDGAR, CVM/RAD) OU, pra RI de empresa (domínio não listado, cada empresa tem o seu), que
    pelo menos exista um link não vazio pra conferência manual/Perplexity - sem link nenhum, a trava
    falha direto (não tem como conferir). O link pode estar no nível raiz do registro, dentro de
    uma lista `trimestres` (formato usado em contabil_br.json/dados_fixos.json, onde cada trimestre
    tem seu próprio link/url - achado rodando a TRAVA 3 pela 1a vez contra SANB11, PR #138) OU dentro
    de um dict `indicadores` (formato manual de banco.json - `{"ri": [...], "indicadores": {chave:
    {..., "link": ...}}}`, usado por BBAS3/BBDC4/ITUB4 - achado rodando a TRAVA 3 contra BBDC3,
    PR #142: nenhum ticker manual desse arquivo tem link/url no nível raiz nem em `trimestres`, só
    dentro de cada indicador)."""
    if registro.get("link") or registro.get("url") or registro.get("link_oficial"):
        return True
    trimestres = registro.get("trimestres")
    if isinstance(trimestres, list) and any(
            isinstance(t, dict) and (t.get("link") or t.get("url")) for t in trimestres):
        return True
    indicadores = registro.get("indicadores")
    if isinstance(indicadores, dict):
        return any(isinstance(v, dict) and (v.get("link") or v.get("url")) for v in indicadores.values())
    return False


def _chave_dedup(registro: dict) -> tuple | None:
    link = registro.get("link") or registro.get("url") or registro.get("link_oficial")
    valor = registro.get("valor") if "valor" in registro else registro.get("lpa_ttm") or registro.get("lpa")
    # "valor" em formato de série (ex.: biblioteca.json, {"periodoAtual": ..., "serie": {...}}) não
    # é hashable e não tem sentido comparar por igualdade de dict/list pra achar troca de ticker -
    # fica fora da checagem (achado rodando a TRAVA 4 contra SANB11 pela 1a vez, PR #138).
    if not link or valor is None or isinstance(valor, (dict, list)):
        return None
    return (link, valor)


def tickers_trocados(depois: dict) -> list[dict]:
    """TRAVA 4: 2 tickers diferentes com o MESMO link + MESMO valor - sinal de cópia errada de um
    ticker pro outro. Lista vazia = trava passou. Cada item: {"chave": (link, valor), "tickers": [...]}."""
    por_chave: dict[tuple, list[str]] = {}
    for ticker, registro in depois.items():
        if not isinstance(registro, dict):
            continue
        alvos = registro.values() if all(isinstance(v, dict) for v in registro.values()) and registro else [registro]
        for alvo in alvos:
            if not isinstance(alvo, dict):
                continue
            chave = _chave_dedup(alvo)
            if chave:
                # no formato log a chave é TICKER@data: o mesmo ticker em dias diferentes com o
                # mesmo link+valor é normal (TTM não mudou), não troca de ticker
                por_chave.setdefault(chave, []).append(_ticker_da_chave(ticker))
    return [{"chave": chave, "tickers": sorted(set(tks))}
            for chave, tks in por_chave.items() if len(set(tks)) > 1]


PALAVRAS_CONTABIL = ("contáb", "contabil", "gaap")
PALAVRAS_AJUSTADO = ("ajust", "recorrente", "non-gaap", "adjusted")


def base_gaap_trocada_por_ajustada(antes: dict, depois: dict) -> list[dict]:
    """TRAVA 5 (CLAUDE.md 2.4 - "O LPA da tela é SEMPRE o contábil (GAAP) TTM"): o campo `base` de
    um ticker que já era contábil/GAAP em `antes` nunca pode virar ajustado/recorrente em `depois` -
    isso trocaria o número que entra no P/L por um que a regra proíbe (ajustado só como nota
    `[Ajustado]`, nunca no cálculo). Lista vazia = trava passou."""
    achados = []
    for ticker in sorted(set(antes) & set(depois)):
        reg_antes, reg_depois = antes[ticker], depois[ticker]
        if not isinstance(reg_antes, dict) or not isinstance(reg_depois, dict):
            continue
        base_antes, base_depois = str(reg_antes.get("base") or ""), str(reg_depois.get("base") or "")
        era_contabil = any(p in base_antes.lower() for p in PALAVRAS_CONTABIL)
        virou_ajustado = any(p in base_depois.lower() for p in PALAVRAS_AJUSTADO)
        if era_contabil and virou_ajustado:
            achados.append({"ticker": ticker, "base_antes": base_antes, "base_depois": base_depois})
    return achados


def revisar(antes: dict, depois: dict, *, arquivo: str | None = None) -> dict:
    """Roda as 4 travas e devolve o veredito: {"passou": bool, "falhas": {trava: [...]}}.
    `arquivo` é o nome (basename) do JSON sendo revisado - quando está em
    `ARQUIVOS_SEM_FONTE_PROPRIA`, a TRAVA 3 não roda pra ele (nunca carrega link/url por design).
    Aceita também arquivo em formato LOG (lista de registros, ex. ttm_diario.json) - ver `_indexar_log`."""
    formato_log = isinstance(antes, list) or isinstance(depois, list)
    if isinstance(antes, list):
        antes = _indexar_log(antes)
    if isinstance(depois, list):
        depois = _indexar_log(depois)
    falhas = {}
    removidos = tickers_removidos(antes, depois)
    if removidos:
        falhas["TRAVA 1 - ticker apagado"] = removidos
    regredidos = valores_regredidos(antes, depois) + anos_alterados(antes, depois)
    if arquivo == ARQ_GUIDANCE_TRIMESTRAL:
        regredidos = [r for r in regredidos if not guidance_trimestral_legitimo(r["campo"], antes[r["ticker"]], depois[r["ticker"]])]
    if regredidos:
        falhas["TRAVA 2 - valor regredido"] = regredidos
    apagadas = marcacoes_apagadas(antes, depois)
    if apagadas:
        falhas["TRAVA 2 - marcação apagada"] = apagadas
    if arquivo not in ARQUIVOS_SEM_FONTE_PROPRIA:
        sem_fonte = [t for t, reg in depois.items()
                     if isinstance(reg, dict) and t not in antes
                     and not (all(isinstance(v, dict) for v in reg.values()) and reg
                              and any(fonte_oficial_rastreavel(v) for v in reg.values()))
                     and not fonte_oficial_rastreavel(reg)
                     and not _so_aviso(reg)
                     and (not formato_log or _publica_numero(reg))]
        if sem_fonte:
            falhas["TRAVA 3 - sem fonte rastreável"] = sem_fonte
        if not formato_log:
            apagados = links_apagados(antes, depois)
            if apagados:
                falhas["TRAVA 3 - link apagado"] = apagados
    trocados = tickers_trocados(depois)
    if trocados:
        falhas["TRAVA 4 - ticker trocado"] = trocados
    if formato_log:
        gaap_trocado = base_gaap_trocada_por_ajustada(_ultimo_por_ticker(antes), _ultimo_por_ticker(depois))
    else:
        gaap_trocado = base_gaap_trocada_por_ajustada(antes, depois)
    if gaap_trocado:
        falhas["TRAVA 5 - GAAP trocado por ajustado"] = gaap_trocado
    return {"passou": not falhas, "falhas": falhas}


# ------------------------------------------------------------ CLI (modo ausência, 06/12/2026)
# Antes desta função, `python utils/revisao_pr.py --ciclo 1 --base origin/main` (chamado em
# .github/workflows/ttm_diario.yml) não fazia NADA - o arquivo só definia funções, sem bloco
# `__main__`/argparse nenhum. O passo "Revisão cruzada" sempre "passava" (exit 0 de um script vazio)
# e o workflow publicava TTM direto na main sem rodar trava real nenhuma. Achado corrigindo o "modo
# ausência" pedido pelo usuário em 06/12/2026 - esta CLI roda as 5 travas de verdade (`revisar()`),
# de verdade, pra qualquer workflow chamar.
def _revisar_pasta(pasta: str, base: str) -> bool:
    """Meses juntos: um mês novo começa vazio e, sozinho, não teria com o que ser comparado. Sem conseguir ler a base, trava."""
    import json as _json
    import subprocess as _sp
    from pathlib import Path as _Path
    try:
        nomes = _sp.run(["git", "ls-tree", "--name-only", base, f"{pasta}/"], capture_output=True, text=True, check=True).stdout.split()
        antes = [r for n in nomes if _Path(n).match("20??-??.json")
                 for r in _json.loads(_sp.run(["git", "show", f"{base}:{n}"], capture_output=True, text=True, check=True).stdout)]
        depois = [r for a in sorted(_Path(pasta).glob("20??-??.json")) for r in _json.loads(a.read_text(encoding="utf-8"))]
        veredito = revisar(antes, depois, arquivo="ttm_diario.json") if antes and depois else {"passou": False, "falhas": {"BASE": "sem histórico"}}
    except Exception as e:  # noqa: BLE001
        veredito = {"passou": False, "falhas": {"ERRO": f"{type(e).__name__}: {e}"}}
    print(f"{pasta}: OK (5 travas passaram)" if veredito["passou"] else f"{pasta}: TRAVOU")
    for trava, achados in veredito["falhas"].items():
        print(f"  {trava}: {achados}")
    return veredito["passou"]


def _main(argv: list[str] | None = None) -> int:
    import argparse
    import json as _json
    import subprocess as _sp

    ap = argparse.ArgumentParser(description="Roda as travas de revisão (utils.revisao_pr.revisar) "
                                              "comparando um JSON no working tree com a versão em --base.")
    ap.add_argument("--arquivo", action="append", default=[], dest="arquivos",
                    help="Caminho do JSON a revisar (repetível).")
    ap.add_argument("--base", default="origin/main", help="Ref git da versão aprovada (antes).")
    ap.add_argument("--pasta", help="Pasta com um JSON em lista por mês (ramo de dados do TTM): os meses são revisados juntos.")
    args = ap.parse_args(argv)
    if not args.arquivos and not args.pasta:
        ap.error("informe --arquivo ou --pasta")

    algo_falhou = False
    if args.pasta:
        algo_falhou = not _revisar_pasta(args.pasta, args.base)
    for caminho in args.arquivos:
        try:
            antes_txt = _sp.run(["git", "show", f"{args.base}:{caminho}"], capture_output=True,
                                text=True, check=True).stdout
            antes = _json.loads(antes_txt) if antes_txt.strip() else {}
        except (_sp.CalledProcessError, _json.JSONDecodeError):
            antes = {}
        try:
            with open(caminho, encoding="utf-8") as f:
                depois = _json.load(f)
        except (FileNotFoundError, _json.JSONDecodeError):
            print(f"{caminho}: não encontrado ou JSON inválido no working tree - trava.")
            algo_falhou = True
            continue
        try:
            veredito = revisar(antes, depois, arquivo=caminho.rsplit("/", 1)[-1])
        except Exception as e:  # noqa: BLE001 - erro interno nunca pode impedir os outros arquivos
            # nem passar como "OK": trava, mas deixa claro que é ERRO do script, não veredito
            print(f"{caminho}: ERRO INTERNO da revisão (não é veredito, trava por segurança): "
                  f"{type(e).__name__}: {e}")
            algo_falhou = True
            continue
        if veredito["passou"]:
            print(f"{caminho}: OK (5 travas passaram)")
        else:
            algo_falhou = True
            print(f"{caminho}: TRAVOU")
            for trava, achados in veredito["falhas"].items():
                print(f"  {trava}: {achados}")
    return 1 if algo_falhou else 0


if __name__ == "__main__":
    import sys
    raise SystemExit(_main(sys.argv[1:]))
