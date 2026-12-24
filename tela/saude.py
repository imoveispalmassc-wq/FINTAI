"""Quadro "Fundamentos" antes do gráfico, para empresa que não é banco brasileiro (pedido do usuário, 24/12/2026: reforçar nas
outras empresas o que o banco já tem, a inadimplência e mais 3 itens).

Antes só aparecia algo quando havia queda: sem alerta ou sem dado, a tela ficava igual. Aqui os itens aparecem sempre, cada um com
o seu estado: "ok", "queda", "neutro" ou "sem" (sem dado). Usa só o que a tela já tem (SEC, CVM e o dividendo pago do Yahoo); não
busca nem calcula número novo. Banco da B3 continua no alerta próprio (TRAVA_ALERTA.md)."""
from __future__ import annotations

NIVEIS = {0: None, 1: 1, 2: 2}        # 3 ou mais = 3 (mesmas cores da escada do banco)


def _pct(v: float) -> str:
    return f"{v:+.1f}".replace(".", ",") + "%"


def _item(nome: str, estado: str, texto: str) -> dict:
    return {"nome": nome, "estado": estado, "texto": texto}


def _lucro(p: dict) -> dict:
    lynch, nome = p.get("lynch") or {}, "Lucro no trimestre"
    dois = next((m for m in (p.get("alertaBancario") or {}).get("motivos") or [] if m.get("chave") == "lucro"), None)
    tri = lynch.get("trimestres5") or []
    if lynch.get("trimestrePrejuizo") or (tri and tri[-1]["lpa"] < 0):
        return _item(nome, "queda", "prejuízo")
    v = lynch.get("lucroTrimestre")
    if v is not None and v < 0:
        return _item(nome, "queda", f"{_pct(v)} em um ano")
    if dois:      # o último trimestre pode ter subido, mas a soma dos dois últimos caiu: vale o aviso que já existia
        return _item("Lucro, 2 trimestres", "queda", "menor que um ano antes" if dois.get("anoAnterior") else "menor que os 2 anteriores")
    if v is not None:
        return _item(nome, "ok", f"{_pct(v)} em um ano")
    if (tri and tri[0].get("anoAntes")) or lynch.get("trimestrePrejuizo") is False and "prejuízo" in (lynch.get("trimestreMotivo") or ""):
        return _item(nome, "ok", "lucro; um ano antes, prejuízo")
    return _item(nome, "sem", "sem dado oficial")


def _receita(p: dict) -> dict:
    v = (p.get("lynch") or {}).get("receitaTrimestre")
    return _item("Receita no trimestre", "sem", "sem dado oficial") if v is None else \
        _item("Receita no trimestre", "queda" if v < 0 else "ok", f"{_pct(v)} em um ano")


def _doze_meses(p: dict) -> dict:
    v = p.get("lpa")
    return _item("Lucro em 12 meses", "sem", "sem dado") if v is None else \
        _item("Lucro em 12 meses", "queda" if v <= 0 else "ok", "prejuízo" if v <= 0 else "positivo")


def _dividendo(p: dict) -> dict:
    agora, antes, nome = p.get("dividendo"), p.get("dividendo12Atras"), "Dividendo em 12 meses"
    if agora is None or antes is None:
        return _item(nome, "sem", "sem dado")
    if not agora and not antes:
        return _item(nome, "neutro", "não paga")
    if not antes:
        return _item(nome, "ok", "voltou ou começou a pagar")
    v = (agora / antes - 1) * 100
    # queda fica só como informação, sem contar: em dezembro/2025 muitas empresas anteciparam dividendo extraordinário (WEGE3: -83,7%)
    return _item(nome, "neutro" if v < -5 else "ok", f"{_pct(v)} em um ano" if abs(v) >= 0.05 else "igual a um ano antes")


def _balanco(risco: dict | None) -> list[dict]:
    """Dívida, caixa, margem e liquidez (CVM). Fora da B3 não existe registro: a linha não aparece."""
    if risco is None:
        return []
    n = len(risco.get("motivos") or [])
    if risco.get("nivel") == "cinza":
        return [_item("Dívida, caixa, margem e liquidez", "sem", "sem dado validado")]
    return [_item("Dívida, caixa, margem e liquidez", "queda" if n else "ok", f"{n} de 4 fora do padrão" if n else "no padrão da empresa")]


def prejuizo(p: dict) -> dict | None:
    """Faixa vermelha do topo, em todas as abas e para qualquer empresa (pedido do usuário, 24/12/2026). None = sem prejuízo
    conhecido; falta de dado nunca vira prejuízo nem lucro (o quadro mostra "sem dado")."""
    lynch, lpa = p.get("lynch") or {}, p.get("lpa")
    tri = lynch.get("trimestres5") or []
    no_tri = bool(lynch.get("trimestrePrejuizo") or (tri and tri[-1]["lpa"] < 0))
    doze = lpa is not None and lpa <= 0
    if not doze and not no_tri:
        return None
    anos = [str(a["ano"]) for a in p.get("lpaAnos") or [] if a.get("lpa") is not None and a["lpa"] < 0]
    partes = []
    if doze:
        partes.append(f"Lucro por ação de {p.get('moeda') or ''} {lpa:.2f}".replace(".", ",") + " nos últimos 12 meses.")
        if no_tri:
            partes.append("O último trimestre também foi de prejuízo.")
        elif lynch.get("lucroTrimestre") is not None or tri or lynch.get("trimestrePrejuizo") is False:
            partes.append("O último trimestre foi de lucro.")
    elif lpa is not None:
        partes.append("Nos últimos 12 meses, o resultado ainda é positivo.")
    if anos:
        partes.append(("Anos" if len(anos) > 1 else "Ano") + " com prejuízo: " + ", ".join(anos) + ".")
    return {"titulo": "Empresa com prejuízo em 12 meses" if doze else "Prejuízo no último trimestre", "texto": " ".join(partes), "doze": doze}


def montar(p: dict, b3: bool) -> dict | None:
    banco = p.get("banco") is not None or bool((p.get("alertaBancario") or {}).get("cards"))
    if banco and b3:
        return None
    itens = [_item("Inadimplência > 90 dias", "sem", "sem dado oficial")] if banco else []
    itens += [_lucro(p)] + ([] if banco else [_receita(p)]) + [_doze_meses(p), _dividendo(p)] + _balanco(p.get("alertaRisco"))
    ruins, sem = [i for i in itens if i["estado"] == "queda"], sum(i["estado"] == "sem" for i in itens)
    if len(ruins) == 1:
        titulo = "Observar: " + ruins[0]["nome"][:1].lower() + ruins[0]["nome"][1:]
    elif ruins:
        titulo = "Fundamentos em alerta"
    else:
        titulo = "Fundamentos: sem dado" if sem == len(itens) else "Fundamentos: nenhum em queda"
    partes = ([f"{len(ruins)} de {len(itens)} em alerta"] if ruins else []) + ([f"{sem} sem dado"] if sem else [])
    return {"nivel": NIVEIS.get(len(ruins), 3), "titulo": titulo, "subtexto": " · ".join(partes), "itens": itens}
