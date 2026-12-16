  /* ---------------- bloco de cada modo */
  function renderBloco() {
    const el = $('modo-bloco');
    // Guidance trimestral (informativo, independente do modo de valuation) fica anexado no fim do
    // bloco de cada modo, logo abaixo de "Lucro por ação"/"Crescimento"/"Movimento curto".
    const OT = d.outlookTrimestral;
    const cambioOT = OT && OT.moedaOriginal === 'EUR' && tem(OT.taxaCambio)
      ? ` Convertido de euro pelo câmbio EUR→USD de ${OT.taxaCambioData} (Yahoo Finance): ${f(OT.taxaCambio, 4)}.` : '';
    const proximoOT = OT && OT.proximoAnuncio ? `<div class="nota" style="margin-top:8px">Próximo anúncio previsto: <b>${OT.proximoAnuncio}</b> (Yahoo Finance)</div>` : '';
    const outlookHtml = OT ? `<div class="card" style="margin-top:12px">
        <span class="rot">Guidance da empresa para o próximo trimestre</span>
        ${bolaAtualizacao(OT.atualizacao)}
        <div class="nota" style="margin-top:4px">${OT.periodo} · informativo: não entra no P/L nem na Previsão atual (que é guidance ANUAL)</div>
        <div class="lista-v num" style="margin-top:8px">
          <div>Receita<b>${tem(OT.receitaMin) && tem(OT.receitaMax) ? `${din(OT.receitaMin / 1e9, 1)} a ${din(OT.receitaMax / 1e9, 1)} bi` : 'Sem dado'}</b></div>
          <div>Margem bruta<b>${tem(OT.margemBruta) ? `${f(OT.margemBruta, 1)}%` : 'Sem dado'}</b></div>
          <div>LPA projetado<b>${tem(OT.lpaMin) && tem(OT.lpaMax) ? `${din(OT.lpaMin)} a ${din(OT.lpaMax)}` : 'Sem dado'}</b></div>
        </div>
        <div class="nota" style="margin-top:8px">Fonte: ${OT.fonte ? `<a class="link" href="" target="_blank" rel="noopener" id="ot-fonte"></a>` : '<span id="ot-fonte"></span>'} (${OT.data})${cambioOT}</div>
        ${proximoOT}
      </div>` : '';
    if (modo === 'graham') {
      const rg = d.regra, anos = d.lpaAnos;
      const destaque = rg.status === 'ok' ? `Média de ${anos.length} ${anos.length === 1 ? 'ano' : 'anos'}: ${din(rg.media)}`
        : rg.status === 'excluido' ? 'Ano de prejuízo excluído' : rg.status === 'recorrente' ? rg.mensagem : INDISP;
      const fonteAnual = d.lpaAnualFonte ? `Histórico de lucro por ação verificado na fonte oficial: ${d.lpaAnualFonte}. `
        : d.lpaAnualSecMotivo ? `Yahoo Finance (SEC não usada: ${d.lpaAnualSecMotivo}). ` : '';
      const nota = fonteAnual + (rg.status === 'excluido' ? `Média dos anos com lucro: ${din(rg.media)}.`
        : rg.status === 'recorrente' ? 'Dois ou mais anos de prejuízo nos últimos 3 anos.'
        : rg.status === 'ok' ? 'Sem prejuízo nos últimos 3 anos.' : 'O Yahoo Finance não traz o lucro anual deste ativo.');
      // projeção: LPA estimado pelos analistas para o ano fiscal em curso (o seguinte ao último divulgado)
      const proj = d.lynch && d.lynch.futuro ? d.lynch.futuro.lpaEsteAno : null;
      // com guidance cadastrado, o período vem da empresa (ex.: FY2027); senão, o ano seguinte ao último divulgado
      const anoProj = d.guidance && d.guidance.periodo ? d.guidance.periodo : anos.length ? anos[anos.length - 1].ano + 1 : null;
      const ultimo = anos.length ? anos[anos.length - 1].lpa : null;
      const varProj = tem(proj) && tem(ultimo) && ultimo > 0 ? (proj / ultimo - 1) * 100 : null;
      const Fu = d.lynch && d.lynch.futuro ? d.lynch.futuro : {};
      const G = d.guidance;
      const consenso = !tem(proj) ? '' : G ? (G.porLpa ? `Guidance oficial da empresa (${G.fonte}, ${G.data}): ${G.lucroTipo}${G.periodo ? ` ${G.periodo}` : ''} de ${din(G.lpaMin)} a ${din(G.lpaMax)}, ponto médio ${din(G.lpa)}`
        : `Guidance oficial da empresa (${G.fonte}, ${G.data}): ${G.lucroTipo || 'lucro líquido'} de ${din(G.lucroMin / 1e9, 1)} a ${din(G.lucroMax / 1e9, 1)} bi ÷ ${f(G.acoes / 1e9, 2)} bi de ações${G.acoesFonte === 'Yahoo Finance' ? ' (Yahoo Finance)' : ''} = LPA de ${din(G.lpaMin)} a ${din(G.lpaMax)}, ponto médio ${din(G.lpa)}`) : `Consenso${tem(Fu.analistas) ? ` de ${f(Fu.analistas, 0)} ${Fu.analistas === 1 ? 'analista' : 'analistas'}` : ' dos analistas'} no Yahoo Finance`
        + (tem(Fu.lpaBaixa) && tem(Fu.lpaAlta) ? `, de ${din(Fu.lpaBaixa)} a ${din(Fu.lpaAlta)}` : '')
        + (tem(Fu.analistas) && Fu.analistas < 3 ? '. Poucos analistas: estimativa pouco confiável' : '');
      const baseG = G && G.bases && G.bases.length ? ` Base recalculada pela empresa: ${G.bases.map(b => `${b.ano} = ${din(b.valor)}${tem(b.antes) ? ` (antes ${din(b.antes)})` : ''}`).join(', ')}; o guidance ${G.periodo || ''} (${din(G.lpa)}) fica ${sinal((G.lpa / G.bases[0].valor - 1) * 100, 1)} acima da base ${G.bases[0].ano}. Os LPAs anuais acima são do Yahoo (contábil) e não usam essa base.` : '';
      const divG = G && tem(G.dividendo) ? (G.dividendoFonte === 'empresa' ? ` Dividendo anual divulgado pela empresa: ${din(G.dividendo)}${d.preco ? ` (DY ${f(G.dividendo / d.preco * 100, 1)}%)` : ''}.`
        : ` Dividendo projetado: ${din(G.lpa)} × payout ${f(G.payout * 100, 0)}% = ${din(G.dividendo)}${d.preco ? ` (DY ${f(G.dividendo / d.preco * 100, 1)}%)` : ''}.`) : '';
      // TTM contábil (número real, já parcialmente ou totalmente dentro do ano de guidance) e o
      // guidance/consenso em si (projeção) nunca se misturam - cada um é seu próprio ponto no
      // gráfico nativo "Lucro por ação - Evolução" (components/lpa_chart.py, chamado de app.py,
      // fora deste componente - ver nota mais abaixo onde o gráfico desenhado na mão foi removido).
      const temTTM = anoProj && tem(d.lpa);
      // ITEM 3 (27/11/2026): guidance encurtado pra 2-3 linhas visíveis - só o selo + resumoGuidance;
      // sem botão "Ver metodologia" nem conta em linha própria (removidos num follow-up, a pedido do
      // usuário - versão definitiva). O parágrafo completo (consenso/variação/base recalculada/
      // dividendo) continua existindo só pra quando NÃO há guidance oficial (textoProjecaoCompleto,
      // caso `!G`, ver #g-nota-proj).
      const resumoGuidance = G ? [
        !G.porLpa && tem(G.lucroMin) && tem(G.lucroMax) ? `Lucro esperado: ${din(G.lucroMin / 1e9, 1)} a ${din(G.lucroMax / 1e9, 1)} bi` : null,
        tem(G.lpaMin) && tem(G.lpaMax) ? `LPA projetado: ${din(G.lpaMin)} a ${din(G.lpaMax)} (média ${din(G.lpa)})${tem(varProj) ? ` · ${sinal(varProj, 0)} vs ${anos.length ? anos[anos.length - 1].ano : ''}` : ''}` : null,
      ].filter(Boolean) : [];
      // ITEM 4 (27/11/2026, versão definitiva do mesmo dia): mini gráfico de 5 barras, só com
      // valores já mostrados na tela (os `anos`, o TTM contábil já exibido no card "Lucro e Preço
      // vs Lucro" e a projeção/guidance do ano seguinte) - nenhuma fonte ou cálculo novo. Ordem
      // fixa: anos históricos -> barra bicolor da estimativa inicial -> guidance/projeção (última).
      // Sem barra solta "2026 Atual (TTM)" no meio - o TTM (`d.lpa`) só aparece DENTRO da barra
      // bicolor, como segmento "Realizado" (NUNCA "Atual" - nome só da barra solta já removida, pra
      // não confundir as 2). A barra bicolor mostra a estimativa do INÍCIO do ano
      // (`d.guidanceInicial.lpa`, mesma fonte que já alimentava a nota de texto removida num
      // follow-up anterior): a parte de baixo (azul, "Realizado") é o próprio TTM já confirmado; a de
      // cima (vermelha/hachurada, "Perdido") é a diferença entre a estimativa inicial e o TTM - os
      // 2 somados batem com a estimativa inicial (nenhum número novo, só subtração dos mesmos 2
      // valores que já apareciam em outro lugar da tela).
      // GRÁFICO DE LPA REMOVIDO DAQUI (27/11/2026): o gráfico de barras desenhado na mão (div/CSS,
      // altura calculada por tela) nunca ficou de verdade proporcional/confiável, mesmo depois de
      // várias rodadas de correção - o usuário pediu pra apagar 100% desse componente e usar um
      // gráfico NATIVO do Streamlit (`st.bar_chart`, sem nenhuma conta de pixel no código do
      // projeto). Um widget nativo do Streamlit não pode ficar embutido no meio do HTML gerado por
      // este componente custom - por isso o gráfico "Lucro por ação - Evolução" agora é renderizado
      // à parte, em Python (`components/lpa_chart.py`, chamado de `app.py` logo depois de
      // `tela_detalhe(...)`), como um bloco separado, depois de toda a tela do ticker. Este card
      // continua mostrando só o TEXTO (selo de guidance, resumo, destaque da média, nota) - nunca
      // mais uma barra desenhada aqui.
      // médias mais longas (mesma fonte anual do Yahoo; "Sem dado" quando ele não tem os anos pedidos)
      // e, só no Conservador, o P/L e o preço teto sobre a média de 10 anos - regra: nunca mostra
      // "Sem dado" repetido (4 linhas vazias confundem); SÓ mostra a linha se tiver valor, e quando
      // um grupo inteiro falta, uma única nota cinza substitui as linhas vazias desse grupo.
      const grupo5e10 = [
        tem(d.lpaMedia5a) ? `<div>Média 5 anos<b>${din(d.lpaMedia5a)}</b></div>` : null,
        tem(d.lpaMedia10a) ? `<div>Média 10 anos<b>${din(d.lpaMedia10a)}</b></div>` : null,
      ].filter(Boolean);
      const grupoConservador = [
        tem(d.plConservador) ? `<div>P/L Conservador<b>${f(d.plConservador)}</b></div>` : null,
        tem(d.tetoConservador) ? `<div>Preço teto conservador<b>${din(d.tetoConservador)}</b></div>` : null,
      ].filter(Boolean);
      const linhasLongas = grupo5e10.join('') + grupoConservador.join('');
      // ITEM 6 (27/11/2026, versão definitiva): a nota "Sem histórico de 5/10 anos..." foi removida
      // de vez, a pedido do usuário - sem dado, as linhas de média 5/10 anos simplesmente somem
      // (linhasLongas fica vazio), sem nenhuma frase explicando a ausência.
      const avisoAnualHtml = d.avisoGuidanceAnual ? `<div class="aviso" style="margin-bottom:10px">${d.avisoGuidanceAnual}</div>` : '';
      // Últimos 4 trimestres do TTM (28/11/2026, pedido do usuário após a confusão do GOOGL
      // 19,16 x 19,03): mostra DE ONDE vem o TTM, mesmo estilo/posição do card "Lucro por ação"
      // logo abaixo - d.ultimosTrimestres já vem pronto de app._pontos_trimestres_ttm (nenhuma
      // conta aqui, só leitura) e é null quando não há trimestre utilizável (card não aparece).
      const UT = d.ultimosTrimestres;
      const ultimosTrimestresHtml = UT && UT.linhas && UT.linhas.length ? `<div class="card" style="margin-bottom:10px">
        <div class="destaque">Últimos 4 trimestres (TTM)</div>
        <div class="lista-v num" style="margin-top:10px">
          ${UT.linhas.map(l => `<div style="opacity:.7">${l.label}<b>${din(l.valor)}</b></div>`).join('')}
          <div style="border-top:1px solid var(--borda); margin-top:4px; padding-top:8px"><strong style="display:flex; justify-content:space-between; width:100%; font-weight:900 !important; font-size:17px; color:#fff !important">Total TTM<span>${din(UT.total)}</span></strong></div>
        </div>
      </div>` : '';
      // texto completo da projeção (consenso/variação/base recalculada/dividendo) - usado só quando
      // NÃO há guidance oficial (consenso do Yahoo, caso `!G`, ver #g-nota-proj); com guidance
      // oficial, o resumoGuidance (2 linhas) já basta - sem botão nem conta por extenso (ver acima).
      const textoProjecaoCompleto = anoProj ? `${tem(proj) ? `Projeção ${anoProj}: ${consenso}${tem(varProj) ? `; ${sinal(varProj, 0)} sobre ${anos.length ? anos[anos.length - 1].ano : ''}${G && G.porLpa ? ' (o guidance é LPA ajustado; o ano anterior é o LPA contábil do Yahoo, bases diferentes)' : ''}` : ''}.${divG}${baseG} Não entra na média.${G ? ' O guidance oficial substitui o consenso dos analistas do Yahoo.' : ''}` : `Sem estimativa no Yahoo para ${anoProj}.`}` : '';
      el.innerHTML = `<h2>Lucro por ação <small>últimos 3 anos${anoProj ? ` + projeção ${anoProj}` : ''}</small></h2>
        ${avisoAnualHtml}
        ${ultimosTrimestresHtml}
        <div class="card">${G ? `<div style="margin-bottom:10px">
          <span class="selo ok">GUIDANCE OFICIAL · ${G.data}</span>
          ${resumoGuidance.length ? `<div class="nota num" style="margin-top:6px">${resumoGuidance.join('<br>')}</div>` : ''}
          </div>` : ''}
          <div class="destaque" style="${rg.status === 'recorrente' ? 'color:var(--vermelho)' : ''}">${destaque}</div>
          ${linhasLongas ? `<div class="lista-v num" style="margin-top:10px">${linhasLongas}</div>` : ''}
          <div class="nota" id="g-nota"></div>${!G ? `<div class="nota" id="g-nota-proj" style="margin-top:4px"></div>` : ''}</div>${outlookHtml}`;
      el.querySelector('#g-nota').textContent = nota;
      if (!G) { const gp = el.querySelector('#g-nota-proj'); if (gp) gp.textContent = textoProjecaoCompleto; }
    } else if (modo === 'lynch') {
      const L = d.lynch, F = L.futuro, pc = x => tem(x) ? `${sinal(x, 1)} ao ano` : 'Sem dado';
      // crescimento acima de 100% ao ano vem de base quase zero: mostra quantas vezes multiplicou
      const cresc = (x, anos) => !tem(x) ? 'Sem dado' : x > 100 && anos ? `${f(Math.pow(1 + x / 100, anos), 1)}x no período` : pc(x);
      const mini = (r, val) => `<div class="ind"><span class="rot">${r}</span><span class="v num" style="font-size:18px">${val}</span></div>`;
      const rg = d.regra, anos = d.lpaAnos;
      const lpas = anos.map(a => `<div>${a.ano}<b style="color:${a.lpa < 0 ? 'var(--vermelho)' : 'inherit'}">${din(a.lpa)}</b></div>`).join('');
      const media = rg.status === 'ok' ? `<div>Média de ${anos.length} ${anos.length === 1 ? 'ano' : 'anos'}<b>${din(rg.media)}</b></div>`
        : rg.status === 'excluido' ? `<div>Média (ano de prejuízo excluído)<b>${din(rg.media)}</b></div>` : '';
      const fut = (titulo, valor, base, chave) => `<div class="fut"><div class="duas"><span>${titulo}${ex(chave)}</span><b class="num">${valor}</b></div><div class="nota">Base: ${base}</div></div>`;
      const semEstimativa = !tem(F.lucroLongo) && !tem(F.receitaProx) && !tem(F.lpaEsteAno);
      // PEG realizado: só dado oficial (P/L contábil ÷ crescimento do LPA anual da SEC/CVM)
      const P = L.pegRealizado || {}, avisosP = P.avisos || [];
      // cor do PEG (pedido do usuário, 16/12/2026): referência do Lynch, só a cor, sem texto de juízo -
      // abaixo de 1 verde, acima de 1 vermelho, exatamente 1 neutro
      const corPeg = x => !tem(x) ? 'inherit' : x < 1 ? 'var(--verde)' : x > 1 ? 'var(--vermelho)' : 'inherit';
      // Passado: com a série do PEG, mostra TODOS os anos usados na conta (desde o 1º da janela)
      const serieP = P.serie || [];
      const anosPeg = serieP.map(a => `<div>${a.ano}${a.excluido ? ' <span class="nota">(prejuízo, fora da conta)</span>' : a.guidance ? ' <span class="nota">(guidance oficial)</span>' : ''}<b style="color:${a.lpa < 0 ? 'var(--vermelho)' : 'inherit'}">${din(a.lpa)}</b></div>`).join('');
      const ultimos3 = anos.length ? `${anos[0].ano} a ${anos[anos.length - 1].ano}` : '';
      const mediaP = rg.status === 'ok' ? `<div>Média dos últimos ${anos.length} anos (${ultimos3})<b>${din(rg.media)}</b></div>`
        : rg.status === 'excluido' ? `<div>Média dos últimos 3 anos (prejuízo excluído)<b>${din(rg.media)}</b></div>` : '';
      const vezesP = tem(P.lpaIni) && tem(P.lpaFim) && P.lpaIni > 0 ? P.lpaFim / P.lpaIni : null;
      const lucroP = tem(P.anoIni) && tem(vezesP) ? `<div>Lucro (${P.anoIni} → ${P.anoFim})<b>${f(vezesP, 1)}x no período${tem(P.crescimento) ? ` · ${sinal(P.crescimento, 1)} ao ano` : ''}</b></div>` : '';
      // PEG futuro do próximo trimestre: guidance oficial GAAP x mesmo trimestre do ano anterior (SEC)
      const T = L.pegFuturoTri || {};
      const pegTriHtml = `<div class="card" style="margin-top:10px">
          <div class="cab"><span class="rot">PEG futuro (próximo trimestre)</span>${tem(T.peg) ? '' : '<span class="st neutro">Sem PEG</span>'}</div>
          <div class="num" style="font-size:26px;font-weight:700;margin:6px 0 2px;color:${corPeg(T.peg)}">${tem(T.peg) ? f(T.peg) : '—'}</div>
          <div class="nota num">${tem(T.peg) ? `PEG = P/L ${f(d.pl)} ÷ crescimento do lucro ${f(T.crescimento, 1)}% = ${f(T.peg)}` : 'PEG futuro = P/L contábil dividido pelo crescimento do lucro por ação previsto pela empresa para o próximo trimestre, contra o mesmo trimestre do ano anterior'}</div>
          ${tem(T.lpaGuia) && tem(T.lpaAnoAntes) ? `<div class="lista-v num" style="margin-top:8px">
            <div>${T.periodo || 'Próximo trimestre'} · guidance oficial (GAAP)<b>${din(T.lpaGuia)}</b></div>
            <div>Mesmo trimestre, ano anterior (${T.fimAnoAntes})<b style="white-space:nowrap">${din(T.lpaAnoAntes)}</b></div>
            <div>Crescimento<b>${tem(T.crescimento) ? sinal(T.crescimento, 1) : 'Sem dado'}</b></div></div>` : ''}
          ${tem(T.lpaGuia) ? `<div class="nota">Guidance: ${T.fonteGuia}${T.dataGuia && !T.fonteGuia.includes(T.dataGuia) ? ` (${T.dataGuia})` : ''}, faixa ${din(T.lpaGuiaMin)} a ${din(T.lpaGuiaMax)}, ponto médio${T.fonteAnoAntes ? ` · Ano anterior: ${T.fonteAnoAntes}` : ''}</div>` : ''}
          ${T.motivo ? `<div class="destaque">${T.motivo}</div>` : ''}
          <div class="nota" style="margin-top:6px">Compara 1 trimestre com o mesmo trimestre 12 meses antes, sem anualizar. É previsão da empresa: se ela não entregar, o número muda.</div>
        </div>`;
      const periodoP = tem(P.anoIni) ? `Anos fiscais ${P.anoIni} → ${P.anoFim}${P.comGuidance ? ' (guidance oficial)' : ''} (${P.anos} ${P.anos === 1 ? 'ano' : 'anos'}) · LPA ${din(P.lpaIni)} → ${din(P.lpaFim)}` : '';
      // guidance oficial contábil do próximo ano (quando entra) ou o motivo de ter ficado fora
      const guiaP = P.guidance ? `${P.guidance.ano}: guidance oficial da empresa, ${P.guidance.tipo}, LPA ${din(P.guidance.lpa)} · ${P.guidance.fonte}`
        : P.guidanceMotivo || '';
      el.innerHTML = `<h2>Crescimento <small>passado x futuro</small></h2>
        <div class="grade2">
          ${mini('P/L', tem(d.pl) ? f(d.pl) : '—')}${mini('PEG (lucro realizado)', tem(P.peg) ? `<span style="color:${corPeg(P.peg)}">${f(P.peg)}</span>` : '—')}
          ${mini('Receita no trimestre', tem(L.receitaTrimestre) ? sinal(L.receitaTrimestre, 1) : '—')}${mini('Lucro no trimestre', tem(L.lucroTrimestre) ? sinal(L.lucroTrimestre, 1) : '—')}
        </div>
        <div class="nota" style="margin:6px 2px 12px">Trimestre mais recente contra o mesmo trimestre do ano anterior.</div>
        <div class="pilha">
          <div class="card"><span class="rot">Passado</span><div class="nota">${anosPeg ? `Lucro por ação de cada ano fiscal, ${serieP[0].ano} a ${serieP[serieP.length - 1].ano} (os mesmos anos do PEG)` : 'Últimos 3 anos · lucro por ação de cada ano'}</div>
            ${anosPeg ? `<div class="lista-v num">${anosPeg}${mediaP}</div>` : lpas ? `<div class="lista-v num">${lpas}${media}</div>` : `<div class="nota" style="margin-top:8px">Sem dado</div>`}
            ${rg.status === 'excluido' ? '<div class="destaque">Ano de prejuízo excluído</div>' : ''}
            ${rg.status === 'recorrente' ? '<div class="destaque">Sem PEG: prejuízo em 2 ou mais dos últimos 3 anos</div>' : ''}
            <div class="lista-v num" style="margin-bottom:0">${lucroP || `<div>Lucro${L.passado.anosLucro ? ` (em ${L.passado.anosLucro} ${L.passado.anosLucro === 1 ? 'ano' : 'anos'})` : ''}<b>${cresc(L.passado.lucro, L.passado.anosLucro)}</b></div>`}<div>Receita${L.passado.anosReceita ? ` (em ${L.passado.anosReceita} ${L.passado.anosReceita === 1 ? 'ano' : 'anos'})` : ''}<b>${cresc(L.passado.receita, L.passado.anosReceita)}</b></div></div>
            ${[lucroP ? null : L.passado.lucro, L.passado.receita].some(x => tem(x) && x > 100) ? '<div class="nota" style="margin-top:8px">Base inicial muito baixa: o valor multiplicou no período, e o crescimento ao ano não serve para comparar.</div>' : ''}
          </div>
          <div class="card"><span class="rot">Futuro</span><div class="nota">O que o Yahoo fornece de estimativa</div>
            ${semEstimativa ? '<div class="destaque">Sem estimativa no Yahoo para este ativo</div>' : ''}
            ${fut('Lucro - Longo prazo', tem(F.lucroLongo) ? `${sinal(F.lucroLongo, 1)} ao ano` : 'Sem dado', 'Estimativa longo prazo Yahoo', 'lucroLongo')}
            ${fut('Receita - Próximo ano fiscal', tem(F.receitaProx) ? sinal(F.receitaProx, 1) : 'Sem dado', `Próximo ano fiscal Yahoo${tem(F.analistasReceita) ? ` · ${f(F.analistasReceita, 0)} analistas` : ''}`, 'receitaProx')}
            ${fut('Lucro - Este ano', tem(F.lpaEsteAno) ? `LPA ${d.guidance ? 'do guidance' : 'estimado'} ${din(F.lpaEsteAno)}` : 'Sem dado', d.guidance ? `Guidance oficial · ${d.guidance.fonte} · ${d.guidance.data}` : `Estimativa ano atual Yahoo${tem(F.analistas) ? ` · ${f(F.analistas, 0)} analistas` : ''}${tem(F.lpaBaixa) && tem(F.lpaAlta) ? ` · de ${din(F.lpaBaixa)} a ${din(F.lpaAlta)}` : ''}`, 'lpaEsteAno')}
          </div>
        </div>
        <div class="card" style="margin-top:10px">
          <div class="cab"><span class="rot">PEG (lucro realizado)</span>${tem(P.peg) ? '' : '<span class="st neutro">Sem PEG</span>'}</div>
          <div class="num" style="font-size:26px;font-weight:700;margin:6px 0 2px;color:${corPeg(P.peg)}">${tem(P.peg) ? f(P.peg) : '—'}</div>
          <div class="nota num">${tem(P.peg) ? `PEG = P/L ${f(d.pl)} ÷ crescimento do lucro ${f(P.crescimento, 1)}% ao ano = ${f(P.peg)}` : 'PEG = P/L contábil dividido pelo crescimento ao ano do lucro por ação já realizado'}</div>
          ${tem(P.crescimento) && tem(P.lpaIni) && tem(P.lpaFim) && P.anos ? `<div class="nota num">Crescimento ao ano = (LPA ${din(P.lpaFim)} ÷ LPA ${din(P.lpaIni)}) elevado a 1/${P.anos} − 1 = ${f(P.crescimento, 1)}%: a taxa constante que leva o lucro por ação de ${P.anoIni} até ${P.anoFim}</div>` : ''}
          ${periodoP ? `<div class="nota num">${periodoP}</div>` : ''}
          ${guiaP ? `<div class="nota">${guiaP}</div>` : ''}
          ${P.fonteCrescimento ? `<div class="nota">Crescimento: ${P.fonteCrescimento}${P.fontePL ? ` · P/L: ${P.fontePL}` : ''}</div>` : ''}
          ${avisosP.length ? `<div class="aviso" style="margin-top:8px"><b>Lucro cíclico:</b> ${avisosP.join('; ')}. PEG de empresa cíclica engana: lucro alto no pico deixa o PEG baixo.</div>` : ''}
          ${!tem(P.peg) && P.motivo ? `<div class="destaque">${P.motivo}</div>` : ''}
        </div>
        ${pegTriHtml}
        <div class="aviso" style="margin-top:10px">PEG usa só lucro já realizado, de fonte oficial. Crescimento passado não garante crescimento futuro.</div>${outlookHtml}`;
    } else {
      const sm = d.simons, mx = sm.maximo || 5, bolas = Array.from({ length: mx }, (_, k) => `<i class="${k < sm.nivel ? 'on' : ''}"></i>`).join('');
      const dias = `${sm.dias} ${sm.dias === 1 ? 'dia' : 'dias'}`;
      // régua visual (mesmo padrão das outras barras): nomes em cima, valores dos limites, bola com o valor embaixo
      const barra = ({ ini, fim, segs, marcas = [], bola, rotBola, extra = '' }) => {
        const pos = v => Math.max(0, Math.min(100, (v - ini) / (fim - ini) * 100));
        let ant = ini; const cols = segs.map(g => { const w = pos(g.ate) - pos(ant); ant = g.ate; return w; });
        let acc = 0; const grad = segs.map((g, k) => { const a0 = acc; acc += cols[k]; return `${g.cor} ${a0}% ${acc}%`; }).join(',');
        return `<div class="zonas-rot" style="grid-template-columns:${cols.map(w => `${Math.max(w, 0.01)}fr`).join(' ')}">${segs.map(g => `<span style="color:${g.corTxt || g.cor}"><b>${g.nome}</b></span>`).join('')}</div>
          <div class="marca-cima limites num">${marcas.map((m, k) => `<span class="${k === 0 && m.v === ini ? 'esq' : k === marcas.length - 1 && m.v === fim ? 'dir' : ''}" style="${(k === 0 && m.v === ini) || (k === marcas.length - 1 && m.v === fim) ? '' : `left:${pos(m.v)}%`};${m.cor ? `color:${m.cor}` : ''}">${m.t}</span>`).join('')}</div>
          <div class="regua" style="background:linear-gradient(90deg,${grad});margin-top:4px">${segs.slice(0, -1).map(g => `<span class="traco" style="left:${pos(g.ate)}%"></span>`).join('')}${extra.replace(/POS\((.+?)\)/g, (_, v) => pos(+v))}${tem(bola) ? `<span class="bola" style="left:${pos(bola)}%"></span>` : ''}</div>
          ${tem(bola) ? `<div class="marca-baixo so-valor num"><span style="${ancora(pos(bola))}">${rotBola}</span></div>` : ''}`;
      };
      const nomeClasse = { OPORTUNIDADE: 'Oportunidade', NEUTRO: 'Neutro', CARO: 'Caro' }[sm.classe] || '—';
      const corClasse = { OPORTUNIDADE: 'var(--verde)', CARO: 'var(--vermelho)' }[sm.classe] || 'var(--texto)';
      const tendTxt = !tem(sm.mm200Incl) ? '' : `Média 200d ${sm.mm200Incl > 1 ? 'subindo' : sm.mm200Incl < -1 ? 'caindo' : 'de lado'} (${sinal(sm.mm200Incl, 1)} em 3 meses); preço ${sinal(sm.distMM200, 1)} da média.`;
      // 2. classificação na faixa de 52 semanas, com a MM200 marcada
      // barra da classificação, só pela MM200: bem abaixo (< -10%), oportunidade (-10% a +5%), neutra (+5% a +15%), cara (+15%+)
      const temFaixa = [sm.min52, sm.max52, sm.oportunidadeAte, sm.caraAcima].every(tem) && sm.max52 > sm.min52;
      const bA = tem(sm.bemAbaixoAte) ? sm.bemAbaixoAte : null;
      const ini2 = temFaixa ? Math.min(sm.min52, (bA || sm.oportunidadeAte) * 0.95, d.preco) : 0;
      const fim2 = temFaixa ? Math.max(sm.max52, sm.caraAcima * 1.05, d.preco) : 1, amp2 = fim2 - ini2;
      const limites2 = [bA, sm.oportunidadeAte, sm.caraAcima].filter(tem);
      const marcas2 = [{ v: ini2, t: f(ini2), ponta: 1 }, ...limites2.map(v => ({ v, t: f(v) })), { v: fim2, t: f(fim2), ponta: 1 }]
        .filter(m => !m.ponta || Math.min(...limites2.map(l => Math.abs(m.v - l))) / amp2 > 0.12);
      const cartao2 = !temFaixa ? '<div class="nota">Sem faixa de 52 semanas.</div>' : barra({
        ini: ini2, fim: fim2, bola: d.preco, rotBola: `Hoje ${f(d.preco)}`,
        segs: [...(bA ? [{ ate: bA, cor: '#3b6fd8', corTxt: '#7aa2f7', nome: 'Bem abaixo' }] : []),
          { ate: sm.oportunidadeAte, cor: 'var(--verde)', nome: 'Oportunidade' }, { ate: sm.caraAcima, cor: 'var(--ardosia)', corTxt: '#aab4c6', nome: 'Neutra' }, { ate: fim2, cor: 'var(--ambar)', nome: 'Cara' }],
        marcas: marcas2,
        // rótulo da MM200 embaixo; se ficar perto do "Hoje", desce uma linha para não sobrepor
        extra: tem(sm.mm200) ? `<span class="traco mm" style="left:POS(${sm.mm200})%"></span><span class="mm-rot" style="left:POS(${sm.mm200})%;${Math.abs(sm.mm200 - d.preco) / amp2 < 0.25 ? 'top:38px' : ''}">MM200 ${f(sm.mm200)}</span>` : '' });
      const mmPerto = tem(sm.mm200) && temFaixa && Math.abs(sm.mm200 - d.preco) / amp2 < 0.25;
      // 3. dias de queda: régua de 0 a 10 com as partes da entrada
      const foraOp = sm.classe !== 'OPORTUNIDADE';
      const segsBase = sm.conservador
        ? [{ ate: 4, cor: 'var(--ardosia)', corTxt: '#aab4c6', nome: 'Observa' }, { ate: 7, cor: '#2fbf8a66', corTxt: 'var(--verde)', nome: '1/3' }, { ate: 10, cor: '#2fbf8aaa', corTxt: 'var(--verde)', nome: '2/3' }]
        : [{ ate: 2, cor: 'var(--ardosia)', corTxt: '#aab4c6', nome: 'Observa' }, { ate: 4, cor: '#2fbf8a55', corTxt: 'var(--verde)', nome: '1/3' }, { ate: 7, cor: '#2fbf8a99', corTxt: 'var(--verde)', nome: '2/3' }, { ate: 10, cor: 'var(--verde)', nome: '3/3' }];
      // fora da oportunidade a régua continua com as partes, mas apagada: mostra o que valeria se fosse oportunidade
      const segsDias = foraOp ? segsBase.map(g => ({ ...g, cor: '#3a4558', corTxt: 'var(--fraco)' })) : segsBase;
      const marcasDias = [0, ...segsDias.slice(0, -1).map(g => g.ate), 10].map(v => ({ v, t: v === 10 ? '10+ dias' : v === 0 ? '0 dia' : `${v} dias` }));
      const cartao3 = barra({ ini: 0, fim: 10, segs: segsDias, marcas: marcasDias, bola: Math.min(sm.dias, 10), rotBola: sm.dias ? `Hoje: ${dias} de queda (${sinal(sm.queda)})` : 'Hoje: sem queda' });
      // histórico: quantas vezes subiu e caiu no dia seguinte (sem porcentagem solta)
      const maxV = Math.max(1, ...(sm.historico || []).map(h => h.vezes));
      // "melhor" vem do cálculo: 30+ casos, 8+ pontos acima da média geral e 5+ acima da segunda melhor
      const M = sm.melhor || {}, melhor = M.dias ? (sm.historico || []).find(h => h.dias === M.dias) : null;
      const linhasHist = (sm.historico || []).map(h => {
        const caiu = h.vezes - h.altas, wS = h.altas / maxV * 100, wC = caiu / maxV * 100, atual = h.dias === Math.min(sm.dias, mx), top = melhor && h.dias === melhor.dias;
        return `<div class="hist-l${atual ? ' atual' : ''}${top ? ' melhor' : ''}"><span class="n">${h.dias}${h.dias === mx ? '+' : ''} ${h.dias === 1 ? 'dia' : 'dias'}${atual ? '<em class="tag-h hoje">hoje</em>' : ''}${top ? '<em class="selo-melhor">★ MELHOR</em>' : ''}</span>
          <span class="t">${h.vezes ? `<i class="s" style="width:${wS}%"></i><i class="c" style="width:${wC}%"></i>` : ''}</span>
          <span class="v num">${h.vezes ? `<b class="vs">${h.altas}</b> / <b class="vc">${caiu}</b>` : 'nenhum caso'}</span></div>`;
      }).join('');
      // régua fixa: mesma barra, de 1 a 5+ dias
      const RG = [[1, 51, 'Nada', 'var(--ardosia)', '#aab4c6'], [2, 54, 'Observa', '#f2c94c66', 'var(--ambar)'], [3, 58, 'Pequeno', '#2fbf8a55', 'var(--verde)'], [4, 61, 'Médio', '#2fbf8a99', 'var(--verde)'], [5, 64, 'Maior', 'var(--verde)', 'var(--verde)']];
      const cartaoRegua = barra({ ini: 0.5, fim: 5.5, segs: RG.map(([n, , nome, cor, corTxt]) => ({ ate: n + 0.5, cor, corTxt, nome })),
        marcas: RG.map(([n, p]) => ({ v: n, t: `${n}${n === 5 ? '+' : ''}d · ${p}%` })), bola: sm.nivel ? Math.min(sm.nivel, 5) : null, rotBola: dias });
      el.innerHTML = `<h2>Movimento curto <small>MM200 → oportunidade → dias</small></h2>
        <div class="card"><span class="rot">1-2. Média de 200 dias e classificação</span>
          <div class="duas" style="margin:8px 0 2px"><span class="esq">Classificação</span><span class="dir" style="color:${sm.subzona === 'Bem abaixo da MM200' ? '#7aa2f7' : corClasse}">${sm.subzona === 'Bem abaixo da MM200' ? 'Bem abaixo da MM200' : nomeClasse}${sm.conservador ? ' · conservador' : ''}</span></div>
          ${cartao2}
          <div class="nota" style="margin-top:${mmPerto ? 20 : 2}px">${tendTxt} Faixa de 52 semanas (30/70): Oportunidade = zona verde (até ${din(sm.oportunidadeAte)}) e preço até +5% da MM200. Caro = zona amarela (acima de ${din(sm.caraAcima)}) ou +15% ou mais acima da MM200. O resto é Neutro.${sm.conservador ? ' Conservador: abaixo da MM200 com a média caindo.' : ''}</div></div>
        <div class="card" style="margin-top:8px"><span class="rot">3. Dias de queda (momento da entrada)</span>
          <div class="duas" style="margin:8px 0 2px"><span class="esq">Entrada hoje</span><span class="dir">${sm.entrada}</span></div>
          <div class="nota" style="margin:0 0 4px">${foraOp ? `Régua apagada: a classificação é ${nomeClasse}, então os dias de queda não abrem compra. As partes mostram como seria numa oportunidade.` : `Quanto comprar conforme os dias de queda${sm.conservador ? ' (modo conservador)' : ''}.`}</div>
          ${cartao3}
          <div class="nota" style="margin-top:2px">${sm.dias ? `Topo ${din(sm.topo)} em ${sm.topoData}${sm.altas ? `, ${sm.altas} ${sm.altas === 1 ? 'alta' : 'altas'} no meio` : ''}. ` : ''}${sm.entradaDetalhe}. ${sm.classe === 'OPORTUNIDADE' ? (sm.conservador ? 'A última parte só com o preço acima da MM200 ou a média parando de cair.' : 'O 5º dia sozinho nunca manda a compra toda.') : ''}</div></div>
        <div class="card" style="margin-top:8px"><span class="rot">O que aconteceu no dia seguinte · desde ${sm.histDesde}</span>
          ${(() => { const h = (sm.historico || []).find(x => x.dias === Math.min(sm.dias, mx)); return h && h.vezes ? `<p class="destaque" style="margin:8px 0 10px;font-size:14px">Nos últimos 5 anos, a ${d.ticker} chegou a ${h.dias}${h.dias === mx ? ' ou mais' : ''} ${h.dias === 1 ? 'dia' : 'dias'} de queda <b>${h.vezes} vezes</b>. No pregão seguinte, <b style="color:var(--verde)">subiu em ${h.altas}</b> e <b style="color:var(--vermelho)">caiu em ${h.vezes - h.altas}</b>.</p>` : ''; })()}
          ${melhor ? `<p class="nota" style="margin:-4px 0 10px"><b style="color:var(--texto)">★ Melhor resultado no período:</b> ${melhor.dias}${melhor.dias === mx ? ' ou mais' : ''} ${melhor.dias === 1 ? 'dia' : 'dias'} de queda. Subiu no dia seguinte em ${melhor.altas} de ${melhor.vezes} vezes (${f(M.pct, 0)}%, contra ${f(M.media, 0)}% na média de todas as linhas)${melhor.dias === Math.min(sm.dias, mx) ? '. É a situação de hoje' : ''}.</p>`
            : M.motivo === 'ruido' ? (() => {
                const dd = n => `${n}${n === mx ? '+' : ''} ${n === 1 ? 'dia' : 'dias'}`;
                const porque = [M.falhaMedia ? `fica só ${f(M.topPct - M.media, 0)} pontos acima da média geral (${f(M.media, 0)}%; precisa de 8)` : '',
                  M.falhaSegundo ? `fica só ${f(M.topPct - M.segundo, 0)} pontos acima do segundo, ${dd(M.segundoDias)} com ${f(M.segundo, 0)}% (precisa de 5)` : ''].filter(Boolean).join(' e ');
                return `<p class="nota" style="margin:-4px 0 10px"><b style="color:var(--texto)">Nenhum padrão forte.</b> O maior resultado, ${dd(M.topDias)} com ${f(M.topPct, 0)}% de alta no dia seguinte, ${porque}. Diferença dentro do ruído.</p>`; })()
            : `<p class="nota" style="margin:-4px 0 10px">Poucos casos para apontar um padrão.</p>`}
          <div class="hist-l cab"><span class="n">Dias de queda</span><span class="t-cab"><i style="--c:var(--verde)">subiu</i><i style="--c:var(--vermelho)">caiu</i></span><span class="v">subiu / caiu</span></div>
          <div class="hist">${linhasHist}</div>
          <div class="nota" style="margin-top:6px">Cada linha: quantas vezes a ação chegou àquele número de dias de queda e, no pregão seguinte, quantas vezes subiu (verde) e caiu (vermelho). Barra maior = mais casos. Contorno azul = hoje. ★ MELHOR só aparece com 30+ casos, 8+ pontos acima da média geral e 5+ pontos acima da segunda melhor.</div></div>
        <div class="card" style="margin-top:8px"><span class="rot">Régua fixa (igual para qualquer ação)</span>
          ${cartaoRegua}</div>
        <div style="margin-top:10px"><span class="selo sem">${sm.selo}</span></div>
        <p class="nota" style="margin:10px 2px 0">Os dias contam desde o maior fechamento dos últimos ${sm.pregoes} pregões, desde que o último pregão tenha sido de queda. Uma alta no meio não quebra a contagem enquanto o preço não passar do topo. O histórico usa a mesma regra nos últimos 5 anos da ação; cada queda conta uma vez em cada linha (a de 10 ou mais só no dia em que chega a 10). Com menos de 20 casos, a porcentagem é pouco confiável. A régua fixa é igual para qualquer ação e ainda não foi testada.</p>${outlookHtml}`;
    }
    if (OT) { const oz = el.querySelector('#ot-fonte'); if (oz) { oz.textContent = OT.fonte; oz.href = OT.url || ''; } }
  }
