/* O menu das colunas e os botões da tabela e dos gráficos são do Streamlit, que só tem inglês: aqui troca-se só o texto, na hora em que
   aparece, antes de ser desenhado. Texto fora da lista fica como veio. */
const PT = {
  'Sort ascending': 'Menor para maior', 'Sort descending': 'Maior para menor',
  'Copy column name': 'Copiar nome da coluna', 'Dataframe column menu': 'Menu da coluna',
  'Clear selection': 'Limpar seleção', 'Show/hide columns': 'Mostrar ou ocultar colunas', 'Select all': 'Selecionar todas',
  'Download as CSV': 'Baixar em CSV', 'Search': 'Buscar', 'Type to search': 'Digite para buscar',
  'Close Search': 'Fechar busca', 'Next Result': 'Próximo', 'Previous Result': 'Anterior', 'over 1000': 'mais de 1000',
  'Show data': 'Ver os dados', 'Show chart': 'Ver o gráfico', 'Download as PNG': 'Baixar imagem', 'Copy Vega-Lite spec': 'Copiar código do gráfico',
  'Fullscreen': 'Tela cheia', 'Close fullscreen': 'Sair da tela cheia',
};
const ONDE = '[data-testid^="stDataFrame"], [data-testid="stTooltipContent"], [role="tooltip"], [data-testid^="stElementToolbar"], [class*="gdg-search"], .gdg-seveqep';

// "3 results" e "1 of 3 results", da busca
const contagem = (t) => t.replace(/^(\d+ )?(of )?(\d+|over 1000) results?$/, (_, i, de, n) => `${i ? i + 'de ' : ''}${PT[n] || n} resultado${n === '1' ? '' : 's'}`);

// O Ticker só ordena de um jeito (27/12/2026, pedido do usuário): em vez do menu com as duas ordens, já aplica melhores primeiro
function menuDoTicker() {
  const nome = document.querySelector('[data-testid="stDataFrameColumnMenu"] [title="Ticker ↕"]'), menu = nome && nome.closest('[role="menu"]');
  if (!menu || menu.style.display === 'none') return;
  menu.style.display = 'none';
  const melhores = menu.querySelector('[role="menuitem"]');       // o 1º item é "Menor para maior": a posição 1 é a melhor
  if (melhores) setTimeout(() => melhores.click());
}

function traduzir() {
  menuDoTicker();
  for (const raiz of document.querySelectorAll(ONDE)) {
    const textos = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT);
    while (textos.nextNode()) { const n = textos.currentNode, v = n.nodeValue.trim(), t = PT[v] || contagem(v); if (t && t !== n.nodeValue) n.nodeValue = t; }
    for (const el of [raiz, ...raiz.querySelectorAll('[title], [aria-label], [placeholder]')]) {
      for (const a of ['title', 'aria-label', 'placeholder']) { const t = PT[el.getAttribute(a)]; if (t && t !== el.getAttribute(a)) el.setAttribute(a, t); }
    }
  }
}
export default function () {
  if (window.__fintaiMenuPt) return;
  window.__fintaiMenuPt = new MutationObserver(traduzir);
  window.__fintaiMenuPt.observe(document.body, { childList: true, characterData: true, subtree: true });
  traduzir();
}
