/* Cotação viva: componente sem nada na tela, o único refeito a cada 60 s. Entrega o preço novo para tela/detalhe.js, que troca
   só os números da cotação, sem refazer a tela (senão ela esmaece e volta ao topo; pedido do usuário, 23/12/2026). */
export default function (component) {
  const { data } = component;
  if (!data || !data.cotacao) return;
  document.dispatchEvent(new CustomEvent('fintai-cotacao', { detail: data.cotacao }));
  const barra = document.querySelector('[data-testid="stHeader"]');
  if (barra) document.documentElement.style.setProperty('--altura-barra', `${barra.getBoundingClientRect().height}px`);      // o topo do Estudo para logo abaixo dela
  // Estudo (28/12/2026): fica fora da tela da ação; as duas peças chegam prontas do Python (tela/estudo_visual.py, cotacao_viva)
  const quadro = [...document.querySelectorAll('.ev-ind')].find((q) => q.dataset.ticker === data.cotacao.ticker), e = data.estudo;
  if (!quadro || !e) return;
  const topo = quadro.querySelector('.ev-topo > div'), hoje = quadro.querySelector('[data-vivo]');
  if (topo && e.topo) topo.innerHTML = e.topo;
  const soInforma = hoje && hoje.closest('li.informa');      // no Brasil o Conservador só informa: troca o bloco inteiro, sem cor de aprovado
  if (soInforma && e.informa) soInforma.outerHTML = e.informa;
  else if (hoje && e.preco) hoje.outerHTML = e.preco;
  const titulo = quadro.querySelector('[data-titulo]');
  if (titulo) titulo.textContent = e.titulo;
  e.etapas.forEach((li, i) => { const velha = quadro.querySelector(`li[data-etapa="${i + 1}"]`); if (velha) velha.outerHTML = li; });
}
