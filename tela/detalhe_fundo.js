/* Segunda metade da tela de detalhes (Fundamentos, Indicadores) - componente separado do principal
   (tela/detalhe.js), criado em 27/11/2026 pra encaixar o gráfico nativo de LPA
   (components/lpa_chart.py) logo abaixo do card "Lucro por ação", sem ficar só no final da tela
   inteira. Um widget nativo do Streamlit não pode ficar embutido no meio do HTML/JS do componente
   único (tela/detalhe.js) - só dá pra encaixar ENTRE dois componentes. Este arquivo é a 2ª metade
   (Fundamentos/Indicadores); tela/detalhe.js é a 1ª (cabeçalho fixo, Visão geral, Faixa/Tendência/
   Mínimo-máximo/bloco de cada modo) - o corte foi feito exatamente na costura que já existia entre
   `#modo-bloco` e `#fundamentos` (tela/detalhe.html), nunca no meio de um card. O cabeçalho fixo e
   a lógica de scroll (IntersectionObserver, barra sticky) ficam 100% na 1ª metade, intocados - esta
   2ª metade não tem cabeçalho nenhum.
   "Retorno acumulado" (que morava aqui também) saiu de vez pra um 3º bloco, nativo do Streamlit
   (`components/retorno_chart.py` + `app._retorno_bloco`, chamado em `app.py` depois deste
   componente) - mesma regra do gráfico de LPA: nenhum gráfico de barra desenhado na mão.

   Troca de modo (Conservador/Crescimento/Quantitativo) é só client-side em tela/detalhe.js (sem
   round-trip no Streamlit) - esta metade não tem os botões, então não tem como saber sozinha
   quando o modo muda. Por isso: lê o modo salvo (mesma chave de sessionStorage) ao montar, e ouve
   o evento 'fintai-modo-mudou' que tela/detalhe.js dispara a cada clique de aba (CustomEvent no
   `document`, atravessa a fronteira de shadow DOM dos 2 componentes) pra aplicar a MESMA regra de
   visibilidade por modo (SECOES) que esses 3 cards já tinham. */

const INDISP = 'Dados indisponíveis';

const tem = v => v !== null && v !== undefined && Number.isFinite(v);
const f = (v, casas = 2) => tem(v) ? v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas }) : '—';
const sinal = (v, casas = 2) => tem(v) ? `${v > 0 ? '+' : v < 0 ? '-' : ''}${f(Math.abs(v), casas)}%` : '—';
const ret = v => sinal(v, tem(v) && Math.abs(v) >= 100 ? 0 : 1);
function qtd(v) {
  if (!tem(v)) return null;
  for (const [lim, suf] of [[1e12, 'tri'], [1e9, 'bi'], [1e6, 'mi']]) if (Math.abs(v) >= lim) return `${f(v / lim)} ${suf}`;
  return f(v, 0);
}
function passoBonito(x) {
  const p = Math.pow(10, Math.floor(Math.log10(x))), m = x / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}

function montar(root, d) {
  const $ = id => root.querySelector('#' + id);
  const din = (v, casas = 2) => tem(v) ? `${d.moeda} ${f(v, casas)}` : '—';
  const bolaAtualizacao = (A, extra = '') => {
    if (!A || !A.em) return '';
    const h = (Date.now() - Date.parse(A.iso)) / 36e5, bola = h < 2 ? '🟢' : h < 24 ? '🟡' : '🔴';
    const [dia, hora] = A.em.split(' ');
    return `<div class="atualiz" title="Verde: atualizado há menos de 2h. Amarelo: menos de 24h. Vermelho: 24h ou mais sem atualizar.">${bola} Atualizado em ${dia} às ${hora}${A.tri ? `<br><span class="i">Contábil 12m até ${A.tri}${A.triData ? ` (${A.triData})` : ''}</span>` : ''}${extra}</div>`;
  };
  const limpar = [];
  const FOLHAS = {};
  const fonte = `<p><b>Fonte:</b> ${d.fonte} · atualizado em ${d.atualizado}.</p>`;
  const dy = tem(d.dividendo) && d.preco ? d.dividendo / d.preco * 100 : null;
  const naoPagadora = tem(dy) && dy < 0.5;

  function abrirFolha(titulo, html) {
    $('folha-t').textContent = titulo; $('folha-c').innerHTML = html; $('fundo').hidden = false; $('folha-x').focus();
  }
  const fecharFolha = () => { $('fundo').hidden = true; };
  $('folha-x').onclick = fecharFolha;
  $('fundo').onclick = e => { if (e.target === $('fundo')) fecharFolha(); };
  const tecla = e => { if (e.key === 'Escape') fecharFolha(); };
  document.addEventListener('keydown', tecla); limpar.push(() => document.removeEventListener('keydown', tecla));
  root.querySelector('.app').onclick = e => {
    const b = e.target.closest('[data-folha]');
    if (b && FOLHAS[b.dataset.folha]) { const [t, h] = FOLHAS[b.dataset.folha](); abrirFolha(t, h); }
  };

  (function Fundamentals(el) {
    const prejuizo = tem(d.lpa) && d.lpa <= 0;
    const lpaAjustado = d.baseLpa === 'últimos 4 trimestres' && tem(d.lpa) && d.lpa > 0 && tem(d.lpaAgora) && d.lpaAgora > 0
      && Math.abs(d.lpaAgora / d.lpa - 1) > 0.10 ? d.lpaAgora : null;
    const plAjustado = tem(lpaAjustado) ? d.preco / lpaAjustado : null;
    const Fp = d.consensoAno || {}, G0 = d.guidance, GI = d.guidanceInicial || {};
    const anoPrev = (G0 && G0.periodo) || (d.lpaAnos && d.lpaAnos.length ? d.lpaAnos[d.lpaAnos.length - 1].ano + 1 : null);
    const lpaCons = tem(Fp.lpa) && Fp.lpa > 0 ? Fp.lpa : null;
    const lpaGuia = G0 && tem(G0.lpa) && G0.lpa > 0 ? G0.lpa : null;
    const lpaPrev = lpaGuia || lpaCons;
    const plPrev = tem(lpaPrev) ? d.preco / lpaPrev : null;
    const lpaIni = tem(GI.lpa) && GI.lpa > 0 ? GI.lpa : null;
    const plIni = tem(lpaIni) ? d.preco / lpaIni : null;
    const fonteLinha = (() => { const S = d.lpaSec && d.lpaSec.status === 'ok' ? d.lpaSec : null;
      if (S && S.trimestres && S.trimestres.length) return `Fonte: ${d.lpaFonte || 'Yahoo Finance'} · release XTXX · ${d.balanco && d.balanco.data ? d.balanco.data : ''}`;
      return d.lpaFonte ? `Fonte: ${d.lpaFonte}` : ''; })();
    const contexto = [
      lpaIni ? `Início do ano ${din(lpaIni)}${GI.ano ? ` (${GI.ano})` : ''}` : null,
      tem(lpaPrev) ? `Previsão atual${anoPrev ? ` (${anoPrev})` : ''} ${din(lpaPrev)}${lpaGuia ? ' · guidance' : lpaCons ? ' · consenso' : ''}` : null,
    ].filter(Boolean);
    const linhasMedias = [
      tem(d.lpaMedio3a) ? `3 anos ${din(d.lpaMedio3a)}` : null,
      tem(d.lpaMedia5a) ? `5 anos ${din(d.lpaMedia5a)}` : null,
      tem(d.lpaMedia10a) ? `10 anos ${din(d.lpaMedia10a)}` : null,
    ].filter(Boolean);
    const DF = d.dadosFixos, temDF = DF && DF.status === 'ok';
    const cortou = tem(d.dividendo12Atras) && d.dividendo12Atras > 0 && d.dividendo < d.dividendo12Atras * 0.95;
    const linhasDiv = [
      tem(d.dividendo) ? ['Pago (365 dias)', din(d.dividendo)] : null,
      temDF && tem(DF.dividendo12m) ? ['Declarado (CVM)', din(DF.dividendo12m)] : null,
      d.guidance && tem(d.guidance.dividendo) ? [`Projetado${anoPrev ? ` ${anoPrev}` : ''}`, `${din(d.guidance.dividendo)} · DY ${f(d.guidance.dividendo / d.preco * 100, 1)}%`] : null,
      tem(dy) ? ['DY atual (sobre o pago)', `${f(dy)}%`] : null,
      tem(d.dyMedio12) ? ['DY média 12m', `${f(d.dyMedio12)}%`] : null,
    ].filter(Boolean);
    const fraseDiv = !tem(dy) ? ''
      : naoPagadora ? (d.dividendo > 0 ? `A ${d.ticker} quase não paga dividendo; reinveste quase todo o lucro na própria empresa. É o perfil da empresa, para quem busca crescimento, não renda.`
          : `A ${d.ticker} não pagou dividendo nos últimos 12 meses. É o perfil de quem reinveste o lucro, não necessariamente um problema.`)
      : cortou ? `Dividendo reduzido vs 12 meses atrás: de ${din(d.dividendo12Atras)} para ${din(d.dividendo)} por ação.` : '';
    const notaDiv = 'Pago = dinheiro que caiu na sua conta nos últimos 365 dias corridos (Yahoo Finance). '
      + 'Declarado = valor aprovado pela empresa, somado dos últimos 4 trimestres na CVM.'
      + (d.guidance && tem(d.guidance.dividendo) ? ' Projetado = estimativa da empresa pro ano em curso, ainda não paga nem declarada.' : '')
      + ' Pago e declarado quase nunca batem exatamente - são 2 datas diferentes (pagamento x aprovação), não um erro.';
    el.innerHTML = `<h2>Lucro e Preço vs Lucro</h2>
      <div class="pilha">
        <div class="card">
          ${bolaAtualizacao(d.atualizacao)}
          ${prejuizo ? `<div class="destaque" style="color:var(--vermelho)">A empresa teve prejuízo nos últimos 12 meses: a relação preço/lucro não se aplica.</div>` : !tem(d.pl) ? `<div class="nota">${INDISP}</div>` : `
          <div class="duas"><span class="rot">Cotação ÷ LPA contábil TTM = P/L</span></div>
          <div class="nota num" style="margin-top:2px;font-size:15px">${f(d.preco)} ÷ <b style="color:var(--texto);font-size:17px">${f(d.lpa)}</b> = <b style="color:var(--texto);font-size:17px">P/L ${f(d.pl)}</b></div>
          ${contexto.length || tem(lpaAjustado) ? `<div class="nota" style="margin-top:6px;opacity:.85">${[...contexto, tem(lpaAjustado) ? `[Ajustado] ${din(lpaAjustado)}${tem(plAjustado) ? ` · P/L ${f(plAjustado)}` : ''}` : null].filter(Boolean).join(' · ')}</div>` : ''}
          ${linhasMedias.length ? `<div class="nota num" style="margin-top:8px">Média: ${linhasMedias.join(' • ')}</div>` : ''}
          ${tem(d.plMedio12) ? `<div class="nota num" style="margin-top:4px">P/L médio 12m: ${f(d.plMedio12)}${tem(d.pl) ? ` (vs. P/L atual ${f(d.pl)})` : ''}</div>` : ''}
          `}
          ${fonteLinha ? `<div class="nota" style="margin-top:10px">${fonteLinha}</div>` : ''}
        </div>
        <div class="card">
          <strong>Dividendos</strong>
          ${linhasDiv.length ? `<div class="lista-v num" style="margin-top:8px">${linhasDiv.map(([r, v]) => `<div>${r}<b>${v}</b></div>`).join('')}</div>` : `<div class="nota" style="margin-top:8px">${INDISP}</div>`}
          ${linhasDiv.length ? `<div class="nota" style="margin-top:6px">${notaDiv}</div>` : ''}
          ${fraseDiv ? `<p class="nota" style="margin-top:8px">${fraseDiv}</p>` : ''}
        </div>
      </div>`;
  })($('fundamentos'));

  (function Indicators(el) {
    const difPL = tem(d.pl) && tem(d.plMedio12) && d.plMedio12 > 0 ? (d.pl / d.plMedio12 - 1) * 100 : null;
    const q = qtd(d.acoes);
    const medioSub = { trimestral: 'com o LPA de cada trimestre', contabil: 'com o lucro contábil de cada balanço', simplificado: 'preço médio do ano ÷ LPA atual' }[d.plMetodo] || '';
    const DF = d.dadosFixos;
    const temDF = DF && DF.status === 'ok';
    const fonteDF = temDF ? `${DF.fonteOficial || 'CVM'} · balanço de ${DF.dataUltimoBalanco || '—'}.` : '';
    const avisoHtml = (temDF && DF.avisoBalancoNovo) ? `<div class="aviso" style="margin-bottom:10px">${DF.avisoBalancoNovo}</div>` : '';
    const c = (rot, v, sub, dica) => [rot, v, sub, dica];
    const cartoes = [
      c('P/L atual', tem(d.pl) ? f(d.pl) : null, tem(difPL) ? `${sinal(difPL)} vs. média de 12m` : '', `Você paga ${din(d.pl)} para cada ${d.moeda} 1 de lucro. Conta: ${f(d.preco)} / ${f(d.lpa)} = ${f(d.pl)}`),
      c('P/L médio 12 meses', tem(d.plMedio12) ? f(d.plMedio12) : null, medioSub, d.plMetodo === 'simplificado' ? 'Estimativa: preço médio do ano dividido pelo LPA atual, porque o Yahoo não traz o lucro de cada trimestre.' : d.plMetodo === 'contabil' ? `Média do P/L de cada pregão desde ${d.mediaDesde}, com o lucro contábil em vigor em cada data.` : 'Média do P/L de cada pregão do último ano, com o lucro já divulgado em cada data.'),
      c('LPA básico', tem(d.lpa) ? din(d.lpa) : null, 'últimos 12 meses', `Lucro por ação. Cada ação ganhou ${din(d.lpa)} em 12 meses.${q ? ` Conta: Lucro / ${q} de ações` : ''}`),
      c('Dividend yield', tem(dy) ? `${f(dy)}%` : null, tem(dy) ? `${f(d.dividendo)} / ${f(d.preco)}` : '', `Quanto o dividendo representa sobre o preço. ${f(d.dividendo)} / ${f(d.preco)} = ${f(dy)}%.${naoPagadora ? ` É baixo porque a ${d.ticker} reinveste o lucro, não porque está com problema.` : ''}`),
      c('Ações em circulação', q, 'quantos pedaços a empresa foi dividida', `A ${d.ticker} foi fatiada em ${q} de ações.${temDF ? ` Fonte: ${fonteDF}` : ''}`),
      c('Lucro líquido (12 meses)', temDF && tem(DF.lucro12m) ? `${f(DF.lucro12m / 1e9, 2)} bi` : null, 'declarado na CVM', `Lucro líquido total da empresa nos últimos 4 trimestres declarados na CVM. Fonte: ${fonteDF}`),
    ];
    const cartoesExtra = [
      temDF && tem(DF.pvp) ? c('P/VP', f(DF.pvp, 2), 'Preço / Valor Patrimonial por Ação',
        `P/VP = Preço ÷ VPA.${tem(DF.vpa) ? ` Conta: ${f(d.preco)} ÷ ${f(DF.vpa, 2)} = ${f(DF.pvp, 2)}.` : ''} Fonte: ${fonteDF}`) : null,
      temDF && tem(DF.payout) ? c('Payout', `${f(DF.payout * 100, 1)}%`, 'dividendo declarado ÷ LPA',
        `Payout = Dividendo declarado na CVM ÷ LPA.${tem(DF.dividendo12m) && tem(d.lpa) ? ` Conta: ${din(DF.dividendo12m)} ÷ ${din(d.lpa)} = ${f(DF.payout * 100, 1)}%.` : ''} Fonte: ${fonteDF}`) : null,
      temDF && tem(DF.roe) ? c('ROE', `${f(DF.roe * 100, 1)}%`, 'lucro líquido ÷ patrimônio líquido',
        `ROE = Lucro líquido (12 meses) ÷ Patrimônio líquido.${tem(DF.lucro12m) && tem(DF.patrimonioLiquido) ? ` Conta: ${f(DF.lucro12m / 1e9, 2)} bi ÷ ${f(DF.patrimonioLiquido / 1e9, 2)} bi = ${f(DF.roe * 100, 1)}%.` : ''} Fonte: ${fonteDF}`) : null,
    ].filter(Boolean);
    const todosCartoes = [...cartoes, ...cartoesExtra];
    el.innerHTML = `<h2>Indicadores</h2>
      <div class="sub">Dados de ${d.data} · Fonte: ${d.fonte} · <button class="link" data-folha="ind">Ver como calculamos</button></div>
      ${avisoHtml}
      <div class="grade2">${todosCartoes.map(([r, v, s, dica]) => v === null
        ? `<div class="ind"><span class="rot">${r}</span><span class="s" style="margin-top:8px">${INDISP}</span></div>`
        : `<button class="ind" aria-expanded="false"><span class="rot">${r}</span><span class="v num">${v}</span><span class="s num">${s}</span><span class="dica">${dica}</span></button>`).join('')}</div>`;
    el.querySelectorAll('button.ind').forEach(b => { b.onclick = () => {
      const abrir = b.getAttribute('aria-expanded') !== 'true';
      el.querySelectorAll('button.ind').forEach(o => o.setAttribute('aria-expanded', 'false')); b.setAttribute('aria-expanded', abrir);
    }; });
    FOLHAS.ind = () => ['Como calculamos os indicadores', `
      <p><b>P/L atual</b></p>${tem(d.pl) ? `<code>${f(d.preco)} ÷ ${f(d.lpa)} = ${f(d.pl)}</code>` : `<p>${INDISP}.</p>`}
      <p><b>Dividend yield</b></p>${tem(dy) ? `<code>${f(d.dividendo)} ÷ ${f(d.preco)} = ${f(dy)}%</code>` : `<p>${INDISP}.</p>`}
      <p><b>LPA básico:</b> lucro líquido dos últimos 12 meses dividido pelo número de ações.</p>
      <p>Dividendo pago/declarado/projetado: card "Dividendos", no bloco "Lucro e Preço vs Lucro" acima.</p>
      <p>Toque em um cartão para ver a explicação dele.</p>${fonte}`];
  })($('indicadores'));

  /* ---------------- Alerta + Cards (utils/banco_biblioteca.py, Grupo 1) - independente do Selo
     de Fundamentos e do Bloco Banco abaixo; lê só utils/biblioteca.json (decisão do usuário,
     04/12/2026). Sem nenhum critério ruim: d.bancoAlerta é None e a seção não aparece. */
  (function BancoAlerta(el) {
    if (!el) return;
    const A = d.bancoAlerta;
    if (!A || !A.cards || !A.cards.length) { el.hidden = true; el.innerHTML = ''; return; }
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    // Barras (04/12/2026, PR de layout): card com c.pontos (4 trimestres completos na série, ex.
    // Inadimplência do BBDC4/BBAS3) desenha barras - MESMA classe .pf-* de tela/detalhe.js
    // (provaFundamentoHtml), já disponível aqui (os 2 componentes compartilham o mesmo CSS).
    // Card sem pontos (ponto único, ou Lucro/ROE/Dividendo - não mexidos) continua só texto.
    const cardHtml = c => {
      if (!c.pontos) {
        return `<div class="card">
          <strong>${esc(c.titulo)}</strong>
          <p class="nota" style="margin-top:8px">${esc(c.texto)}</p>
          <div class="nota" style="margin-top:8px">${(c.fontes || []).map(ft => `${ft.trimestre ? `${esc(ft.trimestre)}: ` : ''}Fonte: <a href="${esc(ft.link)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">${esc(ft.fonte)}</a>${ft.pagina ? `, ${esc(ft.pagina)}` : ''}`).join('<br>')}</div>
        </div>`;
      }
      const vals = c.pontos.map(p => p.valor);
      const maxAbs = Math.max(...vals.map(Math.abs), 1e-9);
      const cols = c.pontos.map((p, i) => {
        const altura = Math.max(3, Math.round(Math.abs(vals[i]) / maxAbs * 36));
        return `<div class="pf-col"><div class="pf-barra-wrap"><div class="pf-barra" style="height:${altura}px"></div></div>
          <div class="pf-rot">${esc(p.label)}</div><div class="pf-val">${f(p.valor, 2)}%</div></div>`;
      }).join('');
      return `<div class="card">
        <strong>Inadimplência 90 dias</strong>
        <div class="pf-barras" style="margin-top:8px">${cols}</div>
        <div class="pf-soma">${f(c.somaAntes, 2)}% (2 primeiros) → ${f(c.somaDepois, 2)}% (2 últimos)</div>
        <p class="nota" style="margin-top:8px">${esc(c.texto)}</p>
        <div class="nota" style="margin-top:8px">${(c.fontes || []).map(ft => `${ft.trimestre ? `${esc(ft.trimestre)}: ` : ''}Fonte: <a href="${esc(ft.link)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">${esc(ft.fonte)}</a>${ft.pagina ? `, ${esc(ft.pagina)}` : ''}`).join('<br>')}</div>
      </div>`;
    };
    el.innerHTML = `<h2>Alerta - ${esc(A.nomeBanco)}</h2>
      <div class="selo-fund selo-fund-2" style="margin-top:0">
        <b>Atenção aos fundamentos</b>
        ${A.cards.map(c => `<span>${esc(c.linhaAlerta)}</span>`).join('')}
      </div>
      <div class="pilha" style="margin-top:12px">
        ${A.cards.map(cardHtml).join('')}
      </div>`;
    el.hidden = false;
  })($('banco-alerta'));

  /* ---------------- banco (utils/banco.py) - FIX duplicata aqui, na hora de desenhar
     Aba "Banco - Biblioteca" removida do layout (04/12/2026, pedido do usuário) - biblioteca.json
     virou a fonte por trás desta aba "Banco" (utils/banco.json atualizado com valor/fonte/link/
     página detalhados de lá, nos campos onde havia divergência). biblioteca.json não foi apagada. */
  (function Banco(el) {
    if (!el) return;
    const B = d.banco;
    if (!B) { el.hidden = true; el.innerHTML = ''; return; }
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const fmt = (v, u) => u === '%' ? `${f(v, 2)}%` : (u === 'R$' || u === 'US$') ? `${u} ${qtd(v)}` : `${f(v, 2)}${u ? ` ${esc(u)}` : ''}`;
    const linhas = [...new Map((B.linhas || []).map(L => [`${L.rotulo}|${L.fonte}|${L.pagina}|${L.valor}`, L])).values()];
    const corpo = linhas.length ? linhas.map(L => `
      <div class="lista-v" style="margin:10px 0 4px">
        <div><span>${esc(L.rotulo)}${L.periodo ? ` <span class="nota">(${esc(L.periodo)})</span>` : ''}</span><b class="num">${fmt(L.valor, L.unidade)}</b></div>
        ${tem(L.valorAjustado) ? `<div class="nota" style="opacity:.85"><span>[Ajustado]</span><span class="num">${fmt(L.valorAjustado, L.unidade)}</span></div>` : ''}
        ${(L.segmentos || []).map(s => `<div class="nota"><span>· ${esc(s.nome)}</span><span class="num">${fmt(s.valor, L.unidade)}</span></div>`).join('')}
      </div>
      <div class="nota">Fonte: <a href="${esc(L.link)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">${esc(L.fonte)}</a>${L.pagina && L.pagina !== L.fonte && !L.fonte.includes(L.pagina) ? `, ${esc(L.pagina)}` : ''}</div>`).join('')
      : `<div class="nota" style="margin-top:8px">Nenhum indicador de banco com fonte oficial confirmada (RI, SEC, CVM ou B3) para ${esc(d.ticker)} ainda.</div>`;
    el.innerHTML = `<h2>Banco</h2>
      <div class="sub">Indicadores de banco · valores contábeis · só com fonte oficial e página</div>
      ${corpo}`;
    el.hidden = false;
  })($('banco'));

  const estreito = !!(window.matchMedia && window.matchMedia('(max-width: 640px)').matches);
  ['fundamentos', 'indicadores', 'banco-alerta', 'banco'].forEach(id => {
    const el = $(id);
    const h = el && el.querySelector(':scope > h2');
    if (!h) return;
    let aberto = !estreito;
    try { const s = sessionStorage.getItem('fintai-rec-' + id); if (s !== null) aberto = s === '1'; } catch (e) { /* sem armazenamento */ }
    h.classList.add('rec-t'); h.setAttribute('role', 'button'); h.tabIndex = 0;
    const aplicar = () => { el.classList.toggle('recolhida', !aberto); h.setAttribute('aria-expanded', String(aberto)); };
    const alternar = () => {
      aberto = !aberto;
      try { sessionStorage.setItem('fintai-rec-' + id, aberto ? '1' : '0'); } catch (e) { /* sem armazenamento */ }
      aplicar();
    };
    h.onclick = alternar;
    h.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); alternar(); } };
    aplicar();
  });

  const SECOES_FUNDO = { fundamentos: ['graham', 'lynch'], indicadores: ['graham', 'lynch'], 'banco-alerta': ['graham', 'lynch'],
    banco: ['graham', 'lynch'] };
  const DADO_DA_SECAO = { banco: () => d.banco, 'banco-alerta': () => d.bancoAlerta };
  function aplicarModo(modo) {
    Object.entries(SECOES_FUNDO).forEach(([id, modos]) => {
      const el = $(id);
      const dado = DADO_DA_SECAO[id];
      if (el) el.hidden = !modos.includes(modo) || (dado && !dado());
    });
  }
  let modoInicial = 'graham';
  try { modoInicial = sessionStorage.getItem('fintai-modo') || 'graham'; } catch (e) { /* sem armazenamento */ }
  if (!['graham', 'lynch', 'simons'].includes(modoInicial)) modoInicial = 'graham';
  aplicarModo(modoInicial);
  const aoMudarModo = e => aplicarModo(e.detail.modo);
  document.addEventListener('fintai-modo-mudou', aoMudarModo);
  limpar.push(() => document.removeEventListener('fintai-modo-mudou', aoMudarModo));

  return () => limpar.forEach(fn => fn());
}

export default function (component) {
  const { data, parentElement } = component;
  if (!data || !data.dados) return;
  if (parentElement.__fintaiLimparFundo) { try { parentElement.__fintaiLimparFundo(); } catch (e) { /* já desmontado */ } }
  parentElement.__fintaiLimparFundo = montar(parentElement, data.dados);
  return parentElement.__fintaiLimparFundo;
}
