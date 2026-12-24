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
const sinal = (v, casas = 2) => {      // sem sinal quando arredonda para zero: "-0%" não existe
  if (!tem(v)) return '—';
  const t = f(Math.abs(v), casas);
  return `${/[1-9]/.test(t) ? (v > 0 ? '+' : '-') : ''}${t}%`;
};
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
  // moeda (05/12/2026, BDR Nubank/ROXO34 - CLAUDE.md 2.1): `din` usa a moeda da COTAÇÃO (d.moeda)
  // por padrão - certo pra quase todo ticker (resultado e cotação na mesma moeda). Um valor vindo
  // de `dados_fixos_tela`/`utils/dados_usd.json` pode ter sua PRÓPRIA moeda (dadosFixos.
  // moedaResultado) - aí usa essa, nunca mistura "R$ X" onde o valor real da fonte é em US$.
  const din = (v, casas = 2, moeda) => tem(v) ? `${moeda || d.moeda} ${f(v, casas)}` : '—';
  const bolaAtualizacao = (A, extra = '') => {
    if (!A || !A.em) return '';
    const bola = { verde: '🟢 ', amarela: '🟡 ', vermelha: '🔴 ' }[A.bola] || '';
    const aviso = { amarela: 'Um balanço novo pode já ter saído', vermelha: 'Balanço novo ainda não entrou na conta' }[A.bola];
    const [dia, hora] = A.em.split(' ');
    return `<div class="atualiz" title="Verde: o último balanço divulgado já está na conta. Amarelo: um balanço novo pode já ter saído. Vermelho: balanço novo ainda não entrou na conta.">${bola}Atualizado em ${dia} às ${hora}${A.tri ? `<br><span class="i">Contábil 12m até ${A.tri}${A.triData ? ` (${A.triData})` : ''}</span>` : ''}${aviso ? `<br><span class="i">${aviso}</span>` : ''}${extra}</div>`;
  };
  const limpar = [];
  const FOLHAS = {};
  const fonte = `<p><b>Fonte:</b> ${d.fonte} · atualizado em ${d.atualizado}.</p>`;
  // DY/"Dividend yield" tem que usar a MESMA base do Payout (Declarado/CVM, `dadosFixos.dividendo12m`)
  // quando ela existe - senão o card de DY e o de Payout mostram % calculado sobre dividendos
  // diferentes sem avisar (bug achado em produção no BBDC3/BBDC4: DY 11,20%/11,24% sobre o Pago do
  // Yahoo, Payout 48,3%/53,6% sobre o Declarado da CVM - looked like 2 contas diferentes, porque
  // eram). "DY atual (sobre o pago)" continua explicitamente sobre o Pago (dyPago), por definição.
  //
  // 2º bug achado com BPAC11 (05/12/2026): `temFixosOficiais` (ticker com dados_fixos.json
  // calculado, fonte oficial) é diferente de "tem dividendo Declarado". Antes, quando o ticker TEM
  // dados_fixos oficiais mas `dividendo12m` é null porque a fonte oficial não divulga valor por
  // ação/Unit (ex. BTG só divulga JCP agregado em R$, nunca por Unit), o código caía pro Pago do
  // Yahoo mesmo assim - reintroduzindo a MESMA inconsistência de base que o fix do BBDC3/BBDC4 já
  // tinha corrigido (DY de uma fonte, Payout de outra - aqui, Payout sem dado nenhum). Pago só
  // pode ser fallback quando o ticker NÃO tem dados_fixos oficiais calculados (ticker fora desse
  // cadastro) - nunca quando tem, mas a fonte oficial confirmou que não há valor por ação/Unit.
  const temFixosOficiais = !!(d.dadosFixos && d.dadosFixos.status === 'ok');
  const divDeclarado = temFixosOficiais ? d.dadosFixos.dividendo12m : null;
  // órgão do dado oficial: SEC (EUA) ou CVM (B3) - antes o texto dizia "CVM" fixo até para a NVDA
  const orgao = temFixosOficiais && /SEC/.test(d.dadosFixos.fonteOficial || '') ? 'SEC' : 'CVM';
  // exceção (23/12/2026): registro das tabelas ITR/DFP da CVM, que não têm dividendo por ação - lá a fonte não diz nada
  // sobre dividendo (diferente do BPAC11), e o Payout também não existe, então o Pago continua valendo
  const dividendoDy = temFixosOficiais && !d.dadosFixos.dividendoForaDaFonte ? divDeclarado : d.dividendo;
  const dyPago = tem(d.dividendo) && d.preco ? d.dividendo / d.preco * 100 : null;
  const dy = tem(dividendoDy) && d.preco ? dividendoDy / d.preco * 100 : null;
  const naoPagadora = tem(dyPago) && dyPago < 0.5;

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
      if (S && S.trimestres && S.trimestres.length) {
        const ultimo = S.trimestres[S.trimestres.length - 1] || {};
        const release = S.trimestre_ref || ultimo.tri || ultimo.fim || (d.balanco && d.balanco.data) || '';
        return `Fonte: ${d.lpaFonte || 'Yahoo Finance'}${release ? ` · release ${release}` : ''}`;
      }
      return d.lpaFonte ? `Fonte: ${d.lpaFonte}` : ''; })();
    const contexto = [
      lpaIni ? `Início do ano ${din(lpaIni)}${GI.ano ? ` (${GI.ano})` : ''}` : null,
      tem(lpaPrev) ? `Previsão atual${anoPrev ? ` (${anoPrev})` : ''} ${din(lpaPrev)}${lpaGuia ? ' · guidance' : lpaCons ? ` · consenso${tem(Fp.analistas) ? ` de ${Fp.analistas} analista${Fp.analistas === 1 ? '' : 's'}${Fp.analistas < 3 ? ', pouco confiável' : ', costuma ser do lucro ajustado'}` : ''}` : ''}` : null,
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
      temDF && tem(DF.dividendo12m) ? [`Declarado (${orgao})`, din(DF.dividendo12m, 2, DF.moedaResultado === 'USD' ? 'US$' : null)] : null,
      d.guidance && tem(d.guidance.dividendo) ? [`Projetado${anoPrev ? ` ${anoPrev}` : ''}`, `${din(d.guidance.dividendo)} · DY ${f(d.guidance.dividendo / d.preco * 100, 1)}%`] : null,
      tem(dyPago) ? ['DY atual (sobre o pago)', `${f(dyPago)}%`] : null,
      tem(d.dyMedio12) ? ['DY média 12m', `${f(d.dyMedio12)}%`] : null,
    ].filter(Boolean);
    const fraseDiv = !tem(dy) ? ''
      : naoPagadora ? (d.dividendo > 0 ? `A ${d.ticker} quase não paga dividendo; reinveste quase todo o lucro na própria empresa. É o perfil da empresa, para quem busca crescimento, não renda.`
          : `A ${d.ticker} não pagou dividendo nos últimos 12 meses. É o perfil de quem reinveste o lucro, não necessariamente um problema.`)
      : cortou ? `Dividendo reduzido vs 12 meses atrás: de ${din(d.dividendo12Atras)} para ${din(d.dividendo)} por ação.` : '';
    // Nota final do Pago x Declarado (05/12/2026, achado na auditoria do BRSR6): a frase genérica
    // "são 2 datas diferentes" não cobre o caso de um ticker onde a diferença também é de ESCOPO
    // (ex.: BRSR6 - Declarado exclui tranches "Complementar" de exercício por decisão do usuário,
    // enquanto o Pago do Yahoo inclui todo pagamento nos últimos 365 dias). Quando `dados_fixos.json`
    // já tem `dividendo_motivo` pra esse ticker (BPAC11/ITUB4/BRSR6...), usa o motivo real e
    // específico no lugar da frase genérica; sem motivo salvo, mantém a frase genérica de sempre.
    const notaDiv = 'Pago = dinheiro que caiu na sua conta nos últimos 365 dias corridos (Yahoo Finance). '
      + `Declarado = valor aprovado pela empresa, somado dos últimos 4 trimestres na ${orgao}.`
      + (d.guidance && tem(d.guidance.dividendo) ? ' Projetado = estimativa da empresa pro ano em curso, ainda não paga nem declarada.' : '')
      + (temDF && DF.dividendoMotivo ? ` ${DF.dividendoMotivo}`
          : ' Pago e declarado quase nunca batem exatamente - são 2 datas diferentes (pagamento x aprovação), não um erro.');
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
    // ações: o número do LPA contábil (d.acoes) ou, sem ele, o total emitido da fonte oficial (SEC/CVM)
    const q = qtd(tem(d.acoes) ? d.acoes : (d.dadosFixos && d.dadosFixos.status === 'ok' ? d.dadosFixos.acoesTotal : null));
    const medioSub = { trimestral: 'com o LPA de cada trimestre', contabil: 'com o lucro contábil de cada balanço', simplificado: 'preço médio do ano ÷ LPA atual' }[d.plMetodo] || '';
    const DF = d.dadosFixos;
    const temDF = DF && DF.status === 'ok';
    const fonteDF = temDF ? `${DF.fonteOficial || 'CVM'} · balanço de ${DF.dataUltimoBalanco || '—'}.` : '';
    const avisoHtml = (temDF && DF.avisoBalancoNovo) ? `<div class="aviso" style="margin-bottom:10px">${DF.avisoBalancoNovo}</div>` : '';
    // LPA/P/L não confirmados pelo robô contábil (CVM/SEC) caem no Yahoo (tela/dados.py,
    // contabil_12m) - mesmo quando dados_fixos.json trava o TTM e mostra "Dados indisponíveis"
    // no card "Lucro líquido (12 meses)" abaixo. Sem isso, os 2 cartões pareciam vir da mesma
    // base contábil que o resto da tela (achado do usuário com INBR32, 05/12/2026).
    const lpaConfirmadoCvm = d.lpaSec && d.lpaSec.status === 'ok';
    const avisoFonteLpa = !lpaConfirmadoCvm && d.lpaFonte ? `Fonte: ${d.lpaFonte} - não é o TTM contábil` : '';
    // período do lucro à vista; se o LPA já tem um trimestre mais novo que o lucro, diz isso (caso MU, 23/12/2026)
    const lucroAte = temDF ? DF.lucroAte : null;
    const triLpa = lpaConfirmadoCvm && (d.lpaSec.trimestres || []).slice(-1)[0];
    const diaNum = s => (/^\d{2}\/\d{2}\/\d{4}$/.test(s || '') ? +s.split('/').reverse().join('') : null);
    const lpaMaisNovo = triLpa && diaNum(lucroAte) && diaNum(triLpa.fim) > diaNum(lucroAte) ? triLpa.fim : null;
    const subLucro = `declarado na ${orgao}${lucroAte ? ` · até ${lucroAte}` : ''}${lpaMaisNovo ? ` (o LPA já vai até ${lpaMaisNovo})` : ''}`;
    // lucro só do que continua (CLAUDE.md 2.4): o que a empresa vendeu ou pôs à venda fica como nota, com o valor
    const saiu = temDF && DF.descontinuadoOQue && tem(DF.descontinuado12m)
      ? `Fora da conta: ${DF.descontinuadoOQue} (${DF.descontinuado12m < 0 ? 'prejuízo de ' : ''}R$ ${f(Math.abs(DF.descontinuado12m) / 1e6, 0)} mi)` : '';
    const c = (rot, v, sub, dica) => [rot, v, sub, dica];
    const cartoes = [
      c('P/L atual', tem(d.pl) ? f(d.pl) : null, avisoFonteLpa || (tem(difPL) ? `${sinal(difPL)} vs. média de 12m` : ''), `Você paga ${din(d.pl)} para cada ${d.moeda} 1 de lucro. Conta: ${f(d.preco)} / ${f(d.lpa)} = ${f(d.pl)}.${avisoFonteLpa ? ` ${avisoFonteLpa}.` : ''}`),
      c('P/L médio 12 meses', tem(d.plMedio12) ? f(d.plMedio12) : null, medioSub, d.plMetodo === 'simplificado' ? 'Estimativa: preço médio do ano dividido pelo LPA atual, porque o Yahoo não traz o lucro de cada trimestre.' : d.plMetodo === 'contabil' ? `Média do P/L de cada pregão desde ${d.mediaDesde}, com o lucro contábil em vigor em cada data.` : 'Média do P/L de cada pregão do último ano, com o lucro já divulgado em cada data.'),
      c('LPA (12 meses)', tem(d.lpa) ? din(d.lpa) : null, avisoFonteLpa || 'contábil, últimos 12 meses', `Lucro por ação. Cada ${DF && DF.unit ? 'unit' : 'ação'} ganhou ${din(d.lpa)} em 12 meses.${DF && DF.unit ? ` ${DF.unit}.` : q ? ` Conta: Lucro / ${q} de ações` : ''}${avisoFonteLpa ? ` ${avisoFonteLpa}.` : ''}`),
      c('Dividend yield', tem(dy) ? `${f(dy)}%` : null, tem(dy) ? `${f(dividendoDy)} / ${f(d.preco)}${tem(divDeclarado) ? ' (declarado)' : ''}` : '', `Quanto o dividendo representa sobre o preço. ${f(dividendoDy)} / ${f(d.preco)} = ${f(dy)}%.${naoPagadora ? ` É baixo porque a ${d.ticker} reinveste o lucro, não porque está com problema.` : ''}`),
      temDF && DF.unit ? c('Units (total da empresa)', q, `${qtd(DF.acoesEmitidas)} de ações ÷ ${DF.acoesPorUnit}`, `${DF.unit}. A empresa tem ${qtd(DF.acoesEmitidas)} de ações, o equivalente a ${q} de units. Fonte: ${fonteDF}`)
        : c('Ações em circulação', q, 'quantos pedaços a empresa foi dividida', `A ${d.ticker} foi fatiada em ${q} de ações.${temDF ? ` Fonte: ${fonteDF}` : ''}`),
      c('Lucro líquido (12 meses)', temDF && tem(DF.lucro12m) ? `${f(DF.lucro12m / 1e9, 2)} bi` : null, saiu ? `${subLucro}. ${saiu}` : subLucro, `Lucro líquido ${saiu ? 'das operações que continuam' : 'total da empresa'} nos últimos 4 trimestres declarados na ${orgao}. Fonte: ${fonteDF}`),
    ];
    const B12 = d.balanco12m;
    const cartoesExtra = [
      temDF && tem(DF.vpa) && tem(DF.pvp) && DF.fatorAdr === 1 ? c(`Valor patrimonial por ${DF.unit ? 'unit' : 'ação'}`, din(DF.vpa), `patrimônio ÷ ${DF.unit ? 'units' : 'ações'}`,
        `Quanto do patrimônio da empresa cabe a cada ${DF.unit ? 'unit' : 'ação'}.${tem(DF.patrimonioLiquido) && tem(DF.acoesTotal) ? ` Conta: ${f(DF.patrimonioLiquido / 1e9, 2)} bi ÷ ${f(DF.acoesTotal / 1e9, 3)} bi de ${DF.unit ? 'units' : 'ações'} = ${din(DF.vpa)}.` : ''} Fonte: ${fonteDF}`) : null,
      temDF && tem(DF.pvp) ? c('P/VP', f(DF.pvp, 2), 'Preço / Valor Patrimonial por Ação',
        `P/VP = Preço ÷ VPA.${tem(DF.vpa) ? ` Conta: ${f(d.preco)} ÷ ${f(DF.vpa, 2)} = ${f(DF.pvp, 2)}.` : ''} Fonte: ${fonteDF}`) : null,
      temDF && tem(DF.payout) ? c('Payout', `${f(DF.payout * 100, 1)}%`, 'dividendo declarado ÷ LPA',
        `Payout = Dividendo declarado na ${orgao} ÷ LPA.${tem(DF.dividendo12m) && tem(d.lpa) ? ` Conta: ${din(DF.dividendo12m, 2, DF.moedaResultado === 'USD' ? 'US$' : null)} ÷ ${din(d.lpa)} = ${f(DF.payout * 100, 1)}%.` : ''} Fonte: ${fonteDF}`) : null,
      temDF && tem(DF.roe) ? c('ROE', `${f(DF.roe * 100, 1)}%`, 'lucro líquido ÷ patrimônio líquido',
        `ROE = Lucro líquido (12 meses) ÷ Patrimônio líquido.${tem(DF.lucro12m) && tem(DF.patrimonioLiquido) ? ` Conta: ${f(DF.lucro12m / 1e9, 2)} bi ÷ ${f(DF.patrimonioLiquido / 1e9, 2)} bi = ${f(DF.roe * 100, 1)}%.` : ''} Fonte: ${fonteDF}`) : null,
      // (23/12/2026, pedido do usuário) balanço da CVM: só empresas de utils/balanco_cvm.json; sem dado, o cartão some
      B12 && tem(B12.margem) ? c('Margem líquida', `${f(B12.margem, 1)}%`, `lucro ÷ receita · até ${B12.ate}`,
        `De cada ${d.moeda} 100 de receita, ${din(B12.margem)} viraram lucro. Conta: ${f(DF.lucro12m / 1e9, 2)} bi ÷ ${f(B12.receita / 1e9, 2)} bi = ${f(B12.margem, 1)}%. Fonte: CVM, 4 trimestres até ${B12.ate}.`) : null,
      B12 && tem(B12.dividaEbitda) ? c('Dívida líquida ÷ EBITDA', f(B12.dividaEbitda, 2),
        B12.dividaLiquida < 0 ? `caixa maior que a dívida · ${B12.ate}` : `até ${B12.ate}`,
        `Dívida menos caixa, dividida pela geração de resultado de 12 meses. Conta: ${f(B12.dividaLiquida / 1e9, 2)} bi ÷ ${f(B12.ebitda / 1e9, 2)} bi = ${f(B12.dividaEbitda, 2)}. EBITDA aproximado (lucro operacional + depreciação), não é o ajustado da empresa. Desconta só caixa e equivalentes, sem outras aplicações. Fonte: CVM, balanço de ${B12.ate}.`) : null,
    ].filter(Boolean);
    const todosCartoes = [...cartoes, ...cartoesExtra];
    // (19/12/2026, pedido do usuário) "P/L atual" e "LPA (12 meses)" também estão na grade do Crescimento (tela/detalhe/
    // bloco_modo.js, mesmos valores): nessa aba, somem daqui para não repetir (aplicarModo). Só esconde; o valor é o mesmo.
    const dupCrescimento = r => (r === 'P/L atual' || (r === 'LPA (12 meses)' && tem(d.lpa))) ? ' data-dup-crescimento="1"' : '';
    el.innerHTML = `<h2>Indicadores</h2>
      <div class="sub">Dados de ${d.data} · Cotação: ${d.fonte} · <button class="link" data-folha="ind">Ver como calculamos</button></div>
      ${avisoHtml}
      <div class="grade2">${todosCartoes.map(([r, v, s, dica]) => v === null
        ? `<div class="ind"${dupCrescimento(r)}><span class="rot">${r}</span><span class="s" style="margin-top:8px">${INDISP}</span></div>`
        : `<button class="ind"${dupCrescimento(r)} aria-expanded="false"><span class="rot">${r}</span><span class="v num">${v}</span><span class="s num">${s}</span><span class="dica">${dica}</span></button>`).join('')}</div>`;
    el.querySelectorAll('button.ind').forEach(b => { b.onclick = () => {
      const abrir = b.getAttribute('aria-expanded') !== 'true';
      el.querySelectorAll('button.ind').forEach(o => o.setAttribute('aria-expanded', 'false')); b.setAttribute('aria-expanded', abrir);
    }; });
    FOLHAS.ind = () => ['Como calculamos os indicadores', `
      <p><b>P/L atual</b></p>${tem(d.pl) ? `<code>${f(d.preco)} ÷ ${f(d.lpa)} = ${f(d.pl)}</code>` : `<p>${INDISP}.</p>`}
      <p><b>Dividend yield</b></p>${tem(dy) ? `<code>${f(dividendoDy)} ÷ ${f(d.preco)} = ${f(dy)}%</code>` : `<p>${INDISP}.</p>`}
      <p><b>LPA (12 meses):</b> lucro por ação contábil dos últimos 12 meses (soma dos 4 últimos trimestres; nos EUA, o diluído da SEC).</p>
      <p>Dividendo pago/declarado/projetado: card "Dividendos", no bloco "Lucro e Preço vs Lucro" acima.</p>
      <p>Toque em um cartão para ver a explicação dele.</p>${fonte}`];
  })($('indicadores'));

  /* ---------------- Alerta + Cards - PADRÃO ÚNICO (04/12/2026, pedido do usuário: padronizar o
     alerta entre bancos). Lê SÓ d.alertaBancario (tela.dados._alerta_bancario, já funde
     seloFundamentos + bancoAlerta numa fonte única - nenhuma lógica de qual sistema usar aqui).
     Só os cards com título/texto/fonte detalhada - nunca um motivo só do Selo sem fonte própria
     por trimestre (card genérico à parte, `_card_generico_selo`, fonte "CVM"/"SEC EDGAR" sem
     link). SEM selo/barra aqui (removidos de propósito, 04/12/2026): o card RESUMIDO já aparece
     1x no topo (tela/detalhe.js, #selo-fund-topo) e as barras em "Por que está em alerta?" logo
     abaixo dele - mostrar de novo aqui seria duplicar o mesmo selo/gráfico 2x na mesma tela. Sem
     nenhum card: d.alertaBancario é None ou sem `cards`, e a seção não aparece. Cor ÚNICA por
     card (05/12/2026, 3ª revisão - correção pedida pelo usuário com BRSR6: Inadimplência e
     fundamentos usavam 2 níveis diferentes): todos os cards usam a MESMA cor, a da escada de
     `afetados` (`cards[*].cor`, ver tela.dados._alerta_bancario) - nunca o nível do Selo. */
  (function BancoAlerta(el) {
    if (!el) return;
    const A = d.alertaBancario;
    if (!A || !A.cards || !A.cards.length) { el.hidden = true; el.innerHTML = ''; return; }
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const CLASSE_COR = { amarelo: 'alerta-amarelo', laranja: 'alerta-laranja', vermelho: 'alerta-vermelho' };
    const cardHtml = c => `<div class="card${c.cor && CLASSE_COR[c.cor] ? ` ${CLASSE_COR[c.cor]}` : ''}">
        <strong>${esc(c.titulo)}</strong>
        <p class="nota" style="margin-top:8px">${esc(c.texto)}</p>
        ${(c.fontes || []).length ? `<div class="nota" style="margin-top:8px">${c.fontes.map(ft => `${ft.trimestre ? `${esc(ft.trimestre)}: ` : ''}Fonte: ${ft.link ? `<a href="${esc(ft.link)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">${esc(ft.fonte)}</a>` : esc(ft.fonte)}${ft.pagina ? `, ${esc(ft.pagina)}` : ''}`).join('<br>')}</div>` : ''}
      </div>`;
    el.innerHTML = `<h2>Alerta - ${esc(A.nomeBanco)}</h2>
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
  // 'banco-alerta': d.alertaBancario pode existir com motivos mas SEM cards (ex. Selo de uma
  // empresa que não é banco - sem bancoAlerta, nunca tem card detalhado) - a seção só conta como
  // "tem dado" quando há card de verdade pra mostrar (mesma condição de BancoAlerta() acima).
  const DADO_DA_SECAO = { banco: () => d.banco, 'banco-alerta': () => d.alertaBancario && d.alertaBancario.cards && d.alertaBancario.cards.length ? d.alertaBancario : null };
  function aplicarModo(modo) {
    // os gráficos nativos (LPA e Retorno) ficam fora daqui: o CSS do app.py os esconde no Quantitativo por este atributo
    document.documentElement.setAttribute('data-fintai-modo', modo);
    root.querySelector('.app').style.paddingBottom = modo === 'simons' ? '0' : '';      // sem card nenhum aqui, seria só um vazio
    Object.entries(SECOES_FUNDO).forEach(([id, modos]) => {
      const el = $(id);
      const dado = DADO_DA_SECAO[id];
      if (el) el.hidden = !modos.includes(modo) || (dado && !dado());
    });
    // Indicadores: sem os cards que a grade do Crescimento já mostra (P/L atual e LPA 12 meses)
    root.querySelectorAll('[data-dup-crescimento]').forEach(c => { c.style.display = modo === 'lynch' ? 'none' : ''; });
  }
  let modoInicial = 'lynch';
  try { modoInicial = sessionStorage.getItem('fintai-modo') || 'lynch'; } catch (e) { /* sem armazenamento */ }
  if (!['graham', 'lynch', 'simons'].includes(modoInicial)) modoInicial = 'lynch';
  // mesma regra da 1ª metade (tela/detalhe.js): a aba Crescimento só fecha sem P/L e sem LPA
  const temNum = x => x !== null && x !== undefined;
  if (modoInicial === 'lynch' && !temNum(d.pl) && !temNum(d.lpa)) modoInicial = 'graham';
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

