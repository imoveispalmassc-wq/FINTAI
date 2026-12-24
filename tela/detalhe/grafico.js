  /* ---------------- gráfico */
  (function StockChart(el) {
    const ESCALAS = [['10d', '10D'], ['hoje', 'Hoje'], ['1s', '1S'], ['1m', '1M'], ['1a', '1A'], ['5a', '5A'], ['max', 'Máx.']];
    const series = d.series;
    let escala = series['1a'] ? '1a' : (ESCALAS.find(([k]) => k !== '10d' && series[k]) || [null])[0];
    if (!escala) { el.innerHTML = `<div class="aviso">${INDISP}</div>`; return; }
    let velas = false, prog = 1, toque = null, toqueY = 0, raf = 0, abaMin = false;

    el.innerHTML = `<div class="grafico" id="gbox">
        <canvas id="gcanvas" role="img" aria-label="Gráfico de preço de ${d.ticker}"></canvas>
        <button class="expandir" id="gexp" aria-label="Expandir gráfico"><svg class="i" viewBox="0 0 24 24" style="width:17px;height:17px"><path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/></svg></button>
      </div>
      <div class="escalas" role="group" aria-label="Período do gráfico">
        ${ESCALAS.map(([k, r]) => `<button class="e" data-e="${k}" aria-pressed="${k === escala}" ${series[k] ? '' : 'disabled'}>${r}</button>`).join('')}
        <button class="e" data-e="min" aria-pressed="false" aria-label="Mínimas de 12 meses" hidden>Mín.</button>
        <button class="vela" id="gvela" aria-pressed="false" aria-label="Alternar entre linha e candles"><svg class="i" viewBox="0 0 24 24" style="width:18px;height:18px"><path d="M8 3v4M8 15v6M16 3v6M16 17v4"/><rect x="5.5" y="7" width="5" height="8" rx="1"/><rect x="13.5" y="9" width="5" height="8" rx="1"/></svg></button>
      </div>
      <div class="legenda-var num"><span id="gvar"></span></div>
      <div class="legenda-zonas" id="glegenda"></div>
      <div id="gindice"></div>
      <div id="gquedas"></div>
      <div id="gqindice"></div>
      <div id="gqtopo"></div>`;

    const cv = $('gcanvas'), ctx = cv.getContext('2d');
    const css = n => getComputedStyle(app).getPropertyValue(n).trim();
    const base = s => (tem(s.base) ? s.base : s.c[0]);

    function desenhar() {
      const s = series[escala], n = s.c.length, dpr = window.devicePixelRatio || 1;
      const W = cv.clientWidth, H = cv.clientHeight;
      if (!W || !H) return;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
      const zOportF = zOport, zCaraF = zCara;
      const eixoW = 58, x0 = 4, x1 = W - eixoW, yTop = 44, yBase = H - 22, volH = 30, yPlot = yBase - volH - 8;
      const hi = velas ? s.h.map((v, i) => (tem(v) ? v : s.c[i])) : s.c, lo = velas ? s.l.map((v, i) => (tem(v) ? v : s.c[i])) : s.c;
      // SIMONS: a escala inclui a MM200 e os limites da faixa, como no painel (preço aparece na zona em que está)
      // Crescimento usa a MESMA faixa do Conservador (pedido do usuário, 16/12/2026): mesmas linhas,
      // zonas e escala - as zonas pela MM200 do Lynch não aparecem mais no gráfico
      const CgR = (modo === 'graham' || modo === 'lynch') && d.conservadorFaixa;
      const refsS = modo === 'simons' ? [d.simons.mm200, d.simons.oportunidadeAte, d.simons.caraAcima, d.simons.bemAbaixoAte].filter(tem)
        : CgR && escala !== '5a' && escala !== 'max' ? [CgR.mm200, CgR.oportunidadeAte, CgR.caroAcima, CgR.limite3a, CgR.limite5a].filter(tem) : [];
      const vmin = Math.min(...lo, ...refsS), vmax0 = Math.max(...hi, ...refsS);
      // SIMONS 10D: espaço livre em cima para o % de cada dia de queda
      const vmax = modo === 'simons' && escala === '10d' ? vmax0 + (vmax0 - vmin) * 0.16 : vmax0, folga = (vmax - vmin) * 0.05 || 1;
      const Y = v => yPlot - (v - (vmin - folga)) / (vmax - vmin + 2 * folga) * (yPlot - yTop);
      const X = i => x0 + (x1 - x0) * (n === 1 ? 0 : i / (n - 1));
      ctx.font = '11px Inter, system-ui, sans-serif'; ctx.textBaseline = 'middle';

      // eixo Y
      const yPreco = Y(d.preco);
      ctx.textAlign = 'left';
      for (let k = 0; k < 6; k++) {
        const v = vmin + (vmax - vmin) * k / 5, y = Y(v);
        ctx.strokeStyle = '#26314766'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x0, y); ctx.lineTo(x1, y); ctx.stroke();
        if (modo !== 'simons' && Math.abs(y - yPreco) > 13) { ctx.fillStyle = css('--suave'); ctx.fillText(f(v), x1 + 7, y); }
      }

      // volume
      const vm = Math.max(...s.v, 1), bw = Math.max(1, (x1 - x0) / n * 0.6);
      ctx.fillStyle = '#8c99b040';
      for (let i = 0; i < n; i++) { if (i / (n - 1) > prog) break; const h = s.v[i] / vm * volH; ctx.fillRect(X(i) - bw / 2, yBase - h, bw, h); }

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
        ctx.lineTo(x1, yPlot); ctx.lineTo(x0, yPlot); ctx.closePath();
        const g = ctx.createLinearGradient(0, yTop, 0, yPlot); g.addColorStop(0, '#5b8def55'); g.addColorStop(1, '#5b8def00');
        ctx.fillStyle = g; ctx.fill();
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
        elLeg.innerHTML = legL.map(([t, c]) => `<span><i style="background:${c}"></i>${t}</span>`).join('');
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
        const postos = [];
        for (let i = Math.max(1, n - sm.dias), k = 0; i < n; i++, k++) {
          const v = (s.c[i] / s.c[i - 1] - 1) * 100, t = sinal(v, 2), tw = ctx.measureText(t).width + 8;
          const x = Math.max(x0 + tw / 2, Math.min(x1 + 6, X(i))); let y = Y(s.c[i]) - ((n - 1 - i) % 2 ? 26 : 12);
          while (postos.some(q => Math.abs(q.x - x) < (q.tw + tw) / 2 && Math.abs(q.y - y) < 14)) y -= 3;   // só o texto sobe; o ponto fica no valor real
          postos.push({ x, y, tw });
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
        const i = Math.max(0, Math.min(n - 1, Math.round((toque - x0) / (x1 - x0) * (n - 1)))), x = X(i), y = Y(s.c[i]);
        ctx.strokeStyle = '#8c99b099'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x, yTop - 6); ctx.lineTo(x, yBase); ctx.stroke();
        ctx.fillStyle = css('--texto'); ctx.beginPath(); ctx.arc(x, y, 4.5, 0, 7); ctx.fill();
        ctx.strokeStyle = css('--azul'); ctx.lineWidth = 2; ctx.stroke();
        const v = (s.c[i] / base(s) - 1) * 100, txt = sinal(v, s.casas ?? 2) + (s.soPreco && i === n - 1 ? ' só preço' : '');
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
    // ação x índice da bolsa dela, só no Quantitativo: bloco próprio, em %, fora do gráfico de preço (pedido do usuário, 23/12/2026)
    const COR_INDICE = '#c084fc';
    function comparar() {
      const cx = $('gindice'), s = series[escala], idx = s.indice, n = s.c.length;
      // no Quantitativo o comparativo substitui o gráfico de preço (pedido do usuário, 23/12/2026); sem índice, o de preço continua
      const mostra = modo === 'simons' && (abaMin || (!!idx && tem(idx[n - 1])));
      ['gbox', 'gvela', 'gvar', 'glegenda'].forEach(id => { $(id).hidden = mostra; });
      if (!mostra) { cx.innerHTML = ''; return; }
      if (abaMin) { cx.innerHTML = minimasGrafico(); return; }
      const cs = Math.max(...s.c.map(v => Math.abs(v / base(s) - 1))) > 10 ? 0 : s.casas ?? 2, nome = d.indiceGrafico, acao = s.c.map(v => (v / base(s) - 1) * 100);
      const pts = v => `${sinal(v, cs).replace('%', '')} pontos`, fimA = acao[n - 1], fimI = idx[n - 1];
      const arr = v => Number(v.toFixed(cs)), difFim = arr(fimA) - arr(fimI);   // diferença dos números escritos, para a conta bater na tela
      const W = Math.max(260, el.clientWidth - 30), H = 200, esq = 24, dir = Math.max(62, 20 + 7 * Math.max(sinal(fimA, cs).length, sinal(fimI, cs).length)), topo = 10, pe = 20, vs = [0, ...acao, ...idx].filter(tem);
      const mn = Math.min(...vs), mx = Math.max(...vs), X = i => esq + (W - dir - esq) * (n === 1 ? 0 : i / (n - 1)), Y = v => topo + (mx - v) / ((mx - mn) || 1) * (H - topo - pe);
      const linha = a => { let solto = true; return a.map((v, i) => { if (!tem(v)) { solto = true; return ''; } const c = solto ? 'M' : 'L'; solto = false; return `${c}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`; }).join(''); };
      // a linha termina no valor real; só o texto se afasta quando os dois finais ficam perto, com um traço ligando
      let ya = Y(fimA), yi = Y(fimI); const falta = 15 - Math.abs(ya - yi);
      if (falta > 0) { const m = falta / 2 * (fimA >= fimI ? 1 : -1); ya -= m; yi += m; }
      const vaza = Math.max(0, Math.max(ya, yi) - (H - pe)) - Math.max(0, 6 - Math.min(ya, yi)); ya -= vaza; yi -= vaza;
      const fim = (v, y, c) => `<path d="M${X(n - 1)} ${Y(v)}L${W - dir + 9} ${y}" stroke="${c}" stroke-opacity=".6" fill="none"/><circle cx="${X(n - 1)}" cy="${Y(v)}" r="3" fill="${c}"/><text x="${W - dir + 12}" y="${y + 4}" fill="${c}" font-weight="700" font-size="11.5">${sinal(v, cs)}</text>`;
      const eixo = escala === '10d' ? [0, 5, 10].filter(i => i < n).map(i => [i, i === n - 1 ? 'Hoje' : String(i - (n - 1))])
        : [0, 0.33, 0.66, 1].map(fr => Math.round((n - 1) * fr)).map(i => [i, ROTULO_X[s.rot](new Date(s.t[i]))]).filter(([, r], k, l) => !k || r !== l[k - 1][1]);
      const dia = (a, i) => (tem(a[i]) && tem(a[i - 1]) ? ((1 + a[i] / 100) / (1 + a[i - 1] / 100) - 1) * 100 : null);
      const minimo = a => Math.min(...(a || []).slice(1).filter(tem)), minA = minimo(s.c), minI = minimo(s.indicePontos);
      const cel = (v, p, m) => `<td${tem(v) && v === m ? ' class="min"' : ''}>${tem(v) ? f(v) : '-'}<small>${tem(p) ? sinal(p, 2) : '-'}</small></td>`;   // fechamento em cima, variação do dia embaixo
      const linhas = escala !== '10d' ? '' : `<table class="num"><thead><tr><th>Dia</th><th>${d.ticker}</th><th>${nome}</th><th>Diferença</th></tr></thead><tbody>${
        s.c.map((c, i) => i).slice(1).reverse().map(i => { const a = dia(acao, i), b = dia(idx, i), dif = tem(a) && tem(b) ? Math.round(a * 100) / 100 - Math.round(b * 100) / 100 : null;
          return `<tr><td>${i === n - 1 ? 'Hoje' : i - (n - 1)}</td>${cel(s.c[i], a, minA)}${cel((s.indicePontos || [])[i], b, minI)}<td>${tem(dif) ? `<b style="color:${cor(dif)}">${sinal(dif, 2).replace('%', '')}</b>` : '-'}</td></tr>`; }).join('')}</tbody></table>
        <p class="nota">Em cima, o fechamento (${nome} em pontos); embaixo, a variação do dia. Hoje: último preço. Tarja vermelha: o fechamento mais baixo desses dias. Diferença: % de ${d.ticker} menos % do ${nome}.</p>`;
      cx.innerHTML = `<div class="card comp-indice"><h3>${d.ticker} x ${nome}</h3><p class="nota">Variação ${s.variacao}, só preço</p>
        <div class="tres num"><div><span><i style="background:var(--azul)"></i>${d.ticker}</span><b>${sinal(fimA, cs)}</b></div>
          <div><span><i style="background:${COR_INDICE}"></i>${nome}</span><b>${sinal(fimI, cs)}</b></div>
          <div><span>Diferença</span><b style="color:${cor(difFim)}">${pts(difFim)}</b></div></div>
        <svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${d.ticker} ${sinal(fimA, cs)} e ${nome} ${sinal(fimI, cs)}">
          <path d="M${esq} ${Y(0)}H${W - dir}" stroke="#8c99b0" stroke-opacity=".6" stroke-dasharray="3 4"/>
          <path d="${linha(idx)}" fill="none" stroke="${COR_INDICE}" stroke-width="1.8" stroke-linejoin="round"/><path d="${linha(acao)}" fill="none" stroke="var(--azul)" stroke-width="1.8" stroke-linejoin="round"/>
          <text x="0" y="${Y(0) + 3.5}" fill="#8c99b0" font-size="10">0%</text>
          ${fim(fimI, yi, COR_INDICE)}${fim(fimA, ya, 'var(--azul)')}
          ${eixo.map(([i, r], k) => `<text x="${X(i)}" y="${H - 4}" fill="#8c99b0" font-size="10" text-anchor="${k ? i === n - 1 ? 'end' : 'middle' : 'start'}">${r}</text>`).join('')}
        </svg>${linhas}</div>`;
    }
    const nd = n => `${n} ${n === 1 ? 'dia' : 'dias'}`;
    // dois blocos do índice, cada um com queda e alta lado a lado; os cartões do topo escolhem de qual lado vêm os detalhes
    const lados = { gquedas: { lado: 'queda', aberto: false }, gqindice: { lado: 'queda', aberto: false } };
    const cartoes = (B, id, sub) => { const E = lados[id]; return `<div class="q-lados num" role="group" aria-label="Quedas ou altas">${['queda', 'alta'].map(l => { const x = B[l];
          return `<button data-lado="${l}" aria-pressed="${E.lado === l}" aria-expanded="${E.lado === l && E.aberto}">
          <b style="color:var(--${l === 'alta' ? 'verde' : 'vermelho'})">${x.dias} ${l}${x.dias === 1 ? '' : 's'}</b>${sub ? `<span>${sub(x)}</span>` : ''}</button>`; }).join('')}</div>
        <p class="nota">De ${B.inicio} a ${B.ate}. Toque em quedas ou altas para ver os dias.</p>`; };
    // dias do lado escolhido, só depois do toque (pedido do usuário, 23/12/2026: aba mais curta): 5 mais novos e o resto noutro toque
    function listaDias(Q, E, titulo) {
      if (!E.aberto) return '';
      const l = Q.lista, linha = x => `<tr><td>${x.data}</td><td>${f(x.preco)}<small>${sinal(x.acao)}</small></td><td>${f(x.valorIndice)}<small>${sinal(x.indice)}</small></td><td><b style="color:${cor(x.dif)}">${sinal(x.dif).replace('%', '')}</b></td></tr>`;
      const tabela = a => `<table class="num"><thead><tr><th>Dia</th><th>${d.ticker}</th><th>${d.indiceGrafico}</th><th>Diferença</th></tr></thead><tbody>${a.map(linha).join('')}</tbody></table>`;
      return `<h4>${titulo}</h4>${l.length ? `${tabela(l.slice(0, 5))}${l.length > 5 ? `<details><summary>Ver os outros ${nd(l.length - 5)}</summary>${tabela(l.slice(5))}</details>` : ''}
        <p class="nota">Em cima, o fechamento (${d.indiceGrafico} em pontos); embaixo, a variação do dia.</p>` : '<p class="nota">Nenhum dia assim nos últimos 12 meses.</p>'}`;
    }
    function blocoIndice(id, B, miolo) {
      const cx = $(id), E = lados[id];
      if (modo !== 'simons' || !B) { cx.innerHTML = ''; return; }
      cx.innerHTML = `<div class="card comp-indice quedas-indice">${miolo(B, B[E.lado], E.lado === 'alta', E)}</div>`;
      const toque = novo => { Object.assign(E, novo); blocoIndice(id, B, miolo); };
      cx.querySelectorAll('[data-lado]').forEach(b => { b.onclick = () => toque({ lado: b.dataset.lado, aberto: !(E.aberto && E.lado === b.dataset.lado) }); });
    }
    // regras do usuário (23/12/2026); nenhum dos dois depende do período escolhido no comparativo
    function blocosIndice() {
      quedaDoTopo();
      const nome = d.indiceGrafico;
      blocoIndice('gquedas', d.contraIndice, (B, Q, alta, E) => `<h3>Quedas e altas de ${f(B.limite, 0)}% contra o ${nome}</h3>
        <p class="nota">Dias em que ${d.ticker} foi ${f(B.limite, 0)} pontos ou mais pior ou melhor que o ${nome}</p>
        ${cartoes(B, 'gquedas')}
        ${listaDias(Q, E, `${alta ? 'Altas' : 'Quedas'} dos últimos 12 meses`)}
        ${minimasTabela()}
        ${Q.depois.length ? `<h4>O que veio depois das ${alta ? 'altas' : 'quedas'}</h4>
        <table class="num"><thead><tr><th>${d.ticker} melhor que o ${nome}</th><th>Após a ${alta ? 'alta' : 'queda'}</th><th>Dia qualquer</th></tr></thead><tbody>${
          Q.depois.map(x => `<tr><td>${x.pregoes} pregões depois</td><td>${f(x.pct, 0)}%<small>${x.casos} casos</small></td><td>${f(x.geral, 0)}%</td></tr>`).join('')}</tbody></table>
        ${Q.depois.some(x => x.casos < 30) ? '<p class="nota">Menos de 30 casos: amostra pequena.</p>' : ''}` : ''}
        <p class="nota">Só pregões fechados. Provento do dia somado de volta, para a data ex não contar como queda. Resultado passado não garante resultado futuro. Fonte: Yahoo Finance.</p>`);
      blocoIndice('gqindice', d.diasDoIndice, (B, Q, alta, E) => { const h = Q; return `<h3>Quando o ${nome} cai ou sobe ${f(B.limite, 0)}% ou mais</h3>
        <p class="nota">O que ${d.ticker} fez nesses dias, em média</p>
        ${cartoes(B, 'gqindice', x => (x.dias ? `${nome} ${sinal(x.indice)}<br>${d.ticker} <strong>${sinal(x.acao)}</strong>` : '-'))}
        ${h.dias ? `<p class="nota">Nas ${alta ? 'altas' : 'quedas'} do ${nome}, ${d.ticker} foi ${alta ? 'melhor' : 'pior'} que o ${nome} em ${h.alem} de ${nd(h.dias)} e ${alta ? 'caiu' : 'subiu'} em ${h.contra}.</p>` : ''}
        ${listaDias(Q, E, `${nome} em ${alta ? 'alta' : 'queda'}, últimos 12 meses`)}
        <p class="nota">Média simples dos dias. Mesmos critérios do bloco acima: só pregões fechados, provento do dia somado de volta. Fonte: Yahoo Finance.</p>`; });
    }
    // regra do usuário (24/12/2026): mínima de cada mês com tarja e a média das 12, dentro do bloco das quedas de 4%
    function minimasTabela() {
      const M = d.minimas, nome = d.indiceGrafico;
      if (!M) return '';
      const cel = (x, preco, base) => `<td class="min">${preco(x.valor)}<small>${x.dia}${x.queda === base ? '' : x.queda ? `, queda de ${x.queda}` : ', menor do mês'}</small></td>`;
      return `<h4>Média das mínimas de 12 meses</h4>
        <table class="num"><thead><tr><th>Mês</th><th>${d.ticker}</th><th>${nome}</th></tr></thead><tbody>${M.meses.slice().reverse().map(m => `<tr><td>${m.mes}</td>${cel(m.acao, din, 4)}${cel(m.indice, f, 1)}</tr>`).join('')}
          <tr><td><b>Média</b></td><td><b>${din(M.acao.media)}</b></td><td><b>${f(M.indice.media)}</b></td></tr>
          <tr><td>${M.data}</td><td>${din(M.acao.hoje)}<small>${sinal(M.acao.dist, 1)}</small></td><td>${f(M.indice.hoje)}<small>${sinal(M.indice.dist, 1)}</small></td></tr></tbody></table>
        <p class="nota">Tarja: o menor fechamento do mês nos dias em que ${d.ticker} foi 4 pontos ou mais pior que o ${nome}; sem dia assim, 3, 2 ou 1 ponto, ou o menor do mês. No ${nome}, nos dias de queda de 1% ou mais. O mês atual ainda pode mudar.</p>`;
    }
    // aba "Mín." do gráfico (só no Quantitativo): os dois em % da própria média (0%), com um ponto na mínima de cada mês
    function minimasGrafico() {
      const M = d.minimas, nome = d.indiceGrafico;
      const lados2 = [['indice', COR_INDICE], ['acao', 'var(--azul)']], n = M.serie.acao.length, vs = [0, ...M.serie.acao, ...M.serie.indice];
      const W = Math.max(260, el.clientWidth - 30), H = 230, dir = 58, topo = 10, pe = 20, mn = Math.min(...vs), mx = Math.max(...vs);
      const X = i => 2 + (W - dir - 2) * i / (n - 1), Y = v => topo + (mx - v) / ((mx - mn) || 1) * (H - topo - pe);
      let ya = Y(M.acao.dist), yi = Y(M.indice.dist); const falta = 15 - Math.abs(ya - yi);
      if (falta > 0) { const m = falta / 2 * (M.acao.dist >= M.indice.dist ? 1 : -1); ya -= m; yi += m; }
      const fim = (v, y, c) => `<path d="M${X(n - 1)} ${Y(v)}L${W - dir + 7} ${y}" stroke="${c}" stroke-opacity=".6" fill="none"/><text x="${W - dir + 9}" y="${y + 4}" fill="${c}" font-weight="700" font-size="11">${sinal(v, 1)}</text>`;
      return `<div class="card comp-indice"><h3>${d.ticker} x ${nome}: mínimas</h3>
        <p class="nota">Linha tracejada: a média das 12 mínimas de cada um (0%). Pontos vermelhos: a mínima de cada mês.</p>
        <div class="tres num"><div><span><i style="background:var(--azul)"></i>${d.ticker}, média</span><b>${din(M.acao.media)}</b></div>
          <div><span><i style="background:${COR_INDICE}"></i>${nome}, média</span><b>${f(M.indice.media)}</b></div></div>
        <svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${d.ticker} ${sinal(M.acao.dist, 1)} e ${nome} ${sinal(M.indice.dist, 1)} em relação à média das mínimas">
          <path d="M2 ${Y(0)}H${W - dir}" stroke="#e3e7ee" stroke-opacity=".75" stroke-dasharray="4 4"/><text x="4" y="${Y(0) - 5}" fill="#e3e7ee" font-size="10">Média</text>
          ${lados2.map(([l, c]) => `<path d="${M.serie[l].map((v, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(v).toFixed(1)}`).join('')}" fill="none" stroke="${c}" stroke-width="1.6" stroke-linejoin="round"/>`).join('')}
          ${lados2.map(([l, c]) => M.meses.map(m => `<circle cx="${X(m[l].i).toFixed(1)}" cy="${Y(M.serie[l][m[l].i]).toFixed(1)}" r="3.4" fill="var(--vermelho)" stroke="${c}" stroke-width="1.2"/>`).join('')).join('')}
          ${fim(M.indice.dist, yi, COR_INDICE)}${fim(M.acao.dist, ya, 'var(--azul)')}
          ${M.meses.filter((m, k) => k % 3 === 0).map(m => `<text x="${X(m.acao.i)}" y="${H - 4}" fill="#8c99b0" font-size="10" text-anchor="${m.acao.i < 12 ? 'start' : 'middle'}">${m.mes}</text>`).join('')}
        </svg>
        <p class="nota">Últimos 12 meses, até o fechamento de ${M.data}. As 12 mínimas estão no bloco das quedas de 4%.</p></div>`;
    }
    // quanto a ação e o índice estão abaixo do topo, hoje (pedido do usuário, 23/12/2026)
    function quedaDoTopo() {
      const cx = $('gqtopo'), T = d.quedaDoTopo, nome = d.indiceGrafico;
      if (modo !== 'simons' || !T) { cx.innerHTML = ''; return; }
      const A = T.hoje.acao, I = T.hoje.indice, sn = v => (v ? sinal(v) : '0,00%');
      cx.innerHTML = `<div class="card comp-indice quedas-indice"><h3>Queda desde o topo</h3>
        <p class="nota">Abaixo do maior fechamento de 52 semanas, em ${T.ate}</p>
        <div class="q-lados num"><div><b>${sn(A.pct)}</b><span>${d.ticker}<br>Topo ${din(A.topo)} em ${A.data}</span></div>
          <div><b>${sn(I.pct)}</b><span>${nome}<br>Topo ${f(I.topo)} em ${I.data}</span></div></div>
        <p class="nota">Só preço, sem somar proventos. Fonte: Yahoo Finance.</p></div>`;
    }
    function legenda() {
      const s = series[escala], v = (s.c[s.c.length - 1] / base(s) - 1) * 100;
      $('gvar').innerHTML = `Variação ${s.variacao}: <b style="color:${cor(v)}">${sinal(v, s.casas ?? 2)}</b>${s.soPreco ? ' só preço' : ''}`;
    }
    function trocar(k) {
      abaMin = k === 'min'; escala = abaMin ? '1a' : k; toque = null;      // a aba das mínimas não tem série de preço própria
      el.querySelectorAll('.e').forEach(b => b.setAttribute('aria-pressed', b.dataset.e === k));
      trocarFaixa(escala); legenda(); comparar(); animar();
    }
    el.querySelectorAll('.e').forEach(b => { b.onclick = () => trocar(b.dataset.e); });
    $('gvela').onclick = e => { velas = !velas; e.currentTarget.setAttribute('aria-pressed', velas); animar(); };
    $('gexp').onclick = () => { $('gbox').classList.toggle('grande'); desenhar(); };
    const mover = e => { const r = cv.getBoundingClientRect(); toque = e.clientX - r.left; toqueY = e.clientY - r.top; desenhar(); };
    cv.onpointerdown = mover;
    cv.onpointermove = e => { if (e.pointerType === 'mouse' || e.buttons || toque !== null) mover(e); };
    cv.onpointerleave = () => { toque = null; desenhar(); };
    cv.onpointerup = e => { if (e.pointerType !== 'mouse') { toque = null; desenhar(); } };
    let larg = 0;    // o comparativo só se refaz quando a largura muda (girar o celular)
    const ro = new ResizeObserver(() => { desenhar(); if (el.clientWidth !== larg) { larg = el.clientWidth; comparar(); } }); ro.observe(cv); ro.observe($('gindice'));
    limpar.push(() => { ro.disconnect(); cancelAnimationFrame(raf); });
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(desenhar);
    legenda(); comparar(); blocosIndice(); desenhar();
    aoCotarGrafico = desenhar;      // cotação viva: só a linha e a etiqueta do preço atual mudam
    aoMudarModo = () => {
      blocosIndice();
      const b10 = el.querySelector('[data-e="10d"]');
      if (b10) b10.hidden = modo !== 'simons' || !series['10d'];
      el.querySelector('[data-e="min"]').hidden = modo !== 'simons' || !d.minimas || !series['1a'];
      if (modo === 'simons' && series['10d']) trocar('10d');
      else if (escala === '10d' || abaMin) trocar('1a');
      else { comparar(); desenhar(); }
    };
  })($('grafico'));
