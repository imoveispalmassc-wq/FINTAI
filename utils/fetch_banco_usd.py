"""Robô de preenchimento automático de banco/fintech que reporta em moeda ESTRANGEIRA mas é
cotado em R$ (BDR na B3, ex.: Nubank/ROXO34, sede Cayman Islands, resultado em US$ - SEC EDGAR,
Form 6-K) - pedido do usuário em 05/12/2026: "o robô precisa acordar sozinho quando a Issue 'Fila:
TICKER' abrir". Mesmo padrão do `utils/fetch_banco.py` (CVM/R$): revisão cruzada de 2 chamadas
independentes da API do Claude (só grava quando concordam e o trecho citado existe de verdade no
documento), nunca mergeia sozinho (PR sempre em DRAFT), nunca inventa.

Diferença chave: NUNCA escreve em `utils/banco.json`/`utils/dados_fixos.json`/`utils/biblioteca.json`
(que assumem R$ sem campo de moeda) - só em `utils/dados_usd.json`/`utils/banco_usd.json`, com
`moeda` sempre explícita (CLAUDE.md 2.1, decisão do usuário em 05/12/2026 pro caso ROXO34). Sem
conversão cambial em lugar nenhum: TTM com menos de 4 trimestres fica `status="incompleto"`.

Antes de abrir o PR, roda as 4 travas de `utils/revisao_pr.py` (antes = o que já está em
`origin/main`, depois = o arquivo recém-gravado) e inclui o veredito no corpo do PR - falhou
alguma: o PR ainda abre (sempre DRAFT), mas avisado com destaque pra revisão humana.
"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import re
from pathlib import Path

from utils import revisao_pr
from utils.fetch_banco import (
    _RAIZ,
    CAMPOS,
    PERIODO_RE,
    TICKER_B3,
    _ESQUEMA_BANCO,
    _chamar_claude,
    _concordam,
    _confere_trecho,
    _git,
    _para_valor,
)
from utils.fetch_guidance import anexo_sec, cabecalho_sec, documentos_sec, tickers_sec

log = logging.getLogger("fetch_banco_usd")

ARQ_DADOS_USD = Path(__file__).parent / "dados_usd.json"
ARQ_BANCO_USD = Path(__file__).parent / "banco_usd.json"
ARQUIVOS_BANCO_USD = ["utils/dados_usd.json", "utils/banco_usd.json"]

# mesmos indicadores de utils.banco.INDICADORES, exceto "pdd" (termo em português - um banco
# estrangeiro reportando em inglês nunca vai usar esse nome, então ficaria sempre vazio por
# design; tirado daqui pra não poluir o resultado com "vazio" óbvio toda vez).
INDICADORES_MAP_USD = {
    "inadimplencia_90d": "%", "custo_credito": "US$", "indice_cobertura": "%",
    "carteira_credito": "US$", "margem_financeira": "%", "basileia": "%", "capital_principal": "%",
}

INSTRUCAO_USD = """Você está lendo um documento oficial em inglês (Form 6-K ou 8-K, SEC EDGAR) de
um banco/fintech que reporta resultados em US$ (DÓLAR AMERICANO), mas cujo BDR é negociado em R$
na B3 (bolsa brasileira). Ticker do BDR: {ticker}.

Para CADA campo abaixo, devolva um objeto {{"valor": "...", "trecho": "...", "pagina": "p. N"}} com
o trecho LITERAL (copiado, não parafraseado) de onde você tirou o valor, e a página do documento -
ou {{"valor": "", "trecho": "", "pagina": ""}} (as 3 strings vazias) se esse campo não aparece
claramente no documento (NUNCA estime, NUNCA calcule por conta própria, NUNCA converta pra outra
moeda, NUNCA use o valor de outro trimestre/outra empresa).

Campos:
{lista}

Regras que você tem de seguir à risca:
- Todo valor monetário vem em US$ (não em R$/BRL - este documento é da empresa estrangeira, em
  dólar americano), unidade ABSOLUTA (não "US$ 1.2 billion" - converta: ex. "US$1.2 billion" ->
  "1200000000").
- "patrimonio_liquido": SÓ conta se o trecho citar explicitamente que é atribuído aos acionistas/
  sócios CONTROLADORES ("attributable to controlling shareholders"/"equity holders of the
  parent"/"shareholders' equity" da própria empresa, nunca de uma subsidiária minoritária).
- "pdd": este documento normalmente NÃO usa esse termo (é conceito brasileiro/CVM) - devolva as
  3 strings vazias a menos que o documento cite EXPLICITAMENTE "PDD" ou equivalente reconhecido em
  português.
- "dividendo_por_acao": SÓ conta se o valor for explicitamente POR AÇÃO/POR ADS no documento
  ("per share"/"per ADS" perto do número). Valor agregado sem essa divisão não conta.
- "valor" é SEMPRE uma string. Para campo numérico, só o número em formato decimal simples, ponto
  como separador decimal, sem separador de milhar e sem "US$"/"%" (ex.: "1200000000", "15.3").
  Para "periodo" e "linha_lucro", "valor" é o texto em si (periodo no formato NT AA, ex.: "3T26",
  mesmo que o documento use "Q3 2026" ou "3Q26" - converta pro formato NTAA).
"""


def _instrucao_usd(ticker: str) -> str:
    lista = "\n".join(f"- {campo}: {rotulo}" for campo, rotulo in CAMPOS.items())
    return INSTRUCAO_USD.format(ticker=ticker, lista=lista)


def extrair_campos_banco_usd(texto: str, ticker: str, *, chamar=None) -> dict | None:
    """Mesma lógica de `utils.fetch_banco.extrair_campos_banco` (1 passagem: pede os campos,
    confirma trecho no documento, aplica convenções fixas), com o prompt em US$/inglês."""
    from utils.fetch_banco import CONVENCOES

    conteudo = [{"type": "text", "text": texto[:400_000]}, {"type": "text", "text": _instrucao_usd(ticker)}]
    bruto = _chamar_claude(conteudo, chamar)
    if not bruto:
        return None
    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        log.error("  resposta fora do formato (banco automático US$)")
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
            resultado[campo] = None
            continue
        resultado[campo] = {"valor": valor, "trecho": trecho, "pagina": item.get("pagina") or ""}
    return resultado


def extrair_campos_banco_usd_revisado(texto: str, ticker: str, *, chamar=None) -> dict:
    """Revisão cruzada: 2 chamadas INDEPENDENTES; só mantém um campo se as duas concordarem
    (mesma tolerância de 0,5% em número usada no robô CVM)."""
    passo1 = extrair_campos_banco_usd(texto, ticker, chamar=chamar) or {}
    passo2 = extrair_campos_banco_usd(texto, ticker, chamar=chamar) or {}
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


def _normalizar_nome(nome: str) -> str:
    s = re.sub(r"[^a-z0-9]+", " ", (nome or "").lower()).strip()
    for suf in (" ltd", " inc", " corp", " corporation", " sa", " plc", " nv", " co", " holdings"):
        if s.endswith(suf):
            s = s[: -len(suf)].strip()
    return s


def cik_por_nome(nome: str, cab: dict, *, mapa: dict | None = None) -> tuple[str, str] | None:
    """CIK pelo NOME da empresa (não pelo ticker): um BDR não tem o mesmo símbolo usado na SEC
    (ex. ROXO34 na B3 x "NU" na NYSE) - o match tem que ser pelo nome ("Nu Holdings Ltd.")."""
    alvo = _normalizar_nome(nome)
    if not alvo:
        return None
    dados = mapa if mapa is not None else tickers_sec(cab)
    for linha in dados.values():
        titulo = str(linha.get("title") or "")
        cand = _normalizar_nome(titulo)
        if cand and (cand == alvo or cand.startswith(alvo) or alvo.startswith(cand)):
            cik = linha.get("cik_str")
            return (f"{int(cik):010d}", titulo) if cik else None
    return None


def eh_banco_moeda_estrangeira(info: dict) -> bool:
    """Heurística (só decide se vale tentar o caminho SEC em vez do CVM - a confirmação de
    verdade é ler o documento oficial): banco pela indústria do Yahoo, cotado em R$ (B3), mas de
    empresa sediada fora do Brasil - sinal de BDR de banco/fintech estrangeiro que reporta em
    moeda diferente da cotação (ex.: Nu Holdings/ROXO34)."""
    from utils.banco import eh_banco

    if not eh_banco(info):
        return False
    pais = str(info.get("country") or "").strip()
    moeda = str(info.get("currency") or "").upper()
    return moeda == "BRL" and pais not in ("", "Brazil")


def localizar_releases_us(ticker: str, hoje: dt.date, *, nome_empresa: str, max_docs: int = 1,
                          cabecalho=cabecalho_sec, docs_fn=documentos_sec, anexo_fn=anexo_sec,
                          cik_fn=cik_por_nome) -> list[dict]:
    """Até `max_docs` 6-K/8-K mais recentes da empresa (achada pelo NOME, não pelo ticker B3), com
    texto já baixado. Default 1 (só o mais novo) - backfill histórico fica pra uma próxima rodada,
    mesma filosofia de "incompleto, nunca estimado" já usada em `utils/dados_usd.json`."""
    cab = cabecalho()
    if not cab:
        log.warning("banco automático US$: sem SEC_CONTACT_EMAIL, não consigo acessar a SEC")
        return []
    achado = cik_fn(nome_empresa, cab)
    if not achado:
        log.warning("banco automático US$: CIK de %r não encontrado na SEC", nome_empresa)
        return []
    cik, _titulo = achado
    docs = docs_fn(cik, cab)[:max_docs]
    resultado = []
    for d in docs:
        par = anexo_fn(d, cab)
        if not par:
            continue
        _link, texto = par
        if texto:
            resultado.append({**d, "link": _link, "texto": texto})
    return resultado


def montar_banco_automatico_usd(ticker: str, hoje: dt.date, *, nome_empresa: str, chamar=None,
                                localizar=None) -> dict | None:
    """Monta o resultado de 1 trimestre a partir do 6-K/8-K mais recente da SEC. Devolve None se
    não achou documento nem CIK, ou se nenhum campo passou na revisão cruzada; senão
    {"periodo": "3T26", "campos": {...}, "resumo": {"preenchidos": [...], "vazios": [...]}}."""
    if not TICKER_B3.fullmatch(ticker):
        return None
    releases = (localizar or localizar_releases_us)(ticker, hoje, nome_empresa=nome_empresa)
    if not releases:
        return None
    doc = releases[0]
    campos = extrair_campos_banco_usd_revisado(doc["texto"], ticker, chamar=chamar)
    periodo = campos.get("periodo")
    periodo_valor = periodo["valor"] if periodo else None
    if not periodo_valor or not PERIODO_RE.match(str(periodo_valor)):
        return None
    campos["_link"], campos["_data"] = doc["link"], doc.get("data", "")
    preenchidos = sorted(c for c, v in campos.items() if v is not None and not c.startswith("_") and c != "periodo")
    vazios = sorted(set(CAMPOS) - {"periodo"} - set(preenchidos))
    if not preenchidos:
        return None
    return {"periodo": periodo_valor, "campos": campos, "resumo": {"preenchidos": preenchidos, "vazios": vazios}}


def gravar_banco_automatico_usd(ticker: str, resultado: dict, hoje: dt.date, *,
                                arq_dados_usd: Path = ARQ_DADOS_USD, arq_banco_usd: Path = ARQ_BANCO_USD) -> bool:
    """Grava em `dados_usd.json` (lucro do trimestre, TTM só fecha com 4 reais) e `banco_usd.json`
    (indicadores do trimestre) - sempre com `moeda` explícita, nunca nos arquivos que assumem R$."""
    periodo, campos = resultado["periodo"], resultado["campos"]
    escreveu = False

    def _ler(caminho: Path) -> dict:
        return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}

    def _gravar(caminho: Path, dados: dict) -> None:
        caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lucro = campos.get("lucro_contabil")
    if lucro:
        dados = _ler(arq_dados_usd)
        entrada = dados.get(ticker, {})
        entrada.setdefault("moeda", "US$")
        entrada.setdefault("acoes_total", None)
        entrada.setdefault("acoes_fonte", None)
        entrada.setdefault("lucro_12m", None)
        entrada.setdefault("dividendo_12m", None)
        entrada.setdefault("patrimonio_liquido", None)
        entrada["fonte_oficial"] = "SEC EDGAR (Form 6-K/8-K) - robô automático de banco em moeda estrangeira"
        trimestres = entrada.get("trimestres") or []
        if not any(t.get("tri") == periodo for t in trimestres):
            linha_item = campos.get("linha_lucro")
            linha = linha_item["valor"] if linha_item else None
            trimestres.append({
                "tri": periodo, "fim": "", "lucro": lucro["valor"],
                "fonte": f'SEC EDGAR, Form 6-K/8-K, linha "{linha}"' if linha else "SEC EDGAR, Form 6-K/8-K",
                "link": campos["_link"], "pagina": lucro.get("pagina") or "",
                "data_release": campos.get("_data") or "",
            })
            entrada["trimestres"] = trimestres
        completo = len(entrada["trimestres"]) >= 4
        entrada["status"] = "ok" if completo else "incompleto"
        entrada["motivo_incompleto"] = None if completo else (
            f"Só {len(entrada['trimestres'])} trimestre(s) coletado(s) até agora; faltam "
            f"{4 - len(entrada['trimestres'])} para fechar os 4 trimestres "
            "(regra 3.8 - TTM nunca estimado com menos de 4)."
        )
        dados[ticker] = entrada
        _gravar(arq_dados_usd, dados)
        escreveu = True

    linhas_banco = {k: campos[k] for k in INDICADORES_MAP_USD if campos.get(k)}
    if linhas_banco:
        banco = _ler(arq_banco_usd)
        entrada = banco.get(ticker, {})
        entrada.setdefault("moeda", "US$")
        inds = entrada.get("indicadores", {})
        for k, v in linhas_banco.items():
            unidade = INDICADORES_MAP_USD[k]
            item = {"valor": v["valor"], "unidade": unidade, "periodo": periodo,
                    "fonte": f"SEC EDGAR, Form 6-K/8-K ({v.get('pagina') or 'sem página'})",
                    "link": campos["_link"], "pagina": v.get("pagina") or ""}
            if unidade == "US$":  # moeda só em campo monetário (regra do usuário, 05/12/2026)
                item["moeda"] = "US$"
            inds[k] = item
        entrada["indicadores"] = inds
        banco[ticker] = entrada
        _gravar(arq_banco_usd, banco)
        escreveu = True

    return escreveu


def ja_tem_banco_usd(ticker: str, *, arq_banco_usd: Path = ARQ_BANCO_USD) -> bool:
    banco = json.loads(arq_banco_usd.read_text(encoding="utf-8")) if arq_banco_usd.exists() else {}
    return bool((banco.get(ticker.upper()) or {}).get("indicadores"))


def criar_branch_banco_usd(ticker: str, hoje: dt.date, *, executar=None) -> str:
    branch = f"banco/{ticker.lower()}-usd-auto-{hoje:%Y%m%d}"
    _git(["config", "user.name", "fintai-bot"], executar=executar)
    _git(["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], executar=executar)
    _git(["fetch", "origin", "main"], executar=executar)
    _git(["checkout", "-B", branch, "origin/main"], executar=executar)
    return branch


def voltar_para_main_usd(*, executar=None) -> None:
    import subprocess

    try:
        _git(["checkout", "main"], executar=executar)
    except subprocess.CalledProcessError:
        log.warning("banco automático US$: não consegui voltar para main depois do PR")


def _ler_json_git(rel: str, *, ref: str = "origin/main", executar=None) -> dict:
    import subprocess

    r = (executar or subprocess.run)(["git", "show", f"{ref}:{rel}"], cwd=_RAIZ,
                                     capture_output=True, text=True)
    if r.returncode != 0:
        return {}
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        return {}


def rodar_4_travas(arquivos: list[str] = ARQUIVOS_BANCO_USD, *, executar=None) -> dict:
    """Roda `utils.revisao_pr.revisar` (as 4 travas de verdade - chamada direta da função Python,
    não a CLI) comparando `origin/main` (antes) com o que acabou de ser gravado localmente
    (depois), arquivo por arquivo. Devolve {arquivo: {"passou": bool, "falhas": {...}}}."""
    veredito = {}
    for rel in arquivos:
        antes = _ler_json_git(rel, executar=executar)
        caminho = _RAIZ / rel
        depois = json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}
        veredito[rel] = revisao_pr.revisar(antes, depois, arquivo=Path(rel).name)
    return veredito


def abrir_pr_banco_usd(ticker: str, branch: str, resumo: dict, hoje: dt.date, veredito: dict, *,
                       token: str | None = None, repo: str = "imoveispalmassc-wq/fintai",
                       executar=None) -> str | None:
    """Commita só `dados_usd.json`/`banco_usd.json`, empurra e abre o PR SEMPRE em DRAFT (pedido
    do usuário, 05/12/2026: "Abre PR em DRAFT, nunca direto na main") via `gh api`. Inclui o
    veredito das 4 travas no corpo - trava falhou não impede o PR de abrir (continua DRAFT de
    qualquer forma), só destaca pra revisão humana com atenção redobrada."""
    import subprocess

    token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        log.warning("banco automático US$: sem GITHUB_TOKEN/GH_TOKEN, não consigo abrir PR de %s", ticker)
        return None
    status = (executar or subprocess.run)(["git", "status", "--porcelain", *ARQUIVOS_BANCO_USD], cwd=_RAIZ,
                                          capture_output=True, text=True, check=True)
    if not status.stdout.strip():
        return None
    env = {**os.environ, "GH_TOKEN": token}
    passou = all(v["passou"] for v in veredito.values())
    linhas_travas = "\n".join(
        f"- `{arq}`: " + ("✅ passou" if v["passou"] else f"❌ falhou: {json.dumps(v['falhas'], ensure_ascii=False)}")
        for arq, v in veredito.items()
    )
    preenchidos = ", ".join(resumo.get("preenchidos", [])) or "nenhum"
    vazios = ", ".join(resumo.get("vazios", [])) or "nenhum"
    corpo = (
        f"Preenchimento automático de **{ticker}** (banco/fintech em moeda estrangeira, BDR cotado "
        f"em R$), robô da fila pública - {hoje:%d/%m/%Y}.\n\n"
        "Fonte: SEC EDGAR (Form 6-K/8-K), com revisão cruzada (2 passagens independentes da API "
        "do Claude, só grava quando concordam e o trecho é confirmado no documento).\n\n"
        "Moeda do resultado: US$. Nunca convertido/misturado com a cotação em R$ (CLAUDE.md 2.1) - "
        "grava só em `utils/dados_usd.json`/`utils/banco_usd.json`.\n\n"
        f"**Preenchido**: {preenchidos}\n\n"
        f"**Deixado vazio** (sem fonte oficial confirmada ou convenção não bateu, nunca inventado): {vazios}\n\n"
        f"**5 travas de `utils/revisao_pr.py`**:\n{linhas_travas}\n\n"
        + ("" if passou else "⚠️ **Uma ou mais travas falharam - revisar com atenção antes de mergear.**\n\n")
        + "Revisar antes de mergear - este PR nunca é auto-aprovado, sempre aberto como DRAFT "
          "(modo ausência, CLAUDE.md 6.3).\n\n"
        "**Relatório**\n"
        f"- Mudou: {preenchidos}\n"
        "- Fonte: SEC EDGAR (Form 6-K/8-K) - link e página por campo acima/no diff\n"
        f"- Não mudou: nenhum outro ticker/arquivo além de `utils/dados_usd.json`/`utils/banco_usd.json`"
        f" ({ticker})\n"
        "- Testes: ver o status check \"Revisão (gate de merge - modo ausência)\" deste PR\n"
        "- Conflito: ver o indicador de mergeable deste PR no GitHub\n\n"
        "🤖 Generated with [Claude Code](https://claude.com/claude-code)"
    )
    _git(["add", *ARQUIVOS_BANCO_USD], executar=executar)
    _git(["commit", "-m", f"Banco automático (US$): preenche dados oficiais de {ticker}"], executar=executar)
    _git(["push", "-f", "-u", "origin", branch], executar=executar, env=env)
    criado = (executar or subprocess.run)(
        ["gh", "api", f"repos/{repo}/pulls", "-f", f"title=Banco automático (US$): {ticker}",
         "-f", f"head={branch}", "-f", "base=main", "-f", f"body={corpo}", "-F", "draft=true"],
        cwd=_RAIZ, check=True, capture_output=True, text=True, env=env)
    try:
        return json.loads(criado.stdout).get("html_url")
    except (json.JSONDecodeError, AttributeError):
        return None


def banco_fn_usd_real(ticker: str, hoje: dt.date, *, info: dict | None = None, token: str | None = None) -> dict | None:
    """Implementação real pra `utils.fetch_banco.banco_fn_real` delegar quando o ticker é banco em
    moeda estrangeira. Mesmo formato de devolução de `utils.fetch_banco.banco_fn_real`:
    {"pr_url": ..., "resumo": ...} | {"motivo": "..."} | None."""
    if info is None:
        import yfinance as yf

        try:
            info = yf.Ticker(f"{ticker}.SA").info
        except Exception as e:  # noqa: BLE001
            return {"motivo": f"não consegui confirmar o setor/moeda no Yahoo ({e.__class__.__name__})"}
    if ja_tem_banco_usd(ticker):
        log.info("banco automático US$: %s já tem dados, não reprocesso", ticker)
        return None
    nome_empresa = info.get("longName") or info.get("shortName") or ticker
    resultado = montar_banco_automatico_usd(ticker, hoje, nome_empresa=nome_empresa)
    if not resultado:
        return {"motivo": "não achei nenhum campo confirmado nos documentos oficiais da SEC (6-K/8-K)"}
    branch = criar_branch_banco_usd(ticker, hoje)
    try:
        if not gravar_banco_automatico_usd(ticker, resultado, hoje):
            return {"motivo": "achei dados, mas nenhum passou nas travas de convenção/revisão cruzada"}
        veredito = rodar_4_travas()
        pr_url = abrir_pr_banco_usd(ticker, branch, resultado["resumo"], hoje, veredito, token=token)
        if not pr_url:
            return {"motivo": "dados gravados, mas não consegui abrir o PR (ver log)"}
        return {"pr_url": pr_url, "resumo": resultado["resumo"], "travas": veredito}
    finally:
        voltar_para_main_usd()
