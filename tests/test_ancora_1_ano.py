"""Ação com menos de 1 ano de preços comparáveis não tem "preço médio de 1 ano": a tela usa a faixa de 52 semanas (29/12/2026)."""
from pathlib import Path

import pandas as pd

from calculos import tem_historico


def _hist(inicio):
    return pd.DataFrame({"Close": 10.0}, index=pd.bdate_range(inicio, "2026-12-28", tz="America/Sao_Paulo"))


def test_um_ano_com_30_dias_de_tolerancia():
    assert tem_historico(_hist("2019-01-02"), 1) and tem_historico(_hist("2026-01-20"), 1)
    assert not tem_historico(_hist("2026-02-10"), 1) and not tem_historico(_hist("2026-11-03"), 1)      # RAIZ55: 37 pregões


def test_montar_so_usa_a_ancora_com_1_ano():
    fonte = (Path(__file__).parent.parent / "tela" / "dados.py").read_text(encoding="utf-8")
    assert 'teto_valuation_conservador(r.media_fechamentos if tem_historico(d["hist"], 1) else None' in fonte
