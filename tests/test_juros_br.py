"""Bloco "Juros do Brasil" do Estudo (28/12/2026, pedido do usuário)."""
import json

import pandas as pd

from tela.estudo_visual import html
from tests.test_estudo import b3
from tests.test_estudo_visual import _montar
from utils import juros_br as j

HOJE = pd.Timestamp("2026-12-28")
SERIE = pd.Series([14.0, 13.75, 13.75, 13.0], index=pd.to_datetime(["2026-09-16", "2026-09-17", "2026-12-28", "2027-01-28"]))


def _dia(data, **r):
    return [{"Data": data, "Reuniao": k.replace("_", "/"), "Mediana": v} for k, v in r.items()]


FOCUS = (_dia("2026-09-28", R1_2027=13.5, R8_2027=12.0) + _dia("2026-12-07", R8_2026=13.5, R1_2027=13.75)
         + _dia("2026-12-18", R1_2027=13.75, R2_2027=13.75, R3_2027=13.75, R5_2027=13.5, R8_2027=12.75, R1_2028=12.5))


def test_datas_oficiais_oito_por_ano_em_ordem():
    a = json.loads(j.AGENDA.read_text(encoding="utf-8"))
    for ano in (k for k in a if k.isdigit()):
        assert len(a[ano]) == 8 and a[ano] == sorted(a[ano]) and all(d.startswith(ano) for d in a[ano])
    assert ("R1/2027", pd.Timestamp("2027-01-27")) in j.reunioes()


def test_previsao_e_o_que_foi_decidido():
    r = j.previsao(FOCUS, SERIE, HOJE)
    feita, *futuras = r["decisoes"]
    assert feita == {"dia": "09/12/2026", "selic": 13.75, "mudou": 0.0, "previsto": 13.5}               # decidiu diferente do previsto na véspera
    assert [(d["dia"], d["selic"], d["mudou"]) for d in futuras] == [("27/01/2027", 13.75, 0.0), ("17/03/2027", 13.75, 0.0), ("04/08/2027", 13.5, -0.25)]
    assert r["primeira"] == {"tipo": "queda", "mes": "agosto"} and r["fim"] == {"ano": 2027, "selic": 12.75, "antes": 12.0}


def test_depois_da_reuniao_a_linha_passa_de_previsao_a_decisao():
    """É assim que se sabe se baixou ou subiu."""
    r = j.previsao(FOCUS, SERIE, pd.Timestamp("2027-01-28"))
    assert r["decisoes"][0] == {"dia": "27/01/2027", "selic": 13.0, "mudou": -0.75, "previsto": 13.75} and r["decisoes"][1]["dia"] == "17/03/2027"
    no_dia = j.previsao(FOCUS, SERIE, pd.Timestamp("2027-01-27"))
    assert no_dia["decisoes"][1]["dia"] == "27/01/2027" and no_dia["decisoes"][1]["futura"]             # no dia da decisão ainda é previsão


def test_sem_dado_a_parte_some(monkeypatch):
    assert j.previsao([], SERIE, HOJE) == {} and j.previsao(FOCUS, SERIE[:0], HOJE) == {}
    assert j.selic(SERIE, HOJE) == {"selic": 13.75, "selicAntes": 14.0, "selicDesde": "17/09/2026"}                                                 # data futura do Banco Central não entra

    def busca(codigo, inicio, fim):
        if codigo == j.SELIC:
            raise OSError
        return pd.Series([4.63, 4.82], index=pd.to_datetime(["2026-10-01", "2026-11-01"])) if codigo == j.IPCA_12M else pd.Series([3.0], index=[HOJE])
    monkeypatch.setattr(j, "buscar_sgs", busca)
    monkeypatch.setattr(j, "_focus", lambda *a: [])
    monkeypatch.setattr(j, "_prefixados", lambda desde: 1 / 0)                       # Tesouro fora do ar: só o quadro dele some
    assert j.quadro(HOJE) == {"inflacao": 4.82, "mes": "nov/26", "inflacaoAntes": 4.63, "mesAntes": "out/26", "meta": 3.0, "banda": (1.5, 4.5)}
    assert j.meta(3.25) == {"meta": 3.25}          # meta nova: a banda some até ser conferida


def test_bloco_na_tela():
    juros = {"selic": 13.75, "inflacao": 4.82, "mes": "nov/26", "inflacaoAntes": 4.63, "mesAntes": "out/26", "meta": 3.0, "banda": (1.5, 4.5), "doisAnos": 13.43, "doisAnosAntes": 13.93, "doisAnosTitulo": 2029, "doisAnosDia": "28/12/2026", "ipcaPrevisto": 5.52, **j.previsao(FOCUS, SERIE, HOJE)}
    t = html({**_montar(b3()), "juros": juros})
    assert all(x in t for x in ("O mercado prevê a próxima queda em agosto.", "Previsão, fim de 2027", "↓ 12,75%", "há 3 meses era 12,00%", "↑ 4,82%", "em out/26 era 4,63%", "Meta de inflação", "27/01/2027", "5,52%",
                                "Manteve <small>previa 13,50%</small>", "Manter <small>previsão</small>", "Cair <small>previsão</small>"))
    assert not any(x in t.lower() for x in ("compr", "vend", "oportunidade", "none"))
    assert "banda de 1,50 a 4,50%: inflação acima" in t and "caiu: era 13,93% há 3 meses" in t and "Tesouro Prefixado 2029, em 28/12/2026 (Tesouro Nacional)" in t                    # 29/12/2026, pedido do usuário
    assert "4,50%: inflação dentro" in html({**_montar(b3()), "juros": {**juros, "inflacao": 4.5}})
    assert "Fonte: Banco Central. Previsões: boletim Focus, pesquisa de 18/12/2026." in t
    selic = html({**_montar(b3()), "juros": j.selic(SERIE, HOJE)})
    assert "↓ 13,75%" in selic and "era 14,00% antes de 17/09/2026" in selic and "selicAntes" not in j.selic(SERIE[1:3], HOJE)
    parada = html({**_montar(b3()), "juros": {**juros, "primeira": None}})
    assert "prevê a Selic parada até o fim de 2027" in parada
    so_selic = html({**_montar(b3()), "juros": {"selic": 13.75}})
    assert "Decisões e previsões" in t and "A Selic hoje." in so_selic and "Fonte: Banco Central.</p>" in so_selic and "Decisões" not in so_selic and "Previsão" not in so_selic


def test_ipca_novo_compara_com_o_do_mes_anterior():
    s = pd.Series([4.63, 4.82, 4.5], index=pd.to_datetime(["2026-10-01", "2026-11-01", "2026-12-01"]))
    r = j.inflacao(s)
    assert r == {"inflacao": 4.5, "mes": "dez/26", "inflacaoAntes": 4.82, "mesAntes": "nov/26"}
    t = html({**_montar(b3()), "juros": r})
    assert "Inflação até dez/26" in t and "↓ 4,50%" in t and "em nov/26 era 4,82%" in t
    assert "inflacaoAntes" not in j.inflacao(s.iloc[[0, 2]]) and j.inflacao(s[:0]) == {}             # falta o mês do meio: não compara


def test_focus_tenta_de_novo_e_resposta_incompleta_nao_conta(monkeypatch):
    class Resposta:
        def __init__(self, linhas):
            self.linhas = linhas

        def raise_for_status(self):
            if self.linhas is None:
                raise OSError

        def json(self):
            return {"value": self.linhas}
    respostas = [Resposta(None), Resposta([]), Resposta(FOCUS)]
    monkeypatch.setattr(j.time, "sleep", lambda s: None)
    monkeypatch.setattr(j.requests, "get", lambda *a, **k: respostas.pop(0))
    assert j._focus("x", "y") == FOCUS
    inteiro = {"selic": 1, "inflacao": 1, "meta": 1, "ipcaPrevisto": 1, "decisoes": [], "doisAnos": 1}
    assert j.completo(inteiro) and not j.completo({k: v for k, v in inteiro.items() if k != "decisoes"}) and not j.completo({})


def test_juro_de_2_anos_do_tesouro(monkeypatch):
    """29/12/2026, pedido do usuário. O arquivo tem 15 MB: a leitura para no dia pedido. A comparação é sempre do mesmo título."""
    linhas = ["Tipo Titulo;Data Vencimento;Data Base;Taxa Compra Manha;Taxa Venda Manha", "Tesouro Selic;01/03/2029;28/12/2026;0,07;0,08",
              "Tesouro Prefixado;01/01/2028;28/12/2026;13,48;13,60", "Tesouro Prefixado;01/01/2029;28/12/2026;13,43;13,55", "Tesouro Prefixado;01/01/2032;28/12/2026;13,85;13,97",
              "Tesouro Prefixado;01/01/2029;28/09/2026;13,93;14,05", "Tesouro Prefixado;01/01/2028;25/09/2026;13,52;13,64", "Tesouro Prefixado;01/01/2029;01/08/2026;9,99;9,99", "linha que nem é lida"]

    class Resposta:
        encoding = None
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def raise_for_status(self): pass
        def iter_lines(self, **k): return iter(linhas)
    monkeypatch.setattr(j.requests, "get", lambda *a, **k: Resposta())
    hoje = pd.Timestamp("2026-12-29")
    taxas = j._prefixados(pd.Timestamp("2026-08-31"))
    assert len(taxas) == 5
    assert j.dois_anos(taxas, hoje) == {"doisAnos": 13.43, "doisAnosAntes": 13.93, "doisAnosTitulo": 2029, "doisAnosDia": "28/12/2026"}
    assert j.dois_anos(taxas[:3], hoje)["doisAnosAntes"] is None and j.dois_anos(taxas, pd.Timestamp("2027-01-20")) == {}
    assert j.dois_anos([t for t in taxas if t[0].year == 2032], hoje) == {}          # sem título perto de 2 anos: some
