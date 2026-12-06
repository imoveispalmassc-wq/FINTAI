# Checklist antes de clicar em Merge

Pra quem está revisando um PR do FINTAI na ausência do dono do projeto. Só 3 perguntas.
**Se a resposta de qualquer uma for NÃO, não clica em Merge** - comenta no PR e espera o dono
voltar, ou peça pra alguém corrigir e abrir de novo.

## 1. Está verde?

Abra a aba "Checks" do PR. O check **"Revisão (gate de merge - modo ausência)"** (e o
**"Testes"**) têm que estar ✅. Vermelho ou cinza (ainda rodando) = não clica em Merge.

## 2. Tem fonte oficial?

Abra o diff do PR (aba "Files changed"). Todo número novo ou alterado tem que ter, perto dele,
um `link` pra um domínio oficial (`sec.gov`, `cvm.gov.br`, `rad.cvm.gov.br`, `b3.com.br`, ou o
site de Relações com Investidores da própria empresa) e uma `pagina`. Número sem link nenhum =
não clica em Merge.

## 3. O relatório bate com a tela?

Todo PR automático termina com um relatório curto: o que mudou, a fonte, o que NÃO mudou, quantos
testes passaram, se tem conflito. Leia esse relatório e confira rapidamente se o que ele diz que
mudou é só aquilo mesmo (não apareceu nenhum arquivo extra, nenhum ticker extra). Relatório
ausente, incompleto, ou que não bate com o diff real = não clica em Merge.

---

Se as 3 respostas forem SIM: pode clicar em Merge. Isso não aprova nada em nome do dono do
projeto - é só liberar o que já foi verificado automaticamente (testes + travas) e que tem fonte
rastreável, pra não travar o app enquanto ele estiver fora.
