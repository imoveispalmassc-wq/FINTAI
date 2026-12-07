import json

import pytest

from utils.risco_pdf_ri import (contexto_pdf_ri, estagiar_contexto_pdf_ri, extrair_contexto_pdf_ri,
                                extrair_contexto_pdf_ri_revisado)

TEXTO = ("Release de Resultados 3T26. Carteira de vendas (backlog): R$ 1,2 bilhão. "
        "Distratos no trimestre: R$ 45 milhões. Nenhuma outra métrica isolada aqui.")


def _resposta(d):
    return lambda conteudo: json.dumps(d)


def test_extrai_so_campo_com_trecho_que_existe_literalmente_no_documento():
    resposta = {
        "backlog": {"valor": "R$ 1,2 bilhão", "trecho": "Carteira de vendas (backlog): R$ 1,2 bilhão", "pagina": "3"},
        "distratos": {"valor": "inventado", "trecho": "trecho que não existe no documento", "pagina": "4"},
        "estoque_parado": None,
    }
    r = extrair_contexto_pdf_ri(b"", TEXTO, "TICK3", chamar=_resposta(resposta))
    assert r["backlog"]["valor"] == "R$ 1,2 bilhão"
    assert r["distratos"] is None  # trecho não bate no documento -> descartado
    assert r["estoque_parado"] is None


def test_sem_texto_e_sem_pdf_nao_chama_a_api():
    chamado = []
    r = extrair_contexto_pdf_ri(b"", "", "TICK3", chamar=lambda c: chamado.append(c) or "{}")
    assert r is None
    assert chamado == []


def test_revisao_cruzada_so_mantem_quando_as_2_passagens_concordam():
    passo1 = {"backlog": {"valor": "R$ 1,2 bilhão", "trecho": "Carteira de vendas (backlog): R$ 1,2 bilhão", "pagina": "3"},
             "distratos": None, "estoque_parado": None}
    passo2 = {"backlog": {"valor": "R$ 1,2 bilhão", "trecho": "Carteira de vendas (backlog): R$ 1,2 bilhão", "pagina": "3"},
             "distratos": {"valor": "R$ 45 milhões", "trecho": "Distratos no trimestre: R$ 45 milhões", "pagina": "4"},
             "estoque_parado": None}
    chamadas = iter([json.dumps(passo1), json.dumps(passo2)])
    r = extrair_contexto_pdf_ri_revisado(b"", TEXTO, "TICK3", chamar=lambda c: next(chamadas))
    assert r["backlog"]["valor"] == "R$ 1,2 bilhão"
    # distratos: só 1 das 2 passagens achou -> discordância -> descartado
    assert r["distratos"] is None
    assert r["estoque_parado"] is None


def test_estagiar_recusa_sem_nada_extraido():
    assert estagiar_contexto_pdf_ri("TICK3", {"backlog": None, "distratos": None, "estoque_parado": None},
                                    fonte="f", link="https://ri.exemplo.com/release") is None


def test_estagiar_grava_rascunho_pendente(tmp_path, monkeypatch):
    import utils.pendente as pendente
    monkeypatch.setattr(pendente, "PASTA", tmp_path)
    extraido = {"backlog": {"valor": "R$ 1,2 bilhão", "unidade": "", "trecho": "...", "pagina": "3"},
               "distratos": None, "estoque_parado": None}
    r = estagiar_contexto_pdf_ri("TICK3", extraido, fonte="RI TICK3", link="https://ri.exemplo.com/release")
    assert r["tipo"] == "contexto_risco_pdf_ri"
    assert r["destino"] == ["risco_pdf_ri.json"]
    assert (tmp_path / "TICK3.json").exists()


def test_contexto_pdf_ri_exige_fonte_e_link():
    base = {"TICK3": {"backlog": {"valor": "R$ 1,2 bilhão", "trecho": "...", "fonte": "", "link": ""}}}
    assert contexto_pdf_ri("TICK3", base=base) is None


def test_contexto_pdf_ri_devolve_linhas_validas():
    base = {"TICK3": {"backlog": {"valor": "R$ 1,2 bilhão", "unidade": "", "trecho": "Carteira de vendas: R$ 1,2 bilhão",
                                  "fonte": "RI TICK3", "link": "https://ri.exemplo.com/release", "pagina": "3"}}}
    linhas = contexto_pdf_ri("TICK3", base=base)
    assert linhas == [{"chave": "backlog", "titulo": "Backlog / carteira de pedidos", "valor": "R$ 1,2 bilhão",
                       "unidade": "", "trecho": "Carteira de vendas: R$ 1,2 bilhão", "fonte": "RI TICK3",
                       "link": "https://ri.exemplo.com/release", "pagina": "3"}]


def test_contexto_pdf_ri_sem_registro_devolve_none():
    assert contexto_pdf_ri("NAOEXISTE3", base={}) is None
