/* Faixa do índice, do Brent e do dólar no Comparativo. Tocar abre uma tela só com o gráfico; o Python busca as séries e, com a tela aberta, ela se renova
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

// 1, 2 ou 5 vezes uma potência de 10: a escala e a régua andam em números redondos
const redondo = (v) => { const p = 10 ** Math.floor(Math.log10(v)), m = v / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p; };

/* Régua deitada (29/12/2026, pedido do usuário): vai para qualquer preço, até fora do que o gráfico mostra. Encostou na borda, a escala se abre.
   Curva, níveis e régua ficam sempre na altura exata do valor. */
function desenhar(caixa, s, k, valor, casas, regua) {
  const L = caixa.clientWidth, A = caixa.clientHeight;
  if (!L || !A) return;
  const valores = [...s.c, ...(k === 'hoje' ? [s.base] : []), ...(regua.preco ? [regua.preco] : [])], agora = s.c[s.c.length - 1];
  const min = Math.min(...valores), max = Math.max(...valores), folga = (max - min || max * 0.01) * 0.1;
  let y0 = Math.max(0, min - folga), y1 = max + folga;
  const topo = 8, pe = A - 24, n = s.c.length, cor = regua.neutro ? '#a5b4fc' : s.variacao < 0 ? '#f87171' : '#34d399';
  const direita = Math.max(valor(y0).length, valor(y1).length) * 7.4 + 26, W = L - direita;
  const x = (i) => (i / (n - 1)) * (W - 8) + 2, y = (v) => pe - ((v - y0) / (y1 - y0)) * (pe - topo);     // pontos em sequência, sem buraco de noite e fim de semana
  caixa.innerHTML = `<svg viewBox="0 0 ${L} ${A}" role="img" aria-label="Gráfico do período"></svg>`;
  const svg = caixa.firstElementChild, datas = [0, 1, 2, 3].map((i) => Math.round(((n - 1) * i) / 3));

  const certo = (v) => { const passo = Math.max(redondo((y1 - y0) / 400), 10 ** -casas); return Math.max(passo, Math.round(v / passo) * passo); };
  regua.em = regua.preco || certo((y0 + y1) / 2);          // sem marcar nada, a régua espera no meio do gráfico (29/12/2026, pedido do usuário)

  const pintar = () => {
    const passo = redondo((y1 - y0) / 5), marcas = [];
    for (let m = Math.ceil(y0 / passo) * passo; m <= y1; m += passo) marcas.push(m);
    const linha = s.c.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(''), em = regua.em, h = y(em), meio = W / 2, convite = !regua.preco;
    const nivel = (chave, nome, tom) => { const a = (s.niveis || {})[chave]; if (!a) return ''; const b = y(a.preco);
      return `<line x1="0" x2="${W}" y1="${b}" y2="${b}" stroke="${tom}" stroke-width="1.5" stroke-dasharray="2 5" stroke-linecap="round"/>
        <text class="nivel" x="4" y="${chave === 'suporte' ? b + 15 : b - 6}" style="fill:${tom}">${nome} ${valor(a.preco)} · ${a.toques} toques</text>`; };
    svg.innerHTML = `${marcas.map((m) => `<line x1="0" x2="${W}" y1="${y(m)}" y2="${y(m)}" stroke="currentColor" opacity=".1"/>${Math.abs(y(m) - h) < 20 ? '' : `<text x="${L}" y="${y(m) + 4}" text-anchor="end">${valor(m)}</text>`}`).join('')}
      ${k === 'hoje' ? `<line x1="0" x2="${W}" y1="${y(s.base)}" y2="${y(s.base)}" stroke="currentColor" opacity=".5" stroke-dasharray="4 4"/>` : ''}
      <path d="${linha}L${x(n - 1)} ${pe}L${x(0)} ${pe}Z" fill="${cor}" opacity=".12"/><path d="${linha}" fill="none" stroke="${cor}" stroke-width="2" stroke-linejoin="round"/>
      ${nivel('suporte', 'Suporte', '#7dd3fc')}${nivel('resistencia', 'Resistência', '#fbbf24')}
      ${datas.map((i, j) => `<text x="${x(i)}" y="${A - 4}" text-anchor="${j === 0 ? 'start' : j === 3 ? 'end' : 'middle'}">${rotulo(s.t[i], k)}</text>`).join('')}
      <circle cx="${x(n - 1)}" cy="${y(agora)}" r="5" fill="${cor}" stroke="#fff" stroke-width="2"/>
      <line x1="0" x2="${W}" y1="${h}" y2="${h}" stroke="#fff" stroke-width="1.5"/>
      <rect x="${W}" y="${h - 13}" width="${direita}" height="26" rx="6" fill="#e6eaf2"/><text class="etiqueta" x="${L - 5}" y="${h + 4}" text-anchor="end">${valor(em)}</text>
      <path d="M${W + 6} ${h - 2.5}l4-4 4 4M${W + 6} ${h + 2.5}l4 4 4-4" fill="none" stroke="#0f1420" stroke-width="2"/>
      ${convite ? `<rect x="${meio - 66}" y="${h - 15}" width="132" height="30" rx="13" fill="#e6eaf2"/><text class="convite" x="${meio}" y="${h + 5}" text-anchor="middle">Arraste a régua</text>` : ''}`;
  };

  let dedo = null, borda = 0, folgaDoDedo = 0;
  const seguir = () => {
    const vao = y1 - y0, perto = 16;
    if (dedo > pe - perto && y0 > 0) y0 = Math.max(0, y0 - vao * 0.012); else if (dedo < topo + perto) y1 += vao * 0.012; else borda = clearInterval(borda) || 0;
    const v = y0 + ((pe - Math.max(topo, Math.min(pe, dedo))) / (pe - topo)) * (y1 - y0);
    regua.preco = regua.em = certo(v);
    pintar(); regua.mudou();
  };
  const mover = (e) => {
    if (e.type === 'pointermove' && !regua.arrastando) return;
    const aqui = e.clientY - caixa.getBoundingClientRect().top;
    if (e.type === 'pointerdown') {
      regua.arrastando = true; caixa.setPointerCapture(e.pointerId); regua.pegou();
      folgaDoDedo = Math.abs(y(regua.em) - aqui) < 26 ? y(regua.em) - aqui : 0;          // pegou na régua: ela não pula; tocou longe: ela vem até o dedo
    }
    dedo = aqui + folgaDoDedo;
    if (!borda && (dedo > pe - 16 || dedo < topo + 16)) borda = setInterval(() => (caixa.isConnected && regua.arrastando ? seguir() : (borda = clearInterval(borda) || 0)), 30);
    seguir();
  };
  const soltar = () => { if (!regua.arrastando) return; regua.arrastando = false; borda = clearInterval(borda) || 0; regua.soltou(); };
  // no quadro, que não é refeito durante o arrasto; o iPhone largava a régua no primeiro toque (29/12/2026)
  caixa.onpointerdown = mover; caixa.onpointermove = mover; caixa.onpointerup = soltar; caixa.onpointercancel = soltar;
  caixa.addEventListener('touchstart', (e) => e.preventDefault(), { passive: false });
  pintar();
}

// "160.000", "5,20" ou "5.20" -> número; fora de um intervalo que caiba no gráfico, não vale
function lido(texto, casas, agora) {
  const limpo = casas && !texto.includes(',') ? texto : texto.replace(/\./g, '').replace(',', '.'), v = parseFloat(limpo.replace(/[^\d.]/g, ''));
  return v >= agora / 20 && v <= agora * 20 ? v : null;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const raiz = parentElement.querySelector('.mercado');
  if (!raiz) return;
  const eu = raiz.__mercado || (raiz.__mercado = { aberto: null, periodo: 'hoje', dados: {}, regua: {}, marcas: {} });
  eu.data = data; eu.avisar = setTriggerValue;
  if (data.series && data.simbolo) eu.dados[data.simbolo] = data.series;

  let faixa = raiz.querySelector('.faixa'), tela = raiz.querySelector('dialog');
  if (!faixa) {
    faixa = novo('div', 'faixa'); tela = novo('dialog', 'tela');
    raiz.append(faixa, tela);
    tela.addEventListener('close', () => { eu.aberto = null; eu.regua.arrastando = false; eu.avisar('tela', ''); });
  }

  const pintar = () => {
    const c = eu.data.celulas.find((a) => a.simbolo === eu.aberto);
    if (!c) { if (tela.open) tela.close(); return; }
    const valor = (v) => `${c.moeda}${num(v, c.casasNaTela)}`, series = eu.dados[c.simbolo], tem = PERIODOS.filter(([k]) => series && series[k]);
    const k = tem.some(([p]) => p === eu.periodo) ? eu.periodo : (tem[0] || [])[0], s = k && series[k];
    const dentro = novo('div', 'dentro'), voltar = novo('button', 'voltar', '‹ Voltar'), preco = novo('div', 'valor', valor(c.preco)), mudou = novo('div', 'mudou'), caixa = novo('div', 'grafico'), marcado = novo('div', 'regua');
    voltar.type = 'button'; voltar.onclick = () => tela.close();
    dentro.append(voltar, novo('div', 'nome', c.titulo || c.nome), preco, mudou);
    if (c.futuro) {
      const f = novo('div', 'futuro', `Futuro do ${c.futuro.nome}: ${num(c.futuro.preco, 0)} `);
      f.append(novo('b', direcao(c.futuro.dia), `${seta(c.futuro.dia)}${num(Math.abs(c.futuro.dia), 2)}%`), novo('small', '', `desde o fechamento · ${c.futuro.hora}`)); dentro.append(f);
    }
    if (s) {
      mudou.classList.add((!c.medo && direcao(s.variacao)) || 'igual'); mudou.textContent = `${seta(s.variacao)}${num(Math.abs(s.variacao), 2)}%`; mudou.append(novo('small', '', s.desde));
      const barra = novo('div', 'periodos');
      tem.forEach(([p, nome]) => { const b = novo('button', '', nome); b.type = 'button'; b.setAttribute('aria-pressed', p === k); b.onclick = () => { eu.periodo = p; pintar(); }; barra.append(b); });
      const pontas = novo('div', 'extremos');
      [['Mínima', Math.min(...s.c)], ['Máxima', Math.max(...s.c)]].forEach(([nome, v]) => { const e = novo('span', '', nome); e.append(novo('b', '', valor(v))); pontas.append(e); });
      dentro.append(barra, marcado, caixa, pontas);
    } else dentro.append(novo('div', 'espera', series ? 'Dados indisponíveis' : 'Carregando…'));
    dentro.append(novo('div', 'fonte', `Fonte: Yahoo Finance${c.hora ? ` · ${c.hora}` : ''} · atualiza a cada minuto`));
    if (c.nota) dentro.append(novo('div', 'fonte', c.nota));
    if (c.medo) dentro.append(novo('div', 'fonte', 'VIX, o "índice do medo": quanto o mercado espera que o S&P 500 balance nos próximos 30 dias. Quanto mais alto, mais medo. Referência comum: abaixo de 20, calma; acima de 30, medo alto.'));
    if (s && s.niveis && Object.keys(s.niveis).length) dentro.append(novo('div', 'fonte', 'Suporte: onde o preço parou de cair e voltou a subir mais vezes no período. Resistência: o contrário. Conta do app, só informa.'));
    tela.replaceChildren(dentro);
    if (!tela.open) tela.showModal();
    if (!s) return;
    const regua = eu.regua, campo = novo('input'), distancia = novo('span'), tirar = novo('button', '', '✕');
    regua.preco = eu.marcas[c.simbolo] || null; regua.em = regua.preco || c.preco; regua.digitou = false; regua.neutro = c.medo; eu.refazer = false;
    campo.inputMode = 'decimal'; campo.setAttribute('aria-label', 'Preço da régua'); tirar.type = 'button'; tirar.setAttribute('aria-label', 'Voltar a régua ao meio');
    regua.mudou = () => {
      eu.marcas[c.simbolo] = regua.preco;
      const longe = (regua.em / c.preco - 1) * 100;
      campo.value = num(regua.em, c.casasNaTela);
      distancia.textContent = `${num(Math.abs(longe), 2)}% ${longe < 0 ? 'abaixo' : 'acima'} de agora`;
      tirar.hidden = !regua.preco;
    };
    campo.onfocus = () => { eu.digitando = true; campo.select(); };
    campo.oninput = () => { regua.digitou = true; };
    campo.onblur = () => { eu.digitando = false; const v = regua.digitou && lido(campo.value, c.casasNaTela, c.preco); if (v) eu.marcas[c.simbolo] = v; if (!regua.arrastando) pintar(); };
    regua.pegou = () => { if (eu.digitando) { campo.blur(); eu.refazer = true; } };          // o mesmo toque fecha o teclado e já leva a régua
    regua.soltou = () => { if (eu.refazer) pintar(); };
    campo.onkeydown = (e) => { if (e.key === 'Enter') campo.blur(); };
    tirar.onclick = () => { eu.marcas[c.simbolo] = null; pintar(); };
    marcado.append(novo('span', '', 'Régua'), campo, distancia, tirar);
    desenhar(caixa, s, k, valor, c.casasNaTela, regua);
    regua.mudou();
  };

  faixa.classList.toggle('cheia', data.celulas.length > 4);
  faixa.replaceChildren(...data.celulas.map((c) => {
    const b = novo('button'); b.type = 'button'; b.setAttribute('aria-label', `Abrir o gráfico: ${c.nome}${c.bolsa ? (c.bolsa === '🟢' ? ', aberto' : ', fechado') : ''}`);
    const nome = novo('span', '', `${c.nome} ›`);
    if (c.bolsa) nome.prepend(novo('u', c.bolsa === '🟢' ? 'aberta' : ''));
    b.append(nome, novo('b', '', `${c.moeda}${num(c.preco, c.casas)}`));
    if (c.dia !== null) b.append(novo('i', c.medo ? '' : direcao(c.dia), `${seta(c.dia)}${num(Math.abs(c.dia), 2)}%`));
    if (c.futuro) { const f = novo('em', '', data.celulas.length > 4 ? 'Fut. ' : 'Futuro '); f.append(novo('i', direcao(c.futuro.dia), `${seta(c.futuro.dia)}${num(Math.abs(c.futuro.dia), 2)}%`)); b.append(f); }
    else if (data.celulas.some((o) => o.futuro)) b.append(novo('em', '', '\u00a0'));          // mesma altura das que têm futuro
    b.onclick = () => { eu.aberto = c.simbolo; eu.periodo = 'hoje'; pintar(); eu.avisar('tela', c.simbolo); };
    return b;
  }));
  if (eu.aberto && !eu.regua.arrastando && !eu.digitando) pintar();          // com a régua na mão, a renovação espera a próxima volta
  const virou = () => { if (eu.regua.arrastando) eu.refazer = true; else if (eu.aberto && !eu.digitando) pintar(); };          // o teclado do celular também muda o tamanho da tela
  window.addEventListener('resize', virou);
  return () => window.removeEventListener('resize', virou);
}
