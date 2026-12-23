/* Cotação viva: componente sem nada na tela, o único refeito a cada 60 s. Entrega o preço novo para tela/detalhe.js, que troca
   só os números da cotação, sem refazer a tela (senão ela esmaece e volta ao topo; pedido do usuário, 23/12/2026). */
export default function (component) {
  const { data } = component;
  if (data && data.cotacao) document.dispatchEvent(new CustomEvent('fintai-cotacao', { detail: data.cotacao }));
}
