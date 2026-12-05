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
# utils/banco_usd.json (05/12/2026, BDR Nubank/ROXO34): empresa que reporta em US$ mas é cotada em
# R$ (ou banco americano futuro) nunca entra em banco.json (que não tem campo de moeda - os
# valores monetários lá são sempre R$, sem dizer). Arquivo novo, separado, com "moeda" explícita;
# ticker cadastrado aqui NUNCA é misturado com banco.json (regra do usuário).
ARQ_BANCO_USD = Path(__file__).parent / "banco_usd.json"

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

def eh_banco(info: dict | None) -> bool:
    if not info:
        return False
    industria = str(info.get("industry") or info.get("industryKey") or "").lower()
    return industria.startswith("banks")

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

def _segmentos(registro: dict) -> list[dict]:
    saida = []
    for s in registro.get("segmentos") or []:
        if isinstance(s, dict) and str(s.get("nome") or "").strip() and _numero(s.get("valor")):
            saida.append({"nome": str(s["nome"]).strip(), "valor": float(s["valor"])})
    return saida

_CHAVES_INDICADORES = {chave for chave, _ in INDICADORES}

def _indicadores_do_registro(reg: dict) -> dict:
    """Aceita os 2 formatos já gravados em `banco.json`: `{"ri": [...], "indicadores": {...}}`
    (cadastro manual, BBAS3/BBDC4/ITUB4) OU os indicadores direto no nível raiz do ticker, sem o
    wrapper "indicadores" (robô de banco automático, achado em produção com SANB11 depois do
    PR #138 - bug de leitura, não de dado: os valores com fonte+link+página estavam certos, só o
    front não achava a chave)."""
    if "indicadores" in reg:
        return reg.get("indicadores") or {}
    if _CHAVES_INDICADORES & reg.keys():
        return reg
    return {}

def montar_bloco(registro_ticker: dict | None) -> dict:
    reg = registro_ticker or {}
    ri = reg.get("ri") or []
    inds = _indicadores_do_registro(reg)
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


def carregar_usd(caminho: Path = ARQ_BANCO_USD) -> dict:
    return carregar(caminho)

def _tem_indicador_valido_registrado(ticker_curto: str, base: dict) -> bool:
    """Mesmo fallback de `utils.banco_biblioteca._eh_banco_ou_tem_inadimplencia` (04/12/2026, bug
    achado em produção: `eh_banco(info)` depende do Yahoo devolver sector/industry - `tk.info` às
    vezes falha no Streamlit Cloud e `d["info"]` cai pro `{}` de fallback, derrubando a aba Banco
    inteira mesmo com `utils/banco.json` cadastrado).

    Ampliado em 05/12/2026 (BPAC11, banco de investimento, achado testando depois do BBDC3): exigia
    especificamente Inadimplência 90 dias COMPLETA, mas banco de investimento nunca reporta
    inadimplência/PDD/custo do crédito/margem financeira no formato de varejo - só Basileia/Capital
    Principal/Carteira de crédito, por exemplo. Exigir inadimplência escondia o bloco inteiro mesmo
    com dado real e fonte oficial completa gravados. Agora considera banco quando QUALQUER um dos
    indicadores do bloco (`INDICADORES`) está completo (valor + fonte + link + página oficial) -
    nunca lista de tickers travada no código; PETR4 com "basileia" cadastrado, por exemplo, continua
    None (ver tests/test_banco.py). Dentro do bloco, cada linha ainda só aparece com dado próprio
    (`montar_bloco`) - isso não muda: nenhuma linha de varejo é inventada pro BPAC11."""
    reg = (base.get(ticker_curto.upper()) or {})
    inds, ri = _indicadores_do_registro(reg), reg.get("ri") or []
    return any(linha_valida(inds.get(chave), ri) for chave, _ in INDICADORES)

def bloco_banco(ticker_curto: str, info: dict | None, dados: dict | None = None,
                dados_usd: dict | None = None) -> dict | None:
    # banco_usd.json tem prioridade absoluta: ticker cadastrado lá nunca lê banco.json (regra do
    # usuário, "nunca mistura" - 05/12/2026). `montar_bloco` já formata cada linha pela `unidade`
    # gravada no próprio registro ("US$"/"%"), nunca pela moeda da cotação - sem mudança nenhuma
    # necessária no front pra esse bloco.
    base_usd = carregar_usd() if dados_usd is None else dados_usd
    reg_usd = base_usd.get(ticker_curto.upper())
    if reg_usd is not None:
        return montar_bloco(reg_usd)
    base = carregar() if dados is None else dados
    if not eh_banco(info) and not _tem_indicador_valido_registrado(ticker_curto, base):
        return None
    return montar_bloco(base.get(ticker_curto.upper()))
    