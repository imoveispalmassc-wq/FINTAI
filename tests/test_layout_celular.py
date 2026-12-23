"""Layout de celular da tela de detalhe (16/12/2026): só CSS, num bloco @media próprio. Trava que o
bloco existe, que corrige o que corrigiu (cabeçalho sem margem, modos estourando a coluna, etiqueta
longa alargando a página) e que NUNCA mexe na geometria das réguas (CLAUDE.md 2.5)."""
import re
from pathlib import Path

CSS = (Path(__file__).resolve().parent.parent / "tela" / "detalhe.css").read_text(encoding="utf-8")


def _bloco_celular() -> str:
    m = re.search(r"@media \(max-width: 552px\) \{(.*?)\n\}", CSS, re.S)
    assert m, "bloco @media (max-width: 552px) não encontrado em tela/detalhe.css"
    return re.sub(r"/\*.*?\*/", "", m.group(1), flags=re.S)


def _regras(bloco: str) -> dict[str, str]:
    return {sel.strip(): corpo for sel, corpo in re.findall(r"([^{}]+)\{([^{}]*)\}", bloco)}


def test_bloco_de_celular_corrige_cabecalho_modos_e_etiqueta_longa():
    r = _regras(_bloco_celular())
    assert "padding-left" in r[".topo.rolou"] and "padding-right" in r[".topo.rolou"]
    assert "min-width: 0" in r[".modos button"]
    assert "white-space: normal" in r[".st"]


def test_bloco_de_celular_nao_mexe_na_geometria_das_reguas():
    proibidos = (".regua", ".marca-cima", ".marca-baixo", ".escala-t", ".traco", ".bola", ".pontas")
    for seletor in _regras(_bloco_celular()):
        assert not any(p in seletor for p in proibidos), f"régua mexida no celular: {seletor}"
    # padding dos cartões que contêm réguas (largura da régua) também não muda no celular
    assert not any(s.strip() in (".card", ".decisao") for s in _regras(_bloco_celular()))


def test_computador_continua_igual_fora_do_bloco():
    """As regras antigas (fora do @media) continuam lá, intactas nos pontos que o bloco sobrescreve."""
    assert ".modos button { flex: 1; padding: 7px 10px;" in CSS
    assert ".st { font-size: 12px; font-weight: 700; padding: 4px 10px; border-radius: 999px; white-space: nowrap; }" in CSS
    assert ".sec { margin-top: 30px; }" in CSS
