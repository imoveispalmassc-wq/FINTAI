# TRAVA: Alerta bancário (escada por dados)

Regra em vigor pro alerta de banco (`tela.dados._alerta_bancario`, topo e bloco detalhado "Alerta -
[Nome]"). Travada pelo usuário em 05/12/2026 depois de 2 rodadas de bug real (SANB11, BBDC4/BBDC3).
Histórico completo da discussão fica no commit `ccd38fc` e nos commits anteriores da mesma sessão;
este arquivo guarda só a regra final, pra não ter que recaçar print toda vez que alguém mexer nisso.

## A escada conta só 3 fundamentos

- Lucro em queda
- ROE em queda
- Dividendo em queda / cortado

Nada mais entra na contagem (`afetados`, 0 a 3). `nivel`/`titulo`/`subtexto`/`cor` são SEMPRE
recalculados juntos a partir dessa contagem FINAL (Selo + bancoAlerta já fundidos) - nunca um vem
de um nível e outro de outro nível (bug real do SANB11: título "1 fundamento", subtexto "2
fundamentos").

| `afetados` | `nivel` | cor | `titulo` | `subtexto` |
|---|---|---|---|---|
| 0 | `None` | nenhuma (card neutro) | `resumoLinha` da própria Inadimplência (ex. `"Inadimplência alta (4,60%)"` ou `"Inadimplência >90 dias: sem dado"`) - NUNCA com prefixo "Observar:" | `"Lucro, ROE e Dividendo não estão em queda."` |
| 1 | `1` | amarelo | `"Observar: <linha do fundamento>"` | `"1 fundamento em alerta"` |
| 2 | `2` | laranja | `"Fundamentos em alerta"` | `"2 fundamentos em alerta"` |
| 3 | `3` | vermelho | `"Fundamentos em alerta"` (mesmo texto do nível 2 - o nível "estrutural" do Selo não é alcançável na prática) | `"3 fundamentos em alerta"` |

Subtexto é SEMPRE só a contagem, nunca frase de marketing ("Preço baixo não significa barato." é
texto do Selo GERAL pra ativo comum - CLAUDE.md 3.10 -, não da escada de banco).

## Inadimplência nunca conta na escada, mas aparece em TODOS

- Nunca entra em `afetados`. Nunca muda a cor sozinha. Nunca ganha o prefixo "Observar:".
- Aparece sempre como PRIMEIRO item de `motivos`/`cards` quando o banco tem dado (`inad is not
  None` - confirmado por `utils.dados._eh_banco_ou_tem_inadimplencia`), real ou "sem dado" - nunca
  escondida, nunca inventada.
- Valor e tendência são sempre do PRÓPRIO banco (nunca copia de outro ticker).
- Com `afetados == 0`, ela é o ÚNICO motivo a aparecer, e é ela quem diz o card inteiro (ver
  tabela acima) - card sem cor de alerta, só informativo.

## Exemplos reais (05/12/2026, commit `ccd38fc`)

| Ticker | Fundamentos | Resultado |
|---|---|---|
| BBDC4 / BBDC3 | 0 de 3 | Card neutro: `"Inadimplência alta (4,60%)"` / `"Lucro, ROE e Dividendo não estão em queda."` |
| ITUB4 | 1 de 3 (ROE) | Amarelo: `"Observar: ROE em queda (21,9%)"` / `"1 fundamento em alerta"` |
| SANB11 | 2 de 3 (Lucro + ROE) | Laranja: `"Fundamentos em alerta"` / `"2 fundamentos em alerta"` |
| BBAS3 / BRSR6 | 3 de 3 | Vermelho: `"Fundamentos em alerta"` / `"3 fundamentos em alerta"` |
| BPAC11 | 0 de 3, sem Inadimplência cadastrada (banco de investimento, não reporta no formato de varejo) | Sem card nenhum (`None`) - não é bug, é ausência real de dado |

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
