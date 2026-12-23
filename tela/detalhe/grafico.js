  /* ---------------- gráfico */
  (function StockChart(el) {
    const ESCALAS = [['10d', '10D'], ['hoje', 'Hoje'], ['1s', '1S'], ['1m', '1M'], ['1a', '1A'], ['5a', '5A'], ['max', 'Máx.']];
    const series = d.series;
    let escala = series['1a'] ? '1a' : (ESCALAS.find(([k]) => k !== '10d' && series[k]) || [null])[0];
    if (!escala) { el.innerHTML = `<div class="aviso">${INDISP}</div>`; return; }
    let velas = false, prog = 1, toque = null, toqueY = 0, raf = 0;

    el.innerHTML = `<div class="grafico" id="gbox">
        <canvas id="gcanvas" role="img" aria-label="Gráfico de preço de ${d.ticker}"></canvas>
        <button class="expandir" id="gexp" aria-label="Expandir gráfico"><svg class="i" viewBox="0 0 24 24" style="width:17px;height:17px"><path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/></svg></button>
      </div>
      <div class="escalas" role="group" aria-label="Período do gráfico">
        ${ESCALAS.map(([k, r]) => `<button class="e" data-e="${k}" aria-pressed="${k === escala}" ${series[k] ? '' : 'disabled'}>${r}</button>`).join('')}
        <button class="vela" id="gvela" aria-pressed="false" aria-label="Alternar entre linha e candles"><svg class="i" viewBox="0 0 24 24" style="width:18px;height:18px"><path d="M8 3v4M8 15v6M16 3v6M16 17v4"/><rect x="5.5" y="7" width="5" height="8" rx="1"/><rect x="13.5" y="9" width="5" height="8" rx="1"/></svg></button>
      </div>
      <div class="legenda-var num"><span id="gvar"></span></div>
      <div class="legenda-zonas" id="glegenda"></div>`;

    const cv = $('gcanvas'), ctx = cv.getContext('2d');
    const css = n => getComputedStyle(app).getPropertyValue(n).trim();
    const base = s => (tem(s.base) ? s.base : s.c[0]);
    // índice da bolsa do ticker (só no Quantitativo): variação % desde o mesmo começo do preço, na escala do preço
    const COR_INDICE = '#c084fc';
    const indiceDe = s => (modo === 'simons' && s.indice ? s.indice.map(p => (tem(p) ? base(s) * (1 + p / 100) : null)) : null);

    function desenhar() {
      const s = series[escala], n = s.c.length, dpr = window.devicePixelRatio || 1;
      const W = cv.clientWidth, H = cv.clientHeight;
      if (!W || !H) return;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
      const zOportF = zOport, zCaraF = zCara;
      const dias10 = modo === 'simons' && escala === '10d';   // barras dia a dia: ação e índice lado a lado
      const eixoW = 58, x0 = 4, x1 = W - eixoW, yTop = 44, yBase = H - 22, volH = dias10 ? 62 : 30, yPlot = yBase - volH - 8;
      const hi = velas ? s.h.map((v, i) => (tem(v) ? v : s.c[i])) : s.c, lo = velas ? s.l.map((v, i) => (tem(v) ? v : s.c[i])) : s.c;
      // SIMONS: a escala inclui a MM200 e os limites da faixa, como no painel (preço aparece na zona em que está)
      // Crescimento usa a MESMA faixa do Conservador (pedido do usuário, 16/12/2026): mesmas linhas,
      // zonas e escala - as zonas pela MM200 do Lynch não aparecem mais no gráfico
      const CgR = (modo === 'graham' || modo === 'lynch') && d.conservadorFaixa;
      const refsS = modo === 'simons' ? [d.simons.mm200, d.simons.oportunidadeAte, d.simons.caraAcima, d.simons.bemAbaixoAte].filter(tem)
        : CgR && escala !== '5a' && escala !== 'max' ? [CgR.mm200, CgR.oportunidadeAte, CgR.caroAcima, CgR.limite3a, CgR.limite5a].filter(tem) : [];
      const ind = indiceDe(s), indV = (ind || []).filter(tem);
      const vmin = Math.min(...lo, ...refsS, ...indV), vmax0 = Math.max(...hi, ...refsS, ...indV);
      // SIMONS 10D: espaço livre em cima para o % de cada dia de queda
      const vmax = modo === 'simons' && escala === '10d' ? vmax0 + (vmax0 - vmin) * 0.16 : vmax0, folga = (vmax - vmin) * 0.05 || 1;
      const Y = v => yPlot - (v - (vmin - folga)) / (vmax - vmin + 2 * folga) * (yPlot - yTop);
      const margem = dias10 ? 13 : 0;   // no 10D sobra meia coluna de cada lado para o fechamento caber embaixo
      const X = i => x0 + margem + (x1 - x0 - 2 * margem) * (n === 1 ? 0 : i / (n - 1));
      ctx.font = '11px Inter, system-ui, sans-serif'; ctx.textBaseline = 'middle';

      // eixo Y
      const yPreco = Y(d.preco);
      ctx.textAlign = 'left';
      for (let k = 0; k < 6; k++) {
        const v = vmin + (vmax - vmin) * k / 5, y = Y(v);
        ctx.strokeStyle = '#26314766'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
        if (modo !== 'simons' && Math.abs(y - yPreco) > 13) { ctx.fillStyle = css('--suave'); ctx.fillText(f(v), x1 + 7, y); }
      }

      // 10D do Quantitativo: variação de cada dia, ação e índice na mesma escala, e o fechamento escrito embaixo
      if (dias10) {
        const varDe = (a, i) => (a && i && tem(a[i]) && tem(a[i - 1]) ? (a[i] / a[i - 1] - 1) * 100 : null);
        const col = X(1) - X(0), larg = Math.max(3, Math.min(14, col * 0.36)), yPreco10 = yBase - 5, area = volH - 16;
        const pares = s.c.map((_, i) => [varDe(s.c, i), varDe(ind, i)]), vs = pares.flat().filter(tem);
        const topo = Math.max(0, ...vs), fundo = Math.min(0, ...vs), px = area / ((topo - fundo) || 1), yZero = yBase - volH + topo * px;
        ctx.strokeStyle = '#8c99b066'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x0, yZero); ctx.lineTo(x1, yZero); ctx.stroke();
        pares.forEach(([a, b], i) => {
          const barra = (v, x, c) => { if (!tem(v)) return; const h = Math.max(1, Math.abs(v) * px); ctx.fillStyle = c; ctx.fillRect(x, v >= 0 ? yZero - h : yZero, larg, h); };
          barra(a, tem(b) ? X(i) - larg - 0.5 : X(i) - larg / 2, css('--azul')); barra(b, X(i) + 0.5, COR_INDICE);
        });
        ctx.font = '8.5px Inter, system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.fillStyle = css('--texto');
        const casas = s.c.some(v => ctx.measureText(f(v)).width > col - 1) ? 0 : 2;   // preço longo: sem centavos, para não encostar
        s.c.forEach((v, i) => ctx.fillText(f(v, casas), X(i), yPreco10));
        ctx.font = '11px Inter, system-ui, sans-serif';
      }

      // volume
      const vm = Math.max(...s.v, 1), bw = Math.max(1, (x1 - x0) / n * 0.6);
      ctx.fillStyle = '#8c99b040';
      if (!dias10) for (let i = 0; i < n; i++) { if (i / (n - 1) > prog) break; const h = s.v[i] / vm * volH; ctx.fillRect(X(i) - bw / 2, yBase - h, bw, h); }

      // preço
      ctx.save(); ctx.beginPath(); ctx.rect(x0 - 2, 0, (x1 - x0) * prog + 4, H); ctx.clip();
      if (velas) {
        const cw = Math.max(1.5, (x1 - x0) / n * 0.62);
        for (let i = 0; i < n; i++) {
          const a = tem(s.o[i]) ? s.o[i] : s.c[i], c = s.c[i];
          ctx.strokeStyle = ctx.fillStyle = c >= a ? css('--verde') : css('--vermelho'); ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(X(i), Y(hi[i])); ctx.lineTo(X(i), Y(lo[i])); ctx.stroke();
          ctx.fillRect(X(i) - cw / 2, Math.min(Y(a), Y(c)), cw, Math.max(1, Math.abs(Y(a) - Y(c))));
        }
      } else {
        ctx.beginPath(); s.c.forEach((c, i) => (i ? ctx.lineTo(X(i), Y(c)) : ctx.moveTo(X(i), Y(c))));
        ctx.strokeStyle = css('--azul'); ctx.lineWidth = 1.6; ctx.lineJoin = 'round'; ctx.stroke();
        ctx.lineTo(X(n - 1), yPlot); ctx.lineTo(X(0), yPlot); ctx.closePath();
        const g = ctx.createLinearGradient(0, yTop, 0, yPlot); g.addColorStop(0, '#5b8def55'); g.addColorStop(1, '#5b8def00');
        ctx.fillStyle = g; ctx.fill();
      }
      if (ind) {
        ctx.beginPath(); let solto = true;    // ponto sem dado do índice: a linha para e recomeça, nunca inventa o trecho
        ind.forEach((v, i) => { if (!tem(v)) { solto = true; return; } if (solto) ctx.moveTo(X(i), Y(v)); else ctx.lineTo(X(i), Y(v)); solto = false; });
        ctx.strokeStyle = COR_INDICE; ctx.lineWidth = 1.6; ctx.lineJoin = 'round'; ctx.stroke();
      }
      ctx.restore();

      // linha e etiqueta do preço atual - azul sólida (28/11/2026: antes era tracejada branca,
      // ficava confundindo com a linha cinza tracejada "Neutra" quando os dois valores ficam perto)
      if (yPreco > yTop - 6 && yPreco < yPlot) {
        ctx.strokeStyle = '#3b82f6'; ctx.lineWidth = 1.6;
        ctx.beginPath(); ctx.moveTo(x0, yPreco); ctx.lineTo(x1, yPreco); ctx.stroke();
        const etq = f(d.preco); ctx.font = '600 11px Inter, system-ui, sans-serif';
        const ew = ctx.measureText(etq).width + 12;
        ctx.fillStyle = '#3b82f6'; ctx.beginPath(); ctx.roundRect(x1 + 2, yPreco - 10, ew, 20, 7); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.textAlign = 'left'; ctx.fillText(etq, x1 + 8, yPreco + 0.5);
      }

      // zonas, linhas e rótulos: nos modos Graham e Lynch - desenhado DEPOIS do preço (área e linha
      // acima), nunca antes. Bug relatado pelo usuário com print, 06/12/2026 (ABCB4): "Neutra 25,01"
      // aparecia cortada/ilegível em cima da linha e da área preenchida do preço - antes essas
      // zonas/linhas/rótulos eram desenhadas ANTES do preço, então a área semi-transparente e a
      // própria linha do preço (desenhadas depois, por cima) lavavam o texto. Correção: inverte a
      // ordem (preço primeiro, zonas/rótulos por cima, igual o modo Simons já fazia) e cada rótulo
      // ganha uma "pílula" de fundo opaco atrás do texto (mesma técnica do modo Simons, abaixo) -
      // garante legibilidade mesmo cruzando a área do preço, sem precisar mover o traço real (regra
      // 2.5 do CLAUDE.md: só o texto pode se afastar, nunca o traço que representa o valor).
      if (modo !== 'simons') {
      const Cg = (modo === 'graham' || modo === 'lynch') && d.conservadorFaixa;
      const zOport = Cg ? Cg.oportunidadeAte : zOportF;
      const zCara = Cg ? Cg.caroAcima : zCaraF;
      // MM200: mesma régua da barra, repetida aqui como linha pontilhada - já existia no Lynch,
      // agora também no Conservador (Graham), só que esse é novo (antes só aparecia na barra)
      const mm200Ref = Cg ? Cg.mm200 : null;
      // limites de 3/5 anos (só no Conservador): mesmas 3 faixas de verde da barra, repetidas aqui
      const lim3aRef = Cg && tem(Cg.limite3a) ? Cg.limite3a : null;
      const lim5aRef = Cg && tem(Cg.limite5a) ? Cg.limite5a : null;
      ctx.save(); ctx.beginPath(); ctx.rect(x0, yTop - 6, x1 - x0, yPlot - yTop + 6); ctx.clip();
      if (Cg) {
        // 3 tons de verde dentro da zona de oportunidade, mais forte quanto mais fundo o preço -
        // mesma lógica e cores da barra (Faixa de preço)
        const fimClaro = lim3aRef ?? lim5aRef; // onde o tom mais claro termina (próximo limite existente)
        ctx.fillStyle = '#8fe3c41c'; ctx.fillRect(x0, Y(zOport), x1 - x0, fimClaro ? Y(fimClaro) - Y(zOport) : 4000);
        if (lim3aRef) { ctx.fillStyle = '#2fbf8a1c'; ctx.fillRect(x0, Y(lim3aRef), x1 - x0, lim5aRef ? Y(lim5aRef) - Y(lim3aRef) : 4000); }
        if (lim5aRef) { ctx.fillStyle = '#16805c1c'; ctx.fillRect(x0, Y(lim5aRef), x1 - x0, 4000); }
      } else {
        ctx.fillStyle = '#2fbf8a1c'; ctx.fillRect(x0, Y(zOport), x1 - x0, 4000);
      }
      ctx.fillStyle = '#f06a6a1a'; ctx.fillRect(x0, Y(zCara) - 4000, x1 - x0, 4000);
      // tracejados das zonas: título e valor com espaço maior entre si, e a linha só começa depois
      // do próprio texto (nunca passa atrás dele). Todas numa única lista, cada uma com folga
      // mínima de 12px das outras (de baixo pra cima), pra nunca uma cair bem em cima da outra
      // quando os valores são próximos (ex. Oportunidade 1 e 2) ou iguais (Neutro e Caro, que
      // descrevem o mesmo valor de dois lados)
      // Bug original (auditoria 26/11/2026): "Faixa neutra até X" e "Faixa superior acima de X" eram
      // 2 linhas DIFERENTES desenhadas na MESMA altura (y = Y(zCara), o mesmo valor) - a regra de
      // afastar linhas próximas (abaixo) empurrava a segunda 12px pra baixo, fazendo "Faixa superior"
      // parecer visualmente ABAIXO de "Faixa neutra", o contrário do que elas significam.
      // Correção de verdade (não é só juntar o texto numa linha só): são 2 CONCEITOS diferentes,
      // cada um na SUA PRÓPRIA linha, mas em ALTURAS diferentes - nunca na mesma posição:
      // - "Faixa superior acima de X" fica na linha de zCara (é literalmente onde a zona superior
      //   começa - um valor único, igual a qualquer outra linha do gráfico).
      // - "Neutra X" (28/11/2026, pedido do usuário: 1 linha própria, não mais o intervalo inteiro)
      //   fica no PONTO MÉDIO da zona neutra, (zOport + zCara) / 2 - ela não tem uma única "linha"
      //   de fronteira própria (é delimitada por duas linhas que já existem: "Faixa inferior 1"
      //   embaixo e "Faixa superior" em cima), então fica solto no meio da faixa, não grudado numa
      //   fronteira - evita a confusão de antes (Faixa neutra aparecendo colada, ou implicando estar
      //   só "acima" da Média 200d quando a MM200 está dentro da própria faixa neutra).
      const linhas = [
        { y: Y(zCara), t: 'Faixa superior acima de', v: f(zCara), c: '#f06a6a' },
        { y: Y((zOport + zCara) / 2), t: 'Neutra', v: f((zOport + zCara) / 2), c: '#aab4c6' },
        ...(tem(mm200Ref) ? [{ y: Y(mm200Ref), t: 'Média 200d', v: f(mm200Ref), c: '#f2994a' }] : []),
        { y: Y(zOport), t: 'Faixa inferior 1', v: f(zOport), c: '#2fbf8a' },
        ...(lim3aRef ? [{ y: Y(lim3aRef), t: 'Faixa inferior 2', v: f(lim3aRef), c: '#8fe3c4' }] : []),
        ...(lim5aRef ? [{ y: Y(lim5aRef), t: 'Faixa inferior 3', v: f(lim5aRef), c: '#1f9d72' }] : []),
      ];
      // Folga mínima entre linhas (bug corrigido, 27/11/2026): 12px dava certo na conta mas não no
      // texto de verdade - a fonte de 10.5px com textBaseline 'middle' ocupa ~13-14px de altura
      // (ascendente a descendente), e em telas de celular (área do gráfico mais compacta, 280px de
      // altura) 2 linhas próximas em valor (ex. Faixa inferior 2/3 da MU, 181,29 e 103,89) ficavam
      // com só ~11px de distância real - a regra "passou" (>= 12px não disparava) mas o texto já
      // sobrepunha visualmente. Testado com dados reais da MU (Playwright, viewport de celular):
      // 16px e 20px ainda deixavam o texto colado; 24px foi o primeiro valor que separou de verdade.
      const FOLGA_MIN_LINHA = 24;
      // Bug real (relatado pelo usuário com print, 06/12/2026, ex. ABCB4: preço 23,87 aparecendo
      // ACIMA da linha "Média 200d 24,92", quando 23,87 < 24,92 deveria ficar abaixo): a cascata
      // de afastar linhas abaixo empurrava o PRÓPRIO TRAÇO (`r.y`, usado tanto pro texto quanto pro
      // desenho da linha tracejada) pra baixo pra não sobrepor o rótulo vizinho - então o traço
      // parava de representar o valor real (ex. Média 200d desenhada mais abaixo do que o 24,92
      // de verdade), enquanto a linha do preço atual (yPreco, mais abaixo no código) continua na
      // posição VERDADEIRA. Resultado: a ordem visual entre o preço e as linhas de referência podia
      // inverter mesmo sem a ordem real ter invertido. `afastar()` (topo do arquivo) já documenta a
      // regra certa pra isso - "só move o texto, não o traço" - e o modo Simons (abaixo) já segue
      // essa regra; aqui não seguia. Correção: `r.y` continua a posição REAL (nunca se move - é o
      // que o traço desenha); `r.yTxt` é a posição só do texto, essa sim pode ser afastada pra não
      // sobrepor o rótulo vizinho. Quando o texto precisa sair da altura do traço, um conector
      // vertical curto liga os dois (senão ficaria ambíguo de qual traço é aquele rótulo).
      linhas.forEach(r => { r.yTxt = r.y; });
      // 2º bug, mesma família (relatado pelo usuário com print, 07/12/2026, ABCB4): mesmo com o
      // traço certo, uma cascata ÚNICA (de cima pra baixo, ignorando onde está o preço) podia
      // empurrar o RÓTULO de "Média 200d" (24,92, valor ACIMA do preço 23,87) pra tão baixo que ele
      // passava por baixo da própria linha do preço atual - dava a impressão de "Média 200d abaixo
      // do preço", o contrário do real, mesmo o traço tracejado continuando no lugar certo (em cima
      // do preço). O preço é a referência mais importante da tela - nenhum rótulo pode cruzar pro
      // lado errado dele. Correção: separa os rótulos em 2 grupos pela posição REAL (`r.y`) relativa
      // a `yPreco`, e empilha cada grupo se afastando do preço (nunca em direção a ele): o grupo
      // ACIMA do preço se afasta pra CIMA a partir de uma folga mínima do preço; o grupo ABAIXO se
      // afasta pra BAIXO. Nenhum rótulo dos 2 grupos pode ficar mais perto do preço que FOLGA_PRECO.
      const FOLGA_PRECO = 16;
      const acima = linhas.filter(r => r.y <= yPreco).sort((a, b) => a.yTxt - b.yTxt);
      const abaixo = linhas.filter(r => r.y > yPreco).sort((a, b) => a.yTxt - b.yTxt);
      for (let k = acima.length - 1; k >= 0; k--) {
        const limite = k === acima.length - 1 ? yPreco - FOLGA_PRECO : acima[k + 1].yTxt - FOLGA_MIN_LINHA;
        if (acima[k].yTxt > limite) acima[k].yTxt = limite;
      }
      for (let k = 0; k < abaixo.length; k++) {
        const limite = k === 0 ? yPreco + FOLGA_PRECO : abaixo[k - 1].yTxt + FOLGA_MIN_LINHA;
        if (abaixo[k].yTxt < limite) abaixo[k].yTxt = limite;
      }
      // Cada grupo só empurra pra longe do preço - com muitos rótulos próximos (ex. PETR4: Faixa
      // superior + Média 200d + Faixa neutra, 3 linhas competindo pelo mesmo espaço ACIMA do preço),
      // o primeiro podia passar do topo da área visível (yTop) e sumir da tela sem aviso nenhum;
      // o mesmo vale pro grupo ABAIXO estourando o fundo (yPlot). Desloca TODO o grupo (mantém a
      // distância entre eles e do preço) até caber.
      // 3º bug, mesma família (relatado pelo usuário com print, 07/12/2026, ABCB4 na escala 5A/Máx):
      // esse deslocamento empurrava o grupo inteiro pra perto do preço SEM checar de novo a folga
      // mínima - em 5A/Máx as linhas de referência (ex. Faixa superior) ficam de fora do domínio do
      // eixo Y (`refsS` vazio nessas escalas), então "sobraTopo" podia ser grande o bastante pra
      // empurrar "Média 200d" (rótulo mais próximo do preço no grupo) pra baixo da própria linha do
      // preço - o mesmo bug do rótulo cruzando pro lado errado, só que causado pelo ajuste de borda,
      // não pela cascata inicial. Correção: o deslocamento nunca pode ultrapassar o espaço que falta
      // até a folga mínima do preço (FOLGA_PRECO); sobrando espaço, a sobra fica mesmo cortada no
      // topo/fundo da área - cortar rótulo é muito menos grave que inverter a ordem com o preço.
      const sobraTopo = acima.length ? yTop - acima[0].yTxt : 0;
      if (sobraTopo > 0) {
        const folgaDisponivel = Math.max(0, (yPreco - FOLGA_PRECO) - acima[acima.length - 1].yTxt);
        const deslocamento = Math.min(sobraTopo, folgaDisponivel);
        if (deslocamento > 0) acima.forEach(r => { r.yTxt += deslocamento; });
      }
      const sobraFundo = abaixo.length ? abaixo[abaixo.length - 1].yTxt - yPlot : 0;
      if (sobraFundo > 0) {
        const folgaDisponivel = Math.max(0, abaixo[0].yTxt - (yPreco + FOLGA_PRECO));
        const deslocamento = Math.min(sobraFundo, folgaDisponivel);
        if (deslocamento > 0) abaixo.forEach(r => { r.yTxt -= deslocamento; });
      }
      ctx.textAlign = 'left'; ctx.font = '10.5px Inter, system-ui, sans-serif';
      linhas.forEach(r => {
        r.texto = r.v ? `${r.t}    ${r.v}` : r.t;
        r.deslocado = Math.abs(r.yTxt - r.y) > 0.5;
        r.largura = ctx.measureText(r.texto).width;
        r.pillW = r.largura + 10;
      });
      // 2 passadas separadas (bug relatado pelo usuário com print, 06/12/2026, ABCB4: mesmo com a
      // pílula, "Neutra" aparecia com um traço atravessando por cima) - antes, cada rótulo desenhava
      // SUA PRÓPRIA linha+pílula junto, na ordem de yTxt; quando 2 valores são quase iguais (Neutra
      // 25,01 e Média 200d 24,92), a linha verdadeira de um (desenhada na iteração dele, depois)
      // caía bem em cima da pílula do outro (já desenhada numa iteração anterior) e furava ela. Pra
      // nenhuma linha JAMAIS ficar por cima de uma pílula, desenha TODAS as linhas tracejadas
      // primeiro (passada 1), e só depois TODAS as pílulas+texto (passada 2, sempre por cima).
      linhas.forEach(r => {
        ctx.setLineDash([5, 4]); ctx.strokeStyle = r.c; ctx.lineWidth = 1;
        if (r.deslocado) {
          // traço na altura REAL (nunca muda)
          ctx.beginPath(); ctx.moveTo(x0, r.y); ctx.lineTo(x1, r.y); ctx.stroke(); ctx.setLineDash([]);
        } else {
          // a linha só começa depois da pílula do texto (nunca passa atrás dela)
          ctx.beginPath(); ctx.moveTo(x0 + 16 + r.largura, r.y); ctx.lineTo(x1, r.y); ctx.stroke(); ctx.setLineDash([]);
        }
      });
      linhas.forEach(r => {
        if (r.deslocado) {
          // conector vertical do traço real até o texto afastado (senão ficaria ambíguo de qual traço é aquele rótulo)
          ctx.strokeStyle = r.c; ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(x0 + 4, r.y); ctx.lineTo(x0 + 4, r.yTxt); ctx.stroke();
        }
        // pílula de fundo TOTALMENTE opaco atrás do texto (sem canal alpha - bug relatado pelo
        // usuário com print, 06/12/2026: a cor usada antes, '#0e1420d9', tem ~85% de opacidade só -
        // o suficiente pra qualquer linha tracejada por baixo (ex. Média 200d bem perto de Neutra)
        // continuar "vazando" visível através da pílula, mesmo com as 2 passadas separadas acima)
        ctx.fillStyle = '#0e1420'; ctx.beginPath(); ctx.roundRect(x0 + 2, r.yTxt - 7, r.pillW, 14, 4); ctx.fill();
        ctx.fillStyle = r.c; ctx.fillText(r.texto, x0 + 6, r.yTxt);
      });
      ctx.font = '11px Inter, system-ui, sans-serif';
      ctx.restore();
      }

      // eixo X: 4 rótulos curtos, sem sobrepor
      ctx.font = '10.5px Inter, system-ui, sans-serif'; ctx.fillStyle = css('--suave'); ctx.textBaseline = 'alphabetic'; ctx.textAlign = 'center';
      let ultimo = '';
      if (escala === '10d') {
        ctx.font = '9.5px Inter, system-ui, sans-serif';
        for (let i = 0; i < n; i++) ctx.fillText(i === n - 1 ? 'Hoje' : String(i - (n - 1)), Math.max(x0 + 10, Math.min(X(i), x1 - 10)), H - 5);
      } else [0.06, 0.31, 0.56, 0.81].forEach(fr => {
        const i = Math.round((n - 1) * fr), txt = ROTULO_X[s.rot](new Date(s.t[i]));
        if (txt !== ultimo) ctx.fillText(txt, X(i), H - 5);
        ultimo = txt;
      });

      // legenda das zonas: HTML normal, fora da posição do gráfico (embaixo dele), não mais
      // desenhada em cima do canvas - evita colidir com qualquer linha/rótulo do próprio gráfico
      const elLeg = $('glegenda');
      if (elLeg) {
        const temMMLeg = (modo === 'graham' || modo === 'lynch') && d.conservadorFaixa && tem(d.conservadorFaixa.mm200);
        const legL = modo === 'simons' ? [] : [['Inferior', '#2fbf8a'],
          ...(temMMLeg ? [['Média 200d', '#f2994a']] : []),
          ['Neutra', '#8c99b0'], ['Superior', '#f06a6a']];
        if (ind) {
          const ult = s.indice[s.indice.length - 1];
          legL.push([d.ticker, css('--azul')], [`${d.indiceGrafico}${tem(ult) ? ` <b style="color:${cor(ult)}">${sinal(ult, s.casas ?? 2)}</b>` : ''}`, COR_INDICE]);
        }
        elLeg.innerHTML = legL.map(([t, c]) => `<span><i style="background:${c}"></i>${t}</span>`).join('')
          + (ind ? '<span>O índice sai do mesmo ponto do preço, em %.</span>' : '')
          + (dias10 ? '<span>Barras: variação de cada dia. Embaixo: o preço de fechamento.</span>' : '');
      }

      // modo Simons, passos 1 e 2: MM200 e limites da faixa, iguais ao painel; valores no eixo da direita
      if (modo === 'simons') {
        const S = d.simons;
        const linhas = [[S.caraAcima, '#f06a6a', [5, 4]], [S.mm200, '#f2994a', [7, 4]], [S.oportunidadeAte, '#2fbf8a', [5, 4]], [S.bemAbaixoAte, '#7aa2f7', [3, 4]]].filter(l => tem(l[0]));
        ctx.save(); ctx.beginPath(); ctx.rect(x0, yTop - 6, x1 - x0, yPlot - yTop + 6); ctx.clip();
        if (tem(S.oportunidadeAte)) { ctx.fillStyle = '#2fbf8a14'; ctx.fillRect(x0, Y(S.oportunidadeAte), x1 - x0, tem(S.bemAbaixoAte) ? Y(S.bemAbaixoAte) - Y(S.oportunidadeAte) : 4000); }
        if (tem(S.bemAbaixoAte)) { ctx.fillStyle = '#5b8def14'; ctx.fillRect(x0, Y(S.bemAbaixoAte), x1 - x0, 4000); }
        if (tem(S.caraAcima)) { ctx.fillStyle = '#f06a6a12'; ctx.fillRect(x0, Y(S.caraAcima) - 4000, x1 - x0, 4000); }
        linhas.forEach(([v, c, dash]) => { ctx.setLineDash(dash); ctx.strokeStyle = c; ctx.lineWidth = 1.2; ctx.beginPath(); ctx.moveTo(x0, Y(v)); ctx.lineTo(x1, Y(v)); ctx.stroke(); });
        ctx.setLineDash([]); ctx.restore();
        // nome e valor escritos na própria linha, no canto esquerdo (afasta os que se encostam)
        const nomes = { '#f06a6a': 'Faixa superior acima de', '#f2994a': 'Média 200d', '#2fbf8a': 'Faixa inferior até', '#7aa2f7': 'Faixa inferior desde' };
        const rots = linhas.map(([v, c]) => ({ y: Y(v) - 7, t: `${nomes[c]} ${f(v)}`, c })).sort((p, q) => q.y - p.y);
        rots.forEach((r, k) => { if (k && rots[k - 1].y - r.y < 15) r.y = rots[k - 1].y - 15; });
        ctx.font = '600 10.5px Inter, system-ui, sans-serif'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
        rots.forEach(r => { const w = ctx.measureText(r.t).width + 8; ctx.fillStyle = '#0e1420d9'; ctx.beginPath(); ctx.roundRect(x0 + 2, r.y - 7, w, 14, 4); ctx.fill(); ctx.fillStyle = r.c; ctx.fillText(r.t, x0 + 6, r.y + 0.5); });
        ctx.font = '11px Inter, system-ui, sans-serif';
      }

      // modo Simons, passo 3: dias de queda marcados, contador e termômetro
      if (modo === 'simons' && escala === '10d') {
        const sm = d.simons;
        for (let i = 0; i < n; i++) {   // um ponto por pregão; vermelho na sequência atual de queda
          const naQueda = i > n - 1 - sm.dias;
          ctx.fillStyle = naQueda ? css('--vermelho') : css('--azul');
          ctx.beginPath(); ctx.arc(X(i), Y(s.c[i]), naQueda ? 4 : 2.6, 0, 7); ctx.fill();
        }
        // % de cada dia da sequência em cima do ponto; alturas alternadas para os vizinhos não se encostarem
        ctx.font = '600 9.5px Inter, system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
        for (let i = Math.max(1, n - sm.dias), k = 0; i < n; i++, k++) {
          const v = (s.c[i] / s.c[i - 1] - 1) * 100, t = sinal(v, 2), tw = ctx.measureText(t).width + 8;
          const x = Math.max(x0 + tw / 2, Math.min(x1 + 6, X(i))), y = Y(s.c[i]) - ((n - 1 - i) % 2 ? 26 : 12);
          ctx.strokeStyle = '#f06a6a55'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(X(i), Y(s.c[i]) - 4); ctx.lineTo(X(i), y + 6); ctx.stroke();
          ctx.fillStyle = '#0e1420e6'; ctx.beginPath(); ctx.roundRect(x - tw / 2, y - 7, tw, 14, 4); ctx.fill();
          ctx.fillStyle = v < 0 ? css('--vermelho') : css('--verde'); ctx.fillText(t, x, y + 0.5);
        }
        ctx.textAlign = 'left';
        ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.font = '600 11px Inter, system-ui, sans-serif';
        const rot = `${sm.dias} ${sm.dias === 1 ? 'dia' : 'dias'} de queda`, lw = ctx.measureText(rot).width, mx = sm.maximo || 5;
        ctx.fillStyle = '#0e1420cc'; ctx.beginPath(); ctx.roundRect(x0 + 44, 8, lw + 30 + mx * 11, 26, 8); ctx.fill();
        ctx.fillStyle = css('--texto'); ctx.fillText(rot, x0 + 52, 21);
        for (let k = 0; k < mx; k++) {
          ctx.beginPath(); ctx.arc(x0 + 64 + lw + k * 11, 21, 3.6, 0, 7);
          if (k < sm.nivel) { ctx.fillStyle = css('--azul'); ctx.fill(); }
          ctx.strokeStyle = css('--azul'); ctx.lineWidth = 1.5; ctx.stroke();
        }
      }

      // toque: cursor e balão com a variação
      if (toque !== null) {
        const i = Math.max(0, Math.min(n - 1, Math.round((toque - x0 - margem) / (x1 - x0 - 2 * margem) * (n - 1)))), x = X(i), y = Y(s.c[i]);
        ctx.strokeStyle = '#8c99b099'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x, yTop - 6); ctx.lineTo(x, yBase); ctx.stroke();
        ctx.fillStyle = css('--texto'); ctx.beginPath(); ctx.arc(x, y, 4.5, 0, 7); ctx.fill();
        ctx.strokeStyle = css('--azul'); ctx.lineWidth = 2; ctx.stroke();
        const v = (s.c[i] / base(s) - 1) * 100, txt = sinal(v, s.casas ?? 2) + (s.soPreco && i === n - 1 ? ' só preço' : '')
          + (ind && tem(s.indice[i]) ? ` · ${d.indiceGrafico} ${sinal(s.indice[i], s.casas ?? 2)}` : '');
        ctx.font = '700 12px Inter, system-ui, sans-serif';
        const bw2 = ctx.measureText(txt).width + 18, bx = Math.max(x0, Math.min(x1 - bw2, x - bw2 / 2)), by = Math.max(yTop - 4, y - 34);
        ctx.fillStyle = v >= 0 ? '#1f9d6b' : '#d64545'; ctx.beginPath(); ctx.roundRect(bx, by, bw2, 22, 11); ctx.fill();
        ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.fillText(txt, bx + bw2 / 2, by + 11.5);
      }
    }
    function animar() {
      cancelAnimationFrame(raf);
      if (matchMedia('(prefers-reduced-motion: reduce)').matches) { prog = 1; desenhar(); return; }
      const t0 = performance.now();
      const passo = t => { const k = Math.min(1, (t - t0) / 480); prog = 1 - Math.pow(1 - k, 3); desenhar(); if (k < 1) raf = requestAnimationFrame(passo); };
      raf = requestAnimationFrame(passo);
    }
    function legenda() {
      const s = series[escala], v = (s.c[s.c.length - 1] / base(s) - 1) * 100;
      $('gvar').innerHTML = `Variação ${s.variacao}: <b style="color:${cor(v)}">${sinal(v, s.casas ?? 2)}</b>${s.soPreco ? ' só preço' : ''}`;
    }
    function trocar(k) {
      escala = k; toque = null;
      el.querySelectorAll('.e').forEach(b => b.setAttribute('aria-pressed', b.dataset.e === k));
      trocarFaixa(k); legenda(); animar();
    }
    el.querySelectorAll('.e').forEach(b => { b.onclick = () => trocar(b.dataset.e); });
    $('gvela').onclick = e => { velas = !velas; e.currentTarget.setAttribute('aria-pressed', velas); animar(); };
    $('gexp').onclick = () => { $('gbox').classList.toggle('grande'); desenhar(); };
    const mover = e => { const r = cv.getBoundingClientRect(); toque = e.clientX - r.left; toqueY = e.clientY - r.top; desenhar(); };
    cv.onpointerdown = mover;
    cv.onpointermove = e => { if (e.pointerType === 'mouse' || e.buttons || toque !== null) mover(e); };
    cv.onpointerleave = () => { toque = null; desenhar(); };
    cv.onpointerup = e => { if (e.pointerType !== 'mouse') { toque = null; desenhar(); } };
    const ro = new ResizeObserver(desenhar); ro.observe(cv);
    limpar.push(() => { ro.disconnect(); cancelAnimationFrame(raf); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(desenhar);
    legenda(); desenhar();
    aoMudarModo = () => {
      const b10 = el.querySelector('[data-e="10d"]');
      if (b10) b10.hidden = modo !== 'simons' || !series['10d'];
      if (modo === 'simons' && series['10d']) trocar('10d');
      else if (escala === '10d') trocar('1a');
      else desenhar();
    };
  })($('grafico'));
