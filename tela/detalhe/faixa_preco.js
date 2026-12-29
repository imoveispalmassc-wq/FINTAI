  /* ---------------- faixa de preço */
  function trocarFaixa(escala) {
    const antes = faixaK;
    aplicarFaixa(escala);
    if (faixaK !== antes) { renderFaixa(); renderDecisao(); }
  }
  function renderFaixa() {
    const COR_MM200 = '#f2994a', COR_ANCORA = '#b9a3ff';
    const el = $('faixa');
    const C = d.conservadorFaixa;
    // Com valuation disponível, os cortes (oportunidade/neutra/cara) vêm do Preço Teto, não do
    // período do gráfico; a barra (mínima/máxima e "você está aqui") continua mostrando só onde
    // o preço está dentro do período escolhido (1A/5A/Máx) — ela não define mais os cortes.
    // Ponto de entrada (zona verde) é FIXO na margem de 30% sobre a âncora de 1 ano; os limites de
    // 3 e 5 anos (40%/50%) são só referências visuais marcadas na própria barra, como a MM200.
    const zO = C ? C.oportunidadeAte : zOport, zC = C ? C.caroAcima : zCara;
    // a escala da barra estica além da faixa natural do período (mínima/máxima) pra caber todos os
    // cortes e referências (oportunidade/cara, limite de 3/5 anos, mm200) - sem isso, um limite bem
    // abaixo da mínima do período (ex. limite de 5 anos) nunca apareceria marcado na régua. A
    // posição de cada um na tela (cor, traço e número) depois passa pelo afastar() (gap mínimo
    // escalado pela largura real do rótulo de cada um - ver abaixo), senão, com vários pontos
    // próximos no preço real (zona de oportunidade estreita), a cor mudaria num lugar e o número
    // escrito em cima diria outro.
    const pontosDisponiveis = C ? [zO, zC, tem(C.limite3a) ? C.limite3a : null, tem(C.limite5a) ? C.limite5a : null,
      tem(C.mm200) ? C.mm200 : null].filter(tem) : [];
    // a mínima/máxima da régua são sempre um dado real (nunca uma margem inventada): a mínima do
    // período, ou o ponto real mais baixo (ex. limite de 5 anos) quando ele é menor que a mínima do
    // período. Se o preço cair abaixo dessa mínima (ou subir acima da máxima), a bolinha fica
    // encostada na borda (posicao() trava em 0%/100%) - não desaparece, só para de se mover.
    const minEfetivo = C ? Math.min(fx.min, ...pontosDisponiveis) : fx.min;
    const maxEfetivo = C ? Math.max(fx.max, ...pontosDisponiveis) : fx.max;
    const larg = maxEfetivo - minEfetivo;
    const posBruta = v => larg > 0 ? Math.max(0, Math.min(100, (v - minEfetivo) / larg * 100)) : 50;
    const pBruta = posicao(d.preco, minEfetivo, maxEfetivo);
    const aBruta = posBruta(zO), bBruta = posBruta(zC);
    const temMM = C && tem(C.mm200), aMMBruta = temMM ? posBruta(C.mm200) : null;
    const tem3a = C && tem(C.limite3a), a3aBruta = tem3a ? posBruta(C.limite3a) : null;
    const tem5a = C && tem(C.limite5a), a5aBruta = tem5a ? posBruta(C.limite5a) : null;
    // âncora (preço médio de 1 ano, 16/12/2026): traço próprio, de onde saem os 2 cortes
    // (0,70 × âncora e 1,30 × âncora) - só referência visual, não muda zona nem decisão. NÃO entra
    // no afastar() dos números de cima (no celular a linha já está cheia: um número a mais empurrava
    // o limite de 5 anos para fora da régua) - o traço usa a MESMA transformação da bolinha
    // (remapear), então a ordem real (cortes, âncora, preço, MM200) é sempre a da tela; o valor vai
    // na legenda logo abaixo da régua.
    const temAnc = C && tem(C.ancora1a), aAncBruta = temAnc ? posBruta(C.ancora1a) : null;
    const pontosAjuste = [
      tem5a ? { k: 'a5a', pos: a5aBruta } : null,
      tem3a ? { k: 'a3a', pos: a3aBruta } : null,
      { k: 'a', pos: aBruta },
      temMM ? { k: 'mm', pos: aMMBruta } : null,
      { k: 'b', pos: bBruta },
    ].filter(Boolean).sort((x, y) => x.pos - y.pos);
    // a mínima/máxima da régua só aparecem na borda quando são um valor DIFERENTE do já marcado por
    // um traço (senão repetiria o mesmo número duas vezes à toa) - nunca escondem o traço/corte em
    // si, só evitam o texto redundante
    const valorReal = { a5a: C && C.limite5a, a3a: C && C.limite3a, a: zO, mm: C && C.mm200, b: zC };
    const repeteEsq = pontosAjuste.length > 0 && Math.abs(valorReal[pontosAjuste[0].k] - minEfetivo) < 1e-6;
    const repeteDir = pontosAjuste.length > 0 && Math.abs(valorReal[pontosAjuste[pontosAjuste.length - 1].k] - maxEfetivo) < 1e-6;
    const textoEsq = repeteEsq ? '' : f(minEfetivo), textoDir = repeteDir ? '' : f(maxEfetivo);
    // ativos com preço na casa dos milhares (ex. US$ 1.999,96) têm rótulos bem mais largos do que
    // ativos de preço baixo (ex. 14,65) - um gap fixo de 17 pontos (bom pra rótulos curtos) não é
    // suficiente pra eles e os números ficam colados/sobrepostos (ex.: zona Cara e a borda direita
    // da régua). O gap mínimo agora escala com a largura real de cada rótulo (estimada pelo nº de
    // caracteres, já que são sempre números formatados no mesmo padrão), convertida em % da largura
    // do card - assim funciona pra qualquer ativo, não só pros de poucos dígitos.
    const largadorPx = txt => txt ? txt.length * 7.3 + 6 : 0;
    // -42 = padding do .card (14px x2) + borda (1px x2) + margem da própria linha (.marca-cima/.regua
    // têm margin: 0/.. 6px nas laterais) - sem contar a borda/margem da linha, a folga calculada ficava
    // ~14px maior do que a largura real disponível, deixando rótulos nas pontas colados/sobrepostos
    // quando a régua estica bastante pra um lado só (ex. NVDA com a régua indo até -50%)
    const largContainer = Math.max(el.clientWidth - 42, 200);
    const pxParaPct = px => px / largContainer * 100;
    const folgas = pontosAjuste.map(x => pxParaPct(largadorPx(f(valorReal[x.k]))) / 2);   // metade: rótulo é centralizado
    const folgaEsq = pxParaPct(largadorPx(textoEsq)), folgaDir = pxParaPct(largadorPx(textoDir));
    const ajustadas = afastar(pontosAjuste.map(x => x.pos), folgas, folgaEsq, folgaDir);
    const mapa = {};
    pontosAjuste.forEach((x, i) => { mapa[x.k] = ajustadas[i]; });
    const a = mapa.a, b = mapa.b;
    const aMM = temMM ? mapa.mm : null;
    const a3a = tem3a ? mapa.a3a : null;
    const a5a = tem5a ? mapa.a5a : null;
    // a bolinha do preço passa pela MESMA transformação dos traços (interpolação entre os pares
    // posição-crua/posição-afastada, com 0%/100% como âncoras quando não coincidem com nenhum
    // ponto já afastado) - senão, com os traços espalhados pra não colar, a bolinha ficaria "presa"
    // perto do traço errado (ex. preço de 14,30 bem perto de 14,65 aparecendo colado no 11,28)
    const pares = pontosAjuste.map((x, i) => [x.pos, ajustadas[i]]);
    if (!pares.length || pares[0][0] > 1e-6) pares.unshift([0, 0]);
    if (pares[pares.length - 1][0] < 100 - 1e-6) pares.push([100, 100]);
    const remapear = v => {
      if (v <= pares[0][0]) return pares[0][1];
      for (let i = 1; i < pares.length; i++) {
        if (v <= pares[i][0]) {
          const [r0, a0] = pares[i - 1], [r1, a1] = pares[i];
          return r1 === r0 ? a0 : a0 + (a1 - a0) * (v - r0) / (r1 - r0);
        }
      }
      return pares[pares.length - 1][1];
    };
    const p = remapear(pBruta);
    const aAnc = temAnc ? remapear(aAncBruta) : null;
    // zona de oportunidade em 3 tons de verde: mais clara perto do ponto de entrada (15,21 no ex.
    // real da BBAS3) e mais forte quanto mais funda (perto do limite de 5 anos) - só visual, não
    // muda a classificação, que continua sempre pela margem de 30% sobre a âncora de 1 ano
    const cortesVerde = [a5a, a3a].filter(v => v !== null && v > 0 && v < a).sort((x, y) => x - y);
    const bordasVerde = [0, ...cortesVerde, a];
    const coresVerde = bordasVerde.length - 1 === 3 ? ['var(--verde-forte)', 'var(--verde)', 'var(--verde-claro)']
      : bordasVerde.length - 1 === 2 ? ['var(--verde)', 'var(--verde-claro)'] : ['var(--verde)'];
    const faixaVerde = bordasVerde.slice(0, -1).map((ini, i) => `${coresVerde[i]} ${ini}% ${bordasVerde[i + 1]}%`).join(',');
    const fundo = `linear-gradient(90deg,${faixaVerde},var(--ardosia) ${a}% ${b}%,var(--ambar) ${b}% 100%)`;
    const titulo = C ? 'Valuation (preço médio de 1 ano)' : fx.rotulo;
    el.innerHTML = `<h2>Faixa de preço <small>${titulo} · valores em ${d.moeda}</small></h2>
      <div class="pilha">
        <div class="zonas-3">
        <div class="zona" style="--c:var(--verde)"><span class="rot">Faixa inferior</span><b class="num">até ${f(zO)}</b></div>
        <div class="zona" style="--c:var(--ardosia)"><span class="rot">Zona neutra</span><b class="num">${f(zO)} a ${f(zC)}</b></div>
        <div class="zona" style="--c:var(--ambar)"><span class="rot">Faixa superior</span><b class="num">acima de ${f(zC)}</b></div>
        </div>
        <div class="card">
          ${(() => {
            // o nome da zona some quando a própria coluna é estreita demais pra caber o texto sem
            // quebrar palavra no meio (ex.: "Oportunidade" virando "Oportunida"/"de" em 2 linhas,
            // num ativo com zona de oportunidade estreita, como CBRS) - um limiar fixo (11%) servia
            // pra "Cara"/"Neutra" (curtos) mas não pra "Oportunidade", bem mais longo: o limiar
            // agora usa a largura real estimada de cada rótulo (mesma técnica de largadorPx/
            // pxParaPct já usada acima pros números da régua), não um número igual pra todos
            const precisaRot = texto => pxParaPct(largadorPx(texto));
            const rot = (col, texto) => col < precisaRot(texto) ? '' : texto;
            return `<div class="zonas-rot" style="grid-template-columns:${a}fr ${b - a}fr ${100 - b}fr">
            <span style="color:var(--verde)"><b>${rot(a, 'Inferior')}</b></span>
            <span style="color:#aab4c6"><b>${rot(b - a, 'Neutra')}</b></span>
            <span style="color:var(--ambar)"><b>${rot(100 - b, 'Superior')}</b></span>
          </div>`;
          })()}
          <div class="marca-cima limites num">
            <span class="esq">${textoEsq}</span>
            ${(() => {
              // mesma posição (já afastada) usada na régua embaixo - número e corte sempre batem
              const html = { a5a: a5a !== null ? f(C.limite5a) : '', a3a: a3a !== null ? f(C.limite3a) : '',
                a: f(zO), mm: aMM !== null ? f(C.mm200) : '', b: f(zC) };
              const cor = { mm: COR_MM200 };
              return pontosAjuste.map(x => `<span style="left:${mapa[x.k]}%${cor[x.k] ? `;color:${cor[x.k]}` : ''}">${html[x.k]}</span>`).join('');
            })()}
            <span class="dir">${textoDir}</span>
          </div>
          <div class="regua" style="background:${fundo};margin-top:4px">
            ${aMM !== null ? `<span class="traco" style="left:${aMM}%;background:${COR_MM200}"></span>` : ''}
            ${aAnc !== null ? `<span class="traco ancora" style="left:${aAnc}%;background:${COR_ANCORA}"></span>` : ''}
            ${a3a !== null ? `<span class="traco" style="left:${a3a}%"></span>` : ''}
            ${a5a !== null ? `<span class="traco" style="left:${a5a}%"></span>` : ''}
            <span class="traco" style="left:${a}%"></span><span class="traco" style="left:${b}%"></span>
            <span class="bola" style="left:${p}%"></span>
          </div>
          <div class="marca-baixo num"><span class="aqui-rot" style="${ancora(p)}"><b>${f(d.preco)}</b>Você está aqui</span></div>
          ${aAnc !== null || aMM !== null ? `<div class="leg">
            ${aAnc !== null ? `<span style="--c:${COR_ANCORA}">Âncora (preço médio de 1 ano) <b class="num">${f(C.ancora1a)}</b></span>` : ''}
            ${aMM !== null ? `<span style="--c:${COR_MM200}">Média de 200 dias <b class="num">${f(C.mm200)}</b></span>` : ''}
          </div>` : ''}
        </div>
      </div>`;
  }
  renderFaixa();
