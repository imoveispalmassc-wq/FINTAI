"""Busca automática de guidance oficial (projeção de lucro) das empresas da B3 e dos EUA.

Roda todo dia pelo GitHub Actions (.github/workflows/update-guidance.yml):

    python -m utils.fetch_guidance outlook-trimestral
    python -m utils.fetch_guidance datas-oficiais --relatorio-datas datas_oficiais.md
    python -m utils.fetch_guidance planejar --saida plano.json
    python -m utils.fetch_guidance aplicar plano.json --tipo commit
    python -m utils.fetch_guidance aplicar plano.json --tipo pr --resumo pr.md
    python -m utils.fetch_guidance resumo --dias 7 --saida resumo.md     (toda sexta)

Fluxo por ticker (lista em utils/guidance_tickers.json):
1. Acha o CNPJ pelo ticker no cadastro aberto da CVM (FCA, valores mobiliários).
2. Lista os documentos entregues à CVM (IPE: fatos relevantes, comunicados, resultados), do mais
   novo para o mais antigo. São os mesmos documentos que a B3 e o RI da empresa divulgam.
3. Lê o PDF e procura a faixa de lucro líquido projetada:
   a) primeiro por padrões de texto (grátis);
   b) só se os padrões acharem a faixa mas sem confiança, pede à API do Claude (precisa da
      variável ANTHROPIC_API_KEY, guardada nos Secrets do GitHub). O trecho devolvido tem de
      existir no documento, senão o resultado é descartado.
4. Decide como publicar (AUTOMÁTICO COM PROTEÇÃO, função avaliar_travas):
   - "commit" (publica sozinho e abre um aviso "Guidance publicado") só se passar nas 4 travas:
     1) fonte é o comunicado oficial da empresa (documento entregue à CVM ou 8-K/6-K na SEC);
     2) a mesma faixa aparece em 2 lugares do documento (texto e tabela);
     3) o LPA projetado mudou no máximo 20% contra o guidance que está no app;
     4) o P/L resultante é positivo e não absurdo contra o P/L de 12 meses do Yahoo;
     e sem dúvida: projeção do ano certo e documento com até 120 dias.
   - "pr" (travado): falhou alguma trava ou ficou dúvida. Não grava no app: abre um pull request
     explicando o que travou, e só entra se você aprovar.
   - nada muda quando não acha guidance ou não tem confiança: só registra no log.
   Cada decisão vai para utils/guidance_log.json, de onde sai o resumo de sexta (comando resumo).

O resultado vai para utils/guidance_auto.json, que utils/override.py lê. Um cadastro manual em
override.py sempre ganha do automático.

Ações dos EUA (ticker sem número, ex.: ADM, HSIC): SEC EDGAR. O robô lista os 8-K (e 6-K de empresas
estrangeiras) com o comunicado de resultados anexo (Exhibit 99.1, o mesmo press release da empresa) e
procura a faixa de LPA projetado ("adjusted EPS of $5.50 to $5.80") e o dividendo trimestral.
A SEC exige e-mail de contato no User-Agent: vem só da variável SEC_CONTACT_EMAIL (Secret do GitHub),
nunca do código. Sem ela, os tickers dos EUA ficam de fora com aviso no log.
"""
from __future__ import annotations

import argparse
import base64
import csv
import datetime as dt
import hashlib
import io
import json
import logging
import os
import re
import time
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from utils import base_acoes, isolamento, lpa_por_classe, lucro_do_comunicado, pr_robo, trava_acoes

RAIZ = Path(__file__).resolve().parent.parent
ARQ_AUTO = RAIZ / "utils" / "guidance_auto.json"
ARQ_TICKERS = RAIZ / "utils" / "guidance_tickers.json"
ARQ_INICIAL = RAIZ / "utils" / "guidance_inicial.json"
ARQ_VISTOS = RAIZ / ".guidance_cache" / "vistos.json"   # persistido pelo cache do GitHub Actions

CVM = "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC"
CABECALHO = {"User-Agent": "fintai-guidance/1.0 (+https://github.com/imoveispalmassc-wq/fintai)"}
LIMITE_AUTO = 0.20           # trava 3: publica sozinho só com variação do LPA projetado de até 20%
PL_MAXIMO = 100              # trava 4: P/L acima disso é absurdo
PL_FATOR = 3                 # trava 4: P/L novo fora de 1/3 a 3x o P/L de 12 meses do Yahoo é absurdo
ARQ_LOG = RAIZ / "utils" / "guidance_log.json"
ARQ_NAO_VALIDADO = RAIZ / "utils" / "queue_nao_validado.json"   # tickers da fila pública que não validaram
FILA_MAX_POR_RUN = 15    # tickers novos processados por execução, para não estourar o tempo do Actions
ARQ_OUTLOOK_TRI = RAIZ / "utils" / "guidance_trimestral_eua.json"   # guidance trimestral, só informativo
IDADE_MAXIMA_DIAS = 120      # documento mais velho que isso (mais de um trimestre) vai para revisão
MAX_DOCUMENTOS = 6           # documentos lidos por ticker, do mais novo para o mais antigo
MODELO = "claude-opus-5-5"

log = logging.getLogger("guidance")


# ------------------------------------------------------------ texto e padrões (utils/guidance_padroes.py)
# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# utils.fetch_guidance (ou faz monkeypatch neles aqui) continua funcionando.
from utils.guidance_padroes import (  # noqa: E402,F401
    normalizar,
    sem_acento,
    numero_br,
    multiplicador,
    Extracao,
    RE_LUCRO,
    UNID,
    NUM,
    RE_FAIXA,
    RE_UNIDADE_SOLTA,
    RE_ANO,
    RE_ANO_SOLTO,
    RE_PAYOUT,
    RAIO_ANO_VIZINHANCA,
    _ano_unico,
    extrair_por_padroes,
)


# ------------------------------------------------------------ API do Claude (só quando os padrões falham)
ESQUEMA_CLAUDE = {
    "type": "object",
    "properties": {
        "tem_guidance": {"type": "boolean"},
        "ano": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "lucro_min": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "lucro_max": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "lpa_min": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "lpa_max": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "payout": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "trecho": {"type": "string"},
        "pagina": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "historico": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "lpa_min": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    "lpa_max": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    "lucro_min": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    "lucro_max": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    "ano": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                    "trecho_curto": {"type": "string"}
                },
                "required": ["lpa_min", "lpa_max", "lucro_min", "lucro_max", "ano", "trecho_curto"],
                "additionalProperties": False
            }
        }
    },
    "required": ["tem_guidance", "ano", "lucro_min", "lucro_max", "lpa_min", "lpa_max", "payout", "trecho", "pagina", "historico"],
    "additionalProperties": False,
}

INSTRUCAO_CLAUDE = """Você lê um documento oficial de uma empresa ({origem}) e extrai o guidance (projeção oficial da própria empresa) de LUCRO para o ano {ano}. Responda só com o JSON pedido.

REGRA DE OURO - HISTÓRICO ÚLTIMOS 4 / JANELA DESLIZANTE:
1. Você sempre devolve o histórico dos últimos 4 guidances em ordem cronológica.
2. Nunca reescreva o histórico antigo. Cada trimestre é um registro separado.
3. Quando entra 1 novo, sai o mais antigo. Só o ÚLTIMO registro é o guidance atual.
4. Os 3 anteriores servem SÓ para comparar se o pulo faz sentido.
   Ex: $7.50 -> $9.90 -> $10.65 = subida gradual = OK
   Ex: $8.00 -> $20.00 = pulo suspeito = NÃO CONFIRMAR
5. Se o documento traz "previously expected $7.50 to $7.80, now expects $9.90 to $10.65",
   então o histórico termina com [..., {{antigo: 7.50-7.80}}, {{novo: 9.90-10.65}}].
6. Se o documento só traz 1 guidance, devolva historico com 1 item só. Não invente os outros 3.

Regras:
- Use só o que está escrito no documento. Não estime, não calcule e não complete nada.
- Projeção de analistas, consenso de mercado ou resultado já realizado NÃO é guidance.
- Se houver projeção anterior e revisada, use a VIGENTE (a mais recente/revisada) como ÚLTIMO registro.
- lucro_min / lucro_max: lucro líquido projetado, na moeda do documento e em unidades por extenso
  (R$ 9 bilhões = 9000000000). Se a empresa projeta lucro por ação, use lpa_min / lpa_max (ex.: 5.50 e 5.80)
  e deixe lucro_min / lucro_max como null. Valor único: repita nos dois campos.
- payout: fração do lucro distribuída (30% = 0.30), só se o documento disser; senão null.
- trecho: copie EXATAMENTE, palavra por palavra, a frase ou linha de tabela de onde tirou a faixa ATUAL.
- pagina: número da página do PDF onde está o trecho (1 = primeira); null se não souber.
- historico: lista com até 4 itens. O último item TEM QUE SER igual ao guidance atual (lpa_min/lpa_max ou lucro_min/lucro_max).
- Sem guidance de lucro para {ano}: tem_guidance = false e todos os números null, historico = []."""


def _historico_txt(historico: list[dict]) -> str:
    """"LPA 7.50 a 7.80 (2026) -> LPA 9.90 a 10.65 (2026)", do mais antigo para o mais novo."""
    def item(h):
        if h.get("lpa_min") is not None:
            return f"LPA {h['lpa_min']:.2f} a {h['lpa_max']:.2f} ({h.get('ano')})"
        if h.get("lucro_min") is not None:
            return f"R$ {h['lucro_min'] / 1e9:.1f} a {h['lucro_max'] / 1e9:.1f} bi ({h.get('ano')})".replace(".", ",")
        return "?"
    return " -> ".join(item(h) for h in historico or [])


def _historico_bate_com_atual(historico: list[dict], a: float, b: float, campo: str) -> bool:
    """O último item do histórico devolvido pela API tem de ser o próprio guidance atual (mesma faixa);
    senão a API não seguiu a própria regra e a leitura não é confiável."""
    if not historico:
        return True                     # schema aceita 0 itens quando tem_guidance é novo/único; nada para conferir
    ultimo = historico[-1]
    x, y = ultimo.get(f"{campo}_min"), ultimo.get(f"{campo}_max")
    return x is not None and y is not None and abs(x - a) <= 0.01 * a and abs(y - b) <= 0.01 * b


def _so_letras_numeros(texto: str) -> str:
    return re.sub(r"[^a-z0-9]", "", sem_acento(texto))


def _confere(a: float, b: float, texto: str, trecho: str, faixas_do_documento) -> str | None:
    """Como a faixa devolvida pela API foi conferida no documento; None se não foi.

    1. A faixa é uma das que os padrões de texto acharam no próprio documento (mais forte).
    2. O trecho existe no documento, ignorando espaços, acentos e separadores de tabela."""
    for x, y in faixas_do_documento or []:
        if abs(x - a) <= 0.005 * a and abs(y - b) <= 0.005 * b:
            return "faixa encontrada no documento pelos padrões de texto"
    pedaco = _so_letras_numeros(trecho)[:80]
    if len(pedaco) >= 20 and pedaco in _so_letras_numeros(texto):
        return "trecho encontrado no documento"
    return None


class TetoPagoAtingido(Exception):
    """Ticker NOVO (lista ampliada) sem saldo de chamada paga nesta execução (utils/lotes.py): o ticker é
    interrompido ANTES da chamada e sem gravar o documento como visto - ele é lido no próximo lote."""


# definidos por planejar() a cada execução/ticker; None = sem teto (chamada direta, testes, fila pública)
_TETO_CLAUDE = None
_TICKER_NOVO = False


def _cobrar_chamada_paga() -> None:
    if _TETO_CLAUDE is None:
        return
    if not _TETO_CLAUDE.pode(_TICKER_NOVO):
        raise TetoPagoAtingido(f"teto de {_TETO_CLAUDE.maximo} chamada(s) paga(s) da execução atingido")
    _TETO_CLAUDE.usar()


def ler_com_claude(pdf: bytes | None, texto: str, ano_alvo: int, origem: str, chamar=None) -> dict | None:
    """2ª camada: pede à API do Claude o guidance em JSON (lucro_min, lucro_max, lpa_min, lpa_max, payout, trecho,
    pagina). A chave vem só de ANTHROPIC_API_KEY (Secret do GitHub) e nunca vai para o log.
    Devolve o JSON lido ou None (sem chave, erro da API, recusa ou sem guidance)."""
    if chamar is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            log.info("  sem ANTHROPIC_API_KEY: leitura pela API do Claude desligada")
            return None
        _cobrar_chamada_paga()
        import anthropic

        client = anthropic.Anthropic()

        def chamar(conteudo):
            try:
                resposta = client.beta.messages.create(
                    model=MODELO, max_tokens=16000,
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                    output_config={"format": {"type": "json_schema", "schema": ESQUEMA_CLAUDE}},
                    messages=[{"role": "user", "content": conteudo}],
                )
            except anthropic.APIStatusError as e:
                log.error("  API do Claude recusou a chamada (%s): %s", e.status_code, e.message)
                return None
            except anthropic.APIConnectionError:
                log.error("  API do Claude fora do alcance")
                return None
            if resposta.stop_reason in ("refusal", "max_tokens"):
                log.error("  API do Claude não concluiu a leitura (%s)", resposta.stop_reason)
                return None
            return next((b.text for b in resposta.content if b.type == "text"), "")
    conteudo = []
    if pdf and pdf.lstrip().startswith(b"%PDF") and len(pdf) < 30 * 1024 * 1024:
        conteudo.append({"type": "document", "source": {
            "type": "base64", "media_type": "application/pdf", "data": base64.standard_b64encode(pdf).decode()}})
    else:
        conteudo.append({"type": "text", "text": texto[:400_000]})
    conteudo.append({"type": "text", "text": INSTRUCAO_CLAUDE.format(ano=ano_alvo, origem=origem)})
    bruto = chamar(conteudo)
    if not bruto:
        return None
    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        log.error("  resposta da API do Claude fora do formato")
        return None
    if not dados.get("tem_guidance"):
        log.info("  API do Claude: documento sem guidance para %s", ano_alvo)
        return None
    return dados


def extrair_com_claude(pdf: bytes, texto: str, ano_alvo: int, faixas_do_documento=(), chamar=None) -> Extracao | None:
    """B3: faixa de LUCRO pela API do Claude, aceita só se conferida no documento."""
    dados = ler_com_claude(pdf, texto, ano_alvo, "brasileira, documento entregue à CVM", chamar)
    if not dados:
        return None
    a, b, trecho = dados.get("lucro_min"), dados.get("lucro_max"), normalizar(dados.get("trecho", ""))
    if not (a and b and 0 < a <= b <= a * 2):
        log.error("  API do Claude devolveu faixa de lucro inválida: %s a %s", a, b)
        return None
    historico = dados.get("historico") or []
    if not _historico_bate_com_atual(historico, a, b, "lucro"):
        log.error("  API do Claude: o último item do histórico não bate com a faixa atual devolvida "
                  "(%s): descartado", _historico_txt(historico))
        return None
    # a faixa tem de estar no documento: sem isso, o número pode ter sido inventado
    conferido = _confere(float(a), float(b), texto, trecho, faixas_do_documento)
    if not conferido:
        log.error("  API do Claude leu R$ %.1f a %.1f bi, mas a faixa não foi encontrada no documento: descartado",
                  a / 1e9, b / 1e9)
        return None
    log.info("  API do Claude leu R$ %.1f a %.1f bi (%s, página %s); histórico: %s", a / 1e9, b / 1e9,
             conferido, dados.get("pagina"), _historico_txt(historico) or "só a faixa atual")
    payout = dados.get("payout")
    motivos = [f"lido pela API do Claude ({conferido}, página {dados.get('pagina')}): precisa de revisão"]
    if len(historico) > 1:
        motivos.append(f"histórico devolvido pela API: {_historico_txt(historico)}")
    return Extracao(lucro_min=float(a), lucro_max=float(b),
                    payout=float(payout) if payout is not None and 0 < payout <= 1 else None,
                    ano=dados.get("ano"), trecho=trecho[:400], confianca="baixa", metodo="API do Claude",
                    motivos=motivos, candidatos=1, historico=historico)


def extrair_eps_com_claude(texto: str, ano_alvo: int, chamar=None) -> dict | None:
    """EUA: faixa de LPA pela API do Claude no press release; aceita só se o trecho estiver no documento."""
    dados = ler_com_claude(None, texto, ano_alvo, "dos EUA, press release no 8-K/6-K da SEC", chamar)
    if not dados:
        return None
    a, b, trecho = dados.get("lpa_min"), dados.get("lpa_max"), normalizar(dados.get("trecho", ""))
    if not (a and b and 0 < a <= b <= a * 2):
        log.error("  API do Claude devolveu faixa de LPA inválida: %s a %s", a, b)
        return None
    historico = dados.get("historico") or []
    if not _historico_bate_com_atual(historico, a, b, "lpa"):
        log.error("  API do Claude: o último item do histórico não bate com a faixa atual devolvida "
                  "(%s): descartado", _historico_txt(historico))
        return None
    pedaco = _so_letras_numeros(trecho)[:80]
    if len(pedaco) < 15 or pedaco not in _so_letras_numeros(texto):
        log.error("  API do Claude leu LPA %.2f a %.2f, mas o trecho não está no documento: descartado", a, b)
        return None
    log.info("  API do Claude leu LPA %.2f a %.2f (trecho conferido); histórico: %s", a, b,
             _historico_txt(historico) or "só a faixa atual")
    return {"lpa_min": float(a), "lpa_max": float(b), "ano": dados.get("ano") or ano_alvo, "trecho": trecho[:400],
            "pagina": dados.get("pagina"), "payout": dados.get("payout"), "historico": historico}


# ------------------------------------------------------------ CVM (dados abertos)
TIMEOUT_REDE = (10, 60)     # (conectar, ler) em segundos; host fora do ar não segura 60s por endereço e tentativa


def _pedir(url: str, headers: dict, **kw):
    """GET com o disjuntor da execução: host que não responde várias vezes seguidas é pulado no resto dela
    (utils/isolamento.py). Fora de uma execução do robô (app, testes) não há disjuntor."""
    import requests

    host = (urlparse(url).hostname or "").lower()
    disjuntor = None if _CACHE_EXECUCAO is None else _CACHE_EXECUCAO.setdefault(("disjuntor",), isolamento.Disjuntor())
    if disjuntor:
        disjuntor.checar(host)
    inicio = time.monotonic()
    try:
        r = requests.get(url, headers=headers, timeout=TIMEOUT_REDE, **kw)
    except (requests.Timeout, requests.ConnectionError) as e:
        if disjuntor:
            disjuntor.falhou(host, e.__class__.__name__)
        raise
    except isolamento._TempoEsgotado:
        # resposta a conta-gotas: o limite da etapa cortou este pedido. Só culpa a fonte se foi ela que gastou o tempo
        if disjuntor and time.monotonic() - inicio >= TIMEOUT_REDE[1]:
            disjuntor.falhou(host, "resposta não termina", definitivo=True)
        raise
    if disjuntor and r.status_code == 429:
        pedida = str(r.headers.get("Retry-After") or "")
        disjuntor.recusou(host, max(int(pedida), 60) if pedida.isdigit() else None)
    elif disjuntor:
        disjuntor.ok(host)
    r.raise_for_status()
    return r


def _get(url: str, **kw):
    return _pedir(url, CABECALHO, **kw)


# Cache que vale só durante UMA execução do robô (planejar / outlook trimestral, utils/lotes.py): a lista
# de tickers da SEC e o FCA da CVM são os mesmos para todos os tickers - sem isto, cada ticker baixava
# tudo de novo. Fora dessas execuções (app, fila, testes) é None e nada muda. Erro nunca vai pro cache.
_CACHE_EXECUCAO: dict | None = None


class cache_da_execucao:
    """`with cache_da_execucao():` liga o cache da execução se ainda não estiver ligado (ex.: checagem
    barata chamada pelo robô da biblioteca) e volta ao estado anterior na saída."""

    def __enter__(self):
        global _CACHE_EXECUCAO
        self.anterior = _CACHE_EXECUCAO
        if _CACHE_EXECUCAO is None:
            _CACHE_EXECUCAO = {}

    def __exit__(self, *exc):
        global _CACHE_EXECUCAO
        _CACHE_EXECUCAO = self.anterior
        return False


def _em_cache(chave: tuple, buscar):
    if _CACHE_EXECUCAO is None:
        return buscar()
    if chave not in _CACHE_EXECUCAO:
        _CACHE_EXECUCAO[chave] = buscar()
    return _CACHE_EXECUCAO[chave]


def _csv_do_zip(url: str, nome_contem: str) -> list[dict]:
    return _em_cache(("zip", url, nome_contem), lambda: _csv_do_zip_sem_cache(url, nome_contem))


def _csv_do_zip_sem_cache(url: str, nome_contem: str) -> list[dict]:
    z = zipfile.ZipFile(io.BytesIO(_get(url).content))
    nome = next(n for n in z.namelist() if nome_contem in n)
    with z.open(nome) as f:
        linhas = csv.DictReader(io.TextIOWrapper(f, encoding="latin-1"), delimiter=";")
        return [{k.strip().lower(): (v or "").strip() for k, v in linha.items() if k} for linha in linhas]


def _campo(linha: dict, *pedacos: str) -> str:
    for chave, valor in linha.items():
        if all(p in chave for p in pedacos):
            return valor
    return ""


def cnpj_do_ticker(ticker: str, hoje: dt.date) -> tuple[str, str] | None:
    """CNPJ e nome da empresa pelo código de negociação (FCA da CVM, valores mobiliários)."""
    for ano in (hoje.year, hoje.year - 1):
        try:
            linhas = _csv_do_zip(f"{CVM}/FCA/DADOS/fca_cia_aberta_{ano}.zip", "valor_mobiliario")
        except Exception as e:  # noqa: BLE001 - arquivo do ano pode não existir ainda
            log.info("  cadastro FCA %s indisponível (%s)", ano, e.__class__.__name__)
            continue
        for linha in linhas:
            if _campo(linha, "codigo", "negociacao").upper() == ticker:
                return _campo(linha, "cnpj"), _campo(linha, "nome") or _campo(linha, "denom")
    from utils.trimestre_cvm import EMPRESAS_SEM_CODIGO       # import aqui: aquele módulo depende deste
    return EMPRESAS_SEM_CODIGO.get(ticker)                    # empresa que não preenche o código no FCA (MBRF3, CSNA3...)


PALAVRAS_PROJECAO = re.compile(r"proje|guidance|estimativ|perspectiv", re.I)
PALAVRAS_RESULTADO = re.compile(r"resultado|desempenho|release", re.I)
PALAVRAS_DIVIDENDO = re.compile(r"remunera[çc][ãa]o\s+aos\s+acionistas|dividendos?|\bjcp\b|"
                                r"juros\s+sobre\s+(?:o\s+)?capital\s+pr[óo]prio|proventos?", re.I)


def _documentos_ipe(cnpj: str, hoje: dt.date) -> list[dict]:
    """Todos os documentos entregues à CVM (IPE) da empresa, sem filtro de assunto - uso interno,
    reaproveitado por `documentos_cvm` (filtra resultado/projeção) e por
    `documentos_dividendo_cvm` (filtra remuneração ao acionista/dividendo/JCP, Issue #31)."""
    docs = []
    for ano in (hoje.year, hoje.year - 1):
        try:
            linhas = _csv_do_zip(f"{CVM}/IPE/DADOS/ipe_cia_aberta_{ano}.zip", "ipe_cia_aberta")
        except Exception as e:  # noqa: BLE001
            log.info("  documentos IPE %s indisponíveis (%s)", ano, e.__class__.__name__)
            continue
        for l in linhas:
            if re.sub(r"\D", "", _campo(l, "cnpj")) != re.sub(r"\D", "", cnpj):
                continue
            docs.append({"data": _campo(l, "data", "entrega") or _campo(l, "data", "referencia"),
                         "categoria": _campo(l, "categoria"), "assunto": _campo(l, "assunto"),
                         "tipo": " ".join([_campo(l, "tipo"), _campo(l, "especie")]).strip(),
                         "link": _campo(l, "link")})
    docs = [d for d in docs if d["link"].startswith("http")]
    return sorted(docs, key=lambda d: d["data"], reverse=True)


def _assunto_busca(d: dict) -> str:
    return f"{d['categoria']} {d['tipo']} {d['assunto']}"


def documentos_cvm(cnpj: str, hoje: dt.date) -> list[dict]:
    """Documentos IPE da empresa que podem trazer guidance, do mais novo para o mais antigo."""
    return [d for d in _documentos_ipe(cnpj, hoje)
            if PALAVRAS_PROJECAO.search(_assunto_busca(d)) or PALAVRAS_RESULTADO.search(_assunto_busca(d))]


def documentos_dividendo_cvm(cnpj: str, hoje: dt.date) -> list[dict]:
    """Documentos IPE que podem anunciar dividendo/JCP declarado (Fato Relevante "Petrobras informa
    sobre remuneração aos acionistas", Aviso aos Acionistas, etc.) - Issue #31, usado só por
    `dados_fixos.buscar_fixos_br` quando a tabela do release/relatório de resultados não trouxe o
    valor por ação."""
    return [d for d in _documentos_ipe(cnpj, hoje) if PALAVRAS_DIVIDENDO.search(_assunto_busca(d))]


_pagina_registrada = False


def _registrar_pagina(html: bytes) -> None:
    """O que a página que veio no lugar do PDF diz, uma vez por execução: sem isso o log só trazia o título dela (27/12/2026)."""
    global _pagina_registrada
    if _pagina_registrada:
        return
    _pagina_registrada = True
    t = html.decode("utf-8", errors="replace")
    t = re.sub(r"(?is)<(script|style)\b.*?</\1>|<[^>]+>", " ", t)
    t = re.sub(r"\b\d{1,3}(?:\.\d{1,3}){3}\b|\b(?:[0-9a-f]{0,4}:){3,}[0-9a-f]{0,4}\b", "[ip]", t, flags=re.I)   # o log é público
    log.info("  página recebida no lugar do PDF (%d bytes): %s", len(html), " ".join(t.split())[:400] or "sem texto")


def _baixar_pdf(link: str) -> bytes:
    pdf = _get(link).content
    if not pdf.lstrip().startswith(b"%PDF"):
        # o RAD da CVM às vezes devolve uma página HTML com o arquivo dentro
        inicio = pdf.find(b"%PDF")
        b64 = re.search(rb"JVBERi0[A-Za-z0-9+/=\s]{100,}", pdf)
        if inicio >= 0:
            pdf = pdf[inicio:]
        elif b64:
            pdf = base64.b64decode(re.sub(rb"\s", b"", b64.group(0)))
        else:
            _registrar_pagina(pdf)
            titulo = re.search(rb"<title>(.*?)</title>", pdf, re.I | re.S)
            raise ValueError(f"não é PDF ({(titulo.group(1).strip()[:80] if titulo else pdf[:60])!r})")
    return pdf


def _texto_pdf(pdf: bytes) -> str:
    """pypdf; se falhar ou vier vazio, pdfplumber; depois PyMuPDF (os que estiverem instalados)."""
    erros = []
    try:
        from pypdf import PdfReader
        t = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf)).pages)
        if t.strip():
            return t
        erros.append("pypdf: texto vazio")
    except Exception as e:  # noqa: BLE001
        erros.append(f"pypdf: {e.__class__.__name__}")
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            t = "\n".join((p.extract_text() or "") for p in doc.pages)
        if t.strip():
            return t
        erros.append("pdfplumber: texto vazio")
    except Exception as e:  # noqa: BLE001
        erros.append(f"pdfplumber: {e.__class__.__name__}")
    try:
        import fitz
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            t = "\n".join(p.get_text() for p in doc)
        if t.strip():
            return t
        erros.append("PyMuPDF: texto vazio")
    except Exception as e:  # noqa: BLE001
        erros.append(f"PyMuPDF: {e.__class__.__name__}")
    raise ValueError("nenhum leitor de PDF conseguiu: " + "; ".join(erros))


PAGINAS_SEGUIDAS = 3         # documentos seguidos que não abriram: daí em diante, uma tentativa só por documento
_nao_abriram_seguidos = 0


def texto_do_pdf(link: str, tentativas: int = 3, espera: float = 4.0) -> tuple[bytes, str]:
    """Baixa e lê o PDF, com novas tentativas: o RAD da CVM às vezes devolve uma página no lugar do arquivo.
    Vários documentos seguidos sem abrir: uma tentativa só para cada um, sem insistir com o site, até um abrir."""
    global _nao_abriram_seguidos
    ultimo = None
    if _nao_abriram_seguidos >= PAGINAS_SEGUIDAS:
        tentativas = 1
    for n in range(tentativas):
        try:
            pdf = _baixar_pdf(link)
            _nao_abriram_seguidos = 0
            return pdf, _texto_pdf(pdf)
        except isolamento.FonteForaDoAr:
            raise                                  # não adianta insistir nem esperar
        except Exception as e:  # noqa: BLE001
            ultimo = e
            if n < tentativas - 1:
                time.sleep(espera * (n + 1))
    if "não é PDF" in str(ultimo):
        _nao_abriram_seguidos += 1
    raise ultimo


def acoes_yahoo(ticker: str) -> float | None:
    import yfinance as yf

    try:
        info = yf.Ticker(f"{ticker}.SA").info or {}
        return float(info.get("sharesOutstanding") or info.get("impliedSharesOutstanding") or 0) or None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------ plano e aplicação
def _data_br(data: str) -> str:
    try:
        return dt.date.fromisoformat(data[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return data


def _data(texto: str | None) -> dt.date | None:
    """'2026-11-11', '2026-11-11 10:00' ou '11/11/2026' -> date."""
    texto = (texto or "").strip()
    for formato, tam in (("%Y-%m-%d", 10), ("%d/%m/%Y", 10)):
        try:
            return dt.datetime.strptime(texto[:tam], formato).date()
        except ValueError:
            continue
    return None


def _lpa(o: dict) -> float | None:
    try:
        if "lpa_min" in o:
            return (float(o["lpa_min"]) + float(o["lpa_max"])) / 2
        return (float(o["lucro_min"]) + float(o["lucro_max"])) / 2 / float(o["acoes"])
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


# ------------------------------------------------------------ AUTOMÁTICO COM PROTEÇÃO: as 4 travas
HOSTS_OFICIAIS = ("cvm.gov.br", "sec.gov")
RE_FAIXA_USD = re.compile(r"\$?\s?(\d{1,3}\.\d{2})\s*(?:to|and|through|-|–|—|\|)\s*\$?\s?(\d{1,3}\.\d{2})", re.I)


def mercado_yahoo(ticker: str) -> dict | None:
    """Cotação e P/L de 12 meses do Yahoo (B3 com .SA). None se o Yahoo não responder."""
    import yfinance as yf

    simbolo = f"{ticker}.SA" if re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", ticker) else ticker
    try:
        info = yf.Ticker(simbolo).info or {}
    except Exception:  # noqa: BLE001
        return None
    preco = info.get("currentPrice") or info.get("regularMarketPrice")
    if not preco:
        return None
    return {"preco": float(preco), "pl": float(info["trailingPE"]) if info.get("trailingPE") else None}


def ocorrencias_da_faixa(texto: str, novo: dict) -> int:
    """Quantas vezes a faixa escolhida aparece no documento (ex.: no texto e na tabela)."""
    if "lpa_min" in novo:
        alvo = (round(float(novo["lpa_min"]), 2), round(float(novo["lpa_max"]), 2))
        return sum((round(float(m.group(1)), 2), round(float(m.group(2)), 2)) == alvo for m in RE_FAIXA_USD.finditer(texto))
    t = normalizar(texto)
    alvo = (float(novo["lucro_min"]), float(novo["lucro_max"]))
    n = 0
    for m in RE_FAIXA.finditer(t):
        if t[m.end(): m.end() + 2].lstrip().startswith("%"):
            continue                                   # "9% a 11%" é outra coisa
        a, b = numero_br(m.group(1)), numero_br(m.group(3))
        if any(abs(a * mult - alvo[0]) < 1 and abs(b * mult - alvo[1]) < 1 for mult in (1e9, 1e6, 1e3, 1)):
            n += 1
    return n


def _variacao(novo: dict, ref: dict) -> float | None:
    """Variação do guidance novo contra o do app (pelo lucro médio quando os dois são em lucro, senão pelo LPA)."""
    try:
        if "lucro_min" in novo and "lucro_min" in ref:
            a = (float(novo["lucro_min"]) + float(novo["lucro_max"])) / 2
            b = (float(ref["lucro_min"]) + float(ref["lucro_max"])) / 2
        else:
            a, b = _lpa(novo), _lpa(ref)
        return round(a / b - 1, 6) if a and b else None
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        return None


def avaliar_travas(ticker: str, novo: dict, referencia: dict | None, texto: str, hoje: dt.date,
                   duvidas: list[str], buscar_mercado=mercado_yahoo) -> dict:
    """As 4 travas do AUTOMÁTICO COM PROTEÇÃO. Publica sozinho só se as 4 passarem e não houver dúvida."""
    from urllib.parse import urlparse

    travas = []
    host = (urlparse(novo.get("url") or "").hostname or "").lower()
    oficial = any(host == h or host.endswith("." + h) for h in HOSTS_OFICIAIS)
    travas.append({"nome": "Fonte oficial", "ok": oficial,
                   "detalhe": f"comunicado da empresa em {host}" if oficial else f"documento fora da CVM/SEC ({host or 'sem link'})"})

    n = ocorrencias_da_faixa(texto, novo)
    travas.append({"nome": "Número em 2 lugares", "ok": n >= 2,
                   "detalhe": f"a faixa aparece {n} vez(es) no documento" + ("" if n >= 2 else "; precisa de 2 (texto + tabela)")})

    var = _variacao(novo, referencia) if referencia else None
    if var is None:
        travas.append({"nome": "Variação até 20%", "ok": False,
                       "detalhe": "sem guidance anterior no app para comparar" if not referencia else "não deu para comparar com o anterior"})
    else:
        travas.append({"nome": "Variação até 20%", "ok": abs(var) <= LIMITE_AUTO,
                       "detalhe": f"{var:+.1%} contra o guidance anterior ({referencia.get('data') or 'sem data'})"})

    lpa = _lpa(novo)
    mercado = None
    try:
        mercado = buscar_mercado(ticker)
    except Exception:  # noqa: BLE001
        mercado = None
    if not lpa or not mercado:
        travas.append({"nome": "P/L plausível", "ok": False, "detalhe": "sem cotação ou LPA para calcular o P/L"})
    else:
        pl = mercado["preco"] / lpa
        ref_pl = mercado.get("pl")
        if not ref_pl and referencia and _lpa(referencia):
            ref_pl = mercado["preco"] / _lpa(referencia)
        if pl <= 0 or pl > PL_MAXIMO:
            ok, det = False, f"P/L {pl:.1f} fora de 0 a {PL_MAXIMO}"
        elif not ref_pl or ref_pl <= 0:
            ok, det = False, f"P/L {pl:.1f}, mas sem P/L de referência no Yahoo para comparar"
        else:
            ok = ref_pl / PL_FATOR <= pl <= ref_pl * PL_FATOR
            det = f"P/L {pl:.1f} (cotação {mercado['preco']:.2f} ÷ LPA {lpa:.2f}) contra {ref_pl:.1f} de 12 meses"
            if not ok:
                det += f": fora de 1/{PL_FATOR} a {PL_FATOR}x"
        travas.append({"nome": "P/L plausível", "ok": ok, "detalhe": det})

    publica = all(t["ok"] for t in travas) and not duvidas
    falhas = [f"{t['nome']}: {t['detalhe']}" for t in travas if not t["ok"]] + [f"Dúvida: {d}" for d in duvidas]
    return {"publica": publica, "travas": travas, "duvidas": list(duvidas),
            "motivo": "passou nas 4 travas" if publica else "TRAVADO - " + "; ".join(falhas)}


def _decidir(item: dict, ticker: str, novo: dict, referencia: dict | None, texto: str, hoje: dt.date,
             data_doc: dt.date | None, duvidas: list[str], buscar_mercado, extras=()) -> dict:
    idade = (hoje - data_doc).days if data_doc else None
    if idade is None or idade > IDADE_MAXIMA_DIAS:
        duvidas = duvidas + [f"documento de {novo['data']}, com mais de {IDADE_MAXIMA_DIAS} dias: "
                             "pode existir guidance mais novo que o robô não leu"]
    av = avaliar_travas(ticker, novo, referencia, texto, hoje, duvidas, buscar_mercado)
    item.update(acao="commit" if av["publica"] else "pr", novo=novo, travas=av["travas"], duvidas=av["duvidas"],
                motivo="; ".join([av["motivo"], *[e for e in extras if e]]))
    return item


def planejar_ticker(ticker: str, hoje: dt.date, anterior: dict | None, vistos: set[str], *,
                    buscar_cnpj=cnpj_do_ticker, buscar_docs=documentos_cvm, ler_pdf=texto_do_pdf,
                    buscar_acoes=acoes_yahoo, ler_com_claude=extrair_com_claude,
                    buscar_mercado=mercado_yahoo, referencia: dict | None = None, sem_numero: set | None = None) -> dict:
    """Decide o que fazer com um ticker. Não grava nada.

    referencia: guidance que está no app (o automático salvo ou o cadastro manual), base da trava de 20%.
    `sem_numero` (B3): links já lidos até o fim sem faixa de lucro; não são reabertos e o conjunto é completado aqui."""
    sem_numero = set() if sem_numero is None else sem_numero
    referencia = referencia or anterior
    item = {"ticker": ticker, "acao": "nada", "motivo": "", "novo": None, "anterior": anterior}
    if not re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", ticker):
        return planejar_ticker_eua(ticker, hoje, anterior, vistos=vistos, buscar_mercado=buscar_mercado,
                                   referencia=referencia)
    empresa = buscar_cnpj(ticker, hoje)
    if not empresa:
        item.update(acao="erro", motivo="CNPJ não encontrado no cadastro da CVM")
        return item
    cnpj, nome = empresa
    ano = hoje.year
    tentou_claude = False
    nao_abriram = []                                   # datas dos documentos mais novos que não deu para ler
    for doc in buscar_docs(cnpj, hoje)[:MAX_DOCUMENTOS]:
        if anterior and anterior.get("documento") == doc["link"]:
            item["motivo"] = "guidance já atualizado com o documento mais recente"
            return item
        data_doc, data_ant = _data(doc["data"]), _data((anterior or {}).get("data"))
        if data_doc and data_ant and data_doc < data_ant:
            # documentos vêm do mais novo para o mais antigo: daqui para trás, tudo é anterior
            # ao guidance que já está no app (ex.: a faixa de maio depois da revisão de novembro)
            item["motivo"] = f"documento de {_data_br(doc['data'])} é mais antigo que o guidance atual ({anterior['data']}): descartado"
            if nao_abriram:
                item["motivo"] = _aviso_nao_abriram(nao_abriram)
            return item
        if doc["link"] in sem_numero:
            continue
        try:
            pdf, texto = ler_pdf(doc["link"])
        except Exception as e:  # noqa: BLE001
            nao_abriram.append(_data_br(doc["data"]))
            isolamento.falha(ticker, "guidance", "CVM", f"não abriu documento de {_data_br(doc['data'])} ({e.__class__.__name__}: {e})")
            continue
        assunto = f"{doc.get('categoria', '')} {doc.get('tipo', '')} {doc.get('assunto', '')}"
        ex = extrair_por_padroes(texto, ano, titulo=assunto)
        if ex is None:
            # 2ª camada: o regex não achou faixa num documento de projeção -> API do Claude (uma vez por documento)
            if not tentou_claude and PALAVRAS_PROJECAO.search(assunto) and doc["link"] not in vistos:
                tentou_claude = True
                vistos.add(doc["link"])
                ex = ler_com_claude(pdf, texto, ano, ())
            if ex is None:
                if not PALAVRAS_PROJECAO.search(assunto) or doc["link"] in vistos:      # projeção ainda não lida pela API: volta amanhã
                    sem_numero.add(doc["link"])
                continue                               # documento sem faixa de lucro: tenta o anterior
        # este é o documento mais novo com faixa de lucro: nunca volta para um mais antigo
        if ex.confianca != "alta" and ex.metodo != "API do Claude":
            if doc["link"] in vistos:
                item["motivo"] = "documento já tentado sem confiança; aguardando documento novo"
                return item
            vistos.add(doc["link"])
            ex = ler_com_claude(pdf, texto, ano, ex.faixas) or ex
            if ex.metodo != "API do Claude":
                item.update(acao="erro", motivo="faixa de lucro encontrada sem confiança: " + "; ".join(ex.motivos))
                return item
        acoes = buscar_acoes(ticker)
        if not acoes:
            item.update(acao="erro", motivo="número de ações indisponível no Yahoo Finance")
            return item
        novo = {"lucro_min": ex.lucro_min, "lucro_max": ex.lucro_max, "acoes": acoes, "payout": ex.payout,
                "fonte": f"{nome}, {doc['categoria'] or 'documento'} de {_data_br(doc['data'])} (CVM)",
                "data": _data_br(doc["data"]), "url": doc["link"], "documento": doc["link"],
                "ano": ex.ano, "metodo": ex.metodo, "trecho": ex.trecho[:400], "acoes_fonte": "Yahoo Finance"}
        if ex.historico:
            novo["historico"] = ex.historico
        if anterior and all(anterior.get(k) == novo[k] for k in ("lucro_min", "lucro_max", "payout", "ano")):
            item["motivo"] = "mesma faixa do guidance atual"
            return item
        duvidas = [] if ex.ano == ano else [f"projeção para {ex.ano}, não para {ano}"]
        if nao_abriram:
            duvidas.append(_aviso_nao_abriram(nao_abriram))        # pode haver faixa mais nova: decisão humana
        return _decidir(item, ticker, novo, referencia, texto, hoje, data_doc, duvidas, buscar_mercado,
                        extras=[ex.metodo if ex.metodo == "API do Claude" else ""])
    item["motivo"] = (_aviso_nao_abriram(nao_abriram) if nao_abriram else
                      "sem guidance (regex e API do Claude não acharam nos documentos recentes)") + "; mantido o anterior"
    return item


def _aviso_nao_abriram(datas: list[str], fonte: str = "CVM") -> str:
    return (f"{len(datas)} documento(s) mais novo(s) da {fonte} não abriram ({', '.join(datas)}): "
            "não dá para dizer se há guidance novo")


# ------------------------------------------------------------ EUA: SEC EDGAR (8-K / 6-K + press release)
SEC_ARQUIVOS = "https://www.sec.gov"
SEC_DADOS = "https://data.sec.gov"
FORMS_SEC = ("8-K", "6-K")


def cabecalho_sec() -> dict | None:
    """User-Agent exigido pela SEC, com o e-mail do Secret SEC_CONTACT_EMAIL. None se não houver."""
    email = (os.environ.get("SEC_CONTACT_EMAIL") or "").strip()
    if not email or "@" not in email:
        return None
    return {"User-Agent": f"fintai/1.0 (contato: {email})", "Accept-Encoding": "gzip, deflate"}


INTERVALO_SEC_S = 0.15      # a SEC aceita até 10 pedidos por segundo; o robô fica em 6 ou 7


def _get_sec(url: str, cab: dict):
    if _CACHE_EXECUCAO is not None:      # só o robô: em sequência ele chegou a 18 por segundo e foi bloqueado (28/12/2026)
        espera = _CACHE_EXECUCAO.get(("sec_ultimo",), 0) + INTERVALO_SEC_S - time.monotonic()
        if espera > 0:
            time.sleep(espera)
        _CACHE_EXECUCAO[("sec_ultimo",)] = time.monotonic()
    return _pedir(url, cab)


def tickers_sec(cab: dict) -> dict:
    """Lista oficial da SEC (ticker -> cik/title), um único arquivo (~10 mil empresas, poucos MB).
    É a mesma lista para qualquer ticker: quem chama isto repetidas vezes seguidas (ex. o app, a
    cada ticker dos EUA digitado) deve cachear o resultado e passar em `mapa`, em vez de baixar o
    arquivo inteiro de novo a cada ticker."""
    return _em_cache(("sec_tickers",), lambda: _get_sec(f"{SEC_ARQUIVOS}/files/company_tickers.json", cab).json())


def cik_do_ticker(ticker: str, cab: dict, mapa: dict | None = None) -> tuple[str, str] | None:
    """CIK (10 dígitos) e nome da empresa pelo ticker (lista oficial da SEC). `mapa` opcional: o
    resultado já buscado de `tickers_sec`, para não baixar a lista de novo."""
    dados = mapa if mapa is not None else tickers_sec(cab)
    for linha in dados.values():
        if str(linha.get("ticker", "")).upper() == ticker.upper():
            return f"{int(linha['cik_str']):010d}", str(linha.get("title", ticker))
    return None


def submissions_sec(cik: str, cab: dict) -> dict:
    """Índice de envios da empresa na SEC (gratuito, pequeno). Com o cache da execução, a checagem
    barata (utils/checagem.py) e a leitura dos documentos usam o MESMO download."""
    return _em_cache(("sec_submissions", cik), lambda: _get_sec(f"{SEC_DADOS}/submissions/CIK{cik}.json", cab).json())


def documentos_sec(cik: str, cab: dict) -> list[dict]:
    """8-K/6-K mais recentes com o anexo de comunicado (Exhibit 99.x), do mais novo para o mais antigo."""
    sub = submissions_sec(cik, cab)
    rec = sub.get("filings", {}).get("recent", {})
    docs = []
    for form, data, acc, itens in zip(rec.get("form", []), rec.get("filingDate", []),
                                      rec.get("accessionNumber", []), rec.get("items", [""] * len(rec.get("form", [])))):
        if form not in FORMS_SEC:
            continue
        # 8-K: só resultados (2.02) ou comunicados (7.01/8.01); 6-K não tem itens
        if form == "8-K" and itens and not any(x in itens for x in ("2.02", "7.01", "8.01")):
            continue
        docs.append({"form": form, "data": data, "acc": acc, "cik": cik, "itens": itens or ""})
        if len(docs) >= MAX_DOCUMENTOS:
            break
    return docs


def _exhibit_99_pela_pagina_indice(pasta: str, acc: str, cab: dict, form: str = "") -> str | None:
    """Nome do arquivo marcado como Exhibit 99.x na página de índice da SEC (coluna "Type"), não só
    pelo nome do arquivo: várias empresas (ex. NVIDIA: "q3fy27pr.htm") nomeiam o press release de um
    jeito que não bate com o padrão "ex99", e aí a leitura por nome falha silenciosamente.

    Emissores estrangeiros em 6-K (ex. Novo Nordisk/NVO) às vezes não têm Exhibit 99 nenhum: o
    comunicado vem direto no corpo do próprio formulário. Nesse caso (só pra 6-K - o 8-K sempre tem
    um exhibit separado, então não vale o mesmo risco lá) aceita o documento do tipo "6-K" como
    alternativa, se não achar nenhum Exhibit 99."""
    html = _get_sec(f"{pasta}/{acc}-index.htm", cab).text
    candidatos, alternativa_6k = [], None
    for m in re.finditer(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        celulas = re.findall(r"<td[^>]*>(.*?)</td>", m.group(1), re.S | re.I)
        if len(celulas) < 4:
            continue
        tipo = re.sub(r"<[^>]+>", "", celulas[3]).strip().upper()
        link = re.search(r'href="([^"]+)"', celulas[2])
        if not link:
            continue
        if re.match(r"EX-?99", tipo, re.I):
            candidatos.append((tipo, link.group(1).rsplit("/", 1)[-1]))
        elif form == "6-K" and tipo == "6-K" and alternativa_6k is None:
            alternativa_6k = link.group(1).rsplit("/", 1)[-1]
    if candidatos:
        return next((n for t, n in candidatos if t in ("EX-99.1", "EX-99")), candidatos[0][1])
    return alternativa_6k


def anexo_sec(doc: dict, cab: dict) -> tuple[str, str] | None:
    """Link e texto do Exhibit 99.1 (press release) de um 8-K/6-K - ou do próprio corpo do 6-K,
    quando o emissor estrangeiro não usa um exhibit separado (ver _exhibit_99_pela_pagina_indice)."""
    pasta = f"{SEC_ARQUIVOS}/Archives/edgar/data/{int(doc['cik'])}/{doc['acc'].replace('-', '')}"
    try:
        alvo = _exhibit_99_pela_pagina_indice(pasta, doc["acc"], cab, doc.get("form", ""))
    except Exception as e:  # noqa: BLE001
        log.info("  não consegui ler a página de índice (%s): tento pelo nome do arquivo", e.__class__.__name__)
        alvo = None
    if not alvo:
        itens = _get_sec(f"{pasta}/index.json", cab).json().get("directory", {}).get("item", [])
        nomes = [i["name"] for i in itens if i.get("name", "").lower().endswith((".htm", ".html", ".txt"))]
        alvo = next((n for n in nomes if re.search(r"ex[-_]?99[-_.]?0?1|ex991|exhibit991|dex991", n, re.I)), None) \
            or next((n for n in nomes if re.search(r"ex[-_]?99|exhibit99", n, re.I)), None)
    if not alvo:
        return None
    html = _get_sec(f"{pasta}/{alvo}", cab).text
    return f"{pasta}/{alvo}", texto_de_html(html)


def texto_de_html(html: str) -> str:
    import html as h

    t = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", html)
    t = re.sub(r"(?s)<[^>]+>", " ", t)
    return re.sub(r"\s+", " ", h.unescape(t)).strip()


# "adjusted EPS of approximately $5.50 to $5.80", "non-GAAP diluted EPS ... $5.42 to $5.48",
# "adjusted EPS of between $6.15 and $6.35"
RE_EPS_FAIXA = re.compile(
    r"((?:adjusted|non-gaap)[^.$]{0,60}?\b(?:eps|earnings per (?:diluted )?share)\b[^.$]{0,80}?)"
    r"\$\s?(\d{1,3}\.\d{2})\s*(?:to|and|-|–)\s*\$\s?(\d{1,3}\.\d{2})", re.I)
RE_ANO_EUA = re.compile(r"\b(fiscal(?:\s+year)?\s+|fy\s?|full[- ]year\s+|year\s+)?(20\d{2})\b", re.I)
RE_DIV_TRI = re.compile(r"quarterly (?:cash )?dividend[^.$]{0,120}?\$\s?(\d{1,2}\.\d{2,4})\s*per (?:common )?share", re.I)
RE_CONTEXTO_GUIDANCE = re.compile(r"guidance|outlook|expects?|forecast|range", re.I)
# faixa nova x faixa antiga quando o comunicado traz as duas (ex.: ADM 03/11/2026)
RE_FAIXA_NOVA = re.compile(r"\bupdated\b|\brevised\b|\bnow (?:expects?|anticipates?|sees|projects?)\b|"
                           r"outlook (?:is )?updated|\braising\b|\braised\b|\blowering\b|\blowered\b", re.I)
RE_FAIXA_ANTIGA = re.compile(r"\bpreviously\b|\bprevious\b|\bprior (?:outlook|guidance|range|expectation)s?\b|"
                             r"\bprior\b|\bearlier\b", re.I)


def _contexto_da_faixa(texto: str, inicio: int) -> str:
    """Trecho da mesma frase antes da faixa (até 160 caracteres), para ver se ela é a nova ou a antiga."""
    antes = texto[max(0, inicio - 160): inicio]
    # corta no fim da frase anterior (". " seguido de maiúscula), em "; " ou na abertura de parêntese
    cortes = [m.end() for m in re.finditer(r"\.\s+(?=[A-Z])|;\s|\(", antes)]
    return antes[cortes[-1]:] if cortes else antes


def extrair_eps_eua(texto: str, ano_minimo: int) -> dict | None:
    """Faixa de LPA projetado num comunicado dos EUA. None se não houver nenhuma faixa.

    Confiança alta: uma única faixa distinta, com palavra de projeção por perto e ano >= ano_minimo."""
    achados = []
    for m in RE_EPS_FAIXA.finditer(texto):
        a, b = float(m.group(2)), float(m.group(3))
        if not 0 < a <= b < 1000:
            continue
        janela = texto[max(0, m.start() - 250): m.end() + 120]
        anos = [(bool(x.group(1)), int(x.group(2))) for x in RE_ANO_EUA.finditer(janela)]
        anos_ok = [(f, y) for f, y in anos if ano_minimo <= y <= ano_minimo + 2]
        fiscal, ano = max(anos_ok, key=lambda x: x[1]) if anos_ok else (False, None)
        frase = _contexto_da_faixa(texto, m.start()) + m.group(1)
        achados.append({"lpa_min": a, "lpa_max": b, "ano": ano, "fiscal": fiscal,
                        "contexto": bool(RE_CONTEXTO_GUIDANCE.search(janela)),
                        "nova": bool(RE_FAIXA_NOVA.search(frase)), "antiga": bool(RE_FAIXA_ANTIGA.search(frase)),
                        "trecho": texto[max(0, m.start() - 120): m.end() + 40].strip()})
    if not achados:
        return None
    distintos = {(x["lpa_min"], x["lpa_max"]) for x in achados if x["ano"]}
    melhor = next((x for x in achados if x["ano"] and x["contexto"]), achados[0])
    escolha = ""
    if len(distintos) > 1:
        # duas ou mais faixas: ignora as marcadas como antigas (previously, prior...) e, se ainda
        # sobrar mais de uma, fica com as marcadas como novas (updated, now expects, raising...)
        restantes = [x for x in achados if x["ano"] and not x["antiga"]]
        if len({(x["lpa_min"], x["lpa_max"]) for x in restantes}) > 1:
            restantes = [x for x in restantes if x["nova"]]
        faixas_restantes = {(x["lpa_min"], x["lpa_max"]) for x in restantes}
        if len(faixas_restantes) == 1:
            melhor = next(x for x in restantes)
            ignoradas = sorted(distintos - faixas_restantes)
            escolha = "faixa nova escolhida; ignorada(s): " + ", ".join(f"{a:.2f} a {b:.2f}" for a, b in ignoradas)
            distintos = faixas_restantes
    motivos = []
    if not melhor["ano"]:
        motivos.append(f"faixa de LPA sem ano {ano_minimo} ou seguinte por perto")
    if not melhor["contexto"]:
        motivos.append("faixa sem palavra de projeção (guidance/outlook/expects) por perto")
    if len(distintos) > 1:
        # tabela "anterior x atual" ou várias métricas: pode ser o guidance velho
        motivos.append(f"{len(distintos)} faixas de LPA diferentes no documento")
    div = {round(float(x), 4) for x in RE_DIV_TRI.findall(texto)}
    periodo = (f"FY{melhor['ano']}" if melhor["fiscal"] and "fiscal" in melhor["trecho"].lower() else str(melhor["ano"] or ""))
    return {**melhor, "periodo": periodo, "confianca": "baixa" if motivos else "alta", "motivos": motivos, "escolha": escolha,
            "dividendo": round(div.pop() * 4, 4) if len(div) == 1 else None, "faixas": sorted(distintos)}


# -------------------------------------------- outlook trimestral (EUA) - só informativo (leitura: utils/outlook_trimestral_eua.py)
# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# utils.fetch_guidance (ou faz monkeypatch neles aqui) continua funcionando.
from utils.outlook_trimestral_eua import (  # noqa: E402,F401
    RE_OUTLOOK_TRI,
    _ORDINAL_TRI,
    _NUM_TRI,
    _ESCALA_TRI,
    _SIMBOLO_MOEDA_TRI,
    _moeda_tri,
    _faixa_tri,
    _margem_tri,
    extrair_outlook_trimestral_eua,
)


def taxa_cambio_historica_eur_usd(datas: list[dt.date]) -> dict[dt.date, tuple[float, str]]:
    """Câmbio EUR->USD do Yahoo Finance (ticker EURUSD=X) na(s) data(s) pedida(s) - normalmente a data
    do anúncio/release de cada guidance ou resultado em euro (nunca a data de hoje aplicada
    retroativamente, que distorceria um número antigo: é a cotação que valia quando aquele número
    saiu). Usa o fechamento do próprio dia ou do último pregão anterior (cobre fim de semana/
    feriado). Busca o intervalo inteiro (de todas as datas pedidas) em 1 chamada só. Data sem
    cotação nos 10 dias anteriores fica de fora do resultado (quem usar trata como "sem dado" -
    nunca inventa um câmbio)."""
    import yfinance as yf

    if not datas:
        return {}
    try:
        h = yf.Ticker("EURUSD=X").history(start=min(datas) - dt.timedelta(days=10), end=max(datas) + dt.timedelta(days=2),
                                          interval="1d", auto_adjust=False)
    except Exception:
        return {}
    if h is None or h.empty:
        return {}
    c = h["Close"].dropna()
    if c.index.tz is not None:
        c.index = c.index.tz_localize(None)
    datas_disp = [ts.date() for ts in c.index]
    resultado = {}
    for data in datas:
        candidatos = [(d, v) for d, v in zip(datas_disp, c.values) if d <= data]
        if candidatos:
            d_usada, valor = max(candidatos, key=lambda x: x[0])
            resultado[data] = (float(valor), f"{d_usada:%d/%m/%Y}")
    return resultado


def converter_lpa_anual_para_usd(anos: list[dict], buscar_taxas=taxa_cambio_historica_eur_usd) -> list[dict]:
    """Converte os anos em euro (emissora estrangeira em 20-F, ex. ASML - ver lpa_anual_sec) pra
    dólar, cada um pelo câmbio EUR->USD do DIA EM QUE A EMPRESA ANUNCIOU/ARQUIVOU esse resultado na
    SEC (campo "anuncio", não o fim do ano fiscal) - é a cotação que o mercado realmente usou pra
    converter o número quando ele saiu, nunca o câmbio de hoje aplicado a um ano antigo nem o do
    fechamento do balanço (que a empresa nem usa pra converter). Ano sem câmbio encontrado fica de
    fora do resultado (nunca mistura euro com dólar, melhor um ano a menos do que um valor errado).
    Sem nenhum ano em euro, devolve a lista como veio (caso comum: já em dólar)."""
    if not any(a.get("moeda") == "EUR" for a in anos):
        return anos
    datas = [dt.datetime.strptime(a.get("anuncio") or a["fim"], "%d/%m/%Y").date() for a in anos if a.get("moeda") == "EUR"]
    taxas = buscar_taxas(datas)
    convertidos = []
    for a in anos:
        if a.get("moeda") != "EUR":
            convertidos.append(a)
            continue
        data = dt.datetime.strptime(a.get("anuncio") or a["fim"], "%d/%m/%Y").date()
        if data not in taxas:
            continue
        taxa, data_taxa = taxas[data]
        convertidos.append({**a, "lpa_eur": a["lpa"], "lpa": round(a["lpa"] * taxa, 4),
                            "moeda": "USD", "taxa_cambio": round(taxa, 4), "taxa_cambio_data": data_taxa})
    return convertidos


def converter_outlook_para_usd(dados: dict, taxa: float, data_taxa: str) -> dict:
    """Converte receita/LPA de EUR pra USD com a taxa já buscada (taxa_cambio_eur_usd) - função pura,
    fácil de testar sem rede. Se `dados["moeda"]` não for "EUR", devolve o dicionário sem mudar nada
    (já está em dólar). Guarda os valores originais em euro e a taxa usada, pra nota de transparência
    na tela (nunca esconde que o número veio convertido)."""
    if dados.get("moeda") != "EUR":
        return dados
    conv = {**dados, "moeda": "USD", "moeda_original": "EUR",
            "taxa_cambio": round(taxa, 4), "taxa_cambio_data": data_taxa, "taxa_cambio_fonte": "Yahoo Finance (EURUSD=X)"}
    for campo in ("receita_min", "receita_max", "lpa_min", "lpa_max"):
        if conv.get(campo) is not None:
            conv[f"{campo}_eur"] = conv[campo]
            conv[campo] = conv[campo] * taxa
    return conv


def proximo_anuncio_eua(ticker: str) -> str | None:
    """Próxima data de divulgação de resultados prevista pro ticker (Yahoo Finance, campo "Earnings
    Date" do calendário do ativo) - só informativo, ao lado do guidance TRIMESTRAL; não participa de
    nenhum cálculo. None quando o Yahoo não tiver essa data (nem toda empresa a publica com
    antecedência, ou o próprio Yahoo pode não ter o calendário pro ticker)."""
    import yfinance as yf

    try:
        datas = (yf.Ticker(ticker).calendar or {}).get("Earnings Date") or []
        return f"{min(datas):%d/%m/%Y}" if datas else None
    except Exception:
        return None


def atualizar_outlook_trimestral_eua(tickers: list[str] | None = None, *, cabecalho=cabecalho_sec,
                                     buscar_cik=cik_do_ticker, buscar_docs=documentos_sec,
                                     ler_anexo=anexo_sec, buscar_taxas=taxa_cambio_historica_eur_usd,
                                     buscar_proximo_anuncio=proximo_anuncio_eua,
                                     agora: dt.datetime | None = None, max_docs: int = 3,
                                     prazo=None) -> dict[str, dict]:
    """Guidance TRIMESTRAL (receita, margem, LPA do próximo trimestre) de cada ticker dos EUA já
    cadastrado em guidance_tickers.json OU já travado em queue_nao_validado.json (sem guidance ANUAL
    confirmado) - só informativo (ver extrair_outlook_trimestral_eua: não participa do P/L nem do
    selo GUIDANCE OFICIAL). Inclui os travados de propósito: é exatamente o caso de empresas como a
    MU e a AMD, que não têm guidance anual mas dão guidance trimestral a cada earnings release -
    sem isso, o card trimestral delas nunca apareceria sozinho. Olha os `max_docs` earnings releases
    mais recentes de cada ticker até achar um com a tabela de outlook; sem achar em nenhum, mantém o
    que já estava gravado (uma tentativa sem sucesso nunca apaga um valor bom). Grava em
    utils/guidance_trimestral_eua.json e devolve a tabela completa (gravada ou não)."""
    from utils.lotes import Prazo, ordem_de_execucao
    novos_hoje: set[str] = set()
    if tickers is None:
        candidatos = set(_ler_json(ARQ_TICKERS, [])) | set(_ler_json(ARQ_NAO_VALIDADO, {}))
        tickers = sorted(t.strip().upper() for t in candidatos
                         if not re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", t.strip().upper()))
        # lotes (utils/lotes.py): atuais primeiro, depois o lote de novos do dia
        tickers, novos_hoje = ordem_de_execucao(tickers, (agora or dt.datetime.now(BRASILIA)).date(),
                                                novos=set(datas_de_inclusao()))
    prazo = prazo or Prazo.do_ambiente(PRAZO_OUTLOOK_MIN)
    global _CACHE_EXECUCAO
    cache_anterior, _CACHE_EXECUCAO = _CACHE_EXECUCAO, ({} if _CACHE_EXECUCAO is None else _CACHE_EXECUCAO)
    try:
        return _atualizar_outlook(tickers, novos_hoje, prazo, cabecalho, buscar_cik, buscar_docs, ler_anexo,
                                  buscar_taxas, buscar_proximo_anuncio, agora, max_docs)
    finally:
        _CACHE_EXECUCAO = cache_anterior


def _manter_marcacoes_outlook(salvo: dict | None, novo: dict, agora: dt.datetime) -> dict:
    """Registro com marcação de revisão (last_updated, updated_by, source_date, correcao) nunca a perde. Mesmo documento
    e mesmos números: fica o registro conferido. Documento novo: as datas e o autor passam a ser os desta leitura."""
    if not salvo or not any(c in salvo for c in CAMPOS_MARCACAO_MANUAL):
        return novo
    if pr_robo.releitura(salvo, novo):
        return salvo
    marcas = {c: salvo[c] for c in CAMPOS_MARCACAO_MANUAL if c in salvo}
    if salvo.get("url") != novo.get("url"):
        desta = {"last_updated": agora.astimezone(BRASILIA).strftime("%d/%m/%Y às %H:%M"),
                 "updated_by": "utils/fetch_guidance.py", "source_date": novo.get("data")}
        marcas = {c: desta.get(c) or v for c, v in marcas.items()}
    return {**novo, **marcas}


def _atualizar_outlook(tickers, novos_hoje, prazo, cabecalho, buscar_cik, buscar_docs, ler_anexo, buscar_taxas,
                       buscar_proximo_anuncio, agora, max_docs) -> dict[str, dict]:
    from utils.lotes import Prazo
    tab = _ler_json(ARQ_OUTLOOK_TRI, {})
    cab = cabecalho()
    if not cab:
        log.warning("outlook trimestral: sem SEC_CONTACT_EMAIL (Secret do GitHub): pulado")
        return tab
    agora = agora or dt.datetime.now(BRASILIA)
    mudou = False
    duro = Prazo(PRAZO_OUTLOOK_DURO_MIN)

    def _do_ticker(t: str, cik: str, nome: str) -> dict | None:
        nao_abriu = False
        for doc in buscar_docs(cik, cab)[:max_docs]:
            try:
                anexo = ler_anexo(doc, cab)
            except Exception as e:  # noqa: BLE001
                nao_abriu = True
                isolamento.falha(t, "outlook", "SEC", f"não abriu {doc['form']} de {_data_br(doc['data'])} ({e.__class__.__name__})")
                continue
            if not anexo:
                continue
            link, texto = anexo
            dados = extrair_outlook_trimestral_eua(texto)
            if dados and dados.get("moeda") == "EUR":
                data_doc = _data(doc["data"])
                taxas = buscar_taxas([data_doc]) if data_doc else {}
                if data_doc in taxas:
                    taxa, data_taxa = taxas[data_doc]
                    dados = converter_outlook_para_usd(dados, taxa, data_taxa)
                else:
                    log.info("  outlook %s: guidance em euro mas câmbio EUR->USD indisponível na data do anúncio (mantido em euro)", t)
                    dados = None   # nunca mostra valor em euro como se fosse dólar
            salvo, data_doc = _data((tab.get(t) or {}).get("data")), _data(doc["data"])
            if dados and nao_abriu and salvo and data_doc and data_doc < salvo:
                return None        # o mais novo não abriu: este é de antes do que já está gravado
            if dados:
                return {**dados, "fonte": f"{nome}, Form {doc['form']} Exhibit 99.1 de {_data_br(doc['data'])} (SEC)",
                        "data": _data_br(doc["data"]), "url": link,
                        "atualizado_em": agora.astimezone(BRASILIA).strftime("%d/%m %H:%M")}
        return None

    def _proximo_anuncio(t: str) -> str | None:
        try:
            return isolamento.rodar(min(LIMITE_YAHOO_S, duro.restante()), lambda: buscar_proximo_anuncio(t))
        except isolamento.EtapaTravada as e:
            isolamento.falha(t, "outlook", "Yahoo", e)
            return None

    for t in tickers:
        if t in novos_hoje and prazo.esgotado():
            log.info("outlook trimestral: prazo esgotado - tickers novos restantes ficam para o próximo lote")
            break
        try:
            limite = min(LIMITE_OUTLOOK_S, duro.restante())
            empresa = isolamento.rodar(limite, lambda t=t: buscar_cik(t, cab))
            if not empresa:
                continue
            cik, nome = empresa
            achou = isolamento.rodar(min(limite, duro.restante()), lambda t=t, c=cik, n=nome: _do_ticker(t, c, n))
        except Exception as e:  # noqa: BLE001 - 1 ticker travado ou com erro não derruba os outros
            isolamento.falha(t, "outlook", "SEC", e)
            continue
        if achou:
            # data do próximo resultado: biblioteca gravada (utils/proximo_resultado.py); o Yahoo só é consultado se
            # ainda não há entrada de ticker+trimestre, e nunca sobrescreve uma já gravada
            from utils import proximo_resultado as _pr
            _pr.registrar_estimativa(t, achou.get("periodo") or "", _proximo_anuncio, hoje=agora.date())
        if achou:
            achou = _manter_marcacoes_outlook(tab.get(t), achou, agora)
        if achou and tab.get(t) != achou:
            tab[t] = achou
            mudou = True
            log.info("  outlook %s: %s", t, achou["periodo"])
        elif not achou:
            log.info("  outlook %s: sem tabela de outlook nos %d comunicados mais recentes (mantido o anterior)", t, max_docs)
    if mudou:
        isolamento.gravar_texto(ARQ_OUTLOOK_TRI, json.dumps(dict(sorted(tab.items())), ensure_ascii=False, indent=2) + "\n")
    return tab


def planejar_ticker_eua(ticker: str, hoje: dt.date, anterior: dict | None, *,
                        cabecalho=cabecalho_sec, buscar_cik=cik_do_ticker, buscar_docs=documentos_sec,
                        ler_anexo=anexo_sec, ler_claude=extrair_eps_com_claude, vistos: set | None = None,
                        buscar_mercado=mercado_yahoo, referencia: dict | None = None) -> dict:
    """Mesmo critério do Brasil, com documentos da SEC. Não grava nada."""
    referencia = referencia or anterior
    item = {"ticker": ticker, "acao": "nada", "motivo": "", "novo": None, "anterior": anterior}
    cab = cabecalho()
    if not cab:
        item.update(acao="erro", motivo="sem SEC_CONTACT_EMAIL (Secret do GitHub): a SEC exige e-mail de contato")
        return item
    empresa = buscar_cik(ticker, cab)
    if not empresa:
        item.update(acao="erro", motivo="ticker não encontrado na lista da SEC")
        return item
    cik, nome = empresa
    vistos = set() if vistos is None else vistos
    primeiro = None                                   # comunicado mais novo, para a 2ª camada (API do Claude)
    nao_abriram = []                                  # datas dos comunicados mais novos que não deu para ler
    for doc in buscar_docs(cik, cab):
        data_doc, data_ant = _data(doc["data"]), _data((anterior or {}).get("data"))
        if data_doc and data_ant and data_doc < data_ant:
            item["motivo"] = f"documento de {_data_br(doc['data'])} é mais antigo que o guidance atual ({anterior['data']}): descartado"
            if nao_abriram:
                item["motivo"] = _aviso_nao_abriram(nao_abriram, "SEC")
            return item
        try:
            anexo = ler_anexo(doc, cab)
        except Exception as e:  # noqa: BLE001
            nao_abriram.append(_data_br(doc["data"]))
            isolamento.falha(ticker, "guidance", "SEC", f"não abriu {doc['form']} de {_data_br(doc['data'])} ({e.__class__.__name__})")
            continue
        if not anexo:
            continue
        link, texto = anexo
        if anterior and anterior.get("documento") == link:
            item["motivo"] = "guidance já atualizado com o documento mais recente"
            return item
        primeiro = primeiro or (doc, link, texto)
        ex = extrair_eps_eua(texto, hoje.year)
        if ex is None:
            continue                                   # comunicado sem faixa de LPA: tenta o anterior
        if ex["confianca"] != "alta":
            # 2ª camada: regex achou faixa sem confiança -> API do Claude neste comunicado (uma vez por documento)
            lido = None
            if link not in vistos:
                vistos.add(link)
                lido = ler_claude(texto, hoje.year)
            if not lido:
                item.update(acao="erro", motivo="faixa de LPA encontrada sem confiança: " + "; ".join(ex["motivos"])
                            + "; API do Claude não confirmou")
                return item
            ex = {**ex, **lido, "periodo": ex.get("periodo") or str(lido["ano"]), "confianca": "baixa",
                  "dividendo": None, "metodo": "API do Claude"}
        novo = {"lpa_min": ex["lpa_min"], "lpa_max": ex["lpa_max"], "periodo": ex["periodo"],
                "lucro_tipo": "LPA ajustado", "fonte": f"{nome}, Form {doc['form']} Exhibit 99.1 de {_data_br(doc['data'])} (SEC)",
                "data": _data_br(doc["data"]), "url": link, "documento": link, "ano": ex["ano"],
                "metodo": ex.get("metodo", "padrões de texto (SEC)"), "trecho": ex["trecho"][:400]}
        if ex.get("historico"):
            novo["historico"] = ex["historico"]
        if ex["dividendo"]:
            novo["dividendo"] = ex["dividendo"]
        if anterior and all(anterior.get(k) == novo.get(k) for k in ("lpa_min", "lpa_max", "dividendo", "ano")):
            item["motivo"] = "mesma faixa do guidance atual"
            return item
        if ex.get("escolha"):
            novo["escolha"] = ex["escolha"]
        duvidas = [] if ex.get("ano") and int(ex["ano"]) >= hoje.year else [f"projeção para {ex.get('ano')}, não para {hoje.year} ou depois"]
        if nao_abriram:
            duvidas.append(_aviso_nao_abriram(nao_abriram, "SEC"))        # pode haver faixa mais nova: decisão humana
        return _decidir(item, ticker, novo, referencia, texto, hoje, data_doc, duvidas, buscar_mercado,
                        extras=["API do Claude" if novo["metodo"] == "API do Claude" else "", ex.get("escolha")])
    # 2ª camada: regex não achou faixa em nenhum comunicado -> API do Claude no mais novo (uma vez por documento)
    if primeiro and primeiro[1] not in vistos:
        doc, link, texto = primeiro
        vistos.add(link)
        lido = ler_claude(texto, hoje.year)
        if lido:
            novo = {"lpa_min": lido["lpa_min"], "lpa_max": lido["lpa_max"], "periodo": str(lido["ano"]),
                    "lucro_tipo": "LPA ajustado", "fonte": f"{nome}, Form {doc['form']} Exhibit 99.1 de {_data_br(doc['data'])} (SEC)",
                    "data": _data_br(doc["data"]), "url": link, "documento": link, "ano": lido["ano"],
                    "metodo": "API do Claude", "trecho": lido["trecho"]}
            if lido.get("historico"):
                novo["historico"] = lido["historico"]
            duvidas = [] if lido.get("ano") and int(lido["ano"]) >= hoje.year else [f"projeção para {lido.get('ano')}"]
            if nao_abriram:
                duvidas.append(_aviso_nao_abriram(nao_abriram, "SEC"))
            return _decidir(item, ticker, novo, referencia, texto, hoje, _data(doc["data"]), duvidas, buscar_mercado,
                            extras=[f"API do Claude, página {lido.get('pagina')}"])
    item["motivo"] = (_aviso_nao_abriram(nao_abriram, "SEC") if nao_abriram else
                      "sem guidance (regex e API do Claude não acharam nos comunicados recentes)") + "; mantido o anterior"
    return item


# ------------------------------------------------------------ contábil 12 meses pela SEC (EPS diluído GAAP)
ARQ_CONTABIL = RAIZ / "utils" / "contabil_sec.json"
CONTABIL_IDADE_MAX = 200    # último trimestre com mais de 200 dias: a SEC está atrasada/incompleta


def lpa_anual_sec(fatos: dict) -> list[dict]:
    """LPA diluído (GAAP) de cada ano fiscal fechado, direto da SEC — não passa pelo income_stmt do
    Yahoo (que costuma trazer só ~4 anos). A SEC é a fonte primária. Só ano fiscal completo (350-380
    dias) de 10-K/10-K/A (empresa dos EUA, valor em USD/shares) ou 20-F/20-F/A (emissora estrangeira,
    ex. ASML - valor normalmente em EUR/shares); reapresentação mais recente ganha da original do
    mesmo ano e mesma moeda.

    Devolve [{"ano", "lpa", "fim" (DD/MM/AAAA, fim do ano fiscal), "anuncio" (DD/MM/AAAA, data em que
    a empresa arquivou/anunciou esse resultado na SEC), "form", "moeda"}, ...], do mais antigo para o
    mais novo — sem limite de anos (a SEC costuma ter mais histórico que os ~4 anos do Yahoo
    gratuito). "moeda" é None quando o valor já está em dólar (USD/shares) ou "EUR" quando está em
    euro (EUR/shares) - nesse caso, quem usar precisa converter pra dólar antes de misturar com
    preço/VPA do Yahoo, pelo câmbio da DATA DO ANÚNCIO (não do fim do ano fiscal - ver
    converter_lpa_anual_para_usd/taxa_cambio_historica_eur_usd)."""
    unidades = (((fatos.get("facts") or {}).get("us-gaap") or {}).get("EarningsPerShareDiluted") or {}).get("units", {})
    anuais: dict[tuple[dt.date, str], dict] = {}
    historico: dict[tuple[dt.date, str], list[tuple[str, float]]] = {}   # (filed, valor) de cada ano
    for unidade, moeda in (("USD/shares", None), ("EUR/shares", "EUR")):
        for e in unidades.get(unidade, []):
            if e.get("form") not in ("10-K", "10-K/A", "20-F", "20-F/A") or "start" not in e or "end" not in e:
                continue
            ini, fim = _data(e["start"]), _data(e["end"])
            if not ini or not fim or not 350 <= (fim - ini).days <= 380:
                continue
            chave = (fim, unidade)
            filed, val = e.get("filed", ""), round(float(e["val"]), 4)
            historico.setdefault(chave, []).append((filed, val))
            atual = anuais.get(chave)
            if atual is None:
                anuais[chave] = {**e, "moeda": moeda, "primeiro_filed": filed}
            elif val != round(float(atual["val"]), 4):
                # valor diferente do mesmo ano = reapresentação real (ex. 10-K/A corrigindo o número);
                # a versão mais recente ganha, e o anúncio PASSA a ser o da própria reapresentação
                if filed > atual.get("filed", ""):
                    anuais[chave] = {**e, "moeda": moeda, "primeiro_filed": filed}
            elif filed and filed < atual.get("primeiro_filed", filed):
                # mesmo valor reaparecendo como comparativo num 20-F/10-K de ano(s) seguinte(s) (comum
                # em emissoras estrangeiras, que sempre repetem 2-3 anos de comparativo) - guarda a
                # data do anúncio ORIGINAL pro câmbio EUR->USD, não a da reapresentação mais recente
                atual["primeiro_filed"] = filed
    eventos = desdobramentos_sec(historico)
    return [{"ano": fim.year, "lpa": _ajustar_desdobramento(round(float(anuais[(fim, unidade)]["val"]), 4),
                                                           anuais[(fim, unidade)].get("filed", ""), eventos.get(unidade, [])),
             "fim": f"{fim:%d/%m/%Y}",
            "anuncio": _data_br(anuais[(fim, unidade)].get("primeiro_filed", "")) or f"{fim:%d/%m/%Y}",
            "form": anuais[(fim, unidade)].get("form", ""), "moeda": anuais[(fim, unidade)]["moeda"]}
            for fim, unidade in sorted(anuais)]


def _fator_desdobramento(antes: float, depois: float) -> float | None:
    """Fator de desdobramento (split) entre dois valores do MESMO ano em filings diferentes: n (antes ≈
    n × depois, split n:1) ou 1/n (grupamento). None se não for um múltiplo inteiro (reapresentação
    comum, ex. 10-K/A corrigindo o número - essa a regra de "mais recente ganha" já trata). Tolerância
    pela casa de centavo: o valor novo vem arredondado (ex. NVDA FY2023 1,74 -> 0,17 depois do 10:1)."""
    if not antes or not depois or (antes > 0) != (depois > 0):
        return None
    for a, b, inverso in ((antes, depois, False), (depois, antes, True)):
        n = round(a / b)
        if n >= 2 and abs(a - n * b) <= n * 0.005 + 0.005:
            return 1 / n if inverso else float(n)
    return None


def desdobramentos_sec(historico: dict) -> dict[str, list[tuple[str, float]]]:
    """Desdobramentos detectados nos próprios dados da SEC (sem fonte externa): o mesmo ano fiscal
    aparece num filing antigo com o valor original e num filing novo já ajustado (ex. NVDA: FY2023
    1,74 no 10-K de 2024 e 0,17 no de 2025 -> 10:1). Devolve {unidade: [(filed do 1º filing ajustado,
    fator), ...]}; eventos com o mesmo fator a menos de 400 dias são o mesmo desdobramento."""
    eventos: dict[str, list[tuple[str, float]]] = {}
    for (_fim, unidade), vals in historico.items():
        vs = sorted(vals)
        for (fa, va), (fb, vb) in zip(vs, vs[1:]):
            fator = _fator_desdobramento(va, vb)
            if fator is None:
                continue
            lista = eventos.setdefault(unidade, [])
            db = _data(fb)
            mesmo = [i for i, (f, x) in enumerate(lista) if x == fator and db and _data(f)
                     and abs((_data(f) - db).days) < 400]
            if not mesmo:
                lista.append((fb, fator))
            elif fb < lista[mesmo[0]][0]:
                lista[mesmo[0]] = (fb, fator)
    return eventos


def _ajustar_desdobramento(valor: float, filed: str, eventos: list[tuple[str, float]]) -> float:
    """Divide o LPA pelos desdobramentos que aconteceram DEPOIS do último filing que trouxe esse ano
    (o número ficou na base antiga de ações). Sem isso a série anual mistura bases: NVDA FY2022 3,85
    (antes do 10:1) contra FY2026 4,90 dava crescimento de 6% ao ano em vez de ~89%."""
    for fb, fator in eventos:
        if filed < fb:
            valor = valor / fator
    return round(valor, 4)


TAG_LPA_TOTAL = "EarningsPerShareDiluted"
TAG_LPA_CONTINUAS = "IncomeLossFromContinuingOperationsPerDilutedShare"
ARQ_Q4_RELEASE = RAIZ / "utils" / "q4_release.json"   # ticker -> fim (DD/MM/AAAA) -> 4º tri divulgado no release


def q4_release_cfg(ticker: str | None) -> dict:
    """4º trimestre divulgado EXPLICITAMENTE no release (Regra 3): {"DD/MM/AAAA": {"lpa", "fonte", "url"}}.
    Só entra número com fonte citada; arquivo ausente = nenhum."""
    if not ticker:
        return {}
    try:
        cfg = json.loads(ARQ_Q4_RELEASE.read_text(encoding="utf-8")).get(ticker.upper()) or {}
    except (FileNotFoundError, json.JSONDecodeError):
        cfg = {}
    # 4º tri que o robô leu no comunicado (utils/lucro_do_comunicado.py): continua valendo quando o 10-K sai
    r = _ler_json(ARQ_CONTABIL, {}).get(ticker.upper()) or {}
    if r.get("q4_do_comunicado") and r.get("q4_fim") not in cfg and r.get("q4_release") is not None and r.get("q4_url"):
        cfg = {**cfg, r["q4_fim"]: {"lpa": r["q4_release"], "fonte": r.get("q4_fonte"), "url": r["q4_url"]}}
    return cfg


def _fatos_tag(fatos: dict, tag: str, unidade: str) -> list[dict]:
    """Fatos de uma tag do XBRL. LPA sai sempre na quantidade de ações atual (utils/base_acoes.py)."""
    gaap = (fatos.get("facts") or {}).get("us-gaap") or {}
    ler = lambda t, u: ((gaap.get(t) or {}).get("units") or {}).get(u, [])
    if unidade != "USD/shares":
        return ler(tag, unidade)
    acoes = next((x for x in (ler(t, "shares") for t in base_acoes.TAGS_ACOES) if x), [])
    return base_acoes.lpa_na_base_atual(ler(tag, unidade), acoes)


def _balancos(forms) -> str:
    """Nome dos balanços para a fonte: a estrangeira (ARM) entrega 6-K e 20-F no lugar de 10-Q e 10-K."""
    return "6-K/20-F" if any(str(f).startswith(("6-K", "20-F")) for f in forms) else "10-Q/10-K"


def _nove_meses(fatos_tag: list[dict], ini: dt.date, fim: dt.date, filed_ano: str) -> float:
    """9 meses para a conta do 4º tri, na versão que valia quando o balanço do ano saiu."""
    versoes = [e for e in fatos_tag if e.get("form") in base_acoes.FORMS_BALANCO and e.get("start") and e.get("end")
               and _data(e["start"]) == ini and _data(e["end"]) == fim]
    return float(base_acoes.versao_da_epoca(versoes, filed_ano)["val"])


def _ttm_tag_sec(fatos: dict, hoje: dt.date, tag: str, q4_rel: dict, extra: dict | None = None) -> dict:
    """Soma dos 4 últimos trimestres de um conceito de LPA diluído (GAAP) da SEC.

    REGRA 3 (travada): 4º tri = ano (10-K) - 9 meses (10-Q); se o release divulgou o 4º tri explicitamente
    (utils/q4_release.json), vale o do release, e a divergência fica em q4_calculado / q4_release / q4_usado.
    Quando os 4 trimestres formam exatamente um ano fiscal com o LPA anual do 10-K, o TTM é o próprio LPA anual
    oficial (LPA não é aditivo: a soma dos trimestres pode diferir alguns centavos do anual).

    `extra` (issue #54): um trimestre a mais, achado fora do XBRL - hoje só o LPA GAAP de um press
    release/8-K/6-K quando o trimestre mais recente ainda não tem 10-Q/10-K formal na SEC
    ({"fim": date, "val": float, "filed": "DD/MM/AAAA", "fonte": str, "url": str}). Só entra se o
    `fim` ainda não estiver no XBRL (senão o oficial sempre ganha) e só é usado se continuar
    consecutivo na janela (mesma checagem de 80-100 dias de qualquer outro trimestre)."""
    eps = _fatos_tag(fatos, tag, "USD/shares")
    if not eps and not extra:
        return {"status": "incompleto", "motivo": f"SEC sem {tag}"}
    por_periodo = {}
    for e in eps:
        if e.get("form") not in base_acoes.FORMS_BALANCO or "start" not in e or "end" not in e:
            continue
        ini, fim = _data(e["start"]), _data(e["end"])
        if not ini or not fim:
            continue
        chave = (ini, fim)
        # a versão mais recente do mesmo período ganha (reapresentações)
        if chave not in por_periodo or e.get("filed", "") > por_periodo[chave].get("filed", ""):
            por_periodo[chave] = e
    tri, longos, inicio, q4, fonte_extra = {}, [], {}, {}, {}
    for (ini, fim), e in por_periodo.items():
        dias = (fim - ini).days
        if 80 <= dias <= 100:
            tri[fim] = (float(e["val"]), e.get("filed", ""), e.get("form", ""), e.get("accn", ""))
            inicio[fim] = ini
        elif base_acoes.NOVE_MESES[0] <= dias <= base_acoes.NOVE_MESES[1] or 350 <= dias <= 380:
            longos.append((ini, fim, dias, float(e["val"]), e.get("filed", ""), e.get("form", ""), e.get("accn", "")))
    anuais = {(ini, fim): val for ini, fim, dias, val, _f, _fo, _ac in longos if dias >= 350}
    # 4º trimestre: ano fiscal menos os 9 meses do mesmo ano fiscal (exceção: release explícito)
    for ini, fim, dias, val, filed, form, accn in longos:
        if dias < 350 or fim in tri:
            continue
        nove = next((l for l in longos if l[0] == ini and base_acoes.NOVE_MESES[0] <= l[2] <= base_acoes.NOVE_MESES[1]), None)
        if nove:
            calc = round(val - _nove_meses(eps, nove[0], nove[1], filed), 4)
            rel = q4_rel.get(f"{fim:%d/%m/%Y}")
            usado = round(float(rel["lpa"]), 4) if rel and rel.get("lpa") is not None else calc
            tri[fim] = (usado, filed, form, accn)
            inicio[fim] = nove[1] + dt.timedelta(days=1)
            q4[fim] = {"q4_calculado": calc, "q4_release": usado if rel else None, "q4_usado": usado,
                       "q4_fonte": (rel or {}).get("fonte"), "q4_url": (rel or {}).get("url")}
            if rel:
                # a fonte/url do release (REGRA 3) tem que ir pro próprio trimestre (gaap["trimestres"][i]),
                # senão contabil_ajustado() cai no genérico "SEC 10-Q/10-K (GAAP)" - mesmo mecanismo já
                # usado pelo trimestre extra da issue #54 (fonte_extra).
                fonte_extra[fim] = {
                    "fonte": f"{rel.get('fonte') or 'Release do período'} - REGRA 3 "
                             f"(10-K - 9 meses daria {calc:.2f})",
                    "url": rel.get("url", ""),
                }
    if extra and extra.get("fim") not in tri:
        fim = extra["fim"]
        tri[fim] = (float(extra["val"]), extra.get("filed", ""), "PRESS_RELEASE", "")
        fonte_extra[fim] = {"fonte": extra.get("fonte"), "url": extra.get("url")}
    fins = sorted(tri)
    if len(fins) < 4:
        return {"status": "incompleto", "motivo": f"só {len(fins)} trimestre(s) na SEC"}
    ultimos = fins[-4:]
    if not base_acoes.consecutivos(ultimos):
        return {"status": "incompleto", "motivo": "trimestres da SEC não são consecutivos"}
    if (hoje - ultimos[-1]).days > CONTABIL_IDADE_MAX:
        return {"status": "incompleto", "motivo": f"último trimestre na SEC termina em {ultimos[-1]:%d/%m/%Y}"}
    soma = round(sum(tri[f][0] for f in ultimos), 4)
    trimestres = []
    for f in ultimos:
        item = {"fim": f"{f:%d/%m/%Y}", "lpa": round(tri[f][0], 4), "form": tri[f][2]}
        if tri[f][3]:       # documento do XBRL de onde saiu o número: vira o link do trimestre (contabil_eua)
            item.update(accn=tri[f][3], filed=tri[f][1])
        if f in fonte_extra:
            item.update(fonte=fonte_extra[f].get("fonte"), url=fonte_extra[f].get("url"))
        trimestres.append(item)
    res = {"status": "ok", "lpa_12m": soma, "trimestres": trimestres,
           "fonte": f"SEC {_balancos(t['form'] for t in trimestres)}, lucro por ação diluído (GAAP)",
           "data": _data_br(max(tri[f][1] for f in ultimos)), "atualizado": f"{hoje:%d/%m/%Y}"}
    anual = anuais.get((inicio.get(ultimos[0]), ultimos[-1]))
    if anual is not None and ultimos[-1] not in fonte_extra:
        res["lpa_12m"] = round(anual, 4)
        res["soma_trimestres"] = soma
        res["ttm_regra"] = "ano fiscal completo: LPA anual oficial do 10-K"
        if abs(res["lpa_12m"] - soma) >= 0.005:
            # revisão manual 09/12/2026 (AAPL 8,97 x 8,98): deixar a diferença explícita, sem
            # inventar causa (CLAUDE.md 2.1) - só os dois números e qual regra decidiu
            res["nota_ttm"] = (f"Soma dos 4 trimestres = {soma:.2f}; LPA anual oficial do 10-K = "
                               f"{res['lpa_12m']:.2f} (diferença {abs(res['lpa_12m'] - soma):.2f}). "
                               "Ano fiscal completo: vale o anual oficial, não a soma.")
    q = [dict(q4[f], fim=f"{f:%d/%m/%Y}") for f in ultimos if f in q4]
    if q:
        res.update({k: v for k, v in q[-1].items() if k != "fim"}, q4_fim=q[-1]["fim"])
    return res


# ------------------------------------------------------------ 5º trimestre (comparação com o ano anterior)
# Pedido do usuário (16/12/2026): além dos 4 trimestres do TTM, guardar o MESMO trimestre do ano
# anterior ao último (LPA) e os 5 últimos trimestres de receita, direto do XBRL da SEC, para os
# quadrinhos "Receita/Lucro por ação no trimestre" usarem dado oficial em vez do Yahoo.
TAGS_RECEITA = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax")


# lucro limpo dos EUA (28/12/2026, pedido do usuário): as duas linhas que mostram ajuda do imposto ou de ganho fora da operação
_ANTES_IMPOSTO = "IncomeLossFromContinuingOperationsBeforeIncomeTaxes"
TAGS_LUCRO_LIMPO = {"antes_imposto": (_ANTES_IMPOSTO + "ExtraordinaryItemsNoncontrollingInterest",
                                      _ANTES_IMPOSTO + "MinorityInterestAndIncomeLossFromEquityMethodInvestments"),
                    "operacional": ("OperatingIncomeLoss",)}


def _link_filing_sec(cik: str | None, accn: str | None) -> str:
    """Pasta do filing na SEC EDGAR (fonte rastreável de cada número do XBRL)."""
    if not cik or not accn:
        return ""
    return f"https://www.sec.gov/Archives/edgar/data/{int(base_acoes.cik_do_documento(cik, accn))}/{accn.replace('-', '')}/"


def _com_link_do_filing(gaap: dict, cik: str | None) -> dict:
    """Trimestre lido do XBRL leva o link e a data do 10-Q/10-K de onde o número saiu (23/12/2026: o link ficava
    vazio). O que já tem link próprio (press release, 4º tri do release) não muda."""
    tri = []
    for t in gaap["trimestres"]:
        link = "" if t.get("url") else _link_filing_sec(cik, t.get("accn"))
        tri.append({**t, "url": link, "data": _data_br(t.get("filed", ""))} if link else t)
    return {**gaap, "trimestres": tri}


def trimestrais_sec(fatos: dict, tag: str, unidade: str, q4_rel: dict | None = None) -> dict:
    """Valor de cada trimestre (3 meses) de uma tag do XBRL da SEC: {fim: {"val", "filed", "form",
    "accn"}}. Mesma regra do TTM (REGRA 3): 4º tri = ano - 9 meses do mesmo ano fiscal, salvo release
    explícito em q4_release.json (só para LPA). Reapresentação mais recente do mesmo período ganha."""
    eps = _fatos_tag(fatos, tag, unidade)
    por_periodo = {}
    for e in eps:
        if e.get("form") not in base_acoes.FORMS_BALANCO or "start" not in e or "end" not in e:
            continue
        ini, fim = _data(e["start"]), _data(e["end"])
        if not ini or not fim:
            continue
        if (ini, fim) not in por_periodo or e.get("filed", "") > por_periodo[(ini, fim)].get("filed", ""):
            por_periodo[(ini, fim)] = e
    tri, longos = {}, []
    for (ini, fim), e in por_periodo.items():
        dias = (fim - ini).days
        reg = {"val": float(e["val"]), "filed": e.get("filed", ""), "form": e.get("form", ""), "accn": e.get("accn", "")}
        if 80 <= dias <= 100:
            tri[fim] = reg
        elif base_acoes.NOVE_MESES[0] <= dias <= base_acoes.NOVE_MESES[1] or 350 <= dias <= 380:
            longos.append((ini, fim, dias, reg))
    for ini, fim, dias, reg in longos:
        if dias < 350 or fim in tri:
            continue
        nove = next((l for l in longos if l[0] == ini and base_acoes.NOVE_MESES[0] <= l[2] <= base_acoes.NOVE_MESES[1]), None)
        if nove:
            rel = (q4_rel or {}).get(f"{fim:%d/%m/%Y}")
            val = float(rel["lpa"]) if rel and rel.get("lpa") is not None else reg["val"] - _nove_meses(eps, nove[0], nove[1], reg["filed"])
            tri[fim] = {**reg, "val": val, "q4": "release" if rel else "10-K - 9 meses",
                        "url_release": (rel or {}).get("url", "")}
    return tri


def _ano_antes(tri: dict, fim_ultimo: dt.date):
    """Fim do mesmo trimestre do ano anterior (350-380 dias antes do último), ou None."""
    alvos = [f for f in tri if 350 <= (fim_ultimo - f).days <= 380]
    return max(alvos) if alvos else None


def trimestres_anteriores_sec(lpa: dict, gaap: dict, cik: str | None) -> list[dict]:
    """Os 4 trimestres GAAP imediatamente ANTERIORES aos 4 do TTM (pedido do usuário, 19/12/2026: regra 2
    do card de futuro, `tela.modos._ttm_ano_antes`). Junto com o TTM formam 8 trimestres consecutivos;
    a soma deles é o TTM de 12 meses atrás. Só trimestres reais do XBRL, um a um (4º tri pela REGRA 3,
    como no TTM), nunca o LPA do ano fiscal. Faltou algum ou as datas não são consecutivas: lista vazia."""
    fins_ttm = [_data(t.get("fim")) for t in gaap.get("trimestres") or []]
    if len(fins_ttm) < 4 or not all(fins_ttm):
        return []
    fins = sorted(f for f in lpa if f < fins_ttm[-4])[-4:]
    if len(fins) < 4 or not base_acoes.consecutivos(fins + [fins_ttm[-4]]):
        return []
    return [{"fim": f"{f:%d/%m/%Y}", "lpa": round(lpa[f]["val"], 4), "tipo": "GAAP",
             "fonte": f"SEC {lpa[f]['form']} (GAAP)" + (f", 4º tri = {lpa[f]['q4']}" if lpa[f].get("q4") else ""),
             "url": lpa[f].get("url_release") or _link_filing_sec(cik, lpa[f].get("accn")),
             "accn": lpa[f].get("accn", ""), "data": _data_br(lpa[f].get("filed", ""))} for f in fins]


def lucro_limpo_sec(fatos: dict, cik: str | None, fim: dt.date) -> dict:
    """{"fim", "fim_antes", "antes_imposto", "antes_imposto_antes", "operacional", "operacional_antes", "fonte", "url", "url_antes"}: o trimestre
    que termina em `fim` contra o mesmo de um ano antes, em dólares, cada par da MESMA linha do XBRL. Só guarda, ainda não muda etapa nenhuma
    (os números precisam ser vistos antes). Sem o par do lucro antes do imposto: {}; sem o da operação (bancos), só ele falta."""
    saida = {}
    for campo, tags in TAGS_LUCRO_LIMPO.items():
        for tag in tags:
            tri = trimestrais_sec(fatos, tag, "USD")
            f_antes = _ano_antes(tri, fim) if fim in tri else None
            if not f_antes:
                continue
            a, b = tri[fim], tri[f_antes]
            saida.update({campo: round(a["val"], 2), f"{campo}_antes": round(b["val"], 2)})
            if campo == "antes_imposto":
                saida.update(fim=f"{fim:%d/%m/%Y}", fim_antes=f"{f_antes:%d/%m/%Y}", fonte=f"SEC {_balancos((a['form'], b['form']))}, lucro antes do imposto ({tag})",
                             url=_link_filing_sec(cik, a.get("accn")), url_antes=_link_filing_sec(cik, b.get("accn")))
            break
        if "antes_imposto" not in saida:
            saida.update(_antes_do_imposto_pela_soma(fatos, cik, fim))
            if not saida:
                return {}
    return saida


def _antes_do_imposto_pela_soma(fatos: dict, cik: str | None, fim: dt.date) -> dict:
    """Sem a linha pronta no XBRL (COST, SHOP, UPST, 29/12/2026): lucro líquido + imposto do mesmo trimestre e do mesmo documento, que é a
    própria conta do balanço ao contrário. Com operação descontinuada a conta não fecha: não calcula."""
    imposto = trimestrais_sec(fatos, "IncomeTaxExpenseBenefit", "USD")
    if fim in trimestrais_sec(fatos, "IncomeLossFromDiscontinuedOperationsNetOfTax", "USD"):
        return {}
    for tag in ("ProfitLoss", "NetIncomeLoss"):
        lucro = trimestrais_sec(fatos, tag, "USD")
        antes = _ano_antes(lucro, fim) if fim in lucro else None
        if not antes or any(f not in imposto or imposto[f].get("accn") != lucro[f].get("accn") for f in (fim, antes)):
            continue
        a, b = lucro[fim], lucro[antes]
        return {"antes_imposto": round(a["val"] + imposto[fim]["val"], 2), "antes_imposto_antes": round(b["val"] + imposto[antes]["val"], 2),
                "fim": f"{fim:%d/%m/%Y}", "fim_antes": f"{antes:%d/%m/%Y}",
                "fonte": f"SEC {_balancos((a['form'], b['form']))}, lucro líquido + imposto de renda ({tag} + IncomeTaxExpenseBenefit)",
                "url": _link_filing_sec(cik, a.get("accn")), "url_antes": _link_filing_sec(cik, b.get("accn"))}
    return {}


TAGS_LUCRO_12M = ("NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic")
TAGS_LUCRO_12M_CONTINUAS = ("IncomeLossFromContinuingOperationsAttributableToParent", "IncomeLossFromContinuingOperations")


TAGS_ACOES_MEDIAS = ("WeightedAverageNumberOfDilutedSharesOutstanding", "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
                     "WeightedAverageNumberOfSharesOutstandingBasic")
LUCRO_X_LPA = (0.80, 1.25)     # folga: recompra, emissão no ano, dividendo de ação preferencial e LPA arredondado


def _acoes_medias_sec(fatos: dict, fim: dt.date) -> float | None:
    """Média de ações do período mais curto que termina em `fim`. No 4º tri é a do ano: média não se obtém por subtração."""
    for tag in TAGS_ACOES_MEDIAS:
        achados = [(fim - _data(e["start"]), e.get("filed", ""), float(e["val"])) for e in _fatos_tag(fatos, tag, "shares")
                   if e.get("form") in base_acoes.FORMS_BALANCO and e.get("start") and _data(e.get("end")) == fim and e.get("val")]
        if achados:
            curto = min(a[0] for a in achados)
            return max((a for a in achados if a[0] == curto), key=lambda a: a[1])[2]
    return None


def lucro_12m_sec(fatos: dict, gaap: dict, cik: str | None) -> dict:
    """{"valor", "fim", "fonte", "url"}: lucro líquido da empresa (não por ação) nos MESMOS 4 trimestres do LPA de 12 meses, em dólares
    (29/12/2026, pedido do usuário). Com operações descontinuadas, só as que continuam, como o LPA (CLAUDE.md 2.4). Falta um trimestre, ou o
    lucro não combina com o LPA vezes o número de ações (29/12/2026: GE, ANET e CAT saíam com 26% a 74% do lucro real): {}."""
    fins = [_data(t.get("fim")) for t in gaap.get("trimestres") or []]
    if len(fins) != 4 or not all(fins) or gaap.get("lpa_12m") is None:
        return {}
    for tag in TAGS_LUCRO_12M_CONTINUAS if gaap.get("tem_descontinuadas") else TAGS_LUCRO_12M:
        tri = trimestrais_sec(fatos, tag, "USD")
        if any(f not in tri for f in fins):
            continue
        valor = round(sum(tri[f]["val"] for f in fins), 2)
        acoes = _acoes_medias_sec(fatos, fins[-1])
        if not acoes or not gaap["lpa_12m"] or not LUCRO_X_LPA[0] <= valor / gaap["lpa_12m"] / acoes <= LUCRO_X_LPA[1]:
            continue
        return {"valor": valor, "fim": f"{fins[-1]:%d/%m/%Y}", "fonte": f"SEC {_balancos(tri[f]['form'] for f in fins)}, lucro líquido ({tag})",
                "url": _link_filing_sec(cik, tri[fins[-1]].get("accn"))}
    return {}


def _linha_receita(fim: dt.date, r: dict, cik: str | None) -> dict:
    return {"fim": f"{fim:%d/%m/%Y}", "valor": round(r["val"], 2), "form": r["form"], "url": _link_filing_sec(cik, r.get("accn")),
            "data": _data_br(r.get("filed", "")), **({"q4": r["q4"]} if r.get("q4") else {})}


def quinto_trimestre_sec(fatos: dict, cik: str | None, gaap: dict, ticker: str | None = None) -> dict:
    """Campos extras para o registro de contabil_sec.json: `trimestre_ano_antes` (LPA GAAP do mesmo
    trimestre do ano anterior ao último da janela) e `receita_trimestres` (5 trimestres consecutivos
    de receita, terminando no mesmo trimestre do LPA). Só entra o que a SEC tem; nada é estimado."""
    saida = {}
    if gaap.get("status") != "ok" or not gaap.get("trimestres"):
        return saida
    fim_ultimo = _data(gaap["trimestres"][-1]["fim"])
    if not fim_ultimo:
        return saida
    tag = gaap.get("tag_lpa") or (TAG_LPA_CONTINUAS if gaap.get("tem_descontinuadas") else TAG_LPA_TOTAL)
    lpa = trimestrais_sec(fatos, tag, "USD/shares", q4_release_cfg(ticker))
    f_antes = _ano_antes(lpa, fim_ultimo)
    if f_antes:
        r = lpa[f_antes]
        saida["trimestre_ano_antes"] = {
            "fim": f"{f_antes:%d/%m/%Y}", "lpa": round(r["val"], 4), "tipo": "GAAP",
            "fonte": f"SEC {r['form']} (GAAP)" + (f", 4º tri = {r['q4']}" if r.get("q4") else ""),
            "url": r.get("url_release") or _link_filing_sec(cik, r.get("accn")), "data": _data_br(r.get("filed", ""))}
    if limpo := lucro_limpo_sec(fatos, cik, fim_ultimo):
        saida["lucro_limpo"] = limpo
    if lucro := lucro_12m_sec(fatos, gaap, cik):
        saida["lucro_12m_total"] = lucro
    ant = trimestres_anteriores_sec(lpa, gaap, cik)
    if ant:
        saida["trimestres_anteriores"] = ant
    melhor = None
    for tag_r in TAGS_RECEITA:
        rec = trimestrais_sec(fatos, tag_r, "USD")
        if fim_ultimo not in rec:
            continue
        fins = sorted(f for f in rec if f <= fim_ultimo)[-5:]
        if len(fins) == 5 and base_acoes.consecutivos(fins) \
                and 350 <= (fim_ultimo - fins[0]).days <= 380:
            melhor = (tag_r, rec, fins)
            break
    if melhor:
        tag_r, rec, fins = melhor
        saida["receita_trimestres"] = [_linha_receita(f, rec[f], cik) for f in fins]
        saida["receita_fonte"] = f"SEC {_balancos(rec[f]['form'] for f in fins)}, receita ({tag_r})"
    return saida


def lpa_ttm_sec(fatos: dict, hoje: dt.date, ticker: str | None = None, extra_total: dict | None = None) -> dict:
    """LPA diluído (GAAP) dos últimos 12 meses = soma dos últimos 4 trimestres dos 10-Q/10-K.

    REGRA 1 (travada): sempre GAAP. REGRA 2 (travada): se a empresa tem operações descontinuadas (o LPA de
    operações contínuas existe e difere do total), usa o de operações CONTÍNUAS, marca tem_descontinuadas e
    guarda o total em lpa_12m_total; sem descontinuadas, o total. REGRA 3: ver _ttm_tag_sec.
    `extra_total` (issue #54): trimestre extra achado fora do XBRL (ver _ttm_tag_sec), só aplicado ao
    LPA total (o press release não separa operações contínuas/descontinuadas da mesma forma que o XBRL).
    Devolve {"status": "ok", "lpa_12m", "trimestres", ...} ou {"status": "incompleto", "motivo"}."""
    q4_rel = q4_release_cfg(ticker)
    total = _ttm_tag_sec(fatos, hoje, TAG_LPA_TOTAL, q4_rel, extra=extra_total)
    cont = _ttm_tag_sec(fatos, hoje, TAG_LPA_CONTINUAS, q4_rel)
    if cont.get("status") == "ok" and total.get("status") == "ok" \
            and [t["fim"] for t in cont["trimestres"]] == [t["fim"] for t in total["trimestres"]]:
        fins = [f"{_data(t['fim']):%Y-%m-%d}" for t in cont["trimestres"]]
        if base_acoes.continuas_misturadas(_fatos_tag(fatos, TAG_LPA_CONTINUAS, "USD/shares"), fins):
            return {**total, "nota": "Operações contínuas reapresentadas só em parte dos trimestres: LPA total (GAAP)."}
        if abs(cont["lpa_12m"] - total["lpa_12m"]) >= 0.005:
            return {**cont, "tem_descontinuadas": True, "lpa_12m_total": total["lpa_12m"],
                    "fonte": "SEC 10-Q/10-K, lucro por ação diluído de operações contínuas (GAAP)",
                    "nota": f"Tem operações descontinuadas: LPA total (GAAP) {total['lpa_12m']:.2f} só como nota."}
        return total
    if total.get("status") != "ok" and cont.get("status") == "ok":
        # `tag_lpa`: o ano anterior tem de sair da MESMA linha (ABNB só marca a de operações contínuas)
        return {**cont, "tag_lpa": TAG_LPA_CONTINUAS, "fonte": "SEC 10-Q/10-K, lucro por ação diluído de operações contínuas (GAAP)"}
    if total.get("status") == "incompleto" and total.get("motivo", "").startswith("SEC sem"):
        return {"status": "incompleto", "motivo": "SEC sem EarningsPerShareDiluted"}
    return total


# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# utils.fetch_guidance (ou faz monkeypatch neles aqui) continua funcionando.
from utils.sec_eps_trimestre import (  # noqa: E402,F401
    RE_EPS_AJUSTADO_TRI,
    RE_NAO_TRIMESTRE,
    extrair_eps_ajustado_trimestre,
    RE_EPS_GAAP_FRASE,
    RE_EPS_GAAP_TABELA,
    RE_FIM_TRIMESTRE,
    MESES_EN,
    extrair_eps_gaap_trimestre,
    extrair_fim_trimestre,
)


# ------------------------------------------------------------ LPA GAAP do trimestre pendente (issue #54)


def _trimestre_pendente_gaap(cik: str, cab: dict, apos: dt.date, *, nome: str | None = None,
                             buscar_docs=None, ler=None) -> dict | None:
    """REGRA TRAVADA (issue #54): quando a janela de 4 trimestres do XBRL retrocederia para antes do
    trimestre mais recente já salvo, procura esse trimestre no press release/8-K/6-K mais novo (nunca
    um 10-Q/10-K: esses já teriam entrado pelo XBRL). `apos` = fim do último trimestre já confirmado
    (XBRL ou o próprio já salvo). Só aceita um documento cujo "quarter ended" seja de 80 a 100 dias
    depois de `apos` (mesma janela trimestral usada no resto do robô) e que tenha LPA GAAP do
    trimestre no texto - nunca inventa a data nem o valor. Do mais novo para o mais antigo."""
    buscar_docs = buscar_docs or documentos_sec_periodo
    ler = ler or anexo_sec
    docs = buscar_docs(cik, cab, apos + dt.timedelta(days=55), apos + dt.timedelta(days=150))
    for doc in sorted(docs, key=lambda d: d["data"], reverse=True):
        if doc["form"] not in ("8-K", "6-K"):
            continue
        try:
            lido = ler(doc, cab)
        except Exception:  # noqa: BLE001
            continue
        if not lido:
            continue
        link, texto = lido
        fim = extrair_fim_trimestre(texto)
        if not fim or not base_acoes.consecutivos([apos, fim]):
            continue
        lpa = extrair_eps_gaap_trimestre(texto)
        if lpa is None:
            continue
        return {"fim": fim, "val": lpa, "filed": doc["data"],
                "fonte": f"{nome or 'Empresa'} press release de resultados (GAAP), "
                         f"Form {doc['form']} Exhibit 99.1 de {_data_br(doc['data'])}",
                "url": link}
    return None


def _ultimo_fim_ttm(reg: dict | None) -> dt.date | None:
    """Fim do trimestre mais recente de um registro de contábil 12m (salvo ou recém-calculado)."""
    tri = (reg or {}).get("trimestres") or []
    fins = [d for d in (_data(t.get("fim")) for t in tri) if d]
    return max(fins) if fins else None


def _sem_retrocesso_de_janela(gaap: dict, anterior: dict | None, fatos: dict, hoje: dt.date, ticker: str,
                              cik: str, nome: str, cab: dict, *, buscar_pendente=None) -> dict:
    """REGRA TRAVADA (issue #54): a janela de 4 trimestres NUNCA pode retroceder para um trimestre mais
    antigo que o já salvo anteriormente em contabil_sec.json - mesmo princípio já aplicado ao guidance e
    ao resto do TTM ("nunca usa documento mais antigo que o mais novo ... nem mais antigo que o já
    salvo"). Se o XBRL (10-Q/10-K) ainda não tem o trimestre mais recente já conhecido, tenta achar esse
    trimestre no press release/8-K/6-K (mesma hierarquia de fonte já usada no projeto). Sem isso,
    MANTÉM o valor anterior (MANTIDO_TTM_ANTERIOR, já documentado no CLAUDE.md) em vez de aceitar uma
    janela mais antiga."""
    fim_anterior = _ultimo_fim_ttm(anterior)
    if not fim_anterior:
        return gaap
    fim_novo = _ultimo_fim_ttm(gaap) if gaap.get("status") == "ok" else None
    if fim_novo and fim_novo >= fim_anterior:
        return gaap
    buscar_pendente = buscar_pendente or _trimestre_pendente_gaap
    pendente = buscar_pendente(cik, cab, fim_novo or (fim_anterior - dt.timedelta(days=91)), nome=nome)
    if pendente:
        novo = lpa_ttm_sec(fatos, hoje, ticker, extra_total=pendente)
        if novo.get("status") == "ok" and (_ultimo_fim_ttm(novo) or dt.date.min) >= fim_anterior:
            return novo
    return {"status": "mantido_ttm_anterior",
            "motivo": (f"SEC (10-Q/10-K) ainda não tem o trimestre mais recente já salvo "
                       f"({fim_anterior:%d/%m/%Y}), e nenhum press release/8-K com esse trimestre foi "
                       "confirmado - mantido o valor anterior em vez de retroceder a janela.")}


def contabil_ajustado(gaap: dict, ajustados: dict) -> dict:
    """REGRA 1 (travada): a tela usa SEMPRE o LPA GAAP de 12 meses (lpa_12m). O LPA AJUSTADO do press release
    (8-K Exhibit 99.1) NUNCA vai para o campo principal: só aparece como lpa_ajustado (soma dos 4 trimestres,
    quando os 4 têm ajustado), com nota.

    gaap: resultado de lpa_ttm_sec (dá os 4 trimestres e o GAAP de cada um).
    ajustados: {"DD/MM/AAAA" (fim do trimestre): {"lpa", "fonte", "data", "url"}}."""
    if gaap.get("status") != "ok":
        return gaap
    tri = []
    for t in gaap["trimestres"]:
        a = ajustados.get(t["fim"])
        # issue #54: trimestre achado fora do XBRL (press release/8-K, 10-Q/10-K formal ainda não protocolado)
        # carrega sua própria fonte/url - nunca "SEC 10-Q/10-K", que seria uma fonte que esse trimestre não tem.
        fonte_tri = t.get("fonte") or f"SEC {t.get('form') or '10-Q/10-K'} (GAAP)"
        tri.append({"fim": t["fim"], "lpa": t["lpa"], "tipo": "GAAP", "fonte": fonte_tri,
                    "data": t.get("data") or gaap.get("data", ""), "url": t.get("url", ""),
                    **({"lpa_ajustado": round(float(a["lpa"]), 4), "fonte_ajustado": a.get("fonte", "SEC 8-K Exhibit 99.1"),
                        "url_ajustado": a.get("url", "")} if a and a.get("lpa") is not None else {})})
    extras = {k: gaap[k] for k in ("tem_descontinuadas", "lpa_12m_total", "nota", "soma_trimestres", "ttm_regra", "nota_ttm",
                                   "q4_calculado", "q4_release", "q4_usado", "q4_fonte", "q4_url", "q4_fim",
                                   "do_comunicado", "q4_do_comunicado") if k in gaap}
    res = {"status": "ok", "base": "GAAP", "lpa_12m": gaap["lpa_12m"], "trimestres": tri, "trimestres_gaap": len(tri),
           "fonte": gaap.get("fonte", "SEC 10-Q/10-K, lucro por ação diluído (GAAP)"), "data": gaap.get("data", ""),
           "atualizado": gaap.get("atualizado", ""), **extras}
    if all("lpa_ajustado" in t for t in tri):
        res["lpa_ajustado"] = round(sum(t["lpa_ajustado"] for t in tri), 4)
        res["nota_ajustado"] = ("LPA ajustado (8-K Exhibit 99.1) só como nota; a tela usa o GAAP. "
                                f"Ajustado 12m: {res['lpa_ajustado']:.2f}.")
    return res


def ajustados_sec(cik: str, cab: dict, fins: list[str], *, buscar_docs=None, ler=None) -> dict:
    """Para cada fim de trimestre, o 8-K de resultado (2.02) dos 100 dias seguintes e o LPA ajustado do release."""
    buscar_docs = buscar_docs or documentos_sec_periodo
    ler = ler or anexo_sec
    saida = {}
    for fim in fins:
        d = _data(fim)
        for doc in buscar_docs(cik, cab, d + dt.timedelta(days=1), d + dt.timedelta(days=100)):
            if doc["form"] not in ("8-K", "6-K"):
                continue
            try:
                lido = ler(doc, cab)
            except Exception:  # noqa: BLE001
                continue
            if not lido:
                continue
            v = extrair_eps_ajustado_trimestre(lido[1])
            if v is not None:
                saida[fim] = {"lpa": v, "fonte": f"SEC Form {doc['form']} Exhibit 99.1 de {_data_br(doc['data'])}, LPA Ajustado",
                              "data": _data_br(doc["data"]), "url": lido[0]}
                break
    return saida


CAMPOS_ANO_ANTES = ("trimestre_ano_antes", "trimestres_anteriores")


def fatos_sec(ticker: str, cik: str, cab: dict, *, anual: bool = False) -> dict:
    """companyfacts da empresa, com o cadastro anterior (Exxon) e o lucro da classe do ticker (Visa, Berkshire) quando for o caso."""
    fatos = base_acoes.fatos_da_empresa(cik, lambda c: _get_sec(f"{SEC_DADOS}/api/xbrl/companyfacts/CIK{c}.json", cab).json())
    return lpa_por_classe.com_a_classe(ticker, cik, fatos, lambda: submissions_sec(cik, cab), lambda url: _get_sec(url, cab).content.decode("utf-8"), anual=anual)


def _conhecidos(fatos: dict, gaap: dict, ticker: str) -> dict | None:
    """Valores oficiais que provam a linha do comunicado (utils/lucro_do_comunicado.py) para o trimestre seguinte ao último da SEC."""
    lpa = trimestrais_sec(fatos, TAG_LPA_TOTAL, "USD/shares", q4_release_cfg(ticker))
    fins = [_data(t["fim"]) for t in gaap["trimestres"]]
    if any(f not in lpa for f in fins):
        return None
    c = {"apos": fins[-1], "ano_antes_fim": fins[0], "ano_antes": lpa[fins[0]]["val"], "ultimos": [lpa[f]["val"] for f in fins[1:]],
         "ano_antes_calculado": lpa[fins[0]].get("q4") == "10-K - 9 meses"}
    periodos = [(_data(e["start"]), _data(e["end"]), e) for e in _fatos_tag(fatos, TAG_LPA_TOTAL, "USD/shares")
                if e.get("form") in base_acoes.FORMS_BALANCO and e.get("start") and e.get("end")]
    recente = lambda xs: max(xs, key=lambda e: e.get("filed", ""), default=None)
    ano = recente([e for i, f, e in periodos if f == fins[0] and 350 <= (f - i).days <= 380])
    nove = recente([e for i, f, e in periodos if f == fins[-1] and base_acoes.NOVE_MESES[0] <= (f - i).days <= base_acoes.NOVE_MESES[1]])
    if ano and nove:            # o trimestre que falta fecha o ano fiscal
        c.update(anual_antes=float(ano["val"]), nove_meses=float(nove["val"]))
    return c


def _com_o_comunicado(gaap: dict, fatos: dict, hoje: dt.date, ticker: str, cik: str, nome: str, cab: dict, *,
                      buscar_docs=None, ler=None) -> dict | None:
    """Janela com o trimestre já divulgado no 8-K e ainda sem 10-Q/10-K (ADBE, 24/12/2026). None = fica a da SEC, com o motivo no log."""
    if gaap.get("status") != "ok" or gaap.get("tem_descontinuadas") or gaap.get("tag_lpa"):
        return None
    apos = _ultimo_fim_ttm(gaap)
    if not apos or (hoje - apos).days < base_acoes.ENTRE_TRIMESTRES[0]:
        return None
    buscar_docs, ler = buscar_docs or documentos_sec_periodo, ler or anexo_sec
    docs = [d for d in buscar_docs(cik, cab, apos + dt.timedelta(days=base_acoes.ENTRE_TRIMESTRES[0]), hoje) if d["form"] == "8-K"]
    conhecidos = _conhecidos(fatos, gaap, ticker) if docs else None
    if not conhecidos:
        return None
    for doc in reversed(docs):
        try:
            lido = ler(doc, cab)
        except Exception as e:  # noqa: BLE001
            log.info("  %s: comunicado de %s não abriu (%s)", ticker, _data_br(doc["data"]), e.__class__.__name__)
            continue
        achado, motivo = lucro_do_comunicado.ler(lido[1], conhecidos, _data(doc["data"])) if lido else (None, "sem Exhibit 99.1")
        if not achado:
            log.info("  %s: comunicado de %s não usado: %s", ticker, _data_br(doc["data"]), motivo)
            continue
        fonte = f"{nome or ticker}, comunicado de resultados de {_data_br(doc['data'])} (SEC 8-K Exhibit 99.1, GAAP)"
        novo = lpa_ttm_sec(fatos, hoje, ticker, extra_total={"fim": achado["fim"], "val": achado["lpa"], "filed": doc["data"], "fonte": fonte, "url": lido[0]})
        if novo.get("status") != "ok" or _ultimo_fim_ttm(novo) != achado["fim"] or novo.get("tem_descontinuadas"):
            continue
        novo.update(fonte="SEC 10-Q/10-K e 8-K Exhibit 99.1 (último trimestre), lucro por ação diluído (GAAP)", do_comunicado=True)
        for t in novo["trimestres"]:
            if t["form"] == "PRESS_RELEASE":
                t["filed"] = doc["data"]
        if "nove_meses" in conhecidos:
            novo.update(q4_calculado=None, q4_release=achado["lpa"], q4_usado=achado["lpa"], q4_fonte=fonte, q4_url=lido[0],
                        q4_fim=f"{achado['fim']:%d/%m/%Y}", q4_do_comunicado=True)
            if achado["ano"] is not None:
                novo.update(q4_calculado=round(achado["ano"] - conhecidos["nove_meses"], 4), soma_trimestres=novo["lpa_12m"],
                            lpa_12m=achado["ano"], ttm_regra="ano fiscal completo: LPA anual do comunicado (10-K ainda não entregue)")
        novo["ano_antes_comunicado"] = {"fim": f"{conhecidos['ano_antes_fim']:%d/%m/%Y}", "lpa": achado["ano_antes"], "tipo": "GAAP",
                                        "fonte": fonte + ", coluna do ano anterior", "url": lido[0], "data": _data_br(doc["data"])}
        novo["receita_comunicado"] = _receita_do_comunicado(fatos, cik, achado["fim"], doc, lido)
        return novo
    return None


def _receita_do_comunicado(fatos: dict, cik: str, fim: dt.date, doc: dict, lido: tuple) -> dict:
    """`receita_trimestres` com o último trimestre lido no comunicado e os 4 anteriores do balanço oficial. {} = sem prova."""
    for tag in TAGS_RECEITA:
        rec = trimestrais_sec(fatos, tag, "USD")
        fins = sorted(f for f in rec if f < fim)[-4:]
        if len(fins) < 4 or not base_acoes.consecutivos([*fins, fim]) or not 350 <= (fim - fins[0]).days <= 380 or rec[fins[0]]["val"] <= 0:
            continue
        valor = lucro_do_comunicado.ler_receita(lido[1], rec[fins[0]]["val"], rec[fins[-1]]["val"], [r["val"] for r in rec.values()])
        if valor is None:
            continue
        linhas = [_linha_receita(f, rec[f], cik) for f in fins]
        linhas.append({"fim": f"{fim:%d/%m/%Y}", "valor": round(valor, 2), "form": "8-K", "url": lido[0], "data": _data_br(doc["data"])})
        return {"receita_trimestres": linhas,
                "receita_fonte": f"SEC {_balancos(rec[f]['form'] for f in fins)} e 8-K Exhibit 99.1 (último trimestre), receita ({tag})"}
    return {}


def contabil_eua(ticker: str, hoje: dt.date, *, cabecalho=cabecalho_sec, buscar_cik=cik_do_ticker,
                 anterior: dict | None = None, buscar_pendente=None, ler_comunicado=None) -> dict:
    """`anterior` (issue #54): o registro já salvo para o ticker em contabil_sec.json, só para a trava
    de não-retrocesso (_sem_retrocesso_de_janela) - nunca usado para outra coisa."""
    cab = cabecalho()
    if not cab:
        return {"status": "incompleto", "motivo": "sem SEC_CONTACT_EMAIL"}
    empresa = buscar_cik(ticker, cab)
    if not empresa:
        return {"status": "incompleto", "motivo": "ticker não encontrado na SEC"}
    cik, nome = empresa
    fatos = fatos_sec(ticker, cik, cab)
    gaap = lpa_ttm_sec(fatos, hoje, ticker)
    classe = lpa_por_classe.CLASSES.get(ticker.upper())
    if classe:              # o comunicado traz o lucro de várias classes: trimestre novo só pelo balanço, nunca pelo texto
        buscar_pendente = buscar_pendente or (lambda *a, **k: None)
        if gaap.get("status") == "ok":
            gaap["fonte"] = f"SEC 10-Q/10-K, {classe['nome']} (GAAP)"
    else:
        gaap = (ler_comunicado or _com_o_comunicado)(gaap, fatos, hoje, ticker, cik, nome, cab) or gaap
    gaap = _sem_retrocesso_de_janela(gaap, anterior, fatos, hoje, ticker, cik, nome, cab,
                                     buscar_pendente=buscar_pendente)
    if gaap.get("status") != "ok":
        if gaap.get("status") == "mantido_ttm_anterior" and any(not (anterior or {}).get(c) for c in CAMPOS_ANO_ANTES):
            # último trimestre veio do comunicado (CTAS, NKE): o do ano anterior já está na SEC, completa sem mexer no resto
            gaap["completar"] = {k: v for k, v in quinto_trimestre_sec(fatos, cik, anterior, ticker).items() if k in CAMPOS_ANO_ANTES}
        return gaap
    gaap = _com_link_do_filing(gaap, cik)
    res = contabil_ajustado(gaap, ajustados_sec(cik, cab, [t["fim"] for t in gaap["trimestres"]]))
    quinto = quinto_trimestre_sec(fatos, cik, gaap, ticker)
    if gaap.get("ano_antes_comunicado"):        # as duas colunas do mesmo documento
        quinto["trimestre_ano_antes"] = gaap["ano_antes_comunicado"]
        if not quinto.get("receita_trimestres"):
            quinto.update(gaap.get("receita_comunicado") or {})
    return {**res, **quinto}


BRASILIA = dt.timezone(dt.timedelta(hours=-3))       # Brasília não tem horário de verão
MESES = ("jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez")
CAMPOS_ATUALIZACAO = ("atualizado_em", "trimestre_ref", "trimestre_data")
# marcação manual de revisão (ex.: correção de um ciclo anterior) - nunca gerada por este robô, mas
# também NUNCA apagada por ele: mesma regra já travada pro ttm_auto.py (CAMPOS_MARCACAO lá).
CAMPOS_MARCACAO_MANUAL = ("last_updated", "updated_by", "source_date", "correcao")


def _preservar_marcacoes(atual: dict, novo: dict) -> dict:
    """Carrega pro `novo` registro qualquer marcação manual que já existia em `atual` e que a
    computação deste ciclo não trouxe - sem isso, toda vez que o robô roda de novo (status "ok")
    ele reescreve o registro inteiro a partir do zero e apaga essas marcações."""
    for campo in CAMPOS_MARCACAO_MANUAL:
        if campo in atual and campo not in novo:
            novo[campo] = atual[campo]
    # receita e lucro limpo já conferidos do MESMO último trimestre não somem se a leitura nova não os achou (CEG, 29/12/2026)
    if (_ultimo_fim_ttm(atual) or 0) == _ultimo_fim_ttm(novo):
        for campo in ("receita_trimestres", "receita_fonte", "lucro_limpo", "lucro_12m_total"):
            if atual.get(campo) and not novo.get(campo):
                novo[campo] = atual[campo]
    return _preservar_fontes_trimestre(atual, novo)


def _preservar_fontes_trimestre(atual: dict, novo: dict) -> dict:
    """Regressão do PR #174 (NVDA, 15/12/2026): quando o 10-Q entrou no XBRL, o trimestre que já
    tinha fonte de press release COM link virou "SEC 10-Q (GAAP)" com url vazia. Regra: mesmo
    trimestre (`fim`/`tri`) com o MESMO LPA e link já salvo -> o link não some; mantém fonte, url e
    data já salvas. Regra (pedido do usuário, 15/12/2026): mesmo trimestre (`fim`/`tri`) com o MESMO
    LPA -> fonte, url/link e data ficam como já estavam salvos (exceção: o salvo não tinha link e o
    novo tem - aí entra o link novo). Se TODOS os trimestres e o LPA 12m são iguais, a fonte e a
    data do registro também ficam. LPA diferente (reapresentação): vale o novo inteiro. Só a hora
    da leitura (`atualizado`/`atualizado_em`, a bolinha da tela) continua avançando."""
    antigos = {(t.get("fim") or t.get("tri")): t for t in atual.get("trimestres") or [] if isinstance(t, dict)}
    if not antigos:
        return novo
    todos_iguais = bool(novo.get("trimestres"))
    for t in novo.get("trimestres") or []:
        velho = antigos.get(t.get("fim") or t.get("tri")) if isinstance(t, dict) else None
        if not _mesmo_lpa(velho, t):
            todos_iguais = False
            continue
        if not (velho.get("url") or velho.get("link")) and (t.get("url") or t.get("link")):
            continue  # o salvo não tinha link: o novo melhora, não regride
        for campo in ("fonte", "url", "link", "data"):
            if campo in velho:
                t[campo] = velho[campo]
    if todos_iguais and len(antigos) == len(novo["trimestres"]) and _mesmo_lpa(atual, novo, "lpa_12m"):
        for campo in ("fonte", "data"):
            if campo in atual:
                novo[campo] = atual[campo]
    return novo


def _mesmo_lpa(a: dict | None, b: dict | None, campo: str = "lpa") -> bool:
    if not a or not b or a.get(campo) is None or b.get(campo) is None:
        return False
    return abs(float(a[campo]) - float(b[campo])) < 1e-4


def carimbo_atualizacao(c: dict, agora: dt.datetime) -> dict:
    """Indicador de atualização no fim do JSON: "17/11 18:32" (Brasília), "3T26" e "set/26".

    B3 já traz o trimestre em "tri" (ex. "3T26"); EUA só tem "fim" (DD/MM/AAAA) em cada trimestre,
    daí o trimestre é calculado a partir do mês, na mesma notação."""
    base = {k: v for k, v in c.items() if k not in CAMPOS_ATUALIZACAO}
    ultimo = (c.get("trimestres") or [{}])[-1]
    tri, fim = ultimo.get("tri"), None
    if tri:
        fim = fim_do_trimestre(tri)
    elif ultimo.get("fim"):
        fim = _data(ultimo["fim"])
        if fim:
            tri = f"{(fim.month - 1) // 3 + 1}T{fim:%y}"
    return {**base, "atualizado_em": agora.astimezone(BRASILIA).strftime("%d/%m %H:%M"),
            "trimestre_ref": tri, "trimestre_data": f"{MESES[fim.month - 1]}/{fim:%y}" if fim else None}


def aplicar_contabil_br(plano: list[dict], agora: dt.datetime | None = None) -> int:
    """Grava o contábil da B3. Pendente não apaga um valor bom já gravado: só registra o motivo.

    atualizado_em só muda quando a leitura dá certo: pendente mantém a hora da última leitura boa."""
    agora = agora or dt.datetime.now(BRASILIA)
    tab, n = _ler_json(ARQ_CONTABIL_BR, {}), 0
    for i in plano:
        c = i.get("contabil_br")
        if not c:
            continue
        atual = tab.get(i["ticker"]) or {}
        if c.get("status") == "ok":
            novo = _preservar_marcacoes(atual, carimbo_atualizacao(c, agora))
        elif c.get("status") == "sem_novidade":                # nada novo na CVM: só tira o erro de uma tentativa antiga
            novo = {k: v for k, v in atual.items() if k != "ultima_tentativa"}
        elif atual.get("status") != "ok":
            if not atual and not c.get("trimestres"):          # leitura sem número nenhum não cria registro: o motivo fica no log
                continue
            novo = c
        else:
            base = {k: v for k, v in atual.items() if k not in CAMPOS_ATUALIZACAO}
            novo = {**base, "ultima_tentativa": c.get("motivo"), **{k: atual[k] for k in CAMPOS_ATUALIZACAO if k in atual}}
        if novo != atual:
            tab[i["ticker"]] = novo
            n += 1
    if n:
        ARQ_CONTABIL_BR.write_text(json.dumps(dict(sorted(tab.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return n


def aplicar_contabil(plano: list[dict], agora: dt.datetime | None = None) -> int:
    """Grava o contábil da SEC. "incompleto" não apaga um valor bom já gravado, igual à B3:
    atualizado_em só muda quando a leitura dá certo."""
    agora = agora or dt.datetime.now(BRASILIA)
    tab, n = _ler_json(ARQ_CONTABIL, {}), 0
    for i in plano:
        c = i.get("contabil")
        if not c:
            continue
        atual = tab.get(i["ticker"]) or {}
        if c.get("status") == "ok":
            novo = _preservar_marcacoes(atual, carimbo_atualizacao(c, agora))
        elif atual.get("status") != "ok":
            continue           # sem número antes e agora: o motivo fica no log. SHEL entrava vazia e travava o PR das outras (29/12/2026)
        else:
            base = {k: v for k, v in atual.items() if k not in CAMPOS_ATUALIZACAO}
            novo = {**(c.get("completar") or {}), **base, "ultima_tentativa": c.get("motivo"), **{k: atual[k] for k in CAMPOS_ATUALIZACAO if k in atual}}
        if novo != atual:
            tab[i["ticker"]] = novo
            n += 1
    if n:
        ARQ_CONTABIL.write_text(json.dumps(dict(sorted(tab.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return n


# ------------------------------------------------------------ contábil 12 meses da B3 (release de resultados, CVM)
# leitura do lucro no texto: utils/contabil_br_leitura.py; aqui ficam os arquivos, a busca na CVM e a gravação
ARQ_CONTABIL_BR = RAIZ / "utils" / "contabil_br.json"
ARQ_CONTABIL_BR_CFG = RAIZ / "utils" / "contabil_br_config.json"   # ticker -> linha do lucro e nome da fonte
# fachada de compatibilidade: estes nomes moraram aqui; quem importa de
# utils.fetch_guidance (ou faz monkeypatch neles aqui) continua funcionando.
from utils.contabil_br_leitura import (  # noqa: E402,F401
    RE_TRI,
    trimestre_do_documento,
    fim_do_trimestre,
    tri_anterior,
    _valor_reais,
    RE_ACUMULADO,
    LUCRO_MINIMO,
    RE_RELATORIO,
    colunas_do_cabecalho,
    ler_lucro_trimestre,
    extrair_lucro_trimestre,
    RE_LINHA_AJUSTADA,
    contabil_br_de_trimestres,
)


def _trimestres_gravados(anterior: dict | None) -> dict[str, dict]:
    """Os 4 trimestres seguidos de um registro "ok" da B3, por nome ("3T26"); {} = lê tudo do zero."""
    tris = [dict(x) for x in (anterior or {}).get("trimestres") or [] if x.get("tri") and x.get("lucro") is not None]
    if (anterior or {}).get("status") != "ok" or len(tris) != 4 or any(tri_anterior(b["tri"]) != a["tri"] for a, b in zip(tris, tris[1:])):
        return {}
    return {x["tri"]: x for x in tris}


def contabil_br(ticker: str, hoje: dt.date, cfg: dict, *, buscar_cnpj=cnpj_do_ticker, buscar_docs=documentos_cvm,
                ler_pdf=texto_do_pdf, buscar_acoes=acoes_yahoo, registrar=None, ler_csv=None,
                anterior: dict | None = None, sem_numero: set | None = None) -> dict:
    """Lê o lucro do trimestre no release de cada um dos 4 últimos trimestres (documentos da CVM).

    `anterior` (registro já gravado, 26/12/2026): trimestre gravado não é relido; só abre documento de trimestre novo ou
    entregue DEPOIS da data gravada (reapresentação). Nada novo -> "sem_novidade" e o registro fica como está.
    `sem_numero`: links já lidos até o fim sem o lucro; não são reabertos e o conjunto é completado aqui.

    Escreve no log uma linha por documento lido: "BBAS3 3T26: frase=... tabela=... divergência=... gravou=..."."""
    registrar = registrar or (lambda msg: (log.info(msg), print(msg, flush=True) if os.environ.get("GITHUB_ACTIONS") else None))
    empresa = buscar_cnpj(ticker, hoje)
    if not empresa:
        registrar(f"{ticker}: CNPJ não encontrado na CVM")
        return {"status": "pendente", "motivo": "CNPJ não encontrado na CVM"}
    # REGRA 1 (travada): a linha principal é a do lucro CONTÁBIL; "linha_ajustado" (opcional) só vira nota
    linha, fonte = cfg.get("linha", "Lucro Líquido Contábil"), cfg.get("fonte", f"{ticker}, Divulgação de Resultados")
    linha_aj = cfg.get("linha_ajustado")
    docs = buscar_docs(empresa[0], hoje)
    registrar(f"{ticker}: {len(docs)} documento(s) de resultado/projeção na CVM")
    # na mesma data, o release de resultados vem antes de fato relevante, ITR etc.
    prioridade = re.compile(r"resultado|desempenho|release|press", re.I)
    docs = sorted(docs, key=lambda d: (d["data"], bool(prioridade.search(f"{d.get('categoria','')} {d.get('tipo','')} {d.get('assunto','')}"))), reverse=True)
    gravados = _trimestres_gravados(anterior)
    lidos, textos_lidos, novos, falhou_novo = dict(gravados), [], set(), None
    sem_numero = set() if sem_numero is None else sem_numero
    for doc in docs:                                           # do mais novo para o mais antigo
        d = _data(doc["data"])
        if not d:
            continue
        tri = trimestre_do_documento(d)
        if tri in novos or doc["link"] in sem_numero:
            continue
        if gravados:
            if tri in gravados:
                entregue = _data(gravados[tri].get("data") or "")
                if not entregue or d <= entregue:
                    continue
            elif fim_do_trimestre(tri) < max(map(fim_do_trimestre, gravados)):
                continue                                       # mais velho que a janela gravada
        nome_doc = f"{_data_br(doc['data'])} {doc.get('categoria', '')} / {doc.get('tipo', '')} / {doc.get('assunto', '')}".strip()
        try:
            _, texto = ler_pdf(doc["link"])
        except Exception as e:  # noqa: BLE001
            registrar(f"{ticker} {tri}: doc={nome_doc} link={doc['link']} gravou=não motivo=não abriu ({e.__class__.__name__})")
            isolamento.falha(ticker, "contábil", "CVM", f"não abriu documento de {_data_br(doc['data'])} ({e.__class__.__name__})")
            if tri not in gravados:
                falhou_novo = tri
            continue
        relatorio = bool(RE_RELATORIO.search(f"{doc.get('categoria', '')} {doc.get('tipo', '')} {doc.get('assunto', '')}"))
        if relatorio:
            textos_lidos.append((tri, nome_doc, doc, texto))
        r = ler_lucro_trimestre(texto, tri, linha, tabela_vence=relatorio)
        bi = lambda v: "—" if v is None else f"{v / 1e9:.2f} bi"
        div = "—" if r["frase"] is None or r["tabela"] is None else f"{abs(r['frase'] / r['tabela'] - 1):.1%}"
        registrar(f"{ticker} {tri}: frase={bi(r['frase'])} tabela={bi(r['tabela'])} divergência={div} "
                  f"gravou={'sim' if r['valor'] is not None else 'não'} motivo={r['motivo']} doc={nome_doc} link={doc['link']}")
        if r["valor"] is None:
            sem_numero.add(doc["link"])
            continue
        novos.add(tri)
        lidos[tri] = {"tri": tri, "fim": f"{fim_do_trimestre(tri):%d/%m/%Y}", "lucro": r["valor"], "fonte": fonte,
                      "data": _data_br(doc["data"]), "url": doc["link"], "leitura": r["motivo"]}
        # comparativo do trimestre anterior no MESMO documento: confere com o que o release anterior disse (issue #26)
        rant = ler_lucro_trimestre(texto, tri_anterior(tri), linha, tabela_vence=True)
        if rant["tabela"] is not None:
            lidos[tri]["anterior"] = rant["tabela"]
        if linha_aj:
            ra = ler_lucro_trimestre(texto, tri, linha_aj, tabela_vence=relatorio)
            if ra["valor"] is not None:
                lidos[tri]["lucro_ajustado"] = ra["valor"]
        ordem = sorted(lidos, key=fim_do_trimestre)
        if len(ordem) >= 4 and all(tri_anterior(b) == a for a, b in zip(ordem[-4:], ordem[-3:])):
            break
    if gravados and not novos:
        if falhou_novo:
            return {"status": "pendente", "motivo": f"documento do {falhou_novo} não abriu na CVM"}
        registrar(f"{ticker}: nenhum documento novo com lucro; mantido o gravado até {max(gravados, key=fim_do_trimestre)}")
        return {"status": "sem_novidade", "motivo": "nenhum documento novo com lucro na CVM"}
    if lidos:
        alvo = [max(lidos, key=fim_do_trimestre)]
        while len(alvo) < 4:
            alvo.append(tri_anterior(alvo[-1]))
        for tri_falta in [x for x in alvo if x not in lidos]:
            # último recurso: a coluna desse trimestre na tabela de um release posterior (ex.: 2T26 traz "1T26 2T26")
            for tri_doc, nome_doc, doc, texto in textos_lidos:
                if fim_do_trimestre(tri_doc) <= fim_do_trimestre(tri_falta):
                    continue
                r = ler_lucro_trimestre(texto, tri_falta, linha, tabela_vence=True)
                if r["tabela"] is not None and r["valor"] is not None:
                    lidos[tri_falta] = {"tri": tri_falta, "fim": f"{fim_do_trimestre(tri_falta):%d/%m/%Y}", "lucro": r["valor"],
                                        "fonte": fonte, "data": _data_br(doc["data"]), "url": doc["link"],
                                        "leitura": f"tabela do release do {tri_doc}"}
                    registrar(f"{ticker} {tri_falta}: tabela={r['valor'] / 1e9:.2f} bi gravou=sim motivo=coluna {tri_falta} "
                              f"na tabela do release do {tri_doc} doc={nome_doc}")
                    break
            else:
                registrar(f"{ticker} {tri_falta}: gravou=não motivo=nenhum documento com o lucro do trimestre lido")
    # TRAVA da coluna (issue #26): o release do trimestre T repete o T-1 como comparativo. Se o T-1 lido no release
    # de T não bate com o T-1 lido no próprio release de T-1, alguma leitura pegou a coluna errada -> não grava.
    suspeitos = []
    for t_, v in lidos.items():
        ant = lidos.get(tri_anterior(t_))
        if v.get("anterior") and ant and ant.get("lucro") and abs(v["anterior"] / ant["lucro"] - 1) > 0.02:
            suspeitos.append(f"{tri_anterior(t_)}: release do {tri_anterior(t_)} diz {ant['lucro'] / 1e9:.2f} bi, "
                             f"comparativo no release do {t_} diz {v['anterior'] / 1e9:.2f} bi")
    if suspeitos:
        motivo = "coluna suspeita (comparativo não bate): " + "; ".join(sorted(suspeitos))
        registrar(f"{ticker}: contábil pendente ({motivo})")
        return {"status": "pendente", "motivo": motivo,
                "lidos": {k: round(v["lucro"] / 1e9, 4) for k, v in sorted(lidos.items(), key=lambda x: fim_do_trimestre(x[0]))}}
    # número de ações: fonte oficial cadastrada (ex.: PETR4 ON+PN do ITR/6-K) ganha do Yahoo, que pode trazer só a PN
    acoes = cfg.get("acoes") or buscar_acoes(ticker)
    if cfg.get("acoes") and lidos:
        # TRAVA: o número fixo só vale para um balanço novo se o capital na CVM não mudou desde a data dele
        velho = trava_acoes.motivo_para_nao_usar(empresa[0], cfg, max(fim_do_trimestre(t) for t in lidos), ler_csv or _csv_do_zip)
        if velho:
            registrar(f"{ticker}: contábil pendente ({velho})")
            isolamento.falha(ticker, "contábil", "CVM", velho)
            return {"status": "pendente", "motivo": velho,
                    "lidos": {k: round(v["lucro"] / 1e9, 4) for k, v in sorted(lidos.items(), key=lambda x: fim_do_trimestre(x[0]))}}
    base = "ajustado" if RE_LINHA_AJUSTADA.search(linha) else "contábil"
    resultado = contabil_br_de_trimestres(list(lidos.values()), acoes, fonte, hoje, base=base)
    if cfg.get("acoes") and resultado.get("status") == "ok":
        resultado["fonte_acoes"] = cfg.get("fonte_acoes", "cadastro oficial")
    resultado["lidos"] = {k: round(v["lucro"] / 1e9, 4) for k, v in sorted(lidos.items(), key=lambda x: fim_do_trimestre(x[0]))}
    registrar(f"{ticker}: contábil {resultado['status']}"
              + (f" lucro 12m {resultado['lucro_12m'] / 1e9:.2f} bi, LPA {resultado['lpa_12m']:.2f}" if resultado["status"] == "ok"
                 else f" ({resultado.get('motivo')})"))
    return resultado


# ------------------------------------------------------------ projeção do início do ano (congelada)
def _janela_inicial(ano: str) -> tuple[dt.date, dt.date, int]:
    """Período em que sai o primeiro guidance do ano: release do 4T do ano anterior (jan-abr) e o 10-K.
    Ano fiscal (FY2027): o ano fiscal pode começar no meio do ano anterior, então a janela começa em julho."""
    fiscal = ano.upper().startswith("FY")
    n = int(re.sub(r"\D", "", ano))
    inicio = dt.date(n - 1, 7, 1) if fiscal else dt.date(n, 1, 1)
    return inicio, dt.date(n, 4, 30), n


def documentos_sec_periodo(cik: str, cab: dict, inicio: dt.date, fim: dt.date) -> list[dict]:
    """8-K de resultado (2.02), 6-K e 10-K entre as datas, do MAIS ANTIGO para o mais novo."""
    sub = submissions_sec(cik, cab)
    rec = sub.get("filings", {}).get("recent", {})
    n = len(rec.get("form", []))
    docs = []
    for i in range(n):
        form, data = rec["form"][i], rec["filingDate"][i]
        itens = (rec.get("items") or [""] * n)[i]
        d = _data(data)
        if not d or not inicio <= d <= fim:
            continue
        if form == "8-K" and "2.02" not in (itens or ""):
            continue
        if form not in ("8-K", "6-K", "10-K"):
            continue
        docs.append({"form": form, "data": data, "acc": rec["accessionNumber"][i], "cik": cik,
                     "principal": (rec.get("primaryDocument") or [""] * n)[i]})
    return sorted(docs, key=lambda x: x["data"])


def texto_sec(doc: dict, cab: dict) -> tuple[str, str] | None:
    """8-K/6-K: o press release (Exhibit 99.1). 10-K: o documento principal."""
    if doc["form"] == "10-K" and doc.get("principal"):
        url = f"{SEC_ARQUIVOS}/Archives/edgar/data/{int(doc['cik'])}/{doc['acc'].replace('-', '')}/{doc['principal']}"
        return url, texto_de_html(_get_sec(url, cab).text)
    return anexo_sec(doc, cab)


def buscar_inicial_eua(ticker: str, ano: str, *, cabecalho=cabecalho_sec, buscar_cik=cik_do_ticker,
                       buscar_docs=documentos_sec_periodo, ler=texto_sec) -> tuple[dict | None, str]:
    """Primeiro guidance de LPA para o ano (`2026` ou `FY2027`). Devolve (novo, motivo)."""
    cab = cabecalho()
    if not cab:
        return None, "sem SEC_CONTACT_EMAIL"
    empresa = buscar_cik(ticker, cab)
    if not empresa:
        return None, "ticker não encontrado na SEC"
    cik, nome = empresa
    inicio, fim, n = _janela_inicial(ano)
    nao_abriram = []
    for doc in buscar_docs(cik, cab, inicio, fim):
        try:
            lido = ler(doc, cab)
        except Exception as e:  # noqa: BLE001
            log.info("  inicial: não abriu %s de %s (%s)", doc["form"], _data_br(doc["data"]), e.__class__.__name__)
            nao_abriram.append(_data_br(doc["data"]))
            continue
        if not lido:
            continue
        link, texto = lido
        ex = extrair_eps_eua(texto, n)
        if not ex or ex["ano"] != n:
            continue
        if nao_abriram:
            # a inicial é gravada uma vez só: esta pode ser a revisão, não a primeira
            return None, f"documento anterior não abriu ({', '.join(nao_abriram)}): a projeção de {_data_br(doc['data'])} fica para a próxima rodada"
        if ex["confianca"] != "alta":
            return None, "projeção inicial encontrada sem confiança: " + "; ".join(ex["motivos"])
        return ({"lpa_min": ex["lpa_min"], "lpa_max": ex["lpa_max"], "lucro_tipo": "LPA ajustado",
                 "fonte": f"{nome}, Form {doc['form']}{' Exhibit 99.1' if doc['form'] != '10-K' else ''} de {_data_br(doc['data'])} (SEC)",
                 "data": _data_br(doc["data"]), "url": link, "metodo": "robô (primeiro documento do ano)",
                 "trecho": ex["trecho"][:400]}, "")
    if nao_abriram:
        return None, f"{len(nao_abriram)} documento(s) da SEC não abriram ({', '.join(nao_abriram)}): tenta de novo na próxima rodada"
    return None, "sem projeção inicial encontrada"


def buscar_inicial_br(ticker: str, ano: str, *, buscar_cnpj=cnpj_do_ticker, buscar_docs=documentos_cvm,
                      ler_pdf=texto_do_pdf, buscar_acoes=acoes_yahoo, sem_numero: set | None = None) -> tuple[dict | None, str]:
    """Primeiro guidance de lucro do ano nos documentos da CVM (jan a abr). Só com confiança alta.
    `sem_numero`: links já lidos até o fim sem projeção; não são reabertos e o conjunto é completado aqui."""
    sem_numero = set() if sem_numero is None else sem_numero
    n = int(re.sub(r"\D", "", ano))
    empresa = buscar_cnpj(ticker, dt.date(n, 12, 31))
    if not empresa:
        return None, "CNPJ não encontrado na CVM"
    cnpj, nome = empresa
    docs = [d for d in buscar_docs(cnpj, dt.date(n, 12, 31))
            if (x := _data(d["data"])) and dt.date(n, 1, 1) <= x <= dt.date(n, 4, 30)]
    nao_abriram = []
    for doc in sorted(docs, key=lambda d: d["data"]):
        if doc["link"] in sem_numero:
            continue
        try:
            _, texto = ler_pdf(doc["link"])
        except Exception as e:  # noqa: BLE001
            isolamento.falha(ticker, "projeção inicial", "CVM", f"não abriu documento de {_data_br(doc['data'])} ({e.__class__.__name__}: {e})")
            nao_abriram.append(_data_br(doc["data"]))
            continue
        ex = extrair_por_padroes(texto, n)
        if ex is None or ex.ano != n:
            sem_numero.add(doc["link"])
            continue
        if nao_abriram:
            # a inicial é gravada uma vez só: sem ler os documentos de antes, esta pode ser a revisão, não a primeira
            return None, f"documento anterior não abriu ({', '.join(nao_abriram)}): a projeção de {_data_br(doc['data'])} fica para a próxima rodada"
        if ex.confianca != "alta":
            return None, "projeção inicial encontrada sem confiança: " + "; ".join(ex.motivos)
        acoes = buscar_acoes(ticker)
        if not acoes:
            return None, "número de ações indisponível"
        return ({"lucro_min": ex.lucro_min, "lucro_max": ex.lucro_max, "acoes": acoes,
                 "fonte": f"{nome}, {doc['categoria'] or 'documento'} de {_data_br(doc['data'])} (CVM)",
                 "data": _data_br(doc["data"]), "url": doc["link"], "metodo": "robô (primeiro documento do ano)",
                 "trecho": ex.trecho[:400]}, "")
    if nao_abriram:
        return None, f"{len(nao_abriram)} documento(s) da CVM não abriram ({', '.join(nao_abriram)}): tenta de novo na próxima rodada"
    return None, "sem projeção inicial encontrada"


def ano_alvo(ticker: str, hoje: dt.date) -> str:
    """Ano da projeção: o período do guidance atual (ex.: FY2027) ou o ano corrente."""
    from utils.override import tabela
    return str((tabela().get(ticker) or {}).get("periodo") or hoje.year)


def planejar_inicial(ticker: str, hoje: dt.date, iniciais: dict, sem_numero: set | None = None) -> dict | None:
    """Busca a projeção inicial só se ainda não houver uma gravada (congelada)."""
    from utils.override import _tem_projecao
    ano = ano_alvo(ticker, hoje)
    if _tem_projecao((iniciais.get(ticker) or {}).get(ano)):
        return None                                      # já travada: nunca busca de novo
    br = bool(re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", ticker))
    novo, motivo = buscar_inicial_br(ticker, ano, sem_numero=sem_numero) if br else buscar_inicial_eua(ticker, ano)
    return {"ano": ano, "novo": novo, "motivo": motivo}


def _ler_json(caminho: Path, padrao):
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return padrao


# ------------------------------------------------------------ fila pública de tickers novos (Issues do GitHub)
def processar_fila(hoje: dt.date | None = None, *, token: str | None = None, max_por_run: int = FILA_MAX_POR_RUN,
                   numero: int | None = None,
                   listar=None, fechar=None, planejar_br=planejar_ticker, planejar_us=planejar_ticker_eua,
                   banco_fn=None) -> list[dict]:
    """Processa a fila pública (Issues "fila-ticker", ver utils/fila_github.py): tenta validar o
    guidance de cada ticker novo com as MESMAS travas de "Fonte oficial" e "Número em 2 lugares"
    usadas no AUTOMÁTICO COM PROTEÇÃO. Validado -> entra em guidance_tickers.json (o robô diário
    passa a acompanhar; o primeiro guidance ainda precisa da sua aprovação no PR, igual qualquer
    ticker novo). Não validado -> fica registrado para sempre em queue_nao_validado.json, e o app
    para de mostrar "ainda não verificado" para ele. Nunca inventa número: na dúvida, não cadastra.

    Processa no máximo `max_por_run` por execução (a mais pedida primeiro); o resto fica na fila
    para a próxima execução do workflow. `numero` (Issue #48, item 7): quando informado, processa
    SÓ a Issue com esse número (o gatilho `issues: opened` do workflow passa o número da Issue que
    acabou de abrir, pra validar aquele ticker 1 única vez em até ~2 minutos, sem reprocessar o
    lote inteiro de `max_por_run` tickers do schedule).

    `banco_fn(ticker, hoje) -> dict | None` (pedido pelo usuário em 04/12/2026): quando informado,
    chamado para TODO ticker da fila, além da validação de guidance acima (são eixos
    independentes - um banco também tem guidance, e um guidance validado não dispensa o
    levantamento de banco). Espera-se `{"pr_url": "..."}` quando abriu PR com os dados de banco,
    ou `{"motivo": "..."}` quando é banco mas não achou dado oficial suficiente, ou `None` quando
    o ticker não é banco. Por padrão é `None` (comportamento desligado, sem nenhuma chamada de
    rede extra) - só o workflow que sabe abrir PR passa uma implementação real; os testes e
    qualquer chamada direta continuam exatamente como antes."""
    hoje = hoje or dt.date.today()
    token = token or os.environ.get("GITHUB_QUEUE_TOKEN")
    if not token:
        log.warning("fila: sem GITHUB_QUEUE_TOKEN (Secret do GitHub): não processei a fila pública")
        return []
    import utils.fila_github as fgh
    listar = listar or (lambda tok: fgh.listar_fila(tok))
    fechar = fechar or (lambda n, tok, c: fgh.fechar_issue(n, tok, c))

    registrados = set(t.upper() for t in _ler_json(ARQ_TICKERS, []))
    nao_validados = _ler_json(ARQ_NAO_VALIDADO, {})
    try:
        fila = listar(token)
    except Exception as e:  # noqa: BLE001
        log.warning("fila: não consegui ler a fila (%s: %s)", e.__class__.__name__, e)
        return []
    # Issue #97 "Fila: DIRR3" (achado em 04/12/2026): o filtro antigo descartava de `candidatos`
    # todo ticker já em `registrados`/`nao_validados` ANTES de olhar a Issue - uma Issue NOVA
    # pedindo de novo um ticker que já tinha travado antes ficava pra sempre aberta, sem
    # comentário, sem fechar, porque o laço nem chegava a tocar nela. Agora NENHUM ticker é
    # descartado aqui: `candidatos` é só a fila em si (+ filtro de `numero`, se informado); o que
    # já está registrado/não validado é tratado DENTRO do laço, mas a Issue sempre é fechada com
    # uma resposta - e o robô de banco (eixo independente do guidance) roda de qualquer forma.
    candidatos = fila
    if numero is not None:
        candidatos = [f for f in candidatos if f["numero"] == numero]
        if not candidatos:
            log.info("fila: issue #%s não está na fila (já processada, formato inválido ou fechada)", numero)
            return []
    resultados = []
    nao_validados_mudou = False
    for item in candidatos[:max_por_run]:
        ticker = item["ticker"].strip().upper()
        log.info("fila: %s (%d pedido(s))", ticker, item["pedidos"])
        if not re.fullmatch(r"[A-Z0-9.]{1,10}", ticker):
            fechar(item["numero"], token, "Ticker com formato inválido: ignorado, não processado.")
            continue
        banco_info = None
        if banco_fn is not None:
            try:
                banco_info = banco_fn(ticker, hoje)
            except Exception as e:  # noqa: BLE001
                log.warning("fila: robô de banco falhou para %s (%s: %s)", ticker, e.__class__.__name__, e)
                banco_info = {"motivo": f"erro no robô de banco: {e.__class__.__name__}: {e}"}
        comentario_banco = ""
        if banco_info:
            if banco_info.get("pr_url"):
                comentario_banco = (f"\n\n🏦 **{ticker}** é banco: abri o PR {banco_info['pr_url']} com os dados "
                                    "de Banco/Indicadores/Alerta já preenchidos, fonte oficial + link + página em "
                                    "cada campo (campo sem fonte confirmada ficou de fora, nunca inventado). "
                                    "Ainda precisa da sua revisão antes de mergear.")
            else:
                comentario_banco = (f"\n\n🏦 **{ticker}** é banco, mas não consegui confirmar dados oficiais "
                                    f"suficientes agora ({banco_info.get('motivo', 'sem detalhe')}). Nenhum PR de "
                                    "banco foi aberto.")
        data_txt = f"{hoje:%d/%m/%Y}"
        if ticker in registrados:
            # já está cadastrado e sendo acompanhado pelo robô diário - nada novo pro guidance,
            # mas a Issue nova ainda tem de ser fechada avisando (em vez de ficar aberta sozinha).
            resultados.append({"ticker": ticker, "pedidos": item["pedidos"], "data": data_txt,
                               "motivo": "já registrado em utils/guidance_tickers.json", "validado": True,
                               "banco": banco_info})
            fechar(item["numero"], token,
                  f"✅ **{ticker}** já está em `utils/guidance_tickers.json` (ou no PR dela, esperando "
                  "aprovação) e é acompanhado pelo robô diário." + comentario_banco)
            continue
        # ticker em `nao_validados` (inclusive): tenta de novo - o documento oficial pode ter mudado
        # desde a última tentativa (ex.: guidance publicado depois), e uma Issue nova pedindo de novo
        # merece uma nova chance, não só repetir o motivo antigo.
        try:
            plano = (planejar_br(ticker, hoje, None, set()) if re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", ticker)
                     else planejar_us(ticker, hoje, None))
        except Exception as e:  # noqa: BLE001
            plano = {"acao": "erro", "motivo": f"{e.__class__.__name__}: {e}", "travas": []}
        motivo = plano.get("motivo", "")
        if "SEC_CONTACT_EMAIL" in motivo:
            log.warning("fila: %s pulado (%s) — problema de configuração, não do ticker; tenta de novo na próxima execução", ticker, motivo)
            continue
        travas = {t["nome"]: t["ok"] for t in plano.get("travas", [])}
        validado = bool(travas.get("Fonte oficial") and travas.get("Número em 2 lugares"))
        resultados.append({"ticker": ticker, "pedidos": item["pedidos"], "data": data_txt, "motivo": motivo,
                           "validado": validado, "banco": banco_info})
        if validado:
            registrados.add(ticker)
            if nao_validados.pop(ticker, None) is not None:
                nao_validados_mudou = True
            fechar(item["numero"], token,
                  "✅ Validado: a fonte é o documento oficial e o número aparece confirmado nele. "
                  f"**{ticker}** entra em `utils/guidance_tickers.json` quando o PR da lista for aprovado, e aí "
                  "o robô diário passa a acompanhar. O guidance em si ainda precisa da sua aprovação no pull request (mesma regra "
                  "de qualquer ticker novo: a primeira leitura nunca publica sozinha)." + comentario_banco)
        else:
            nao_validados[ticker] = {"motivo": motivo or "guidance não encontrado com segurança", "data": data_txt}
            nao_validados_mudou = True
            fechar(item["numero"], token,
                  f"🔒 Não validado: {motivo or 'não encontrei um guidance confirmado com segurança no documento oficial'}. "
                  f"**{ticker}** não foi cadastrado — nenhum número é mostrado sem confirmação. "
                  "O app passa a mostrar só os dados do Yahoo Finance para este ticker." + comentario_banco)
    if any(r["validado"] for r in resultados):
        ARQ_TICKERS.write_text(json.dumps(sorted(registrados), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if nao_validados_mudou:
        ARQ_NAO_VALIDADO.write_text(json.dumps(dict(sorted(nao_validados.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return resultados


ARQ_CODIGOS = RAIZ / "utils" / "empresas_codigos.json"   # CIK / código CVM + data de inclusão (lista ampliada)


def datas_de_inclusao(codigos: dict | None = None) -> dict[str, dt.date]:
    """Ticker -> data em que entrou no acompanhamento pela lista ampliada (`desde` em
    utils/empresas_codigos.json). Ticker sem `desde` (os que já estavam no app) não aparece aqui."""
    codigos = _ler_json(ARQ_CODIGOS, {}) if codigos is None else codigos
    saida = {}
    for grupo in ("sec", "cvm"):
        for ticker, reg in (codigos.get(grupo) or {}).items():
            desde = _data((reg or {}).get("desde"))
            if desde:
                saida[ticker.strip().upper()] = desde
    return saida


def segurar_retroativo(item: dict, ini: dict | None, desde: dt.date) -> tuple[dict, dict | None]:
    """Empresa que acabou de entrar na lista (pedido do usuário, 15/12/2026): documento oficial com data
    ANTERIOR à inclusão nunca vira PR, aviso de guidance publicado nem projeção inicial retroativa - só
    fica registrado como já visto ("inicialização", sem flood). Documento da data de inclusão em diante
    segue o fluxo normal (as mesmas 4 travas de sempre; ticker novo nunca publica sozinho)."""
    quando = f"{desde:%d/%m/%Y}"
    novo = item.get("novo")
    data_doc = _data((novo or {}).get("data"))
    if item.get("acao") in ("commit", "pr") and novo and data_doc and data_doc < desde:
        item = {**item, "acao": "nada", "novo": None, "travas": [],
                "motivo": (f"inicialização: documento de {novo['data']} é anterior à inclusão do ticker "
                           f"({quando}) - só marcado como visto, sem PR nem aviso retroativo")}
    if ini and ini.get("novo"):
        data_ini = _data(ini["novo"].get("data"))
        if data_ini and data_ini < desde:
            ini = {**ini, "novo": None,
                   "motivo": (f"inicialização: projeção de {ini['novo']['data']} é anterior à inclusão do "
                              f"ticker ({quando}) - não grava projeção inicial retroativa")}
    return item, ini


PRAZO_OUTLOOK_MIN = 6       # depois disso nenhum ticker NOVO começa
PRAZO_OUTLOOK_DURO_MIN = 7  # vale também para os atuais; o passo do workflow tem 8 min
PRAZO_DATAS_MIN = 6         # passo das datas oficiais (8 min no workflow)
LIMITE_OUTLOOK_S = 45       # por ticker (normal: 1 a 2 s)
LIMITE_YAHOO_S = 20
TETO_PAGO_GUIDANCE = 30     # chamadas à API do Claude por execução para tickers NOVOS (atuais: sem limite)
PRAZO_GUIDANCE_MIN = 15     # depois disso nenhum ticker NOVO começa
PRAZO_GUIDANCE_DURO_MIN = 20   # depois disso nem os atuais: o passo do workflow tem 22 min e grava o que já fez
# limite de cada etapa, por ticker. Folga sobre a rodada boa de 21/12/2026 (a mais lenta: contábil da PETR4, 200 s)
LIMITE_GUIDANCE_S = 240
LIMITE_INICIAL_S = 120
LIMITE_CONTABIL_BR_S = 300
LIMITE_CONTABIL_EUA_S = 120


def planejar(hoje: dt.date | None = None, *, prazo=None, teto=None, buscar_divulgacao=None, prazo_duro=None,
             ao_avancar=None) -> list[dict]:
    """`ao_avancar(plano)` é chamado a cada ticker pronto: o CLI grava o plano parcial, que sobrevive se o passo
    for interrompido."""
    global _TETO_CLAUDE, _TICKER_NOVO, _CACHE_EXECUCAO
    from utils.lotes import Prazo, TetoPago, ordem_pagos
    hoje = hoje or dt.date.today()
    inclusao = datas_de_inclusao()
    prazo = prazo or Prazo.do_ambiente(PRAZO_GUIDANCE_MIN)
    prazo_duro = prazo_duro or Prazo(PRAZO_GUIDANCE_DURO_MIN)
    _TETO_CLAUDE = teto or TetoPago.do_ambiente(TETO_PAGO_GUIDANCE)
    _CACHE_EXECUCAO = {}
    try:
        # atuais: todos, prioridade, como sempre; novos: checagem barata de TODOS (índice SEC/CVM) e só
        # quem divulgou resultado/guidance na janela segue para o processamento (utils/checagem.py)
        tickers, novos_hoje = ordem_pagos([t.strip().upper() for t in _ler_json(ARQ_TICKERS, [])], hoje,
                                          novos=set(inclusao), buscar_divulgacao=buscar_divulgacao)
        return _planejar(hoje, tickers, novos_hoje, inclusao, prazo, prazo_duro, ao_avancar)
    finally:
        _TETO_CLAUDE, _TICKER_NOVO, _CACHE_EXECUCAO = None, False, None


def _planejar(hoje: dt.date, tickers: list[str], novos_hoje: set[str], inclusao: dict, prazo, prazo_duro,
              ao_avancar=None) -> list[dict]:
    global _TICKER_NOVO

    def etapa(t: str, nome: str, limite: float, fn):
        """Roda uma etapa de um ticker com limite próprio; erro ou travamento vai ao relatório e volta como exceção
        comum, tratada abaixo por quem chamou (o ticker segue para a próxima etapa, a rodada para o próximo ticker)."""
        try:
            return isolamento.rodar(min(limite, prazo_duro.restante()), fn)
        except TetoPagoAtingido:
            raise
        except Exception as e:  # noqa: BLE001
            isolamento.falha(t, nome, "CVM" if re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", t) else "SEC", e)
            raise

    auto = _ler_json(ARQ_AUTO, {})
    vistos_por_ticker = _ler_json(ARQ_VISTOS, {})
    iniciais = _ler_json(ARQ_INICIAL, {})
    registro = _ler_json(ARQ_LOG, [])
    contabil_br_atual = _ler_json(ARQ_CONTABIL_BR, {})
    arq_sem_numero = ARQ_VISTOS.with_name("sem_numero.json")
    sem_numero = {k: set(v) for k, v in _ler_json(arq_sem_numero, {}).items()}

    def memoria(t: str, etapa_: str, leitor: str) -> set:
        """Links já lidos até o fim sem o número procurado (B3). A chave leva a assinatura do leitor: mudou o código que
        lê (ou a linha procurada), a memória começa vazia e tudo é lido de novo."""
        chave = f"{t}|{etapa_}|{hashlib.sha256((RAIZ / 'utils' / leitor).read_bytes()).hexdigest()[:10]}"
        for velha in [k for k in sem_numero if k != chave and k.split("|")[:2] == [t, etapa_]]:
            del sem_numero[velha]
        return sem_numero.setdefault(chave, set())

    contabil_atual = _ler_json(ARQ_CONTABIL, {})   # issue #54: trava de não-retrocesso da janela de 4 trimestres
    try:
        from utils.override import OVERRIDE as manuais
    except Exception:  # noqa: BLE001
        manuais = {}
    plano = []
    for t in tickers:
        _TICKER_NOVO = t in novos_hoje
        if _TICKER_NOVO and prazo.esgotado():
            log.info("prazo do robô esgotado: tickers novos restantes ficam para o próximo lote (o que já rodou é gravado)")
            break
        if prazo_duro.esgotado():
            isolamento.falha(t, "guidance", "todas", "tempo total do passo esgotado: não processado hoje")
            continue
        log.info("%s", t)
        vistos = set(vistos_por_ticker.get(t, []))
        adiado = travado = False
        try:
            # base da trava de 20%: o guidance que o app mostra (cadastro manual ganha do automático)
            item = etapa(t, "guidance", LIMITE_GUIDANCE_S, lambda t=t, v=vistos: planejar_ticker(
                t, hoje, auto.get(t), v, referencia=manuais.get(t) or auto.get(t),
                sem_numero=memoria(t, f"guidance {hoje.year}", "guidance_padroes.py")))
        except TetoPagoAtingido as e:
            adiado = True
            item = {"ticker": t, "acao": "adiado", "motivo": f"{e}: fica para o próximo lote", "novo": None,
                    "anterior": auto.get(t)}
        except Exception as e:  # noqa: BLE001 - um ticker com erro não derruba os outros
            travado = isinstance(e, isolamento.EtapaTravada)
            item = {"ticker": t, "acao": "erro", "motivo": f"{e.__class__.__name__}: {e}", "novo": None, "anterior": auto.get(t)}
        try:
            ini = None if adiado else etapa(t, "projeção inicial", LIMITE_INICIAL_S,
                                            lambda t=t: planejar_inicial(t, hoje, iniciais, memoria(t, "inicial", "guidance_padroes.py")))
        except TetoPagoAtingido:
            ini = None
        except Exception as e:  # noqa: BLE001
            ini = {"ano": ano_alvo(t, hoje), "novo": None, "motivo": f"{e.__class__.__name__}: {e}"}
        if t in inclusao:
            item, ini = segurar_retroativo(item, ini, inclusao[t])
        cfg_br = _ler_json(ARQ_CONTABIL_BR_CFG, {})
        if t in cfg_br:
            try:
                item["contabil_br"] = etapa(t, "contábil", LIMITE_CONTABIL_BR_S,
                                            lambda t=t, c=cfg_br[t]: contabil_br(
                                                t, hoje, c, anterior=contabil_br_atual.get(t),
                                                sem_numero=memoria(t, f"contábil {c.get('linha', '')}", "contabil_br_leitura.py")))
            except Exception as e:  # noqa: BLE001
                item["contabil_br"] = {"status": "pendente", "motivo": f"{e.__class__.__name__}: {e}"}
            log.info("  contábil B3: %s", item["contabil_br"].get("lpa_12m") or item["contabil_br"].get("motivo"))
        if not re.fullmatch(r"(?=.*[A-Z])[A-Z0-9]{4}\d{1,2}", t):
            try:
                item["contabil"] = etapa(t, "contábil", LIMITE_CONTABIL_EUA_S,
                                         lambda t=t: contabil_eua(t, hoje, anterior=contabil_atual.get(t)))
            except Exception as e:  # noqa: BLE001
                item["contabil"] = {"status": "incompleto", "motivo": f"{e.__class__.__name__}: {e}"}
            log.info("  contábil SEC: %s", item["contabil"].get("lpa_12m") or item["contabil"].get("motivo"))
        if ini:
            item["inicial"] = ini
            log.info("  projeção inicial %s: %s", ini["ano"], "achada" if ini["novo"] else ini["motivo"])
        if not (adiado or travado):                  # documento não lido até o fim continua "não visto"
            vistos_por_ticker[t] = sorted(vistos)[-50:]
        if item["acao"] == "pr":
            item["ja_avisado"] = ja_avisado(registro, item)
        for tr in item.get("travas", []):
            log.info("  [%s] %s: %s", "ok" if tr["ok"] else "TRAVOU", tr["nome"], tr["detalhe"])
        if item["acao"] == "pr" and os.environ.get("GITHUB_ACTIONS"):
            print(f"::warning title=Guidance {t} travado::{item['motivo']}", flush=True)
        nivel = logging.ERROR if item["acao"] == "erro" else logging.INFO
        log.log(nivel, "  -> %s: %s", item["acao"], item["motivo"])
        if item["acao"] in ("nada", "erro") and os.environ.get("GITHUB_ACTIONS"):
            anterior = auto.get(t)
            print(f"{t}: sem guidance novo; " + ("mantido o anterior de " + str(anterior.get("data")) if anterior else "nenhum guidance gravado"),
                  flush=True)
        if item["acao"] == "erro" and os.environ.get("GITHUB_ACTIONS"):
            # aparece como aviso amarelo no resumo da execução, mesmo com o robô terminando "verde"
            print(f"::warning title=Guidance {t} não gravado::{item['motivo']}", flush=True)
        plano.append(item)
        _gravar_vistos(vistos_por_ticker)
        isolamento.gravar_texto(arq_sem_numero, json.dumps({k: sorted(v) for k, v in sem_numero.items() if v}, ensure_ascii=False, indent=1))
        if ao_avancar:
            ao_avancar(plano)
    _gravar_vistos(vistos_por_ticker)
    return plano


def _gravar_vistos(vistos_por_ticker: dict) -> None:
    ARQ_VISTOS.parent.mkdir(exist_ok=True)
    isolamento.gravar_texto(ARQ_VISTOS, json.dumps(vistos_por_ticker, ensure_ascii=False, indent=2))


def aplicar(plano: list[dict], tipo: str, hoje: dt.date | None = None) -> list[dict]:
    """"commit": grava em guidance_auto.json o que passou nas 4 travas e registra no log tudo o que foi
    publicado ou travado. "pr": grava os travados (vão para o pull request), só se houver algum ainda não avisado."""
    auto = _ler_json(ARQ_AUTO, {})
    aplicados = [i for i in plano if i["acao"] == tipo and i["novo"]]
    if tipo == "pr" and all(i.get("ja_avisado") for i in aplicados):
        return []                                  # nada novo travado: não abre de novo o mesmo aviso
    for i in aplicados:
        auto[i["ticker"]] = i["novo"]
    if aplicados:
        ARQ_AUTO.write_text(json.dumps(dict(sorted(auto.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if tipo == "commit":
        registrar(plano, hoje or dt.date.today())
        aplicar_iniciais(plano)
        aplicar_contabil(plano)
        aplicar_contabil_br(plano)
    return aplicados


# ------------------------------------------------------------ log de decisões e resumo de sexta
def _faixa_txt(n: dict) -> str:
    if "lpa_min" in n:
        return f"LPA {n['lpa_min']:.2f} a {n['lpa_max']:.2f} ({n.get('periodo') or n.get('ano')})"
    if "lucro_min" in n and "lucro_max" in n:
        return f"lucro R$ {n['lucro_min'] / 1e9:.1f} a {n['lucro_max'] / 1e9:.1f} bi ({n.get('ano')})".replace(".", ",")
    return "faixa não informada"


def ja_avisado(registro: list[dict], item: dict) -> bool:
    """Mesmo documento e mesma faixa já travados antes: não avisa de novo todo dia."""
    n = item.get("novo") or {}
    return any(r.get("ticker") == item["ticker"] and r.get("decisao") == "travado"
               and r.get("documento") == n.get("documento") and r.get("faixa") == _faixa_txt(n) for r in registro)


def registrar(plano: list[dict], hoje: dt.date) -> list[dict]:
    """Acrescenta em guidance_log.json o que passou nas 4 travas e o que travou (sem repetir travados)."""
    registro = _ler_json(ARQ_LOG, [])
    novos = []
    for i in plano:
        if i["acao"] not in ("commit", "pr") or not i.get("novo") or (i["acao"] == "pr" and ja_avisado(registro, i)):
            continue
        n = i["novo"]
        novos.append({"data": hoje.isoformat(), "ticker": i["ticker"],
                      "decisao": "publicado" if i["acao"] == "commit" else "travado",
                      "faixa": _faixa_txt(n), "fonte": n.get("fonte"), "url": n.get("url"), "documento": n.get("documento"),
                      "travas": i.get("travas", []), "duvidas": i.get("duvidas", []), "motivo": i["motivo"]})
    if novos:
        registro = (registro + novos)[-500:]
        ARQ_LOG.write_text(json.dumps(registro, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return novos


def _linhas_travas(i: dict) -> list[str]:
    return [f"  - {'✅' if t['ok'] else '❌'} {t['nome']}: {t['detalhe']}" for t in i.get("travas", [])] + \
           [f"  - ❓ Dúvida: {d}" for d in i.get("duvidas", [])]


def aviso_publicado(itens: list[dict]) -> str:
    linhas = ["Passou nas 4 travas de guidance. Só vale no app depois do merge.", ""]
    for i in itens:
        n, ref = i["novo"], i.get("anterior") or {}
        linhas += [f"## {i['ticker']}: {_faixa_txt(n)}", "",
                   f"- **Anterior no robô:** " + (_faixa_txt(ref) if ref.get("lpa_min") or ref.get("lucro_min") else "nenhum"),
                   f"- **Fonte:** [{n['fonte']}]({n['url']})",
                   f"- **Trecho:** \"{n['trecho']}\"", "- **Travas:**", *_linhas_travas(i), ""]
    linhas.append("Se algo estiver errado, cadastre o valor certo em utils/override.py (o manual ganha do automático).")
    return "\n".join(linhas)


def resumo_semana(registro: list[dict], hoje: dt.date, dias: int = 7) -> str:
    inicio = hoje - dt.timedelta(days=dias - 1)
    semana = [r for r in registro if inicio.isoformat() <= r.get("data", "") <= hoje.isoformat()]
    pub = [r for r in semana if r["decisao"] == "publicado"]
    trav = [r for r in semana if r["decisao"] == "travado"]
    linhas = [f"Semana de {inicio:%d/%m/%Y} a {hoje:%d/%m/%Y}.", "",
              f"## Passou nas 4 travas e foi aprovado ({len(pub)})", ""]
    linhas += [f"- **{r['ticker']}** ({_data_br(r['data'])}): {r['faixa']}. [{r['fonte']}]({r['url']})" for r in pub] or ["- Nada."]
    linhas += ["", f"## Travado para você decidir ({len(trav)})", ""]
    for r in trav:
        linhas += [f"- **{r['ticker']}** ({_data_br(r['data'])}): {r['faixa']}. [{r['fonte']}]({r['url']})", *_linhas_travas(r)]
    if not trav:
        linhas.append("- Nada.")
    else:
        linhas += ["", "Os travados estão no pull request \"Guidance para revisar\": aprovar (merge) publica; fechar descarta."]
    return "\n".join(linhas)


def aplicar_iniciais(plano: list[dict]) -> int:
    """Grava as projeções iniciais achadas (ou o aviso de que não achou). Nunca sobrescreve uma já gravada."""
    from utils.override import SEM_INICIAL, gravar_inicial
    tab, n = _ler_json(ARQ_INICIAL, {}), 0
    for i in plano:
        ini = i.get("inicial")
        if not ini or (not ini["novo"] and ini["motivo"] != SEM_INICIAL):      # não conseguiu ler: não afirma que não existe
            continue
        tab, gravou = gravar_inicial(tab, i["ticker"], ini["ano"], ini["novo"])
        n += gravou
    if n:
        ARQ_INICIAL.write_text(json.dumps(dict(sorted(tab.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return n


def resumo_pr(itens: list[dict]) -> str:
    def bi(v):
        return f"R$ {v / 1e9:,.1f} bi".replace(",", "X").replace(".", ",").replace("X", ".")

    linhas = ["AUTOMÁTICO COM PROTEÇÃO: estes guidances NÃO foram publicados porque falharam em alguma trava "
              "(ou ficou dúvida). Nada mudou no app. Aprovar (merge) publica; fechar descarta.", ""]
    for i in itens:
        n, a = i["novo"], i.get("anterior") or {}
        payout = "—" if n.get("payout") is None else f"{n['payout']:.0%}"
        novo_txt = (f"LPA de {n['lpa_min']:.2f} a {n['lpa_max']:.2f} ({n.get('periodo') or n.get('ano')})"
                    + (f", dividendo anual {n['dividendo']:.2f}" if n.get("dividendo") else "")) if "lpa_min" in n \
            else f"lucro de {bi(n['lucro_min'])} a {bi(n['lucro_max'])} ({n.get('ano')}), payout {payout}"
        linhas += [f"## {i['ticker']}", "",
                   f"- **Novo:** {novo_txt}, LPA projetado {_lpa(n):.2f}",
                   f"- **Anterior:** " + (f"LPA {_lpa(a):.2f}" if _lpa(a) else "nenhum"),
                   f"- **O que travou:** {i['motivo']}",
                   *(["- **Travas:**", *_linhas_travas(i)] if i.get("travas") else []),
                   *(["- Já avisado antes (mesmo documento)."] if i.get("ja_avisado") else []),
                   f"- **Método:** {n['metodo']}",
                   *([f"- **Histórico devolvido pela API:** {_historico_txt(n['historico'])}"] if n.get("historico") else []),
                   f"- **Fonte:** [{n['fonte']}]({n['url']})",
                   f"- **Trecho do documento:** \"{n['trecho']}\"", ""]
    linhas.append("Confira o trecho no documento original antes de aprovar. Se estiver errado, feche o PR sem juntar.")
    return "\n".join(linhas)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    pp = sub.add_parser("planejar")
    pp.add_argument("--saida", default="plano.json")
    pa = sub.add_parser("aplicar")
    pa.add_argument("plano")
    pa.add_argument("--tipo", choices=["commit", "pr"], required=True)
    pa.add_argument("--resumo")
    pa.add_argument("--aviso", help="arquivo com o aviso dos publicados sozinho (vira issue)")
    pr = sub.add_parser("resumo", help="resumo da semana: publicados e travados")
    pr.add_argument("--dias", type=int, default=7)
    pr.add_argument("--saida", default="resumo.md")
    pf = sub.add_parser("fila", help="processa a fila pública de tickers novos (Issues do GitHub)")
    pf.add_argument("--max", type=int, default=FILA_MAX_POR_RUN)
    pf.add_argument("--issue", type=int, default=None,
                    help="processa só esta Issue (nº), disparado pelo gatilho issues:opened - Issue #48 item 7")
    pf.add_argument("--banco-auto", action="store_true",
                    help="se o ticker for banco, preenche banco.json/biblioteca.json/contabil_br*/dados_fixos.json "
                         "sozinho e abre PR (pedido pelo usuário em 04/12/2026) - desligado por padrão")
    sub.add_parser("outlook-trimestral", help="guidance trimestral (EUA), só informativo")
    po = sub.add_parser("datas-oficiais", help="data oficial do próximo resultado (SEC, com candidata do RI)")
    po.add_argument("--relatorio-datas", default="",
                    help="arquivo onde escrever as datas oficiais do próximo resultado gravadas na rodada (só se houver)")
    args = p.parse_args(argv)
    if args.cmd == "outlook-trimestral":
        tab = atualizar_outlook_trimestral_eua()
        log.info("outlook trimestral: %d ticker(s) com dado", len(tab))
        return 0
    if args.cmd == "datas-oficiais":
        # data OFICIAL do próximo resultado (utils/data_oficial_resultado.py): nunca derruba o robô
        from utils.lotes import Prazo
        try:
            from utils import data_oficial_resultado as dor
            with cache_da_execucao():
                texto = dor.relatorio(dor.atualizar(prazo=Prazo(PRAZO_DATAS_MIN)))
            if texto and args.relatorio_datas:
                Path(args.relatorio_datas).write_text(texto, encoding="utf-8")
        except Exception as e:  # noqa: BLE001
            isolamento.falha("todos", "datas", "robô", e)      # estimativas mantidas
        return 0
    if args.cmd == "resumo":
        Path(args.saida).write_text(resumo_semana(_ler_json(ARQ_LOG, []), dt.date.today(), args.dias), encoding="utf-8")
        return 0
    if args.cmd == "fila":
        banco_fn = None
        if args.banco_auto:
            import utils.fetch_banco as fb
            banco_fn = fb.banco_fn_real
        resultados = processar_fila(max_por_run=args.max, numero=args.issue, banco_fn=banco_fn)
        validados = sum(r["validado"] for r in resultados)
        bancos_pr = sum(1 for r in resultados if (r.get("banco") or {}).get("pr_url"))
        log.info("fila: %d ticker(s) processado(s), %d validado(s), %d travado(s), %d PR(s) de banco aberto(s)",
                 len(resultados), validados, len(resultados) - validados, bancos_pr)
        return 0
    if args.cmd == "planejar":
        def gravar(plano):
            isolamento.gravar_texto(Path(args.saida), json.dumps(plano, ensure_ascii=False, indent=2))

        plano = planejar(ao_avancar=gravar)
        gravar(plano)
        log.info("plano: %s", ", ".join(f"{i['ticker']}={i['acao']}" for i in plano) or "nenhum ticker")
        return 0
    plano = json.loads(Path(args.plano).read_text(encoding="utf-8"))
    aplicados = aplicar(plano, args.tipo)
    log.info("%s: %d ticker(s) gravado(s)", args.tipo, len(aplicados))
    if args.resumo and aplicados:
        Path(args.resumo).write_text(resumo_pr(aplicados), encoding="utf-8")
    if args.aviso and aplicados and args.tipo == "commit":
        Path(args.aviso).write_text(aviso_publicado(aplicados), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
