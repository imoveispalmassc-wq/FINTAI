/* Faixa do índice e do dólar no Comparativo. Tocar abre uma tela só com o gráfico; o Python busca as séries e, com a tela aberta, ela se renova
   junto com os preços, a cada minuto. <dialog>: fica por cima de tudo, e a tecla Esc ou o voltar do Android fecham. */
const PERIODOS = [['hoje', 'Hoje'], ['1s', '1S'], ['1m', '1M'], ['1a', '1A'], ['5a', '5A'], ['max', 'Máx.']];
const num = (v, casas) => v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas });
const direcao = (v) => (v >= 0.005 ? 'sobe' : v <= -0.005 ? 'desce' : '');
const seta = (v) => ({ sobe: '▲ ', desce: '▼ ' }[direcao(v)] || '');
const dois = (n) => String(n).padStart(2, '0');
const novo = (tag, classe, texto) => { const e = document.createElement(tag); if (classe) e.className = classe; if (texto !== undefined) e.textContent = texto; return e; };

function quando(ms, k) {
  const d = new Date(ms), dia = `${dois(d.getUTCDate())}/${dois(d.getUTCMonth() + 1)}`, hora = `${dois(d.getUTCHours())}:${dois(d.getUTCMinutes())}`;
  return k === 'hoje' ? hora : k === '1s' || k === '1m' ? `${dia}, ${hora}` : `${dia}/${d.getUTCFullYear()}`;
}
function rotulo(ms, k) {
  const d = new Date(ms), dia = `${dois(d.getUTCDate())}/${dois(d.getUTCMonth() + 1)}`;
  return k === 'hoje' ? quando(ms, k) : k === '1s' || k === '1m' ? dia : k === '1a' ? `${dois(d.getUTCMonth() + 1)}/${String(d.getUTCFullYear()).slice(2)}` : String(d.getUTCFullYear());
}

function desenhar(caixa, s, k, valor, aoTocar) {
  const L = caixa.clientWidth, A = caixa.clientHeight;
  if (!L || !A) return;
  const min = Math.min(...s.c, k === 'hoje' ? s.base : Infinity), max = Math.max(...s.c, k === 'hoje' ? s.base : -Infinity), folga = (max - min || max * 0.01) * 0.06;
  const y0 = min - folga, y1 = max + folga, topo = 8, pe = A - 24;
  const marcas = [0, 1, 2, 3].map((i) => min + ((max - min) * i) / 3), direita = Math.max(...marcas.map((m) => valor(m).length)) * 7 + 8, W = L - direita;
  const n = s.c.length, x = (i) => (i / (n - 1)) * (W - 4) + 2, y = (v) => pe - ((v - y0) / (y1 - y0)) * (pe - topo);     // pontos em sequência, sem buraco de noite e fim de semana
  const cor = s.variacao < 0 ? '#f87171' : '#34d399', linha = s.c.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join('');
  const datas = [0, 1, 2, 3].map((i) => Math.round(((n - 1) * i) / 3));
  caixa.innerHTML = `<svg viewBox="0 0 ${L} ${A}" role="img" aria-label="Gráfico do período">
    ${marcas.map((m) => `<line x1="0" x2="${W}" y1="${y(m)}" y2="${y(m)}" stroke="currentColor" opacity=".12"/><text x="${L}" y="${y(m) + 4}" text-anchor="end">${valor(m)}</text>`).join('')}
    ${k === 'hoje' ? `<line x1="0" x2="${W}" y1="${y(s.base)}" y2="${y(s.base)}" stroke="currentColor" opacity=".5" stroke-dasharray="4 4"/>` : ''}
    <path d="${linha}L${x(n - 1)} ${pe}L${x(0)} ${pe}Z" fill="${cor}" opacity=".12"/><path d="${linha}" fill="none" stroke="${cor}" stroke-width="2" stroke-linejoin="round"/>
    ${datas.map((i, j) => `<text x="${x(i)}" y="${A - 4}" text-anchor="${j === 0 ? 'start' : j === 3 ? 'end' : 'middle'}">${rotulo(s.t[i], k)}</text>`).join('')}
    <g class="dedo" visibility="hidden"><line y1="${topo}" y2="${pe}" stroke="currentColor" opacity=".6"/><circle r="5" fill="${cor}" stroke="#fff" stroke-width="2"/></g></svg>`;
  const svg = caixa.firstElementChild, dedo = svg.querySelector('.dedo');
  const mover = (e) => {
    const i = Math.max(0, Math.min(n - 1, Math.round(((e.clientX - svg.getBoundingClientRect().left - 2) / (W - 4)) * (n - 1))));
    dedo.setAttribute('visibility', 'visible');
    dedo.firstElementChild.setAttribute('x1', x(i)); dedo.firstElementChild.setAttribute('x2', x(i));
    dedo.lastElementChild.setAttribute('cx', x(i)); dedo.lastElementChild.setAttribute('cy', y(s.c[i]));
    aoTocar(i);
  };
  const sair = () => { dedo.setAttribute('visibility', 'hidden'); aoTocar(null); };
  svg.onpointerdown = mover; svg.onpointermove = mover; svg.onpointerleave = sair; svg.onpointercancel = sair;
  svg.onpointerup = (e) => { if (e.pointerType !== 'mouse') sair(); };
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const raiz = parentElement.querySelector('.mercado');
  if (!raiz) return;
  const eu = raiz.__mercado || (raiz.__mercado = { aberto: null, periodo: 'hoje', dados: {} });
  eu.data = data; eu.avisar = setTriggerValue;
  if (data.series && data.simbolo) eu.dados[data.simbolo] = data.series;

  let faixa = raiz.querySelector('.faixa'), tela = raiz.querySelector('dialog');
  if (!faixa) {
    faixa = novo('div', 'faixa'); tela = novo('dialog', 'tela');
    raiz.append(faixa, tela);
    tela.addEventListener('close', () => { eu.aberto = null; eu.avisar('tela', ''); });
  }

  const pintar = () => {
    const c = eu.data.celulas.find((a) => a.simbolo === eu.aberto);
    if (!c) { if (tela.open) tela.close(); return; }
    const valor = (v) => `${c.moeda}${num(v, c.casas)}`, series = eu.dados[c.simbolo], tem = PERIODOS.filter(([k]) => series && series[k]);
    const k = tem.some(([p]) => p === eu.periodo) ? eu.periodo : (tem[0] || [])[0], s = k && series[k];
    const dentro = novo('div', 'dentro'), voltar = novo('button', 'voltar', '‹ Voltar'), preco = novo('div', 'valor', valor(c.preco)), mudou = novo('div', 'mudou'), caixa = novo('div', 'grafico');
    voltar.type = 'button'; voltar.onclick = () => tela.close();
    dentro.append(voltar, novo('div', 'nome', c.nome + (c.moeda ? ' (US$ 1 em reais)' : '')), preco, mudou);
    const texto = (v, resto) => { mudou.className = `mudou ${direcao(v)}`; mudou.textContent = `${seta(v)}${num(Math.abs(v), 2)}%`; mudou.append(novo('small', '', resto)); };
    if (s) {
      texto(s.variacao, s.desde);
      const barra = novo('div', 'periodos');
      tem.forEach(([p, nome]) => { const b = novo('button', '', nome); b.type = 'button'; b.setAttribute('aria-pressed', p === k); b.onclick = () => { eu.periodo = p; pintar(); }; barra.append(b); });
      const pontas = novo('div', 'extremos');
      [['Mínima', Math.min(...s.c)], ['Máxima', Math.max(...s.c)]].forEach(([nome, v]) => { const e = novo('span', '', nome); e.append(novo('b', '', valor(v))); pontas.append(e); });
      dentro.append(barra, caixa, pontas);
    } else dentro.append(novo('div', 'espera', series ? 'Dados indisponíveis' : 'Carregando…'));
    dentro.append(novo('div', 'fonte', `Fonte: Yahoo Finance${c.hora ? ` · ${c.hora}` : ''} · atualiza a cada minuto${s ? ' · deslize o dedo no gráfico para ver cada data' : ''}`));
    tela.replaceChildren(dentro);
    if (!tela.open) tela.showModal();
    if (s) desenhar(caixa, s, k, valor, (i) => {
      eu.dedo = i !== null;
      preco.textContent = valor(i === null ? c.preco : s.c[i]);
      if (i === null) texto(s.variacao, s.desde); else texto((s.c[i] / s.base - 1) * 100, quando(s.t[i], k));
    });
  };

  faixa.replaceChildren(...data.celulas.map((c) => {
    const b = novo('button'); b.type = 'button'; b.setAttribute('aria-label', `Abrir o gráfico: ${c.nome}`);
    b.append(novo('span', '', `${c.nome} ›`), novo('b', '', `${c.moeda}${num(c.preco, c.casas)}`));
    if (c.dia !== null) b.append(novo('i', direcao(c.dia), `${seta(c.dia)}${num(Math.abs(c.dia), 2)}%`));
    b.onclick = () => { eu.aberto = c.simbolo; eu.periodo = 'hoje'; eu.dedo = false; pintar(); eu.avisar('tela', c.simbolo); };
    return b;
  }));
  if (eu.aberto && !eu.dedo) pintar();          // com o dedo no gráfico, a renovação espera a próxima volta
  const virou = () => { if (eu.aberto) pintar(); };
  window.addEventListener('resize', virou);
  return () => window.removeEventListener('resize', virou);
}
