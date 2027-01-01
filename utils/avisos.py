"""Avisos por e-mail da Minha lista (30/12/2026, pedido do usuário): um resumo por dia útil, só com documento novo das ações da pessoa.

Nascem ligados no cadastro do Beta, que diz isso antes do aceite (01/01/2027, pedido do usuário); todo e-mail traz "Cancelar os avisos".
Quem cancelou não é religado por um cadastro novo, só pela janela "Avisos". E-mail e lista ficam só na tabela privada do n8n (fluxo do
endereço do cadastro com "-avisos" no fim). O aparelho guarda um código sorteado, nunca o e-mail.
"""
from __future__ import annotations

import functools
import hashlib
import json
import re
from pathlib import Path

import utils.acesso

COOKIE = "fintai_avisos"
_CODIGO = re.compile(r"[0-9a-f]{32}")
# Dos EUA, o robô 23 do n8n resume as empresas de empresas_codigos.json e estas, que já estavam no código dele
_MAIS_DO_ROBO = ("AAPL", "ACM", "ADM", "AMZN", "FROG", "GOOGL", "HSIC", "META", "MSFT", "NVDA", "PANW", "TGT", "TSLA", "XP")


@functools.lru_cache(maxsize=1)
def _com_documentos() -> frozenset:
    return frozenset([*json.loads(Path(__file__).with_name("empresas_codigos.json").read_text(encoding="utf-8"))["sec"], *_MAIS_DO_ROBO])


def endereco(secrets) -> str | None:
    url = utils.acesso.endereco(secrets)
    return url and url.rstrip("/") + "-avisos"


def _marca(lista: list[str]) -> str:
    return hashlib.md5(",".join(sorted(lista)).encode()).hexdigest()[:8]      # noqa: S324 - só diz se a lista mudou


def cartao(codigo: str, lista: list[str]) -> str:
    """O que fica no aparelho: o código e a marca da última lista enviada."""
    return f"{codigo}|{_marca(lista)}"


def ler_cartao(valor: str | None) -> tuple[str, str] | None:
    codigo, _, marca = str(valor or "").partition("|")
    return (codigo, marca) if _CODIGO.fullmatch(codigo) else None


def mudou(valor: str | None, lista: list[str]) -> bool:
    lido = ler_cartao(valor)
    return bool(lido and lista and lido[1] != _marca(lista))


def so_datas(lista: list[str]) -> str | None:
    """O que os avisos ainda não trazem das ações de fora. None: a lista só tem ações da B3."""
    fora = [t for t in lista if not t.endswith(".SA")]
    sem = [t for t in fora if "." not in t and t not in _com_documentos()]
    resto = f" e mais {len(sem) - 3}" if len(sem) > 3 else ""
    partes = [f"Ainda sem documentos, só com as próximas datas: {', '.join(sem[:3])}{resto}."] if sem else []
    partes += ["As da Ásia ainda não têm avisos."] if any("." in t for t in fora) else []
    return " ".join(partes) or None


def conferir(email: str, aceite: bool, lista: list[str]) -> str | None:
    """O que falta, ou None."""
    if not lista:
        return "Sua lista está vazia. Salve uma ação antes."
    if not utils.acesso.email_valido(email):
        return "Confira o e-mail."
    return None if aceite else "Marque a caixa para continuar."


def ligar(url: str, email: str, lista: list[str], app: str, cadastro: bool = False) -> str | None:
    """Devolve o código deste aparelho; None: o n8n não respondeu ou, no cadastro, a pessoa já tinha cancelado os avisos."""
    r = utils.acesso.pedir(url, {"acao": "ligar", "email": email.strip().lower(), "lista": lista, "app": app, "aceite": True, "cadastro": cadastro})
    codigo = str((r or {}).get("codigo") or "")
    return codigo if r and r["ok"] and _CODIGO.fullmatch(codigo) else None


def trocar_lista(url: str, codigo: str, lista: list[str]) -> bool:
    return bool((utils.acesso.pedir(url, {"acao": "lista", "codigo": codigo, "lista": lista}) or {}).get("ok"))


def desligar(url: str, codigo: str) -> bool:
    """O n8n apaga o e-mail e a lista."""
    return bool((utils.acesso.pedir(url, {"acao": "desligar", "codigo": codigo}) or {}).get("ok"))
