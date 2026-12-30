# TRAVA: Alerta bancário (escada por dados)

Regra em vigor pro alerta de banco (`tela.dados._alerta_bancario`, topo e bloco detalhado "Alerta -
[Nome]"). Travada pelo usuário em 05/12/2026 depois de 2 rodadas de bug real (SANB11, BBDC4/BBDC3).
Histórico completo da discussão fica no commit `ccd38fc` e nos commits anteriores da mesma sessão;
este arquivo guarda só a regra final, pra não ter que recaçar print toda vez que alguém mexer nisso.

**Mudança de 25/12/2026 (pedido do usuário):** "para bancos a inadimplência é o primeiro alerta de todos". Antes ela aparecia, mas
nunca contava; agora conta quando está subindo.

## A escada conta 4 itens

1. Inadimplência >90 dias **em alta**: média dos 2 últimos trimestres 5% ou mais acima da média dos 2 anteriores
   (`_inadimplencia_variacao`, limite `TOLERANCIA`). Estável ou em queda não conta, seja qual for o tamanho dela.
2. Lucro em queda
3. ROE em queda
4. Dividendo em queda / cortado

`nivel`/`titulo`/`subtexto`/`cor` são SEMPRE recalculados juntos da contagem FINAL `afetados` (Selo + bancoAlerta já fundidos) - nunca
um vem de um nível e outro de outro (bug real do SANB11).

| `afetados` | `nivel` | cor | `titulo` | `subtexto` |
|---|---|---|---|---|
| 0 | `None` | nenhuma (card neutro) | linha da Inadimplência (ex. `"Inadimplência estável (4,74%)"`), NUNCA com "Observar:" | `"Lucro, ROE e Dividendo não estão em queda."` |
| 1 | `1` | amarelo | `"Observar: <linha do item>"` | `"1 de 4 em alerta"` |
| 2 | `2` | laranja | `"Fundamentos em alerta"` | `"2 de 4 em alerta"` |
| 3 ou 4 | `3` | vermelho | `"Fundamentos em alerta"` | `"3 de 4 em alerta"` / `"4 de 4 em alerta"` |

Sem os 4 trimestres oficiais de inadimplência, ela só mostra o valor e a frase é `"Lucro, ROE e dividendo: N de 3 em alerta. A
inadimplência ainda não tem 4 trimestres para comparar."`

## Inadimplência

- Sempre o PRIMEIRO item de `motivos`/`cards` de um banco, com valor ou "sem dado" - nunca escondida, nunca inventada.
- A palavra acompanha o dado: "em alta", "estável", "em queda" ou só o valor. Nunca "alta" sem comparação.
- Valor e tendência são sempre do PRÓPRIO banco (nunca copia de outro ticker).
- A aba Estudo NÃO conta a inadimplência (CLAUDE.md 3.10): usa `fundamentosEmAlerta` (só Lucro, ROE e Dividendo).

- Na tela (30/12/2026, pedido do usuário, só visual): fora de alta ela leva "✓" ("•" sem 4 trimestres), nunca "⚠", e as barras dela ficam em
  cinza num grupo próprio, "Sem alerta" ("Só informa" sem comparação), depois de "Por que está em alerta?". O item que já está no título não se repete embaixo.

## Exemplos (dados do 3T26, 25/12/2026)

| Ticker | Inadimplência | Em alerta | Resultado |
|---|---|---|---|
| BBAS3 | em alta (6,08%) | 4 de 4 | Vermelho |
| BBDC4 / BBDC3 | em alta (4,60%) | 1 de 4 | Amarelo: `"Observar: Inadimplência em alta (4,60%)"` |
| ITUB4 | estável (2,00%) | 1 de 4 (ROE) | Amarelo |
| SANB11 | estável (3,40%) | 2 de 4 (Lucro + ROE) | Laranja |
| BPAC11 | sem dado | 0 | Sem card (ausência real de dado) |

## Como conferir depois de mexer nisso

```bash
python -m pytest tests/test_dados.py tests/test_contagem_alerta_banco.py -q
python tools/verificar_alerta_bancario.py
```

O script roda o pipeline de verdade (`app.pacote`) pra cada banco de `utils/banco.json` e falha
(`exit 1`) se algum nivel/titulo/subtexto/cor não bater com a tabela acima - sem precisar abrir o
app e printar a tela manualmente toda vez.

## O que NÃO fazer

- Nunca decidir nivel/titulo/subtexto/cor por nome de ticker (`if ticker == "BBDC4"`) - tudo sai
  da contagem `afetados` e do dado real de Inadimplência.
- Nunca deixar um banco com alerta no bloco detalhado de baixo e sem card no topo (os 2 lugares
  leem a mesma `d.alertaBancario` - ver `tests/test_layout_banco.py`).
- Nunca reintroduzir a frase genérica do Selo comum ("Preço baixo não significa barato.") no
  subtexto da escada de banco.
