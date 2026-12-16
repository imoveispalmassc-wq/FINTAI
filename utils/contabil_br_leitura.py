"""Leitura do lucro trimestral CONTÁBIL nos releases da B3 (texto -> número) e montagem do 12 meses.

Extraído de utils/fetch_guidance.py sem mudar comportamento (mesmas regex, mesmas regras).
Os caminhos dos arquivos (ARQ_CONTABIL_BR, ARQ_CONTABIL_BR_CFG), a busca na CVM e a gravação
continuam no fetch_guidance, que reexporta todos os nomes daqui (fachada de compatibilidade).
"""
from __future__ import annotations

import datetime as dt
import re

from utils.guidance_padroes import NUM, UNID, multiplicador, normalizar, numero_br


RE_TRI = re.compile(r"\b([1-4])T(\d{2})\b")


def trimestre_do_documento(data: dt.date) -> str:
    """Trimestre divulgado num documento entregue nesta data: o último trimestre já encerrado (ex.: 11/11/2026 -> 3T26)."""
    t = (data.month - 1) // 3          # trimestres encerrados no ano
    return f"4T{(data.year - 1) % 100:02d}" if t == 0 else f"{t}T{data.year % 100:02d}"


def fim_do_trimestre(tri: str) -> dt.date:
    q, a = int(tri[0]), 2000 + int(tri[2:])
    return dt.date(a, 12, 31) if q == 4 else dt.date(a, q * 3 + 1, 1) - dt.timedelta(days=1)


def tri_anterior(tri: str) -> str:
    q, a = int(tri[0]), int(tri[2:])
    return f"4T{a - 1:02d}" if q == 1 else f"{q - 1}T{a:02d}"


def _valor_reais(numero: str, unidade: str) -> float:
    return numero_br(numero) * (1e9 if unidade.lower().startswith("bilh") else 1e6)


RE_ACUMULADO = re.compile(r"acumulad|no\s+ano\b|do\s+ano\b|em\s+20\d{2}\b|exerc[íi]cio|semestre|\b[1-2]S\d{2}\b|"
                         r"\b(?:6|9|12)M\d{2}\b|nove\s+meses|seis\s+meses|12\s+meses|doze\s+meses|"
                         r"janeiro\s+a|de\s+jan|at[ée]\s+(?:junho|setembro|dezembro)", re.I)


LUCRO_MINIMO = 1e6         # lucro trimestral abaixo de R$ 1 milhão (ex.: 0,00) = leitura inválida


RE_RELATORIO = re.compile(r"an[áa]lise\s+gerencial|an[áa]lise\s+do\s+desempenho|relat[óo]rio|release|press|"
                          r"divulga[çc][ãa]o\s+de\s+resultados|resultado", re.I)


def colunas_do_cabecalho(trimestres: list[str], tri: str) -> list[str]:
    """Colunas do cabeçalho da tabela a partir de uma sequência de rótulos de trimestre colados no texto do PDF.

    Issue #26 (PDFs da Petrobras): o texto extraído pode grudar um rótulo solto que vem antes do cabeçalho (título,
    gráfico, cabeçalho da tabela anterior) no próprio cabeçalho - ex.: "2T26" + "3T26 2T26 3T25" vira
    "2T26 3T26 2T26 3T25". Aí o 3T26 cai no índice 1 e o robô lia a coluna do trimestre ANTERIOR (série inteira
    1 trimestre atrasada). Um cabeçalho de verdade não repete trimestre: fica a MAIOR janela sem repetição que
    contém `tri` (empate: a que começa antes, ex.: "1T26 4T25 1T25" + "1T26 X 4T25" das colunas de variação)."""
    if len(set(trimestres)) == len(trimestres):
        return trimestres
    melhor: list[str] = []
    for i in range(len(trimestres)):
        vistos: list[str] = []
        for q in trimestres[i:]:
            if q in vistos:
                break
            vistos.append(q)
        if tri in vistos and len(vistos) > len(melhor):
            melhor = vistos
    return melhor or trimestres


def ler_lucro_trimestre(texto: str, tri: str, linha: str = "Lucro Líquido Ajustado", tabela_vence: bool = False) -> dict:
    """Lucro da `linha` no trimestre `tri` (ex.: "3T26"), em reais, no release de resultados.

    Leituras: (1) frase do texto ("lucro líquido ajustado de R$ 1,27 bilhão no 3T26", "No 3T26, o lucro líquido
    ajustado foi de R$ 1,3 bilhão", "... R$ 1,3 bilhão no trimestre"); (2) linha da tabela, usando o grupo de
    colunas de trimestres que contém `tri` (releases do BB têm "3T25 2T26 3T26 Var.% ... 9M25 9M26").
    Devolve {"frase", "tabela", "valor", "motivo"}; divergência de mais de 3% = sem valor."""
    t = normalizar(texto)
    nome = re.escape(linha).replace(r"\ ", r"\s+").replace(" ", r"\s+").replace("í", "[ií]").replace("Í", "[IÍ]")
    out = {"frase": None, "tabela": None, "valor": None, "motivo": ""}
    # NUM e UNID já são grupos: 1-2, 3-4 e 5-6 nas três formas da frase
    padrao = (rf"{nome}[^.]{{0,80}}?R\$\s*{NUM}\s*{UNID}[^.]{{0,40}}?\b{tri}\b"
              rf"|\b{tri}\b[^.]{{0,60}}?{nome}[^.]{{0,40}}?R\$\s*{NUM}\s*{UNID}"
              rf"|{nome}[^.]{{0,60}}?R\$\s*{NUM}\s*{UNID}[^.]{{0,12}}?\bno\s+(?:trimestre|período)\b")
    for m in re.finditer(padrao, t, re.I):
        g = m.groups()
        num, uni = next(((g[i], g[i + 1]) for i in (0, 2, 4) if g[i]), (None, None))
        # só o trimestre isolado: frase com acumulado, ano, semestre, 9M/12M é descartada
        contexto = t[max(0, m.start() - 60): m.end() + 50]
        if RE_ACUMULADO.search(contexto):
            continue
        if num and multiplicador(uni):
            out["frase"] = _valor_reais(num, uni)
            break
    # tabela
    for m in re.finditer(rf"{nome}\s+((?:\(?-?\d{{1,3}}(?:\.\d{{3}})*(?:,\d+)?\)?%?\s+){{1,12}})", t, re.I):
        antes = t[max(0, m.start() - 2500): m.start()]
        # grupo de colunas TRIMESTRAIS (1T..4T) que contém o trimestre; grupos acumulados (9M, 12M) não servem
        grupos = [g for g in re.finditer(r"((?:\b[1-4]T\d{2}\b[\s/]*){1,10})", antes)
                  if tri in re.findall(r"\b[1-4]T\d{2}\b", g.group(1))]
        if not grupos:
            continue
        # entre os grupos com `tri`, o cabeçalho de verdade é o mais completo (empate: o mais perto da linha) - um
        # pedaço solto como "4T25 (%)" das colunas de variação não é cabeçalho (issue #26)
        candidatos = [colunas_do_cabecalho(re.findall(r"\b[1-4]T\d{2}\b", g.group(1)), tri) for g in grupos]
        colunas = max(reversed(candidatos), key=len)
        valores = [v for v in m.group(1).split() if not v.endswith("%")]
        if len(valores) < len(colunas):
            continue
        bruto = valores[colunas.index(tri)]
        num = numero_br(bruto.strip("()")) * (-1 if bruto.startswith("(") else 1)
        unids = re.findall(r"R\$\s*(milh|bilh)|(milh|bilh)[õo]es\s+de\s+reais|em\s+(milh|bilh)[õo]es", antes[-1500:], re.I)
        if unids:
            uni = "bilh" if "bilh" in "".join(unids[-1]).lower() else "milh"
        elif out["frase"]:
            # sem unidade escrita: a que deixa a tabela mais perto da frase
            uni = min(("milh", "bilh"), key=lambda u: abs(num * (1e9 if u == "bilh" else 1e6) - out["frase"]))
        elif abs(num) >= 100:
            uni = "milh"                      # 3.906 sem unidade = R$ milhões
        else:
            continue                          # "3,9" sem unidade e sem frase: ambíguo, não usa
        valor = num * (1e9 if uni == "bilh" else 1e6)
        if abs(valor) < LUCRO_MINIMO:
            continue                          # 0,00 bi: leitura inválida, tenta outra linha / outro documento
        out["tabela"] = valor
        break
    if out["frase"] is not None and abs(out["frase"]) < LUCRO_MINIMO:
        out["frase"] = None
    f, tb = out["frase"], out["tabela"]
    if f is None and tb is None:
        out["motivo"] = f"linha '{linha}' do {tri} não encontrada (nem frase nem tabela)"
    elif tabela_vence and tb is not None:
        # release/relatório de resultados: a tabela trimestral vence sempre; a frase só ajudou na unidade
        out["valor"] = tb
        out["motivo"] = "tabela do relatório" + (f" (frase {f / 1e9:.2f} bi descartada: diverge {abs(f / tb - 1):.1%})"
                                                 if f is not None and abs(f / tb - 1) > 0.10 else "")
    elif f is not None and tb is not None and abs(f / tb - 1) > 0.03:
        out["motivo"] = f"frase ({f / 1e9:.2f} bi) e tabela ({tb / 1e9:.2f} bi) divergem {abs(f / tb - 1):.1%}"
    else:
        out["valor"] = tb if tb is not None else f
        out["motivo"] = "tabela" if tb is not None else "frase"
    return out


def extrair_lucro_trimestre(texto: str, tri: str, linha: str = "Lucro Líquido Ajustado") -> tuple[float | None, str]:
    r = ler_lucro_trimestre(texto, tri, linha)
    return r["valor"], r["motivo"]


RE_LINHA_AJUSTADA = re.compile(r"ajustad|recorrente|sem\s+eventos", re.I)


def contabil_br_de_trimestres(trimestres: list[dict], acoes: float | None, fonte: str, hoje: dt.date,
                              base: str = "ajustado") -> dict:
    """4 trimestres consecutivos -> lucro de 12 meses, LPA = soma ÷ ações. Senão: pendente.

    REGRA 1 (travada): base "contábil" é o principal. Quando cada trimestre também traz "lucro_ajustado" (linha
    ajustada lida só como nota), grava lucro_ajustado_12m / lpa_ajustado - nunca no campo principal."""
    if len(trimestres) < 4:
        return {"status": "pendente", "motivo": f"só {len(trimestres)} trimestre(s) lidos dos releases"}
    ult = sorted(trimestres, key=lambda x: fim_do_trimestre(x["tri"]))[-4:]
    if any(tri_anterior(b["tri"]) != a["tri"] for a, b in zip(ult, ult[1:])):
        return {"status": "pendente", "motivo": "trimestres lidos não são consecutivos"}
    if not acoes:
        return {"status": "pendente", "motivo": "número de ações indisponível"}
    soma = sum(x["lucro"] for x in ult)
    res = {"status": "ok", "base": base, "lucro_12m": soma, "acoes": acoes, "lpa_12m": round(soma / acoes, 4),
           "trimestres": ult, "fonte": fonte, "data": ult[-1]["data"], "atualizado": f"{hoje:%d/%m/%Y}"}
    if all(x.get("lucro_ajustado") is not None for x in ult):
        aj = sum(x["lucro_ajustado"] for x in ult)
        res.update(lucro_ajustado_12m=aj, lpa_ajustado=round(aj / acoes, 4),
                   nota_ajustado=f"Lucro ajustado 12m R$ {aj / 1e9:.2f} bi (LPA {aj / acoes:.2f}) só como nota; a tela usa o contábil.")
    return res
