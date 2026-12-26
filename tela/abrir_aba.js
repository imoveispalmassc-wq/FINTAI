/* Toque no ticker do Comparativo ou do Estudo: abre a aba daquela ação e rola até ela, sem refazer a página. O toque chega pelo Streamlit
   (`vez` muda a cada um), com duas exceções tratadas aqui: ordenar pelo título também seleciona a 1ª linha (ignorado), e
   tocar de novo na célula já selecionada não avisa ninguém (reabre a última ação). */
const ALTURA_TITULO = 35;
const estado = window.__fintaiAbrirAba || (window.__fintaiAbrirAba = { vez: 0, toque: null, aberta: null });

function abrir(ticker) {
  const nome = ticker.replace(/\.SA$/, '');     // a aba mostra o ticker sem o .SA
  const aba = [...document.querySelectorAll('[role="tab"]')].find((a) => a.textContent.trim() === nome);
  if (!aba) return;
  document.documentElement.dataset.fintaiTela = 'acao';
  aba.click();
  aba.style.scrollMarginTop = '70px';   // desconta a barra do Streamlit
  setTimeout(() => aba.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
}

if (!estado.ouvindo) {
  estado.ouvindo = true;
  // "click", e não "pointerdown": arrastar o dedo para rolar a tabela não conta como toque
  document.addEventListener('click', (e) => {
    const tabela = e.target.closest && e.target.closest('[data-testid="stDataFrame"]');
    if (!tabela) return;
    const r = tabela.getBoundingClientRect(), rolagem = tabela.querySelector('.dvn-scroller');
    const y = e.clientY - r.top, t = { x: e.clientX - r.left, linha: Math.floor((y + (rolagem ? rolagem.scrollTop : 0)) / ALTURA_TITULO) };
    estado.toque = { ...t, tabela, noTitulo: y <= ALTURA_TITULO };
    const a = estado.aberta;
    if (estado.toque.noTitulo) estado.aberta = null;      // a ordem mudou: a linha já é outra ação
    else if (a && a.tabela === tabela && a.linha === t.linha && Math.abs(a.x - t.x) < 35) abrir(a.ticker);
  }, true);
}

export default function (component) {
  const { data } = component;
  if (!data || !data.ticker || data.vez <= estado.vez) return;     // as 2 tabelas têm cada uma o seu aviso: o mais antigo não reabre nada
  estado.vez = data.vez;
  if (!estado.toque || estado.toque.noTitulo) return;
  estado.aberta = { ticker: data.ticker, tabela: estado.toque.tabela, linha: estado.toque.linha, x: estado.toque.x };
  abrir(data.ticker);
}
