import utils.fila_github as fg


def test_pedir_ticker_sem_token_nao_chama_rede():
    chamadas = []
    assert fg.pedir_ticker("VALE3", None, buscar=lambda *a: chamadas.append(a)) == fg.FALHA
    assert not chamadas


def test_primeiro_pedido_cria_issue_nova():
    criadas = []
    ok = fg.pedir_ticker("VALE3", "tok", buscar=lambda t, tok: None,
                         criar=lambda t, tok: criadas.append((t, tok)) or {"number": 1}, contar=lambda tok: 0)
    assert ok == fg.OK and criadas == [("VALE3", "tok")]


def test_segundo_pedido_do_mesmo_ticker_so_comenta_nao_cria_outra_issue():
    comentarios, criadas = [], []
    ok = fg.pedir_ticker("VALE3", "tok", buscar=lambda t, tok: {"number": 42, "title": "Fila: VALE3"},
                         criar=lambda t, tok: criadas.append(t), comentar=lambda n, tok: comentarios.append(n))
    assert ok == fg.OK and comentarios == [42] and not criadas


def test_falha_na_api_nao_derruba_a_tela_do_usuario():
    def explode(t, tok):
        raise RuntimeError("timeout")
    assert fg.pedir_ticker("VALE3", "tok", buscar=explode) == fg.FALHA


def test_listar_fila_ordena_por_mais_pedidos_e_ignora_issue_sem_prefixo():
    issues = [
        {"title": "Fila: WEGE3", "number": 1, "comments": 2, "created_at": "2026-11-20T10:00:00Z"},
        {"title": "Fila: VALE3", "number": 2, "comments": 49, "created_at": "2026-11-20T09:00:00Z"},
        {"title": "Outra coisa qualquer", "number": 3, "comments": 100},
    ]
    fila = fg.listar_fila("tok", buscar=lambda tok: issues)
    assert [f["ticker"] for f in fila] == ["VALE3", "WEGE3"]
    assert fila[0]["pedidos"] == 50 and fila[1]["pedidos"] == 3           # 1 (criação) + comentários


def test_fechar_issue_comenta_e_fecha():
    chamadas = {"comentou": None, "fechou": None}
    fg.fechar_issue(7, "tok", "validado!",
                    comentar=lambda n, t, c: chamadas.__setitem__("comentou", (n, t, c)),
                    fechar=lambda n, t: chamadas.__setitem__("fechou", (n, t)) or None)
    assert chamadas["comentou"] == (7, "tok", "validado!") and chamadas["fechou"] == (7, "tok")


# ------------------------------------------------------------ limites (23/12/2026)
def test_limite_geral_nao_abre_outra_issue_mas_ticker_ja_na_fila_continua():
    criadas, comentarios = [], []
    pedir = lambda achada: fg.pedir_ticker("VALE3", "tok", buscar=lambda t, tok: achada, contar=lambda tok: fg.LIMITE_GERAL,
                                           criar=lambda t, tok: criadas.append(t), comentar=lambda n, tok: comentarios.append(n))
    assert pedir(None) == fg.LIMITE and not criadas
    assert pedir({"number": 7}) == fg.OK and comentarios == [7]


def test_contagem_geral_so_vale_as_ultimas_24_horas(monkeypatch):
    agora = fg.dt.datetime.now(fg.dt.timezone.utc)
    issues = [{"created_at": f"{agora - fg.dt.timedelta(hours=h):%Y-%m-%dT%H:%M:%SZ}"} for h in (1, 23, 25, 90)]

    class R:
        raise_for_status = staticmethod(lambda: None)
        json = staticmethod(lambda: issues)
    monkeypatch.setattr(fg.requests, "get", lambda *a, **k: R)
    assert fg._pedidos_na_janela("tok") == 2


def test_limite_por_pessoa():
    mem, t = {}, [0.0]
    agora = lambda: t[0]
    for i in range(fg.LIMITE_POR_PESSOA):
        assert fg.pessoa_pode("a", f"T{i}", mem, agora=agora)
        fg.anotar_pedido("a", f"T{i}", mem, agora=agora)
    assert not fg.pessoa_pode("a", "NOVO", mem, agora=agora)
    assert fg.pessoa_pode("a", "T0", mem, agora=agora)              # repetido não gasta outro
    assert fg.pessoa_pode("b", "NOVO", mem, agora=agora)            # outra pessoa não é afetada
    t[0] = fg.JANELA + 1
    assert fg.pessoa_pode("a", "NOVO", mem, agora=agora) and mem == {}


def test_quem_pede_nao_guarda_o_ip_e_ignora_ip_do_servidor():
    a = fg.quem_pede("8.8.8.8", "s1")
    assert a == fg.quem_pede("8.8.8.8", "s2") and "8.8" not in a    # recarregar a página não zera
    assert fg.quem_pede("10.0.0.1", "s1") != fg.quem_pede("10.0.0.1", "s2")
    assert fg.quem_pede(None, "s1") == fg.quem_pede("lixo", "s1") != a
