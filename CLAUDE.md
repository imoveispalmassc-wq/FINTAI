# FINTAI: regras do projeto

Leia antes de mudar qualquer número, texto ou cálculo da tela.

Este arquivo guarda só as REGRAS EM VIGOR. O histórico de bugs, tentativas e decisões antigas
fica no histórico do git (versões anteriores deste arquivo, até o commit `c5eda94`). Regra nova
entra aqui de forma curta; relato longo vai na mensagem do commit ou do PR.

---

## 1. Visão geral

- App de análise de ações em Streamlit, para qualquer ativo do Yahoo Finance: B3 (PETR4, BBAS3,
  VALE3...), EUA (MU, AAPL...) e demais bolsas.
- É ferramenta de estudo, nunca recomendação de investimento. O app mostra POSIÇÃO de preço e
  FATOS dos fundamentos, nunca "compre", "venda" ou "espere".
- 3 modos na tela de detalhe, nesta ordem (24/12/2026, pedido do usuário: lucro, preço e só depois a queda):
    - **Crescimento** (Lynch; o que abre primeiro, sem P/L e LPA abre o Conservador): o negócio: fundamentos, crescimento/PEG, lucro por trimestre e por ano, guidance e bloco Banco.
    - **Conservador**: o preço: Faixa por valuation (preço médio de 1 ano), tendência, P/L, dividendos, indicadores e retorno.
    - Um assunto por aba (26/12/2026, pedido do usuário): o que é de uma não se repete na outra. No Conservador, fundamento em queda vira
      uma linha com os nomes; o prejuízo continua inteiro nas 3. Ação sem a aba Crescimento (sem P/L e LPA) mostra o que é dela no Conservador.
    - **Quantitativo** (Simons): faixa de 52 semanas + MM200 + dias de queda.
- Tela inicial abre VAZIA (nenhum ticker fixo). Comparativo e Estudo mostram o que está aberto, mesmo uma ação só. Tocar na logo ou no botão "Início" ao lado dela (só com algo aberto) volta a ela (30/12/2026).
- A caixa aceita ticker ou nome da empresa (23/12/2026, `utils/busca_nome.py`): "Petrobras" mostra as opções (B3 primeiro) e a
  pessoa escolhe; o app nunca escolhe por ela. Abre sozinho 0,8 s depois da última letra (`live`), sem Enter: por isso letras
  soltas fora das listas conhecidas viram opção para tocar, nunca abrem sozinhas (um pedaço de palavra viraria pedido na fila). Busca do Yahoo só para achar o ticker. Fora do ar: PETR4, MU e demais conhecidos continuam abrindo.
- Cada pessoa pode salvar a sua lista de tickers (cookie no aparelho, ver seção 5.3).

### Mapa de arquivos

| Onde | O quê |
|---|---|
| `app.py` | Página principal: busca de dados (`pacote`), Comparativo (`resumo`), lista por cookie, gráficos nativos (LPA, Retorno) |
| `calculos.py` | Cálculos de preço, médias, retornos, IFR, MM200 |
| `tela/dados.py` | `montar()`: junta tudo num dict para a tela; decisões de Faixa (reexporta os módulos abaixo) |
| `tela/series.py`, `tela/modos.py`, `tela/alerta_fundamentos.py` | Extraídos de `tela/dados.py`: séries do gráfico; modos Lynch/Simons, faixas e backtest; selo de fundamentos, inadimplência e alerta bancário |
| `tela/saude.py` | Quadro "Fundamentos" e faixa de prejuízo do topo |
| `tela/detalhe.*` | 1ª metade da tela (cabeçalho fixo, Faixa, Tendência, bloco de cada modo) |
| `tela/detalhe/*.js` + `tela/montagem_js.py` | Seções do `detalhe.js` em fragmentos, incluídos de volta no lugar de cada `//@incluir`. Ler o JS sempre por `js_da_tela("detalhe")`, nunca o `detalhe.js` cru |
| `tela/detalhe_fundo.*` | 2ª metade (Fundamentos, Indicadores) |
| `components/lpa_chart.py`, `components/retorno_chart.py` | Únicos gráficos de barra do app (Altair nativo) |
| `utils/signals.py`, `utils/lynch.py`, `utils/simons.py`, `utils/percentile.py` | Regras de decisão/zonas de cada modo |
| `utils/fetch_guidance.py` | Robô de guidance (CVM/SEC), contábil TTM, guidance trimestral (orquestra e grava; reexporta os módulos abaixo) |
| `utils/guidance_padroes.py`, `utils/sec_eps_trimestre.py`, `utils/outlook_trimestral_eua.py`, `utils/contabil_br_leitura.py` | Leitura pura (texto → número) extraída do `fetch_guidance`: faixa de lucro BR, LPA do trimestre no press release, outlook trimestral EUA, lucro trimestral B3 |
| `utils/empresas_codigos.json` | CIK (SEC) / código CVM de cada ticker da lista ampliada + data de inclusão (`desde`). Não é lista de acompanhamento: essa é só `guidance_tickers.json` |
| `utils/lucro_do_comunicado.py` | LPA do trimestre lido no comunicado (8-K), provado pela coluna do ano anterior |
| `utils/registro_estudo.py` + ramo `dados-estudo` | Registro diário do Estudo (robô `registro-estudo.yml`): etapa do funil de cada ação no fechamento, um CSV por mês, só acrescenta; a tela só lê de lá a Lista FINTAI (`utils/lista_fintai.py`) |
| `tools/teste_do_funil.py` | Teste do funil do Estudo nos últimos 10 anos (EUA), só com balanço já entregue no dia; roda só no botão (`teste-do-funil.yml`) |
| `utils/ttm_auto.py` | TTM diário automático |
| `utils/lucro_eua.py` + `utils/lucro_eua_tickers.json` | LPA oficial (SEC, gratuito) das ações dos EUA que o robô de guidance não lê; a lista é das que não têm guidance acompanhado |
| `utils/guardados.py` | Últimos dados prontos de cada ação, para abrir a tela na hora e atualizar em seguida |
| `utils/lotes.py` | Regra comum dos robôs diários: atuais primeiro, lote de novos por dia, teto de chamadas pagas, prazo |
| `utils/falha_passageira.py` | Falha momentânea da SEC/CVM não fica guardada por 24 h: a tela tenta de novo em 5 min |
| `utils/trava_acoes.py` | Trava do número de ações fixo quando chega balanço novo |
| `utils/isolamento.py` | Limite de tempo por etapa/ticker, disjuntor de fonte fora do ar e relatório da rodada |
| `utils/checagem.py` | Checagem barata de documento novo (índice SEC `submissions` / IPE da CVM) antes de qualquer chamada paga |
| `utils/numeros_yahoo.py` + ramo `dados-fechamentos` (`numeros/`) | Biblioteca dos números que só o Yahoo tem (lucro e receita sem fonte oficial, ações, dívida, estimativas): salva no fim do pregão, revisa no dia seguinte; ver seção 6 |
| `utils/fechamentos.py` + ramo `dados-fechamentos` | Biblioteca de fechamentos diários (robô `fechamentos.yml`); usada quando o Yahoo falha, ver seção 6 |
| `utils/fixos_cvm.py` | Robô dos dados fixos da B3 pelas tabelas ITR/DFP da CVM (`fixos-cvm.yml`, por PR), ver 3.9 |
| `utils/trimestre_cvm.py` + `utils/trimestre_br.json` | Lucro e receita do último trimestre x mesmo trimestre do ano anterior na B3 (CVM), ver 3.8 |
| `utils/lucro_anual_cvm.py` + `utils/lucro_anual_br.json` | Lucro por ação de cada ano da B3 pelas DFPs da CVM (mesma rodada `fixos-cvm.yml`, por PR), ver 3.9 |
| `utils/dados_fixos.py` | Ações, lucro, dividendo, patrimônio (fonte oficial) |
| `utils/biblioteca.py` | Cache de dados pesquisados via Perplexity (só com fonte oficial) |
| `utils/divergencia.py`, `utils/revisao_pr.py` | Issues de divergência e as 5 travas dos PRs automáticos (CLI: `--arquivo`/`--base`) |
| `utils/busca_nome.py` | Busca pelo nome da empresa na caixa de tickers (só acha o ticker; nenhum número) |
| `utils/pr_robo.py` | PR dos robôs de guidance, fila e lista da biblioteca: junta o que espera no PR aberto com o que a rodada achou |
| `utils/pendente.py` + `pendente/*.json` (não versionado, ver 6.2) | Rascunho de ticker novo/atualizado aguardando revisão - "entrada única" |
| `utils/data_oficial_resultado.py` + `utils/ri_dominios.json` | Robô que troca a data estimada do próximo resultado pela oficial (anúncio da empresa na SEC) |
| `utils/proximo_resultado.py` + `.json` | Biblioteca gravada da data do próximo resultado (ticker+trimestre, estimada/oficial); única fonte da tela para essa data |
| `utils/override.py` | Guidance cadastrado manualmente (com fonte) |
| `utils/busca_nome.py` + `utils/codigos_antigos.json` | Busca pelo nome; código que mudou (TRPL4 → ISAE4) oferece os atuais da MESMA empresa (mesmo CNPJ no FCA da CVM), nunca troca sozinho. Empresa comprada por outra fica fora Troca 1 por 1 (INBR32 → INBR34, RI do Inter): `dados_em` diz em que código os dados oficiais ficam; a tela e os robôs de preço usam o novo |
| `utils/banco.py` + `utils/banco.json` | Bloco "Banco" (só bancos; só valores com fonte oficial + página) |
| `utils/fetch_banco.py` | Robô que preenche banco/biblioteca/contábil/dados fixos sozinho p/ banco novo da fila e abre PR |
| `utils/trimestre_bancos.py` + `trimestre_bancos_visto.json` | Robô (dias úteis) que acrescenta o trimestre novo aos bancos já cadastrados e à aba "Banco", em PR |
| `utils/fetch_banco_usd.py` | Mesmo robô, mas pra banco/fintech que reporta em moeda estrangeira (BDR cotado em R$) - grava só em `dados_usd.json`/`banco_usd.json` |
| `tools/gerar_demo.py` → `docs/index.html` | Página de exemplo estática (GitHub Pages) |
| `.github/workflows/` | Robôs (guidance, TTM, fila de tickers, biblioteca, divergência, resumo semanal) |

### Secrets (só o nome; NUNCA o valor no código, log ou neste arquivo)

| Secret | Onde | Para quê |
|---|---|---|
| `SEC_CONTACT_EMAIL` | Streamlit Cloud e GitHub Actions | User-Agent exigido pela SEC (EUA) |
| `CADASTRO_URL` | Streamlit Cloud | Endereço privado do n8n que guarda os cadastros do Beta. Sem ele, não existe tela de entrada |
| `GITHUB_QUEUE_TOKEN` | Streamlit Cloud | Abrir Issues da fila pública (permissão só de Issues) |
| `ANTHROPIC_API_KEY` | GitHub Actions | Leitura de documento quando os padrões de texto falham |
| `PERPLEXITY_API_KEY` | GitHub Actions | Biblioteca própria (último recurso) |

Sem o Secret, a função correspondente fica de fora com aviso. Nunca derruba o app.

---

## 2. Regras travadas (valem para tudo)

### 2.1 Dados
- Todo número da tela tem fonte identificável: Yahoo Finance, Banco Central/SGS, CVM, SEC EDGAR
  ou RI da empresa.
- **Nunca** inventar, estimar por conta própria, copiar número de outro ativo ou travar valor de
  um ativo no código. Tudo sai de regras aplicadas aos dados do ativo buscado.
- Dado que falta: "Dados indisponíveis" / "Sem dado", ou a linha simplesmente some (ver 2.3).
- Na dúvida, TRAVA e pede confirmação. Número "estranho" não é motivo para publicar uma causa.
- Moedas nunca se misturam sem conversão explícita e citada (câmbio da data do anúncio).

### 2.2 Linguagem neutra (app de análise, não de recomendação)
- Nunca mostrar "COMPRAR", "AGUARDAR", "CARO", "Oportunidade", "Evitar", "Cara" como texto.
  `codigo` (COMPRAR/AGUARDAR/CARO) existe só internamente, para cor/classe CSS.
- Nomes das zonas: **"Faixa inferior" / "Zona neutra" (badge: "Neutro") / "Faixa superior"**.
  Régua: "Inferior" / "Neutra" / "Superior". Cores continuam: verde / cinza / âmbar.
- O texto do badge descreve o limite da PRÓPRIA zona do preço:
    - Faixa inferior → "Faixa inferior até [limite de 30%]"
    - Zona neutra → "Faixa neutra a partir de [limite de 30%]"
    - Faixa superior → "Faixa superior acima de [limite de 70%]"
- Modo Crescimento (16/12/2026): nunca "Lynch aprova", "Lynch não compra", "fica de olho",
  "Crescimento aprovado" nem outro texto de juízo. Só a informação: o número, a conta, o período,
  a fonte e os avisos de fato. Única marca visual (pedido do usuário):
  o número do PEG em verde abaixo de 1 e vermelho acima de 1 (referência do Lynch), 1 exato neutro.
  Layout (pedido do usuário): no topo, P/L, PEG, "Crescimento do lucro" (LPA final ÷ inicial, Nx) e
  "Crescimento ao ano", só os dados (sem texto de explicação); os anos da janela do PEG são o
  gráfico nativo "Ano a ano" (27/12/2026, no lugar da lista "Passado"; prejuízo em vermelho). PEG (29/12/2026, pedido do
  usuário): só o número quando existe, sem conta, aviso nem explicação; sem PEG, a tela não diz nada (vale sobre qualquer "com o motivo" abaixo).
  Sem cor quando o lucro oscilou (`oscilou`) ou tem ganho extra (`plLimpo`). Não existe card grande separado do PEG realizado.
- Nunca simular renda ("Se você investir R$ 10.000...").
- Nunca "percentil" nem sigla IFR como título. Card de IFR: "Força - RSI", subtítulo "Últimos 14 dias".
- Nunca a palavra em inglês para operação de curto prazo: sempre "movimento curto".
- Rodapé: "Ferramenta de estudo, não é recomendação de investimento." + "Versão: branch@commit".
- Vale nos 3 modos (23/12/2026): no Quantitativo, OPORTUNIDADE/NEUTRO/CARO é só código interno; a tela mostra
  Faixa inferior/Neutro/Faixa superior e "Etapa N de 3" (nunca "entrada", "comprar" ou "esperar").

### 2.3 Dado ausente
- Linha/barra/card sem dado NÃO aparece vazio nem com 0. Some.
- Teste sempre `is not None`, nunca `> 0` (valor negativo real, como prejuízo, aparece).
- Cards extras (VPA, P/VP, Payout, ROE, Margem líquida, Dívida líquida ÷ EBITDA) somem sem dado; cards do núcleo (P/L, LPA) mostram
  "Dados indisponíveis".

### 2.4 LPA: um só no app inteiro
- O LPA da tela é SEMPRE o **contábil (GAAP) TTM**. Ajustado/recorrente só como linha extra
  `[Ajustado]`, cinza, nunca entra no P/L nem em conta nenhuma. Única exceção: os tiles de guidance do Crescimento, sempre
  marcados (3.3, `guidance_ajustado`).
- Com operações descontinuadas: usa operações CONTÍNUAS; o total fica só como nota.
  Exceção (23/12/2026, caso HON): contínuas reapresentadas só em parte dos trimestres (soma não bate com o acumulado do
  balanço, `base_acoes.continuas_misturadas`): lucro e LPA TOTAIS, os dois do mesmo tipo, com a nota.

### 2.5 Posição real nunca se move (réguas, barras e linhas de referência)

**Regra permanente** (bug relatado pelo usuário com print, 06/12/2026, ex. ABCB4: preço 23,87
aparecendo ACIMA da linha "Média 200d 24,92" na tela, quando 23,87 < 24,92 deveria ficar abaixo -
corrigido em `tela/detalhe.js`, bloco do gráfico dos modos Conservador/Lynch).

- Em qualquer régua, barra ou gráfico com várias marcações (Faixa de preço, MM200, Faixa de 52
  semanas, Zona neutra, "Você está aqui" etc.): o **traço/corte** (a linha ou ponto que representa
  o valor) SEMPRE fica na posição matematicamente real do valor. Nunca se desloca pra abrir espaço
  pra outro rótulo.
- Só o **texto/rótulo** pode se afastar pra não sobrepor o rótulo vizinho (técnica `afastar()` em
  `tela/detalhe.js`, já usada na Faixa de preço - ver 3.2). Quando o texto precisa sair da altura
  do próprio traço, usa um conector visual (linha curta) ligando os dois - nunca deixa o texto
  "solto" sem indicar de qual traço ele é, e nunca move o traço até o texto.
- Antes de aprovar qualquer código novo de régua/gráfico com rótulos que podem colidir (ativo com
  valores próximos, ex. Neutra e Média 200d quase iguais), conferir à mão com um valor real desse
  tipo: a ordem visual das linhas/traços tem que bater com a ordem real dos valores, mesmo quando
  os rótulos precisam se afastar.

---

## 3. Regras de cálculo

### 3.1 Faixa de 52 semanas (modo Quantitativo e fallback)
- Oportunidade até = mínima + 30% da amplitude; fim da Zona neutra = mínima + 70%.
- Validação: mínima 192,59 e máxima 1.255,00 → 511,31 e 936,28.
- Acompanha o período do gráfico: Hoje/1S/1M/1A = 52 semanas; 5A = 260 semanas; Máx. = todo o histórico.

- Preço do dia (22/12/2026): depois do fechamento o Yahoo manda a barra do dia sem `Close` (EUA e Europa).
  `calculos.completar_ultimo_pregao` preenche só essa barra, com o preço regular do próprio Yahoo do MESMO dia e
  dentro da mínima/máxima; sem confirmação, fica o pregão anterior com a data dele. O Comparativo usa o mesmo preço do card.
- Só a cotação se renova sozinha (23/12/2026, pedido do usuário): a cada 60 s roda `cotacao_viva` (`tela/cotacao.js`), que troca
  preço, variação, pré/after e a zona do preço (card, cabeçalho, linha de preço do gráfico). O resto da tela (P/L, DY, quadros, séries)
  fica com o preço de quando abriu. O painel inteiro nunca roda por tempo: a tela esmaecia e voltava ao topo. Só o pregão novo, ou
  o Yahoo voltando depois de fora do ar, refaz a tela uma vez.
- Guarda dos dados (23/12/2026): preço e gráfico do dia ficam guardados 30 s (menos que a volta, senão o
  preço só muda a cada 2 min); balanços, estimativas e gráficos de 1S/1M, 5 min (`dados_lentos`), para não exceder o Yahoo.
- Ficha ou cotação recusada pelo Yahoo ("Invalid Crumb", 23/12/2026): preço oficial e pré/after vêm dos metadados do gráfico
  (`calculos.cotacao_do_grafico`, `fora_do_pregao_do_grafico`), nunca do último preço de 5 min se houver o oficial.
- Pré-mercado e after (23/12/2026, `tela.dados.fora_do_pregao`): só EUA (o Yahoo não traz os da B3), só informativos, nunca
  em conta nenhuma. After só do mesmo dia do preço da tela; pré só até o pregão abrir; madrugada (22h às 6h de Brasília, consulta própria
  em `cotacao_fora_do_pregao`): vale a cotação mais recente das três, renovada a cada volta de 60 s da cotação. A variação tem que
  bater com o preço da tela. Aparece no card, no cabeçalho rolado e na coluna "Fora do pregão" do Comparativo (horário de Brasília).
  B3 (23/12/2026): à noite o dia vem zerado ou nem vem. A barra é montada com o preço regular (com o leilão final) + mínima
  e máxima do gráfico de 5 min, só com os dois do mesmo dia; o último preço dos 5 min nunca vira fechamento da B3.

### 3.2 Faixa do Conservador (padrão da tela e do Comparativo)
- Âncora/Teto = preço médio de fechamento semanal do último 1 ano.
- Faixa inferior até **0,70 × âncora**; Zona neutra até **1,30 × âncora**; Faixa superior acima.
- Sem 1 ano de preços comparáveis (tolerância de 30 dias, `calculos.tem_historico`): sem âncora → usa a Faixa de 52 semanas (3.1).
- Referências visuais (não travam a decisão): limite de 3 anos (0,60 × média 3a), limite de
  5 anos (0,50 × média 5a), MM200. Dividem a zona verde em até 3 tons.
- Traço da âncora (lilás, 16/12/2026) com o valor na legenda abaixo da régua (junto da MM200): fica
  fora do `afastar()` dos números de cima e usa a mesma transformação da bolinha (`remapear`), para
  não empurrar os outros números no celular.
- A barra "Você está aqui" fica na posição proporcional ao preço real dentro da régua
  (mesma transformação `afastar()`/`remapear` aplicada aos cortes). Preço fora da régua encosta na borda.
- Função: `utils.signals.decidir_estado_conservador`; dados em `d.conservadorFaixa`.

### 3.3 Lynch (Crescimento)
- Quadrinho sem dado some do Crescimento (27/12/2026): nunca "—"; vale também para o PEG.
- Sem gráfico nem zona de preço no Crescimento (26/12/2026, pedido do usuário): a Faixa é assunto do Conservador (3.2). As zonas pela MM200
  (`utils.lynch.preco_lynch`) não aparecem na tela. Os trimestres são o gráfico nativo "Trimestre a trimestre" (`components.lpa_chart.pontos_por_trimestre`):
  LPA e receita dos 5 trimestres (SEC) ou LPA dos 4 do TTM (B3); o guidance contábil entra por último, marcado "previsão".
- PEG (16/12/2026): SÓ dado oficial, nunca Yahoo nem analista. PEG = P/L contábil TTM ÷ CAGR do
  LPA anual oficial (SEC 10-K/20-F; CVM na B3) dos últimos 5 anos fiscais (mín. 3 com lucro).
  1 ano de prejuízo na janela sai da conta (avisado); 2+: sem PEG. Próximo ano fiscal entra como
  último ponto SÓ com guidance oficial da empresa CONTÁBIL/GAAP dito no `lucro_tipo`, com ano
  informado (= último realizado + 1) e ações oficiais; ajustado/sem tipo/outro ano fica fora com o
  motivo na tela. Sem PEG (com o motivo) se: P/L não oficial, lucro sem crescer, ou crescimento
  > 100% a.a. (base quase zero). Cíclica = queda ≥ 20% num ano ou crescimento > 50% a.a.: aviso
  na tela. Série anual da SEC sempre na base ATUAL de ações: desdobramento detectado nos próprios
  10-K (mesmo ano com valor n× maior num filing antigo) divide os anos antigos (`desdobramentos_sec`). Tela mostra período (anos fiscais, LPA início → fim) e
  fonte. B3 (23/12/2026): a série anual vem de `lucro_anual_br.json` (3.9); ticker fora dele segue sem PEG. `utils.lynch.peg_realizado`.
- PEG futuro do próximo trimestre (16/12/2026, `tela.modos.peg_futuro_trimestre`): P/L contábil ÷
  crescimento do LPA GAAP guiado pela empresa para o próximo trimestre (ponto médio, 8-K/6-K) contra
  o MESMO trimestre do ano anterior (`contabil_sec.json`, GAAP). Sem anualizar. Só entra guidance com
  base GAAP confirmada (`base_lpa_outlook`: coluna GAAP antes da Non-GAAP; rótulo non-GAAP = fora;
  sem confirmação = fora), em dólar, saído até 120 dias após o último trimestre. Mesmas travas do
  realizado (prejuízo, queda, > 100%, P/L não oficial). Card próprio, não entra no veredito.
- Card de futuro compacto em cascata (19/12/2026, `tela.modos.card_futuro`, substitui o card do PEG
  futuro na tela; nunca em branco, sem bloco de explicação): 1) guidance GAAP oficial válido (mesmas
  travas acima) → "P/L Futuro (pro-forma)" = cotação ÷ (LPA TTM − trimestre que sai + ponto médio do
  guidance), aviso "usa previsão da empresa", sem anualizar; PEG futuro só com crescimento implícito
  (guidance x trimestre que sai) > 0 e ≤ 100%, senão motivo curto ("Base muito baixa"). 2) sem guidance
  GAAP → crescimento realizado = LPA TTM atual x TTM de 12 meses atrás (8 trimestres GAAP: os 4 de
  `trimestres_anteriores` + os 4 do TTM; nunca o LPA do ano fiscal), PEG realizado só se 0-100%.
  3) nem isso → só o P/L TTM com o motivo curto. Entradas, período e fonte sempre visíveis.
  Tela (19/12/2026, pedido do usuário): a regra 1 NÃO tem card avulso. Grade do Crescimento em fileiras:
  1) "LPA 12 meses" (o mesmo LPA do P/L) | "P/L", sempre que houver LPA; 2) só com guidance GAAP válido,
  "LPA c/ guidance (trimestre)" (`cardFuturo.lpaProForma`) | "P/L guidance (trimestre)" (`plFuturo`);
  3) logo abaixo da 2 e só junto dela, referência "LPA guidance anualizado (trimestre)" (`lpaGuiaAnual` =
  ponto médio do guidance do trimestre × 4) | "P/L guidance anualizado" (`plGuiaAnual` = cotação ÷ esse LPA);
  "anualizado" nos dois rótulos (conta nossa, não projeção anual da empresa); não muda a regra 1 nem o
  P/L guidance pro-forma; depois PEG realizado e crescimento. Valores lidos de `card_futuro` (fórmula não se repete no JS).
  Datas na grade (19/12/2026, pedido do usuário): a bolinha "Atualizado em" fica SÓ no tile "LPA 12 meses" (data do
  TTM gravado, `d.atualizacao`; sem data, sem bolinha). A cor (23/12/2026, `situacao_balanco`) diz se o último balanço
  divulgado já está na conta, nunca a idade da gravação: verde = sim; amarela = um novo pode já ter saído; vermelha =
  saiu (data oficial ou comunicado já lido) ou o prazo legal acabou, e ainda não entrou. O tile "LPA c/ guidance" leva "Próximo resultado: DD/MM/AAAA
  (previsto)" (sem "(previsto)" quando oficial). Essa data sai SÓ da biblioteca gravada `utils/proximo_resultado.json`
  (`utils/proximo_resultado.py`): a tela nunca busca o Yahoo ao vivo; sem entrada, a linha some. Entrada de
  ticker+trimestre gravada nunca é sobrescrita por nova estimativa do Yahoo (o robô só consulta o Yahoo se não há
  entrada); a única troca é estimada -> oficial (`gravar_oficial`, com fonte da empresa).
  Quem faz a troca (19/12/2026, `utils/data_oficial_resultado.py`, em passo próprio da rodada diária,
  `datas-oficiais`, que roda sempre, antes do guidance e sem depender dele): só para ticker com entrada ESTIMADA do trimestre do guidance GAAP vigente; lê o 8-K/6-K (e exhibit) da
  própria empresa na SEC arquivado depois do guidance; exige verbo de futuro + "results/earnings" + mesmo trimestre
  (e ano fiscal, se citado) + "on/for <data>"; só grava com link https sec.gov/cvm.gov.br (Yahoo/agregador nunca);
  oficial igual à estimada também grava (muda o status). Sem anúncio, a estimativa fica.
  RI (19/12/2026, autorizado pelo usuário, `utils/ri_dominios.json`: 1 domínio por ticker, só com confirmação escrita):
  o RI serve para ENCONTRAR a data (candidata), a SEC CONFIRMA. SEC com a mesma data -> oficial com as 2 fontes; SEC com
  data diferente -> vale a SEC e a divergência vai ao relatório; SEC sem nada -> segue estimada, `ri_pendente` na entrada
  (relatório 1 vez, de novo só se mudar). Data só de RI nunca é oficial; só o domínio exato/subdomínio do PRÓPRIO ticker
  (Yahoo, agregador, RI de outra empresa, domínio parecido: recusados); sem domínio registrado, só a SEC. O arquivo vai para a main
  por PR (`proximo-resultado/revisar`), nunca direto.
  Validação na gravação (19/12/2026, `utils/proximo_resultado.py`; estimada e oficial): fonte obrigatória e não
  vazia (a estimativa do robô leva origem + data da coleta); data DD/MM/AAAA real, não passada e em até 200 dias.
  Inválida não grava (entrada gravada nunca é sobrescrita por estimativa, então erro travaria para sempre).
  Sem guidance GAAP válido, o tile não existe (nunca vazio). PEG futuro barrado: nada na tela. Regra 2 em card
  próprio; regra 3 sem card nenhum na tela (o P/L de 12 meses já está no tile P/L).
- A aba CRESCIMENTO abre também sem PEG (24/12/2026, pedido do usuário); só fica desabilitada sem P/L e
  sem LPA (modo salvo "lynch" abre no Conservador só naquela tela, sem apagar a escolha). Vale nas 2 metades.
- Empresa que só dá guidance trimestral AJUSTADO (24/12/2026, caso SNDK, `tela.modos.guidance_ajustado`): as fileiras 2 e 3 aparecem
  com a mesma conta da regra 1. Se a própria empresa informa quanto deixou de fora, desconta esse valor (÷ ações diluídas do
  guidance) e o rótulo é "sem o ajuste"; senão, "[Ajustado]". A conta e a fonte ficam na tela. Nunca gera PEG nem entra no P/L
  principal ou no TTM; nenhum desconto é estimado.

### 3.4 Simons (Quantitativo)
1. MM200 com preço e distância %.
2. Classificação pela Faixa de 52 semanas + MM200.
3. Dias de queda desde o topo (últimos 10 pregões) → etapas (na tela, "Etapa N de 3") só na Faixa inferior:
   2-3 dias 1/3, 4-6 dias 2/3, 7+ 3/3. Abaixo da MM200 com média caindo: 4-6 dias 1/3, 7+ 2/3,
   última parte só com preço acima da MM200 ou média parando de cair. Fora da tela desde 23/12/2026 (pedido do usuário):
   o cálculo continua em `utils/simons.py`.

4. Bloco "TICKER x ÍNDICE" (23/12/2026, pedido do usuário; só no Quantitativo, `tela.series.indice_nas_series`), no lugar
   do gráfico de preço (que só volta sem índice).
   Limpeza (23/12/2026, pedido do usuário): MM200 e classificação só no texto do topo; "Tendência", "Mínima e máxima"
   e a régua fixa não aparecem no Quantitativo.
   B3 → Ibovespa; Nasdaq → Nasdaq; NYSE/AMEX → S&P 500; outra bolsa ou sem dado: o bloco some. Mostra as duas variações % desde o MESMO começo do período e a diferença em pontos.
   Dividendos (26/12/2026, pedido do usuário): o Ibovespa é índice de retorno total (B3), então contra ele a ação entra com dividendos
   reinvestidos em todos os períodos (`s.acao`, pelo Adj Close, igual ao "Ret. 5a %"); S&P 500 e Nasdaq são só preço, e a ação também;
   a aba 10D e a tabela por dia saíram em 24/12/2026 (pedido do usuário): o Quantitativo abre na "Mín." e, sem os 12 meses, no 1M.
   A diferença sai dos números escritos na tela.
   Média das mínimas em todas as abas (26/12/2026, pedido do usuário, `mediasNaEscala`): a do item 8, escrita sob a ação e o índice com a
   distância de hoje, e tracejada na altura real, só sobre os últimos 12 meses. Longe demais da escala (Hoje, 1S) ou no Máx.: só escrita, com
   aviso. Na "Mín." e na "Alta" há a diferença em pontos entre as duas distâncias, sem cor: não é ganho nem perda contra o índice.
   O último ponto de Hoje/1S/1M é o preço do card; pregão encerrado usa o fechamento OFICIAL do índice, nunca o último de 5 min
   (sem o leilão: Ibovespa de 23/12/2026 saía 166.430 em vez de 166.987).

   **Só os últimos 12 meses** (24/12/2026, pedido do usuário): itens 5 a 8 usam o mês atual + os 11 anteriores; nada de anos antigos.

5. Bloco "Quedas e altas de 4% contra o índice" (23/12/2026, regra do usuário, `tela/quedas_indice.py`): pregões FECHADOS em que a ação
   foi 4 pontos ou mais pior (queda) ou melhor (alta) que o índice no mesmo dia (provento do dia somado de volta). Os dois cartões trocam
   o lado: tabela do item 8, a linha do item 6 e "O que veio depois" (5 e 20 pregões, sempre ao lado de um dia qualquer; menos de 10 casos:
   some; menos de 30: avisa). Sem lista de dias (24/12/2026, pedido do usuário). Nunca vira sinal.
6. Dias em que o índice caiu ou subiu 1% ou mais: só uma linha no item 5, com o número de dias e a média simples do índice e da ação (o
   bloco próprio saiu em 24/12/2026, pedido do usuário: repetia o item 8). Ordem da aba: preço e classificação, gráfico, item 5, item 7.
7. Bloco "Queda desde o topo" (23/12/2026, pedido do usuário): distância de hoje até o maior FECHAMENTO de 52 semanas, ação e índice.
8. Quadro "Média das mínimas de 12 meses" e, nas altas, "Média das máximas" (24/12/2026, regra do usuário, `media_dos_extremos`; substitui as 4 tarjas; fica dentro do bloco das quedas de 4%): em cada mês, o menor
   fechamento da ação entre os dias 4 pontos ou mais piores que o índice (mês sem nenhum: 3, depois 2, depois 1; sem nenhum, o menor
   fechamento do mês) e o do índice entre os dias de queda de 1% ou mais (sem nenhum, o menor do mês). Sempre 12 números; a média é
   simples. Tarja em cada uma, na tabela (vermelha nas
   mínimas, verde nas máximas). As máximas são a mesma regra ao contrário (maior fechamento nos dias de alta) e só informam. Gráficos (0% = a
   média de cada um, um ponto por mês) nas abas "Mín.", a primeira, e "Alta", a última, só no Quantitativo. Critério do Quantitativo no Estudo
   (28/12/2026, pedido do usuário, `quedas_indice.entrada_e_fundo`, `estudo.entrada`): ação E índice na ENTRADA, no último pregão fechado. Ação: a média só das quedas mais fundas entre as 12 marcadas (em pontos contra o índice no mesmo dia, até a véspera),
   nos EUA nunca acima da Faixa inferior; índice: a média das 12 mínimas dele. Um só: "Tocou por um lado", não passa. "Fundo 12 meses" (menor fechamento do período, o mesmo da entrada: 30/12/2026, pedido do usuário; era de 3 meses e ficava acima da entrada) e
   "7 dias atrás" (7 pregões) só informam. As 2 barras usam a mesma escala, com a entrada alinhada. Em 10 anos (127 ações): os dois juntos, 68% venceram
   o índice em 1 ano (44 casos, 13 meses); um ou outro, 62% (77 de 78 casos, não filtra); dividir entre entrada e fundo não melhorou. Menos de 12 meses de pregões: sem o bloco. Teste em 188 ações, 2023-2026, só com o
   que se sabia em cada dia: venceu o índice em 61% (3 meses), 55% (6) e 56% (12), contra 49%, 48% e 46% de um dia qualquer; poucos
   períodos de queda na amostra. No histórico longo a vantagem encolhe: 12 meses depois, 56% x 54% (2007-2016) e 52% x 49%
   (2017-2025), só com ações que existem hoje; 13 fórmulas alternativas não foram claramente melhores. É filtro de estudo, nunca sinal.
   Na B3 (`_entrada_brasil`) a entrada da ação usa o preço ajustado pelos dividendos (o Ibovespa já os inclui) e volta ao preço da tela; a Faixa
   inferior não a limita (`semLimite`). Fundo e "7 dias atrás" são fechamentos reais.

- Estudo na B3 (28/12/2026, pedido do usuário, `estudo.MODULOS_BR`): 1º Crescimento, 2º Quantitativo, 3º Dividendos (pagos em 12 meses, antes do
  imposto, ≥ 4% do preço; o mesmo DY do Comparativo). O Conservador, com os mesmos 30%, só informa, no fim. Em 10 anos (56 ações, sem bancos, 1 ano, contra
  o Ibovespa, com dividendos): com a queda de 30%, 29% venceram (34 casos); sem ela, 61% (102); sem ela e com 4% de dividendos, 71% (51 casos, 21
  meses). O limite de 4% foi escolhido depois de ver o resultado. EUA não mudam. Dividendos não têm aba própria: valem no Estudo e no Comparativo.
- "Juros do Brasil" no Estudo (28/12/2026, pedido do usuário, `utils/juros_br.py`): só informa. Selic meta, IPCA de 12 meses e meta (SGS); previsão da
  Selic por reunião e do IPCA (Focus, mediana); última decisão contra a previsão da véspera; datas em `utils/agenda_copom.json` (Comunicado 45.452; incluir
  2028 no fim de 2027). B3 (juros futuros) recusa leitura automática: no lugar, "Juro de 2 anos" = Tesouro Prefixado de vencimento mais perto de 2 anos (arquivo diário do Tesouro
  Nacional), contra o mesmo título 3 meses antes; nunca chamar de juro futuro da B3. Focus, 2016-2026: direção certa em 91% (reunião seguinte) e 83% (4 à frente);
  a direção prevista não separou quem venceu o Ibovespa, por isso não é regra.
  Banda da meta (29/12/2026, pedido do usuário): 1,50 a 4,50% (Resolução CMN 5.141/2024), só enquanto a meta do SGS for 3,00%; diz se a inflação está
  dentro, acima ou abaixo. Nos EUA, no lugar de "Expectativa: Parada", o juro do título de 2 anos hoje e há 3 meses (H.15); "estável" = mudou menos de 0,25.
- "Final: juros dos EUA" no Estudo (28/12/2026, pedido do usuário, `utils/juros_eua.py`): só para ação dos EUA que chega à 3ª
  etapa; só informa, nunca aprova nem reprova. Faixa e expectativa do Fed (título de 2 anos, corte de 0,25 ponto); chance por
  reunião = conta do app com os contratos futuros ZQ (Yahoo), dito em "Como ler o Estudo". Agenda em `utils/agenda_eua.json`,
  só com data oficial (Casa Branca/PFEI e Fed), a renovar no fim de cada ano. Parte que não veio some.

### 3.5 Tendência e Força
- Direção da tendência (distância preço ÷ MM200): < −5% "Baixa"; −5% a +5% "Equilíbrio"; > +5% "Alta".
- Régua de Força da tendência (−30% a +30%): Baixa < −10% | Equilíbrio −10% a +10% | Alta leve
  +10% a +20% | Forte > +20%. "Alta leve"/"Forte" NUNCA são usados como Direção.
- Força (IFR 14d), padrão de mercado: Muita venda < 30 | Venda 30-40 | Neutro 40-60 | Compra
  60-70 | Muita compra > 70. O texto usa as MESMAS faixas da régua.
- Comparação com 7 pregões atrás só com histórico suficiente; sem ele, não inventa.

### 3.6 Graham e regra de prejuízo
- LPA dos últimos 3 anos: 1 ano negativo sai da média ("Ano de prejuízo excluído"); 2+ → não calcula.
- Graham atual = √(22,5 × LPA 12m × VPA); médio = √(22,5 × LPA médio 3a × VPA). Usa o MENOR.

### 3.7 P/L e Lucro por ação
- P/L = cotação ÷ LPA contábil TTM.
- Conservador sem lucro repetido (27/12/2026, pedido do usuário): não existem mais os blocos "Preço pelo lucro" (preço teto) e
  "Lucro e Preço vs Lucro". Lucro, médias, previsão e a fonte ficam no Crescimento; P/L atual e médio, nos Indicadores; "Dividendos" é
  bloco próprio, com barras por ano (até 5 anos do calendário, data ex, Yahoo; `calculos.dividendos_por_ano`; ano em curso "até hoje") e as
  linhas de 12 meses abaixo. Com prejuízo em 12 meses, o P/L diz "Não se aplica".
  Abaixo das barras (01/01/2027, pedido do usuário): os 4 últimos dividendos (`calculos.ultimos_dividendos`: dia = pregão anterior à data ex do
  Yahoo; valor antes do imposto, até 4 casas) e o próximo pagamento (`utils.agenda.proximo_pagamento`, as regras da Agenda). Sem dado, a linha some.
- Mesmo setor (01/01/2027, pedido do usuário, `utils/setores.py` + `setores.json`): no Crescimento, a empresa aberta e outras do mesmo negócio (até 5
  linhas). Classificação pelas NOSSAS regras, `tela.estudo.ordenar`, a das Listas FINTAI: etapas, sem ressalva, fora de alerta e o desempate do país; o
  setor inteiro é classificado e a aberta aparece sempre. P/L é o real; lucro é o limpo (o que decide a etapa), na falta o oficial, com o nome na nota;
  receita só fora de banco e seguradora. Acima de 300%, "+ de 300%". Grupos montados à mão (o Yahoo separa CYRE3 de CURY3), uma ação por empresa; sem
  par, sem quadro. Números das outras: resumo do robô da noite (`estudo/setores.json` no ramo `dados-estudo`), com o dia escrito; mais de 7 dias, somem.
- Sobre a empresa (01/01/2027, pedido do usuário, `utils/sobre.py` + `sobre.json`): no cartão do preço (Crescimento e Conservador), uma frase simples do que a
  empresa faz e o valor de mercado. Frase nova só com aprovação do usuário, até 95 letras, sem juízo; sem frase cadastrada, não aparece. Valor = todas as ações x
  preço: na B3, total emitido da CVM (tesouraria incluída), ON e PN cada uma com o seu preço, unit em units; nunca o `marketCap` do Yahoo (TAEE11 saía 3x maior).
  EUA e BDR: total de todas as classes do Yahoo. Sem a quantidade ou o preço da outra classe, a linha some.
- Comparar no setor (01/01/2027, pedido do usuário, `utils/preco_setor.py`): no Crescimento, a variação em % da ação aberta, desde o mesmo dia, em 1M, 6M, 1A (padrão) ou 5A; a pessoa toca nas
  empresas do setor (`setores.json`) e vai adicionando, até 4. Petroleira já abre com o Brent (em dólar, sem conversão). Botão "Com dividendos": ligado de início
  na B3, desligado nos EUA; é a mesma conta do Retorno (reinvestidos, antes do imposto), com o "só o preço" junto.
  Linhas nativas (Altair), sem afirmar que um puxa o outro. Sem preço desde o começo, a empresa não vira linha: a tela diz qual. Sem par, sem quadro.
- Consenso com menos de 3 analistas: avisar que é pouco confiável e não desenhar a barra no gráfico de lucro. Consenso em moeda
  diferente da cotação (o Yahoo informa em `currency`: XP em reais, BABA em yuan) ou com zero analistas: não aparece (24/12/2026).
- PN que recebe 10% a mais que a ON (BRAP4, USIM5, BBDC4; na BBDC3 a ON recebe menos): LPA e P/L são os do papel, pela proporção do próprio
  balanço mais recente (`fator_da_classe`; Bradesco em `classes` de `contabil_br_config.json`). Ações totais não mudam.
- Patrimônio negativo (AZUL3): sem P/VP e sem ROE; o valor patrimonial por ação negativo aparece.
- LPA do Yahoo mais de 50 vezes o preço da ação é erro da fonte (AZUL3 após o grupamento): fica sem dado.
- Fechamento 10 vezes maior ou menor que o anterior é preço em outra escala (grupamento que o Yahoo não registrou: AZUL3; cotação que passou a ser por 100 ações: RAIZ55): o
  histórico começa depois do salto (29/12/2026, `calculos.cortar_outra_escala`). Nunca adivinhar o fator; sem pregões suficientes, a média some.
- Ação com menos de 12 meses (ou de 5 anos) de preços: o gráfico e o mínimo/máximo dizem "desde DD/MM/AAAA", nunca "em 12 meses" (29/12/2026,
  pedido do usuário; mesma tolerância de 30 dias da âncora, `calculos.tem_historico`).
- Mudança de escala com documento oficial (29/12/2026, `utils/escala_preco.json`, com fator, conta, fonte e link): os preços antigos são
  convertidos em vez de cortados (AZUL3: grupamento e cotação por 1.000.000; RAIZ55: cotação por 100 ações desde 03/11/2026). Preço por
  lote: P/L e P/VP usam o preço de 1 ação, a tela diz "preço de 100 ações". Entrada nova só com ofício da B3, CVM ou RI.
- Estudo, etapa Crescimento: prejuízo em 12 meses reprova pelo LPA (com prejuízo o P/L vem vazio); sem LPA de 12 meses, "sem dado", nunca "passa".
- P/L médio 12m só com bases compatíveis (série trimestral batendo com o LPA 12m em até 10%).

### 3.8 TTM contábil
- TTM = 4 trimestres REAIS somados. Guidance nunca entra no TTM.
- 4º tri = ano − 9 meses, exceto quando o release divulga o 4º tri explicitamente (`utils/q4_release.json`).
  Vale o DILUÍDO do quadro de resultado (o texto do comunicado às vezes cita o básico: IONQ, SOUN). Empresa que desdobrou depois do
  comunicado não entra (SNDK): esse valor não é convertido para a quantidade de ações atual.
- Ano fiscal completo com LPA anual oficial no 10-K → TTM = o próprio anual.
- Base de ações (23/12/2026, `utils/base_acoes.py`, só EUA): LPA de antes de desdobramento/grupamento é convertido para a
  quantidade de ações atual ANTES de qualquer conta (fator = quantidade média de ações do mesmo período em 2 filings da SEC,
  confirmado pelo LPA). Só fato de balanço periódico (nunca DEF 14A). Ano − 9 meses usa os 9 meses da época do balanço anual.
  Lucro e LPA têm de cobrir os MESMOS trimestres; sinais opostos = LPA não gravado (pendência). Mudou essa conta: subir
  `REGRA_TTM` em `utils/ttm_auto.py`, que refaz cada ticker uma vez.
- A janela de 4 trimestres NUNCA retrocede: se a fonte só tem trimestres mais antigos que o já
  salvo, tenta o press release do trimestre novo; sem achar, mantém o anterior.
- Desdobramento DEPOIS do último documento da SEC (24/12/2026, caso SNDK 8:1): a tela divide os valores por ação pelo fator
  do histórico de preço e diz isso na fonte (`utils/base_acoes`: LPA 12m, anual, guidance trimestral, nº de ações e dividendo dos dados fixos). O
  arquivo gravado fica como a empresa publicou. Só EUA.
- Calendário de 12/12/12/16 semanas (COST, PEP; 24/12/2026): 9 meses = 245-285 dias e até 125 dias entre fins de trimestre
  (`base_acoes.NOVE_MESES`/`ENTRE_TRIMESTRES`, nos dois robôs). Trimestre faltando (> 160 dias) continua recusado.
- Empresa sucessora na SEC (XOM; 24/12/2026, `base_acoes.CIK_ANTERIOR`): soma o histórico do cadastro anterior; só entra CIK com a
  sucessão declarada em 8-K12B. O link de cada trimestre aponta para o cadastro que entregou o documento.
- Mais de uma classe de ação (V, BRK-B; 24/12/2026, `utils/lpa_por_classe.py`): LPA publicado para a classe do ticker, lido no arquivo de
  dados de cada 10-Q/10-K. Berkshire não publica diluído: vale o "por ação equivalente classe B". Nunca pelo texto do comunicado.
- Sem cotação verificada, sem P/L (`pl_status = "cotação pendente"`).
- Fonte, nesta ordem: release no RI > 8-K/6-K na SEC > CVM/ITR.
- B3: `utils/contabil_br.json` (linha configurada em `contabil_br_config.json`, sempre a contábil). Sem linha configurada
  (24/12/2026, `tela.dados.lucro_12m_cvm`): lucro de 12 meses ÷ ações totais das tabelas ITR/DFP (`dados_fixos.json`, `origem`
  `cvm_tabelas`); conta como P/L oficial para o PEG. Yahoo só quando não há esse registro, o balanço passou de 230 dias ou houve
  desdobramento/bonificação depois dele.
  EUA: `utils/contabil_sec.json` (LPA diluído GAAP).
  Estrangeira que publica em dólar e GAAP (ARM, 27/12/2026): o robô lê 6-K e 20-F como 10-Q e 10-K (`base_acoes.FORMS_BALANCO`). Em euro (ASML): o
  6-K não tem os dados digitais da SEC, então os trimestres são gravados à mão, cada um convertido pelo EUR/USD do dia do anúncio, com `lpa_eur` e
  `taxa_cambio` guardados; trimestre novo precisa ser incluído do mesmo jeito.
  TSM e NU (29/12/2026): também 6-K sem dados digitais, gravados à mão, mas já em US$ no documento (TSM: lucro por ADR do comunicado; NU: demonstrações
  IFRS, 4º tri = ano − 9 meses), com `norma: IFRS`. TSMC34 e ROXO34 usam da mesma empresa só os percentuais do trimestre e o sinal do lucro de 12 meses
  (`tela.dados.PAPEL_NOS_EUA`), nunca valor em dólar. A inadimplência do NU é a gravada no ROXO34.
- Todo registro leva `last_updated`, `updated_by`, `source_date`; nunca apagar essas marcações.
- 5º trimestre (16/12/2026, `quinto_trimestre_sec`, só EUA): o registro da SEC guarda também
  `trimestre_ano_antes` (LPA GAAP do mesmo trimestre do ano anterior ao último) e `receita_trimestres`
  (5 trimestres de receita), cada um com link do filing. NUNCA entram no TTM. Servem só para os
  quadrinhos "Receita/Lucro por ação no trimestre" (último x mesmo do ano anterior), que nunca usam o
  Yahoo: sem o dado oficial, somem. Gráfico "Trimestre a trimestre" (3.3): os 5 trimestres (o do
  ano anterior + os 4 do TTM), com LPA e receita de cada um; sem o 5º, mostra os 4.
- Trimestre x mesmo trimestre do ano anterior na B3 (24/12/2026, pedido do usuário, `utils/trimestre_cvm.py` → `trimestre_br.json`,
  mesma rodada `fixos-cvm.yml`, por PR): lucro da controladora em R$ TOTAIS e receita (conta 3.01), as duas colunas do MESMO ITR
  (4º tri = DFP − 9 meses). Banco vem em IFRS (o `contabil_br.json` segue outra norma): serve só para esta comparação, nunca entra
  em LPA, P/L ou TTM. Empresa sem o ticker certo no cadastro FCA (CSNA3, BPAC11...): CNPJ em `EMPRESAS_SEM_CODIGO`, com o nome
  conferido no ITR. Ano anterior com prejuízo, sem receita ou com operação descontinuada: sem %, com o motivo.
  Sem `trimestre_ano_antes`, a tela usa o último de `trimestres_anteriores` se terminar ~1 ano antes (24/12/2026, ORCL/UNH). O ano
  anterior sai sempre da mesma linha do XBRL do TTM (ABNB) e é completado mesmo com o TTM mantido pelo comunicado (CTAS/NKE).
  `utils/lucro_eua.py` relê todo dia o registro sem comparação anual e grava só o campo que falta.
- Lucro pelo comunicado (24/12/2026, `utils/lucro_do_comunicado.py`, só EUA): resultado já divulgado no 8-K e ainda sem 10-Q/10-K entra no
  TTM. O número só vale com PROVA na própria linha: a coluna do ano anterior (ou do trimestre anterior) tem de ser igual à do balanço oficial.
  Linha ajustada, valores que discordam, operações descontinuadas ou data não encontrada: não grava, espera o balanço. Registro leva
  `do_comunicado`; quando o 10-Q/10-K sai, é ele que vale.
- Receita do comunicado (29/12/2026, `lucro_do_comunicado.ler_receita`): trimestre novo que vem do 8-K, antes do 10-Q/10-K, traz também
  a receita, SÓ se a coluna do ano anterior bater com a receita oficial da SEC; linhas que discordam (ajustada, orgânica): nenhuma vale.
  Receita e `lucro_limpo` já conferidos do mesmo último trimestre não somem quando o robô relê.
- `lucro_12m_total` (29/12/2026, `lucro_12m_sec`, só EUA): lucro líquido da empresa, em US$, nos MESMOS 4 trimestres do LPA (com
  descontinuadas, só as que continuam). Só grava se lucro ÷ LPA combinar com a média de ações da SEC (0,80 a 1,25); senão fica sem.
  Alimenta o cartão "Lucro líquido (12 meses)"; nunca entra no LPA nem no P/L.
- `trimestres_anteriores` (19/12/2026, `trimestres_anteriores_sec`, só EUA): os 4 trimestres GAAP do
  XBRL imediatamente anteriores aos 4 do TTM (4º tri pela mesma REGRA 3), com accession e link. NUNCA
  entram no TTM; só alimentam a regra 2 do card de futuro (TTM de 12 meses atrás). Faltou um: não grava.

### 3.9 Dados fixos (ações, lucro, dividendo, patrimônio) e Indicadores
- Só fonte oficial (CVM para B3, SEC XBRL para EUA), nunca Yahoo. Gravado em
  `utils/dados_fixos.json` (versionado), sem recalcular todo dia. A tela só LÊ esse arquivo (29/12/2026): quem grava
  são os robôs, por PR. Ação dos EUA fora dele é lida da SEC na hora e fica só no cache do app.
- B3 (23/12/2026, `utils/fixos_cvm.py`): a tela nunca lê PDF na hora; o robô preenche `dados_fixos.json` pelas tabelas
  ITR/DFP da CVM, por PR, e só regrava o que ele mesmo gravou (`origem`). Fora: banco, unit, BDR, operação
  descontinuada, desdobramento depois do balanço. Linha zerada da controladora = não preenchida (vale o individual),
  nunca lucro zero. Escala das ações sempre conferida. Dividendo por ação fica vazio (não consta das
  tabelas) e o DY desses tickers segue sobre o Pago (`dividendoForaDaFonte`), sem Payout.
- EUA (23/12/2026): saiu trimestre novo na SEC, a tela refaz lucro, ações e dividendo no período novo (só na tela; o
  arquivo muda por PR, no mesmo robô). O card do lucro mostra até quando ele vai e avisa se o LPA já é mais novo.
- Lucro por ação de cada ano da B3 (23/12/2026, `utils/lucro_anual_cvm.py`): o básico que a empresa informou na DFP, na
  classe do ticker, na quantidade ATUAL de ações. Desdobramento só com duas provas (dois documentos seguidos + evento do
  Yahoo). Bonificação que a empresa não levou para os anos antigos (29/12/2026, `_bonificacao`, BRAP4/KLBN4/FIQE3): as ações
  que o LPA supõe (lucro ÷ LPA) são comparadas com as da empresa (CVM); só desconta se a diferença bater em até 1% com um
  evento conhecido, e o ano leva `bonificacao`; diferença sem evento não mexe em nada.
  Operação descontinuada (29/12/2026, `SO_CONTINUAS`: CPLE3, CXSE3, TOTS3 e UGPA3; MOTV3/EQTL3 fora, só separam 2024-25): o ano fica com a parte que continua, pela proporção do
  balanço individual (parte da controladora); o total fica em `lpa_total`. Sem essa separação, não mexe. Documentos que se contradizem tiram o ano e os anteriores; o último ano precisa bater com o ITR seguinte.
  Unit/BDR não entram. Desdobramento depois de gravado: a tela esconde a série até o robô regravar.
- Ações = total emitido (ON+PN+Units), nunca free float nem tesouraria. EUA (24/12/2026, caso DELL): total de TODAS as classes,
  da SEC; o `sharesOutstanding` do Yahoo é só a classe do ticker, nunca usar sozinho (`tela.dados._acoes_eua`).
- Para ticker configurado em `contabil_br_config.json`, reusa ações e lucro de `contabil_br.json`.
- Número de ações FIXO (24/12/2026, `utils/trava_acoes.py`): `acoes` em `contabil_br_config.json` leva `acoes_em` (data do
  balanço de que ele é). Trimestre mais novo só usa o número fixo se o capital informado à CVM (ITR/DFP) não mudou mais de
  0,1% entre as duas datas; mudou, faltou ou não deu para ler: não calcula, mantém o LPA anterior e avisa no PR do TTM.
  `acoes_sem_tesouraria` (ITUB4, BPAC11) confere também sem tesouraria; `acoes_derivadas` (BRSR6) revisa a cada balanço.
- Fórmulas fixas: `LPA = lucro_12m / acoes`; `P/L = cotação / LPA`; `DY = dividendo_12m / cotação`;
  `VPA = patrimonio / acoes`; `P/VP = cotação / VPA`; `ROE = lucro_12m / patrimonio`;
  `Payout = dividendo_12m (por ação) / LPA`; `Margem líquida = lucro_12m / receita dos MESMOS 4 trimestres`;
  `Dívida líquida ÷ EBITDA` = a mesma conta do alerta de risco (`utils/balanco_cvm.py`, `indicadores_12m`).
- Margem e dívida (23/12/2026) só para quem está em `balanco_cvm.json` (tickers liberados pelo usuário, 1 por vez). VPA para
  todos com patrimônio e ações oficiais na moeda da cotação. Sem dado, o card some.
- Unit (24/12/2026, `utils/fixos_cvm.py`): composição lida do cadastro FCA da CVM; ações, LPA e VPA ficam por UNIT, a base da cotação (a tela
  mostra o total de ações e a divisão). PN que recebe 10% a mais que a ON (SAPR11): `lucro_por_papel_fator`. BDR segue fora.
- Operação descontinuada na B3 (24/12/2026, `CONTINUAS` em `utils/fixos_cvm.py`): lucro só do que CONTINUA, e só nas empresas em que as notas
  provam que o balanço anual e o ITR seguinte separam os mesmos negócios. O valor que saiu aparece no card "Lucro líquido (12 meses)".
- Valor extraordinário dentro do lucro (24/12/2026, `utils/avisos_lucro.json`): só um aviso de fato no topo, com link e página do balanço. Não
  entra em conta nenhuma e some quando o trimestre sai dos 12 meses.
- Dividendo: "Pago" (Yahoo, 365 dias) e "Declarado" (CVM, 4 trimestres) são conceitos diferentes
  e aparecem juntos, explicados, nunca como se fossem a mesma conta.
- Tudo aparece num card só, "Indicadores". Não existe mais o bloco "Dados fixos".
- Nunca calcular "preço do ADR em USD" por câmbio: ADR só com cotação real do ticker do ADR.

- **Lucro limpo (28/12/2026, pedido do usuário; B3 e EUA)**: no Crescimento do Estudo, além do lucro oficial, o lucro do trimestre
  antes do imposto e sem itens pontuais também tem de subir o mínimo (10%; financeira 5%). Só cresceu pelo imposto ou por ganho pontual:
  "Não atendida", com o motivo; banco: "Atendida com ressalva". O lucro antes do imposto vem do robô da CVM (`trimestre_br.json`); o item pontual
  entra à mão em `avisos_lucro.json` com `no_trimestre`, `valor` e `valor_antes` (do mesmo trimestre um ano antes), sempre antes do imposto,
  com fonte, link e página. Só compara trimestres: nunca entra no LPA, no P/L nem no TTM. `utils.trimestre_cvm.lucro_limpo`.
  Conferência automática (28/12/2026, `sem_explicacao`): ação que passa na receita e tem 30%+ do lucro antes do imposto que a alta da receita não
  explica entra em "Conferir no balanço" no PR semanal da CVM e ganha uma linha no Estudo, sem mudar a aprovação. Sai quando o motivo do
  trimestre é registrado em `avisos_lucro.json`. Banco fora.
  EUA (29/12/2026, pedido do usuário; `tela.modos.lucro_limpo_sec`): a mesma regra, com o lucro antes do imposto que o robô da SEC guarda em
  `contabil_sec.json` (`lucro_limpo`). Só do mesmo trimestre do lucro por ação, com link da SEC. Os itens pontuais dos EUA não são tirados, e o
  texto diz só "antes do imposto". Sem a linha pronta na SEC (COST, SHOP, 29/12/2026), o robô usa lucro líquido + imposto do mesmo documento; sem isso também, a etapa segue sem ele. O lucro da operação é guardado, mas não decide.

- P/L real (nome dado pelo usuário; 29/12/2026, pedido do usuário, `tela.dados.pl_limpo`, só B3): LPA e P/L de 12 meses sem os itens de `avisos_lucro.json` com
  `tirar_do_ano`, no mesmo quadro do oficial no Crescimento ("P/L real: N"), e uma linha só abaixo: "Real: sem [`o_que`] (N% do lucro). Valor
  aproximado." No Comparativo, em coluna própria ao lado do P/L (embaixo, dobrava a altura das linhas; 29/12/2026); sem ganho extra na lista, a coluna some. Item "antes do imposto" sai com desconto de 34% (IRPJ + CSLL). Só informa: P/L oficial, PEG, Indicadores e aprovações não mudam. Única conta que o usa: o
  desempate da ordem no Brasil (`tela.estudo.dados_de_ordem`).
  Menos de 1% do lucro: não aparece.
- Aviso no topo (29/12/2026, pedido do usuário, `tela.saude.itens_pontuais`): uma linha "⚠" só no quadro "Fundamentos", abaixo de "Lucro em 12 meses",
  com valor e % do lucro (os do P/L real, já sem o imposto; dois ou mais itens: o total); nos EUA, só o valor do balanço. À vista só o essencial, em
  palavras simples; explicação, link, fontes e itens sem dado ficam em "Entenda", não mais embaixo do preço
  (no Quantitativo, que não tem o quadro, continuam lá). Só avisa: não conta como fundamento em queda nem muda aprovação.

### 3.10 Selo de Fundamentos
- 3 critérios: Lucro (contábil), ROE e Dividendo. Compara 2 trimestres mais recentes vs 2 anteriores.
  Lucro dos EUA (23/12/2026, pedido do usuário): os 2 mais recentes vs os MESMOS 2 do ano anterior
  (`trimestres_anteriores`), para sazonalidade não virar alarme falso; sem esse histórico, sem aviso de lucro.
- 1 ruim: "Observar: [motivo]"; 2: "Fundamentos em alerta"; 3 por 2+ trimestres: "Fundamentos deteriorados".
- Sem dado de um critério: "ROE: sem dado" (nunca "em queda" sem dado). Nível 3 exige ROE real.
- Taxa nunca se soma na tela (23/12/2026): inadimplência mostra 1º → último trimestre, em pontos percentuais; ROE e
  demais taxas mostram a média de cada par de trimestres. Só lucro e dividendo aparecem somados.
- Bloco "Por que está em alerta?" mostra só os critérios que realmente dispararam, com os mesmos
  números da decisão. Fonte: "SEC EDGAR" (EUA) ou "CVM" (B3), detectada pela forma do dado.

- Alerta de banco (25/12/2026, pedido do usuário, `TRAVA_ALERTA.md`): conta 4 itens, e a inadimplência é o 1º; ela só conta EM ALTA (média
  dos 2 últimos trimestres 5% ou mais acima da dos 2 anteriores). Estável, em queda ou sem 4 trimestres: só informa, nunca "alta".
- Quadro "Fundamentos" antes do gráfico (24/12/2026, pedido do usuário, `tela/saude.py`; Crescimento e Conservador): para empresa que
  não é banco da B3 (esse segue no alerta próprio, `TRAVA_ALERTA.md`). Itens sempre à vista, com ✓, ↓, •, – ou "sem dado": dívida
  líquida ÷ EBITDA (1º item, no lugar da inadimplência, que é só de banco; CVM quando há `balanco12m`, senão balanços do Yahoo na mesma
  conta, com a fonte escrita; fora da B3 o caixa inclui as aplicações de curto prazo e o resumo do Yahoo entra quando é de um trimestre
  mais novo, 26/12/2026; só informação, não conta na cor), lucro no trimestre, receita no trimestre, lucro em 12 meses,
  dividendo e, na B3, balanço contra o histórico (dívida, caixa, margem e liquidez, CVM). Banco dos EUA: inadimplência no lugar
  da receita. Cor pelo número de itens em queda (1, 2, 3+). Queda de dividendo é só informação: não conta (antecipações de dez/2025).
- Prejuízo (24/12/2026, pedido do usuário): faixa vermelha no topo, nas 3 abas e para qualquer empresa, com LPA negativo em 12 meses;
  laranja quando só o último trimestre foi de prejuízo. Sem dado nunca vira prejuízo nem lucro.
- Estudo, etapa Crescimento, banco sem receita oficial (`semReceita`): lucro do trimestre +5% ou mais em um ano e nenhum fundamento em
  alerta. Inadimplência de qualquer banco (26/12/2026): em alta (mesma regra do alerta), só avisa no motivo e marca ✓* no quadro, nunca
  tira da etapa; sem 4 trimestres oficiais, o motivo diz isso. Os 4 são sempre os seguidos mais
  recentes com fonte (`utils.biblioteca.janela_4_trimestres`, vale também para lucro, ROE e dividendo dos bancos), nunca lista fixa. Banco dos EUA:
  nunca gravar "nonaccrual" nem atraso só do cartão como inadimplência de 90 dias (contas diferentes); o motivo diz que não é comparável. ✓* também marca quem só passa com ganho pontual.
  O quadro do Estudo lista cada item em alerta (27/12/2026, `estudo.fundamentos`); no banco, a inadimplência vem em 1º, em alta ou não.

- Banco com imposto a favor (29/12/2026, pedido do usuário, BBAS3): linha "Imposto a favor do banco" no quadro do topo (Crescimento e
  Conservador) quando ele é 30% ou mais do lucro de 12 meses, com valor e %; conta, norma (IFRS) e link da CVM em "Entenda".
  A origem vem da nota de tributos, lida à mão (`utils/origem_imposto.json`, com fonte, página e link), e some quando sai balanço novo. Vale para todo banco da
  B3 (`utils.trimestre_cvm.doze_meses`, robô semanal). Nunca diz que não se repete, não conta como alerta e não entra em LPA, P/L nem etapa.

### 3.11 Retorno acumulado
- Comparadores na MESMA moeda do ativo: B3 → Ibovespa, IPCA, Poupança; EUA → S&P 500, Nasdaq.
  Índice sempre com dividendos (^SP500TR, ^XCMP; o Ibovespa já é de retorno total), como a ação (26/12/2026); na falta, o de preço com
  "(sem dividendos)" no nome. Ação só com preço (botão desligado): o quadro avisa que o índice já inclui dividendos.
- CDI/Selic ficam num card separado "Renda fixa [Outro tipo de investimento]" (só B3).
- Mostra % e diferença em pontos; nunca simulação em dinheiro.
- Efeito de reinvestir = com reinvestimento menos preço + dividendos recebidos (`retorno_em_dinheiro`), nunca menos o preço puro (26/12/2026).
- Sempre: "Retorno passado não garante retorno futuro." e "Fonte: Yahoo Finance - Dados até DD/MM/AAAA".

---

## 4. Guidance

- Guidance anual só com fonte citada: manual em `utils/override.py` (ganha do automático) ou
  automático em `utils/guidance_auto.json`.
- Todo ticker de `OVERRIDE` também precisa estar em `utils/guidance_tickers.json` (teste em
  `tests/test_override.py`).
- LPA projetado = (lucro_min + lucro_max) / 2 / ações; dividendo projetado = LPA × payout.
- Guidance automático vai para o PR `guidance/publicar` só se passar nas **4 travas** (`avaliar_travas`):
    1. Fonte oficial (CVM ou 8-K/6-K na SEC).
    2. A mesma faixa aparece 2+ vezes no documento.
    3. LPA projetado muda no máximo 20% contra o anterior (sem anterior = trava).
    4. P/L novo positivo, até 100, e entre 1/3 e 3× o P/L de 12 meses.

  Projeção de outro ano ou documento com mais de 120 dias também trava. Travou → PR separado (`guidance/revisar`) para decisão humana.
- Guidance TRIMESTRAL (EUA) é só informativo, em card separado (só no Conservador); nunca entra no P/L.
- Projeção do início do ano (`utils/guidance_inicial.json`) é gravada uma única vez e nunca sobrescrita.
- Fila pública: ticker novo fora da lista abre Issue "Fila: TICKER"; o app nunca grava arquivo.
  Limite em 24 h (23/12/2026, `utils/fila_github.py`): 5 tickers novos por pessoa e 20 no total. Ticker já na fila não
  conta de novo no total. O endereço de rede só fica embaralhado na memória do app, nunca em Issue, arquivo ou log.
- **Lista ampliada (15/12/2026):** ticker com `desde` em `utils/empresas_codigos.json` entrou no
  acompanhamento nessa data. Documento oficial ANTERIOR a ela nunca vira PR, aviso nem projeção
  inicial (`segurar_retroativo`): só fica como visto. Código CVM/CIK nunca se repete entre tickers
  (teste em `tests/test_lista_ampliada.py`). Código CVM sem conferência oficial fica com
  `conferido: false` (o robô acha a empresa pelo ticker, nunca pelo código).
  MU entrou em 16/12/2026 (`desde`), saindo de `queue_nao_validado.json`: mesmas regras de lote dos
  novos (pagos só quando divulga documento; gratuitos no rodízio).
- **Banco automático na fila** (pedido pelo usuário em 04/12/2026, `utils/fetch_banco.py`): todo
  ticker da fila é checado pela indústria do Yahoo (`utils.banco.eh_banco`); se for banco, o robô
  busca sozinho nos documentos oficiais da CVM os mesmos campos já cadastrados manualmente para
  BBAS3/BBDC4/ITUB4 (`banco.json`, `biblioteca.json`, `contabil_br.json`, `contabil_br_config.json`,
  `dados_fixos.json`), abre PR (branch `banco/<ticker>-auto-<data>`) e fecha a Issue avisando o
  link do PR — merge só pelas condições A/B da seção 6.3. Ticker que já tem banco.json cadastrado não é reprocessado.
  O trimestre seguinte dele vem de `utils/trimestre_bancos.py` (26/12/2026, bancos com 4+ trimestres de inadimplência ou aba "Banco" com fonte da CVM):
  checagem grátis no índice da CVM; relatório novo = 2 leitores diferentes (outro modelo e outra instrução); só grava com trecho literal na página E o valor que o app já
  tem do trimestre anterior (ou de um ano antes) repetido na mesma linha do relatório, para nunca trocar de medida. Não confirmou:
  vai para o relatório do PR, nunca é estimado. Trimestre já gravado não muda. Em `banco.json` o valor novo confirmado troca o antigo.
  O PR dele não é rascunho (pedido do usuário, 26/12/2026): só traz o que os 2 leitores confirmaram, então pode ser mergeado pela
  condição B da seção 6.3 (checks do PR + 5 travas). Os testes de PR de robô só rodam depois que o usuário os libera no GitHub.
  Revisão cruzada: 2 chamadas independentes da API do Claude por documento; só grava um campo se
  as duas concordarem E o trecho citado existir literalmente no documento (mesma trava de
  `ler_com_claude`/`_confere`). Discordância ou campo sem confirmação: fica fora do PR, nunca
  inventado; o PR sai mesmo assim com o que foi confirmado, citando no corpo o que ficou vazio.
- **Banco em moeda estrangeira** (`utils/fetch_banco_usd.py`, pedido do usuário em 05/12/2026,
  caso Nubank/ROXO34): quando o ticker da fila é banco pela indústria do Yahoo mas cotado em R$ e
  sediado fora do Brasil (`eh_banco_moeda_estrangeira`), o robô CVM acima NUNCA roda - delega pra
  este módulo, que busca o CIK pelo NOME da empresa na SEC (BDR não tem o mesmo símbolo da bolsa
  de origem), lê o 6-K/8-K mais recente e grava só em `utils/dados_usd.json`/`utils/banco_usd.json`
  (nunca em `banco.json`/`biblioteca.json`/`contabil_br.json`/`dados_fixos.json`, que assumem R$
  sem campo de moeda). Antes de abrir o PR, roda as 5 travas de `utils/revisao_pr.py` (chamada
  direta da função `revisar()`, comparando `origin/main` com o arquivo recém-gravado) e inclui o
  veredito no corpo do PR - trava falhou não impede o PR de abrir (sempre DRAFT de qualquer forma),
  só destaca pra revisão humana. Todo PR automático de banco novo (CVM ou US$) abre SEMPRE em DRAFT
  (`-F draft=true`) - nunca auto-aprovado; só é mergeado pelas condições A/B da seção 6.3.

---

## 5. Telas

### 5.1 Tela de detalhe
- Dividida em 2 componentes (`tela_detalhe` e `tela_detalhe_fundo`) para encaixar o gráfico
  nativo de LPA logo abaixo do card "Lucro por ação". O corte é entre "bloco de cada modo" e
  "Fundamentos"; nunca no meio de um card.
- O modo ativo passa da 1ª para a 2ª metade pelo evento `fintai-modo-mudou` + `sessionStorage`.
- Cabeçalho fixo: estado normal mostra nome + bolsa, no lugar dele (nunca fixo antes de rolar: cobria o logo); rolado mostra ticker + cotação (com moeda) +
  variação. Usa sentinela + `IntersectionObserver` (não evento de scroll) e desconta a barra do Streamlit.
- Barra de baixo (26/12/2026, pedido do usuário, `.barra-modos`): único lugar dos 3 módulos (Crescimento, Quantitativo, Conservador; ordem do usuário, 28/12/2026), do Comparativo e do Estudo;
  não há mais botões dentro da página. O toque num módulo troca e abre do começo dele; Comparativo/Estudo sobem até a tabela. As abas do
  Streamlit só reaparecem se não houver barra na tela (ação que falhou). A hospedagem gratuita do Streamlit põe 2 logos fixos no canto de
  baixo à direita, sem forma oficial de tirar: a barra termina antes deles (`.com-logos`), nunca se esconde o logo por código.
- Lista e ação em telas separadas (26/12/2026, pedido do usuário, `html[data-fintai-tela]`): a da lista mostra só o Comparativo ou o Estudo; a
  da ação, só a ação. Tocar no ticker da tabela, num módulo ou digitar uma ação com a lista aberta vai para a ação; abrir a lista vai para a
  tabela. Só o botão da tela atual acende, e o módulo escolhido vale para a próxima ação aberta. Os painéis nunca levam `display:none`: a barra mora neles.
- Os três gráficos do Crescimento (ano a ano, trimestre a trimestre, receita) cabem juntos na tela do celular, para um print
  (27/12/2026, pedido do usuário): unidade na linha do título, `ALTURA_PX` de 175 e sem folga extra entre eles.
- Gráficos de barra: SÓ `components/lpa_chart.py` e `components/retorno_chart.py` (Altair nativo).
  Proibido desenhar barra com div/CSS, altura em pixel ou barras empilhadas.
- Resumo do topo (Conservador e Quantitativo): logo abaixo da Zona, uma linha com P/L · DY · LPA (`resumoTopo()` em
  `tela/detalhe.js`), com os MESMOS valores do card "Indicadores"; item sem dado não entra.
- Seções recolhíveis (Fundamentos, Indicadores, Banco): tocar no título abre/fecha. No celular
  (até 640px) começam fechadas, mostrando só título + subtítulo; no computador, abertas. Dividendos (sem título próprio
  quando há barras) e Indicadores começam abertos em qualquer tela (27/12/2026, pedido do usuário). A escolha
  fica guardada na sessão. Só esconde/mostra; nenhum número, cálculo ou cor muda.

- Primeira abertura (24/12/2026): consultas que não dependem umas das outras saem juntas por `em_paralelo` (`app.py`), fila
  única de no máximo 8 para o app inteiro (o Yahoo bloqueia por excesso). Função que roda na fila nunca chama `em_paralelo`.
  Banco Central e Ibovespa só para a B3; Nasdaq e S&P 500 só para as demais.
  Banco Central lento (29/12/2026, `utils/segundo_plano.py`): a tela espera no máximo 4 s; depois abre sem CDI, Selic, IPCA e poupança, a consulta
  continua sozinha, em fila própria, e os dados entram na próxima leitura.

- Abrir com dados guardados (24/12/2026, `utils/guardados.py`): se há dados do MESMO pregão na memória do servidor, a tela abre com
  eles, mostra de que horas são e redesenha uma vez quando os novos chegam (só se algo mudou). Pregão novo, versão nova do app ou
  bolsa fora de B3/EUA: espera os dados novos. Resposta de reserva (Yahoo fora) nunca substitui um dado bom. A espera é um
  quadro próprio que confere a cada 2 s (`_conferir_atualizacao`), nunca um laço no fim de `app.py`: com a página rodando, o toque em `st.fragment` fica na fila (01/01/2027).
- Lista que abre preenchida (30/12/2026, `utils/previa.py`): enquanto cada ação carrega, a linha mostra etapas, âncora, P/L e zona do último
  fechamento que o robô gravou em `dados-estudo`, com o preço de agora (Yahoo fora: o preço do fechamento), e a barra diz de que dia são. É trocada
  pela linha de verdade assim que a ação termina. Registro com mais de 7 dias, com ressalva ou de antes de um desdobramento não entra: a célula fica "…".

### 5.2 Comparativo (`resumo()` em `app.py`)
- Colunas: Ticker, Etapas ("2 de 3", a contagem do Estudo; 28/12/2026, pedido do usuário), Preço, No dia, Zona, Âncora, Média 200d, P/L, Lucro a.a. %, Nº de ações, DY %, Ret. 1a/3a/5a %.
  "Âncora" (preço médio de 1 ano, `conservadorFaixa.ancora1a`) e "Média 200d" são as da tela de detalhe. "Zona" é a
  mesma do badge do Conservador; as colunas de limites saíram (pedido do usuário, 23/12/2026).
  "Lucro a.a. %" = o "Crescimento ao ano" do modo Crescimento (`pegRealizado`, LPA anual oficial), nunca recalculado; some se ninguém tem.
  "Nº de ações" = o mesmo de "Ações em circulação" dos Indicadores.
  Bolinha antes do ticker (30/12/2026, pedido do usuário: a coluna "Bolsa" empurrava a Âncora para fora da tela) e nos quadros do índice e do dólar:
  🟢 pregão aberto, 🔴 fechado (pré e after também), `tela.mercado.bolsa`. O estado vem do Yahoo na resposta do preço, nunca de horário fixo: vale em
  feriado e meio pregão; o dólar segue o mercado mundial, que abre as 24 horas nos dias úteis. Leitura com mais de 5 minutos ou preço que não é o da
  cotação: sem bolinha. A hora do último preço fica na nota embaixo da tabela, uma por mercado (`nota_bolsa`).
  VIX, Brent e dólar: o Yahoo diz "aberto" também em feriado (01/01/2027); sem preço novo há mais de 1 hora, a bolinha é 🔴.
  De Ticker até Âncora cabe em 424 pontos, com a bolinha: mudou uma largura, conferir no celular de 440.
  "Fora do pregão" (depois de No dia) só existe quando algum ticker tem pré-mercado ou after.
  Ela guarda a variação em % e mostra o texto: tocar no título ordena pela alta/queda.
  Valores centralizados em todas as colunas; sem dado, "—".
  "Ticker" guarda a posição pelo Estudo e mostra o ticker: tocar no título (27/12/2026, pedido do usuário) põe primeiro quem passou em mais etapas;
  no empate, sem ressalva, fundamentos fora de alerta, com dado e, por último, o desempate do país (28/12/2026, `tela.estudo.ordenar`, a mesma ordem das Listas FINTAI). Só ordena, e só
  desse jeito: tocar de novo não inverte nem abre o menu das duas ordens (`tela/abrir_aba.js`). O botão "Desfazer", ao lado de
  "Organizar lista", volta a tabela para a ordem da lista salva (27/12/2026, pedido do usuário). Só na Minha lista: nas FINTAI, tocar em
  "Ticker" já volta à ordem delas, e a regra da lista fica em uma linha embaixo da tabela (29/12/2026, pedido do usuário).
  Tocar no ticker abre a aba da ação sem refazer a página (`tela/abrir_aba.js`).
  Caixa de busca (24/12/2026): vírgula sempre separa; espaço só separa tickers, nunca nome de empresa (`busca_nome.separar`).
  Com a lista salva aberta, a ação digitada vem na frente e já abre (`ordem_das_abas`, `tela/manter_aba.js`) quando já está salva. Ação não salva abre
  SOZINHA, também no Comparativo e no Estudo (`lista_junto`, 27/12/2026, pedido do usuário); limpar a caixa ou tocar em "Minha lista" traz a lista.
  Menus e botões do Streamlit (só em inglês) são traduzidos em `tela/menu_portugues.js`.
  O menu da coluna mostra só as 2 ordenações (CSS em `app.py`).
  Colunas na largura do conteúdo (numéricas com px fixo em `LARGURA_COLUNA`): o ticker da B3 aparece sem ".SA".
  "Fora do pregão ↕": ação sem after fica no fim nas duas direções (27/12/2026, pedido do usuário).
  A tabela mostra todas as linhas, sem rolagem dentro dela (27/12/2026, pedido do usuário).
  Não existe coluna "Estado".
- Cotação ao vivo (29/12/2026, pedido do usuário; B3 e EUA): a tabela renova a cada 60 s Preço, "No dia" (subiu ou caiu), Fora do
  pregão, Zona e DY, numa consulta só ao Yahoo para a lista inteira (`_cotacoes_da_lista`), sem refazer a página. "No dia" usa a base do
  card da ação (fechamento anterior sem descontar provento), nunca o percentual do Yahoo. Preço que muda de zona refaz a tela uma vez,
  para Etapas e Estudo acompanharem. Yahoo recusou: ficam os últimos preços.
- Erro num ticker aparece escrito logo abaixo da tabela, sem derrubar os outros.

- **Estudo dos 3 módulos** (24/12/2026, pedido do usuário, `tela/estudo.py`), aba "Estudo" ao lado da aba "Comparativo" (não é um 4º modo da ação): mostra UMA ação
  por vez, a que está aberta (27/12/2026, pedido do usuário); a lista fica só no Comparativo. Com mais de uma, os botões do topo trocam de ação
  (`estudo_visual.pagina`, `html[data-fintai-estudo]`), sem refazer a página. É um FUNIL (24/12/2026, pedido do usuário): 1º Crescimento, 2º Conservador, 3º Quantitativo (na B3 a ordem e a 3ª etapa são outras, seção 3.4); quem
  não passa numa etapa (ou está sem dado nela) para ali e as seguintes não são avaliadas. Conservador = Faixa inferior; Crescimento
  (28/12/2026, pedido do usuário, `LUCRO_MINIMO`/`RECEITA_MINIMA`/`LUCRO_FINANCEIRA`) = sem prejuízo em 12 meses nem no trimestre e, contra o mesmo
  trimestre do ano anterior (SEC; B3 pela CVM, 3.8), lucro +10% E receita +5% ou mais; banco e seguradora (`financeira`, pela indústria do Yahoo), só lucro,
  +5% ou mais; P/L guidance (se houver) menor que o P/L; Quantitativo = ação E índice na entrada (item 8 da seção 3.4). O PEG só informa: depende do ano em
  que a conta começa e não vê a queda recente. Medido em 10 anos (`tools/teste_do_funil.py`, só ações que existem hoje, sem bancos): 54% melhores que o índice em 1 ano nos EUA,
  contra 52% da regra anterior. Salto (lucro acima de +300%): só aviso âmbar, não muda etapa nem posição. Sem dado nunca conta como passou. É filtro, nunca sinal de compra.
  Texto "falta" (24/12/2026, `tela.estudo.falta`): na etapa em que parou, a queda até o limite (preço, ação, índice) ou o
  número que reprovou (lucro, receita, prejuízo); os mesmos números da regra, nunca previsão. Segue no registro diário (`dados-estudo`).
  Ação x índice (26/12/2026, pedido do usuário, `tela.estudo.forca`): distância da ação até a média das
  mínimas dela menos a do índice até a dele, em pontos; os mesmos números do Quantitativo. Só informa: não conta como
  etapa. Sem o dado: some.
  Quadro visual por ação (27/12/2026, pedido do usuário: menos texto, para leigo; `tela/estudo_visual.py`): as 3 etapas em linha do tempo
  com o número que decidiu cada uma, os fundamentos em alerta e a ação x índice, sem conta nova. Não há mais o motivo por
  extenso (pedido do usuário): etapa que passa mostra "Atendida" e a que não passa, "Não atendida" e "Não segue para as próximas" (nunca "Aprovada"/"Reprovada", que soam como nota: pedido do usuário em 29/12/2026); sem
  dado nunca vira "Não atendida". Ressalva do lucro, salto e falta de dado: uma linha curta na etapa. Lucro e dividendo em alerta: soma dos 2 últimos trimestres contra a dos 2 anteriores, a mesma conta do alerta. A legenda fica em "Como ler
  o Estudo", fechada.
  Linha da etapa (24/12/2026, `tela.estudo.etapas`): no topo de cada aba da ação, "Etapa N de 3", o resultado da regra daquela aba
  ("Atendida" / "Atendida com ressalva" / "Não atendida" / "Sem dado") e o motivo, sempre pelas mesmas funções do Estudo; se o funil parou antes, a linha diz onde.
  Saiu de prejuízo para lucro (24/12/2026, pedido do usuário, B3 e EUA, `saiuDePrejuizo`): sem porcentagem sobre prejuízo, conta como o mínimo
  do lucro atingido; receita do trimestre +5% e lucro em 12 meses continuam exigidos.
  Ganho pontual (24/12/2026, pedido do usuário, `queda_sem_ganho`): a etapa Crescimento usa sempre o lucro oficial. Quem passa nela, mas cuja
  empresa informa lucro do último trimestre menor em um ano sem os ganhos pontuais (`variacao_sem_ganho` em `utils/avisos_lucro.json`, só com o número
  dito no balanço, nunca conta nossa), continua passando, com "✓*" âmbar no quadro e a ressalva escrita.
  Mesma marca quando o balanço traz prejuízo da operação no trimestre e o lucro só existe pelo ganho do aviso (`operacao_prejuizo`, IONQ),
  ou quando o lucro antes do imposto caiu em um ano e só o benefício de imposto fez o lucro subir (`variacao_antes_imposto`, PANW).

- Números com vírgula decimal. Lucro por ação de 12 meses negativo: a coluna P/L mostra "prejuízo" (24/12/2026); sem o dado, "—".
- Enquanto a lista abre, uma barra diz quantas ações já ficaram prontas (`com_progresso`, 4 por vez); lista já guardada abre sem ela.
- As listas FINTAI são preparadas em segundo plano na primeira visita de cada pregão (`adiantar_listas`, uma ação por vez).
  A lista salva da pessoa é preparada enquanto ela está na tela inicial (`adiantar_minha_lista`, 29/12/2026) e passa na frente das FINTAI.
- Acima da tabela, uma faixa com o índice do país da lista (EUA: S&P 500, Nasdaq e VIX; Brasil: Ibovespa), o Brent em US$ e o dólar em R$, na mesma consulta
  ao Yahoo e no mesmo minuto dos preços (29/12/2026, pedido do usuário). Sem cotação, a célula some.
  Variação do dia (31/12/2026): preço menos `regularMarketChange` (`tela.mercado.fechamento_anterior`); `regularMarketPreviousClose` fica um pregão atrás na Ásia.
  Tocar na célula abre uma tela só com o gráfico (`tela/mercado.py`, `tela/mercado.js`): Hoje, 1S, 1M, 1A, 5A e Máx. "Hoje" usa o fechamento anterior
  da faixa (o fechamento diário do dólar no Yahoo é o do começo do dia em Londres); os outros, o primeiro ponto do período, com a data.
  Dólar por hora: das 9:00 às 18:00 de Brasília ("Hoje" segue até agora). Régua deitada
  e livre, que nasce no meio do gráfico com "Arraste a régua" (some no toque; nada fica sobre o desenho além da linha): a pessoa arrasta ou digita qualquer preço, a escala se abre até ele e a tela diz a distância em % até agora. Suporte e resistência
  (`tela.mercado.niveis`): o fundo abaixo e o topo acima do preço onde ele mais parou no período (2 toques ou mais); só informa.
  Brent (01/01/2027, pedido do usuário): `BZ=F`, contrato futuro mais próximo, horário de Brasília, 24 horas no gráfico; fora da lista da Ásia. Na virada
  do mês o histórico diário do Yahoo junta dois contratos: a variação do dia vem só da cotação (mesmo contrato), e a tela avisa da troca.
  VIX sem verde nem vermelho: subir é mais medo, não ganho.
  Futuro (S&P 500 e Nasdaq 100) só com a bolsa dos EUA fechada, medido desde o preço do futuro na hora do fechamento; Ibovespa sem fonte.

- Lista abrindo (29/12/2026, pedido do usuário): a tabela aparece na hora com todas as ações e o preço, e cada linha se completa quando a ação
  termina, na ordem da lista. "…" = ainda não chegou; "—" = sem dado. A preparação das outras listas espera enquanto isso (`na_tela`).

### 5.3 Lista salva por pessoa (cookie)
- Cookie `fintai_lista` (tickers separados por vírgula), validade de 365 dias, via
  `extra_streamlit_components.CookieManager`. Cada aparelho tem o seu; ninguém vê a lista do outro.
- Regras que fazem funcionar (não quebrar):
    1. O CookieManager devolve `{}` na 1ª execução e o valor real só na 2ª. A lista é carregada
     quando o cookie chega (flag `_lista_do_cookie`), uma vez por sessão.
    2. `cookie.set()` NUNCA dentro do `on_click`. O botão só marca `_cookie_pendente`;
     `gravar_cookie_pendente()` grava no corpo da página E dentro de `painel()` (o botão fica num
     `st.fragment`, e o clique só reroda o fragmento).
    3. Validade por `expires_at` (datetime), não `max_age`.
    4. Cada chamada de set/delete usa `key` única.
- O app abre com a escolha "Minha lista" / "FINTAI EUA" / "FINTAI Brasil", lado a lado (27 e 28/12/2026, pedido do usuário): nenhuma lista abre sozinha, nem ao
  recarregar (`texto_ao_abrir`). Link de ação (?t=MU) abre a ação. No botão, FINTAI como na logo (AI em verde).
- Abrir a lista deixa a caixa de ticker VAZIA (23/12/2026, pedido do usuário): os da lista ficam em `_abertos` e o que se digita
  se soma a eles. Os botões das listas (Minha lista, FINTAI EUA, FINTAI Brasil) ficam sempre à vista: tocar em outro troca, tocar no da lista aberta fecha. "Minha lista" aparece mesmo sem nada salvo e aí diz como salvar. Endereço com a lista inteira em `t` reabre como lista; `?t=MU` fica na caixa.
- **Listas FINTAI EUA e FINTAI Brasil** (28/12/2026, pedido do usuário, `utils/lista_fintai.py`; separadas porque a regra do Estudo é outra em cada país):
  um botão por país na tela inicial, ao lado de "Minha lista", com até 30 ações (eram 20 até 29/12/2026; o mesmo limite de ações abertas do app), uma por empresa. Critérios: bolsa principal (NYSE, Nasdaq, B3; balcão não); liquidez de
  pelo menos 100 milhões por dia, em US$ ou R$ (mediana de 60 pregões: sem liquidez não se consegue vender); passar no Crescimento. Ordem
  (`tela.estudo.ordenar`): mais etapas, sem ressalva, fora de alerta e, no empate, EUA: quem mais cresceu em receita no trimestre; Brasil: média da posição em
  receita ÷ P/L e da posição em dividendos (banco e seguradora: lucro no lugar da receita). O P/L é o real, sem ganho extra, quando existe (29/12/2026, pedido do usuário; o teste de 10 anos usou o oficial). Medido em 10 anos: metade de cima 58% x 50% nos EUA e 57% x 46% no
  Brasil; a soma dos 3 módulos não separou. O robô
  `registro-estudo.yml` grava `estudo/lista.json` no ramo `dados-estudo` a cada noite; a tela lê só os tickers e refaz a ordem com a contagem de agora (`linhas_em_ordem`), nunca a gravada. Sem a lista de um país, ou com ela
  velha (mais de 10 dias), o botão dele some. Não entra na lista salva nem no cookie. Na tela, nunca "melhores".
- Sem dado na 1ª etapa não é reprovação (29/12/2026): a coluna Etapas mostra "—" e o Estudo diz "Sem dado para avaliar", nunca "0 de 3". A ordem não muda.
- **Lista "FINTAI Ásia"** (29/12/2026, pedido do usuário, `utils/lista_asia.py`): 4º botão, lista fixa de 11 ações e, na faixa de cima, os índices de Japão, Coreia, Taiwan, China (Xangai; o de Hong Kong é outra bolsa) e Hong Kong.
  Só para acompanhar preço e variação: leva a marca FINTAI no botão (pedido do usuário), mas não passou no Crescimento como as outras duas (sem balanço oficial, o Estudo não avalia), e a nota embaixo da tabela diz isso.
  No Estudo o título é "Só preço, sem avaliação", nunca "0 de 3 etapas", e os juros dos EUA não entram. Nas abas, Quantitativo e Conservador dizem "Só informa", nunca "Não atendida". A comparação é sempre com o índice do
  próprio país, na moeda da ação (Nikkei, Kospi, Taiex, Hang Seng; `utils.lista_asia.indice`), nunca S&P 500 nem Nasdaq.
  Em todas as telas: o nome da empresa (Samsung) no lugar do código, e won, iene, NT$ e HK$ sem centavos a partir de 1.000 (`utils.formato.num_preco`; no JS, `f` dentro de `montar`). A tabela mostra o nome da
  empresa, o país e o preço na moeda da bolsa; não mostra P/L, dividendo nem etapas. A ordem é a da lista.
  Abrir uma delas NUNCA pede nada na fila pública (o robô só lê CVM e SEC). Nas abas, o nome é só desenho (CSS): o texto da aba continua o código, por onde o app acha a ação.
  A caixa também acha estas ações pelo nome ("samsung"), depois das do Brasil e dos EUA. As 11 são preparadas em segundo plano, junto das listas FINTAI, a cada pregão novo, inclusive o de lá (21h em Brasília).
- "Organizar lista" (só com a lista aberta; 27/12/2026, pedido do usuário, `tela/ordenar_lista.js`; juntou o antigo "Excluir da lista"): arrastar pelo ☰ muda
  a ordem na lista salva, no Comparativo, no Estudo e nas abas; o ✕ tira a ação da lista salva e da tela. Arrastar só troca posição (nunca
  põe nem tira ação) e avisa o Python 0,7 s depois da última solta.
  Na fila de tickers do Estudo (27/12/2026, pedido do usuário, `tela/arrastar_fila.js`): segurar o dedo e arrastar faz a mesma troca; toque
  simples abre a ação e deslizar rola a fila, que vai sozinha até a ação aberta só quando ela muda. Depois de soltar, a ação aberta continua a mesma e a fila não sai do lugar.
  A fila segue a ordem que estiver no Comparativo (melhores, "Fora do pregão", outra coluna ou "Desfazer"; pedido do usuário) e, quando ela muda, começa pela primeira. Do Comparativo, o Estudo abre sempre na primeira da fila; da tela de uma ação, abre nela. Fora da
  ordem da lista ela não se arrasta, para não gravar aquela ordem por cima da que a pessoa organizou.
- Limitações: limpar dados do Safari ou remover o ícone apaga a lista; no iPhone, o app aberto
  pelo ícone tem cookies separados do Safari; em domínio compartilhado (`*.streamlit.app`) não
  guardar nada sensível em cookie.

### 5.3.1 Entrada do Beta e compartilhar (29/12/2026, pedido do usuário, `utils/acesso.py`)
- Quem abre o link faz, uma vez por aparelho, o cadastro do **FINTAI Beta** (nome e e-mail, 30 dias com tudo liberado). O FINTAI PRO (código,
  sem prazo) entra só depois do Beta aprovado; está pronto no commit `62c16c9`. A entrada só existe com o Secret `CADASTRO_URL`; sem ele, o app abre direto.
- Nome e e-mail ficam só na tabela privada do n8n: nunca no repositório (público), em Issue, log ou cookie. O cookie
  `fintai_acesso` leva plano, validade e assinatura. O prazo é o da tabela: o mesmo e-mail não ganha outros 30 dias.
- n8n fora do ar: a pessoa entra só naquela visita (sem cookie), nunca fica do lado de fora.
- "Compartilhar o FINTAI" (`tela/compartilhar.js`) manda só a entrada do app, nunca o endereço da página, que leva a lista (`?w=`).
  E-mail novo que chegou por um endereço com `?w=` começa com a Minha lista vazia.

### 5.3.2 Notícias da lista (30/12/2026, `utils/novidades.py`)
- "Desfazer" (antes "Minha ordem", que lembrava ordem de compra): só aparece com a tabela fora da sequência salva, por último na linha.
- Botão "Notícias (N)", só na "Minha lista": mudança de etapa no Estudo, documentos da CVM e resumos. Só fatos; sem nada, não aparece.
- Etapa só compara pregões da MESMA versão das regras: mudança de regra nossa nunca vira aviso.
- Do dia (30/12/2026, pedido do usuário: aqui na conversa só as fortes, "para o usuário você envia todos"): `buscar_agora` lê o fluxo 21 do n8n (só
  leitura, endereço do cadastro + "-noticias"; nunca no código nem em log) a cada 15 min. No botão "Notícias" da lista: só os documentos da CVM dos últimos
  7 dias das ações dela, sem limite por ação. Tela inicial: "FINTAI Resumos" (nome do serviço, só ele no título, decisão do
  usuário em 30/12/2026), com os fatos relevantes dos últimos 7 dias de todas as
  empresas acompanhadas, com resumo quando houver e o link do documento, e um botão que rola a tela (`tela/rolar.js`). Manchete de site NÃO entra em
  lugar nenhum (30/12/2026, decisão do usuário): é de graça em qualquer lugar; o valor é o documento resumido.
- Resumo (`utils/resumos_documentos.json`) só com dado lido no PDF do link oficial, valor por ação com 4 casas, até 260 letras. Entra por PR ou, no dia, pelo ramo
  `dados-noticias` (`noticias/resumos.json`, com `protocolo` da CVM): o mesmo resumo mandado ao usuário na conversa, sempre com o link do documento.
- Robô de resumos (30/12/2026, pedido do usuário; fluxo 22 do n8n, entregue ao app pelo 21): a IA resume só o que está no documento; uma conta sem IA confere se
  todo número e toda data existem nele; uma segunda leitura da IA procura erro de sentido. Reprovou: corrige 1 vez; de novo: fica só o documento, sem
  resumo. Limite de 60 leituras por dia. Para o mesmo documento, vale o resumo do repositório, depois o da conversa, depois o do robô.
- Empresas dos EUA (30/12/2026): 8-K com item que é notícia e 6-K, da SEC, só com o resumo em português pronto (documento em inglês sem resumo não
  aparece), só para o ticker exato, na lista e na tela inicial. Mesma conferência do robô do Brasil, lendo os números em inglês. Lucro oficial (GAAP/IFRS).

- Ata que repete o provento de outro documento da mesma empresa (o mesmo valor em R$) vira o link "Ver ata" no cartão dele (`com_atas`, 30/12/2026).

### 5.3.3 Agenda da lista (30/12/2026, pedido do usuário, `utils/agenda.py`)

- Botão "Agenda", só na "Minha lista": o que vem nos próximos 60 dias. Só data que existe; sem data, a linha some. Aparece quando todas as datas chegaram.
- Copom (quem tem ação da B3), Fed e inflação dos EUA (quem tem ação de fora): `agenda_copom.json` e `agenda_eua.json`, oficiais.
- Balanço, nesta ordem: data oficial de `proximo_resultado.json`; na B3, o calendário que a empresa entregou à CVM (`calendario_br.json`); a estimada
  de `proximo_resultado.json`; a data do Yahoo que o robô da noite salva (grupo "agenda" de `utils/numeros_yahoo.py`).
- Pagamento de dividendo ou JCP: B3, a data escrita no resumo do documento da CVM (dividendo/JCP pode estar só no título); duas datas diferentes no mesmo resumo, nenhuma entra. De fora, Yahoo.
- Toda data que não veio da empresa leva "prevista". Data que o Yahoo não repete há mais de 10 dias não aparece.

- `utils/calendario_cvm.py` (30/12/2026, pedido do usuário; semanal, em `fixos-cvm.yml`, sempre por PR): lê o formulário por regra fixa, sem IA. Só entra o
  calendário lido por inteiro (balanço anual e 3 trimestres, em ordem e no ano certo); dúvida: nada entra e vai ao relatório. Falha nunca apaga o gravado.

### 5.3.4 Avisos por e-mail (30/12/2026, pedido do usuário, `utils/avisos.py`)
- Janela "Avisos" na Minha lista: um e-mail por dia útil, no começo da noite, só com documento novo da lista; sem novidade, sem e-mail. Remetente: FINTAI
  (conta do projeto, pelo n8n). Só existe com o Secret `CADASTRO_URL` (mesmo endereço, com "-avisos" no fim).
- Nascem ligados no cadastro do Beta (01/01/2027, pedido do usuário), que diz isso antes do aceite. O primeiro e-mail é o de boas-vindas; todos trazem
  "Cancelar os avisos", e abrir o link não cancela: só o toque no botão. Quem cancelou só volta pela janela, nunca por um cadastro novo.
  Quem se cadastrou antes dessa data não é ligado sozinho: a janela oferece.
- E-mail e lista ficam só na tabela privada do n8n. O cookie `fintai_avisos` leva um código sorteado e a marca da lista, nunca o e-mail. Cancelar apaga e-mail e lista no n8n; fica só uma marca (sha256) para não religar.
- EUA (01/01/2027): documentos da SEC já resumidos pelo robô 23 (FINTAI EUA e as ações
  das listas de quem ligou os avisos, se o código da SEC é conhecido: `empresas_codigos.json`), só para o ticker exato; das outras, só as próximas datas.
  Ásia: ainda sem avisos. A janela diz isso.
- O cookie é gravado depois do rerun (`gravar_avisos_pendentes`), pela mesma regra da lista (5.3).

### 5.4 Bloco "Banco" (`utils/banco.py`, seção `#banco` em `tela/detalhe_fundo.*`)
- Aparece SÓ para banco, pela indústria do Yahoo (`industry` começando com "Banks"); nunca por
  lista de tickers. Não banco (ex.: PETR4, B3SA3): `d.banco = None`, nada aparece.
- Fica no fim do Crescimento (26/12/2026); some no Conservador e no Quantitativo.
- Ordem fixa: Inadimplência 90 dias → PDD / Provisão → Custo do crédito → Índice de cobertura →
  Carteira de crédito (total e por segmento) → Margem financeira → Índice de Basileia → Capital principal.
- Valores só de `utils/banco.json` (o módulo não busca na rede nem calcula). Cada linha exige
  valor CONTÁBIL numérico + `fonte` + `link` https de domínio oficial (sec.gov, cvm.gov.br,
  b3.com.br ou o `ri` cadastrado para o ticker) + `pagina`. Faltou algo: a linha some.
- Ajustado só em `valor_ajustado`, mostrado como `[Ajustado]` abaixo do contábil; linha só com
  ajustado some.
- Banco sem nenhuma linha com fonte: o bloco mostra só o aviso de que ainda não há indicador com
  fonte oficial confirmada (nunca número).
- Sem cor nova, selo, preço justo, backtest ou recomendação. Teste: `tests/test_banco.py`
  (inclui trava que falha se `banco.json` tiver linha sem fonte completa).
- **Convenções fixas de conceito** (aprovadas pelo usuário em 04/12/2026 com BBDC4/ITUB4; valem
  pra todo banco, manual ou automático - nunca perguntar de novo, só travar/deixar vazio se o RI
  do banco não tiver claramente a linha):
    - Patrimônio líquido = SEMPRE "Atribuído aos Acionistas/Sócios Controladores" (ou
      "attributable to controlling shareholders"/"equity holders of the parent"). Nunca o total
      com participação de não controladores.
    - PDD = só quando o documento usa um nome já conhecido de PDD em português ("PDD", "Provisão
      para Devedores Dudosos/de Liquidação Dudosa", "Despesa de Provisão para Créditos de
      Liquidação Dudosa/Perdas Esperadas"). Termo novo sem ligação explícita com PDD (ex.:
      "Expected Loss Expenses" isolado, caso real do ITUB4) nunca conta como PDD - fica vazio.
    - Dividendo por ação: só valor EXPLICITAMENTE por ação no documento ("por ação"/"per share"
      perto do número). Valor agregado em R$ milhões/bilhões sem essa divisão não conta.

---

## 6. Robôs automáticos e travas de publicação

- Nenhum robô grava direto na `main`, sem exceção (23/12/2026, pedido do usuário). Guidance que passou nas 4
  travas + outlook trimestral: `guidance/publicar`; o que travou: `guidance/revisar`; listas de tickers:
  `fila/revisar` e `biblioteca/lista`. `utils/pr_robo.py` soma ao PR aberto o que cada rodada achar (nada que espera
  aprovação se perde); PR fechado sem merge = recusado. Teste: `tests/test_pr_robo.py`.
- Contábil (o que a tela mostra) vai por PR: `ttm/contabil-revisar`. O histórico diário do TTM (`utils/ttm_auto.py`), que a tela não
  lê, vai para o ramo `dados-ttm`, um arquivo por mês, só com as 5 travas OK (29/12/2026; antes, um PR por dia parado).
  Ação lida sem nenhum número não entra no arquivo do contábil: o motivo fica no log da rodada (29/12/2026). Biblioteca: `biblioteca/revisar`.
  Divergência: `divergencia/revisar-N`. Banco automático da fila (seção 4): `banco/<ticker>-auto-<data>`.
- Antes de mergear qualquer PR automático, rodar as 5 travas de `utils/revisao_pr.py`
  (`python utils/revisao_pr.py --arquivo <json1> --arquivo <json2> --base origin/main`, CLI real -
  ver 6.3):
    1. Nenhum ticker apagado.
    2. Nenhum valor aprovado alterado no MESMO período (exceção legítima: correção da regra do 4º
     tri com fonte oficial; julgar pelo conteúdo).
     Exceções automáticas: a) (24/12/2026, pedida pelo usuário, `ajustado_corrigido`): o `lpa_ajustado` de 12 meses,
     que é só nota, com `correcao_ajustado` (data, motivo, `de`, `para`), os 4 trimestres com link da SEC e a soma batendo;
     b) (26/12/2026, aprovada pelo usuário, `quarto_tri_do_release`): 4º tri por conta trocado pelo divulgado no comunicado, uma vez por
     trimestre, com link da SEC, `q4_calculado` guardado, os outros 3 trimestres iguais e a soma batendo.
    3. Toda entrada nova/alterada tem link de fonte oficial rastreável.
    4. Dois tickers nunca com o MESMO link + MESMO valor (troca de ticker).
    5. Nenhum ticker que já era contábil/GAAP (campo `base`) vira ajustado/recorrente no mesmo campo.

  Guidance trimestral (`guidance_trimestral_eua.json`, 25/12/2026): na trava 2 só passam acerto de unidade da receita no
  mesmo documento (mil/milhão/bilhão exato, mínima e máxima juntas) e previsão revisada em documento da SEC mais novo.

  Falhou: corrigir de verdade (até 2 tentativas, cada uma aprendendo algo novo); só depois deixar
  em DRAFT e chamar o usuário fora do PR.
- Biblioteca (Perplexity): só confirma número de fonte OFICIAL (RI, SEC, CVM, B3), sempre com
  LINK + PÁGINA; sem os dois, não salva e não mostra. Contábil e ajustado em campos separados.
- Divergência: robô que acha número diferente do salvo abre Issue "Divergência: TICKER"; a revisão
  reusa as mesmas 4 travas.
- **Lotes (16/12/2026, `utils/lotes.py`)**: os robôs rodam primeiro TODOS os tickers atuais (sem
  `desde`), com prioridade e sem limite novo. Robôs PAGOS (guidance, biblioteca): para os tickers
  novos, checagem barata de TODOS no índice gratuito (SEC `submissions`, IPE da CVM -
  `utils/checagem.py`); só quem entregou resultado/guidance nos últimos `FINTAI_JANELA_DOC_DIAS`
  (padrão 4) é processado, documento mais recente primeiro, até `FINTAI_MAX_DIVULGARAM` (40). Erro
  na checagem = não processado hoje, nunca "divulgou". Robôs gratuitos (TTM, outlook): rodízio de
  `FINTAI_LOTE_NOVOS` (20) novos por dia. Chamada paga de novo só com saldo no teto da execução
  (`FINTAI_TETO_PAGO`); passado o prazo (`FINTAI_PRAZO_MIN`), nenhum novo começa e o robô grava o
  que fez. Novo adiado não fica como "visto"; erro de ticker novo no TTM nunca trava os atuais.

- **Lucro dos EUA (24/12/2026, `utils/lucro_eua.py`, passo da `update-guidance`)**: lê na SEC, sem chamada paga, o LPA de
  12 meses de quem ainda não tem registro bom ou já deveria ter trimestre novo; sai no PR `ttm/contabil-revisar`. Botão
  "Run workflow" com `so_lucro_eua` roda só ele. Sem LPA trimestral na SEC (ex.: quem só entrega 20-F): segue no Yahoo.
- **Registro do Estudo (24/12/2026, `utils/registro_estudo.py`)**: grava só no ramo `dados-estudo` (nunca na `main`), à noite, com as
  funções do próprio app. Só pregão encerrado e leitura inteira; linha gravada nunca é trocada nem apagada.
  Linha gravada com dado errado (B3 de 28/12/2026) fica no arquivo e entra em `RESSALVAS`: todo teste das regras lê o
  registro por `linhas_confiaveis`, que a deixa de fora.
- **Horários (24/12/2026)**: o GitHub atrasa a agenda de 4 a 9 horas; os robôs diários são marcados de madrugada (UTC 3h23 TTM, 4h11
  guidance, 5h37 biblioteca), em minuto quebrado, para chegarem antes do pregão. Nunca agenda a cada poucos minutos. O TTM relê o dia da
  última rodada, para não perder balanço entregue depois dela.
- **Isolamento (22/12/2026, `utils/isolamento.py`, rodada `update-guidance`)**: fonte travada nunca cancela a rodada.
  Cada etapa de cada ticker tem limite próprio (`isolamento.rodar`; constantes `LIMITE_*`), host sem resposta 3 vezes
  seguidas é pulado no resto do passo, e cada passo do workflow tem `timeout-minutes` (a soma cabe no do job). Toda
  falha vai ao "Relatório da rodada" (`isolamento.falha`), junto do que foi lido no RI e na SEC para as datas. Etapa
  interrompida nunca grava valor pela metade nem marca documento como visto.
  SEC (28/12/2026): o robô pede no máximo 6 a 7 vezes por segundo (o limite dela é 10); recusou (429), pausa de 10 min
  sem pedir nada. Comunicado mais novo que não abriu nunca é trocado por um mais antigo sem revisão.
- **Sem releitura na B3 (26/12/2026, `contabil_br` e `planejar_inicial`)**: com os 4 trimestres gravados ("ok"), o robô só
  abre documento de trimestre novo ou entregue depois do gravado (reapresentação); o gravado entra igual na soma e as travas
  (coluna, ações) continuam. Documento lido até o fim sem o número fica em `.guidance_cache/sem_numero.json` e não é
  reaberto; o que não abriu ou foi interrompido é tentado de novo. Mudou o código do leitor ou a linha: a memória zera.
  Vale também para o guidance (27/12/2026, `planejar_ticker`). Documento da CVM que não abriu nunca vira "sem guidance": o motivo diz
  quantos e quais. Faixa achada num documento mais antigo que um que não abriu vai a PR; a projeção inicial (gravada uma vez só) espera
  o anterior abrir. O site mandou página no lugar do PDF em 3 documentos seguidos: uma tentativa só para cada um, sem insistir.

- **Pregão que o Yahoo não manda (23/12/2026, `utils.fechamentos.pregoes_que_faltam`)**: dia útil sem barra entre as últimas
  volta pela biblioteca (mesma escala de preço) ou pelo fechamento anterior oficial do Yahoo (só a véspera). Sem prova, nada
  é criado (pode ser feriado). Vale para a ação e para o índice.
- **Biblioteca de fechamentos (22/12/2026, `utils/fechamentos.py`, `fechamentos.yml`)**: grava sozinha, SÓ no ramo
  `dados-fechamentos` (autorizado pelo usuário; nunca na `main`), 5 anos + o dia de cada ticker acompanhado e dos
  índices. Fonte: Yahoo. Não entra dia sem fechamento, zerado ou fora da mínima/máxima; pregão aberto não entra; o dia
  gravado à noite é provisório até a rodada da manhã. Fechamento confirmado nunca é trocado (diferença > 0,5% vai ao
  relatório); variação > 60% espera o pregão seguinte; desdobramento só regrava se bater com o fator. No app, o Yahoo
  continua sendo a fonte; a biblioteca só entra quando ele falha ou manda barra ruim, sempre com a data na tela.
  B3 à noite (29/12/2026): o Yahoo demora horas para mandar a barra do dia. O robô monta o dia com o fechamento oficial da
  cotação + mínima e máxima dos 5 min (provisório até a barra chegar) e lista quem ficou sem o último pregão. Na tela, preço
  anterior ao último dia útil encerrado leva um aviso curto (`preco_sem_o_ultimo_pregao`); pode ser feriado, e o texto diz isso.
- **Outros números do Yahoo (29/12/2026, pedido do usuário: "salva no final do pregão e revisa no dia seguinte",
  `utils/numeros_yahoo.py`, mesmo robô e ramo)**: igual na revisão = conferido; conferido só é trocado se o novo aparecer igual em
  duas leituras seguidas ou insistir por 3 dias (estimativa de analista: vale a mais nova). Leitura vazia ou pela metade nunca
  apaga. Na tela, só quando o GRUPO inteiro não veio do Yahoo naquela hora, com a data; nunca no lugar de número oficial, nem
  salvo há mais de 45 dias ou antes de um desdobramento. Nada que dependa da cotação é salvo.

### 6.1 Revisão cruzada: um revisa o outro, no final um decide

- Nenhum cálculo de LPA / TTM / contábil é aprovado por quem o fez. Todo PR automático passa
  obrigatoriamente por Executor → Revisor → troca de papéis → Decisor.
- **Passo 1 - Executor:** faz o cálculo do zero seguindo as seções 2.4, 3.7 e 3.8, com fonte
  oficial, `last_updated`, `updated_by` e `source_date`.
- **Passo 2 - Revisor:** revisa o trabalho do Executor SEM copiar o raciocínio dele. Refaz as
  contas críticas (soma dos 4 trimestres, regra do 4º tri, contínuas vs total, cotação para o P/L)
  e confere fonte por fonte. Aponta divergência com valor, fonte e página.
- **Passo 3 - Troca de papéis:** o Revisor refaz o cálculo do zero e o Executor vira Revisor.
  O segundo ciclo pega erro que o primeiro deixou passar. Não vale "confere, está igual".
- **Passo 4 - Decisor:** não calcula nada, só decide. Lê os 2 ciclos de revisão + as 4 travas
  da seção 6. Se os 2 ciclos concordarem e as 4 travas passarem → aprova. Se discordarem em
  qualquer ticker → TRAVA o PR inteiro, deixa em DRAFT e chama o usuário fora do PR.
- O Revisor nunca aprova o próprio cálculo. O Decisor nunca é o mesmo agente do Passo 1 ou 2
  naquele PR.
- Divergência entre Executor e Revisor > 0,02 no LPA, ou qualquer divergência em trimestre,
  fonte ou período, exige nota explicando a causa antes de aprovar.
- O resultado da revisão fica registrado no PR: quem foi Executor, quem foi Revisor, quem
  decidiu, e quais tickers divergiram e como foram resolvidos.

---

### 6.2 Fluxo "entrada única" (`utils/pendente.py`, pedido do usuário em 05/12/2026)

- O usuário manda só "adicionar TICKER" ou "novo ticker banco X" e não fica esperando no chat:
  o robô classifica (B3/EUA, banco ou não, moeda do resultado vs. moeda da cotação), busca o
  documento oficial (CVM/SEC), extrai os números e grava em `pendente/<TICKER>.json` - nunca no
  arquivo oficial direto.
- `estagiar()` recusa o rascunho (não grava nada pela metade) se faltar fonte/link/página em
  qualquer valor, ou se o resultado estiver numa moeda diferente da cotação e o destino for
  `dados_fixos.json`/`banco.json` (que assumem R$ sem campo de moeda) - esse caso só pode ir pro
  par `dados_usd.json`/`banco_usd.json` (mesma regra do ROXO34, seção 2.1).
- Pronto, o robô manda uma mensagem só ("TICKER pronto para revisar: ... Responda 'aprovar' ou
  'rejeitar'") com valor, fonte, página e o que ainda falta (ex. "falta 1T26 para fechar TTM").
  O usuário não revisa passo a passo; revisa essa tela e decide.
- "Aprovar" só libera os dados pro merge manual no arquivo oficial - continuam valendo as regras
  de sempre (rodar pytest + `verificar_alerta_bancario.py` quando tocar banco, mostrar o diff,
  esperar confirmação explícita pro commit e outra, separada, pro push). Este módulo nunca grava
  no arquivo oficial nem commita sozinho. "Rejeitar" só apaga o rascunho.
- `pendente/*.json` não é versionado (git-ignorado dentro da pasta): é estado de trabalho local,
  não histórico do projeto.

### 6.3 Modo ausência (pedida pelo usuário em 06/12/2026; merge automático liberado em 15/12/2026)

**Regra permanente - não expira em 30 dias, não é temporária. Só muda se o usuário pedir.**

- **Merge automático de PR de robô** (pedido pelo usuário em 15/12/2026, substitui o "nenhum robô
  mergeia sozinho" de 06/12): o Claude (chat ou rotina diária) PODE mergear sozinho um PR
  automático (TTM, contábil, biblioteca, banco, divergência) quando valer **A ou B**:
    - **A. Valor igual ao salvo:** nenhum número muda em relação à `main` (só datas/marcações), ou
      o número novo é idêntico ao já salvo para o mesmo ticker e período em outro arquivo oficial
      do repo (ex.: biblioteca confirmando o LPA que já está em `contabil_sec.json`).
    - **B. Tudo passa nos checks:** Testes, Qualidade e Revisão (`review.yml`) verdes no PR E as
      5 travas de `utils/revisao_pr.py` OK. Check em "action_required"/pendente (não rodou) NÃO
      conta como passou.
  Nos dois casos: as 5 travas precisam passar e o PR não pode tirar fonte/link/página que já
  existia (troca de link oficial por campo vazio = não mergeia). Não cumpriu A nem B: fica aberto
  esperando o usuário, com o motivo comentado no relatório da rotina. Banco e TTM entram nesta
  regra; nunca push direto na `main` (sempre via PR).
- **Sem exceção** (23/12/2026): guidance que passa nas 4 travas (seção 4) e listas de acompanhamento também vão por
  PR (seção 6) e seguem as condições A/B acima.
- **`.github/workflows/review.yml`**: roda em todo PR (`pull_request`) e marca o status check
  vermelho (não mergeia nada, só reprova o check) se:
    1. `python -m pytest` não passar 100%.
    2. Faltar fonte oficial + link + página em qualquer número novo (TRAVA 3).
    3. Trocar GAAP por ajustado num ticker que já era contábil (TRAVA 5).
    4. Apagar dado que já estava na main (TRAVA 1).

  PR aberto por robô não dispara checks sozinho no GitHub (ficam em "action_required"):
  `.github/workflows/checks-dos-robos.yml` roda depois de cada robô e dispara os que faltam (23/12/2026).

  Pra esse ❌ bloquear o botão "Merge" de verdade (não só aparecer vermelho), o repositório precisa
  marcar o check como obrigatório em Settings > Branches > main > "Require status checks to pass"
  - isso é configuração do GitHub, pedida separadamente, não some/aparece só por este arquivo.
- **Todo PR automático (robô) termina com um relatório fixo de 5 linhas** (Mudou / Fonte+link+página
  / Não mudou / Testes / Conflito) - ver o rodapé de `abrir_pr_banco`/`abrir_pr_banco_usd` em
  `utils/fetch_banco.py`/`utils/fetch_banco_usd.py` como modelo.
- **`CHECKLIST_MERGE.md`** (raiz do repo): 3 perguntas pra quem for revisar/mergear na ausência do
  usuário. Qualquer resposta "não" = não clica em Merge.
- Achado corrigindo este modo ausência: `.github/workflows/ttm_diario.yml` chamava
  `python utils/revisao_pr.py --ciclo 1/2 --decisor --base origin/main`, mas o arquivo não tinha
  CLI nenhuma (só funções) - o passo sempre "passava" (script vazio = exit 0) e o TTM ia direto pra
  `main` sem trava real. Corrigido: `revisao_pr.py` ganhou CLI de verdade (`--arquivo`/`--base`) e o
  workflow nunca mais faz `git push origin main`: desde 29/12/2026 grava só no ramo `dados-ttm`, com as travas OK.

## 7. Limitações conhecidas

- B3 não tem fonte equivalente à SEC para histórico longo de LPA: Média 5/10 anos pode faltar (some da tela).
- ROE trimestral só para B3 configurada; EUA ainda sem `patrimonio_trimestres`.
- Sem fonte de T-Bill/Fed Funds: card "Renda fixa" só para B3.
- Sem conversão BRL↔USD: índice em outra moeda simplesmente não entra.
- Receita não está em `dados_fixos.py` (decisão: não gravar sem definição oficial confirmada).
- Gráfico nativo de LPA e card de Retorno são montados nos 3 modos (Python não sabe a aba ativa); no Quantitativo o CSS os esconde
  (atributo `data-fintai-modo` no `<html>`, marcado por `tela/detalhe_fundo.js`; pedido do usuário, 23/12/2026).
- Cabeçalho fixo deixa de aparecer ao rolar pela 2ª metade da tela (consequência da divisão em 2 componentes).
- Preview do WhatsApp depende de ajuste no HTML estático do Streamlit (`utils/seo.py`), não oficial.
- Validação da SEC exige `SEC_CONTACT_EMAIL`; sem ele, EUA cai no Yahoo com o motivo na tela.

---

## 8. Antes de publicar

1. `python -m pytest` precisa passar. O workflow `.github/workflows/testes.yml` roda sozinho a cada
   commit e PR (Python 3.12): ❌ ao lado do commit = algo quebrou, corrigir antes de seguir.
   Teste nunca compara número exato com um JSON que robô atualiza (`contabil_sec`, `ttm_diario`, guidance...): usa a
   cópia fixa `tests/congelado/` (fixture `congelado`). Senão o balanço seguinte derruba o teste e trava o robô.
2. Mudou `tela/detalhe.*`? Rodar `python tools/gerar_demo.py` para atualizar `docs/index.html`.
3. Módulo novo com `from outro_modulo import ...` entra na lista de `importlib.reload` de `app.py`
   DEPOIS do módulo de quem importa (teste em `tests/test_app_reload.py`).
4. Biblioteca nova no `requirements.txt` entra com versão EXATA (`==`) quando afeta cálculo ou
   comportamento salvo (ex.: cookie). `streamlit`, `yfinance`, `pandas`, `numpy` já são travadas.
5. Depois do deploy no Streamlit Cloud (reboot se precisar), conferir o rodapé:
   `Versão: main@<commit>` tem que bater com o último commit da `main`.
6. Commit: mensagem curta dizendo O QUE mudou e POR QUÊ; relato longo vai no corpo do commit/PR,
   não neste arquivo.

---

## 9. Aviso legal

Este aplicativo é uma ferramenta de estudo e organização de dados públicos sobre ações. Não é
recomendação de investimento, não é consultoria, não é oferta de compra ou venda de qualquer ativo,
e não garante rentabilidade passada ou futura.

Os números exibidos vêm de fontes públicas (Yahoo Finance, CVM, SEC EDGAR, Banco Central/SGS e
RI das empresas) e podem conter erros, atrasos ou divergências entre fontes. Antes de qualquer
decisão de investimento, confira os dados nos documentos oficiais da empresa e, se necessário,
procure um profissional habilitado.

O usuário é o único responsável por suas decisões. O desenvolvedor não se responsabiliza por
perdas ou decisões tomadas com base nas informações exibidas neste aplicativo.

Texto do rodapé em todas as telas: "Ferramenta de estudo, não é recomendação de investimento."
