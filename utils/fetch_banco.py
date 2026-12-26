"""Robô de preenchimento automático dos dados de BANCO (pedido pelo usuário em 04/12/2026, depois
do levantamento manual de BBAS3/BBDC4/ITUB4): quando um ticker novo da fila pública (Issues
"fila-ticker", ver `utils/fila_github.py`) é detectado como banco pela indústria do Yahoo
(`utils.banco.eh_banco`), busca sozinho nos documentos oficiais da CVM os mesmos campos já
cadastrados manualmente para BBAS3/BBDC4/ITUB4 (`utils/banco.json`, `utils/biblioteca.json`,
`utils/contabil_br.json`, `utils/contabil_br_config.json`, `utils/dados_fixos.json`) e devolve o
resultado pronto pra abrir PR. Nunca escreve na `main` nem fecha a Issue por conta própria (isso é
feito pelo workflow, depois de revisar o diff).

Regras travadas:

1. NUNCA inventa. Cada campo só é gravado se: (a) a API do Claude leu o valor E citou um trecho
   literal do documento (com página); (b) esse trecho EXISTE de fato no texto extraído do PDF
   (`_confere_trecho`, mesma lógica de `utils.fetch_guidance._confere`); (c) o campo passa pela
   convenção fixa daquele conceito, se houver (ver `CONVENCOES` abaixo); (d) DUAS chamadas
   INDEPENDENTES da API concordam no valor (revisão cruzada aprovada pelo usuário em 04/12/2026).
   Qualquer uma dessas falhar: o campo fica de fora (nunca um valor aproximado).

2. Convenções fixas (aprovadas pelo usuário em 04/12/2026, nunca perguntadas de novo a partir
   daqui - exatamente como pedido: "grava como regra permanente, só trava se o RI do banco novo
   não tiver claramente essa linha"):
     - Patrimônio líquido = SEMPRE "Atribuído aos Acionistas/Sócios Controladores" (ou o
       equivalente em inglês, "attributable to controlling shareholders"/"equity holders of the
       parent"). Nunca o total com participação de não controladores.
     - PDD = só quando o próprio documento usa um nome já conhecido de PDD em português
       ("PDD", "Provisão para Devedores Dudosos/de Liquidação Dudosa", "Despesa de Provisão para
       Créditos de Liquidação Dudosa/Perdas Esperadas"). Um termo em inglês sem equivalência
       explícita no documento (ex.: "Expected Loss Expenses" isolado, caso do ITUB4) NUNCA conta
       como PDD - fica vazio.
     - Dividendo por ação: só um valor EXPLICITAMENTE por ação no documento (padrão "por ação"/
       "per share" perto do número). Valor agregado em R$ milhões/bilhões sem a divisão por ação
       feita pelo próprio documento não conta.

3. Dado que falta (RI não confirma, revisão cruzada discorda, convenção não bate): o campo
   simplesmente não entra no resultado - nunca "Dados indisponíveis" nem 0 (regra geral do app,
   CLAUDE.md 2.3).
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
import time
from pathlib import Path

from utils.banco import INDICADORES
from utils.fetch_guidance import MODELO, _baixar_pdf, _so_letras_numeros, _texto_pdf, cnpj_do_ticker, documentos_cvm

log = logging.getLogger("fetch_banco")

ARQ_BANCO = Path(__file__).parent / "banco.json"
ARQ_BIBLIOTECA = Path(__file__).parent / "biblioteca.json"
ARQ_CONTABIL_CONFIG = Path(__file__).parent / "contabil_br_config.json"
ARQ_CONTABIL = Path(__file__).parent / "contabil_br.json"
ARQ_DADOS_FIXOS = Path(__file__).parent / "dados_fixos.json"

TICKER_B3 = re.compile(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}")
PERIODO_RE = re.compile(r"^\d[TQ]\d{2}$")

# campo -> (rótulo pro prompt, chave do indicador em utils.banco.INDICADORES ou None se não é
# indicador do bloco Banco, validador de convenção ou None)
_RE_CONTROLADORES = re.compile(
    r"controlad(or|ora)|controlling\s+shareholders?|equity\s+holders?\s+of\s+the\s+parent", re.I)
_RE_PDD = re.compile(
    r"\bpdd\b|provis[ãa]o\s+para\s+(devedores\s+dudosos|cr[ée]ditos\s+de\s+liquida[çc][ãa]o\s+dudosa|"
    r"perdas\s+esperadas)|despesa\s+de\s+pdd", re.I)
_RE_POR_ACAO = re.compile(r"por\s+a[çc][ãa]o|per\s+share", re.I)


def _valida_patrimonio(trecho: str) -> bool:
    return bool(_RE_CONTROLADORES.search(trecho or ""))


def _valida_pdd(trecho: str) -> bool:
    return bool(_RE_PDD.search(trecho or ""))


def _valida_dividendo_por_acao(trecho: str) -> bool:
    return bool(_RE_POR_ACAO.search(trecho or ""))


CONVENCOES = {
    "patrimonio_liquido": _valida_patrimonio,
    "pdd": _valida_pdd,
    "dividendo_por_acao": _valida_dividendo_por_acao,
}

# campo -> rótulo usado no prompt pedido à API
CAMPOS = {
    "periodo": "Trimestre a que este documento se refere, no formato NT AA (ex.: 3T26)",
    "lucro_contabil": "Lucro líquido CONTÁBIL do trimestre (base contábil, nunca ajustado/recorrente), em R$",
    "linha_lucro": "Nome EXATO da linha/rótulo usado no documento para esse lucro contábil",
    "acoes_total": "Número TOTAL de ações em circulação (todas as espécies, sem free float nem tesouraria)",
    "patrimonio_liquido": "Patrimônio líquido ATRIBUÍDO AOS ACIONISTAS/SÓCIOS CONTROLADORES (nunca o total "
                          "com não controladores), em R$, do fim do trimestre",
    "dividendo_por_acao": "Dividendo/JCP (após IR) declarado no trimestre, em R$ POR AÇÃO (nunca o agregado)",
    "roe": "ROE recorrente/gerencial anualizado, em % (o mesmo conceito já usado para outros bancos do app)",
    "inadimplencia_90d": "Índice de inadimplência acima de 90 dias (carteira total), em %",
    "pdd": "Despesa de PDD / Provisão para Devedores Dudosos do trimestre, em R$ "
          "(só se o documento usar esse nome ou equivalente já conhecido - nunca um termo novo sem "
          "ligação explícita com PDD)",
    "custo_credito": "Custo do crédito (ou índice equivalente), em % ou R$ como o documento apresentar",
    "indice_cobertura": "Índice de cobertura (provisão / carteira vencida 90 dias), em %",
    "carteira_credito": "Carteira de crédito total, em R$",
    "margem_financeira": "Margem financeira (gerencial ou com clientes), em R$",
    "basileia": "Índice de Basileia, em %",
    "capital_principal": "Capital Principal (CET1), em %",
}

_ESQUEMA_BANCO = {
    "type": "object",
    "properties": {
        campo: {
            "type": "object",
            "properties": {
                "valor": {"type": "string"},
                "trecho": {"type": "string"},
                "pagina": {"type": "string"},
            },
            "required": ["valor", "trecho", "pagina"],
            "additionalProperties": False,
        }
        for campo in CAMPOS
    },
    "required": list(CAMPOS),
    "additionalProperties": False,
}

INSTRUCAO = """Você está lendo um documento oficial (release de resultados / relatório de análise
econômica e financeira) de um banco brasileiro, entregue à CVM. Ticker: {ticker}.

Para CADA campo abaixo, devolva um objeto {{"valor": "...", "trecho": "...", "pagina": "p. N"}} com
o trecho LITERAL (copiado, não parafraseado) de onde você tirou o valor, e a página do documento -
ou {{"valor": "", "trecho": "", "pagina": ""}} (as 3 strings vazias) se esse campo não aparece
claramente no documento (NUNCA estime, NUNCA calcule por conta própria, NUNCA use o valor de outro
trimestre/outro banco).

Campos:
{lista}

Regras que você tem de seguir à risca:
- "patrimonio_liquido": SÓ conta se o trecho citar explicitamente que é atribuído aos acionistas/
  sócios CONTROLADORES (ignorando participação de não controladores). Total sem essa distinção não
  conta - devolva as 3 strings vazias.
- "pdd": SÓ conta se o documento usar um nome já reconhecido de PDD ("PDD", "Provisão para
  Devedores Dudosos/de Liquidação Dudosa", "Despesa de Provisão para Créditos de Liquidação
  Dudosa/Perdas Esperadas"). Um termo diferente, mesmo que pareça parecido, não conta - devolva
  as 3 strings vazias.
- "dividendo_por_acao": SÓ conta se o valor for explicitamente POR AÇÃO no documento (procure
  "por ação"/"per share" perto do número). Valor agregado em milhões/bilhões sem essa divisão não
  conta - devolva as 3 strings vazias.
- Todo "valor" numérico vem em unidade ABSOLUTA (R$, não "R$ bi"/"R$ mi" - converta: ex. "R$ 1,2
  bilhão" -> 1200000000).
- "valor" é SEMPRE uma string. Para campo numérico, devolva só o número em formato decimal simples,
  ponto como separador decimal, sem separador de milhar e sem "R$"/"%" (ex.: "1200000000",
  "15.3"). Para "periodo" e "linha_lucro", "valor" é o texto em si.
"""


def _instrucao(ticker: str) -> str:
    lista = "\n".join(f"- {campo}: {rotulo}" for campo, rotulo in CAMPOS.items())
    return INSTRUCAO.format(ticker=ticker, lista=lista)


def _confere_trecho(trecho: str, texto: str) -> bool:
    pedaco = _so_letras_numeros(trecho or "")[:80]
    return len(pedaco) >= 15 and pedaco in _so_letras_numeros(texto)


_CAMPOS_TEXTO = {"periodo", "linha_lucro"}


def _para_valor(campo: str, bruto):
    """"valor" chega como string da API (schema sem union em cima do número, por causa do limite
    de parâmetros com union/anyOf). Campos numéricos viram float; "periodo"/"linha_lucro" ficam
    texto. Valor não numérico num campo numérico é descartado (devolve None)."""
    if campo in _CAMPOS_TEXTO:
        return str(bruto)
    if isinstance(bruto, (int, float)):
        return float(bruto)
    try:
        return float(str(bruto).strip())
    except (TypeError, ValueError):
        return None


def _chamar_claude(conteudo: list[dict], chamar=None, *, esquema: dict | None = None, modelo: str = MODELO, max_tokens: int = 8000):
    if chamar is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            log.info("  sem ANTHROPIC_API_KEY: robô de banco automático desligado")
            return None
        import anthropic

        client = anthropic.Anthropic()

        def chamar(c):
            try:
                resposta = client.beta.messages.create(
                    model=modelo, max_tokens=max_tokens,
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                    output_config={"format": {"type": "json_schema", "schema": esquema or _ESQUEMA_BANCO}},
                    messages=[{"role": "user", "content": c}],
                )
            except Exception as e:  # noqa: BLE001
                log.error("  API do Claude falhou (banco automático): %s: %s", e.__class__.__name__, e)
                return None
            if resposta.stop_reason in ("refusal", "max_tokens", "schema_enforcement_failed"):
                log.error("  API do Claude não concluiu a leitura do banco (%s)", resposta.stop_reason)
                return None
            return next((b.text for b in resposta.content if b.type == "text"), "")
    return chamar(conteudo)


def extrair_campos_banco(pdf: bytes, texto: str, ticker: str, *, chamar=None) -> dict | None:
    """1 passagem: pede à API os campos de `CAMPOS`, confirma trecho no documento e aplica as
    convenções fixas. Campo que não passar numa das duas checagens vira None. Devolve
    {campo: {"valor","trecho","pagina"} | None} ou None se a API não respondeu nada aproveitável."""
    conteudo = []
    if pdf and pdf.lstrip().startswith(b"%PDF") and len(pdf) < 30 * 1024 * 1024:
        import base64
        conteudo.append({"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(pdf).decode()}})
    else:
        conteudo.append({"type": "text", "text": texto[:400_000]})
    conteudo.append({"type": "text", "text": _instrucao(ticker)})
    bruto = _chamar_claude(conteudo, chamar)
    if not bruto:
        return None
    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        log.error("  resposta fora do formato (banco automático)")
        return None
    resultado = {}
    for campo in CAMPOS:
        item = dados.get(campo)
        if not isinstance(item, dict) or not item.get("valor"):
            resultado[campo] = None
            continue
        trecho = item.get("trecho", "")
        if not _confere_trecho(trecho, texto):
            log.info("  %s: trecho não encontrado no documento, descartado", campo)
            resultado[campo] = None
            continue
        validador = CONVENCOES.get(campo)
        if validador and not validador(trecho):
            log.info("  %s: não bate com a convenção fixa, descartado", campo)
            resultado[campo] = None
            continue
        valor = _para_valor(campo, item["valor"])
        if valor is None:
            log.info("  %s: valor não numérico, descartado", campo)
            resultado[campo] = None
            continue
        resultado[campo] = {"valor": valor, "trecho": trecho, "pagina": item.get("pagina") or ""}
    return resultado


def _concordam(a, b) -> bool:
    if a is None or b is None:
        return False
    va, vb = a.get("valor"), b.get("valor")
    if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
        if va == 0:
            return vb == 0
        return abs(va - vb) <= 0.005 * abs(va)
    return str(va).strip().lower() == str(vb).strip().lower()


def extrair_campos_banco_revisado(pdf: bytes, texto: str, ticker: str, *, chamar=None) -> dict:
    """Revisão cruzada (aprovada pelo usuário em 04/12/2026): 2 chamadas INDEPENDENTES; só mantém
    um campo se as duas concordarem (tolerância de 0,5% em número). Discordância, ou qualquer uma
    das duas vir vazia: campo fica None, mas o resto segue normalmente."""
    passo1 = extrair_campos_banco(pdf, texto, ticker, chamar=chamar) or {}
    passo2 = extrair_campos_banco(pdf, texto, ticker, chamar=chamar) or {}
    final = {}
    for campo in CAMPOS:
        a, b = passo1.get(campo), passo2.get(campo)
        if _concordam(a, b):
            final[campo] = a
        else:
            if a is not None or b is not None:
                log.info("  %s: as 2 passagens discordaram (%r vs %r), descartado", campo, a, b)
            final[campo] = None
    return final


_RE_TIPO_RELEASE = re.compile(r"press-?release|release\s+de\s+resultados|informe\s+de\s+resultados", re.I)
_RE_TIPO_INGLES = re.compile(r"ingl[êe]s|english", re.I)


def _prioridade_doc(d: dict) -> tuple[int, int]:
    """Quanto MENOR, melhor. Release de resultados (narrativo, texto corrido) antes de apresentação
    a analistas (slide, menos texto); português antes de inglês."""
    alvo = f"{d.get('tipo', '')} {d.get('assunto', '')}"
    return (0 if _RE_TIPO_RELEASE.search(alvo) else 1, 1 if _RE_TIPO_INGLES.search(alvo) else 0)


_RE_TRIMESTRE_DOC = re.compile(r"\b([1-4][TQ]\d{2})\b", re.I)


def _trimestre_do_doc(d: dict) -> str | None:
    """Trimestre (ex. "3T26") que o documento cobre, lido do próprio assunto/tipo - nunca da data
    de entrega (a mesma data serve pra 4 documentos variantes do MESMO trimestre; e o mesmo
    trimestre pode ter mais de uma data, ex. reapresentação/correção). Normaliza "Q" (documento em
    inglês, ex. "2Q26") pra "T" (achado em 04/12/2026 com SANB11: "Release de Resultados 2T26" e
    "Earnings_Release 2Q26" são o MESMO trimestre e tinham virado 2 grupos diferentes)."""
    m = _RE_TRIMESTRE_DOC.search(f"{d.get('assunto', '')} {d.get('tipo', '')}")
    return m.group(1).upper().replace("Q", "T") if m else None


def _escolher_documentos_por_trimestre(docs: list[dict], max_trimestres: int) -> list[dict]:
    """Percorre `docs` (já do mais novo pro mais antigo) e escolhe só 1 documento por TRIMESTRE
    (achado em 04/12/2026 com SANB11: apresentação PT, apresentação EN, release PT e release EN do
    MESMO trimestre - sem isso, os primeiros documentos podiam ser 4 versões do mesmo trimestre e
    o robô nunca chegava nos trimestres mais antigos). Documento sem trimestre identificável no
    assunto/tipo é ignorado (nunca arrisca juntar 2 trimestres diferentes num só). Entre variantes
    do MESMO trimestre, fica com a de maior prioridade (`_prioridade_doc`: release em português
    primeiro). Para de procurar assim que tiver `max_trimestres` trimestres DIFERENTES - não
    processa a lista inteira."""
    escolhidos: dict[str, dict] = {}
    ordem: list[str] = []
    for d in docs:
        trimestre = _trimestre_do_doc(d)
        if not trimestre:
            continue
        if trimestre not in escolhidos:
            if len(ordem) >= max_trimestres:
                break  # já achamos os trimestres pedidos; este é de um trimestre novo, além deles
            ordem.append(trimestre)
            escolhidos[trimestre] = d
        elif _prioridade_doc(d) < _prioridade_doc(escolhidos[trimestre]):
            escolhidos[trimestre] = d
    return [escolhidos[t] for t in ordem]


def _baixar_com_retry(link: str, baixar_fn, *, tentativas: int = 3, espera: float = 1.5, dormir=time.sleep) -> bytes:
    """A CVM às vezes devolve uma página de erro HTML no lugar do PDF numa tentativa isolada
    (achado em 04/12/2026 com SANB11: o MESMO link funcionou numa chamada e falhou na seguinte,
    poucos segundos depois) - `baixar_fn` (`_baixar_pdf`) já trata HTML como falha (levanta
    ValueError), nunca como documento válido; aqui só tenta de novo antes de desistir do
    documento, até `tentativas` vezes."""
    erro = None
    for tentativa in range(tentativas):
        try:
            return baixar_fn(link)
        except Exception as e:  # noqa: BLE001
            erro = e
            if tentativa < tentativas - 1:
                dormir(espera)
    raise erro


def localizar_releases_br(ticker: str, hoje: dt.date, *, cnpj: str | None = None, max_docs: int = 4,
                          documentos_fn=documentos_cvm, baixar_fn=_baixar_pdf, texto_fn=_texto_pdf,
                          dormir=time.sleep) -> list[dict]:
    """Até `max_docs` TRIMESTRES diferentes (ver `_escolher_documentos_por_trimestre`) de
    releases/relatórios de resultado da empresa na CVM (IPE), com PDF e texto já baixados (com
    retry de 3 tentativas, ver `_baixar_com_retry`). `cnpj` pode vir pronto (evita rebuscar); senão
    é descoberto por `cnpj_do_ticker`."""
    if cnpj is None:
        achado = cnpj_do_ticker(ticker, hoje)
        if not achado:
            log.warning("banco automático: CNPJ de %s não encontrado na CVM", ticker)
            return []
        cnpj = achado[0]
    docs = _escolher_documentos_por_trimestre(documentos_fn(cnpj, hoje), max_docs)
    resultado = []
    for d in docs:
        try:
            pdf = _baixar_com_retry(d["link"], baixar_fn, dormir=dormir)
            texto = texto_fn(pdf)
        except Exception as e:  # noqa: BLE001
            log.warning("banco automático: não consegui ler %s (%s: %s)", d["link"], e.__class__.__name__, e)
            continue
        if texto:
            resultado.append({**d, "pdf": pdf, "texto": texto})
    return resultado


def montar_banco_automatico(ticker: str, hoje: dt.date, *, chamar=None, localizar=None) -> dict | None:
    """Monta as 5 entradas (banco.json, biblioteca.json, contabil_br_config.json, contabil_br.json,
    dados_fixos.json) a partir dos releases oficiais da CVM, com revisão cruzada campo a campo.
    Devolve None se não achou nenhum documento ou nenhum campo confirmado; senão devolve
    {"trimestres": {periodo: campos}, "resumo": {"preenchidos": [...], "vazios": [...]}}."""
    if not TICKER_B3.fullmatch(ticker):
        return None
    releases = (localizar or localizar_releases_br)(ticker, hoje)
    if not releases:
        return None
    por_periodo: dict[str, dict] = {}
    for doc in releases:
        campos = extrair_campos_banco_revisado(doc["pdf"], doc["texto"], ticker, chamar=chamar)
        periodo = campos.get("periodo")
        periodo_valor = periodo["valor"] if periodo else None
        if not periodo_valor or not PERIODO_RE.match(str(periodo_valor)):
            continue
        if periodo_valor in por_periodo:  # já temos esse trimestre de um doc mais novo
            continue
        campos["_link"], campos["_data"] = doc["link"], doc.get("data", "")
        por_periodo[periodo_valor] = campos
        if len(por_periodo) >= 4:
            break
    if not por_periodo:
        return None
    preenchidos = sorted({c for campos in por_periodo.values() for c, v in campos.items()
                         if v is not None and not c.startswith("_") and c != "periodo"})
    vazios = sorted(set(CAMPOS) - {"periodo"} - set(preenchidos))
    return {"trimestres": por_periodo, "resumo": {"preenchidos": preenchidos, "vazios": vazios}}


def _ordenar_periodos(periodos: list[str]) -> list[str]:
    """Mais antigo para o mais novo, assumindo 'NTAA' (ex. 4T25 < 1T26 < 2T26 < 3T26)."""
    def chave(p: str) -> tuple[int, int]:
        n, aa = int(p[0]), int(p[2:])
        return (aa, n)
    return sorted(periodos, key=chave)


def gravar_banco_automatico(ticker: str, resultado: dict, hoje: dt.date, *,
                            arq_banco=ARQ_BANCO, arq_biblioteca=ARQ_BIBLIOTECA,
                            arq_contabil_config=ARQ_CONTABIL_CONFIG, arq_contabil=ARQ_CONTABIL,
                            arq_dados_fixos=ARQ_DADOS_FIXOS) -> bool:
    """Grava o resultado de `montar_banco_automatico` nos 5 arquivos, no mesmo formato já usado
    para BBAS3/BBDC4/ITUB4, sem apagar nenhum outro ticker. Devolve True se escreveu algo."""
    periodos = _ordenar_periodos(list(resultado["trimestres"]))
    if not periodos:
        return False
    mais_novo = resultado["trimestres"][periodos[-1]]
    escreveu = False

    def _ler(caminho):
        return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}

    def _gravar(caminho, dados):
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # contabil_br_config.json + contabil_br.json (lucro contábil trimestral)
    lucros = [(p, resultado["trimestres"][p].get("lucro_contabil")) for p in periodos]
    lucros_ok = [(p, c) for p, c in lucros if c]
    if lucros_ok:
        linha = mais_novo.get("linha_lucro", {}).get("valor") if mais_novo.get("linha_lucro") else None
        config = _ler(arq_contabil_config)
        config[ticker] = {k: v for k, v in {
            "linha": linha, "fonte": f"CVM (IPE), release oficial, linha \"{linha}\"" if linha else None,
        }.items() if v is not None}
        _gravar(arq_contabil_config, config)

        contabil = _ler(arq_contabil)
        acoes_item = mais_novo.get("acoes_total")
        completo = len(lucros_ok) == 4
        entrada = {
            "status": "ok" if completo else "aguardando_confirmacao",
            "base": "contábil",
            "lucro_12m": sum(c["valor"] for _, c in lucros_ok) if completo else None,
            "acoes": acoes_item["valor"] if acoes_item else contabil.get(ticker, {}).get("acoes"),
            "lpa_12m": None,
            "trimestres": [{"tri": p, "lucro": c["valor"], "fonte": linha or "CVM (IPE)",
                            "url": resultado["trimestres"][p]["_link"]} for p, c in lucros_ok],
            "fonte": f"CVM (IPE), release oficial, linha \"{linha}\"" if linha else "CVM (IPE)",
        }
        if completo and entrada["acoes"]:
            entrada["lpa_12m"] = round(entrada["lucro_12m"] / entrada["acoes"], 4)
        contabil[ticker] = entrada
        _gravar(arq_contabil, contabil)
        escreveu = True

    # dados_fixos.json
    patrimonios = [(p, resultado["trimestres"][p].get("patrimonio_liquido")) for p in periodos]
    patrimonios_ok = [(p, v) for p, v in patrimonios if v]
    dividendos = [(p, resultado["trimestres"][p].get("dividendo_por_acao")) for p in periodos]
    dividendos_ok = [(p, v) for p, v in dividendos if v]
    if patrimonios_ok or lucros_ok:
        fixos = _ler(arq_dados_fixos)
        entrada = fixos.get(ticker, {})
        entrada.setdefault("tipo_acao", "Total (contabil_br.json)")
        entrada.setdefault("fator_adr", 1)
        entrada.setdefault("moeda_resultado", "BRL")
        entrada["fonte_oficial"] = "CVM (IPE), releases oficiais - robô automático de banco (04/12/2026)"
        entrada["data_ultimo_balanco"] = f"{hoje:%d/%m/%Y}"
        if mais_novo.get("acoes_total"):
            entrada["acoes_total"] = mais_novo["acoes_total"]["valor"]
        if lucros_ok and len(lucros_ok) == 4:
            entrada["lucro_12m"] = sum(c["valor"] for _, c in lucros_ok)
        if dividendos_ok and len(dividendos_ok) == 4:
            entrada["dividendo_12m"] = round(sum(c["valor"] for _, c in dividendos_ok), 4)
            entrada["dividendo_motivo"] = None
        else:
            entrada["dividendo_12m"] = None
            entrada["dividendo_motivo"] = "Sem valor por ação confirmado nos 4 trimestres (robô automático)"
        if patrimonios_ok:
            entrada["patrimonio_liquido"] = patrimonios_ok[-1][1]["valor"]
            entrada["patrimonio_motivo"] = None
            entrada["patrimonio_trimestres"] = [{"trimestre": p, "valor": v["valor"]} for p, v in patrimonios_ok]
        entrada["trimestres"] = [{"tri": p, "lucro": c["valor"], "url": resultado["trimestres"][p]["_link"],
                                  **({"dividendo": dict(dividendos_ok).get(p)["valor"]}
                                     if dict(dividendos_ok).get(p) else {})}
                                 for p, c in lucros_ok]
        fixos[ticker] = entrada
        _gravar(arq_dados_fixos, fixos)
        escreveu = True

    # banco.json (snapshot do trimestre mais recente, por indicador)
    indicadores_map = {
        "inadimplencia_90d": "%", "pdd": "R$", "custo_credito": "%", "indice_cobertura": "%",
        "carteira_credito": "R$", "margem_financeira": "R$", "basileia": "%", "capital_principal": "%",
    }
    linhas_banco = {k: mais_novo[k] for k in indicadores_map if mais_novo.get(k)}
    if linhas_banco:
        banco = _ler(arq_banco)
        entrada = banco.get(ticker, {})
        bloco = {k: {"valor": v["valor"], "unidade": indicadores_map[k], "periodo": periodos[-1],
                     "fonte": f"CVM (IPE), release oficial ({v.get('pagina') or 'sem página'})",
                     "link": mais_novo["_link"], "pagina": v.get("pagina") or ""}
                for k, v in linhas_banco.items()}
        entrada.update(bloco)
        banco[ticker] = entrada
        _gravar(arq_banco, banco)
        escreveu = True

    # biblioteca.json (série trimestral: inadimplência, lucro, ROE, dividendo por ação)
    series = {
        "banco_inadimplencia_90d": "inadimplencia_90d",
        "banco_lucro_trimestral": "lucro_contabil",
        "banco_roe": "roe",
        "banco_dividendo_por_acao": "dividendo_por_acao",
    }
    biblioteca = _ler(arq_biblioteca)
    entrada_bib = biblioteca.get(ticker, {})
    agora = f"{dt.datetime.now(dt.timezone.utc):%d/%m/%Y %H:%M}"
    for chave_bib, campo in series.items():
        serie = {p: {"fonte": f"CVM (IPE), release oficial, trimestre {p}",
                     "link": resultado["trimestres"][p]["_link"],
                     "pagina": resultado["trimestres"][p][campo].get("pagina") or "",
                     "valor": resultado["trimestres"][p][campo]["valor"]}
                for p in periodos if resultado["trimestres"][p].get(campo)}
        if not serie:
            continue
        entrada_bib[chave_bib] = {
            "data_hora": agora,
            "fonte": f"CVM (IPE), releases oficiais ({'/'.join(serie)}) - robô automático",
            "link": next(iter(serie.values()))["link"], "pagina": next(iter(serie.values()))["pagina"],
            "valor": {"periodoAtual": periodos[-1], "serie": serie},
        }
    if entrada_bib:
        biblioteca[ticker] = entrada_bib
        _gravar(arq_biblioteca, biblioteca)
        escreveu = True

    return escreveu


def ja_tem_banco(ticker: str, *, arq_banco=ARQ_BANCO) -> bool:
    """True se `ticker` já tem pelo menos 1 indicador em banco.json - trava pedida pelo usuário em
    04/12/2026 ("não reprocessar / não duplicar ticker que já foi validado")."""
    banco = json.loads(arq_banco.read_text(encoding="utf-8")) if arq_banco.exists() else {}
    entrada = banco.get(ticker.upper())
    return bool(entrada) and any(k in entrada for k, _ in INDICADORES)


ARQUIVOS_BANCO = ["utils/banco.json", "utils/biblioteca.json", "utils/contabil_br_config.json",
                 "utils/contabil_br.json", "utils/dados_fixos.json"]
_RAIZ = Path(__file__).parent.parent


def _git(cmd: list[str], *, executar=None, env=None, **kw):
    import subprocess
    return (executar or subprocess.run)(["git", *cmd], cwd=_RAIZ, check=True, env=env, **kw)


def _branch_atual(*, executar=None) -> str:
    import subprocess
    r = (executar or subprocess.run)(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=_RAIZ,
                                      check=True, capture_output=True, text=True)
    return r.stdout.strip()


def criar_branch_banco(ticker: str, hoje: dt.date, *, executar=None) -> str:
    """Cria (ou recria) a branch `banco/<ticker>-auto-<data>` a partir do `origin/main` ATUAL e já
    entra nela - tem de ser chamado ANTES de gravar qualquer arquivo (senão o checkout desfaz as
    mudanças locais ainda não commitadas). Devolve o nome da branch."""
    branch = f"banco/{ticker.lower()}-auto-{hoje:%Y%m%d}"
    _git(["config", "user.name", "fintai-bot"], executar=executar)
    _git(["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], executar=executar)
    _git(["fetch", "origin", "main"], executar=executar)
    _git(["checkout", "-B", branch, "origin/main"], executar=executar)
    return branch


def voltar_para_main(*, executar=None) -> None:
    """Sempre chamado no fim (sucesso ou erro) pra devolver o checkout em `main`, senão os passos
    seguintes do mesmo job (ex.: PR da lista de tickers) ficariam rodando
    em cima da branch de banco por engano."""
    import subprocess
    try:
        _git(["checkout", "main"], executar=executar)
    except subprocess.CalledProcessError:
        log.warning("banco automático: não consegui voltar para main depois do PR de banco")


def abrir_pr_banco(ticker: str, branch: str, resumo: dict, hoje: dt.date, *, token: str | None = None,
                   repo: str = "imoveispalmassc-wq/fintai", executar=None) -> str | None:
    """Commita só os 5 arquivos de banco na `branch` (já criada por `criar_branch_banco`), empurra e
    abre o PR via `gh api` (mesmo padrão já usado manualmente nesta sessão para os PRs #120/#121 -
    `gh pr create` falha em alguns ambientes, `gh api repos/.../pulls` funciona sempre). Devolve a
    URL do PR, ou None se não havia nada pra comitar. NUNCA mergeia."""
    import subprocess
    token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        log.warning("banco automático: sem GITHUB_TOKEN/GH_TOKEN, não consigo abrir PR de %s", ticker)
        return None
    status = (executar or subprocess.run)(["git", "status", "--porcelain", *ARQUIVOS_BANCO], cwd=_RAIZ,
                                          capture_output=True, text=True, check=True)
    if not status.stdout.strip():
        return None
    env = {**os.environ, "GH_TOKEN": token}
    preenchidos = ", ".join(resumo.get("preenchidos", [])) or "nenhum"
    vazios = ", ".join(resumo.get("vazios", [])) or "nenhum"
    corpo = (f"Preenchimento automático de **{ticker}** (banco), robô da fila pública - "
            f"{hoje:%d/%m/%Y}.\n\nFonte: documentos oficiais da CVM (releases/relatórios de "
            f"análise econômica e financeira), com revisão cruzada (2 passagens independentes da "
            f"API do Claude, só grava quando concordam e o trecho é confirmado no documento).\n\n"
            f"**Preenchido**: {preenchidos}\n\n**Deixado vazio** (sem fonte oficial confirmada ou "
            f"convenção não bateu, nunca inventado): {vazios}\n\n"
            "Revisar antes de mergear - este PR não é auto-aprovado, sempre aberto como DRAFT "
            "(modo ausência, CLAUDE.md 6.3).\n\n"
            "**Relatório**\n"
            f"- Mudou: {preenchidos}\n"
            "- Fonte: CVM (IPE) - link e página por campo no diff de cada arquivo\n"
            f"- Não mudou: nenhum outro ticker/arquivo além dos 5 arquivos de banco ({ticker})\n"
            "- Testes: ver o status check \"Revisão (gate de merge - modo ausência)\" deste PR\n"
            "- Conflito: ver o indicador de mergeable deste PR no GitHub\n\n"
            "🤖 Generated with [Claude Code](https://claude.com/claude-code)")
    _git(["add", *ARQUIVOS_BANCO], executar=executar)
    _git(["commit", "-m", f"Banco automático: preenche dados oficiais de {ticker}"], executar=executar)
    _git(["push", "-f", "-u", "origin", branch], executar=executar, env=env)
    criado = (executar or subprocess.run)(
        ["gh", "api", f"repos/{repo}/pulls", "-f", f"title=Banco automático: {ticker}", "-f", f"head={branch}",
         "-f", "base=main", "-f", f"body={corpo}", "-F", "draft=true"],
        cwd=_RAIZ, check=True, capture_output=True, text=True, env=env)
    try:
        return json.loads(criado.stdout).get("html_url")
    except (json.JSONDecodeError, AttributeError):
        return None


def banco_fn_real(ticker: str, hoje: dt.date, *, token: str | None = None) -> dict | None:
    """Implementação real de `banco_fn` pra passar a `utils.fetch_guidance.processar_fila`
    (workflow da fila, nunca os testes nem uma chamada manual sem querer essa automação).

    Cria a branch de banco ANTES de gravar qualquer arquivo (senão o checkout desfaz as mudanças),
    e sempre volta pra `main` no final (`finally`), pra não deixar o checkout do job na branch
    errada pros passos seguintes (ex.: o PR da lista de tickers)."""
    import yfinance as yf
    from utils.banco import eh_banco

    if not TICKER_B3.fullmatch(ticker):
        return None
    try:
        info = yf.Ticker(f"{ticker}.SA").info
    except Exception as e:  # noqa: BLE001
        return {"motivo": f"não consegui confirmar o setor no Yahoo ({e.__class__.__name__})"}
    if not eh_banco(info):
        return None
    # moeda estrangeira (05/12/2026, BDR Nubank/ROXO34): banco/fintech sediado fora do Brasil,
    # cotado em R$ mas reportando em moeda diferente - nunca passa pelo caminho CVM/R$ abaixo
    # (misturaria moeda sem dizer, CLAUDE.md 2.1). Delega pro robô dedicado, que grava só em
    # utils/dados_usd.json/utils/banco_usd.json.
    import utils.fetch_banco_usd as fb_usd

    if fb_usd.eh_banco_moeda_estrangeira(info):
        return fb_usd.banco_fn_usd_real(ticker, hoje, info=info, token=token)
    if ja_tem_banco(ticker):
        log.info("banco automático: %s já tem dados de banco, não reprocesso", ticker)
        return None
    resultado = montar_banco_automatico(ticker, hoje)
    if not resultado:
        return {"motivo": "não achei nenhum campo confirmado nos documentos oficiais da CVM"}
    branch = criar_branch_banco(ticker, hoje)
    try:
        if not gravar_banco_automatico(ticker, resultado, hoje):
            return {"motivo": "achei dados, mas nenhum passou nas travas de convenção/revisão cruzada"}
        pr_url = abrir_pr_banco(ticker, branch, resultado["resumo"], hoje, token=token)
        if not pr_url:
            return {"motivo": "dados gravados, mas não consegui abrir o PR (ver log)"}
        return {"pr_url": pr_url, "resumo": resultado["resumo"]}
    finally:
        voltar_para_main()
