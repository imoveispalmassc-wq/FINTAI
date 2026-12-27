/* Com a lista salva aberta, a ação que a pessoa acabou de digitar abre na hora (default do st.tabs). Se a página se atualiza no
   meio do carregamento, a aba some por um instante e o navegador pula para a vizinha: aqui ela volta para a digitada.
   Vale só pelos primeiros segundos de cada digitação e para assim que a pessoa toca numa aba, numa tabela ou usa o teclado nas abas. */
const DURACAO = 25000;
const guarda = window.__fintaiManterAba || (window.__fintaiManterAba = { pedido: '', nome: '', ate: 0 });

function conferir() {
  if (Date.now() > guarda.ate) { clearInterval(guarda.relogio); guarda.relogio = null; return; }
  const aba = [...document.querySelectorAll('[role="tab"]')].find((a) => a.textContent.trim() === guarda.nome);
  if (aba && aba.getAttribute('aria-selected') !== 'true') aba.click();
}

// trocado a cada carga do arquivo, como em abrir_aba.js: a página aberta durante uma atualização não fica com o ouvinte antigo
const TIPOS = ['pointerdown', 'click', 'keydown'];
if (guarda.parar) for (const tipo of TIPOS) document.removeEventListener(tipo, guarda.parar, true);
guarda.parar = (e) => {
  if (e.isTrusted && e.target.closest && e.target.closest('[role="tablist"], [data-testid="stDataFrame"], .ev-troca')) guarda.ate = 0;
};
for (const tipo of TIPOS) document.addEventListener(tipo, guarda.parar, true);

export default function (component) {
  const { nome, pedido, tela } = component.data || {};
  if (pedido === guarda.pedido) return;       // a mesma digitação, em outra execução da página
  guarda.pedido = pedido;
  document.documentElement.dataset.fintaiTela = tela;       // digitou uma ação: abre nela; abriu a lista: abre na tabela
  guarda.nome = nome;
  guarda.ate = nome ? Date.now() + DURACAO : 0;
  if (nome && !guarda.relogio) guarda.relogio = setInterval(conferir, 250);
}
