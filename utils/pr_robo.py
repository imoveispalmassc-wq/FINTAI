"""PR dos robôs que antes gravavam direto na main (guidance, fila de tickers, lista da biblioteca) - 23/12/2026.

O PR pode ficar dias esperando, e o robô roda de novo nesse meio-tempo. Para nada se perder:
  1. `trazer`, ANTES do robô: junta à main o que já está no PR aberto, e o robô trabalha em cima disso.
  2. `abrir`, DEPOIS do robô: recria o ramo a partir da main atual com o pendente + o novo e abre/atualiza o PR.
PR fechado sem merge = recusado: o que estava nele não volta. Nada aqui escreve na main nem mergeia.

A junção é por ticker. Se a main e o robô mudaram o MESMO registro, vale o da main (já aprovado); registros nunca
são misturados campo a campo, para não juntar número de um documento com a fonte de outro.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RAIZ = Path(__file__).parent.parent
AUSENTE = object()


# ------------------------------------------------------------ junção (sem rede)
def _tabela(x) -> bool:
    """Tabela (ticker -> registro, ou ano -> registro): só tem dicionário dentro. Registro com número não é."""
    return isinstance(x, dict) and all(isinstance(v, dict) for v in x.values())


def juntar(base, main, novo):
    """Aplica em `main` o que `novo` mudou em relação a `base`."""
    if novo == base or novo == main:
        return main
    if main == base:
        return novo
    if _tabela(main) and _tabela(novo):
        base = base if _tabela(base) else {}
        out = {}
        for k in [*main, *(k for k in novo if k not in main)]:
            b, m, n = base.get(k, AUSENTE), main.get(k, AUSENTE), novo.get(k, AUSENTE)
            v = juntar(b, m, n)
            if v is not AUSENTE:
                out[k] = v
        return dict(sorted(out.items())) if list(main) == sorted(main) else out
    if isinstance(main, list) and isinstance(novo, list):
        base = base if isinstance(base, list) else []
        saiu = [i for i in base if i not in novo]
        return [i for i in main if i not in saiu] + [i for i in novo if i not in base and i not in main]
    return main


MARCACOES = ("last_updated", "updated_by", "source_date", "correcao")     # quem conferiu e quando: nunca somem


def releitura(salvo: dict, novo: dict) -> bool:
    """`novo` é só a releitura do que já está salvo: fora a hora da consulta, tudo igual. Num registro com marcação de
    revisão, o robô relê o mesmo documento sem as marcações e às vezes com outro recorte do trecho: também é releitura,
    e vale o registro conferido."""
    fora = {"atualizado_em"}
    if any(c in salvo and c not in novo for c in MARCACOES):
        fora |= {"trecho", *MARCACOES}
    limpo = lambda r: {c: v for c, v in r.items() if c not in fora}  # noqa: E731
    return limpo(salvo) == limpo(novo)


def sem_so_hora(ref, novo):
    """Registro que é só releitura volta a ser o de `ref`: o robô relê os mesmos documentos todo dia, e isso sozinho
    abriria um PR por dia sem nenhum dado novo (ou apagaria a marcação de quem conferiu, caso MU de 25/12/2026)."""
    if not (_tabela(ref) and _tabela(novo)):
        return novo
    return {k: ref[k] if k in ref and releitura(ref[k], v) else v for k, v in novo.items()}


# ------------------------------------------------------------ git e gh
def _rodar(*cmd: str, cwd: Path | None = None) -> str:
    r = subprocess.run(cmd, cwd=cwd or RAIZ, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"{' '.join(cmd[:4])}: {r.stderr.strip()[-400:]}")
    return r.stdout


def _tentar(*cmd: str, vezes: int = 3) -> str:
    """Só leitura (fetch, consulta do PR): uma falha passageira do GitHub não pode parar o robô."""
    for i in range(vezes):
        try:
            return _rodar(*cmd)
        except RuntimeError:
            if i == vezes - 1:
                raise
            time.sleep(5)
    raise AssertionError


def _ler(ref: str, arq: str):
    """Conteúdo do arquivo num commit; vazio se ainda não existia ali."""
    if not _rodar("git", "ls-tree", ref, "--", arq).strip():
        return AUSENTE
    return json.loads(_rodar("git", "show", f"{ref}:{arq}"))


def _pr_aberto(ramo: str) -> int | None:
    # só ramo deste repositório: um fork pode abrir PR com o mesmo nome de ramo
    prs = json.loads(_tentar("gh", "pr", "list", "--head", ramo, "--base", "main", "--state", "open",
                             "--json", "number,isCrossRepository"))
    return next((p["number"] for p in prs if not p["isCrossRepository"]), None)


def _gravar(caminho: Path, dado) -> None:
    caminho.write_text(json.dumps(dado, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def trazer(ramo: str, arquivos: list[str]) -> bool:
    """Põe na pasta de trabalho a main + o que espera no PR aberto. Sem PR aberto, não muda nada."""
    if _pr_aberto(ramo) is None:
        print(f"Nada esperando em {ramo}.")
        return False
    _tentar("git", "fetch", "origin", "main", f"+refs/heads/{ramo}:refs/remotes/origin/{ramo}")
    base = _rodar("git", "merge-base", "HEAD", f"origin/{ramo}").strip()
    juntos = {a: juntar(_ler(base, a), _ler("HEAD", a), _ler(f"origin/{ramo}", a)) for a in arquivos}
    for a, d in juntos.items():
        if d is not AUSENTE and d != _ler("HEAD", a):
            _gravar(RAIZ / a, d)
    print(f"Trouxe o que esperava em {ramo}.")
    return True


def abrir(ramo: str, titulo: str, arquivos: list[str], extra: str = "", hoje: dt.date | None = None, *,
          rascunho: bool = False) -> str:
    """Devolve "sem mudança", "igual" (o PR aberto já tem tudo), "aberto" ou "atualizado"."""
    _tentar("git", "fetch", "origin", "main")
    antes = {a: _ler("origin/main", a) for a in arquivos}
    depois = {}
    for a in arquivos:
        p = RAIZ / a
        novo = json.loads(p.read_text(encoding="utf-8")) if p.exists() else AUSENTE
        depois[a] = sem_so_hora(antes[a], juntar(_ler("HEAD", a), antes[a], novo))
    mudou = [a for a in arquivos if depois[a] is not AUSENTE and depois[a] != antes[a]]
    if not mudou:
        print("Sem mudança: nenhum PR.")
        return "sem mudança"
    pr = _pr_aberto(ramo)
    if pr is not None:
        _tentar("git", "fetch", "origin", f"+refs/heads/{ramo}:refs/remotes/origin/{ramo}")
        base = _rodar("git", "merge-base", "origin/main", f"origin/{ramo}").strip()
        depois = {a: sem_so_hora(_ler(f"origin/{ramo}", a), d) for a, d in depois.items()}
        if all(_ler(f"origin/{ramo}", a) == depois[a] and _ler(base, a) == antes[a] for a in arquivos):
            print(f"O PR {pr} já tem tudo: nada novo.")
            return "igual"
    hoje = hoje or dt.date.today()
    titulo = f"{titulo}: revisar ({hoje:%d/%m/%Y})"
    with tempfile.TemporaryDirectory() as tmp:
        wt, corpo = Path(tmp) / "wt", Path(tmp) / "corpo.md"
        corpo.write_text(texto_pr({a: (antes[a], depois[a]) for a in mudou}, extra), encoding="utf-8")
        _rodar("git", "worktree", "add", "--detach", str(wt), "origin/main")
        try:
            for a in mudou:
                _gravar(wt / a, depois[a])
            _rodar("git", "add", *mudou, cwd=wt)
            _rodar("git", "-c", "user.name=github-actions[bot]",
                   "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                   "commit", "-m", titulo, cwd=wt)
            _rodar("git", "push", "--force", "origin", f"HEAD:refs/heads/{ramo}", cwd=wt)
        finally:
            _rodar("git", "worktree", "remove", "--force", str(wt))
        if pr is None:
            print(_rodar("gh", "pr", "create", "--base", "main", "--head", ramo, "--title", titulo,
                         "--body-file", str(corpo), *(["--draft"] if rascunho else [])).strip())
            return "aberto"
        _rodar("gh", "pr", "edit", str(pr), "--title", titulo, "--body-file", str(corpo))
        print(f"PR {pr} atualizado.")
        return "atualizado"


# ------------------------------------------------------------ texto do PR
def _txt(v, n: int = 90) -> str:
    """Trecho de documento de terceiros: uma linha, sem quebrar a tabela nem notificar ninguém."""
    s = " ".join(("vazio" if v is None else str(v)).split()).replace("|", "/").replace("@", "(a)").replace("`", "'")
    return s if len(s) <= n else s[:n - 1] + "…"


def _linhas(antes, depois, prefixo: str = "") -> list[tuple[str, str, str]]:
    """(ticker, o que mudou, link) de cada registro novo, alterado ou retirado."""
    if isinstance(depois, list):
        antes = antes if isinstance(antes, list) else []
        novos = [i for i in depois if i not in antes]
        out = [(i.get("ticker", "?"), f"{i.get('decisao', 'registro')}: {_txt(i.get('faixa'))}", i.get("url") or "")
               if isinstance(i, dict) else (str(i), "entra na lista", "") for i in novos]
        return out + [(i.get("ticker", "?") if isinstance(i, dict) else str(i), "sai da lista", "")
                      for i in antes if i not in depois]
    antes = antes if isinstance(antes, dict) else {}
    out = []
    for k in [*depois, *(k for k in antes if k not in depois)]:
        a, d, nome = antes.get(k), depois.get(k), f"{prefixo}{k}"
        if a == d:
            continue
        if k not in depois:
            out.append((nome, "sai da lista", ""))
        elif isinstance(d, dict) and d and _tabela(d):
            out += _linhas(a, d, f"{nome} ")
        elif isinstance(d, dict):
            a = a if isinstance(a, dict) else {}
            campos = [c for c in [*d, *(c for c in a if c not in d)] if a.get(c) != d.get(c)
                      and c not in ("url", "link", "trecho", "travas", "documento")]
            txt = "; ".join(f"{c}: {_txt(a[c])} → {_txt(d.get(c))}" if c in a else f"{c}: {_txt(d[c])}"
                            for c in campos if c in a or d.get(c) is not None)
            out.append((nome, txt or "só link ou trecho", d.get("url") or d.get("link") or ""))
        else:
            out.append((nome, _txt(d), ""))
    return out


def texto_pr(mudancas: dict, extra: str = "") -> str:
    partes, tickers, com_link = [], set(), 0
    for arq, (antes, depois) in mudancas.items():
        linhas = _linhas(None if antes is AUSENTE else antes, depois)
        tickers |= {t.split()[0] for t, _, _ in linhas}
        com_link += sum(1 for *_, u in linhas if u)
        partes += [f"### `{arq}`", "", "| Ticker | O que mudou | Fonte |", "|---|---|---|",
                   *(f"| {_txt(t)} | {m} | {f'[documento]({u})' if u.startswith('https://') else 'sem link'} |"
                     for t, m, u in linhas[:60])]
        partes += [f"\nMais {len(linhas) - 60} no diff."] if len(linhas) > 60 else []
        partes.append("")
    if extra.strip():
        partes += [extra.strip(), ""]
    return "\n".join([
        "O robô não grava mais direto na `main`: isto só vale no app depois do merge. Fechar sem merge descarta. "
        "Enquanto este PR estiver aberto, cada rodada soma o que achar de novo.", "", *partes, "**Relatório**",
        f"- Mudou: {len(tickers)} ticker(s): {', '.join(sorted(tickers)[:40])}",
        f"- Fonte+link+página: {com_link} registro(s) com link do documento oficial na tabela; os demais são lista ou aviso",
        "- Não mudou: nenhum outro ticker ou arquivo",
        "- Testes: ver os checks deste PR",
        "- Conflito: ver o indicador do GitHub neste PR", ""])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    for nome in ("trazer", "abrir"):
        s = sub.add_parser(nome)
        s.add_argument("--ramo", required=True)
        s.add_argument("arquivos", nargs="+")
        if nome == "abrir":
            s.add_argument("--titulo", required=True)
            s.add_argument("--extra", default=None, help="arquivo com texto a mais para o corpo do PR (opcional)")
            s.add_argument("--rascunho", action="store_true", help="PR novo nasce em rascunho")
    a = p.parse_args(argv)
    if a.cmd == "trazer":
        trazer(a.ramo, a.arquivos)
    else:
        extra = Path(a.extra).read_text(encoding="utf-8") if a.extra and Path(a.extra).exists() else ""
        abrir(a.ramo, a.titulo, a.arquivos, extra, rascunho=a.rascunho)
    return 0


if __name__ == "__main__":
    sys.exit(main())
