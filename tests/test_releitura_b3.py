"""O robô não relê o que já está gravado (26/12/2026): BBAS3, PETR4, VALE3 e ITUB4 gastaram os 20 minutos da rodada e
7 tickers ficaram sem ser olhados."""
import datetime as dt
import json

import pytest

from utils import fetch_guidance as fg

HOJE = dt.date(2027, 2, 20)
CFG = {"linha": "Lucro Líquido Ajustado", "fonte": "BB"}
LUCRO = {"4T25": 5.70, "1T26": 3.40, "2T26": 3.91, "3T26": 1.27, "4T26": 2.50}
DATAS = {"4T25": "2026-02-11", "1T26": "2026-05-13", "2T26": "2026-08-12", "3T26": "2026-11-11", "4T26": "2027-02-18"}


def _texto(tri, lucro=None):
    v = LUCRO[tri] if lucro is None else lucro
    return (f"O lucro líquido ajustado alcançou R$ {str(v).replace('.', ',')} bilhões no {tri}. R$ milhões {tri} "
            f"Lucro Líquido Ajustado {f'{v * 1000:,.0f}'.replace(',', '.')} RSPL 12,0%")


def _doc(tri, data=None, link=None):
    return {"data": data or DATAS[tri], "categoria": "Resultado", "assunto": "Divulgação de Resultados", "link": link or tri}


GRAVADO = {"status": "ok", "base": "ajustado", "acoes": 5.7e9, "trimestres": [
    {"tri": t, "fim": "x", "lucro": LUCRO[t] * 1e9, "fonte": "BB", "data": f"{dt.date.fromisoformat(DATAS[t]):%d/%m/%Y}", "url": t}
    for t in ("4T25", "1T26", "2T26", "3T26")]}


def _ler(docs, textos=None, **k):
    abertos = []

    def ler_pdf(link):
        abertos.append(link)
        texto = (textos or {}).get(link) or _texto(link)
        if isinstance(texto, Exception):
            raise texto
        return b"", texto
    c = fg.contabil_br("BBAS3", HOJE, CFG, buscar_cnpj=lambda t, h: ("1", "BB"), buscar_docs=lambda c, h: docs, ler_pdf=ler_pdf,
                       buscar_acoes=lambda t: 5.7e9, registrar=lambda m: None, **k)
    return c, abertos


ANTIGOS = [_doc(t) for t in ("4T25", "1T26", "2T26", "3T26")]


def test_nada_novo_nao_abre_nenhum_pdf():
    c, abertos = _ler([*ANTIGOS, _doc("3T25", "2025-11-12", "3T25")], anterior=GRAVADO)
    assert abertos == [] and c["status"] == "sem_novidade"
    assert len(_ler(ANTIGOS)[1]) == 4                          # sem registro gravado, lê tudo como antes


def test_trimestre_novo_abre_so_o_documento_dele_e_soma_com_os_gravados():
    c, abertos = _ler([*ANTIGOS, _doc("4T26")], anterior=GRAVADO)
    assert abertos == ["4T26"] and c["status"] == "ok"
    assert [t["tri"] for t in c["trimestres"]] == ["1T26", "2T26", "3T26", "4T26"]
    assert c["lucro_12m"] == pytest.approx((3.40 + 3.91 + 1.27 + 2.50) * 1e9)
    assert c["trimestres"][0] == GRAVADO["trimestres"][1]       # o gravado entra igual, com a fonte dele


def test_reapresentacao_mais_nova_do_trimestre_gravado_e_lida():
    c, abertos = _ler([*ANTIGOS, _doc("3T26", "2026-11-20", "3T26-v2")], {"3T26-v2": _texto("3T26", 1.20)}, anterior=GRAVADO)
    assert abertos == ["3T26-v2"] and c["trimestres"][-1]["lucro"] == pytest.approx(1.20e9)


def test_documento_novo_sem_lucro_e_lido_uma_vez_so():
    ata, memoria = _doc("4T26", "2027-01-10", "ata"), set()
    assert _ler([ata], {"ata": "Ata da reunião"}, anterior=GRAVADO, sem_numero=memoria)[1] == ["ata"] and memoria == {"ata"}
    c, abertos = _ler([ata], {"ata": "Ata da reunião"}, anterior=GRAVADO, sem_numero=memoria)
    assert abertos == [] and c["status"] == "sem_novidade"


def test_documento_do_trimestre_novo_que_nao_abriu_fica_pendente_e_e_tentado_de_novo():
    memoria = set()
    c, _ = _ler([_doc("4T26")], {"4T26": ValueError("não é PDF")}, anterior=GRAVADO, sem_numero=memoria)
    assert c["status"] == "pendente" and "4T26" in c["motivo"] and memoria == set()


def test_comparativo_do_release_novo_ainda_confere_com_o_gravado():
    """A trava da coluna continua: o 3T26 dentro do release do 4T26 precisa bater com o gravado."""
    texto = "R$ milhões 3T26 4T26 Lucro Líquido Ajustado 9.990 2.500 RSPL 12,0%"
    c, _ = _ler([_doc("4T26")], {"4T26": texto}, anterior=GRAVADO)
    assert c["status"] == "pendente" and "coluna suspeita" in c["motivo"]


def test_registro_incompleto_nao_serve_de_base():
    for ruim in (None, {}, {**GRAVADO, "status": "pendente"}, {**GRAVADO, "trimestres": GRAVADO["trimestres"][1:]}):
        assert fg._trimestres_gravados(ruim) == {}
        assert len(_ler(ANTIGOS, anterior=ruim)[1]) == 4


def test_sem_novidade_mantem_o_registro_e_so_tira_o_erro_antigo(tmp_path, monkeypatch):
    monkeypatch.setattr(fg, "ARQ_CONTABIL_BR", tmp_path / "br.json")
    antes = {**GRAVADO, "atualizado_em": "23/12 14:58"}
    fg.ARQ_CONTABIL_BR.write_text(json.dumps({"BBAS3": {**antes, "ultima_tentativa": "EtapaTravada"}}), encoding="utf-8")
    plano = [{"ticker": "BBAS3", "contabil_br": {"status": "sem_novidade"}}]
    assert fg.aplicar_contabil_br(plano) == 1
    assert json.loads(fg.ARQ_CONTABIL_BR.read_text(encoding="utf-8")) == {"BBAS3": antes}
    assert fg.aplicar_contabil_br(plano) == 0


def test_projecao_inicial_nao_reabre_documento_ja_lido():
    docs = [{"data": "2026-02-10", "link": "a", "categoria": ""}, {"data": "2026-03-10", "link": "b", "categoria": ""}]
    abertos, memoria = [], set()

    def ler_pdf(link):
        abertos.append(link)
        if link == "b" and len(abertos) < 3:
            raise ValueError("não abriu")
        return b"", "Texto sem projeção"

    def rodar():
        return fg.buscar_inicial_br("PETR4", "2026", buscar_cnpj=lambda t, h: ("1", "P"), buscar_docs=lambda c, h: docs,
                                    ler_pdf=ler_pdf, sem_numero=memoria)
    assert rodar() == (None, "sem projeção inicial encontrada") and memoria == {"a"}
    rodar()
    rodar()
    assert abertos == ["a", "b", "b"] and memoria == {"a", "b"}      # o que falhou é tentado de novo; o lido, não


def test_memoria_sobrevive_ao_corte_de_tempo_e_zera_se_o_leitor_mudar(tmp_path, monkeypatch):
    for nome in ("ARQ_AUTO", "ARQ_INICIAL", "ARQ_LOG", "ARQ_CONTABIL", "ARQ_CODIGOS", "ARQ_CONTABIL_BR", "ARQ_TICKERS", "ARQ_CONTABIL_BR_CFG"):
        monkeypatch.setattr(fg, nome, tmp_path / f"{nome}.json")
    monkeypatch.setattr(fg, "ARQ_VISTOS", tmp_path / "cache" / "vistos.json")
    monkeypatch.setattr(fg, "RAIZ", tmp_path)
    (tmp_path / "utils").mkdir()
    for leitor in ("guidance_padroes.py", "contabil_br_leitura.py"):
        (tmp_path / "utils" / leitor).write_text("v1")
    fg.ARQ_TICKERS.write_text('["PETR4"]')
    fg.ARQ_CONTABIL_BR_CFG.write_text(json.dumps({"PETR4": CFG}))
    fg.ARQ_CONTABIL_BR.write_text(json.dumps({"PETR4": GRAVADO}))
    monkeypatch.setattr(fg, "planejar_ticker", lambda t, *a, **k: {"ticker": t, "acao": "nada", "motivo": "", "novo": None, "anterior": None})
    recebidos = []

    def inicial(t, hoje, iniciais, memoria):
        recebidos.append(set(memoria))
        memoria.add("lido")
        raise fg.isolamento.EtapaTravada("passou do limite")

    def contabil(t, hoje, cfg, *, anterior, sem_numero):
        assert anterior == GRAVADO
        return {"status": "sem_novidade", "motivo": ""}
    monkeypatch.setattr(fg, "planejar_inicial", inicial)
    monkeypatch.setattr(fg, "contabil_br", contabil)
    fg.planejar(HOJE)
    fg.planejar(HOJE)
    (tmp_path / "utils" / "guidance_padroes.py").write_text("v2")
    fg.planejar(HOJE)
    assert recebidos == [set(), {"lido"}, set()]
