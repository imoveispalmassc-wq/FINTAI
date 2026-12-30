/* Toque no ticker do Comparativo: abre a aba daquela ação e rola até ela, sem refazer a página. Quem diz a ação é a própria tabela, na hora
   (30/12/2026: pelo servidor, o toque com a página ainda carregando se perdia). O aviso do Streamlit (`vez` muda a cada um) só vale quando a
   tabela não deu a resposta, com duas exceções tratadas aqui: ordenar pelo título também seleciona a 1ª linha (ignorado), e tocar de novo
   na célula já selecionada não avisa ninguém (reabre a última ação). */
const ALTURA_TITULO = 35, TABELA = '.st-key-lista_bloco [data-testid="stDataFrame"]';
const estado = window.__fintaiAbrirAba || (window.__fintaiAbrirAba = { vez: 0, toque: null, aberta: null });

const abaDe = (nome) => [...document.querySelectorAll('.st-key-acoes_bloco [role="tab"]')].find((a) => a.textContent.trim() === nome);

// Pedido à espera: a pessoa vê que o toque valeu
function esperar(nome) {
  clearInterval(estado.esperando);
  document.querySelectorAll('.fintai-abrindo').forEach((e) => e.remove());
  if (!nome) return;
  const aviso = Object.assign(document.createElement('div'), { className: 'fintai-abrindo', textContent: `Abrindo ${nome}...` });
  aviso.style.cssText = 'position:fixed;left:50%;bottom:130px;transform:translateX(-50%);z-index:999999;padding:10px 18px;border-radius:12px;'
    + 'background:#e3e7ee;color:#10151f;font:600 15px Inter,system-ui,sans-serif;white-space:nowrap;box-shadow:0 4px 18px #0008';
  document.body.appendChild(aviso);
  const limite = Date.now() + 60000;
  estado.esperando = setInterval(() => {
    if (abaDe(nome)) abrir(nome);
    else if (Date.now() > limite) esperar(null);
  }, 200);
}

function abrir(ticker) {
  const nome = ticker.replace(/\.SA$/, '');     // a aba mostra o ticker sem o .SA
  const aba = abaDe(nome);
  esperar(aba ? null : nome);           // a tela da ação ainda não chegou: abre assim que ela existir; outro toque troca o pedido
  if (!aba) return;
  document.documentElement.dataset.fintaiTela = 'acao';
  aba.click();
  aba.style.scrollMarginTop = '70px';   // desconta a barra do Streamlit
  setTimeout(() => aba.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
}

// A ação da linha tocada, lida da própria tabela: a coluna Ticker guarda a posição e `ordem` diz que ação é cada posição (ver lerOrdem)
function acaoDaLinha(tabela, linha) {
  if (tabela.closest('.st-key-lista_espera')) {          // lista ainda enchendo: as linhas seguem a ordem da lista, se ninguém ordenou
    const ordenada = [...tabela.querySelectorAll('canvas thead th')].some((c) => /^[↑↓]/.test(c.textContent.trim()));
    return ordenada ? null : (estado.espera || [])[linha - 1] || null;
  }
  const ordem = estado.ordem || [], linhas = [...tabela.querySelectorAll('canvas table tbody tr')];
  if (linhas.length !== ordem.length || !linhas[linha - 1]) return null;       // tabela pela metade: quem responde é o servidor
  return ordem[parseInt((linhas[linha - 1].querySelector('td') || {}).textContent, 10) - 1] || null;
}

// clique do app no nome de uma coluna, a `x` da borda da tabela
function clicarNome(tabela, x) {
  const alvo = tabela.querySelector('canvas'), r = tabela.getBoundingClientRect(), onde = { bubbles: true, cancelable: true, view: window,
    clientX: r.left + x, clientY: r.top + ALTURA_TITULO / 2, pointerId: 1, pointerType: 'mouse', isPrimary: true };
  const mandar = (tipo) => { estado.meu = true; alvo.dispatchEvent(new (tipo === 'click' ? MouseEvent : PointerEvent)(tipo, onde)); estado.meu = false; };
  mandar('pointerdown');
  setTimeout(() => { mandar('pointerup'); mandar('click'); }, 50);       // a tabela precisa registrar o "apertou" antes do "soltou"
}

/* Menu da setinha: quando outra coluna já está na direção escolhida, o Streamlit desliga a ordem em vez de aplicar (com as melhores em "↑",
   "Menor para maior" no "Fora do pregão" voltava à ordem da lista; 27/12/2026). Sem ordem nenhuma, 1 clique no nome = menor para maior, 2 = o contrário. */
const LARGURA_SETINHA = 31;
function ordenarPeloMenu(item) {
  const { tabela, x } = estado.toque, sobe = item === item.parentElement.querySelector('[role="menuitem"]');
  const tem = (setas) => [...tabela.querySelectorAll('canvas thead th')].some((t) => setas.includes(t.textContent.trim()[0]));
  const vaiDesligar = tem(sobe ? '↑' : '↓');
  setTimeout(() => {
    if (!vaiDesligar && tem('↑↓')) return;
    clicarNome(tabela, x - LARGURA_SETINHA);
    if (!sobe) setTimeout(() => clicarNome(tabela, x - LARGURA_SETINHA), 150);
  }, vaiDesligar ? 60 : 400);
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
  if (e.target.closest && e.target.closest('.st-key-minha_ordem button')) {      // a tabela nova só chega do servidor: a fila não espera por ela
    estado.velha = document.querySelector(TABELA);
    guardarOrdem(null);
    return;
  }
  const item = e.target.closest && e.target.closest('[data-testid="stDataFrameColumnMenu"] [role="menuitem"]');
  if (item && estado.toque && estado.toque.noTitulo) return ordenarPeloMenu(item);
  const tabela = e.target.closest && e.target.closest('[data-testid="stDataFrame"]');
  if (!tabela) return;
  estado.velha = null;
  const r = tabela.getBoundingClientRect(), rolagem = tabela.querySelector('.dvn-scroller');
  const y = e.clientY - r.top, t = { x: e.clientX - r.left, linha: Math.floor((y + (rolagem ? rolagem.scrollTop : 0)) / ALTURA_TITULO) };
  estado.toque = { ...t, tabela, noTitulo: y <= ALTURA_TITULO };
  const a = estado.aberta;
  const naHora = !estado.toque.noTitulo && t.x <= estado.larguraTicker && acaoDaLinha(tabela, t.linha);
  if (naHora) {
    estado.local = { nome: naHora, quando: Date.now() };
    estado.aberta = null;
    abrir(naHora);
  } else if (estado.toque.noTitulo) estado.aberta = null;      // a ordem mudou: a linha já é outra ação
  else if (a && a.tabela === tabela && a.linha === t.linha && Math.abs(a.x - t.x) < 35) abrir(a.ticker);
};
document.addEventListener('click', estado.aoTocar, true);

/* O título do Ticker só tem uma ordem, melhores primeiro (27/12/2026, pedido do usuário). O Streamlit alternaria melhores, piores e a original,
   e na setinha abriria um menu que desfaz a ordem quando outra coluna já está com "↑". Por isso o toque no título não chega à tabela: se ela
   ainda não está ordenada pelo Ticker, vai no lugar dele um clique no nome da coluna. Quem volta à ordem da lista é o botão "Desfazer". */
const LARGURA_TICKER = 83, TOQUES = ['pointerdown', 'pointerup', 'mousedown', 'mouseup', 'touchstart', 'touchend', 'click'];
if (estado.segurar) for (const tipo of TOQUES) window.removeEventListener(tipo, estado.segurar, true);
estado.segurar = (e) => {
  if (estado.meu) return;
  if (e.type === 'pointerdown') {
    const tabela = e.target.closest && e.target.closest('[data-testid="stDataFrame"]'), r = tabela && tabela.getBoundingClientRect();
    const titulo = tabela && tabela.querySelector('canvas thead th');
    const noTicker = !!titulo && titulo.textContent.includes('Ticker') && e.clientY - r.top <= ALTURA_TITULO && e.clientX - r.left <= (estado.larguraTicker || LARGURA_TICKER);
    estado.preso = noTicker ? tabela : null;
  }
  if (!estado.preso) return;
  e.stopImmediatePropagation();
  if (e.type !== 'click') return;
  const ordenada = estado.preso.querySelector('canvas thead th').textContent.trim().startsWith('↑');
  if (ordenada || Date.now() - (estado.ordenou || 0) < 700) return;
  estado.ordenou = Date.now();
  clicarNome(estado.preso, 20);
};
for (const tipo of TOQUES) window.addEventListener(tipo, estado.segurar, true);

/* A fila do Estudo segue a ordem que está na tabela (27/12/2026, pedido do usuário). A coluna Ticker guarda a posição pelo Estudo (1, 2, 3...);
   `ordem` diz que ação é cada posição e `lista`, a ordem salva. null = a tabela está na ordem da lista. */
function guardarOrdem(nova) {
  window.__fintaiOrdem = nova;
  document.documentElement.toggleAttribute('data-fintai-ordenada', !!nova);       // só fora da sequência salva o botão "Desfazer" aparece
  window.dispatchEvent(new Event('fintai-ordem'));
}
function lerOrdem(data, avisar) {
  const tabela = document.querySelector(TABELA);
  if (!tabela || tabela === estado.velha) return;
  const linhas = [...tabela.querySelectorAll('canvas table tbody tr')];
  const nomes = linhas.map((l) => data.ordem[parseInt((l.querySelector('td') || {}).textContent, 10) - 1]);
  if (nomes.length !== data.ordem.length || nomes.some((n) => !n) || new Set(nomes).size !== nomes.length) return;     // tabela escondida ou pela metade
  // "Fora do pregão": quem não tem after fica no fim. Na tabela isso depende da direção, e quem troca o valor é o app.py
  const fora = [...tabela.querySelectorAll('canvas thead th')].map((t) => t.textContent.trim()).find((t) => /^[↑↓] Fora/.test(t));
  if (fora && data.semAfter.length) {
    const desce = fora[0] === '↓';
    if (desce !== data.foraDesce) avisar('fora', desce ? 'desce' : 'sobe');
    nomes.sort((a, b) => data.semAfter.includes(a) - data.semAfter.includes(b));
  }
  const nova = nomes.join() === data.lista.join() ? null : nomes;
  if (String(nova) === String(window.__fintaiOrdem || null)) return;
  guardarOrdem(nova);
}
function espelharOrdem(data, avisar) {
  const bloco = document.querySelector('.st-key-lista_bloco');
  if (estado.espelho) estado.espelho.disconnect();
  if (!bloco || !data || !data.ordem) return;
  // lista mudou: espera a tabela se refazer, senão as linhas antigas passariam por outra ordem. No resto, lê logo: a pessoa pode ir direto ao Estudo
  const mudou = data.lista.join() !== estado.lista ? Date.now() + 500 : 0;
  estado.lista = data.lista.join();
  const depois = () => { clearTimeout(estado.lendo); estado.lendo = setTimeout(() => lerOrdem(data, avisar), Math.max(40, mudou - Date.now())); };
  estado.espelho = new MutationObserver(depois);
  estado.espelho.observe(bloco, { childList: true, subtree: true, characterData: true });
  depois();
}

export default function (component) {
  const { data } = component;
  if (data && data.espera) { estado.espera = data.espera; estado.larguraTicker = data.larguraTicker; return; }
  if (data && data.ordem) { estado.ordem = data.ordem; estado.larguraTicker = data.larguraTicker; }
  espelharOrdem(data, component.setTriggerValue);
  if (!data || !data.ticker || data.vez <= estado.vez) return;     // aviso antigo não reabre nada
  estado.vez = data.vez;
  if (!estado.toque || estado.toque.noTitulo) return;
  if (estado.local && estado.local.nome === data.ticker.replace(/\.SA$/, '') && Date.now() - estado.local.quando < 90000) return;     // já aberta pelo toque
  estado.aberta = { ticker: data.ticker, tabela: estado.toque.tabela, linha: estado.toque.linha, x: estado.toque.x };
  abrir(data.ticker);
}
