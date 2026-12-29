# FINTAI

Painel de estudo de ações do Brasil e dos EUA, com dados rastreáveis e linguagem neutra. Mostra fatos e posição de preço; nunca diz o que fazer.

## O que o app mostra

- **Estudo:** a ação em 3 etapas. EUA: Crescimento, Conservador e Quantitativo. Brasil: Crescimento, Quantitativo e Dividendos.
- **Comparativo:** a lista de ações lado a lado: a da pessoa ou as listas FINTAI EUA e FINTAI Brasil.
- **Crescimento, Quantitativo e Conservador:** o detalhe de cada ação.

## Rodar

    pip install -r requirements.txt
    streamlit run app.py

## Regras

Dados, cálculos e textos seguem o `CLAUDE.md`: todo número tem fonte identificável (CVM, SEC EDGAR, RI da empresa, Banco Central/SGS ou
Yahoo Finance), nada é inventado e o que falta não aparece. Leia antes de mudar qualquer número, texto ou conta.

## Estrutura

O mapa completo de arquivos está na seção 1 do `CLAUDE.md`. Em resumo:

- `app.py`: página do Streamlit, busca de dados, listas e Comparativo.
- `tela/`: dados e desenho da tela da ação e do Estudo.
- `utils/`: regras, leitura das fontes oficiais e robôs; os `.json` são os dados oficiais gravados.
- `components/`: gráficos de barras.
- `.github/workflows/`: robôs agendados e os checks dos PRs.
- `tools/gerar_demo.py`: gera `docs/index.html`, a página de exemplo. Rode de novo sempre que a tela mudar.
- `tests/` e `utils/tests/`: testes.

Os robôs não gravam número direto na `main`: abrem PR para revisão. O histórico diário fica nos ramos `dados-fechamentos`,
`dados-estudo` e `dados-ttm`.

## Testes

    pip install -r requirements-dev.txt
    python -m pytest

Ferramenta de estudo, não é recomendação de investimento.
