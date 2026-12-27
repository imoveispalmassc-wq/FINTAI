/* Fila de tickers do Estudo: segurar o dedo no ticker (no mouse, só arrastar) e levar para o lado muda a ordem da lista. Toque simples
   continua abrindo a ação e deslizar continua rolando a fila. A fila também rola sozinha até a ação aberta.
   Com o Comparativo em outra ordem (melhores primeiro, "Fora do pregão"...), a fila segue a dele e não se arrasta: soltar gravaria
   aquela ordem por cima da lista da pessoa.
   Quem troca de lugar é sempre o botão vizinho: tirar do lugar o que está no dedo cortaria o toque. */
const SEGURAR = 350, FOLGA = 8, ESPERA = 1200, BORDA = 44;

export default function (component) {
  const { data, setTriggerValue } = component;
  const bloco = document.querySelector('.st-key-fila_estudo');
  if (!bloco) return;
  const eu = bloco.__fila || (bloco.__fila = { fila: null, rolagem: null, toque: null, arrasto: null, relogio: null, pendente: false, engole: 0, guarda: { ate: 0 }, mostrada: null, seguindo: false });
  eu.avisar = setTriggerValue;

  const ordem = () => [...eu.fila.children].map((b) => b.dataset.estudo);
  const enviar = () => { clearTimeout(eu.relogio); if (eu.pendente && eu.fila) { eu.pendente = false; manterAberta(); eu.avisar('ordem', ordem()); } };

  // a página se refaz com a ordem nova: por alguns segundos, a ação aberta continua a mesma (o Streamlit pode abrir a vizinha) e a fila
  // fica no mesmo lugar da tela (um aviso que some lá em cima puxaria tudo). Qualquer toque da pessoa encerra isso.
  const manter = () => {
    const g = eu.guarda;
    if (Date.now() > g.ate) { clearInterval(g.relogio); return; }
    const aba = [...document.querySelectorAll('.st-key-acoes_bloco [role="tab"]')].find((x) => x.textContent.trim() === g.nome);
    if (aba && aba.getAttribute('aria-selected') !== 'true') aba.click();
    if (document.documentElement.dataset.fintaiEstudo !== g.nome) document.documentElement.dataset.fintaiEstudo = g.nome;
    const pagina = document.querySelector('[data-testid="stMain"]');
    const fugiu = eu.fila && eu.fila.clientWidth ? eu.fila.getBoundingClientRect().top - g.topo : 0;
    if (pagina && Math.abs(fugiu) > 1) pagina.scrollTop += fugiu;
  };
  const manterAberta = () => {
    clearInterval(eu.guarda.relogio);
    eu.guarda = { nome: document.documentElement.dataset.fintaiEstudo, topo: eu.fila.getBoundingClientRect().top, ate: Date.now() + 8000, relogio: setInterval(manter, 50) };
  };
  const mexeu = (e) => { if (e.isTrusted) eu.guarda.ate = 0; };

  // uma vez por ação aberta: a tela da ação regrava o mesmo nome a cada segundo, e a fila voltava sozinha enquanto a pessoa rolava (27/12/2026)
  const mostrarAberta = () => {
    const nome = document.documentElement.dataset.fintaiEstudo;
    const f = eu.fila, b = f && !eu.arrasto && Date.now() > eu.guarda.ate && nome !== eu.mostrada && [...f.children].find((x) => x.dataset.estudo === nome);
    if (!b || !f.clientWidth) return;
    eu.mostrada = nome;
    const r = b.getBoundingClientRect(), q = f.getBoundingClientRect();
    if (r.left < q.left || r.right > q.right) f.scrollLeft += r.left + r.width / 2 - q.left - q.width / 2;
  };
  const seguirTabela = () => {
    const f = eu.fila, nomes = window.__fintaiOrdem || (eu.seguindo ? data.nomes : null);
    eu.seguindo = !!window.__fintaiOrdem;
    if (!f || !nomes || eu.arrasto) return;
    const lugar = (b) => { const n = nomes.indexOf(b.dataset.estudo); return n < 0 ? nomes.length : n; };
    const certa = [...f.children].sort((a, b) => lugar(a) - lugar(b));
    if (certa.every((b, n) => b === f.children[n])) return;
    f.append(...certa);
    f.scrollLeft = 0;                                             // ordem nova: a fila começa pela primeira
    eu.rolagem = 0;
    eu.mostrada = document.documentElement.dataset.fintaiEstudo;
  };
  const largura = new ResizeObserver(mostrarAberta);              // a aba Estudo apareceu
  const acharFila = () => {
    const f = bloco.querySelector('.ev-troca');
    if (f === eu.fila) return;
    largura.disconnect();
    if (eu.arrasto) { cancelAnimationFrame(eu.arrasto.quadro); eu.arrasto = null; }
    eu.fila = f;
    if (!f) return;
    seguirTabela();
    if (eu.rolagem !== null) f.scrollLeft = eu.rolagem;           // a página refez a fila: ela fica onde estava
    largura.observe(f);
  };
  eu.fila = null;
  acharFila();
  const refez = new MutationObserver(acharFila), trocou = new MutationObserver(mostrarAberta);
  refez.observe(bloco, { childList: true, subtree: true });
  trocou.observe(document.documentElement, { attributes: true, attributeFilter: ['data-fintai-estudo'] });

  const seguir = () => {
    const a = eu.arrasto;
    if (!a) return;
    const q = eu.fila.getBoundingClientRect();
    if (a.x < q.left + BORDA) eu.fila.scrollLeft -= 6;            // na beirada, a fila anda junto
    else if (a.x > q.right - BORDA) eu.fila.scrollLeft += 6;
    for (;;) {
      a.botao.style.transform = '';
      const d = a.x - a.pega - a.botao.getBoundingClientRect().left;
      const v = d < 0 ? a.botao.previousElementSibling : a.botao.nextElementSibling;
      if (v && Math.abs(d) > v.offsetWidth / 2 + 4) { if (d < 0) a.botao.after(v); else a.botao.before(v); a.mudou = true; continue; }
      a.botao.style.transform = `translateX(${v ? d : Math.max(-6, Math.min(6, d))}px) scale(1.06)`;
      break;
    }
    a.quadro = requestAnimationFrame(seguir);
  };
  const levantar = () => {
    const t = eu.toque;
    eu.toque = null;
    if (!t || !t.botao.isConnected) return;
    clearTimeout(t.relogio);
    clearTimeout(eu.relogio);
    eu.arrasto = { id: t.id, botao: t.botao, x: t.x, pega: t.x - t.botao.getBoundingClientRect().left, mudou: false };
    t.botao.classList.add('na-mao');
    seguir();
  };
  const desistir = () => { if (eu.toque) clearTimeout(eu.toque.relogio); eu.toque = null; };

  const pegar = (e) => {
    const botao = e.target.closest('.ev-troca button');
    if (!botao || !data.ativo || window.__fintaiOrdem || eu.arrasto || !e.isPrimary || (e.pointerType === 'mouse' && e.button !== 0)) return;
    desistir();
    eu.toque = { id: e.pointerId, botao, x: e.clientX, x0: e.clientX, y0: e.clientY, mouse: e.pointerType === 'mouse' };
    if (!eu.toque.mouse) eu.toque.relogio = setTimeout(levantar, SEGURAR);
  };
  const mover = (e) => {
    if (eu.arrasto && e.pointerId === eu.arrasto.id) { eu.arrasto.x = e.clientX; return; }
    const t = eu.toque;
    if (!t || e.pointerId !== t.id) return;
    t.x = e.clientX;
    if (Math.hypot(e.clientX - t.x0, e.clientY - t.y0) > FOLGA) { if (t.mouse) levantar(); else desistir(); }      // dedo andou antes: é rolagem
  };
  const soltar = (e) => {
    desistir();
    const a = eu.arrasto;
    if (!a || e.pointerId !== a.id) return;
    cancelAnimationFrame(a.quadro);
    eu.arrasto = null;
    a.botao.style.transform = '';
    a.botao.classList.remove('na-mao');
    eu.engole = Date.now() + 400;                                 // soltar depois de segurar não abre a ação
    if (a.mudou) eu.pendente = true;
    clearTimeout(eu.relogio);
    if (eu.pendente) eu.relogio = setTimeout(enviar, ESPERA);
  };
  const segurarPagina = (e) => { if (eu.arrasto && e.cancelable) e.preventDefault(); };
  const semMenu = (e) => { if ((eu.toque || eu.arrasto) && e.target.closest('.ev-troca')) e.preventDefault(); };
  const clique = (e) => { if (Date.now() < eu.engole && e.target.closest && e.target.closest('.ev-troca')) { e.preventDefault(); e.stopImmediatePropagation(); } };
  const rolou = (e) => { if (e.target === eu.fila) eu.rolagem = eu.fila.scrollLeft; };

  const ouvintes = [[window, 'fintai-ordem', seguirTabela], [bloco, 'pointerdown', pegar], [document, 'pointermove', mover], [document, 'pointerup', soltar], [document, 'pointercancel', soltar],
    [bloco, 'touchmove', segurarPagina, { passive: false }], [bloco, 'contextmenu', semMenu], [window, 'click', clique, true], [document, 'pointerdown', mexeu, true], [document, 'wheel', mexeu, { passive: true, capture: true }], [bloco, 'scroll', rolou, true]];
  ouvintes.forEach(([onde, tipo, f, op]) => onde.addEventListener(tipo, f, op));
  return () => {
    ouvintes.forEach(([onde, tipo, f, op]) => onde.removeEventListener(tipo, f, op));
    [largura, refez, trocou].forEach((o) => o.disconnect());
    desistir();
    setTimeout(() => { if (!bloco.isConnected) enviar(); });     // saiu da tela antes da espera: a ordem não se perde
  };
}
