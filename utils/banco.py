"""Bloco "Banco" da tela de detalhe: indicadores específicos de bancos.

Só aparece para ticker que o Yahoo classifica como banco (`eh_banco`, pelo setor/indústria do
próprio `info` - nunca por lista de tickers no código). Para qualquer outro ticker, `bloco_banco`
devolve None e a tela não mostra nada.

Ordem fixa das linhas (pedido do usuário, 30/11/2026):
    1. Inadimplência 90 dias
    2. PDD / Provisão + Custo do crédito
    3. Índice de cobertura
    4. Carteira de crédito total e por segmento
    5. Margem financeira
    6. Índice de Basileia / Capital principal

REGRAS TRAVADAS (mesmas do resto do projeto - ver CLAUDE.md, seções 2 e 6):
- Fonte só oficial: RI da empresa, SEC, CVM ou B3. Cada linha precisa de `fonte` + `link` (https,
  domínio oficial) + `pagina`. Faltou qualquer um: a linha é escondida (nunca "Sem dado" solto).
- Nunca inventa número: os valores vêm só de `utils/banco.json`, gravado com fonte (à mão ou por
  robô que passe pelas mesmas travas). Este módulo não busca nada na rede e não calcula nada novo.
- Contábil é o principal (`valor`). Ajustado/gerencial só como `valor_ajustado`, mostrado à parte
  com a etiqueta [Ajustado] - nunca no lugar do contábil. Linha só com ajustado (sem contábil) é
  escondida.
- Nada de recomendação, preço justo ou backtest: só o número, a unidade, o período e a fonte.
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

ARQ_BANCO = Path(__file__).parent / "banco.json"
DOMINIOS_OFICIAIS = ("sec.gov", "cvm.gov.br", "b3.com.br")

INDICADORES = (
    ("inadimplencia_90d", "Inadimplência 90 dias"),
    ("pdd", "PDD / Provisão"),
    ("custo_credito", "Custo do crédito"),
    ("indice_cobertura", "Índice de cobertura"),
    ("carteira_credito", "Carteira de crédito"),
    ("margem_financeira", "Margem financeira"),
    ("basileia", "Índice de Basileia"),
    ("capital_principal", "Capital principal"),
)

def _ticker_curto(ticker: str) -> str:
    """BBAS3.SA -> BBAS3, bbas3 -> BBAS3. O JSON só tem ticker curto."""
    t = str(ticker or "").strip().upper()
    if t.endswith(".SA"):
        t = t[:-3]
    return t

def eh_banco(info: dict | None) -> bool:
    """True se o Yahoo classifica o ativo como banco. Só pelo dado do próprio ativo."""
    if not info:
        return False
    industria = str(info.get("industry") or info.get("industryKey") or "").lower()
    if industria.startswith("banks"):
        return True
    # Fallback: Yahoo às vezes vem sem industry, mas com sector + nome
    setor = str(info.get("sector") or info.get("sectorKey") or "").lower()
    nome = str(info.get("longName") or info.get("shortName") or "").lower()
    if "bank" in industria or "banco" in nome:
        return True
    # Ex: sector=Financial Services + industry vazia, mas nome contém "banco" - já coberto acima
    # Não usar sector sozinho, senão toda financeira vira banco
    return False

def _dominio_oficial(link: str, ri: list[str]) -> bool:
    try:
        u = urlparse(link)
    except ValueError:
        return False
    if u.scheme != "https" or not u.hostname:
        return False
    host = u.hostname.lower()
    aceitos = list(DOMINIOS_OFICIAIS) + [d.lower() for d in ri or []]
    return any(host == d or host.endswith("." + d) for d in aceitos)

def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v

def linha_valida(registro: dict | None, ri: list[str]) -> bool:
    if not isinstance(registro, dict):
        return False
    if not _numero(registro.get("valor")):
        return False
    if not str(registro.get("fonte") or "").strip() or not str(registro.get("pagina") or "").strip():
        return False
    return _dominio_oficial(str(registro.get("link") or ""), ri)

def texto_fonte(fonte: str, pagina: str) -> str:
    """FIX duplicata: se pagina já está dentro da fonte, mostra só 1 vez.
    Ex: 'Bradesco - Análise...' / 'Análise...' -> 'Bradesco - Análise...'
    Ex: 'Análise...' / 'Análise...' -> 'Análise...'
    Ex: 'Análise...' / 'p. 45' -> 'Análise..., p. 45'
    """
    f = str(fonte or "").strip()
    p = str(pagina or "").strip()
    if not p or p == f or p in f:
        return f
    return f"{f}, {p}"

def _segmentos(registro: dict) -> list[dict]:
    saida = []
    for s in registro.get("segmentos") or []:
        if isinstance(s, dict) and str(s.get("nome") or "").strip() and _numero(s.get("valor")):
            saida.append({"nome": str(s["nome"]).strip(), "valor": float(s["valor"])})
    return saida

def montar_bloco(registro_ticker: dict | None) -> dict:
    reg = registro_ticker or {}
    ri = reg.get("ri") or []
    inds = reg.get("indicadores") or {}
    linhas = []
    for chave, rotulo in INDICADORES:
        r = inds.get(chave)
        if not linha_valida(r, ri):
            continue
        fonte = str(r["fonte"]).strip()
        pagina = str(r["pagina"]).strip()
        linha = {
            "chave": chave, "rotulo": rotulo, "valor": float(r["valor"]),
            "unidade": str(r.get("unidade") or ""), "periodo": str(r.get("periodo") or ""),
            "fonte": fonte, "link": str(r["link"]), "pagina": pagina,
            "textoFonte": texto_fonte(fonte, pagina),
        }
        if _numero(r.get("valor_ajustado")):
            linha["valorAjustado"] = float(r["valor_ajustado"])
        if chave == "carteira_credito":
            segs = _segmentos(r)
            if segs:
                linha["segmentos"] = segs
        linhas.append(linha)
    return {"linhas": linhas}

def carregar(caminho: Path = ARQ_BANCO) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}

def bloco_banco(ticker_curto: str, info: dict | None, dados: dict | None = None) -> dict | None:
    if not eh_banco(info):
        return None
    base = carregar() if dados is None else dados
    # CORREÇÃO: aceita BBAS3.SA ou BBAS3, procura nas 2 chaves
    chave = _ticker_curto(ticker_curto)
    reg = base.get(chave) or base.get(str(ticker_curto or "").strip().upper())
    return montar_bloco(reg)
