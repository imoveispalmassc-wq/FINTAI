#!/usr/bin/env python3
"""Robô (manual, CLI) que busca os 8 campos brutos do Alerta de Risco (ver
`utils/risco_naofinanceiro.py`/`utils/balanco_cvm.py`) direto na CVM estruturada (ITR/DFP),
mesmo endpoint que `utils/ttm_auto.py` já usa pro TTM de lucro.

ESTADO (07/12/2026): robô EM PAUSA, travado exatamente em PETR4, WEGE3, AURA33 - lista fechada,
pedida pelo próprio usuário depois dos 3 primeiros ciclos. `montar_trimestres`/`main()` recusam
(ValueError / exit 1) qualquer ticker fora de `TICKERS_APROVADOS`, mostrando a lista aprovada -
nunca ampliar sozinho; próximo ticker só quando o usuário pedir, 1 por vez. Nunca escreve em
`utils/balanco_cvm.json` sozinho - só
imprime o relatório (JSON) pra revisão humana; quem decide gravar é uma pessoa, à mão, depois de
conferir (mesmo espírito do fluxo "entrada única", `utils/pendente.py` - aqui simplificado porque é
1 ticker por vez, sob comando direto do usuário).

Achado AURA33 (07/12/2026): depreciação pode faltar mesmo no método INDIRETO, não só no direto -
algumas empresas (caso real: AURA) nunca quebram "Itens que não afetam caixa" numa sub-conta de
Depreciação/Amortização, em NENHUM trimestre, nos 2 métodos. `_fatos_por_texto` corretamente não
encontra nada (não é bug de busca) - o campo fica None pra sempre nessa empresa, e por consequência
`divida_ebitda` nunca tem EBITDA TTM calculável (nenhum dos 4 trimestres fecha). Isso NÃO vira
"3 indicadores normais + 1 cinza parcial" - a trava de 8 trimestres por indicador em
`utils.risco_naofinanceiro.montar_alerta_risco` já cobria esse caso (decisão do usuário: manter a
regra da PETR4, nunca resultado parcial) - o alerta inteiro fica cinza.

Arquitetura (aprovada antes de codar):
    1. BPA/BPP (Ativo/Passivo): FOTO na data de cada trimestre - ativo_circulante (1.01),
       caixa_equivalentes (1.01.01), passivo_circulante (2.01). divida_bruta é a soma de
       "Empréstimos e Financiamentos" dentro de 2.01.* e 2.02.* - encontrado por TEXTO (código
       varia por taxonomia), sempre pegando o nível MAIS RASO que bate (nunca soma pai+filho); se
       houver 2+ contas no MESMO nível raso com esse texto, TRAVA (ErroAmbiguidade) em vez de
       somar ou escolher sozinho (trava pedida pelo usuário, 07/12/2026).
    2. DRE/DFC (Receita, Lucro Bruto, Lucro Operacional, FCO, Depreciação/Amortização): a CVM às
       vezes já publica o trimestre ISOLADO direto (DRE da Petrobras faz isso) e às vezes só o
       ACUMULADO desde 1º de janeiro (DFC da Petrobras faz isso) - `_isolar` trata os 2 casos:
       usa o isolado direto quando existe; senão deriva por SUBTRAÇÃO do acumulado anterior da
       MESMA cadeia (nunca estima, é aritmética pura sobre números já publicados). Depreciação só
       existe no método indireto (DFC_MI); se a empresa só publica DFC_MD, o campo fica ausente
       (None) - nunca estimado por diferença (trava pedida pelo usuário, 07/12/2026).
    3. Fonte/link: por trimestre, do arquivo de capa (sufixo vazio) do próprio ITR/DFP que
       originou aquele valor - mesmo padrão de `contabil_br.json`/TTM (sem "página", que só existe
       em PDF - CSV estruturado não tem).

Uso: python -m utils.fetch_balanco_cvm PETR4
"""

from __future__ import annotations

import csv
import io
import json
import sys
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import requests

from utils.ttm_auto import link_oficial_valido

RAIZ = Path(__file__).resolve().parent.parent
ARQ_BALANCO = RAIZ / "utils" / "balanco_cvm.json"
CABECALHO = {"User-Agent": "fintai-balanco/1.0 (+https://github.com/imoveispalmassc-wq/fintai)"}

# CNPJ só deste robô - NUNCA reaproveita `utils.ttm_auto.ATIVOS` (esse dict também alimenta o robô
# diário de TTM de lucro via GitHub Actions; colocar um ticker aqui não pode ligar aquele robô pra
# ele sem o usuário pedir separadamente).
CNPJS = {
    "PETR4": "33.000.167/0001-01",
    "WEGE3": "84.429.695/0001-11",
    "AURA33": "07.857.093/0001-14",
    "LREN3": "92.754.738/0001-62",
    "AMER3": "00.776.574/0001-56",
}
TICKERS_APROVADOS = ("PETR4", "WEGE3", "AURA33", "LREN3", "AMER3")  # trava: outro ticker exige aprovação explícita antes.

_FIM_TRI_LABEL = {"03-31": "1T", "06-30": "2T", "09-30": "3T", "12-31": "4T"}


class ErroAmbiguidade(Exception):
    """'Empréstimos e Financiamentos' (ou outro termo buscado por texto) bateu em 2+ contas no
    MESMO nível (mais raso) dentro do mesmo prefixo - nunca soma pai+filho, nunca escolhe sozinho
    qual delas é a certa. Quem chama decide à mão."""


def _sem_acento(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


def _tri_label(fim: str) -> str:
    ano = fim[:4]
    suf = _FIM_TRI_LABEL.get(fim[5:10])
    return f"{suf}{ano[2:]}" if suf else fim


def _dur(ini: str, fim: str) -> int:
    return (date.fromisoformat(fim) - date.fromisoformat(ini)).days


def _escala(row: dict) -> float:
    return 1000.0 if (row.get("ESCALA_MOEDA") or "").upper() == "MIL" else 1.0


class FonteCvm:
    """Baixa e cacheia os CSVs da CVM (mesmo endpoint de `utils.ttm_auto._cvm_zip`), já filtrados
    pelo CNPJ do ticker."""

    def __init__(self, cnpj: str) -> None:
        self.cnpj = cnpj
        self._sessao = requests.Session()
        self._sessao.headers.update(CABECALHO)
        self._cache: dict[tuple, list[dict]] = {}

    def linhas(self, tipo: str, ano: int, sufixo: str = "") -> list[dict]:
        chave = (tipo, ano, sufixo)
        if chave in self._cache:
            return self._cache[chave]
        tipo_low = tipo.lower()
        url = f"https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/{tipo}/DADOS/{tipo_low}_cia_aberta_{ano}.zip"
        resp = self._sessao.get(url, timeout=120)
        linhas: list[dict] = []
        if resp.status_code == 200:
            with zipfile.ZipFile(io.BytesIO(resp.content)) as z:
                alvo = f"{tipo_low}_cia_aberta_{sufixo}{ano}.csv"
                nome = next((n for n in z.namelist() if n.lower() == alvo.lower()), None)
                if nome:
                    with z.open(nome) as fh:
                        leitor = csv.DictReader(io.TextIOWrapper(fh, encoding="latin-1"), delimiter=";")
                        linhas = [row for row in leitor if (row.get("CNPJ_CIA") or "") == self.cnpj]
        self._cache[chave] = linhas
        return linhas

    def links_por_referencia(self, tipo: str, ano: int) -> dict[str, str]:
        """DT_REFER -> LINK_DOC, pegando a VERSÃO mais alta (retificação) quando houver mais de 1."""
        melhores: dict[str, tuple[int, str]] = {}
        for row in self.linhas(tipo, ano, ""):
            ref, versao = row.get("DT_REFER", ""), int(row.get("VERSAO") or 0)
            if ref and (ref not in melhores or versao >= melhores[ref][0]):
                melhores[ref] = (versao, row.get("LINK_DOC", ""))
        return {ref: link for ref, (_, link) in melhores.items()}


def _fatos_conta(linhas: list[dict], cd_conta: str) -> list[dict]:
    """Linhas (já filtradas por CNPJ) -> fatos {ini, fim, val, versao} pra UMA conta exata,
    ORDEM_EXERC ÚLTIMO, deduplicados por (ini,fim) mantendo a maior VERSAO (retificação). SÓ pra
    códigos de 1º/2º nível do plano de contas da CVM (padronizados pela própria CVM, iguais pra
    TODAS as empresas: 1.01, 1.01.01, 2.01, 3.01, 3.03, 3.05, 6.01 - nunca pra sub-itens mais
    profundos, que cada empresa ordena do seu jeito - ver `_fatos_por_texto`)."""
    melhores: dict[tuple, dict] = {}
    for row in linhas:
        if (row.get("ORDEM_EXERC") or "").upper() not in ("ÚLTIMO", "ULTIMO"):
            continue
        if row.get("CD_CONTA") != cd_conta:
            continue
        ini, fim = row.get("DT_INI_EXERC") or row.get("DT_REFER"), row.get("DT_FIM_EXERC") or row.get("DT_REFER")
        versao = int(row.get("VERSAO") or 0)
        k = (ini, fim)
        if k not in melhores or versao >= melhores[k]["versao"]:
            melhores[k] = {"ini": ini, "fim": fim, "val": float(row["VL_CONTA"]) * _escala(row), "versao": versao}
    return list(melhores.values())


def _fatos_por_texto(linhas: list[dict], termos: tuple[str, ...], prefixo: str) -> list[dict]:
    """Fluxos (DRE/DFC) cujo código NÃO é padronizado pela CVM abaixo de `prefixo` (cada empresa
    ordena os sub-itens do seu jeito - achado real com WEGE3: '6.01.01.04' é Depreciação na
    Petrobras e 'Despesas com Plano de Opções de Compra de Ações' na WEG). Busca por TEXTO
    (qualquer um dos `termos`, sem acento/caixa) dentro de `prefixo.*`, só no nível MAIS RASO que
    bate; contas DISTINTAS no mesmo nível raso são somadas (são itens-irmãos aditivos, diferente
    da Dívida Bruta que soma pai E filho por engano) - trava (ErroAmbiguidade) só se o mesmo nível
    raso tiver versões conflitantes sem dar pra decidir qual usar."""
    por_periodo: dict[tuple, dict[str, dict]] = {}
    for row in linhas:
        if (row.get("ORDEM_EXERC") or "").upper() not in ("ÚLTIMO", "ULTIMO"):
            continue
        conta = row.get("CD_CONTA", "")
        if not conta.startswith(prefixo + "."):
            continue
        desc = _sem_acento((row.get("DS_CONTA") or "").lower())
        if not any(termo in desc for termo in termos):
            continue
        ini, fim = row.get("DT_INI_EXERC"), row.get("DT_FIM_EXERC")
        k = (ini, fim)
        versao = int(row.get("VERSAO") or 0)
        existente = por_periodo.setdefault(k, {}).get(conta)
        if existente is None or versao >= existente["versao"]:
            por_periodo[k][conta] = {"versao": versao, "val": float(row["VL_CONTA"]) * _escala(row), "nivel": conta.count(".")}
    fatos = []
    for (ini, fim), contas in por_periodo.items():
        nivel_min = min(c["nivel"] for c in contas.values())
        soma = sum(c["val"] for c in contas.values() if c["nivel"] == nivel_min)
        fatos.append({"ini": ini, "fim": fim, "val": soma, "versao": max(c["versao"] for c in contas.values())})
    return fatos


def valor_foto(linhas: list[dict], dt_refer: str, cd_conta: str) -> float | None:
    """BPA/BPP: valor na FOTO daquela data (DT_REFER == DT_FIM_EXERC, não tem acumulado pra
    derivar - balanço patrimonial é sempre o saldo naquele instante)."""
    fatos = _fatos_conta(linhas, cd_conta)
    for f in fatos:
        if f["fim"] == dt_refer:
            return f["val"]
    return None


def _conta_rasa_por_termo(linhas_bpp: list[dict], dt_refer: str, prefixo: str, termos: tuple[str, ...],
                           rotulo: str) -> tuple[str, float] | None:
    """Dentro de `prefixo.*`, acha a conta MAIS RASA cujo texto bate com QUALQUER UM de `termos`
    (nunca pai+filho). None se não achar nenhuma (empresa sem essa linha - decidido pelo chamador
    se isso é "zero" ou "trava"). ErroAmbiguidade se 2+ contas DISTINTAS no MESMO nível raso
    baterem (uma conta batendo em 2 termos ao mesmo tempo conta uma vez só, deduplicada por
    CD_CONTA)."""
    candidatos: dict[str, tuple[int, str, float]] = {}
    for row in linhas_bpp:
        if (row.get("ORDEM_EXERC") or "").upper() not in ("ÚLTIMO", "ULTIMO"):
            continue
        if row.get("DT_FIM_EXERC") != dt_refer and row.get("DT_REFER") != dt_refer:
            continue
        conta = row.get("CD_CONTA", "")
        if not conta.startswith(prefixo + "."):
            continue
        desc = _sem_acento((row.get("DS_CONTA") or "").lower())
        if not any(termo in desc for termo in termos):
            continue
        candidatos[conta] = (conta.count("."), conta, float(row["VL_CONTA"]) * _escala(row))
    if not candidatos:
        return None
    valores = list(candidatos.values())
    nivel_min = min(c[0] for c in valores)
    no_nivel_min = [c for c in valores if c[0] == nivel_min]
    if len(no_nivel_min) > 1:
        raise ErroAmbiguidade(
            f"{prefixo}: {len(no_nivel_min)} contas no mesmo nível batem em "
            f"'{rotulo}': {[c[1] for c in no_nivel_min]} - "
            "preciso de decisão humana, não somo nem escolho sozinho."
        )
    _, conta, val = no_nivel_min[0]
    return conta, val


def valor_divida_bruta(linhas_bpp: list[dict], dt_refer: str) -> tuple[float | None, list[str], dict | None]:
    """Dívida Bruta = Empréstimos e Financiamentos + Arrendamentos a pagar (IFRS 16) - regra pedida
    pelo usuário 07/12/2026, achado real com LREN3: o passivo de arrendamento de loja alugada (IFRS
    16) é reportado numa linha SEPARADA, dentro de "Outras Obrigações" (não dentro da árvore de
    "Empréstimos e Financiamentos"), e pode ser maior que a dívida financeira tradicional - ignorar
    arrendamento subestimava a dívida real de empresas com muitas lojas/imóveis alugados.

    Busca pelo texto "arrendamentos" (PLURAL, achado 07/12/2026: WEGE3 chama a linha só de
    "Arrendamentos", sem "a pagar" - "arrendamentos a pagar" sozinho perderia R$792 milhões dela)
    OU "passivo de arrendamento" (achado 07/12/2026, AMER3: ela chama a linha separada só de
    "Passivo de arrendamento", SINGULAR - o plural sozinho perderia essa linha também, mesmo sendo
    pequena pra esse ticker). NUNCA usa "arrendamento" sozinho (sem mais contexto) nem bate em
    "Financiamento por Arrendamento" - essa é uma sub-conta DENTRO da árvore de "Empréstimos e
    Financiamentos" (PETR4/AURA33), já incluída no valor que pegamos daquela conta-pai; bater
    nela também somaria esse valor de novo, por fora, duplicando. A distinção real não é
    singular/plural (não é confiável: "Passivo de arrendamento" é singular e É uma linha
    separada) - é o TEXTO exato de cada caso, confirmado nos 4 tickers testados até aqui.

    "Empréstimos e Financiamentos" continua OBRIGATÓRIO por prefixo (2.01/2.02) - se não achar,
    trava a Dívida Bruta inteira em None (estrutura desconhecida, não adivinha onde está a dívida
    financeira). "Arrendamentos"/"Passivo de arrendamento" é OPCIONAL - empresa sem essas linhas
    simplesmente não tem passivo de arrendamento relevante fora da árvore de empréstimos (soma 0,
    não trava).

    Devolve (valor_total, [CD_CONTA usados], {"emprestimos": valor, "arrendamento": valor}) - a
    composição é pra tela mostrar o detalhamento, nunca esconder quanto é empréstimo e quanto é
    arrendamento num número só. `valor_total`/composição None se "Empréstimos e Financiamentos"
    não foi achado em algum prefixo."""
    total = 0.0
    usados: list[str] = []
    breakdown = {"emprestimos": 0.0, "arrendamento": 0.0}
    for prefixo in ("2.01", "2.02"):
        emp = _conta_rasa_por_termo(linhas_bpp, dt_refer, prefixo, ("emprestimos e financiamentos",),
                                     "Empréstimos e Financiamentos")
        if emp is None:
            return None, [], None
        conta, val = emp
        total += val
        usados.append(conta)
        breakdown["emprestimos"] += val

        arr = _conta_rasa_por_termo(linhas_bpp, dt_refer, prefixo, ("arrendamentos", "passivo de arrendamento"),
                                     "Arrendamentos (plural) ou Passivo de arrendamento")
        if arr is not None:
            conta, val = arr
            total += val
            usados.append(conta)
            breakdown["arrendamento"] += val
    return total, usados, breakdown


def _isolar(fatos: list[dict]) -> dict[str, dict]:
    """fatos: mistura de trimestre JÁ isolado (duração ~80-100 dias, início != 1º de janeiro) e
    acumulado desde 1º de janeiro (cadeia por `ini`). Isola por SUBTRAÇÃO pura - nunca estima.
    Devolve {fim: {"val", "derivado", "fontes_fim": [fim, ...]}}."""
    por_periodo: dict[tuple, dict] = {}
    for f in fatos:
        k = (f["ini"], f["fim"])
        if k not in por_periodo or f["versao"] >= por_periodo[k]["versao"]:
            por_periodo[k] = f
    tri: dict[str, dict] = {}
    # Caso A: já isolado na própria publicação (início não é 1º de janeiro - não é coincidência).
    for f in por_periodo.values():
        if 80 <= _dur(f["ini"], f["fim"]) <= 100 and f["ini"][5:] != "01-01":
            tri[f["fim"]] = {"val": f["val"], "derivado": False, "fontes_fim": [f["fim"]]}
    # Caso B: cadeia acumulada desde 1º de janeiro (cobre Q1 "isolado por coincidência" e os
    # acumulados de Q2/Q3/anual, que precisam de subtração do acumulado anterior da MESMA cadeia).
    cadeias: dict[str, list[dict]] = {}
    for f in por_periodo.values():
        if f["ini"][5:] == "01-01":
            cadeias.setdefault(f["ini"], []).append(f)
    for lista in cadeias.values():
        lista.sort(key=lambda f: f["fim"])
        acumulado_anterior, fim_anterior = 0.0, None
        for f in lista:
            isolado = f["val"] - acumulado_anterior
            if f["fim"] not in tri:
                fontes = [fim_anterior, f["fim"]] if fim_anterior else [f["fim"]]
                tri[f["fim"]] = {"val": isolado, "derivado": fim_anterior is not None, "fontes_fim": fontes}
            acumulado_anterior, fim_anterior = f["val"], f["fim"]
    return tri


@dataclass
class Trimestre:
    tri: str
    fim: str
    receita_liquida: float | None = None
    lucro_bruto: float | None = None
    lucro_operacional: float | None = None
    depreciacao_amortizacao: float | None = None
    divida_bruta: float | None = None
    divida_bruta_contas: list[str] = field(default_factory=list)
    divida_bruta_composicao: dict | None = None  # {"emprestimos": valor, "arrendamento": valor}
    caixa_equivalentes: float | None = None
    ativo_circulante: float | None = None
    passivo_circulante: float | None = None
    fco: float | None = None
    fonte: str = ""
    link: str = ""


def montar_trimestres(ticker: str) -> list[Trimestre]:
    if ticker not in TICKERS_APROVADOS:
        raise ValueError(
            f"{ticker}: fora da lista aprovada. Rodar o robô pra esse ticker precisa de aprovação "
            f"explícita antes (ver TICKERS_APROVADOS). Aprovados hoje: {', '.join(TICKERS_APROVADOS)}."
        )
    cnpj = CNPJS[ticker]
    fonte = FonteCvm(cnpj)

    anos = (2024, 2025, 2026)
    links: dict[str, str] = {}
    linhas_bpa, linhas_bpp, linhas_dre, linhas_dfc = [], [], [], []
    for ano in anos:
        for tipo in ("ITR", "DFP"):
            links.update(fonte.links_por_referencia(tipo, ano))
            linhas_bpa += fonte.linhas(tipo, ano, "BPA_con_")
            linhas_bpp += fonte.linhas(tipo, ano, "BPP_con_")
            linhas_dre += fonte.linhas(tipo, ano, "DRE_con_")
            # DFC: método decidido POR TRIMESTRE, nunca pro ano inteiro (bug corrigido 07/12/2026,
            # achado real com a AURA33: ela publica o 1T em método DIRETO e 2T/3T/4T em INDIRETO,
            # todo ano - decidir "o ano usa direto porque o 1T tem dado" perderia 2T/3T inteiros,
            # que só existem no arquivo indireto). Os 2 arquivos nunca têm o MESMO DT_REFER pra
            # essa empresa (confirmado), então concatenar é seguro: "6.01" (FCO) tem o MESMO
            # significado nos 2 métodos (convergem pro mesmo subtotal, exigência do IFRS); já a
            # Depreciação/Amortização só existe no indireto (método direto não tem linha de
            # reconciliação) - some sozinha pros trimestres em método direto, nunca inventada.
            linhas_dfc += fonte.linhas(tipo, ano, "DFC_MD_con_")
            linhas_dfc += fonte.linhas(tipo, ano, "DFC_MI_con_")

    receita = _isolar(_fatos_conta(linhas_dre, "3.01"))
    lucro_bruto = _isolar(_fatos_conta(linhas_dre, "3.03"))
    lucro_operacional = _isolar(_fatos_conta(linhas_dre, "3.05"))
    fco = _isolar(_fatos_conta(linhas_dfc, "6.01"))
    depreciacao = _isolar(_fatos_por_texto(linhas_dfc, ("deprecia", "amortiza", "exaust"), "6.01.01"))

    fins_disponiveis = sorted(set(receita) | set(lucro_bruto) | set(lucro_operacional) | set(fco))

    trimestres: list[Trimestre] = []
    for fim in fins_disponiveis:
        t = Trimestre(tri=_tri_label(fim), fim=fim)
        if fim in receita:
            t.receita_liquida = receita[fim]["val"]
        if fim in lucro_bruto:
            t.lucro_bruto = lucro_bruto[fim]["val"]
        if fim in lucro_operacional:
            t.lucro_operacional = lucro_operacional[fim]["val"]
        if fim in depreciacao:
            t.depreciacao_amortizacao = depreciacao[fim]["val"]
        if fim in fco:
            t.fco = fco[fim]["val"]
        t.caixa_equivalentes = valor_foto(linhas_bpa, fim, "1.01.01")
        t.ativo_circulante = valor_foto(linhas_bpa, fim, "1.01")
        t.passivo_circulante = valor_foto(linhas_bpp, fim, "2.01")
        t.divida_bruta, t.divida_bruta_contas, t.divida_bruta_composicao = valor_divida_bruta(linhas_bpp, fim)
        link = links.get(fim, "")
        t.fonte = f"CVM ITR/DFP (BPA/BPP/DRE/DFC), {cnpj}"
        t.link = link if link_oficial_valido(link) else ""
        trimestres.append(t)
    return trimestres


def main() -> None:
    if len(sys.argv) != 2 or sys.argv[1].upper() not in TICKERS_APROVADOS:
        print(f"Uso: python -m utils.fetch_balanco_cvm <TICKER>", file=sys.stderr)
        print(f"Tickers aprovados hoje: {', '.join(TICKERS_APROVADOS)}", file=sys.stderr)
        print("Outro ticker exige aprovação explícita antes (ver TICKERS_APROVADOS).", file=sys.stderr)
        raise SystemExit(1)
    trimestres = montar_trimestres(sys.argv[1].upper())
    saida = [vars(t) for t in trimestres]
    print(json.dumps(saida, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
