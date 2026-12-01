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

Formato de `utils/banco.json`:
{
  "BBAS3": {
    "ri": ["bb.com.br", "mziq.com"],          # domínios do RI aceitos como oficiais p/ este ticker
    "indicadores": {
      "inadimplencia_90d": {"valor": 3.5, "unidade": "%", "periodo": "3T26",
                            "fonte": "Análise do Desempenho 3T26", "link": "https://...",
                            "pagina": "p. 12"},
      "carteira_credito": {"valor": 1.2e12, "unidade": "R$", "periodo": "3T26", ...,
                           "segmentos": [{"nome": "Pessoa Física", "valor": 3.1e11}, ...]},
      ...
    }
  }
}
"""
from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

ARQ_BANCO = Path(__file__).parent / "banco.json"

# Domínios oficiais aceitos para QUALQUER ticker (SEC, CVM, B3). O RI de cada empresa entra pelo
# campo "ri" do próprio ticker em banco.json (mesmo padrão do "ri" de utils/ttm_auto.py).
DOMINIOS_OFICIAIS = ("sec.gov", "cvm.gov.br", "b3.com.br")

# (chave em banco.json, rótulo na tela) - a ORDEM desta tupla é a ordem da tela.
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

def eh_banco(info: dict | None) -> bool:
    """True se o Yahoo classifica o ativo como banco ("Banks - Regional", "Banks - Diversified"...).
    Só pelo dado do próprio ativo - nunca por lista de tickers travada no código."""
    if not info:
        return False
    industria = str(info.get("industry") or info.get("industryKey") or "").lower()
    # cobre "Banks - Regional", "Banks—Diversified" (travessão) e a chave "banks-regional"
    return industria.startswith("banks")

def _dominio_oficial(link: str, ri: list[str]) -> bool:
    try:
        u = urlparse(link)
    except ValueError:
        return False
    host = ""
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
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v  # descarta NaN

def linha_valida(registro: dict | None, ri: list[str]) -> bool:
    """Linha só aparece com valor CONTÁBIL numérico + fonte + link oficial + página."""
    if not isinstance(registro, dict):
        return False
    if not _numero(registro.get("valor")):
        return False
    if not str(registro.get("fonte") or "").strip() or not str(registro.get("pagina") or "").strip():
        return False
    return _dominio_oficial(str(registro.get("link") or ""), ri)

def _segmentos(registro: dict) -> list[dict]:
    """Segmentos da carteira: só os que têm nome + valor numérico (o resto é descartado, nunca
    preenchido)."""
    saida = []
    for s in registro.get("segmentos") or []:
        if isinstance(s, dict) and str(s.get("nome") or "").strip() and _numero(s.get("valor")):
            saida.append({"nome": str(s["nome"]).strip(), "valor": float(s["valor"])})
    return saida

def montar_bloco(registro_ticker: dict | None) -> dict:
    """Transforma o registro de banco.json no que a tela lê - só linhas válidas, na ordem fixa."""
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
        # CORREÇÃO DUPLICAÇÃO: se pagina == fonte, não manda pagina pra tela,
        # senão o JS junta "fonte, pagina" e mostra 2x. Mantém a validação acima.
        if pagina == fonte:
            pagina = ""
        linha = {
            "chave": chave, "rotulo": rotulo, "valor": float(r["valor"]),
            "unidade": str(r.get("unidade") or ""), "periodo": str(r.get("periodo") or ""),
            "fonte": fonte, "link": str(r["link"]), "pagina": pagina,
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
    """Ponto de entrada da tela. None = não é banco (bloco não aparece). Para banco, devolve o bloco
    com só as linhas que têm fonte oficial completa (pode vir com 0 linhas - a tela avisa)."""
    if not eh_banco(info):
        return None
    base = carregar() if dados is None else dados
    return montar_bloco(base.get(ticker_curto.upper()))
