"""Texto e extração da faixa de lucro projetado por padrões (documentos da CVM, em português).

Extraído de utils/fetch_guidance.py sem mudar comportamento (mesmas regex, mesmas regras).
fetch_guidance reexporta todos os nomes (fachada de compatibilidade).
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKC", texto or "").replace(" ", " ")
    return re.sub(r"\s+", " ", texto).strip()


def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn").lower()


def numero_br(s: str) -> float:
    """'18,5' -> 18.5; '1.234,5' -> 1234.5; '18.5' -> 18.5; '1.234' -> 1234."""
    s = s.strip()
    if "," in s:
        return float(s.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        return float(s.replace(".", ""))
    return float(s)


def multiplicador(unidade: str | None) -> float | None:
    u = sem_acento(unidade or "")
    if u.startswith(("bilh", "bi")):
        return 1e9
    if u.startswith(("milh", "mi")):
        return 1e6
    return None


@dataclass
class Extracao:
    lucro_min: float | None = None
    lucro_max: float | None = None
    payout: float | None = None
    ano: int | None = None
    trecho: str = ""
    confianca: str = "baixa"            # "alta" | "baixa"
    metodo: str = "padrões de texto"     # "padrões de texto" | "API do Claude"
    motivos: list[str] = field(default_factory=list)
    candidatos: int = 0                  # faixas de lucro distintas encontradas
    faixas: list = field(default_factory=list)   # todas as faixas (mín., máx.) achadas no documento
    historico: list = field(default_factory=list)   # até 4 guidances anteriores devolvidos pela API do Claude


RE_LUCRO = re.compile(r"lucro\s+l[ií]quido(?:\s+(?:ajustado|recorrente|cont[áa]bil|gerencial))?", re.I)


UNID = r"(bilh[õo]es|bilh[ãa]o|bi\b|milh[õo]es|milh[ãa]o|mi\b)"


NUM = r"(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:\.\d{1,2})?)"


RE_FAIXA = re.compile(
    rf"(?:R\$\s*)?{NUM}\s*{UNID}?\s*(?:a|e|at[ée]|-|–|—)\s*(?:R\$\s*)?{NUM}\s*{UNID}?", re.I)


RE_UNIDADE_SOLTA = re.compile(rf"R\$\s*{UNID}|\(\s*R\$\s*{UNID}\s*\)|em\s+{UNID}\s+de\s+reais", re.I)


RE_ANO = re.compile(r"(?:guidance|proje[cç](?:[õo]es|[ãa]o)|estimativas?|perspectivas?)[^.]{0,80}?\b(20\d{2})\b", re.I)


RE_ANO_SOLTO = re.compile(r"\b(20\d{2})\b")


RE_PAYOUT = re.compile(
    r"payout[^%\d]{0,80}?(\d{1,3}(?:,\d+)?)\s*%(?:\s*(?:a|e|-|–)\s*(\d{1,3}(?:,\d+)?)\s*%)?", re.I)


RAIO_ANO_VIZINHANCA = 500   # caracteres antes/depois da faixa, no fallback de ano (trava 2 do pedido)


def _ano_unico(trecho: str) -> int | None:
    """Um único ano (20xx) claro no trecho; None se não achar nenhum ou achar mais de um diferente
    (nunca inventa: só usa quando não há ambiguidade)."""
    anos = {int(a) for a in RE_ANO_SOLTO.findall(trecho)}
    return anos.pop() if len(anos) == 1 else None


def extrair_por_padroes(texto: str, ano_alvo: int, titulo: str = "") -> Extracao | None:
    """Faixa de lucro líquido projetada, ano e payout. None se o texto não traz faixa de lucro.

    titulo: categoria/tipo/assunto do documento na CVM, usado só no fallback de ano (ver abaixo)."""
    t = normalizar(texto)
    titulo = normalizar(titulo)
    faixas: dict[tuple[float, float], str] = {}
    posicoes: dict[tuple[float, float], int] = {}   # posição em `t` de cada faixa, para o fallback de ano
    revisao = False
    for m in RE_LUCRO.finditer(t):
        janela = t[m.start(): m.start() + 260]
        antes = t[max(0, m.start() - 300): m.start()]

        def mult_de(f):
            mult = multiplicador(f.group(4) or f.group(2))
            if mult is None:                     # unidade de cabeçalho de tabela: "(R$ bilhões)"
                u = RE_UNIDADE_SOLTA.search(janela) or RE_UNIDADE_SOLTA.search(antes)
                mult = multiplicador(next((g for g in u.groups() if g), None)) if u else None
            return mult

        pos = 0
        achou = False
        while True:
            f = RE_FAIXA.search(janela, pos)
            if not f:
                break
            # depois da primeira faixa, só contam as faixas coladas a ela (mesma linha de tabela,
            # ex.: "18 a 22  9 a 11" = anterior e revisada); texto no meio encerra a menção
            if achou and janela[pos:f.start()].strip(" ;,/|()") != "":
                break
            mult = mult_de(f)
            pos = f.end()
            if mult is None:
                if achou:
                    break
                continue
            a, b = numero_br(f.group(1)) * mult, numero_br(f.group(3)) * mult
            if not (0 < a <= b <= a * 2):        # faixa de guidance: mínimo <= máximo, no máximo o dobro
                if achou:
                    break
                continue
            faixas.setdefault((a, b), janela[: f.end()].strip())
            posicoes.setdefault((a, b), m.start())
            achou = True
        if achou and re.search(r"anterior|revis|atualiza", antes[-160:] + janela, re.I):
            revisao = True
    if not faixas:
        return None

    ex = Extracao(candidatos=len(faixas), faixas=list(faixas))
    (ex.lucro_min, ex.lucro_max), ex.trecho = next(iter(faixas.items()))
    if len(faixas) > 1:
        ex.motivos.append(f"{len(faixas)} faixas de lucro diferentes no documento (ex.: anterior e revisada)")
    if revisao:
        ex.motivos.append("documento fala em projeção anterior ou revisada")

    ano_por_fallback = False
    anos = {int(a) for a in RE_ANO.findall(t)}
    if ano_alvo in anos:
        ex.ano = ano_alvo
    elif anos:
        ex.ano = max(anos)
        ex.motivos.append(f"projeção para {ex.ano}, não para {ano_alvo}")
    else:
        # não achou o ano perto de "guidance/projeção/...": tenta 2 lugares extras, nessa ordem, antes
        # de desistir (só usa se achar um ÚNICO ano claro em cada um; nunca inventa). Mesmo achando,
        # a confiança continua baixa (abaixo) — vai sempre para a 2ª camada confirmar, nunca publica sozinho.
        pos = posicoes.get((ex.lucro_min, ex.lucro_max), 0)
        vizinhanca = t[max(0, pos - RAIO_ANO_VIZINHANCA): pos + RAIO_ANO_VIZINHANCA]
        achado, onde = _ano_unico(titulo), "no título/cabeçalho do documento"
        if achado is None:
            achado, onde = _ano_unico(vizinhanca), "perto da faixa encontrada"
        if achado is not None:
            ex.ano, ano_por_fallback = achado, True
            ex.motivos.append(f"ano {achado} achado {onde} (não perto de 'guidance/projeção'): confirma pela API do Claude")
        else:
            ex.motivos.append("ano da projeção não encontrado")

    payouts = set()
    for p in RE_PAYOUT.finditer(t):
        v1 = numero_br(p.group(1))
        v2 = numero_br(p.group(2)) if p.group(2) else v1
        payouts.add(round((v1 + v2) / 2 / 100, 4))
    payouts = {p for p in payouts if 0 < p <= 1}
    if len(payouts) == 1:
        ex.payout = payouts.pop()
    elif len(payouts) > 1:
        ex.motivos.append("mais de um payout no documento: payout não usado")

    ex.confianca = "alta" if len(faixas) == 1 and ex.ano == ano_alvo and not revisao and not ano_por_fallback else "baixa"
    return ex
