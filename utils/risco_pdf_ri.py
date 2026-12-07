"""Extração de CONTEXTO do PDF do RI (release de resultado/apresentação) pro Alerta de Risco -
Modo Conservador (empresas não-financeiras). NUNCA dispara o alerta (ver `utils/risco_naofinanceiro.
py` - esse só lê `utils/balanco_cvm.json`, nunca este módulo): o que sai daqui é só um card de
CONTEXTO, mostrado ABAIXO do alerta, com layout diferente (texto simples, nunca barra/comparação) -
pra não passar a impressão de que é mais um dos 4 indicadores que dispara cor.

Só 3 campos, os únicos que normalmente aparecem como NÚMERO ISOLADO e citável no release (não
dentro de texto corrido de MD&A):
    - backlog (carteira de pedidos/vendas)
    - distratos
    - estoque_parado (estoque de unidades/produtos parados)

PROIBIDO (CLAUDE.md 2.1 - nunca inventar): inadimplência de cliente não-bancária, guidance,
covenant. Esses não existem como número isolado e citável no release na maioria dos casos - viraria
interpretação de texto corrido, não extração. Ver CAMPOS abaixo: só esses 3 existem no esquema.

Mesma arquitetura de `utils/fetch_banco.py` (revisão cruzada), simplificada pro caso de só 3 campos
textuais/numéricos num release:
    1. Âncora de texto - a API só pode devolver um valor que vem acompanhado do TRECHO literal de
       onde tirou (nunca "leitura livre"/resumo).
    2. 2 chamadas INDEPENDENTES; só mantém o campo se as duas concordarem (mesma tolerância de
       `fetch_banco._concordam`).
    3. O trecho citado precisa existir literalmente no PDF (`_confere_trecho`, mesma função).
    4. PDF escaneado (sem camada de texto - `texto` vazio e sem bytes de PDF usável) ou
       baixa confiança (as 2 chamadas discordam, ou trecho não bate): o campo não aparece - nunca
       "dado não validado" fake, simplesmente some (igual qualquer dado ausente, regra 2.3).
    5. Nada vira card na tela sozinho: tudo vai pro rascunho `pendente/<TICKER>.json`
       (`utils.pendente.estagiar`, destino `risco_pdf_ri.json`) esperando "aprovar"/"rejeitar"
       manual - só depois de aprovado é que entra em `utils/risco_pdf_ri.json` e a tela mostra.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from utils.fetch_banco import _chamar_claude, _concordam, _confere_trecho, _para_valor
from utils.pendente import estagiar

log = logging.getLogger(__name__)

ARQ_RISCO_PDF_RI = Path(__file__).parent / "risco_pdf_ri.json"

CAMPOS = {
    "backlog": "Backlog / carteira de pedidos ou vendas, valor em R$ (ou a unidade que o release usar)",
    "distratos": "Distratos do trimestre, valor em R$ (ou % da receita bruta, como o release trouxer)",
    "estoque_parado": "Estoque de unidades/produtos parados ou não vendidos, valor em R$ ou unidades",
}

_ESQUEMA_RISCO_PDF_RI = {
    "type": "object",
    "properties": {
        campo: {
            "type": ["object", "null"],
            "properties": {
                "valor": {"type": "string"},
                "unidade": {"type": "string"},
                "trecho": {"type": "string"},
                "pagina": {"type": "string"},
            },
            "required": ["valor", "trecho"],
        }
        for campo in CAMPOS
    },
}

_INSTRUCAO = """Leia o release de resultados/apresentação da empresa {ticker} (documento anexo).

Procure SÓ os campos abaixo, cada um deles tem que aparecer como um NÚMERO ISOLADO no documento
(em tabela ou destaque), nunca dentro de um parágrafo de texto corrido explicando a operação:
{lista}

Pra cada campo, devolva o valor e o TRECHO EXATO (cópia literal, palavra por palavra) de onde você
tirou o número - sem o trecho literal existir no documento, não preencha o campo, deixe null.
NUNCA resuma, estime ou interprete texto corrido como se fosse esse número. Campo que não aparecer
como número isolado no documento: deixe null, nunca invente.

Responda só em JSON, nas chaves exatas acima."""


def _instrucao(ticker: str) -> str:
    lista = "\n".join(f"- {campo}: {rotulo}" for campo, rotulo in CAMPOS.items())
    return _INSTRUCAO.format(ticker=ticker, lista=lista)


def extrair_contexto_pdf_ri(pdf: bytes, texto: str, ticker: str, *, chamar=None) -> dict | None:
    """1 passagem. Devolve {campo: {"valor","unidade","trecho","pagina"} | None} ou None se a API
    não respondeu nada aproveitável (ou, sem PDF e sem texto, nem chama a API - PDF escaneado sem
    camada de texto cai aqui)."""
    if not texto and not (pdf and pdf.lstrip().startswith(b"%PDF")):
        return None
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
        log.error("  resposta fora do formato (contexto PDF do RI)")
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
        valor = _para_valor("periodo", item["valor"])  # texto (número já formatado + unidade variável)
        resultado[campo] = {"valor": valor, "unidade": item.get("unidade") or "", "trecho": trecho,
                            "pagina": item.get("pagina") or ""}
    return resultado


def extrair_contexto_pdf_ri_revisado(pdf: bytes, texto: str, ticker: str, *, chamar=None) -> dict:
    """Revisão cruzada: 2 chamadas INDEPENDENTES, só mantém o campo se as 2 concordarem (mesma
    regra de `fetch_banco.extrair_campos_banco_revisado`). Discordância ou PDF sem texto
    aproveitável: campo fica None - nunca mostra número de baixa confiança."""
    passo1 = extrair_contexto_pdf_ri(pdf, texto, ticker, chamar=chamar) or {}
    passo2 = extrair_contexto_pdf_ri(pdf, texto, ticker, chamar=chamar) or {}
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


def estagiar_contexto_pdf_ri(ticker: str, extraido: dict, *, fonte: str, link: str) -> dict | None:
    """Monta o rascunho pro fluxo "entrada única" (`utils.pendente`) - nunca grava direto em
    `risco_pdf_ri.json`. Devolve None se nenhum dos 3 campos passou na extração (nada a revisar).
    `estagiar()` já recusa se faltar fonte/link/página em algum valor (regra 2.1) - aqui sempre
    passamos fonte/link do release; a página é por campo (`item["pagina"]`, vem da própria
    extração)."""
    campos = {campo: {**item, "fonte": fonte, "link": link, "periodo": None}
             for campo, item in extraido.items() if item is not None}
    if not campos:
        return None
    return estagiar(ticker, tipo="contexto_risco_pdf_ri", destino=["risco_pdf_ri.json"], campos=campos,
                    pendencias=[f"{campo}: sem número isolado citável no documento" for campo in CAMPOS if campo not in campos])


def carregar(caminho: Path = ARQ_RISCO_PDF_RI) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


_TITULOS = {"backlog": "Backlog / carteira de pedidos", "distratos": "Distratos", "estoque_parado": "Estoque parado"}


def contexto_pdf_ri(ticker_curto: str, base: dict | None = None) -> list[dict] | None:
    """Pros 3 campos JÁ APROVADOS (`utils/risco_pdf_ri.json`, nunca direto do rascunho) do ticker -
    card de CONTEXTO abaixo do alerta, nunca gatilho. None se não há nenhum campo aprovado."""
    base = carregar() if base is None else base
    reg = base.get(ticker_curto.upper()) or {}
    linhas = []
    for campo, titulo in _TITULOS.items():
        item = reg.get(campo)
        if not isinstance(item, dict) or not item.get("valor"):
            continue
        if not str(item.get("fonte") or "").strip() or not str(item.get("link") or "").strip():
            continue
        linhas.append({"chave": campo, "titulo": titulo, "valor": str(item["valor"]), "unidade": item.get("unidade") or "",
                       "trecho": item.get("trecho") or "", "fonte": item["fonte"], "link": item["link"],
                       "pagina": item.get("pagina") or ""})
    return linhas or None
