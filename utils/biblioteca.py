"""Biblioteca própria de dados fundamentalistas pesquisados - Issue #48, item 8.

Cache do próprio projeto para qualquer dado fundamentalista (LPA, lucro, dividendo, ROE etc.) -
`utils/biblioteca.json`, no mesmo padrão dos outros caches (ticker -> campo -> registro, igual a
`utils/contabil_br.json` / `utils/contabil_sec.json`).

FLUXO (biblioteca primeiro, rede depois):
1. `buscar_na_biblioteca(ticker, campo, hoje)` - se já tem o dado e não está desatualizado, usa
   (sem bater em Yahoo/SEC/CVM/Perplexity de novo).
2. Sem dado, ou desatualizado, OU se o Yahoo quebrar (erro de rede/parsing): busca fora. A ORDEM
   DE FONTE não muda - é a mesma já definida no projeto (SEC > RI > B3/CVM > Yahoo, ver
   CLAUDE.md, "TTM automático: PROMPT TRAVADO"); quando nenhuma delas responde, só então entra a
   Perplexity (`pesquisar_via_perplexity`), com o PROMPT PADRÃO exato da Issue #48 (não mudar o
   texto do prompt).
3. Achou um dado novo (de onde vier) -> `salvar_na_biblioteca(...)` grava na hora, com fonte e
   data/hora, antes de devolver pra quem chamou.
4. Quando o dado veio da Perplexity, `confirmar_com_claude` (API do Claude, mesma regra de
   confiança baixa do guidance automático em `ler_com_claude`) só CONFIRMA ou CORRIGE o número que
   a Perplexity já trouxe com fonte - nunca inventa um número por conta própria. Sem confirmação
   (API fora do ar, recusa, ou número não encontrado na resposta da Perplexity), o dado não é
   salvo como confiável.

"desatualizado" (Issue #48): mais de `DIAS_DESATUALIZADO` dias desde a última pesquisa - a mesma
régua de ~1 trimestre (120 dias) já usada em `IDADE_MAXIMA_DIAS` (utils/fetch_guidance.py, trava
"documento com mais de 120 dias" do AUTOMÁTICO COM PROTEÇÃO), para não inventar um valor novo de
staleness.

REGRA TRAVADA - CONTÁBIL É SEMPRE O PRINCIPAL (REGRA 1 do TTM, ver CLAUDE.md): o PROMPT PADRÃO
pede Contábil (GAAP) e Ajustado em colunas separadas. `salvar_na_biblioteca` grava os dois campos
separados (`valor` = contábil, sempre o principal; `valor_ajustado` = ajustado, opcional).
`buscar_na_biblioteca` devolve os dois, mas quem lê este módulo (app, robô) usa `valor` como
número principal e só mostra `valor_ajustado` com a etiqueta "[Ajustado]" - nunca como padrão,
nunca misturado no mesmo cálculo com o contábil.

DIVERGÊNCIA (Issue #48, item 9): quando `salvar_na_biblioteca` grava um valor contábil diferente
do que já estava salvo, ela mesma aciona `utils.divergencia.abrir_issue_divergencia` (ver aquele
módulo) - sem travar a gravação na biblioteca se a Issue não puder ser aberta (ex.: sem
GITHUB_TOKEN em execução local): o dado novo sempre é salvo, o aviso de divergência é só um
"melhor esforço" por cima.

MIGRAÇÃO PARA A AGENT API (27/11/2026): o endpoint antigo (`POST /chat/completions`, corpo
`{"model": "sonar-pro", "messages": [...]}`) foi descontinuado pela Perplexity em 27/09/2026 (Sonar
Chat Completions support ended) - testado em produção/Actions nesse dia, voltou 403
`chat_completions_not_available` pedindo a migração. Lido o guia oficial de migração
(https://docs.perplexity.ai/docs/agent-api/migrate-from-sonar/overview e .../how-to, nunca
adivinhado): endpoint novo `POST https://api.perplexity.ai/v1/agent` (o nome do método no SDK
oficial é `responses.create()`, mas o caminho REST de verdade, confirmado nos exemplos `curl` da
própria doc, é `/v1/agent` - não `/v1/responses`); corpo `{"effort": "fast", "input": "<prompt>"}`
em vez de `{"model": "sonar-pro", "messages": [...]}` - a doc mapeia explicitamente
`sonar-pro` → effort `"fast"` ("Starting points we suggest"); busca na web já vem ligada por padrão
nesse nível de esforço, sem precisar declarar `tools` explicitamente. Resposta: array `output`,
texto no(s) item(ns) com `"type": "message"` → `content[].text` (com `type: "output_text"`) -
concatenados, caso venha mais de um item de mensagem. `pesquisar_via_perplexity` devolve o texto
concatenado, do mesmo jeito que devolvia `choices[0].message.content` antes - nenhuma outra parte
do módulo (prompt, confirmação pela API do Claude, regra de link+página) precisou mudar, porque a
citação de fonte/página continua vindo de DENTRO do texto gerado (pedida no próprio
PROMPT_PADRAO), não de um campo estruturado da API.

LIMITAÇÃO CONHECIDA (ambiente de desenvolvimento desta issue): esta sandbox não tinha
`api.perplexity.ai` liberado até ser testado em produção/Actions (que tem rede irrestrita) - por
isso o 403 acima só apareceu rodando de verdade no GitHub Actions, não aqui. A validação de ponta a
ponta da Agent API nova (chave real, resposta real) também só é possível em produção/Actions. Por
isso os testes deste módulo usam um `chamar`/`sessao` injetável com respostas SIMULADAS, claramente
marcadas como mock no próprio teste - nenhuma chamada de rede de verdade é feita aqui, e nenhum
dado "simulado" é tratado como se fosse um dado real.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import logging
import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
ARQ_BIBLIOTECA = RAIZ / "utils" / "biblioteca.json"

# "desatualizado" = mais de 1 trimestre sem bater com o balanço mais recente: mesma régua de
# IDADE_MAXIMA_DIAS do guidance automático (utils/fetch_guidance.py), em vez de inventar um limite novo.
DIAS_DESATUALIZADO = 120

PERPLEXITY_URL = "https://api.perplexity.ai/v1/agent"
# CORRIGIDO (27/11/2026, testado de verdade com BBAS3): o guia oficial de migração mapeia
# "sonar-pro" -> effort "fast", mas "fast" é pra busca de fato único e não vasculhou o relatório de
# desempenho oficial do BBAS3 a fundo o bastante pra achar a linha/página do LPA dentro do PDF -
# achou que o documento existe, mas recusou completar por falta de página específica (correto, não
# inventou nada, só não teve profundidade de busca). O guia recomenda "low" pra "multi-hop browsing
# e agregação ampla em várias fontes", que é exatamente o caso de vasculhar um documento oficial -
# testado e funcionou (ver CLAUDE.md). Fixado em "low" pra todo PROMPT_PADRAO deste módulo, já que
# o uso dele é sempre esse tipo de busca em documento (nunca fato único rápido).
PERPLEXITY_EFFORT = "low"
PERPLEXITY_TIMEOUT = 60

MODELO_CLAUDE = "claude-opus-5-5"

log = logging.getLogger("biblioteca")


# ------------------------------------------------------------ arquivo (mesmo padrão dos outros caches)
def _ler(caminho: Path = ARQ_BIBLIOTECA) -> dict:
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _gravar(dados: dict, caminho: Path = ARQ_BIBLIOTECA) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ------------------------------------------------------------ staleness
def esta_desatualizado(registro: dict, hoje: dt.date | None = None, limite_dias: int = DIAS_DESATUALIZADO) -> bool:
    """True quando o registro não tem data/hora, está num formato inválido, ou passou de
    `limite_dias` desde a pesquisa (~1 trimestre, por padrão)."""
    hoje = hoje or dt.date.today()
    data_txt = (registro or {}).get("data_hora")
    if not data_txt:
        return True
    try:
        data = dt.datetime.strptime(data_txt[:10], "%d/%m/%Y").date()
    except ValueError:
        return True
    return (hoje - data).days > limite_dias


# ------------------------------------------------------------ leitura/gravação
def _indice_tri(tri) -> int | None:
    """"4T25" -> número que cresce 1 por trimestre (None fora do formato NTAA)."""
    m = re.fullmatch(r"([1-4])T(\d{2})", str(tri or ""))
    return int(m.group(2)) * 4 + int(m.group(1)) - 1 if m else None


def ponto_com_fonte(ponto) -> bool:
    """Trimestre da série com número e fonte + link + página próprios."""
    return isinstance(ponto, dict) and isinstance(ponto.get("valor"), (int, float)) and not isinstance(ponto["valor"], bool) \
        and ponto["valor"] == ponto["valor"] and all(str(ponto.get(c) or "").strip() for c in ("fonte", "link", "pagina"))


def janela_4_trimestres(serie: dict | None) -> list[str]:
    """Trimestres válidos entre os 4 SEGUIDOS que terminam no mais recente com fonte, do mais antigo ao mais novo. Se faltar algum
    no meio, vem menos de 4 (nunca completa com um mais antigo). Substitui a janela fixa 4T25-3T26 (26/12/2026, pedido do usuário)."""
    por_indice = {_indice_tri(t): t for t, p in (serie or {}).items() if _indice_tri(t) is not None and ponto_com_fonte(p)}
    ultimo = max(por_indice, default=0)
    return [por_indice[i] for i in range(ultimo - 3, ultimo + 1) if i in por_indice]


def trimestre_mais_novo(a, b) -> bool:
    """True se `a` é um trimestre depois de `b`; False quando algum dos dois não é trimestre."""
    ia, ib = _indice_tri(a), _indice_tri(b)
    return ia is not None and ib is not None and ia > ib


def buscar_na_biblioteca(ticker: str, campo: str, hoje: dt.date | None = None, *,
                         dados: dict | None = None, caminho: Path = ARQ_BIBLIOTECA) -> dict | None:
    """Devolve o registro salvo ({"valor", "fonte", "data_hora", ...}) se existir e não estiver
    desatualizado; None caso contrário (ticker novo, campo novo, ou dado velho demais) - quem
    chama então vai buscar fora (Yahoo/SEC/CVM/Perplexity, nesta ordem)."""
    dados = dados if dados is not None else _ler(caminho)
    registro = (dados.get(ticker.upper()) or {}).get(campo)
    if not registro:
        return None
    if esta_desatualizado(registro, hoje):
        log.info("biblioteca: %s.%s desatualizado (pesquisado em %s)", ticker, campo, registro.get("data_hora"))
        return None
    return registro


def salvar_na_biblioteca(ticker: str, campo: str, valor, fonte: str, data_hora: str | None = None, *,
                         valor_ajustado=None, trimestre: str | None = None, link: str | None = None,
                         pagina: str | None = None,
                         dados: dict | None = None, caminho: Path = ARQ_BIBLIOTECA, gravar=None,
                         avisar_divergencia: bool = True, abrir_issue=None) -> dict:
    """Grava `valor` (SEMPRE o contábil - REGRA TRAVADA) + fonte + data/hora na biblioteca, com
    `valor_ajustado` opcional (nunca o principal). Devolve {"anterior": registro antigo ou None,
    "divergente": bool, "issue": resultado de abrir_issue_divergencia ou None}.

    `avisar_divergencia=True` (padrão): se já havia um valor contábil salvo e o novo é diferente
    (fora de arredondamento), aciona utils.divergencia.abrir_issue_divergencia (Issue #48, item 9)
    - best-effort: se a Issue não puder ser aberta (sem GITHUB_TOKEN, API fora do ar), o dado novo
    é salvo do mesmo jeito; só o aviso automático é que fica faltando."""
    dados = dados if dados is not None else _ler(caminho)
    gravar = gravar or (lambda d: _gravar(d, caminho))
    ticker = ticker.upper()
    data_hora = data_hora or f"{dt.datetime.now():%d/%m/%Y %H:%M}"

    registro = {"valor": valor, "fonte": fonte, "data_hora": data_hora}
    if valor_ajustado is not None:
        registro["valor_ajustado"] = valor_ajustado
    if trimestre:
        registro["trimestre"] = trimestre
    if link:
        registro["link"] = link
    if pagina:
        registro["pagina"] = pagina

    anterior = (dados.get(ticker) or {}).get(campo)
    dados.setdefault(ticker, {})[campo] = registro
    gravar(dados)

    resultado = {"anterior": anterior, "divergente": False, "issue": None}
    if avisar_divergencia and anterior is not None:
        import utils.divergencia as divergencia
        if divergencia.detectar(anterior.get("valor"), valor):
            resultado["divergente"] = True
            abrir_issue = abrir_issue or divergencia.abrir_issue_divergencia
            try:
                resultado["issue"] = abrir_issue(
                    ticker=ticker, campo=campo, salvo=anterior.get("valor"), novo=valor,
                    fonte=fonte, link=link, data_hora=data_hora, base="contábil")
            except Exception as e:  # noqa: BLE001 - aviso é best-effort, nunca derruba a gravação
                log.warning("biblioteca: não consegui abrir a issue de divergência de %s.%s (%s: %s)",
                           ticker, campo, e.__class__.__name__, e)
    return resultado


# ------------------------------------------------------------ Perplexity (PROMPT PADRÃO da Issue #48)
PROMPT_PADRAO = """Ação: {ticker} / Período: {periodo} / Comparar com trimestre anterior e mesmo tri ano anterior

Regras: Só fonte oficial RI / SEC / Earnings. Fonte + página em cada linha. Não estimar.
Se não divulgou, "Não divulgado". Trazer Contábil e Ajustado em colunas separadas.

1. NÚCLEO - SEMPRE: LPA/EPS contábil e ajustado, Lucro líquido contábil e ajustado, Receita
   total, Margem líquida, ROE, Dívida líquida / Alavancagem, Guidance atual vs anterior,
   Realizado acumulado vs guidance
2. SE FOR BANCO: Margem financeira / Net Interest Income, Carteira de crédito total e por
   segmento, Inadimplência 90 dias, PDD / Provisão e Custo do crédito, Índice de cobertura,
   Basileia / Capital, Dividendo + JCP / Payout
3. SE NÃO FOR BANCO: Receita por segmento, Margem operacional / EBITDA, Free Cash Flow,
   Recompra de ações (Buyback)

Formato: Tabela: Indicador | Tri Atual Contábil | Tri Atual Ajustado | Tri Anterior |
Mesmo Tri Ano Ant | Var Tri % | Var Anual % | Acumulado Ano Atual | Acumulado Ano Ant |
Fonte / Página"""


def montar_prompt_perplexity(ticker: str, periodo: str) -> str:
    """O PROMPT PADRÃO da Issue #48, usado literalmente (só {ticker}/{periodo} substituídos)."""
    return PROMPT_PADRAO.format(ticker=ticker, periodo=periodo)


def pesquisar_via_perplexity(ticker: str, periodo: str, *, chamar=None) -> dict | None:
    """Pesquisa um dado fundamentalista pela Perplexity, com o PROMPT PADRÃO acima. Devolve
    {"prompt": ..., "resposta": texto da tabela devolvida, "fontes": [...]} ou None (sem
    PERPLEXITY_API_KEY, ou a API falhou/não respondeu no formato esperado). Nunca inventa número:
    a resposta ainda precisa passar por `confirmar_com_claude` antes de ser salva na biblioteca.

    "fontes" (27/11/2026, achado testando BBAS3 de verdade): a Agent API cita fonte no TEXTO só
    como marcador - "[web:8]", não o link de verdade - a URL real fica num item separado da
    resposta, `output` com `type: "search_results"`, `results: [{"id", "url", "title", ...}]`. Sem
    capturar essa lista e repassar pro Claude, ele não tem como resolver "[web:8]" numa URL de
    verdade pra preencher `link` (ficava sempre achou:false, mesmo achando o número certo no
    texto, porque não tinha como citar o link - ver CLAUDE.md)."""
    prompt = montar_prompt_perplexity(ticker, periodo)
    fontes_capturadas: list[dict] = []
    if chamar is None:
        chave = os.environ.get("PERPLEXITY_API_KEY")
        if not chave:
            log.info("biblioteca: sem PERPLEXITY_API_KEY (Secret do GitHub): Perplexity desligada")
            return None
        import requests

        def chamar(prompt_texto: str) -> str | None:
            try:
                r = requests.post(
                    PERPLEXITY_URL, timeout=PERPLEXITY_TIMEOUT,
                    headers={"Authorization": f"Bearer {chave}", "Content-Type": "application/json"},
                    json={"effort": PERPLEXITY_EFFORT, "input": prompt_texto})
                r.raise_for_status()
            except requests.exceptions.HTTPError as e:
                # loga o corpo da resposta de erro (nunca a chave, que só vai no header) - pra
                # diagnosticar DE VERDADE um 401/403 (chave inválida/revogada/sem plano) em vez de
                # só saber que "falhou", já que requests não inclui o corpo na mensagem da exceção.
                corpo = ""
                try:
                    corpo = r.text[:500]
                except Exception:  # noqa: BLE001
                    pass
                log.warning("biblioteca: Perplexity falhou (%s: %s) - corpo da resposta: %s",
                           e.__class__.__name__, e, corpo)
                return None
            except Exception as e:  # noqa: BLE001
                log.warning("biblioteca: Perplexity falhou (%s: %s)", e.__class__.__name__, e)
                return None
            try:
                dados_resposta = r.json()
                output = dados_resposta.get("output", [])
                # Agent API: o texto vem no(s) item(ns) de "output" com type "message", em
                # content[].text (type "output_text") - não existe mais choices[0].message.content
                # (isso era só do Sonar Chat Completions, descontinuado - ver docstring do módulo).
                # Concatena se vier mais de um item de mensagem/parte de texto, igual ao
                # "response.output_text" conveniente do SDK oficial (não usamos o SDK, só `requests`).
                partes = [
                    parte.get("text", "")
                    for item in output
                    if item.get("type") == "message"
                    for parte in item.get("content", [])
                    if parte.get("type") == "output_text"
                ]
                texto = "".join(partes)
                if not texto:
                    log.warning("biblioteca: resposta da Perplexity sem texto de mensagem (output vazio ou sem 'message')")
                    return None
                # captura as fontes de verdade (id -> url/título) pra resolver "[web:N]" do texto
                # depois, na confirmação pela API do Claude - ver docstring da função.
                fontes_capturadas.extend(
                    {"id": res.get("id"), "url": res.get("url"), "title": res.get("title")}
                    for item in output if item.get("type") == "search_results"
                    for res in item.get("results", []))
                # loga a resposta de verdade (truncada) - sem isso, um "não confirmado" da API do
                # Claude não dá pra diagnosticar: não dá pra saber se a Perplexity não achou o dado,
                # achou sem fonte oficial, ou achou certinho e foi a confirmação que travou à toa.
                log.info("biblioteca: Perplexity respondeu (%d caracteres, %d fontes): %s",
                        len(texto), len(fontes_capturadas), texto[:800] + ("..." if len(texto) > 800 else ""))
                return texto
            except (KeyError, IndexError, TypeError, ValueError, AttributeError):
                log.warning("biblioteca: resposta da Perplexity fora do formato esperado")
                return None
    resposta = chamar(prompt)
    if not resposta:
        return None
    return {"prompt": prompt, "resposta": resposta, "ticker": ticker, "periodo": periodo,
           "fontes": fontes_capturadas}


ESQUEMA_CONFIRMACAO_CLAUDE = {
    "type": "object",
    "properties": {
        "achou": {"type": "boolean"},
        "valor_contabil": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "valor_ajustado": {"anyOf": [{"type": "number"}, {"type": "null"}]},
        "fonte": {"type": "string"},
        "link": {"type": "string"},
        "pagina": {"type": "string"},
        "trecho": {"type": "string"},
    },
    "required": ["achou", "valor_contabil", "valor_ajustado", "fonte", "link", "pagina", "trecho"],
    "additionalProperties": False,
}

INSTRUCAO_CONFIRMACAO_CLAUDE = """Você recebe a resposta de uma pesquisa (Perplexity) sobre {ticker}, e o indicador "{campo}".
Sua única tarefa é CONFIRMAR ou CORRIGIR o número de {campo} que já está nessa resposta - nunca
invente ou calcule um número que não esteja escrito no texto.

REGRA TRAVADA (27/11/2026): só confirma um número de FONTE OFICIAL - RI da própria empresa, SEC
EDGAR, CVM ou B3. Sem fonte oficial (ex.: notícia de jornal, agregador de dados, opinião de
analista sem documento oficial por trás), ou sem link + página dessa fonte: achou = false, mesmo
que o texto tenha um número - nunca confirma um número sem conseguir apontar o link e a página de
onde ele saiu.

Regras:
- achou = true só se o texto tiver um número de {campo} com fonte OFICIAL citada (RI/SEC/CVM/B3),
  E com link da fonte, E com a página/seção onde o número aparece.
- valor_contabil: o número CONTÁBIL/GAAP (nunca o ajustado) de {campo}. valor_ajustado: o número
  ajustado/non-GAAP, se o texto trouxer os dois separados; null se só trouxer um - NUNCA misture
  os dois no mesmo campo.
- fonte: a fonte citada no texto (ex.: "RI, release 3T26").
- link: a URL da fonte oficial. O texto costuma citar a fonte só como marcador, tipo "[web:8]" ou
  "[8]" - esse número é o "id" na lista de FONTES abaixo (id -> título/URL de verdade). Ache, na
  lista de FONTES, o id citado perto do número de {campo} que você está confirmando, e use a URL
  DESSA fonte como `link` - NUNCA invente uma URL que não esteja na lista de FONTES, e nunca
  escreva o marcador "[web:8]" no lugar da URL. Sem conseguir resolver o marcador numa URL da
  lista (ou sem marcador nenhum no texto): achou = false.
- pagina: a página/seção citada no texto (ex.: "página 4", "Sumário do Resultado, p. 3",
  "Exhibit 99.1") - isso vem do PRÓPRIO TEXTO, não da lista de FONTES. Sem página na resposta:
  achou = false.
- trecho: copie EXATAMENTE a linha da tabela ou frase de onde tirou o número.
- Sem um número de {campo} com fonte oficial + link (resolvido pela lista de FONTES) + página no
  texto: achou = false e todos os campos null/"" (nunca "Não divulgado" como se fosse um valor -
  isso é texto de exibição de quem chama, não um dado desta função).

FONTES (id -> título/URL de verdade, pra resolver os marcadores "[web:N]"/"[N]" do texto):
{fontes}

Resposta da pesquisa:
{resposta}"""


def confirmar_com_claude(resposta_perplexity: dict, ticker: str, campo: str, chamar=None) -> dict | None:
    """2ª camada (mesma regra de confiança baixa do guidance automático): a API do Claude só
    confirma/corrige o {campo} que a Perplexity já trouxe com fonte, dentro do próprio texto
    devolvido - nunca calcula ou estima um valor por conta própria. Devolve
    {"valor", "valor_ajustado", "fonte", "link", "pagina", "trecho"} ou None (sem confiança, sem
    chave, API falhou, ou número sem fonte OFICIAL + link + página na resposta - REGRA TRAVADA
    27/11/2026: Perplexity só alimenta número com fonte oficial citada; sem isso, nunca salva)."""
    texto = (resposta_perplexity or {}).get("resposta", "")
    fontes = (resposta_perplexity or {}).get("fontes") or []
    fontes_texto = "\n".join(f"[{f.get('id')}] {f.get('title') or ''}: {f.get('url') or ''}" for f in fontes) \
        if fontes else "(nenhuma fonte com URL capturada nesta pesquisa)"
    if chamar is None:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            log.info("biblioteca: sem ANTHROPIC_API_KEY: confirmação pela API do Claude desligada")
            return None
        import anthropic

        client = anthropic.Anthropic()

        def chamar(instrucao: str) -> str | None:
            try:
                r = client.beta.messages.create(
                    model=MODELO_CLAUDE, max_tokens=4000,
                    betas=["server-side-fallback-2026-07-01"], fallbacks="default",
                    output_config={"format": {"type": "json_schema", "schema": ESQUEMA_CONFIRMACAO_CLAUDE}},
                    messages=[{"role": "user", "content": instrucao}])
            except Exception as e:  # noqa: BLE001
                log.error("biblioteca: API do Claude falhou na confirmação (%s: %s)", e.__class__.__name__, e)
                return None
            if r.stop_reason in ("refusal", "max_tokens"):
                log.error("biblioteca: API do Claude não concluiu a confirmação (%s)", r.stop_reason)
                return None
            return next((b.text for b in r.content if b.type == "text"), "")
    bruto = chamar(INSTRUCAO_CONFIRMACAO_CLAUDE.format(ticker=ticker, campo=campo, resposta=texto, fontes=fontes_texto))
    if not bruto:
        return None
    try:
        dados = json.loads(bruto)
    except json.JSONDecodeError:
        log.error("biblioteca: resposta da API do Claude fora do formato esperado")
        return None
    if not dados.get("achou") or dados.get("valor_contabil") is None:
        # loga o JSON inteiro que a API do Claude devolveu - sem isso não dá pra saber SE o motivo
        # foi "achou: false" (Perplexity não trouxe nada com fonte oficial) ou um valor nulo com
        # achou:true (inconsistência da própria API).
        log.info("biblioteca: API do Claude não confirmou um valor de %s para %s - resposta: %s",
                campo, ticker, dados)
        return None
    # REGRA TRAVADA: sem link ou sem página da fonte oficial, não é dado confiável - nunca salva
    link = (dados.get("link") or "").strip()
    pagina = (dados.get("pagina") or "").strip()
    if not link or not pagina:
        log.info("biblioteca: %s de %s sem link+página de fonte oficial - não confirmado (fonte: %r, trecho: %r)",
                campo, ticker, dados.get("fonte"), (dados.get("trecho") or "")[:200])
        return None
    # o trecho tem de existir mesmo na resposta da Perplexity - senão pode ter sido inventado
    trecho = (dados.get("trecho") or "").strip()
    if len(trecho) >= 10 and trecho not in texto:
        log.error("biblioteca: API do Claude devolveu um trecho que não está na resposta da Perplexity: descartado")
        return None
    return {"valor": dados["valor_contabil"], "valor_ajustado": dados.get("valor_ajustado"),
           "fonte": dados.get("fonte") or "Perplexity (confirmado pela API do Claude)",
           "link": link, "pagina": pagina, "trecho": trecho}


def obter(ticker: str, campo: str, periodo: str, hoje: dt.date | None = None, *,
         buscar_externo=None, chamar_perplexity=None, chamar_claude=None,
         dados: dict | None = None, caminho: Path = ARQ_BIBLIOTECA) -> dict | None:
    """Ponto de entrada único: biblioteca primeiro, rede depois (Issue #48, item 8).

    1. Já tem na biblioteca e não está desatualizado -> devolve o registro salvo.
    2. Senão, tenta `buscar_externo(ticker, campo)` se foi passado (ex.: SEC/CVM/RI, na mesma
       ordem de fonte já definida no projeto) - quando ele devolver um dado, salva e devolve.
    3. Sem `buscar_externo`, ou ele não achou nada (incluindo "o Yahoo quebrou"): tenta a
       Perplexity + confirmação da API do Claude; achando, salva e devolve.
    4. Nada disso achou -> None (nunca inventa número; quem chama mostra "Sem dado")."""
    hoje = hoje or dt.date.today()
    dados = dados if dados is not None else _ler(caminho)
    salvo = buscar_na_biblioteca(ticker, campo, hoje, dados=dados)
    if salvo:
        return salvo

    if buscar_externo is not None:
        try:
            achado = buscar_externo(ticker, campo)
        except Exception as e:  # noqa: BLE001 - "o Yahoo quebrou": cai para a Perplexity, não propaga o erro
            log.warning("biblioteca: busca externa de %s.%s falhou (%s: %s); tentando a Perplexity",
                       ticker, campo, e.__class__.__name__, e)
            achado = None
        if achado:
            salvar_na_biblioteca(ticker, campo, achado["valor"], achado["fonte"],
                                 valor_ajustado=achado.get("valor_ajustado"), link=achado.get("link"),
                                 dados=dados, caminho=caminho)
            return buscar_na_biblioteca(ticker, campo, hoje, dados=dados)

    resposta = pesquisar_via_perplexity(ticker, periodo, chamar=chamar_perplexity)
    if not resposta:
        return None
    confirmado = confirmar_com_claude(resposta, ticker, campo, chamar=chamar_claude)
    if not confirmado:
        return None
    salvar_na_biblioteca(ticker, campo, confirmado["valor"],
                         f"Perplexity, confirmado pela API do Claude ({confirmado['fonte']})",
                         valor_ajustado=confirmado.get("valor_ajustado"), link=confirmado.get("link"),
                         pagina=confirmado.get("pagina"), dados=dados, caminho=caminho)
    return buscar_na_biblioteca(ticker, campo, hoje, dados=dados)


# ------------------------------------------------------------ workflow (.github/workflows/biblioteca-perplexity.yml)
def _periodo_atual(hoje: dt.date) -> str:
    """"3T26", no mesmo formato do resto do projeto (trimestre civil). BUG CORRIGIDO (27/11/2026,
    achado pedindo BBAS3 de verdade pra Perplexity): antes pedia o trimestre CALENDÁRIO em que
    `hoje` cai (ex.: 27/11/2026 -> "4T26") - mas o 4T26 de uma empresa quase nunca está divulgado
    nessa data (BBAS3: previsto só pra 10/02/2027), então a Perplexity corretamente respondia "Não
    divulgado" e a API do Claude corretamente recusava confirmar (não é falha da trava de fonte
    oficial - a confirmação nem chegava lá, travava antes mesmo, em "achou: false"). Corrigido pra
    pedir sempre o trimestre ANTERIOR ao calendário de hoje (27/11/2026 -> "3T26") - nunca inventa
    uma data de divulgação por empresa (não existe calendário de divulgação genérico no projeto):
    um trimestre só termina quando o calendário vira a página, e mesmo aí a divulgação leva
    semanas - então o trimestre anterior ao atual é o único que tem alguma chance real de já ter
    sido divulgado, sem precisar adivinhar a data de cada empresa. Ainda pode vir "Não divulgado"
    (empresa atrasada) - a Perplexity/API do Claude continuam livres pra dizer isso, nunca inventam."""
    tri_atual = (hoje.month - 1) // 3 + 1
    ano = hoje.year
    tri = tri_atual - 1
    if tri == 0:   # janeiro-março: o trimestre anterior é o 4º do ano passado
        tri, ano = 4, ano - 1
    return f"{tri}T{ano % 100:02d}"


TETO_PAGO_BIBLIOTECA = 20   # chamadas pagas por execução p/ tickers NOVOS (Perplexity + Claude = 2 por ticker)
PRAZO_BIBLIOTECA_MIN = 12   # job de 20 min (inclui pytest e o PR)


def atualizar_tickers(tickers: list[str], campo: str = "lpa_atual", hoje: dt.date | None = None, *,
                      caminho: Path = ARQ_BIBLIOTECA, buscar_externo=None,
                      chamar_perplexity=None, chamar_claude=None,
                      novos: set[str] | None = None, teto=None, prazo=None) -> list[dict]:
    """Roda pelo workflow novo (biblioteca-perplexity.yml): para cada ticker, biblioteca primeiro,
    rede depois (`obter`) - sem inventar nada quando nenhuma fonte (biblioteca/externa/Perplexity)
    tem o dado. `buscar_externo`, quando passado, entra ANTES da Perplexity (ex.: as mesmas
    funções de SEC/CVM que o resto do projeto já usa) - None aqui pula direto pra Perplexity, que
    é o alvo específico da Issue #48, item 8."""
    # lotes (utils/lotes.py, 16/12/2026): `novos`/`teto`/`prazo` só valem para ticker NOVO da lista
    # ampliada - atual nunca é pulado. Sem eles (chamada direta, testes, --ticker), tudo como antes.
    hoje = hoje or dt.date.today()
    periodo = _periodo_atual(hoje)
    novos = novos or set()
    resultados = []
    for ticker in tickers:
        novo = ticker.upper() in novos
        if novo and prazo is not None and prazo.esgotado():
            log.info("biblioteca: prazo esgotado - tickers novos restantes ficam para o próximo lote")
            break
        if teto is not None and not buscar_na_biblioteca(ticker, campo, hoje, dados=_ler(caminho)):
            if not teto.pode(novo, 2):
                log.info("biblioteca: %s fica para o próximo lote (teto de %d chamadas pagas atingido)",
                         ticker, teto.maximo)
                resultados.append({"ticker": ticker, "campo": campo, "achado": False, "valor": None,
                                   "adiado": True})
                continue
            teto.usar(2)
        try:
            achado = obter(ticker, campo, periodo, hoje, caminho=caminho, buscar_externo=buscar_externo,
                           chamar_perplexity=chamar_perplexity, chamar_claude=chamar_claude)
        except Exception as e:  # noqa: BLE001 - 1 ticker com erro não derruba os outros
            log.warning("biblioteca: %s.%s falhou (%s: %s)", ticker, campo, e.__class__.__name__, e)
            achado = None
        resultados.append({"ticker": ticker, "campo": campo, "achado": bool(achado),
                          "valor": (achado or {}).get("valor")})
        log.info("biblioteca: %s.%s -> %s", ticker, campo, (achado or {}).get("valor", "sem dado"))
    return resultados


# ------------------------------------------------------------ lista mestra (gatilho por Issue, item 3)
ARQ_TICKERS_BIBLIOTECA = RAIZ / "utils" / "biblioteca_tickers.json"


def _ler_tickers(caminho: Path) -> dict:
    """Lê um arquivo de lista de tickers nos 2 formatos que o projeto usa: lista simples (ex.
    `utils/guidance_tickers.json`, sem país) ou dicionário ticker -> país (`biblioteca_tickers.json`,
    este módulo). Devolve sempre dict (lista simples vira {ticker: None}), pra um único código ler
    os dois formatos sem duplicar lógica."""
    if not caminho.exists():
        return {}
    bruto = json.loads(caminho.read_text(encoding="utf-8"))
    if isinstance(bruto, dict):
        return bruto
    return {t: None for t in bruto}


def adicionar_ticker_a_lista(ticker: str, *, caminho: Path = ARQ_TICKERS_BIBLIOTECA) -> tuple[str, bool]:
    """Garante que `ticker` está na lista mestra (`utils/biblioteca_tickers.json`), inferindo o país
    (BR/US) automaticamente - NUNCA pedido na Issue, pra não depender de quem abre a Issue escrever
    certo. Usa `utils.dados_fixos.eh_br` (mesmo detector já usado no resto do projeto, por formato
    de ticker: sufixo ".SA" ou padrão B3 tipo "PETR4"), em vez de inventar uma 2ª lógica. Devolve
    (pais, foi_novo) - foi_novo=False quando o ticker já estava cadastrado (idempotente: a mesma
    Issue/ticker reprocessado não duplica nem some do arquivo)."""
    from utils.dados_fixos import eh_br  # import tardio: evita import circular em tempo de carga do módulo

    alvo = ticker.strip().upper()
    dados = _ler_tickers(caminho) if caminho.exists() else {}
    if alvo in dados and dados[alvo]:
        return dados[alvo], False
    pais = "BR" if eh_br(alvo) else "US"
    dados[alvo] = pais
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pais, True


def processar_ticker_novo(ticker: str, campo: str = "lpa_atual", hoje: dt.date | None = None, *,
                          caminho_tickers: Path = ARQ_TICKERS_BIBLIOTECA, caminho_biblioteca: Path = ARQ_BIBLIOTECA,
                          buscar_externo=None, chamar_perplexity=None, chamar_claude=None) -> dict:
    """Gatilho por Issue (item 3): 1 ticker novo entra na lista mestra (idempotente) e já é
    processado na hora pelo MESMO `atualizar_tickers`/`obter` que o workflow agendado usa - nenhuma
    trava, nenhuma fonte, nenhuma lógica de confirmação é duplicada aqui, só a entrada na lista
    muda. Roda pra qualquer ticker já cadastrado também (idempotente), sem duplicar na lista."""
    pais, novo_na_lista = adicionar_ticker_a_lista(ticker, caminho=caminho_tickers)
    resultado = atualizar_tickers([ticker.strip().upper()], campo, hoje, caminho=caminho_biblioteca,
                                  buscar_externo=buscar_externo, chamar_perplexity=chamar_perplexity,
                                  chamar_claude=chamar_claude)[0]
    return {"ticker": ticker.strip().upper(), "pais": pais, "novo_na_lista": novo_na_lista, "resultado": resultado}


def main(argv: list[str] | None = None) -> int:
    import argparse

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    p = argparse.ArgumentParser(description="Biblioteca própria de dados fundamentalistas (Issue #48, item 8)")
    sub = p.add_subparsers(dest="cmd", required=True)
    pa = sub.add_parser("atualizar", help="biblioteca -> Perplexity -> confirmação da API do Claude, por ticker")
    pa.add_argument("--tickers", required=True,
                    help="arquivo JSON com a lista de tickers - lista simples (ex.: utils/guidance_tickers.json) "
                         "ou dicionário ticker -> país (ex.: utils/biblioteca_tickers.json)")
    pa.add_argument("--campo", default="lpa_atual")
    pa.add_argument("--ticker", default=None,
                    help="processa só este ticker (tem de estar no arquivo de --tickers) - pra testar um "
                         "ticker isolado (ex.: Run workflow manual) ou pro gatilho por Issue/fila de um só ticker, "
                         "sem gastar chamada de API nos outros")
    pn = sub.add_parser("ticker-novo",
                        help="item 3: adiciona 1 ticker à lista mestra (utils/biblioteca_tickers.json) se "
                             "ainda não estiver lá, e já processa esse ticker na hora - gatilho por Issue")
    pn.add_argument("--ticker", required=True)
    pn.add_argument("--campo", default="lpa_atual")
    args = p.parse_args(argv)
    if args.cmd == "atualizar":
        tickers = list(_ler_tickers(Path(args.tickers)).keys())
        if args.ticker:
            alvo = args.ticker.upper()
            tickers = [t for t in tickers if t.upper() == alvo]
            if not tickers:
                log.error("biblioteca: %s não está em %s", alvo, args.tickers)
                return 1
        if args.ticker:
            resultados = atualizar_tickers(tickers, args.campo)
        else:
            # atuais primeiro, como sempre; novos: checagem barata (índice SEC/CVM) de todos e só quem
            # divulgou resultado/guidance na janela pode gastar Perplexity/Claude (utils/checagem.py)
            from utils.lotes import Prazo, TetoPago, ordem_pagos
            hoje = dt.date.today()
            tickers, novos_hoje = ordem_pagos(tickers, hoje)
            resultados = atualizar_tickers(tickers, args.campo, hoje, novos=novos_hoje,
                                           teto=TetoPago.do_ambiente(TETO_PAGO_BIBLIOTECA),
                                           prazo=Prazo.do_ambiente(PRAZO_BIBLIOTECA_MIN))
        achados = sum(r["achado"] for r in resultados)
        log.info("biblioteca: %d ticker(s) processado(s), %d com dado novo/confirmado", len(resultados), achados)
        return 0
    if args.cmd == "ticker-novo":
        # nomes do módulo (não os defaults já ligados na assinatura de processar_ticker_novo em
        # tempo de import) - pra um monkeypatch.setattr(bib, "ARQ_TICKERS_BIBLIOTECA", ...) em
        # teste valer também aqui, igual já valia pra ARQ_BIBLIOTECA no comando "atualizar".
        info = processar_ticker_novo(args.ticker, args.campo,
                                     caminho_tickers=ARQ_TICKERS_BIBLIOTECA, caminho_biblioteca=ARQ_BIBLIOTECA)
        log.info("biblioteca: %s (%s) %s na lista mestra -> %s", info["ticker"], info["pais"],
                 "entrou agora" if info["novo_na_lista"] else "já estava cadastrado",
                 info["resultado"].get("valor", "sem dado"))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
