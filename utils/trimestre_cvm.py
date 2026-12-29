"""Lucro e receita do último trimestre das empresas da B3 contra o mesmo trimestre do ano anterior, das tabelas ITR/DFP da CVM.
Pedido do usuário em 24/12/2026: sem isto, ação da B3 sem PEG ficava "Sem dado" no Crescimento do Estudo dos 3 módulos.

O robô (`fixos-cvm.yml`, semanal) grava em `utils/trimestre_br.json` por PR; a tela só lê. Regras:
- os dois trimestres saem do MESMO documento (a coluna do ano anterior que a própria empresa publica), na mesma base contábil;
- lucro = sócios da controladora, em R$ TOTAIS (não por ação: desdobramento, unit e classe não mudam a conta); linha da
  controladora zerada = "não preenchido", vale o balanço individual do mesmo documento (igual a `fixos_cvm`);
- receita = conta 3.01 (banco: receitas da intermediação financeira). Zero ou vazia: fica sem receita;
- 4º trimestre = ano da DFP − 9 meses do ITR, nos dois anos;
- operação descontinuada em qualquer dos trimestres: fora (CLAUDE.md 2.4), salvo nas empresas de `fixos_cvm.CONTINUAS`, no ITR: as duas
  colunas do documento já separam os mesmos negócios, e o lucro é só o do que continua (parte da controladora, balanço individual);
  Também vale sem estar na lista quando o trimestre atual não tem nenhuma (CPLE3: encerrada no 3T25): sai só da coluna do ano anterior;
- receita que falta numa das colunas do consolidado (TIMS3, 3T25): a comparação usa as DUAS colunas do balanço individual (`receita_individual`), nunca uma de cada;
- empresa que deixa zerada a linha da controladora E não entrega balanço individual (AURA33): vale o lucro consolidado, só se
  ela informa zero de não controladores nas duas colunas; a fonte na tela diz isso;
- código que a empresa não preencheu certo no cadastro FCA: `EMPRESAS_SEM_CODIGO`, com o nome conferido no próprio ITR;
- lucro antes do imposto (28/12/2026, pedido do usuário: o lucro limpo do Crescimento): a linha do mesmo balanço do lucro, nas duas colunas. É da
  empresa inteira, com a parte de não controladores; só serve para a comparação com ela mesma um ano antes. Faltou numa coluna: fica sem as duas;
- banco, imposto a favor em 12 meses (29/12/2026, pedido do usuário, caso BBAS3): `doze_meses` guarda resultado antes do imposto, imposto e lucro
  do consolidado (ano da DFP − 9 meses do ano anterior + 9 meses do ano). Só informa, no quadro do topo (`imposto_a_favor`);
- banco: a CVM traz o consolidado em IFRS; o lucro do release (contabil_br.json) segue outra norma. Só serve para a
  comparação daqui, nunca entra no LPA, no P/L nem no TTM."""
from __future__ import annotations

import collections
import datetime as dt
import io
import json
import re
import zipfile
from pathlib import Path

from utils import fixos_cvm as fx

ARQ = Path(__file__).parent / "trimestre_br.json"
RE_CONTROLADORA = re.compile(r"atribu[ií]do a(?:os)? s[óo]cios da empresa controladora")
EMPRESAS_SEM_CODIGO = fx.EMPRESAS_SEM_CODIGO
CODIGOS_NOVOS = ("EMBJ3", "ISAE4", "KLBN3", "MBRF3")     # códigos atuais de EMBR3, TRPL4 e MRFG3 (não negociam mais) e a ON da Klabin
RE_CONSOLIDADO = re.compile(r"lucro/preju[ií]zo consolidado do per[ií]odo")
RE_MINORIA = re.compile(r"atribu[ií]do a s[óo]cios n[ãa]o controladores")
RE_ANTES_IMPOSTO = re.compile(r"antes d(?:os|a) (?:tribut|impost|provis[ãa]o).*")
CONFERIR = 30          # % do lucro do trimestre que a alta da receita não explica: daí para cima, alguém lê o balanço (`sem_explicacao`)
RECEITA_MINIMA = 5      # a mesma de `tela.estudo`: com receita abaixo disso a ação já reprova no Crescimento, não precisa conferir
PARTE_IMPOSTO = 30      # % do lucro de 12 meses do banco que veio de imposto a favor: daí para cima o quadro do topo avisa
RE_IMPOSTO = re.compile(r"imposto de renda e contribui[çc][ãa]o social sobre o lucro")
RE_PERIODO = re.compile(r"lucro(?:/| ou )preju[ií]zo (?:l[ií]quido )?do per[ií]odo")


def ler_tabelas(cnpjs: set[str], hoje: dt.date, *, baixar=fx._baixar) -> dict[str, dict]:
    """CNPJ -> {(tipo, fim do documento): {"versao", "link", "recebido", "linhas": {(base, "atual"|"antes", início, fim, conta): (descrição, valor)}}}."""
    emp: dict[str, dict] = collections.defaultdict(dict)
    for tipo in ("itr", "dfp"):
        for ano in (hoje.year, hoje.year - 1):
            bruto = baixar(f"{fx.BASE}/{tipo.upper()}/DADOS/{tipo}_cia_aberta_{ano}.zip")
            if not bruto:
                continue
            with zipfile.ZipFile(io.BytesIO(bruto)) as z:
                for r in fx._csv(z, f"{tipo}_cia_aberta_{ano}.csv"):
                    c = fx._so_digitos(r.get("CNPJ_CIA"))
                    if c not in cnpjs:
                        continue
                    ch, v = (tipo, r["DT_REFER"]), int(r["VERSAO"])
                    if ch not in emp[c] or v > emp[c][ch]["versao"]:            # reapresentação: só a maior versão, inteira
                        emp[c][ch] = {"versao": v, "link": r.get("LINK_DOC", "").replace("http://", "https://"),
                                      "recebido": r.get("DT_RECEB", ""), "nome": r.get("DENOM_CIA", ""), "linhas": {}}
                for base in ("con", "ind"):
                    for r in fx._csv(z, f"_DRE_{base}_{ano}.csv"):
                        doc = emp.get(fx._so_digitos(r.get("CNPJ_CIA")), {}).get((tipo, r["DT_REFER"]))
                        if doc is None or int(r["VERSAO"]) != doc["versao"]:
                            continue
                        quando = "antes" if "PEN" in r["ORDEM_EXERC"].upper() else "atual"
                        doc["linhas"][(base, quando, r["DT_INI_EXERC"], r["DT_FIM_EXERC"], r["CD_CONTA"])] = (r["DS_CONTA"].lower(), fx._valor(r))
    return emp


def _periodo(doc: dict, quando: str, meses: int) -> dict[str, dict[str, tuple]]:
    """{"con": {conta: (descrição, valor)}, "ind": {...}} do período com essa duração (3, 9 ou 12 meses)."""
    saida: dict[str, dict] = {"con": {}, "ind": {}}
    for (base, q, ini, fim, conta), linha in doc["linhas"].items():
        dias = (dt.date.fromisoformat(fim) - dt.date.fromisoformat(ini)).days
        if q == quando and abs(dias - meses * 30.4) <= 12:
            saida[base][conta] = (*linha, fim)
    return saida


def _tem_descontinuada(p: dict) -> bool:
    return any("operações descontinuadas" in d and c.count(".") == 1 and v for b in p.values() for c, (d, v, _) in b.items())


def _numeros(p: dict, continuas: bool = False) -> dict:
    """Lucro da controladora, receita e fim do período. Sem lucro: `Fora`. `continuas`: desconta a operação descontinuada."""
    base = "con" if p["con"] else "ind"
    contas = p[base]
    fora_da_conta = {b: sum(v for c, (d, v, _) in p[b].items() if "operações descontinuadas" in d and c.count(".") == 1) for b in ("con", "ind")}
    if fora_da_conta[base] and not continuas:
        raise fx.Fora("tem operações descontinuadas")
    if abs(fora_da_conta[base]) > 5e6 and not fora_da_conta["ind"]:
        raise fx.Fora("operações descontinuadas: o balanço individual não separa a parte da controladora")
    ordem = lambda c: [int(x) for x in c.split(".")]                              # noqa: E731
    consolidado = False
    individual = next((v for c, (d, v, _) in p["ind"].items() if RE_PERIODO.fullmatch(d) and c.count(".") == 1), None)
    if base == "con":
        # algumas empresas repetem a linha (operações continuadas e total): vale a última preenchida, a do total
        lucros = [v for c, (d, v, _) in sorted(contas.items(), key=lambda x: ordem(x[0])) if RE_CONTROLADORA.search(d) and v]
        lucro = lucros[-1] if lucros else individual
        minoria = [v for d, v, _ in contas.values() if RE_MINORIA.search(d)]
        if not lucro and not p["ind"] and minoria and not any(minoria):
            lucro = next((v for d, v, _ in contas.values() if RE_CONSOLIDADO.fullmatch(d)), None)
            consolidado = lucro is not None
    else:
        lucro = individual
    if not lucro:
        raise fx.Fora("lucro do trimestre não encontrado nas tabelas da CVM")
    receita = contas.get("3.01")
    antes_imposto = next((v for c, (d, v, _) in contas.items() if RE_ANTES_IMPOSTO.search(d) and c.count(".") == 1 and v), None)
    return {"lucro": lucro - (fora_da_conta["ind"] if fora_da_conta[base] else 0.0), "receita": receita[1] if receita and receita[1] > 0 else None, "antes_imposto": antes_imposto,
            "consolidado": consolidado, "banco_ifrs": base == "con" and bool(receita) and "intermedia" in receita[0], "fim": next(iter(contas.values()))[2]}


def _antes_imposto_lucro(doc: dict, quando: str, meses: int) -> tuple[float, float, float] | None:
    """(antes do imposto, imposto, lucro consolidado) do período, só se as três linhas existem e a conta fecha (até R$ 5 mil, arredondamento)."""
    contas = [(d, v) for c, (d, v, _) in _periodo(doc, quando, meses)["con"].items() if c.count(".") == 1]
    linha = lambda ok: next((v for d, v in contas if ok(d) and v), None)          # noqa: E731
    antes, imposto = linha(RE_ANTES_IMPOSTO.search), linha(RE_IMPOSTO.fullmatch)
    lucro = linha(lambda d: "consolidado do per" in d)
    if antes is None or imposto is None or lucro is None or abs(antes + imposto - lucro) > 5000:
        return None
    return antes, imposto, lucro


def doze_meses(docs: dict) -> dict | None:
    """{"antes_imposto", "imposto", "lucro", "fim", "urls"} dos 12 meses até o último balanço, ou None se faltar um dos documentos. O acumulado
    do ano anterior sai do ITR do próprio ano anterior, a mesma base da DFP que o contém."""
    (tipo, fim), doc = max(docs.items(), key=lambda x: x[0][1])
    f = dt.date.fromisoformat(fim)
    if tipo == "dfp":
        partes = [(1, doc, 12)]
    else:
        dfp, ano_antes = docs.get(("dfp", f"{f.year - 1}-12-31")), docs.get(("itr", f"{f.year - 1}{fim[4:]}"))
        if not dfp or not ano_antes or f.month not in (3, 6, 9):
            return None
        partes = [(1, dfp, 12), (-1, ano_antes, f.month), (1, doc, f.month)]
    numeros = [(sinal, _antes_imposto_lucro(d, "atual", meses)) for sinal, d, meses in partes]
    if any(n is None for _, n in numeros) or not all(d["link"] for _, d, _ in partes):
        return None
    antes, imposto, lucro = (sum(sinal * n[i] for sinal, n in numeros) for i in range(3))
    return {"antes_imposto": antes, "imposto": imposto, "lucro": lucro, "fim": f"{fim[8:10]}/{fim[5:7]}/{fim[:4]}", "urls": [d["link"] for _, d, _ in partes]}


def imposto_a_favor(ticker: str, tabela: dict | None = None, hoje: dt.date | None = None) -> dict | None:
    """Banco em que boa parte do lucro de 12 meses veio de imposto a favor: {"valor", "parte" (%), "antes", "lucro", "fim", "url", "origem"}; senão None."""
    r = (ler() if tabela is None else tabela).get(ticker.upper().removesuffix(".SA")) or {}
    d = r.get("doze_meses")
    if not d or d["fim"] != r.get("fim") or d["imposto"] <= 0 or d["lucro"] <= 0 or not all(u.startswith("https://www.rad.cvm.gov.br/") for u in d["urls"]):
        return None
    if ((hoje or dt.date.today()) - dt.datetime.strptime(d["fim"], "%d/%m/%Y").date()).days > fx.IDADE_MAX:
        return None
    parte = round(d["imposto"] / d["lucro"] * 100)
    return {"valor": d["imposto"], "parte": parte, "antes": d["antes_imposto"], "lucro": d["lucro"], "fim": d["fim"], "url": d["urls"][-1],
            "origem": origem_do_imposto(ticker, d["fim"])} if parte >= PARTE_IMPOSTO else None


def origem_do_imposto(ticker: str, fim: str, tabela: dict | None = None) -> dict | None:
    """De onde vem o imposto a favor, lido à mão na nota de tributos do balanço (`origem_imposto.json`: texto, fonte, página e link oficial).
    Só vale para o balanço `fim`: com um novo, some até alguém ler a nota nova."""
    o = (ler(ARQ.parent / "origem_imposto.json") if tabela is None else tabela).get(ticker.upper().removesuffix(".SA")) or {}
    oficial = ("https://www.rad.cvm.gov.br/", "https://filemanager-cdn.mziq.com/published/", "https://api.mziq.com/mzfilemanager/")
    ok = o.get("fim") == fim and o.get("texto") and o.get("fonte") and o.get("pagina") and (o.get("link") or "").startswith(oficial)
    return {k: o[k] for k in ("texto", "fonte", "pagina", "link")} if ok else None


def montar(docs: dict, hoje: dt.date, continuas: bool = False) -> dict:
    """Entrada de trimestre_br.json a partir dos documentos de uma empresa."""
    if not docs:
        raise fx.Fora("sem ITR nem DFP nas tabelas da CVM")
    (tipo, fim), doc = max(docs.items(), key=lambda x: x[0][1])
    if (hoje - dt.date.fromisoformat(fim)).days > fx.IDADE_MAX:
        raise fx.Fora(f"último balanço na CVM é de {fim}")
    if not doc["link"]:
        raise fx.Fora("falta o link do documento")
    if tipo == "itr" and not _tem_descontinuada(_periodo(doc, "atual", 3)):
        continuas = True                        # negócio que já saiu: só a coluna do ano anterior ainda o separa, e lá ele não entra
    numeros = {}
    for quando in ("atual", "antes"):
        if tipo == "itr":
            numeros[quando] = _numeros(_periodo(doc, quando, 3), continuas)
            continue
        ano = _numeros(_periodo(doc, quando, 12))
        nove = [d for (t, f), d in docs.items() if t == "itr" and 80 <= (dt.date.fromisoformat(fim) - dt.date.fromisoformat(f)).days <= 100]
        if not nove:
            raise fx.Fora("4º trimestre: falta o ITR de 9 meses")
        n9 = _numeros(_periodo(nove[0], quando, 9))
        numeros[quando] = {"lucro": ano["lucro"] - n9["lucro"], "fim": ano["fim"],
                           "receita": ano["receita"] - n9["receita"] if ano["receita"] and n9["receita"] else None,
                           "antes_imposto": ano["antes_imposto"] - n9["antes_imposto"] if ano["antes_imposto"] and n9["antes_imposto"] else None}
    a, b = numeros["atual"], numeros["antes"]
    individual = {}
    if tipo == "itr" and (a["receita"] is None) != (b["receita"] is None):
        ri, rj = (_periodo(doc, q, 3)["ind"].get("3.01", ("", 0))[1] for q in ("atual", "antes"))
        if ri > 0 and rj > 0:
            individual = {"receita_individual": ri, "receita_individual_antes": rj}
    if a["antes_imposto"] is not None and b["antes_imposto"] is not None:
        individual.update(antes_imposto=a["antes_imposto"], antes_imposto_antes=b["antes_imposto"])
    if a["fim"] != fim or not 360 <= (dt.date.fromisoformat(a["fim"]) - dt.date.fromisoformat(b["fim"])).days <= 370:
        raise fx.Fora("os dois trimestres não são o mesmo período com um ano de diferença")
    marca = _numeros(_periodo(doc, "atual", 3 if tipo == "itr" else 12), continuas)
    saiu = continuas and tipo == "itr" and any(_tem_descontinuada(_periodo(doc, q, 3)) for q in ("atual", "antes"))
    br = lambda iso: f"{iso[8:10]}/{iso[5:7]}/{iso[:4]}"                          # noqa: E731
    if marca["banco_ifrs"] and (ano12 := doze_meses(docs)):
        individual["doze_meses"] = ano12
    return {"periodo": br(a["fim"]), "fim": br(a["fim"]), "lucro": a["lucro"], "receita": a["receita"],
            "fim_antes": br(b["fim"]), "lucro_antes": b["lucro"], "receita_antes": b["receita"],
            "fonte": f"CVM, {tipo.upper()} de {br(fim)}" + (" menos o ITR de 9 meses" if tipo == "dfp" else "")
            + (" (consolidado em IFRS)" if marca["banco_ifrs"] else " (lucro consolidado)" if marca["consolidado"] else " (operações que continuam)" if saiu else "")
            + (" (receita do balanço individual)" if "receita_individual" in individual else ""), **individual,
            "url": doc["link"], "source_date": doc["recebido"], "last_updated": hoje.isoformat(), "updated_by": "utils/trimestre_cvm.py"}


def ler(arquivo: Path = ARQ) -> dict:
    try:
        return json.loads(arquivo.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def lucro_limpo(ticker: str, r: dict, avisos: dict | None = None) -> dict | None:
    """Lucro do trimestre antes do imposto e sem os itens pontuais, contra o de um ano antes (28/12/2026, pedido do usuário: "checar no lucro se
    não tem nada embutido como crédito tributário"). Os itens são os de `avisos_lucro.json` com `no_trimestre`: valor antes do imposto dentro
    DESTE trimestre (`valor`) e, quando a empresa informa, do de um ano antes (`valor_antes`; perda é negativa), com fonte, link e página.
    {"pct" (None sobre prejuízo), "atual", "antes", "fora": ["R$ 1,55 bi de créditos fiscais"]}, ou None sem o lucro antes do imposto."""
    if r.get("antes_imposto") is None or r.get("antes_imposto_antes") is None:
        return None
    if avisos is None:
        avisos = ler(ARQ.parent / "avisos_lucro.json")
    itens = [a for a in avisos.get(ticker, []) if a.get("no_trimestre") and a.get("trimestre") == r["fim"]
             and a.get("fonte") and a.get("pagina") and (a.get("link") or "").startswith("https://www.rad.cvm.gov.br/")]
    atual = r["antes_imposto"] - sum(a["valor"] for a in itens)
    antes = r["antes_imposto_antes"] - sum(a.get("valor_antes") or 0 for a in itens)
    return {"pct": round((atual / antes - 1) * 100, 2) if antes > 0 else None, "atual": atual, "antes": antes, "fora": [a["no_trimestre"] for a in itens]}


def sem_explicacao(ticker: str, r: dict, avisos: dict | None = None) -> int | None:
    """Parte (%) do lucro antes do imposto que a alta da receita não explica: o que passa do lucro com a mesma margem de um ano antes. Só de
    `CONFERIR` para cima e enquanto ninguém registrou o trimestre em `avisos_lucro.json`; senão None. É um alerta para ler o balanço, não prova
    de ganho pontual (28/12/2026, 3T26: apontou 6 das 7 ações que passavam e tinham item já conhecido, mais a AURA33; escapou a VIVT3, de item
    menor). Fora: banco (a receita dele não mede as vendas) e quem a receita já reprova."""
    receitas = (r["receita_individual"], r["receita_individual_antes"]) if r.get("receita_individual_antes") else (r.get("receita"), r.get("receita_antes"))
    atual, antes = r.get("antes_imposto"), r.get("antes_imposto_antes")
    if not all(receitas) or antes is None or not atual or atual <= 0 or "IFRS" in r["fonte"] or receitas[0] < receitas[1] * (1 + RECEITA_MINIMA / 100):
        return None
    if avisos is None:
        avisos = ler(ARQ.parent / "avisos_lucro.json")
    if any(a.get("trimestre") == r["fim"] for a in avisos.get(ticker, [])):
        return None
    parte = (atual - antes * receitas[0] / receitas[1]) / atual * 100
    return round(parte) if parte >= CONFERIR else None


def para_tela(ticker: str, hoje: dt.date | None = None, tabela: dict | None = None) -> dict:
    """Campos do Crescimento (`tela.modos.trimestre_oficial`) para a B3, ou {} sem registro atual. Base zero ou negativa não
    tem %: fica o motivo."""
    r = (ler() if tabela is None else tabela).get(ticker.upper().removesuffix(".SA"))
    if not r or ((hoje or dt.date.today()) - dt.datetime.strptime(r["fim"], "%d/%m/%Y").date()).days > fx.IDADE_MAX:
        return {}
    rec, rec_antes = (r["receita_individual"], r["receita_individual_antes"]) if r.get("receita_individual_antes") else (r["receita"], r["receita_antes"])
    var = lambda n, a: round((n / a - 1) * 100, 2) if n is not None and a and a > 0 else None      # noqa: E731
    return {"lucroTrimestre": var(r["lucro"], r["lucro_antes"]), "receitaTrimestre": var(rec, rec_antes),
            "trimestreFim": r["fim"], "trimestreAntes": r["fim_antes"], "trimestreFonte": r["fonte"], "trimestreUrl": r["url"],
            "trimestreRotulo": "Lucro no trimestre", "lucroLimpo": lucro_limpo(ticker.upper().removesuffix(".SA"), r),
            "lucroConferir": sem_explicacao(ticker.upper().removesuffix(".SA"), r), "trimestrePrejuizo": r["lucro"] < 0,
            "saiuDePrejuizo": r["lucro_antes"] < 0 < r["lucro"],
            "trimestreMotivo": "prejuízo no mesmo trimestre do ano anterior" if r["lucro_antes"] <= 0 else
                               "a empresa não informa receita na CVM" if rec is None or rec_antes is None else ""}


def atualizar(tickers: list[str], hoje: dt.date, tabela: dict, *, baixar=fx._baixar) -> tuple[dict, dict]:
    """(tabela nova, relatório). Quem falha fica com o que já estava salvo."""
    tickers = list(dict.fromkeys([*tickers, *CODIGOS_NOVOS]))
    cnpjs = {**fx.cnpj_por_ticker(hoje, baixar=baixar), **{t: c for t, (c, _) in EMPRESAS_SEM_CODIGO.items()}}
    fora = {t: "código não encontrado no cadastro da CVM (FCA)" for t in tickers if not cnpjs.get(t)}
    fila = [t for t in tickers if t not in fora]
    emp = ler_tabelas({cnpjs[t] for t in fila}, hoje, baixar=baixar) if fila else {}
    nova, gravados = dict(tabela), []
    sem_data = lambda r: {k: v for k, v in (r or {}).items() if k != "last_updated"}      # noqa: E731
    for t in fila:
        docs = emp.get(cnpjs[t], {})
        try:
            if t in EMPRESAS_SEM_CODIGO and not all(d["nome"].upper().startswith(EMPRESAS_SEM_CODIGO[t][1]) for d in docs.values()):
                raise fx.Fora("o nome da empresa na CVM não é o esperado para este ticker")
            reg = montar(docs, hoje, t in fx.CONTINUAS)
        except fx.Fora as e:
            fora[t] = str(e)
            continue
        if sem_data(tabela.get(t)) != sem_data(reg):
            nova[t] = reg
            gravados.append(t)
    return nova, {"gravados": gravados, "fora": fora}


def gravar(tabela: dict, arquivo: Path = ARQ) -> None:
    arquivo.write_text(json.dumps(tabela, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def relatorio(rel: dict, tabela: dict) -> str:
    n = lambda v: "sem dado" if v is None else f"{v / 1e6:,.0f}".replace(",", ".")          # noqa: E731
    linhas = ["", f"## Trimestre x mesmo trimestre do ano anterior (CVM): {len(rel['gravados'])} novos ou atualizados", ""]
    if rel["gravados"]:
        linhas += ["| Ticker | Trimestre | Lucro (R$ mi) | Um ano antes | Receita (R$ mi) | Um ano antes | Documento |", "|---|---|---|---|---|---|---|"]
    for t in rel["gravados"]:
        r = tabela[t]
        linhas.append(f"| {t} | {r['fim']} | {n(r['lucro'])} | {n(r['lucro_antes'])} | {n(r['receita'])} | {n(r['receita_antes'])} | [CVM]({r['url']}) |")
    if conferir := {t: p for t in sorted(tabela) if (p := sem_explicacao(t, tabela[t]))}:
        linhas += ["", "**Conferir no balanço antes do merge (o lucro subiu bem mais que a receita; há ganho ou perda pontual em um dos dois anos?):**", ""]
        linhas += [f"- {t}: {p}% do lucro antes do imposto a receita não explica ([CVM]({tabela[t]['url']}))" for t, p in conferir.items()]
        linhas += ["", "Achado o motivo, ele entra em `utils/avisos_lucro.json` com fonte e página, e a ação sai desta lista."]
    if rel["fora"]:
        linhas += ["", "**Sem o trimestre (nada inventado):**", ""] + [f"- {t}: {m}" for t, m in sorted(rel["fora"].items())]
    return "\n".join(linhas) + "\n"
