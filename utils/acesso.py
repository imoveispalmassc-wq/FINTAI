"""Entrada do app (29/12/2026, pedido do usuário): quem abre o link escolhe FINTAI Beta (cadastro, 30 dias) ou FINTAI PRO (código).

O cadastro e os códigos ficam numa tabela privada do n8n, nunca neste repositório, que é público. O app só conversa com ela pelo endereço
do Secret CADASTRO_URL. Sem o Secret não existe entrada: o app abre direto, como antes.

O aparelho guarda um passe assinado ("plano|validade|assinatura"); a assinatura sai do próprio Secret, então não dá para escrever um passe
à mão. Nome e e-mail nunca vão para o cookie, para o log nem para a tela.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import re

import requests

COOKIE = "fintai_acesso"
PLANOS = ("beta", "pro")
DIAS_PRO = 365           # validade do passe no aparelho; depois pede o código de novo
MAX_TENTATIVAS = 5       # códigos errados por visita
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s.]{2,}")


def endereco(secrets) -> str | None:
    """CADASTRO_URL, só com https. Sem ele (ou sem Secrets), None."""
    try:
        url = (secrets.get("CADASTRO_URL") or "").strip()
    except Exception:  # noqa: BLE001 - sem arquivo de Secrets o app abre como sempre
        return None
    return url if url.startswith("https://") else None


def _assinar(texto: str, chave: str) -> str:
    return hmac.new(chave.encode(), texto.encode(), hashlib.sha256).hexdigest()[:32]


def passe(plano: str, ate: dt.date, chave: str) -> str:
    texto = f"{plano}|{ate:%Y-%m-%d}"
    return f"{texto}|{_assinar(texto, chave)}"


def ler_passe(valor: str | None, chave: str, hoje: dt.date) -> dict | None:
    """{"plano", "ate", "vencido"} de um passe com a assinatura certa; qualquer outra coisa, None."""
    partes = str(valor or "").split("|")
    if len(partes) != 3 or partes[0] not in PLANOS:
        return None
    if not hmac.compare_digest(partes[2].encode(), _assinar("|".join(partes[:2]), chave).encode()):
        return None
    try:
        ate = dt.date.fromisoformat(partes[1])
    except ValueError:
        return None
    return {"plano": partes[0], "ate": ate, "vencido": hoje > ate}


def conferir_cadastro(nome: str, email: str, aceite: bool) -> str | None:
    """O que falta preencher, ou None."""
    if len(nome.strip()) < 2:
        return "Escreva o seu nome."
    if not _EMAIL.fullmatch(email.strip()) or len(email.strip()) > 120:
        return "Confira o e-mail."
    return None if aceite else "Marque a caixa para continuar."


def _pedir(url: str, corpo: dict) -> dict | None:
    """Resposta do n8n, ou None se ele não respondeu direito. O erro nunca leva dado da pessoa nem o endereço."""
    try:
        r = requests.post(url, json=corpo, timeout=15)
        dados = r.json() if r.status_code == 200 else None
    except (requests.RequestException, ValueError):
        return None
    return dados if isinstance(dados, dict) and isinstance(dados.get("ok"), bool) else None


def cadastrar(url: str, nome: str, email: str, hoje: dt.date) -> dict:
    """{"estado": "ok" | "vencido" | "fora", "ate", "novo"}. O prazo é o da tabela: o mesmo e-mail não ganha outros 30 dias."""
    r = _pedir(url, {"acao": "beta", "nome": nome.strip()[:80], "email": email.strip().lower(), "aceite": True})
    try:
        ate = dt.date.fromisoformat(str(r["ate"])[:10])
    except (TypeError, KeyError, ValueError):
        return {"estado": "fora"}
    return {"estado": "vencido" if hoje > ate else "ok", "ate": ate, "novo": r.get("novo") is True}


def entrar_com_codigo(url: str, codigo: str) -> str:
    """"ok", "errado" ou "fora" (o n8n não respondeu: nunca vira "código errado")."""
    r = _pedir(url, {"acao": "pro", "codigo": codigo.strip().upper()[:60]})
    return "fora" if r is None else "ok" if r["ok"] else "errado"
