/* Toque no ticker do Comparativo: abre a aba daquela ação e rola até ela, sem refazer a página. O toque chega pelo Streamlit
   (`vez` muda a cada um), com duas exceções tratadas aqui: ordenar pelo título também seleciona a 1ª linha (ignorado), e
   tocar de novo na célula já selecionada não avisa ninguém (reabre a última ação). */
const ALTURA_TITULO = 35;
const estado = window.__fintaiAbrirAba || (window.__fintaiAbrirAba = { vez: 0, toque: null, aberta: null });

const abaDe = (nome) => [...document.querySelectorAll('.st-key-acoes_bloco [role="tab"]')].find((a) => a.textContent.trim() === nome);

function abrir(ticker) {
  const nome = ticker.replace(/\.SA$/, '');     // a aba mostra o ticker sem o .SA
  const aba = abaDe(nome);
  if (!aba) return;
  document.documentElement.dataset.fintaiTela = 'acao';
  aba.click();
  aba.style.scrollMarginTop = '70px';   // desconta a barra do Streamlit
  setTimeout(() => aba.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
}

// Trocado a cada carga do arquivo: com o app aberto durante uma atualização, a página guardava o toque da versão antiga (27/12/2026)
if (estado.aoTocar) document.removeEventListener('click', estado.aoTocar, true);
estado.aoTocar = (e) => {
  // "click", e não "pointerdown": arrastar o dedo para rolar a tabela não conta como toque
  // botões do Estudo: trocam o quadro e, por trás, a ação aberta, para os módulos da barra de baixo irem para ela
  const troca = e.target.closest && e.target.closest('.ev-troca button[data-estudo]');
  if (troca) {
    document.documentElement.dataset.fintaiEstudo = troca.dataset.estudo;
    const aba = abaDe(troca.dataset.estudo);
    if (aba) aba.click();
    const topo = document.querySelector('.st-key-abas_lista');
    if (topo) setTimeout(() => { topo.style.scrollMarginTop = '70px'; topo.scrollIntoView({ block: 'start' }); }, 60);      // o clique na aba rola a página
    return;
  }
  const tabela = e.target.closest && e.target.closest('[data-testid="stDataFrame"]');
  if (!tabela) return;
  const r = tabela.getBoundingClientRect(), rolagem = tabela.querySelector('.dvn-scroller');
  const y = e.clientY - r.top, t = { x: e.clientX - r.left, linha: Math.floor((y + (rolagem ? rolagem.scrollTop : 0)) / ALTURA_TITULO) };
  estado.toque = { ...t, tabela, noTitulo: y <= ALTURA_TITULO };
  const a = estado.aberta;
  if (estado.toque.noTitulo) estado.aberta = null;      // a ordem mudou: a linha já é outra ação
  else if (a && a.tabela === tabela && a.linha === t.linha && Math.abs(a.x - t.x) < 35) abrir(a.ticker);
};
document.addEventListener('click', estado.aoTocar, true);

/* O título do Ticker só tem uma ordem, melhores primeiro (27/12/2026, pedido do usuário). O Streamlit alterna melhores, piores e a original:
   com a coluna já ordenada ("↑" no título), o toque nele não chega à tabela. O menu da coluna é tratado em menu_portugues.js. */
const LARGURA_TICKER = 76, TOQUES = ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchend', 'click'];
if (estado.segurar) for (const tipo of TOQUES) window.removeEventListener(tipo, estado.segurar, true);
estado.segurar = (e) => {
  if (e.type === 'pointerdown') {
    const tabela = e.target.closest && e.target.closest('[data-testid="stDataFrame"]'), r = tabela && tabela.getBoundingClientRect();
    const titulo = tabela && tabela.querySelector('canvas thead th');
    const noTicker = !!titulo && titulo.textContent.includes('Ticker') && e.clientY - r.top <= ALTURA_TITULO && e.clientX - r.left <= LARGURA_TICKER;
    estado.preso = noTicker && (titulo.textContent.trim().startsWith('↑') || Date.now() - (estado.ordenou || 0) < 700);
    if (noTicker && !estado.preso) estado.ordenou = Date.now();
  }
  if (estado.preso) e.stopImmediatePropagation();
};
for (const tipo of TOQUES) window.addEventListener(tipo, estado.segurar, true);

export default function (component) {
  const { data } = component;
  if (!data || !data.ticker || data.vez <= estado.vez) return;     // aviso antigo não reabre nada
  estado.vez = data.vez;
  if (!estado.toque || estado.toque.noTitulo) return;
  estado.aberta = { ticker: data.ticker, tabela: estado.toque.tabela, linha: estado.toque.linha, x: estado.toque.x };
  abrir(data.ticker);
}
