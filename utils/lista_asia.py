"""Lista "Ásia" (29/12/2026, pedido do usuário): bolsas que fecham antes de Nova York abrir e ações ligadas às dos EUA da lista FINTAI (chips,
memória e tecnologia). Escolhida à mão, para acompanhar: não é uma lista FINTAI, porque sem balanço oficial no app o Estudo delas fica sem dado.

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
           ("^TWII", "Taiwan", "Taiex (Taiwan)"), ("^HSI", "Hong Kong", "Hang Seng (Hong Kong)"))
TITULOS = {s: titulo for s, _, titulo in INDICES}
COLUNAS = ("Ticker", "País", "Preço", "No dia", "Zona", "Ret. 1a %", "Ret. 3a %", "Ret. 5a %")
NOTA = "Preços na moeda de cada bolsa, que abre à noite no horário de Brasília. Lista fixa, só para acompanhar: sem balanço oficial, o Estudo fica sem dado. Não é recomendação."


def so_asia(tickers) -> bool:
    tickers = list(tickers)
    return bool(tickers) and all(t in ACOES for t in tickers)


def nome(ticker: str) -> str:
    return ACOES[ticker][0] if ticker in ACOES else ticker.removesuffix(".SA")


def preco(ticker: str, v: float) -> str:
    """"₩ 1.157.000", "HK$ 348,20": sem centavos a partir de 1.000."""
    return f"{ACOES[ticker][2]} " + f"{v:,.{0 if v >= 1000 else 2}f}".translate(str.maketrans(",.", ".,"))
