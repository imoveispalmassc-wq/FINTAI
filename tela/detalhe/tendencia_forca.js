  /* ---------------- tendência e força */
  function renderTendencia() {
    const el = $('tendencia');
    const dist = tem(d.mm200) ? (d.preco / d.mm200 - 1) * 100 : null;
    // Força da tendência: distância do preço até a média de 200 dias. Escala fixa de -30% a +30%
    // (só estica além disso se a distância real passar desses limites): abaixo de -10% perdeu força;
    // de -10% a +10% é equilíbrio (a própria média, 0%, fica no meio dessa faixa); +10% a +20% é leve
    // compra; acima de +20% é compra forte.
    const NEG = -10, EQ = 10, LEVE = 20;
    // Título/badge "Direção da tendência" e evolução abaixo: regra travada, à parte dos limiares de cor da
    // régua (-10/+10/+20) - dist < -5% = Baixa; entre -5% e +5% = Equilíbrio; dist > +5% = Alta. PROIBIDO
    // usar "Perdeu força"/"Alta leve"/"Forte" como Direção (esses nomes são só das zonas da régua abaixo).
    const direcaoDist = v => v < -5 ? 'Baixa' : v > 5 ? 'Alta' : 'Equilíbrio';
    const tituloT = tem(dist) ? direcaoDist(dist) : '—';
    const corT = { Alta: 'var(--verde)', Baixa: 'var(--vermelho)', Equilíbrio: 'var(--suave)' }[tituloT] || 'var(--texto)';
    // texto da Força (IFR) no mesmo padrão "de X para Y" da evolução da Direção da tendência acima, pra
    // mostrar a evolução em vez de só o estado de hoje - zona calculada com as MESMAS 5 faixas/limiares da
    // régua abaixo (Muita venda/Venda/Neutro/Compra/Muita compra, padrão de mercado: <30/30-40/40-60/60-70/
    // >70), nunca com limiares diferentes dos mostrados na própria barra (senão o texto pode contradizer a
    // cor/posição da bolinha). Sem o histórico de 7 dias, mantém uma frase descritiva da zona de hoje (nunca
    // inventa uma comparação)
    const zonaIFR = v => v < 30 ? 'Muita venda' : v < 40 ? 'Venda' : v < 60 ? 'Neutro' : v <= 70 ? 'Compra' : 'Muita compra';
    let leitura = '';
    if (tem(d.forca)) {
      const zonaHoje = zonaIFR(d.forca);
      if (tem(d.forca7d)) {
        const zona7 = zonaIFR(d.forca7d);
        const verbo = d.forca > d.forca7d ? 'subiu' : d.forca < d.forca7d ? 'caiu' : null;
        if (zonaHoje !== zona7) {
          leitura = verbo ? `Virou de ${zona7} para ${zonaHoje}: ${verbo} de ${f(d.forca7d, 0)} para ${f(d.forca, 0)}.`
            : `Virou de ${zona7} para ${zonaHoje}: manteve em ${f(d.forca, 0)}.`;
        } else {
          leitura = verbo ? `${zonaHoje}. ${verbo.charAt(0).toUpperCase() + verbo.slice(1)} de ${f(d.forca7d, 0)} para ${f(d.forca, 0)}.` : `${zonaHoje}. Manteve em ${f(d.forca, 0)}.`;
        }
      } else {
        leitura = zonaHoje === 'Muita compra' ? 'Muita compra. Subiu rápido demais.'
          : zonaHoje === 'Compra' ? 'Compra. Pressão de compra.'
          : zonaHoje === 'Muita venda' ? 'Muita venda. Caiu rápido demais.'
          : zonaHoje === 'Venda' ? 'Venda. Pressão de venda.' : 'Neutro. Sem pressão de compra nem de venda.';
      }
    }
    const fundo = 'linear-gradient(90deg,var(--vermelho) 0 30%,var(--ambar) 30% 40%,var(--ardosia) 40% 60%,var(--verde-claro) 60% 70%,var(--verde-forte) 70% 100%)';
    const RMIN = tem(dist) && dist < -30 ? Math.floor((dist - 5) / 10) * 10 : -30;
    const RMAX = tem(dist) && dist > 30 ? Math.ceil((dist + 5) / 10) * 10 : 30;
    const pt = v => (v - RMIN) / (RMAX - RMIN) * 100;
    const fundoT = `linear-gradient(90deg,var(--vermelho) 0 ${pt(NEG)}%,var(--ardosia) ${pt(NEG)}% ${pt(EQ)}%,var(--verde-claro) ${pt(EQ)}% ${pt(LEVE)}%,var(--verde-forte) ${pt(LEVE)}% 100%)`;
    // evolução da direção nos últimos 7 pregões, com a MESMA direcaoDist() do título acima
    let evolucaoT = '';
    if (tem(dist) && tem(d.dist200d7d)) {
      const dirHoje = direcaoDist(dist), dir7 = direcaoDist(d.dist200d7d);
      const absHoje = Math.abs(dist), abs7 = Math.abs(d.dist200d7d);
      // nunca usa "p.p." (pouca gente conhece a sigla): sempre escreve "de X% para Y%", com a palavra
      // abaixo/acima da média pelo sinal real de hoje (a zona "Equilíbrio" pode ter valor levemente negativo
      // ou positivo, então a palavra não pode depender só do nome da zona)
      const qualif = dist > 0 ? ' acima da média' : dist < 0 ? ' abaixo da média' : '';
      const linha2 = dirHoje !== dir7 ? `Virou de ${dir7.toLowerCase()} para ${dirHoje.toLowerCase()}: de ${sinal(d.dist200d7d)} para ${sinal(dist)}.`
        : absHoje > abs7 ? `Continuou em ${dirHoje.toLowerCase()} e piorou: de ${f(abs7)}% para ${f(absHoje)}%${qualif}.`
        : absHoje < abs7 ? `Continuou em ${dirHoje.toLowerCase()} e melhorou: de ${f(abs7)}% para ${f(absHoje)}%${qualif}.`
        : `Continuou em ${dirHoje.toLowerCase()}, sem variação.`;
      evolucaoT = `<div class="nota" style="margin-top:4px">Em 7 dias: ${linha2.charAt(0).toLowerCase() + linha2.slice(1)}</div>`;      // os dois valores já estão na régua
    }
    let textoT = '', notaSubirCairT = '';
    if (tem(dist)) {
      const cair = (d.preco - d.mm200) / d.preco * 100, subir = (d.mm200 / d.preco - 1) * 100;
      textoT = dist < 0 ? `${f(Math.abs(dist), 1)}% abaixo da média de 200 dias (${din(d.mm200)}).`
        : `${f(dist, 1)}% acima da média de 200 dias (${din(d.mm200)}).`;
      notaSubirCairT = dist < 0 ? `${f(subir, 1)}% para voltar à média.`
        : `${f(cair, 1)}% para perder a tendência.`;
    }
    // mesmo desenho da barra de zonas: nomes em cima de cada cor, limites com traço e valor,
    // distância e média de 200 dias embaixo da barra, cada uma sempre alinhada com o próprio ponto
    // (bolinha/traço do 0%) - em linhas separadas, pra nunca precisar empurrar uma pro lado quando
    // ficam perto uma da outra (ex. preço bem perto da própria média de 200 dias)
    const pDist = Math.max(0, Math.min(100, pt(dist)));
    // marcador (bolinha vazada) de onde a Força da tendência estava há 7 pregões, pra dar pra ver
    // pra que lado ela está indo (sem precisar comparar números) - None quando não tem histórico
    const p7T = tem(d.dist200d7d) ? Math.max(0, Math.min(100, pt(d.dist200d7d))) : null;
    const pct = v => `${v > 0 ? '+' : ''}${f(v, 0)}%`;
    // marcador de hoje (bolinha cheia) em cima da régua, valor em azul; marcador de 7 dias atrás (bolinha
    // vazada) embaixo, cada um na posição do seu próprio ponto (nunca empilhados) - rótulo "7 dias atrás"
    // em cima e valor embaixo, pra não parecer o valor de hoje - os dois marcadores de 7 dias (aqui e na
    // Força) usam o mesmo visual
    const txtHojeT = sinal(dist), txt7ValorT = sinal(d.dist200d7d);
    const largContainerT = Math.max(el.clientWidth - 42, 200);   // -42: ver renderFaixa acima
    const [pDistBola, p7TBola] = afastarBolinhas(largContainerT, pDist, p7T);
    const linhaHojeT = `<div class="marca-cima so-valor num"><span style="${ancora(pDistBola)};color:var(--azul);font-weight:600;font-size:12px">${txtHojeT}</span></div>`;
    const linha7T = p7T === null ? '' : `<div class="marca-baixo num" style="margin-top:10px"><span style="${ancora(p7TBola)};color:var(--suave);font-weight:500;font-size:10.5px">7 dias atrás<b style="color:var(--texto)">${txt7ValorT}</b></span></div>`;
    // quando a distância real passa de -30%/+30%, a régua estica só pro lado que precisa (ex. -50% a
    // +30%) - os rótulos do meio (-10%/0%/+10%/+20%) não ficam mais espaçados igual nos dois lados
    // nesse caso, podendo colar no rótulo da ponta que NÃO esticou (ex. +20% colado no +30%). Mesma
    // técnica de afastar() da Faixa de preço: cada rótulo ganha a folga da sua própria largura (texto
    // real, não um gap fixo) e só se afasta da ponta o mínimo necessário - os TRAÇOS da régua (cores,
    // bolinha) continuam na posição exata, só os NÚMEROS escritos acima se ajustam.
    const largPxT = txt => txt.length * 7.3 + 6 + 6;   // +6 extra: respiro visível, não só sem sobrepor
    const pxParaPctLimT = px => px / largContainerT * 100;
    const textoEsqT = pct(RMIN), textoDirT = pct(RMAX);
    const pontosLimT = [{ k: 'neg', pos: pt(NEG), txt: '-10%' }, { k: 'zero', pos: pt(0), txt: '0%' },
      { k: 'eq', pos: pt(EQ), txt: '+10%' }, { k: 'leve', pos: pt(LEVE), txt: '+20%' }];
    const ajustadasLimT = afastar(pontosLimT.map(x => x.pos), pontosLimT.map(x => pxParaPctLimT(largPxT(x.txt)) / 2),
      pxParaPctLimT(largPxT(textoEsqT)), pxParaPctLimT(largPxT(textoDirT)));
    const mapaLimT = {}; pontosLimT.forEach((x, i) => { mapaLimT[x.k] = ajustadasLimT[i]; });
    const divisor = 'margin-top:14px;padding-top:14px;border-top:1px solid var(--borda)';
    const barraT = !tem(dist) ? '' : `<div style="${divisor}">
          <span class="rot">Força da tendência</span>
          <div style="position:relative;height:16px;margin-top:10px;font-size:11px;font-weight:700;white-space:nowrap">
            <span style="position:absolute;left:0;color:var(--vermelho)">Baixa</span>
            <span style="position:absolute;left:${(pt(NEG) + pt(EQ)) / 2}%;transform:translateX(-50%);color:#aab4c6">Equilíbrio</span>
            <span style="position:absolute;left:${(pt(EQ) + pt(LEVE)) / 2}%;transform:translateX(-50%);color:var(--verde-claro)">Alta leve</span>
            <span style="position:absolute;right:0;color:var(--verde-forte)">Forte</span>
          </div>
          <div class="marca-cima limites num">
            <span class="esq">${textoEsqT}</span><span style="left:${mapaLimT.neg}%">-10%</span><span style="left:${mapaLimT.zero}%">0%</span>
            <span style="left:${mapaLimT.eq}%">+10%</span><span style="left:${mapaLimT.leve}%">+20%</span><span class="dir">${textoDirT}</span>
          </div>
          ${linhaHojeT}
          <div class="regua" style="background:${fundoT};margin-top:4px">
            <span class="traco" style="left:${pt(NEG)}%"></span><span class="traco" style="left:${pt(0)}%"></span>
            <span class="traco" style="left:${pt(EQ)}%"></span><span class="traco" style="left:${pt(LEVE)}%"></span>
            ${p7T !== null ? `<span class="bola-7d" style="left:${p7TBola}%"></span>` : ''}
            <span class="bola" style="left:${pDistBola}%"></span>
          </div>
          ${linha7T}
          <div class="destaque num">${textoT}</div>
          <div class="nota num">${notaSubirCairT}</div>
        </div>`;
    const largContainerF = Math.max(el.clientWidth - 42, 200);   // -42: ver renderFaixa acima
    const [forcaBola, forca7dBola] = tem(d.forca) ? afastarBolinhas(largContainerF, d.forca, tem(d.forca7d) ? d.forca7d : null) : [null, null];
    el.innerHTML = `<h2>Tendência e força</h2>
      <div class="card">
        <div class="duas"><div class="esq"><span class="rot">Direção da tendência</span></div><div class="dir" style="color:${corT}">${tituloT}</div></div>
        ${evolucaoT}
        ${barraT}
        <div style="${divisor}">
          <strong>Força - RSI</strong> <span class="nota">Últimos 14 dias</span>
          ${tem(d.forca) ? `<div style="position:relative;height:16px;margin-top:8px;font-size:11px;font-weight:700;white-space:nowrap">
            <span style="position:absolute;left:0;color:var(--vermelho)">Muita venda</span>
            <span style="position:absolute;left:35%;transform:translateX(-50%);color:var(--ambar)">Venda</span>
            <span style="position:absolute;left:50%;transform:translateX(-50%);color:#aab4c6">Neutro</span>
            <span style="position:absolute;left:65%;transform:translateX(-50%);color:var(--verde-claro)">Compra</span>
            <span style="position:absolute;right:0;color:var(--verde-forte)">Muita compra</span>
          </div>
          <div class="marca-cima limites num">
            <span class="esq">0</span><span style="left:30%">30</span><span style="left:40%">40</span><span style="left:60%">60</span><span style="left:70%">70</span><span class="dir">100</span>
          </div>
          <div class="marca-cima so-valor num"><span style="${ancora(forcaBola)};color:var(--azul);font-weight:600;font-size:12px">${f(d.forca, 0)}</span></div>
          <div class="regua" style="background:${fundo};margin-top:4px">
            <span class="traco" style="left:30%"></span><span class="traco" style="left:40%"></span><span class="traco" style="left:50%"></span><span class="traco" style="left:60%"></span><span class="traco" style="left:70%"></span>
            ${tem(d.forca7d) ? `<span class="bola-7d" style="left:${forca7dBola}%"></span>` : ''}
            <span class="bola" style="left:${forcaBola}%"></span>
          </div>
          ${tem(d.forca7d) ? `<div class="marca-baixo num" style="margin-top:10px"><span style="${ancora(forca7dBola)};color:var(--suave);font-weight:500;font-size:10.5px">7 dias atrás<b style="color:var(--texto)">${f(d.forca7d, 0)}</b></span></div>` : ''}
          <div class="destaque">${leitura}</div>` : `<div class="nota" style="margin-top:8px">${INDISP}</div>`}
        </div>
      </div>`;
  }
  renderTendencia();
  // os rótulos das réguas se afastam pela largura real, mas no 1º desenho ela é 0 (.sec:empty e a aba escondida não ocupam lugar): refaz
  // quando o bloco aparece ou o celular gira (29/12/2026: o limite de 5 anos da BBAS3 ia parar fora da régua)
  let largReguas = 0;
  const roReguas = new ResizeObserver(() => { const l = $('faixa').clientWidth; if (l && l !== largReguas) { largReguas = l; renderFaixa(); renderTendencia(); } });
  roReguas.observe($('faixa')); limpar.push(() => roReguas.disconnect());
