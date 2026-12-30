"""Datas oficiais dos balanços da B3, do "Calendário de Eventos Corporativos" que a empresa entrega à CVM (30/12/2026, pedido do usuário).

O documento é um formulário padrão: a leitura é por regra fixa, sem IA. Roda uma vez por semana em `fixos-cvm.yml`, porque a CVM só atualiza
o índice (IPE) aos domingos, e grava `calendario_br.json`, sempre por PR. A tela usa em `utils/agenda.py`.
- Só vale o calendário lido por inteiro: a data do balanço anual e as dos 3 trimestres, em ordem e no ano certo. Dúvida em qualquer uma: nada
  daquele documento entra, e ele aparece no relatório. PDF com letras embaralhadas (caso real: RENT3) cai aqui.
- Reapresentação troca as datas; falha de leitura nunca apaga o que já estava gravado.
- Uma entrada por empresa (BBDC3 e BBDC4 têm o mesmo documento)."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path

from utils import fixos_cvm

ARQUIVO = Path(__file__).with_name("calendario_br.json")
CATEGORIA = "Calendário de Eventos Corporativos"
FONTE = f"CVM, {CATEGORIA}"
LINK = "https://www.rad.cvm.gov.br/"
RECUSAS = 4            # documentos seguidos que a CVM não entregou: para, e o resto fica para a próxima semana
PRAZO = 6 * 60
_D = r"(\d{2}/\d{2}/\d{4})"


def _data(texto: str) -> dt.date | None:
    try:
        return dt.datetime.strptime(texto, "%d/%m/%Y").date()
    except ValueError:
        return None


def ler_indice(bruto: bytes, ano_minimo: int) -> dict[tuple[str, str], dict]:
    """{(cnpj, ano): documento}, só o último entregue de cada ano."""
    saida = {}
    with zipfile.ZipFile(io.BytesIO(bruto)) as z, z.open(z.namelist()[0]) as f:
        for x in csv.DictReader(io.TextIOWrapper(f, encoding="latin-1", newline=""), delimiter=";"):
            ano = x["Data_Referencia"][:4]
            m = re.search(r"numProtocolo=(\d+)", x["Link_Download"])
            if x["Categoria"] != CATEGORIA or not ano.isdigit() or int(ano) < ano_minimo or not m or not x["Link_Download"].startswith(LINK):
                continue
            chave = ("".join(c for c in x["CNPJ_Companhia"] if c.isdigit()), ano)
            novo = {"protocolo": m[1], "entregue_em": x["Data_Entrega"], "link": x["Link_Download"]}
            if chave not in saida or (novo["entregue_em"], int(m[1])) > (saida[chave]["entregue_em"], int(saida[chave]["protocolo"])):
                saida[chave] = novo
    return saida


def ler_texto(texto: str, ano: str) -> dict[str, str] | None:
    """{"anual", "1T", "2T", "3T"} em AAAA-MM-DD, ou None se qualquer parte não estiver clara."""
    t = " ".join(texto.split())
    if not re.search(rf"Data de refer[êe]ncia:? ?(?:31/12/)?{ano}\b", t, re.I):
        return None
    anual = re.search(r"Demonstra[çc][õo]es Financeiras Anuais(.*?)Formul[áa]rio de Refer[êe]ncia", t, re.I)
    tri = re.search(r"Informa[çc][õo]es Trimestrais(.*?)(?:Assembleia Geral|$)", t, re.I)
    if not anual or not tri:
        return None
    # no bloco anual há duas datas, e os leitores de PDF trocam a ordem: a do fim do exercício é sempre a mais antiga
    datas = {_data(d) for d in re.findall(_D, anual[1])}
    if len(datas) != 2 or None in datas:
        return None
    fim, entrega = sorted(datas)
    if not 15 <= (entrega - fim).days <= 150 or f"{entrega.year}" != ano:
        return None
    r = {"anual": entrega}
    for n in "123":
        achadas = {_data(d) for d in re.findall(rf"\b{n} ?[ºo°ª]? ?trimestre\D{{0,20}}{_D}", tri[1], re.I)}
        if len(achadas) != 1 or None in achadas:
            return None
        r[f"{n}T"] = achadas.pop()
    tris = [r["1T"], r["2T"], r["3T"]]
    if not tris[0] < tris[1] < tris[2] or not all(60 <= (b - a).days <= 125 for a, b in zip(tris, tris[1:])) or not all(int(ano) <= d.year <= int(ano) + 1 for d in tris):
        return None
    return {k: f"{d}" for k, d in r.items()}


def textos_do_pdf(pdf: bytes):
    """O texto por cada leitor instalado: um PDF que um embaralha, outro pode ler."""
    def pypdf():
        from pypdf import PdfReader
        return "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(pdf)).pages)
    def plumber():
        import pdfplumber
        with pdfplumber.open(io.BytesIO(pdf)) as d:
            return "\n".join(p.extract_text() or "" for p in d.pages)
    def mupdf():
        import pymupdf
        with pymupdf.open(stream=pdf, filetype="pdf") as d:
            return "\n".join(p.get_text() for p in d)
    for leitor in (pypdf, plumber, mupdf):
        try:
            yield leitor()
        except Exception:  # noqa: BLE001, S112 - o próximo leitor tenta
            continue


def _baixar_documento(link: str) -> bytes:
    from utils.fetch_guidance import _baixar_pdf
    return _baixar_pdf(link)


def atualizar(tickers: list[str], hoje: dt.date, tabela: dict, *, baixar=fixos_cvm._baixar, cnpjs=None, documento=_baixar_documento, textos=textos_do_pdf,
              pausa: float = 1.5, relogio=time.monotonic) -> tuple[dict, dict]:
    tabela, rel = json.loads(json.dumps(tabela)), {"novos": [], "iguais": 0, "sem_calendario": [], "nao_lidos": [], "nao_baixados": [], "adiados": []}
    indice = {}
    for ano in (hoje.year - 1, hoje.year):
        if bruto := baixar(f"{fixos_cvm.BASE}/IPE/DADOS/ipe_cia_aberta_{ano}.zip"):
            indice.update(ler_indice(bruto, hoje.year))
    if not indice:
        rel["erro"] = "o índice da CVM não veio"
        return tabela, rel
    cnpjs, vistos, inicio, seguidas = cnpjs or fixos_cvm.cnpj_por_ticker(hoje, baixar=baixar), set(), relogio(), 0
    for t in tickers:
        cnpj = cnpjs.get(t)
        if not cnpj or cnpj in vistos:
            continue
        vistos.add(cnpj)
        meus = sorted((ano, d) for (c, ano), d in indice.items() if c == cnpj)
        if not meus:
            rel["sem_calendario"].append(t)
        for ano, d in meus:
            if ((tabela.get(t) or {}).get(ano) or {}).get("protocolo") == d["protocolo"]:
                rel["iguais"] += 1
                continue
            if seguidas >= RECUSAS or relogio() - inicio > PRAZO:
                rel["adiados"].append(f"{t} {ano}")
                continue
            try:
                pdf = documento(d["link"])
            except Exception as e:  # noqa: BLE001 - um documento nunca derruba os outros
                seguidas += 1
                rel["nao_baixados"].append(f"{t} {ano} ({e.__class__.__name__})")
                continue
            seguidas = 0
            lidas = next((r for x in textos(pdf) if (r := ler_texto(x, ano))), None)
            if lidas:
                tabela.setdefault(t, {})[ano] = {**lidas, "fonte": FONTE, **d}
                rel["novos"].append(f"{t} {ano}")
            else:
                rel["nao_lidos"].append(f"{t} {ano}")
            time.sleep(pausa)
    return tabela, rel


def relatorio(rel: dict) -> str:
    def lista(xs):
        return ", ".join(xs) or "nenhum"
    if rel.get("erro"):
        return f"## Calendário oficial dos balanços (CVM)\n\n- Nada mudou: {rel['erro']}.\n"
    return "\n".join(["## Calendário oficial dos balanços (CVM)", "", f"- Novos ou trocados: {lista(rel['novos'])}", f"- Já gravados: {rel['iguais']}",
                      f"- Sem calendário na CVM: {lista(rel['sem_calendario'])}", f"- Documento não entendido (fica sem data oficial): {lista(rel['nao_lidos'])}",
                      f"- A CVM não entregou: {lista(rel['nao_baixados'])}", f"- Ficaram para a próxima semana: {lista(rel['adiados'])}"]) + "\n"


def main(argv: list[str] | None = None) -> int:
    from utils.fechamentos import tickers_acompanhados
    p = argparse.ArgumentParser()
    p.add_argument("--relatorio", default="")
    a = p.parse_args(argv)
    tickers = [t.removesuffix(".SA") for t in tickers_acompanhados() if t.endswith(".SA")]
    antes = json.loads(ARQUIVO.read_text(encoding="utf-8"))
    depois, rel = atualizar(tickers, dt.datetime.now(dt.timezone(dt.timedelta(hours=-3))).date(), antes)
    if depois != antes:
        ARQUIVO.write_text(json.dumps(depois, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    texto = relatorio(rel)
    print(texto)
    if a.relatorio:
        with open(a.relatorio, "a", encoding="utf-8") as f:
            f.write(texto)
    return 0


if __name__ == "__main__":
    sys.exit(main())
