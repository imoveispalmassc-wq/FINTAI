/* Tela inicial (30/12/2026, pedido do usuário): cada toque desce quase uma tela de notícias; no fim, o mesmo botão volta ao topo.
   Fica acima dos 2 logos fixos do Streamlit, no canto de baixo. */
export default function (component) {
  const botao = component.parentElement.querySelector('button');
  const tela = document.querySelector('[data-testid="stMain"]');
  if (!botao || !tela) return;
  const ver = () => {
    const fim = tela.scrollTop + tela.clientHeight >= tela.scrollHeight - 40;
    botao.classList.toggle('fim', fim);
    botao.querySelector('span').textContent = fim ? 'Voltar ao topo' : 'Mais notícias';
    botao.hidden = false;
  };
  botao.onclick = () => (ver(), botao.classList.contains('fim') ? tela.scrollTo({ top: 0, behavior: 'smooth' }) : tela.scrollBy({ top: tela.clientHeight * 0.75, behavior: 'smooth' }));
  tela.addEventListener('scroll', ver, { passive: true });
  const cresceu = new ResizeObserver(ver);      // o botão chega antes de as notícias ocuparem a página e se achava já no fim
  if (tela.firstElementChild) cresceu.observe(tela.firstElementChild);
  ver();
  return () => { tela.removeEventListener('scroll', ver); cresceu.disconnect(); };
}
