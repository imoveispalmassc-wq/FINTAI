"""Fluxo "entrada única" (pedido do usuário, 05/12/2026): o usuário manda só "adicionar TICKER" e
não fica esperando no chat enquanto o robô lê o documento oficial, extrai os números e monta o
pacote pra revisão. Este módulo é o meio-campo entre a pesquisa (feita por fora, lendo CVM/SEC) e
os arquivos oficiais (`dados_fixos.json`, `dados_usd.json`, `banco.json`, `banco_usd.json`,
`biblioteca.json`): nada aqui é gravado como oficial - fica em `pendente/<TICKER>.json` até o
usuário mandar "aprovar" ou "rejeitar" numa tela só.

Regras travadas (mesmo espírito de `utils/revisao_pr.py`, aplicadas ANTES de virar PR/commit):
- Toda entrada numérica (`valor`) precisa de `fonte` + `link` + `pagina` - sem isso, `estagiar()`
  recusa e não grava rascunho nenhum "pela metade" sem dizer o que falta.
- Ticket cujo resultado vem em moeda diferente da cotação (`moeda_resultado` != `moeda_cotacao`)
  NUNCA pode ter como destino um arquivo que assume R$ sem campo de moeda (`dados_fixos.json`,
  `banco.json`) - tem que ir pro par `_usd.json` (mesma decisão do ROXO34, CLAUDE.md 2.1). Sem
  conversão cambial em lugar nenhum: TTM incompleto (menos de 4 trimestres) fica com
  `status="incompleto"` e a mensagem de revisão lista o que falta, nunca estima.
- `aprovar()` só devolve os dados pra quem chama gravar no arquivo oficial (o merge + commit
  continuam manuais, com diff mostrado e confirmação separada - ver CLAUDE.md seção 8). Nunca
  commita sozinho.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PASTA = RAIZ / "pendente"

ARQUIVOS_RS = ("dados_fixos.json", "banco.json")        # assumem R$, sem campo de moeda
ARQUIVOS_USD = ("dados_usd.json", "banco_usd.json")     # moeda explícita, nunca mistura com os de cima


def _chave(ticker: str) -> str:
    t = ticker.strip().upper()
    return t[:-3] if t.endswith(".SA") else t


def caminho(ticker: str) -> Path:
    return PASTA / f"{_chave(ticker)}.json"


def _leafs_com_valor(obj) -> list[dict]:
    """Acha, recursivamente, todo dict que parece um registro de dado ("valor" numérico) - mesma
    ideia de `utils.banco.linha_valida`, mas genérica pra qualquer formato (dados_fixos ou banco)."""
    achados = []
    if isinstance(obj, dict):
        if isinstance(obj.get("valor"), (int, float)) and not isinstance(obj.get("valor"), bool):
            achados.append(obj)
        for v in obj.values():
            achados.extend(_leafs_com_valor(v))
    elif isinstance(obj, list):
        for v in obj:
            achados.extend(_leafs_com_valor(v))
    return achados


def validar_fontes(campos: dict) -> list[str]:
    """Lista de erros (vazia = tudo certo): cada valor numérico precisa de fonte+link+pagina."""
    erros = []
    for leaf in _leafs_com_valor(campos):
        for campo in ("fonte", "link", "pagina"):
            if not str(leaf.get(campo) or "").strip():
                ref = leaf.get("tri") or leaf.get("periodo") or "(sem período)"
                erros.append(f"{ref}: falta '{campo}'")
    return erros


def estagiar(ticker: str, *, tipo: str, destino: list[str], campos: dict,
             moeda_resultado: str | None = None, moeda_cotacao: str | None = None,
             pendencias: list[str] | None = None) -> dict:
    """Grava (ou atualiza) o rascunho em `pendente/<TICKER>.json`. Recusa (levanta ValueError) se
    faltar fonte/link/página em qualquer valor, ou se o destino misturar moeda (resultado em US$
    indo pra arquivo que assume R$ sem dizer)."""
    erros = validar_fontes(campos)
    trava_moeda = bool(moeda_resultado) and bool(moeda_cotacao) and moeda_resultado.upper() != moeda_cotacao.upper()
    if trava_moeda:
        destino_errado = [d for d in destino if d in ARQUIVOS_RS]
        if destino_errado:
            erros.append(
                f"moeda do resultado ({moeda_resultado}) difere da cotação ({moeda_cotacao}): "
                f"destino não pode ser {destino_errado} - use o par _usd.json, sem conversão cambial"
            )
    if erros:
        raise ValueError("estagiar() recusado:\n- " + "\n- ".join(erros))
    rascunho = {
        "ticker": _chave(ticker),
        "tipo": tipo,
        "destino": destino,
        "status": "pendente_revisao",
        "criado_em": dt.datetime.now().strftime("%d/%m/%Y %H:%M"),
        "moeda_resultado": moeda_resultado,
        "moeda_cotacao": moeda_cotacao,
        "trava_moeda": trava_moeda,
        "pendencias": pendencias or [],
        "campos": campos,
    }
    PASTA.mkdir(exist_ok=True)
    caminho(ticker).write_text(json.dumps(rascunho, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return rascunho


def carregar(ticker: str) -> dict | None:
    p = caminho(ticker)
    if not p.exists():
        return None
    return json.loads(p.read_text(encoding="utf-8"))


def listar() -> list[str]:
    """Tickers com rascunho aguardando revisão (status pendente_revisao), mais recente primeiro."""
    if not PASTA.exists():
        return []
    vistos = []
    for p in sorted(PASTA.glob("*.json")):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if r.get("status") == "pendente_revisao":
            vistos.append(r["ticker"])
    return vistos


def _resumo_campos(campos: dict, limite: int = 4) -> list[str]:
    linhas = []
    for leaf in _leafs_com_valor(campos):
        unidade = leaf.get("unidade") or ""
        ref = leaf.get("tri") or leaf.get("periodo") or ""
        linhas.append(f"{ref} {leaf['valor']:,.2f} {unidade} (fonte: {leaf.get('fonte')}, pág. {leaf.get('pagina')})".strip())
    return linhas[:limite]


def mensagem_revisao(ticker: str) -> str:
    """Monta o aviso de 'pronto para revisar' no formato pedido pelo usuário: resumo dos valores
    + fonte + o que falta, numa mensagem só (sem o usuário precisar ficar no chat perguntando)."""
    r = carregar(ticker)
    if r is None:
        return f"{_chave(ticker)}: nenhum rascunho em pendente/."
    linhas = [f"{r['ticker']} pronto para revisar ({r['tipo']}, destino: {', '.join(r['destino'])}):"]
    linhas.extend(f"  - {l}" for l in _resumo_campos(r["campos"]))
    if r.get("trava_moeda"):
        linhas.append(
            f"  - Moeda: resultado em {r['moeda_resultado']}, cotação em {r['moeda_cotacao']} -> "
            f"P/L e LPA ficam 'Dados indisponíveis' (sem câmbio, sem mistura)."
        )
    if r.get("pendencias"):
        linhas.append("Pendências: " + "; ".join(r["pendencias"]))
    linhas.append('Responda "aprovar" ou "rejeitar".')
    return "\n".join(linhas)


def aprovar(ticker: str) -> dict:
    """Marca aprovado e devolve o rascunho pra quem chama gravar no(s) arquivo(s) oficial(is) -
    este módulo nunca grava em `dados_fixos.json`/`banco.json`/etc. nem commita sozinho (regra do
    usuário: ele revisa em 1 tela, só depois disso grava e commita)."""
    r = carregar(ticker)
    if r is None:
        raise ValueError(f"{_chave(ticker)}: nenhum rascunho pendente.")
    caminho(ticker).unlink(missing_ok=True)
    return r


def rejeitar(ticker: str, motivo: str = "") -> None:
    caminho(ticker).unlink(missing_ok=True)
