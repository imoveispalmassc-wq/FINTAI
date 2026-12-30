"""Lista "Ásia" (29/12/2026, pedido do usuário): bolsas que fecham antes de Nova York abrir e ações ligadas às dos EUA da lista FINTAI (chips,
memória e tecnologia). Escolhida à mão, para acompanhar: leva a marca no botão (pedido do usuário), mas
não passou pelo filtro das outras duas, porque sem balanço oficial no app o Estudo delas fica sem dado; a nota embaixo da tabela diz isso.

Na tabela não entram P/L nem dividendo: só existiriam pelo Yahoo, que não os tem para todas, e parte das empresas publica o balanço em outra moeda."""
from __future__ import annotations

# ticker: (nome na tabela, país, símbolo da moeda), na ordem da lista
ACOES = {
    "2330.TW": ("TSMC", "Taiwan", "NT$"),
    "005930.KS": ("Samsung", "Coreia", "₩"),
    "000660.KS": ("SK Hynix", "Coreia", "₩"),
    "285A.T": ("Kioxia", "Japão", "¥"),
    "2454.TW": ("MediaTek", "Taiwan", "NT$"),
    "8035.T": ("Tokyo Elec.", "Japão", "¥"),
    "6857.T": ("Advantest", "Japão", "¥"),
    "2317.TW": ("Foxconn", "Taiwan", "NT$"),
    "9984.T": ("SoftBank", "Japão", "¥"),
    "0700.HK": ("Tencent", "Hong Kong", "HK$"),
    "9988.HK": ("Alibaba", "Hong Kong", "HK$"),
}
# símbolo, nome na faixa, nome na tela do gráfico
INDICES = (("^N225", "Japão", "Nikkei 225 (Japão)"), ("^KS11", "Coreia", "Kospi (Coreia do Sul)"),
           ("^TWII", "Taiwan", "Taiex (Taiwan)"), ("000001.SS", "China", "SSE Composite, Xangai (China)"), ("^HSI", "Hong Kong", "Hang Seng (Hong Kong)"))
# final do código -> índice da bolsa (29/12/2026): a comparação é sempre com o do próprio país, na mesma moeda
DA_BOLSA = {".T": ("^N225", "Nikkei"), ".KS": ("^KS11", "Kospi"), ".TW": ("^TWII", "Taiex"), ".HK": ("^HSI", "Hang Seng")}
TITULOS = {s: titulo for s, _, titulo in INDICES}
COLUNAS = ("Ticker", "País", "Preço", "No dia", "Bolsa", "Zona", "Ret. 1a %", "Ret. 3a %", "Ret. 5a %")
NOTA = "Preços na moeda de cada bolsa, que abre à noite no horário de Brasília. Lista fixa, só para acompanhar: sem balanço oficial, o Estudo não avalia. Não é recomendação."


def indice(ticker: str) -> tuple[str, str] | None:
    """(símbolo, nome) do índice da bolsa asiática do ticker; None nas outras."""
    return next((i for final, i in DA_BOLSA.items() if ticker.endswith(final)), None)


def so_asia(tickers) -> bool:
    tickers = list(tickers)
    return bool(tickers) and all(t in ACOES for t in tickers)


def nome(ticker: str) -> str:
    return ACOES[ticker][0] if ticker in ACOES else ticker.removesuffix(".SA")


def css_das_abas(tickers) -> str:
    """O nome no lugar do código nas abas das ações. Só no desenho: o texto da aba continua o código, que é por onde o app acha a ação."""
    regras = [f".st-key-acoes_bloco [role=tablist] [role=tab]:nth-of-type({n}) p {{ font-size:0 !important; }} "
              f".st-key-acoes_bloco [role=tablist] [role=tab]:nth-of-type({n}) p::after {{ content:'{nome(t)}'; font-size:14px; }}"
              for n, t in enumerate(tickers, 1) if t in ACOES]
    return f"<style>{' '.join(regras)}</style>"


def procurar(termo: str) -> list[dict]:
    """Ações desta lista pelo nome digitado (sem acento, minúsculas), no formato da busca."""
    if len(termo) < 3:
        return []
    nomes = {t: n.lower().rstrip(".") for t, (n, _, _) in ACOES.items()}
    return [{"ticker": t, "nome": ACOES[t][0], "bolsa": ACOES[t][1]} for t, n in nomes.items() if n.startswith(termo) or termo.startswith(n)]


def preco(ticker: str, v: float) -> str:
    """"₩ 1.157.000", "HK$ 348,20": sem centavos a partir de 1.000."""
    return f"{ACOES[ticker][2]} " + f"{v:,.{0 if v >= 1000 else 2}f}".translate(str.maketrans(",.", ".,"))
