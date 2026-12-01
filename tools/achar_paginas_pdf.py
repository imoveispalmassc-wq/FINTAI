"""Acha em que PÁGINA de um documento oficial (PDF entregue à CVM) aparece cada número do bloco
"Banco" - só leitura: não grava nada no repositório, só escreve o resultado no log e no resumo da
execução do GitHub Actions ($GITHUB_STEP_SUMMARY).

Uso (normalmente pelo workflow .github/workflows/achar-paginas.yml):
    python tools/achar_paginas_pdf.py --ticker BBAS3 --cnpj 00.000.000/0001-91 \
        --assunto "desempenho|an[aá]lise gerencial" --desde 2026-11-01 [--link URL_DO_PDF]

Para cada indicador, procura numa MESMA LINHA do texto da página o rótulo (ex. "cobertura") e o
valor (ex. "137,8"). Achou: mostra página + trecho. Não achou na mesma linha: mostra, à parte, as
páginas em que só o valor aparece (pista mais fraca, para conferência humana). Nunca escolhe uma
página sozinho quando há dúvida - quem decide é a pessoa, olhando o trecho.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# (chave em banco.json, nome, regex do rótulo, regex do valor)
# Valores aceitos em 2 formas: como aparecem em texto ("21,23 bi") e em tabela em R$ milhões ("21.234").
BUSCAS = [
    ("inadimplencia_90d", "Inadimplência 90 dias (6,08%)", r"inadimpl|\+\s*90|90\s*dias|INAD", r"6,08"),
    ("custo_credito", "Custo do crédito (R$ 21,23 bi)", r"custo\s+do\s+cr[ée]dito", r"21,2\d|21\.2\d\d"),
    ("indice_cobertura", "Índice de cobertura (137,8%)", r"cobertura", r"137,8"),
    ("carteira_credito", "Carteira de crédito (R$ 1,30 tri)", r"carteira\s+de\s+cr[ée]dito",
     r"1,30\b|1\.30\d\.\d{3}|1\.29\d\.\d{3}"),
    ("margem_financeira", "Margem financeira (R$ 26,00 bi)", r"margem\s+financeira", r"26,0\d|26\.0\d\d"),
    ("basileia", "Índice de Basileia (13,45%)", r"basil[ée]ia", r"13,45"),
    ("capital_principal", "Capital principal (10,8%)", r"capital\s+principal|CET\s*1|N[íi]vel\s+I", r"10,8\d?"),
]


def paginas_do_pdf(pdf: bytes) -> list[str]:
    """Texto de cada página (índice 0 = página 1). pypdf; se vier vazio, PyMuPDF; depois pdfplumber."""
    try:
        from pypdf import PdfReader
        pags = [(p.extract_text() or "") for p in PdfReader(io.BytesIO(pdf)).pages]
        if any(t.strip() for t in pags):
            return pags
    except Exception as e:  # noqa: BLE001
        print(f"pypdf falhou: {e.__class__.__name__}")
    try:
        import fitz
        with fitz.open(stream=pdf, filetype="pdf") as doc:
            pags = [p.get_text() for p in doc]
        if any(t.strip() for t in pags):
            return pags
    except Exception as e:  # noqa: BLE001
        print(f"PyMuPDF falhou: {e.__class__.__name__}")
    import pdfplumber
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        return [(p.extract_text() or "") for p in doc.pages]


def procurar(paginas: list[str]) -> list[dict]:
    saida = []
    for chave, nome, rot, val in BUSCAS:
        r_rot, r_val = re.compile(rot, re.I), re.compile(val)
        fortes, fracas = [], []
        for n, texto in enumerate(paginas, start=1):
            for linha in texto.splitlines():
                if r_rot.search(linha) and r_val.search(linha):
                    fortes.append((n, " ".join(linha.split())[:220]))
            if not any(p == n for p, _ in fortes) and r_val.search(texto):
                m = r_val.search(texto)
                trecho = " ".join(texto[max(0, m.start() - 90): m.end() + 90].split())
                fracas.append((n, trecho))
        saida.append({"chave": chave, "nome": nome, "fortes": fortes, "fracas": fracas[:5]})
    return saida


def escolher_documento(cnpj: str, assunto: str, desde: str) -> dict | None:
    from utils.fetch_guidance import documentos_cvm
    docs = documentos_cvm(cnpj, dt.date.today())
    r = re.compile(assunto, re.I)
    candidatos = [d for d in docs if d["data"] >= desde and r.search(f"{d['categoria']} {d['tipo']} {d['assunto']}")]
    print(f"{len(docs)} documentos de resultado na CVM; {len(candidatos)} batem com '{assunto}' desde {desde}:")
    for d in candidatos[:10]:
        print(f"  {d['data']} | {d['categoria']} | {d['tipo']} | {d['assunto']} | {d['link']}")
    return candidatos[0] if candidatos else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ticker", default="BBAS3")
    ap.add_argument("--cnpj", default="00.000.000/0001-91")
    ap.add_argument("--assunto", default=r"desempenho|an[aá]lise gerencial")
    ap.add_argument("--desde", default="2026-11-01")
    ap.add_argument("--link", default="", help="link direto do PDF (pula a escolha automática)")
    a = ap.parse_args()

    from utils.fetch_guidance import _baixar_pdf

    if a.link:
        doc = {"data": "-", "categoria": "-", "tipo": "-", "assunto": "link informado", "link": a.link}
    else:
        doc = escolher_documento(a.cnpj, a.assunto, a.desde)
        if not doc:
            msg = "Nenhum documento encontrado na CVM com esse assunto/data. Rode de novo informando o link do PDF."
            print(msg)
            _resumo(f"## {a.ticker}: documento não encontrado\n\n{msg}\n")
            return 1

    pdf = _baixar_pdf(doc["link"])
    paginas = paginas_do_pdf(pdf)
    res = procurar(paginas)

    md = [f"## {a.ticker}: páginas no documento oficial", "",
          f"**Documento:** {doc['assunto']} ({doc['categoria']} / {doc['tipo']}), entregue em {doc['data']}",
          f"**Link:** {doc['link']}", f"**Páginas lidas:** {len(paginas)}", ""]
    for r in res:
        md.append(f"### {r['nome']}  (`{r['chave']}`)")
        if r["fortes"]:
            for p, t in r["fortes"][:5]:
                md.append(f"- ✅ **p. {p}** — `{t}`")
        else:
            md.append("- ❌ rótulo + valor não encontrados na mesma linha")
            for p, t in r["fracas"]:
                md.append(f"  - pista (só o valor) p. {p} — `{t}`")
        md.append("")
    texto = "\n".join(md)
    print(texto)
    _resumo(texto)
    return 0


def _resumo(texto: str) -> None:
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(texto + "\n")


if __name__ == "__main__":
    sys.exit(main())
