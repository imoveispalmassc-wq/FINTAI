/* Tela de detalhes da ação. Lê tudo de um único pacote de dados (montado em tela/dados.py):
   nenhum número é digitado aqui. Dado ausente vira "Dados indisponíveis". */

const INDISP = 'Dados indisponíveis';

const tem = v => v !== null && v !== undefined && Number.isFinite(v);
const numero = (v, casas = 2) => tem(v) ? v.toLocaleString('pt-BR', { minimumFractionDigits: casas, maximumFractionDigits: casas }) : '—';
const sinal = (v, casas = 2) => {      // sem sinal quando arredonda para zero: "-0%" não existe
  if (!tem(v)) return '—';
  const t = numero(Math.abs(v), casas);
  return `${/[1-9]/.test(t) ? (v > 0 ? '+' : '-') : ''}${t}%`;
};
const ret = v => sinal(v, tem(v) && Math.abs(v) >= 100 ? 0 : 1);
const seta = v => (v >= 0 ? '▲' : '▼');
const cor = v => (v >= 0 ? 'var(--verde)' : 'var(--vermelho)');
const posicao = (v, min, max) => max <= min ? 50 : Math.max(0, Math.min(100, (v - min) / (max - min) * 100));
// afasta rótulos que ficariam colados/sobrepostos numa régua 0-100% (ex. ativo perto da mínima de
// 52 semanas, com a zona de oportunidade muito estreita, ou rótulos largos de ativos com preço na
// casa dos milhares): só move o texto, não o traço da zona. `folgas` é a distância mínima que CADA
// ponto precisa do vizinho (ex. metade da largura do próprio rótulo, se ele for centralizado) -
// não um valor fixo igual pra todos, já que rótulos mais largos (ex. "1.999,96") precisam de mais
// espaço do que rótulos curtos (ex. "14,65"). `folgaEsq`/`folgaDir` são a folga extra precisada só
// nas pontas (0%/100%), pelos rótulos fixos da borda (ex. mínima/máxima da régua).
const afastar = (posicoes, folgas, folgaEsq = 0, folgaDir = 0) => {
  const p = posicoes.slice();
  if (!p.length) return p;
  const g = folgas || posicoes.map(() => 8.5);   // sem folgas por rótulo: mantém o antigo padrão (17 ÷ 2)
  if (p[0] < folgaEsq + g[0]) p[0] = folgaEsq + g[0];
  for (let i = 1; i < p.length; i++) { const precisa = g[i - 1] + g[i]; if (p[i] - p[i - 1] < precisa) p[i] = p[i - 1] + precisa; }
  const ult = p.length - 1;
  if (p[ult] > 100 - folgaDir - g[ult]) p[ult] = 100 - folgaDir - g[ult];
  for (let i = p.length - 2; i >= 0; i--) { const precisa = g[i] + g[i + 1]; if (p[i + 1] - p[i] < precisa) p[i] = p[i + 1] - precisa; }
  return p;
};
// as 2 bolinhas (hoje cheia, 18px; 7 dias atrás vazada, 10px) nunca podem ficar tão perto a ponto de uma
// esconder a outra - afasta o mínimo necessário (raio de cada uma + respiro), só quando precisa
const afastarBolinhas = (largContainerPx, posHoje, pos7) => {
  if (pos7 === null || pos7 === undefined) return [posHoje, pos7];
  const pxParaPct = px => px / Math.max(largContainerPx, 100) * 100;
  const folgaHoje = pxParaPct(9 + 2), folga7 = pxParaPct(5 + 2);
  const pontos = [{ k: 'hoje', pos: posHoje, folga: folgaHoje }, { k: 'd7', pos: pos7, folga: folga7 }]
    .sort((a, b) => a.pos - b.pos);
  const ajust = afastar(pontos.map(x => x.pos), pontos.map(x => x.folga));
  const mapa = {}; pontos.forEach((x, i) => { mapa[x.k] = ajust[i]; });
  return [mapa.hoje, mapa.d7];
};
const p2 = n => String(n).padStart(2, '0');
const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
// os instantes chegam como horário local da bolsa gravado em UTC
const ROTULO_X = {
  hora: t => `${p2(t.getUTCHours())}:${p2(t.getUTCMinutes())}`,
  dia: t => `${p2(t.getUTCDate())}/${p2(t.getUTCMonth() + 1)}`,
  mes: t => `${MESES[t.getUTCMonth()]}/${String(t.getUTCFullYear()).slice(2)}`,
  ano: t => String(t.getUTCFullYear()),
};
function qtd(v) {
  if (!tem(v)) return null;
  for (const [lim, suf] of [[1e12, 'tri'], [1e9, 'bi'], [1e6, 'mi']]) if (Math.abs(v) >= lim) return `${numero(v / lim)} ${suf}`;
  return numero(v, 0);
}
function passoBonito(x) {
  const p = Math.pow(10, Math.floor(Math.log10(x))), m = x / p;
  return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p;
}

function montar(root, d) {
  const $ = id => root.querySelector('#' + id);
  const app = root.querySelector('.app');
  // moeda (05/12/2026, fix pro Nubank/ROXO34 - CLAUDE.md 2.1): `din`/FMT_PONTOS.bi usam a moeda
  // da COTAÇÃO (d.moeda) por padrão - certo pra 99% dos casos (ativo próprio, BDR cadastrado só
  // em R$). Um ponto/card vindo de biblioteca.json pode informar sua PRÓPRIA moeda (ex. BDR com
  // dado da matriz em US$) - aí usa essa, nunca mistura "R$ 1,09 bi" onde o valor real é em US$.
  const nomeAcao = d.apelido || d.ticker;      // Ásia: "Samsung" no lugar de 005930.KS
  // won, iene, NT$ e HK$ sem centavos a partir de 1.000, como na lista da Ásia (₩ 181.100)
  const asia = ['₩', '¥', 'NT$', 'HK$'].includes(d.moeda);
  const f = (v, casas = 2) => numero(v, asia && casas === 2 && Math.abs(v) >= 1000 ? 0 : casas);
  const din = (v, casas = 2, moeda) => tem(v) ? `${moeda || d.moeda}\u00a0${moeda ? numero(v, casas) : f(v, casas)}` : '—';      // espaço que não quebra: o cifrão nunca fica numa linha e o número na outra
  // bolinha de atualização: a cor vem pronta em A.bola (tela/dados.py, situacao_balanco), não da idade da gravação
  const bolaAtualizacao = (A, extra = '') => {
    if (!A || !A.em) return '';
    const bola = { verde: '🟢 ', amarela: '🟡 ', vermelha: '🔴 ' }[A.bola] || '';
    const aviso = { amarela: 'Um balanço novo pode já ter saído', vermelha: 'Balanço novo ainda não entrou na conta' }[A.bola];
    const [dia, hora] = A.em.split(' ');
    return `<div class="atualiz" title="Verde: o último balanço divulgado já está na conta. Amarelo: um balanço novo pode já ter saído. Vermelho: balanço novo ainda não entrou na conta.">${bola}Atualizado em ${dia} às ${hora}${A.tri ? `<br><span class="i">Contábil 12m até ${A.tri}${A.triData ? ` (${A.triData})` : ''}</span>` : ''}${aviso ? `<br><span class="i">${aviso}</span>` : ''}${extra}</div>`;
  };
  const limpar = [];
  const ex = chave => (d.exemplos && d.exemplos[chave] ? ' <span class="tag-proto">EXEMPLO</span>' : '');
  const FOLHAS = {};
  const fonte = `<p><b>Fonte:</b> ${d.fonte} · atualizado em ${d.atualizado}.</p>`;
  // Alerta bancário - BLOCO ÚNICO pra banco (05/12/2026, 3ª revisão, decisão travada do usuário:
  // "bloco único, sem duplicar") - o bloco DETALHADO (4 cards grandes) "Alerta - [Nome do Banco]"
  // mora só embaixo, tela/detalhe_fundo.js, lendo d.alertaBancario.cards (Inadimplência sempre em
  // 1º, Lucro/ROE/Dividendo embaixo). No TOPO (4ª revisão, mesmo dia - decisão travada: "não
  // copia o bloco detalhado pro topo"), banco ganha 1 card RESUMIDO (`resumoAlertaBancoHtml`
  // abaixo), no MESMO lugar #selo-fund-topo que o badge geral de qualquer ativo ocuparia - nunca
  // os 2 ao mesmo tempo (`topoAlertaHtml` escolhe 1 só). `seloFundamentosTopoHtml` continua
  // existindo pro badge GERAL (ativo comum, sem bloco de banco embaixo). As barras "Por que está
  // em alerta?" aqui (evolução, não alerta) continuam lendo d.alertaBancario.motivos, agora com a
  // Inadimplência como 4º bloco de evolução.
  const seloMotivosHtml = A => (A.motivos || []).map(m => `<div class="selo-fund-motivo">• ${m.linha}</div>`).join('');
  const seloFundamentosTopoHtml = () => {
    const A = d.alertaBancario;
    if (!A || !A.motivos || !A.motivos.length) return '';
    if (A.cards && A.cards.length) return '';   // banco: bloco "Alerta - [Nome]" ocupa este mesmo lugar
    const CLASSE = { 1: 'selo-fund-1', 2: 'selo-fund-2', 3: 'selo-fund-3' }[A.nivel] || 'selo-fund-2';
    const ICONE = A.nivel === 3 ? '⛔' : '⚠';
    const subHtml = A.subtexto ? `<span class="sub">${A.subtexto}</span>` : '';
    return `<div class="selo-fund-topo ${CLASSE}"><b>${ICONE} ${A.titulo}</b>${seloMotivosHtml(A)}${subHtml}</div>`;
  };
  // Card RESUMIDO de banco no topo (05/12/2026, 4ª revisão - decisão travada do usuário: não
  // copia o bloco detalhado de 4 cards grandes pro topo, "já está no topo porque você só copiou,
  // não criou o card"). O bloco detalhado continua só embaixo (tela/detalhe_fundo.js, "Alerta -
  // [Nome]"); aqui, igual o selo geral de qualquer ativo (mesmo elemento #selo-fund-topo, nunca
  // os 2 ao mesmo tempo - `topoAlertaHtml` escolhe 1 só): 1 card só, título/subtexto do Selo
  // (`A.titulo`/`A.subtexto`, mesmo texto de sempre - "Fundamentos em alerta"/"Preço baixo não
  // significa barato." no nível 2), 1 bullet por motivo (`resumoLinha` - já traz o valor real
  // quando existe, "Inadimplência em alta (4,60%)"/"ROE em queda (11,7%)"), cor ÚNICA da escada
  // (`cards[0].cor` - mesma cor de `_cor_escada`, igual o bloco detalhado de baixo,
  // nunca o nível do Selo - evita a mesma inconsistência já corrigida nos cards de baixo).
  // Reusa as classes .selo-fund-1/2/3 do badge geral (mesmas cores). Ícone sempre ⚠ (pedido do
  // usuário - não troca pra ⛔ no nível vermelho, diferente do badge geral). Regra travada
  // (CLAUDE.md 5.4): só aparece nos modos Conservador/Crescimento, some no Quantitativo -
  // decidido em `topoAlertaHtml` (recalculado a cada troca de modo, dentro de `renderModo()`).
  const CLASSE_ESCADA = { amarelo: 'selo-fund-1', laranja: 'selo-fund-2', vermelho: 'selo-fund-3' };
  let entendaAberto = false;
  // banco com boa parte do lucro vinda de imposto a favor (d.impostoBanco): uma linha com valor e %, e a explicação em "Entenda"
  const impostoBancoHtml = () => !d.impostoBanco ? '' : `<div class="saude-item atencao"><i>⚠</i><span>${d.impostoBanco.nome}</span><em>${d.impostoBanco.texto}</em></div>`;
  // Inadimplência que não está em alta aparece, mas fora do alerta (30/12/2026, pedido do usuário: no ITUB4 pareciam 2 alertas).
  // Título e bolinha diziam a mesma coisa: o item do título não se repete embaixo
  const foraDoAlerta = m => m.chave === 'inadimplencia' && !m.emAlerta;
  const resumoAlertaBancoHtml = A => {
    const I = d.impostoBanco;
    if (!A.titulo && !I) return '';   // sem fundamento em alerta E sem Inadimplência real: nada a mostrar
    const cor = A.cards[0] && A.cards[0].cor;
    const CLASSE = cor && CLASSE_ESCADA[cor] ? ` ${CLASSE_ESCADA[cor]}` : '';   // Inadimplência sem
    // fundamento em alerta: card neutro, sem classe de escada (mesmo tratamento do card "sem dado"
    // do bloco detalhado - nunca inventa uma cor que a escada não prevê pra 0 de 3).
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const icone = m => foraDoAlerta(m) ? (m.comparavel ? '✓' : '•') : '⚠';
    const bullets = (A.motivos || []).filter(m => m.resumoLinha && !(A.titulo || '').endsWith(m.resumoLinha)).map(m => `<div class="selo-fund-motivo${foraDoAlerta(m) ? ' fora' : ''}">${icone(m)} ${esc(m.resumoLinha)}</div>`).join('');
    const calmo = A.titulo && !A.nivel && (A.motivos || [])[0];
    const subHtml = A.subtexto ? `<span class="sub">${esc(A.subtexto)}</span>` : '';
    const entenda = !I ? '' : `<details class="entenda"${entendaAberto ? ' open' : ''}><summary>Entenda</summary><div class="aviso aviso-lucro">${I.explica} <a href="${I.url}" target="_blank" rel="noopener">${I.fonte}</a></div>${I.origem ? `<div class="aviso aviso-lucro">${I.origem.texto} <a href="${I.origem.link}" target="_blank" rel="noopener">${I.origem.fonte}, página ${I.origem.pagina}</a></div>` : ''}<span class="sub">${I.nota}</span></details>`;
    return `<div class="selo-fund-topo${CLASSE}"><b>${calmo ? icone(calmo) : '⚠'} ${esc(A.titulo || 'Atenção: parte do lucro é imposto a favor')}</b>${bullets}${subHtml}${impostoBancoHtml()}${entenda}</div>`;
  };
  const ICONE_SAUDE = { ok: '✓', queda: '↓', info: '•', neutro: '–', sem: '?', atencao: '⚠' };
  // ganho que não se repete dentro do lucro (utils/avisos_lucro.json): explicação e fonte de cada linha "⚠" do quadro
  const avisosLucroHtml = () => (d.avisosLucro || []).map(a => `<div class="aviso aviso-lucro">${a.texto} <a href="${a.link}" target="_blank" rel="noopener">${a.fonte}, página ${a.pagina}</a></div>`).join('');
  const saudeHtml = S => {
    const CLASSE = S.nivel ? `selo-fund-${S.nivel}` : '';
    // só o essencial à vista (29/12/2026, pedido do usuário, "lembre do leigo"): sem dado, contas e fontes ficam em "Entenda"
    const semDado = S.itens.filter(i => i.estado === 'sem').map(i => i.nome);
    const linhas = S.itens.filter(i => i.estado !== 'sem').map(i => `<div class="saude-item ${i.estado}"><i>${ICONE_SAUDE[i.estado]}</i><span>${i.nome}</span><em>${i.texto}</em></div>`).join('');
    const mais = avisosLucroHtml() + [d.plLimpo && d.plLimpo.semImposto ? 'Valor e % do quadro: aproximados, já sem o imposto.' : '', ...(S.fontes || []),
      semDado.length ? `Sem dado: ${semDado.join(', ')}.` : ''].filter(Boolean).map(x => `<span class="sub">${x}</span>`).join('');
    return `<div class="selo-fund-topo saude ${CLASSE}"><b>${S.nivel ? '⚠ ' : ''}${S.titulo}</b>${linhas}${mais ? `<details class="entenda"${entendaAberto ? ' open' : ''}><summary>Entenda</summary>${mais}</details>` : ''}</div>`;
  };
  // etapa do funil do Estudo (tela/estudo.py etapas): a regra da aba aberta, atendida ou não, e o motivo. Só fato, nunca sinal
  const etapaHtml = () => {
    const E = (d.etapas || {})[modo];
    if (!E) return '';
    const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
    const R = { sim: '✓ Atendida', ressalva: '✓ Atendida com ressalva', nao: '✕ Não atendida', sem: '? Sem dado' }[E.estado];
    return `<div class="etapa ${E.n ? E.estado : 'sem'}"><div class="etapa-t"><b>${E.n ? `Etapa ${E.n} de 3 · ` : ''}${E.modulo}</b><em>${E.n ? R : 'Só informa'}</em></div>
      <div>${esc(E.motivo)}.</div>${E.parou ? `<small>${esc(E.parou)}</small>` : ''}</div>`;
  };
  // prejuízo: sempre no topo, nas 3 abas e para qualquer empresa
  const prejuizoHtml = () => !d.prejuizo ? '' : `<div class="selo-fund-topo prejuizo ${d.prejuizo.doze ? 'selo-fund-3' : 'selo-fund-2'}"><b>⛔ ${d.prejuizo.titulo}</b><span class="sub">${d.prejuizo.texto}</span></div>`;
  const topoAlertaHtml = () => {
    const A = d.alertaBancario;
    // Conservador: o quadro inteiro é do Crescimento; aqui só uma linha, e só quando algo está em queda
    if (modo === 'graham' && crescimentoOk) {
      const S = d.saude || A;
      const pontual = d.saude ? S.itens.filter(i => i.estado === 'atencao') : [];
      if (!d.impostoBanco && (!S || !S.titulo || (!S.nivel && !pontual.length))) return '';
      const T = S && S.titulo ? S : { titulo: 'Atenção: parte do lucro é imposto a favor' };
      const quais = d.saude ? S.itens.filter(i => i.estado === 'queda').map(i => i.nome)  : ((S || {}).motivos || []).map(m => m.resumoLinha || m.tituloCurto).filter(Boolean);
      const extra = pontual.map(i => `<div class="saude-item atencao"><i>⚠</i><span>${i.nome}</span><em>${i.texto}</em></div>`).join('') + impostoBancoHtml();
      return `<div class="selo-fund-topo ${T.nivel ? `selo-fund-${T.nivel}` : ''}"><b>${T.nivel ? '⚠ ' : ''}${T.titulo}</b>${extra}<span class="sub">${quais.length > 1 ? `${quais.join(' · ')}. ` : ''}Detalhes na aba Crescimento.</span></div>`;
    }
    if (d.saude) return modo === 'simons' ? '' : saudeHtml(d.saude);
    if (A && A.cards && A.cards.length) {
      if (modo === 'simons') return '';
      const html = resumoAlertaBancoHtml(A);
      if (html) return html;
    }
    return seloFundamentosTopoHtml();
  };
  // "Por que está em alerta?" (28/11/2026, follow-up do item 11; unificado em 04/12/2026): prova
  // visual de CADA motivo de d.alertaBancario.motivos, com os MESMOS pontos/somas que já saíram
  // prontos do Python (nenhuma conta nova aqui, só desenha) - formata pela `unidadePontos` de cada
  // motivo (nunca escolhe formato por ticker/bolsa travado aqui). Sem histórico de 4 pontos (só
  // Inadimplência tem fallback de 1 ponto só - `valorUnico`), mostra o valor único + fonte, nunca
  // barra com ponto inventado. Inadimplência "sem dado" (nunca esconde o bloco - decisão travada
  // do usuário, bug real do BPAC11): nem pontos nem valorUnico - mostra só a frase + "sem dado".
  // pct1: ROE já em percentual (bancoAlerta, utils/banco_biblioteca.py lê direto de
  // biblioteca.json) - só formata. frac1: ROE em FRAÇÃO (Selo de Fundamentos, tela.dados.
  // _roe_trimestral) - precisa de ×100 (bug achado em produção: BBAS3 mostrava "0,0%" reusando
  // pct1 sem escalar).
  // bi/reais/reais4 (05/12/2026, fix de moeda): aceitam um 2º argumento opcional com a moeda do
  // PONTO (ou do card, pras somas) - ausente = undefined, cai no fallback de sempre (d.moeda,
  // dentro de `din`/aqui). pct/pct1/frac1 ignoram o 2º argumento (sem moeda nenhuma).
  const FMT_PONTOS = {
    pct: v => `${f(v, 2)}%`, pct1: v => `${f(v, 1)}%`, frac1: v => `${f(v * 100, 1)}%`,
    bi: (v, moeda) => `${moeda || d.moeda} ${qtd(v)}`, lpa: v => din(v, 2),
    reais: (v, moeda) => din(v, 2, moeda), reais4: v => din(v, 4),
    // x1/dec2 (Alerta de Risco - Modo Conservador, empresas não-financeiras): "2,1x" (Dívida
    // Líq/EBITDA) e "1,23" sem unidade (Liquidez Corrente - é uma razão, não tem "%"/moeda).
    x1: v => `${f(v, 1)}x`, dec2: v => f(v, 2),
  };
  // Linha de comparação embaixo das barras (23/12/2026). Lucro e dividendo se somam; TAXA não (BBAS3 mostrava
  // "10,22% → 11,69%" de inadimplência, a soma de 2 trimestres). Inadimplência: do 1º ao último trimestre, em pontos.
  // Demais taxas (ROE, Dívida/EBITDA, liquidez, margem): média de cada par, a mesma comparação que decide o alerta.
  const TAXAS = ['pct', 'pct1', 'frac1', 'x1', 'dec2'];
  const comparacaoHtml = (m, fmt) => {
    if (!tem(m.somaAntes) || !tem(m.somaDepois)) return '';
    const p = m.pontos, ini = p[0], fim = p[p.length - 1];
    if (m.chave === 'inadimplencia') {
      const dif = fim.valor - ini.valor;
      return `${fmt(ini.valor)} (${ini.label}) → ${fmt(fim.valor)} (${fim.label}): ${dif >= 0 ? '+' : '−'}${f(Math.abs(dif), 2)} ponto percentual`;
    }
    const taxa = TAXAS.includes(m.unidadePontos), v = x => fmt(taxa ? x / 2 : x, m.moeda), med = taxa ? 'média dos ' : '';
    return `${v(m.somaAntes)} (${m.anoAnterior ? 'mesmos 2 trimestres do ano anterior' : `${med}2 primeiros`}) → ${v(m.somaDepois)} (${med}2 últimos)`;
  };
  const provaMotivoHtml = m => {
    if (m.pontos && m.pontos.length) {
      const fmt = FMT_PONTOS[m.unidadePontos] || (v => f(v, 2));
      const vals = m.pontos.map(p => p.valor);
      const maxAbs = Math.max(...vals.map(Math.abs), 1e-9);
      const cols = m.pontos.map((p, i) => {
        const altura = Math.max(3, Math.round(Math.abs(vals[i]) / maxAbs * 36));
        return `<div class="pf-col"><div class="pf-barra-wrap"><div class="pf-barra" style="height:${altura}px"></div></div>
          <div class="pf-rot">${p.label}</div><div class="pf-val">${fmt(p.valor, p.moeda || m.moeda)}</div></div>`;
      }).join('');
      const atualHtml = tem(m.atual) ? `<div class="pf-atual">ROE atual (12 meses): <b>${fmt(m.atual, m.moeda)}</b></div>` : '';
      return `<div class="pf-item">
        <div class="pf-titulo">${m.tituloCurto}</div>
        <div class="pf-barras">${cols}</div>
        <div class="pf-soma">${comparacaoHtml(m, fmt)}</div>
        ${atualHtml}
        <div class="pf-frase">${m.frase}</div>
      </div>`;
    }
    if (tem(m.valorUnico)) {
      return `<div class="pf-item">
        <div class="pf-titulo">${m.tituloCurto}</div>
        <div class="pf-valor-grande num">${f(m.valorUnico, 2)}%${m.triUnico ? ` - ${m.triUnico}` : ''}</div>
        <div class="pf-frase">${m.frase}</div>
        ${m.fonteUnico ? `<div class="pf-fonte-item">Fonte: <a href="${m.linkUnico}" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">${m.fonteUnico}</a>${m.paginaUnico ? `, ${m.paginaUnico}` : ''}</div>` : ''}
      </div>`;
    }
    // Inadimplência "sem dado" (05/12/2026, decisão travada do usuário: nunca esconde o bloco de
    // evolução de um banco de verdade, mesmo sem registro ainda - bug real do BPAC11).
    if (m.chave === 'inadimplencia') {
      return `<div class="pf-item">
        <div class="pf-titulo">${m.tituloCurto}</div>
        <div class="pf-valor-grande num">${INDISP}</div>
        <div class="pf-frase">${m.frase}</div>
      </div>`;
    }
    return '';
  };
  const provaFundamentosHtml = () => {
    const A = d.alertaBancario;
    if (!A || !A.motivos || !A.motivos.length) return '';
    const grupo = (titulo, motivos, classe) => {
      const partes = motivos.map(provaMotivoHtml).filter(Boolean);
      return partes.length ? `<div class="${classe}"><div class="destaque">${titulo}</div>${partes.join('')}</div>` : '';
    };
    const fora = A.motivos.filter(foraDoAlerta);
    const grupos = grupo('Por que está em alerta?', A.motivos.filter(m => !foraDoAlerta(m)), 'pf-alerta')
      + grupo(fora.length && fora[0].comparavel ? 'Sem alerta' : 'Só informa', fora, 'pf-fora');
    if (!grupos) return '';
    // lucroPorAcao: card "lucro" com unidadePontos "pct1" quando vem do Selo de uma empresa dos
    // EUA (LPA por ação, nunca bi/mi) - a frase de fonte embaixo das barras segue a MESMA regra.
    const lucroEua = A.motivos.some(m => m.chave === 'lucro' && m.unidadePontos === 'lpa');
    const fonte = lucroEua ? `Fonte: SEC EDGAR / ${d.ticker}. Lucro Contábil.`
                          : `Fonte: CVM / Análise do Desempenho ${d.ticker}. Lucro Contábil.`;
    return `<div class="card pf-card" style="margin-top:10px">
      ${grupos}
      <div class="pf-fonte">${fonte}</div>
    </div>`;
  };
  // Alerta de Risco - Modo Conservador (empresas NÃO-financeiras, d.alertaRisco): MESMO
  // componente visual do alerta bancário (badge no topo + bloco "Por que está em alerta?" com
  // barras/comparação/frase, `provaMotivoHtml` acima) - layout idêntico, só o conteúdo muda
  // (Dívida Líq/EBITDA, FCO, Margem Bruta, Liquidez Corrente em vez de Inadimplência/Lucro/ROE/
  // Dividendo). Nunca aparece junto com o alerta bancário (banco usa `d.alertaBancario`, gate
  // `eh_banco` já decide isso em `tela/dados.py` - só 1 dos 2 tem motivos pra um ticker). Só no
  // modo Conservador ("graham" no código) - `renderModo()` zera os 2 elementos fora dele.
  const CLASSE_RISCO = { amarelo: 'selo-fund-1', vermelho: 'selo-fund-3', cinza: 'selo-fund-cinza' };
  const riscoTopoHtml = () => {
    const A = d.alertaRisco;
    if (!A || !A.titulo || modo !== 'graham' || (d.saude && A.nivel === 'cinza')) return '';   // sem dado: já dito no quadro de fundamentos
    const CLASSE = CLASSE_RISCO[A.nivel] || '';
    const ICONE = A.nivel === 'vermelho' ? '⛔' : A.nivel === 'cinza' ? 'ⓘ' : '⚠';
    const subHtml = A.subtexto ? `<span class="sub">${A.subtexto}</span>` : '';
    return `<div class="selo-fund-topo ${CLASSE}"><b>${ICONE} ${A.titulo}</b>${subHtml}</div>`;
  };
  const provaRiscoHtml = () => {
    const A = d.alertaRisco;
    if (!A || !A.motivos || !A.motivos.length || modo !== 'graham') return '';
    const partes = A.motivos.map(provaMotivoHtml).filter(Boolean);
    if (!partes.length) return '';
    return `<div class="card pf-card" style="margin-top:10px">
      <div class="destaque">Por que está em alerta?</div>
      ${partes.join('')}
      <div class="pf-fonte">Fonte: CVM, balanço estruturado (Balanço Patrimonial, DRE e DFC).</div>
    </div>`;
  };
  // Contexto do PDF do RI (d.contextoPdfRi, Backlog/Distratos/Estoque parado - `utils.risco_pdf_ri`):
  // NUNCA dispara o alerta acima, só texto simples abaixo dele - layout DIFERENTE do bloco de 4
  // barras de propósito (pedido do usuário: "pra não confundir" com um indicador que decide cor).
  // Some inteiro sem nenhum campo aprovado (`d.contextoPdfRi` é None/[]).
  const contextoPdfRiHtml = () => {
    const linhas = d.contextoPdfRi;
    if (!linhas || !linhas.length || modo !== 'graham') return '';
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
    const itens = linhas.map(l => `<div class="ctx-pdf-item">
      <b>${esc(l.titulo)}:</b> ${esc(l.valor)}${l.unidade ? ` ${esc(l.unidade)}` : ''}
      <div class="ctx-pdf-trecho">"${esc(l.trecho)}"</div>
      <div class="ctx-pdf-fonte">Fonte: <a href="${esc(l.link)}" target="_blank" rel="noopener" style="color:inherit;text-decoration:underline">${esc(l.fonte)}</a>${l.pagina ? `, ${esc(l.pagina)}` : ''}</div>
    </div>`).join('');
    return `<div class="card ctx-pdf-card" style="margin-top:10px">
      <div class="destaque">Contexto do release (RI) - não validado pela CVM</div>
      ${itens}
    </div>`;
  };
  // faixa de preço do período escolhido no gráfico: 52 semanas (padrão), 5 anos ou todo o histórico
  const FAIXA_PADRAO = { min: d.min52, max: d.max52, zOport: d.zOport, zCara: d.zCara, decisao: d.decisao,
    rotulo: 'Últimas 52 semanas', curto: '52 semanas', testada: true };
  let faixaK = '1a', fx = FAIXA_PADRAO, zOport = fx.zOport, zCara = fx.zCara;
  function aplicarFaixa(escala) {
    const k = escala === '5a' || escala === 'max' ? escala : '1a';
    faixaK = d.faixas && d.faixas[k] ? k : '1a';
    fx = (d.faixas && d.faixas[faixaK]) || FAIXA_PADRAO;
    zOport = fx.zOport; zCara = fx.zCara;
  }
  aplicarFaixa('1a');
  // menos de 1 ano de preços: "desde DD/MM/AAAA" no lugar de 52 semanas (tela.modos.faixas_por_periodo)
  const desde52 = fx.curto.startsWith('desde') ? fx.curto : '';
  // rótulo embaixo da bolinha: centrado nela; perto das pontas, alinhado à ponta para não sair da barra
  const ancora = p => p < 8 ? 'left:0;transform:none;text-align:left'
    : p > 92 ? 'left:auto;right:0;transform:none;text-align:right' : `left:${p}%`;

  /* ---------------- folha "Ver como calculamos" */
  function abrirFolha(titulo, html) {
    $('folha-t').textContent = titulo; $('folha-c').innerHTML = html; $('fundo').hidden = false; $('folha-x').focus();
  }
  const fecharFolha = () => { $('fundo').hidden = true; };
  $('folha-x').onclick = fecharFolha;
  $('fundo').onclick = e => { if (e.target === $('fundo')) fecharFolha(); };
  const tecla = e => { if (e.key === 'Escape') fecharFolha(); };
  document.addEventListener('keydown', tecla); limpar.push(() => document.removeEventListener('keydown', tecla));
  app.onclick = e => {
    const b = e.target.closest('[data-folha]');
    if (b && FOLHAS[b.dataset.folha]) { const [t, h] = FOLHAS[b.dataset.folha](); abrirFolha(t, h); }
  };

  /* ---------------- topo e decisão */
  $('prova-fundamento').innerHTML = provaFundamentosHtml();
  $('t-nome').textContent = d.apelido || d.nome;
  $('t-bolsa').textContent = d.bolsa ? `${d.bolsa} (${d.ticker})` : d.ticker;
  // cabeçalho fixo (sticky, CSS): nome completo + bolsa + preço no topo da página. Ao rolar (classe
  // .rolou, abaixo), esconde nome completo/bolsa e mostra só o ticker + a cotação + a variação do
  // dia (ex. "MU  US$ 601,25  ▼ -4,53%", a pedido do usuário) - mesma cor/seta/sinal do resto da tela.
  function cotacaoNoCabecalho() {
  $('t-preco').textContent = din(d.preco);
  $('t-preco').style.color = tem(d.varDia) ? cor(d.varDia) : '';
  $('t-var').textContent = tem(d.varDia) ? `${seta(d.varDia)} ${sinal(d.varDia)}` : '';
  $('t-var').style.color = tem(d.varDia) ? cor(d.varDia) : '';
  // índice e, fora do pregão, pré/after: uma linha curta cada, à direita; sem espaço, descem para a linha de baixo
  const lado = (nome, valor, v) => `<span>${nome} ${valor} <span style="color:${cor(v)}">${seta(v)} ${sinal(v)}</span></span>`, I = d.indiceCotacao;
  $('t-after').innerHTML = (I ? lado(I.nome, f(I.valor, 0), I.varDia) : '') + (d.after ? lado(d.after.tipo === 'pre' ? 'Pré' : 'After', f(d.after.preco), d.after.variacao) : '');
  }
  $('t-ticker').textContent = d.apelido || d.ticker;
  cotacaoNoCabecalho();
  const topoEl = root.querySelector('.topo');
  const sentinela = $('t-sentinela-topo');
  if (topoEl && sentinela && typeof IntersectionObserver === 'function') {
    // BUG CORRIGIDO (27/11/2026, investigação com a app real): não existe iframe nenhum aqui - o
    // st.components.v2.component (BidiComponent) monta o conteúdo direto numa shadow root
    // (mode=open) dentro da própria página do Streamlit (confirmado: document.querySelectorAll
    // ('iframe').length === 0 na app rodando de verdade). "position: sticky" no CSS já funciona
    // sozinho (confirmado prendendo .topo no topo real da tela ao rolar o #stMain, o scroll de
    // verdade do Streamlit) - uma versão anterior deste código chegou a supor um iframe e tentar
    // corrigir via window.parent + position:fixed (nunca existiu iframe pra isso valer) - removido.
    // 2º BUG, achado só com a app real rodando (document.querySelector('.topo') sempre null aqui,
    // por isso a classe "rolou" nunca ligava - nem no antigo código do iframe, nem numa 1ª tentativa
    // de corrigi-lo escutando scroll em document/window): ".topo" vive dentro da shadow root deste
    // componente, e consulta de CSS feita a partir do "document" de fora (bare document.querySelector)
    // NUNCA enxerga pra dentro de uma shadow root - é assim que shadow DOM isola por design. Por
    // isso topoEl sempre dava null e o "if" inteiro nunca rodava, silenciosamente (sem erro nenhum).
    // Correção: usar "root" (o parâmetro desta função, a própria raiz do componente - mesma técnica
    // que o helper $() já usa) em vez de "document" pra achar elementos do próprio componente.
    // Com isso resolvido, ainda falta como DETECTAR o scroll: o scroll de verdade do Streamlit
    // acontece dentro de um <main id="stMain"> interno (overflow:auto) - nunca na window/document -,
    // e mesmo escutando no "document" certo (document.addEventListener('scroll', fn, {capture:true})
    // pega eventos de QUALQUER elemento da página, inclusive #stMain), isso dependeria de um "id"
    // interno do Streamlit que pode mudar de versão pra versão. Por isso a detecção usa
    // IntersectionObserver em vez de escutar evento de scroll: ele mede a posição real do elemento
    // na tela (root: null = viewport de verdade) e dispara sozinho, não importa qual ancestral rolou
    // nem como. Observa uma sentinela de 1px logo ACIMA do cabeçalho (t-sentinela-topo no HTML):
    // quando ela sai da tela (intersectionRatio 0), o cabeçalho já colou no topo - liga "rolou";
    // quando ela volta a aparecer, desliga.
    // 3º BUG, só visível com .rolou já ligando de verdade: o Streamlit tem a sua PRÓPRIA barra fixa
    // no topo (header com o menu/Deploy, fora da shadow root deste componente), position:absolute,
    // top:0, com z-index MUITO alto (999990) - mesmo com .topo preso em top:0 e z-index:20, essa
    // barra do Streamlit fica por cima e esconde o cabeçalho fixo inteiro atrás dela. Medindo a
    // altura real dessa barra (quando existir) e somando ao "top" do cabeçalho fixo, ele cola logo
    // ABAIXO da barra do Streamlit, visível, em vez de atrás dela. Sem essa barra (ex.: página de
    // exemplo fora do Streamlit), fica 0 como antes - nunca inventa um valor fixo em pixels, que
    // quebraria se o Streamlit mudar a altura da própria barra numa versão futura.
    const barraStreamlit = document.querySelector('[data-testid="stHeader"]');
    const alturaBarra = barraStreamlit ? barraStreamlit.getBoundingClientRect().height : 0;
    topoEl.style.top = `${alturaBarra}px`;
    // O cabeçalho só vira fixo (.rolou) quando o lugar dele passa da barra do Streamlit; antes disso fica no fluxo
    // normal, abaixo do logo e da busca do app (23/12/2026: fixo desde o início, cobria o logo).
    // #t-topo-espaco guarda a altura que ele ocupava, medida na hora: sem isso a página pularia ao rolar.
    const espacoEl = $('t-topo-espaco');
    const io = new IntersectionObserver((entradas) => {
      const e = entradas[entradas.length - 1];
      if (!e.boundingClientRect.width) return;                       // aba de outro ticker, escondida
      // sentinela fora da tela por BAIXO (cabeçalho ainda nem apareceu) não é rolagem
      const rolou = !e.isIntersecting && e.boundingClientRect.top < alturaBarra;
      if (rolou === topoEl.classList.contains('rolou')) return;
      if (espacoEl) espacoEl.style.height = rolou ? `${topoEl.getBoundingClientRect().height}px` : '0';
      topoEl.classList.toggle('rolou', rolou);
    }, { threshold: [0], rootMargin: `-${alturaBarra}px 0px 0px 0px` });
    io.observe(sentinela);
    limpar.push(() => io.disconnect());
  }
  let modo = 'lynch';     // ordem do usuário (28/12/2026): Crescimento, Quantitativo, Conservador
  try { modo = sessionStorage.getItem('fintai-modo') || 'lynch'; } catch (e) { /* sem armazenamento */ }
  if (!['graham', 'lynch', 'simons'].includes(modo)) modo = 'lynch';
  /* Aba Crescimento (24/12/2026, pedido do usuário, caso SNDK): abre também sem PEG, com o motivo dentro da aba. Só fica
     desabilitada sem P/L e sem LPA (ex.: ETF). Modo salvo "lynch" cai no Conservador SÓ nesta tela - não grava.
     A 2ª metade (tela/detalhe_fundo.js) aplica a mesma regra com o mesmo dado. */
  const temNum = x => x !== null && x !== undefined;
  const crescimentoOk = temNum(d.pl) || temNum(d.lpa);
  if (modo === 'lynch' && !crescimentoOk) modo = 'graham';
  if (!crescimentoOk) {
    const motivoSemLucro = 'Crescimento indisponível: sem lucro por ação deste ativo.';
    root.querySelectorAll('button[data-modo="lynch"]').forEach(b => { b.disabled = true; b.setAttribute('aria-disabled', 'true'); b.title = motivoSemLucro; });
    const avisoModo = $('modo-aviso');
    if (avisoModo) { avisoModo.textContent = motivoSemLucro; avisoModo.hidden = false; }
  }
  let aoMudarModo = () => {}, aoCotarGrafico = () => {};

  /* Resumo do topo (conforto no celular): P/L, DY e LPA numa linha só, logo abaixo da Zona -
     os MESMOS valores do card "Indicadores" (d.pl, DY sobre Declarado/CVM quando existe senão
     Pago/Yahoo, d.lpa), nenhuma conta nova além da base do DY. Item sem dado simplesmente não
     entra; sem nenhum, a linha não aparece. */
  function resumoTopo(soAvisos) {
    // mesma base do card "Indicadores" (ver tela/detalhe_fundo.js): Declarado (CVM,
    // `dadosFixos.dividendo12m`) quando o ticker TEM dados_fixos oficiais calculados, senão Pago
    // (Yahoo) - bug achado em produção no BBDC3/BBDC4, resumoTopo recalculava sobre o Pago mesmo
    // quando o Declarado estava disponível. 2º bug achado com BPAC11 (05/12/2026): ticker COM
    // dados_fixos oficiais mas sem valor por ação/Unit divulgado (dividendo12m null) caía pro Pago
    // do Yahoo do mesmo jeito - Pago só é fallback pra ticker SEM dados_fixos oficiais calculados.
    const temFixosOficiaisTopo = !!(d.dadosFixos && d.dadosFixos.status === 'ok');
    const divDeclaradoTopo = temFixosOficiaisTopo ? d.dadosFixos.dividendo12m : null;
    const dividendoDyTopo = temFixosOficiaisTopo && !d.dadosFixos.dividendoForaDaFonte ? divDeclaradoTopo : d.dividendo;
    const dyTopo = tem(dividendoDyTopo) && precoAberto ? dividendoDyTopo / precoAberto * 100 : null;
    const itens = [
      tem(d.pl) ? `P/L <b>${f(d.pl)}</b>` : null,
      tem(dyTopo) ? `DY <b>${f(dyTopo)}%</b>` : null,
      tem(d.lpa) ? `LPA <b>${din(d.lpa)}</b>` : null,
    ].filter(Boolean);
    // valor extraordinário dentro do lucro oficial (utils/avisos_lucro.json): fica junto do P/L e do LPA que ele afeta
    // desde 29/12/2026 fica no quadro do topo; aqui só onde o quadro não aparece (Quantitativo)
    const avisos = d.saude && modo !== 'simons' ? '' : avisosLucroHtml();
    return (itens.length && !soAvisos ? `<div class="nota num resumo-topo" style="margin-top:8px">${itens.join(' · ')}</div>` : '') + avisos;
  }

  // P/L e DY do topo ficam com o preço de quando a tela abriu, igual ao resto dela (Indicadores, tiles)
  const precoAberto = d.preco;
  function renderDecisao() {
    const el = $('decisao');
    // O badge e o texto desta função nunca usam palavra de julgamento ("Oportunidade"/"Evitar")
    // nem verbo de recomendação ("AGUARDAR") - só o nome neutro da zona (Faixa inferior/Neutro/
    // Faixa superior), igual ao resto da tela desde a Issue #47, item 10. `classe` (COMPRAR/CARO,
    // usada só pra cor do badge) continua interna, nunca mostrada como texto. A pequena pílula que
    // repetia a mesma zona embaixo do badge foi removida por ficar redundante com o próprio rótulo.
    let rotulo, classe = '', texto, extra = '';
    if (modo === 'graham' || modo === 'lynch') {
      // Crescimento não mostra zona de preço (26/12/2026, pedido do usuário): a Faixa é assunto do Conservador
      const C = d.conservadorFaixa;
      if (C) {
        // Faixa de preço por valuation (âncora = preço médio de 1 ano), não a faixa histórica
        // de 52 semanas: nunca tem teste histórico, por isso sempre "SEM TESTE".
        const e = C.decisao; rotulo = e.rotulo; texto = e.texto;
        classe = e.codigo === 'COMPRAR' ? 'COMPRAR' : e.codigo === 'CARO' ? 'CARO' : '';
      } else {
        const e = fx.decisao; rotulo = e.rotulo; texto = e.texto;
        classe = e.codigo === 'COMPRAR' ? (e.validado ? 'COMPRAR' : '') : e.codigo === 'CARO' ? 'CARO' : '';
      }
    } else {
      const sm = d.simons;
      const R = { OPORTUNIDADE: ['Faixa inferior', 'COMPRAR'], NEUTRO: ['Neutro', 'AGUARDAR'], CARO: ['Faixa superior', 'CARO'] }[sm.classe] || ['Sem dado', ''];
      rotulo = R[0]; classe = R[1];
      const mmTxt = !tem(sm.mm200) ? 'Sem média de 200 dias (histórico curto).'
        : `Preço ${f(Math.abs(sm.distMM200), 1)}% ${sm.distMM200 < 0 ? 'abaixo' : 'acima'} da média de 200 dias (${din(sm.mm200)})${sm.mm200Caindo ? ', que está caindo' : ''}.`;
      // limite da PRÓPRIA zona em que o preço está, mesma regra travada de utils.signals.decidir_estado
      const zona = { 'Faixa inferior': `Na faixa inferior ${desde52 || 'das 52 semanas'}, que vai até ${din(sm.oportunidadeAte)}.`,
        'Faixa superior': `Na faixa superior ${desde52 || 'das 52 semanas'}, acima de ${din(sm.caraAcima)}.` }[sm.zona52] || `Na zona neutra ${desde52 || 'das 52 semanas'}, que começa em ${din(sm.oportunidadeAte)}.`;
      // a média de 200 dias pode mudar a classificação da faixa (utils/simons.py): aí o texto diz o motivo
      const porque = sm.classe === 'CARO' && sm.zona52 !== 'Faixa superior' ? ' Classificado na faixa superior por estar 15% ou mais acima da média.'
        : sm.classe === 'NEUTRO' && sm.zona52 === 'Faixa inferior' ? ' Classificado como neutro por estar mais de 5% acima da média.' : '';
      texto = `${mmTxt} ${zona}${porque}`;
      // regra das mínimas (pedido do usuário, 24/12/2026, tela.quedas_indice.media_dos_extremos): as duas respostas e se fechou
      const M = d.minimas;
      if (M) {
        const linha = (q, x, v) => `<li><span class="${x.abaixo ? 'sim' : 'nao'}">${x.abaixo ? '✓' : '✕'}</span><span><b>${q} abaixo da média? ${x.abaixo ? 'Sim' : 'Não'}</b><small>${v(x.hoje)}, média ${v(x.media)} (${sinal(x.dist, 1)})</small></span></li>`;
        // 28/12/2026: a etapa do Estudo pede os dois na entrada (tela.estudo.entrada)
        const E = M.entrada, alvo = E && Math.min(E.acao.entrada, M.semLimite ? Infinity : d.conservadorFaixa?.oportunidadeAte ?? Infinity), ok = E ? M.acao.hoje <= alvo && M.indice.hoje <= E.indice.entrada : M.fecha;
        const criterio = E ? `${d.apelido ? 'Entrada' : 'No Estudo, os dois na entrada'}: ${nomeAcao} até ${din(alvo)} e ${d.indiceGrafico} até ${f(E.indice.entrada)}.${d.apelido ? '' : ok ? ' Atendido.' : ' Ainda não atendido.'}`
          : ok ? 'Os dois abaixo: critério do Quantitativo atendido.' : 'Critério do Quantitativo: os dois abaixo. Ainda não atendido.';
        extra = `<div class="tarjas"><b>Média das mínimas de 12 meses</b> <small>fechamento de ${M.data}</small>
          <ul class="num">${linha(nomeAcao, M.acao, din)}${linha(d.indiceGrafico, M.indice, v => f(v))}</ul>
          <small>${criterio}</small></div>`;
      }
    }
    const nome = document.createElement('div'); nome.className = 'razao'; nome.textContent = `${d.razao} · ${d.ticker}`;
    el.innerHTML = `<div class="decisao">
      <div class="meta">Último pregão ${d.data} · ${d.codMoeda}${d.acoesPorCotacao > 1 ? ` · preço de ${d.acoesPorCotacao} ações` : ''}</div>
      <div class="linha"><span class="preco num">${din(d.preco)}</span>
        ${tem(d.varDia) ? `<span class="var num" style="color:${cor(d.varDia)}">${seta(d.varDia)} ${sinal(d.varDia)} no dia</span>` : ''}</div>
      ${d.after ? `<div class="after num" style="color:${cor(d.after.variacao)}">${d.after.rotulo}: ${din(d.after.preco)} ${seta(d.after.variacao)} ${sinal(d.after.variacao)}${d.after.hora ? ` | ${d.after.hora} (Brasília)` : ''}</div>` : ''}
      ${modo === 'lynch' ? '' : '<div><span class="badge" id="d-rotulo"></span></div><div class="ponto" id="d-texto"></div>'}
      ${modo !== 'simons' && d.sobre ? `<div class="sobre" id="sobre">${d.sobre.frase ? `<p>${d.sobre.frase}</p>` : ''}${d.sobre.valor ? `<div class="nota">Valor de mercado <b>${d.sobre.valor}</b><small>ações (${d.sobre.fonte}) x preço</small></div>` : ''}</div>` : ''}
      ${resumoTopo(modo === 'lynch')}
      ${extra}
    </div>`;
    el.firstElementChild.insertBefore(nome, el.firstElementChild.children[1]);
    if (modo !== 'lynch') { $('d-rotulo').textContent = rotulo; if (classe) $('d-rotulo').classList.add(classe); $('d-texto').textContent = texto; }
  }

  //@incluir detalhe/grafico.js

  //@incluir detalhe/faixa_preco.js

  //@incluir detalhe/tendencia_forca.js

  //@incluir detalhe/minmax.js

  /* ---------------- fundamentos / indicadores / retorno acumulado: MOVIDOS pra
     tela/detalhe_fundo.js (27/11/2026) - componente separado, montado em app.py logo DEPOIS do
     gráfico nativo de LPA (components/lpa_chart.py), pra esse gráfico ficar colado embaixo do
     card "Lucro por ação" (bloco de cada modo, abaixo) em vez de só no fim da tela inteira. Corte
     feito exatamente na costura que já existia entre modo-bloco e fundamentos (tela/detalhe.html)
     - nada do cabeçalho fixo/scroll foi tocado, fica 100% aqui. Ver nota no topo de
     detalhe_fundo.js para como a troca de modo (client-side, sem round-trip) chega até lá. */

  /* ---------------- "Dados fixos" REMOVIDO como bloco visual próprio (unificação pedida em
     27/11/2026): divergia do bloco "Lucro e Preço vs Lucro"/"Indicadores" pro mesmo indicador
     (bug já corrigido - ver CLAUDE.md), e os 2 blocos mostrando números parecidos confundia.
     utils/dados_fixos.py (`buscar_fixos_br`) continua existindo como camada de dados interna -
     `d.dadosFixos` (tela/dados.dados_fixos_tela) ainda é calculado em tela/dados.montar(), só não
     vira mais a própria seção da tela: os campos que só existiam aqui (Ações em circulação, Lucro
     líquido do período, fonte CVM, data de encerramento) migraram pro card "Indicadores" (agora em
     detalhe_fundo.js). P/VP/Payout/ROE/ADR (Issue #35) eram exclusivos deste bloco e não tinham
     equivalente em Indicadores - ficam só no `d.dadosFixos` (não descartados do cálculo, só sem
     card próprio por enquanto; retomar se for pedido). */

  /* ---------------- preço justo: SEÇÃO REMOVIDA (issue #47, item 15). "Preço justo" era um
     preço-alvo (Bazin/Conservador/P/L histórico) e virava responsabilidade do app, como o
     backtest do item 13. O Fintai mostra só posição de preço (item 10) + fundamentos (item 11).
     O espaço fica vazio de propósito - sem substituir por outra versão. */

  /* ---------------- backtest: SEÇÃO REMOVIDA (issue #47, item 13). "Os sinais funcionaram no
     passado?" validava/invalidava sinais e virava responsabilidade do app (SINAL INVALIDADO,
     simulação de R$10.000 etc.). O Fintai não valida sinal nenhum: mostra só posição de preço
     (item 10) + fundamentos (item 11). Espaço vazio de propósito, sem substituir. */

  //@incluir detalhe/bloco_modo.js

  // fundamentos/indicadores/retorno saíram daqui (tela/detalhe_fundo.js, componente separado,
  // 27/11/2026) - SECOES agora só cobre o que ainda está nesta metade.
  // Crescimento abre direto nos números dele (24/12/2026): Faixa de preço e Tendência ficam só no Conservador
  // Cada aba com o seu assunto (26/12/2026, pedido do usuário): Crescimento = o negócio, Conservador = o preço; o gráfico de preço não se repete.
  // Sem a aba Crescimento (ação sem P/L e sem LPA), o que é dela aparece no Conservador.
  const doNegocio = crescimentoOk ? ['lynch'] : ['graham'];
  const SECOES = { grafico: ['graham', 'simons'], faixa: ['graham'], tendencia: ['graham'], minmax: ['graham'], 'modo-bloco': ['graham', 'lynch'],
    'prova-fundamento': [...doNegocio, 'simons'] };
  const naLista = () => document.documentElement.dataset.fintaiTela === 'lista' && !!document.querySelector('.st-key-abas_lista');
  function acenderModulo() { root.querySelectorAll('button[data-modo]').forEach(b => b.setAttribute('aria-pressed', b.dataset.modo === modo && !naLista())); }
  function renderModo() {
    app.style.paddingBottom = modo === 'simons' ? '8px' : modo === 'graham' ? '0' : '';      // o espaço do fim é para os cards que vêm depois: não existem no Quantitativo, e no Conservador Dividendos já traz o dele
    acenderModulo();
    Object.entries(SECOES).forEach(([id, modos]) => { $(id).hidden = !modos.includes(modo); });
    // Quantitativo: preço e classificação antes dos blocos do índice (pedido do usuário, 23/12/2026); nos outros, depois do gráfico
    $('grafico')[modo === 'simons' ? 'before' : 'after']($('decisao'));
    $('etapa').innerHTML = etapaHtml();
    const entenda = $('selo-fund-topo').querySelector('.entenda');
    if (entenda) entendaAberto = entenda.open;      // a tela redesenhou com a explicação aberta: continua aberta
    $('selo-fund-topo').innerHTML = prejuizoHtml() + topoAlertaHtml();
    $('alerta-risco-topo').innerHTML = riscoTopoHtml();
    $('prova-risco').innerHTML = provaRiscoHtml();
    $('contexto-pdf-risco').innerHTML = contextoPdfRiHtml();
    renderDecisao(); renderBloco(); aoMudarModo();
    // avisa a 2ª metade (tela/detalhe_fundo.js, componente/shadow root separado) que o modo mudou,
    // pra ela aplicar a MESMA visibilidade por modo nos 3 cards que moraram pra lá - evento no
    // `document`, não em `root`, porque atravessa a fronteira entre os 2 componentes.
    document.dispatchEvent(new CustomEvent('fintai-modo-mudou', { detail: { modo } }));
  }
  root.querySelectorAll('button[data-modo]').forEach(b => { b.onclick = () => {
    if (b.disabled) return;
    modo = b.dataset.modo;
    try { sessionStorage.setItem('fintai-modo', modo); } catch (e) { /* sem armazenamento */ }
    document.documentElement.dataset.fintaiTela = 'acao';
    renderModo();
    irPara($('etapa'), (topoEl ? parseFloat(topoEl.style.top) || 0 : 0) + 50);   // cada módulo abre do começo dele, logo abaixo do cabeçalho rolado
  }; });
  renderModo();

  /* Barra de baixo (26/12/2026, pedido do usuário): único lugar para trocar de módulo e para ir ao Comparativo/Estudo, que ficam em cima da
     página (com uma ação só, são os dela). Enquanto há uma barra na tela, as abas de lá somem (html[data-fintai-barra], em app.py); se a ação
     aberta falhou e não há barra, elas voltam. Duas telas: a da lista e a da ação (html[data-fintai-tela]); só o botão da tela atual acende. */
  function irPara(el, folga) { el.style.scrollMarginTop = `${folga}px`; el.scrollIntoView({ behavior: 'smooth', block: 'start' }); }
  const barra = $('barra-modos');
  if (barra) {
    if (/\.streamlit\.app$/.test(location.hostname)) barra.classList.add('com-logos');
    const lista = () => document.querySelector('.st-key-abas_lista');
    const aba = nome => [...document.querySelectorAll('.st-key-abas_lista [role="tab"]')].find(a => a.textContent.trim() === nome);
    const botoes = [...barra.querySelectorAll('button[data-aba]')];
    const visiveis = window.__fintaiBarras || (window.__fintaiBarras = new Set());
    const marcar = () => document.documentElement.toggleAttribute('data-fintai-barra', visiveis.size > 0);
    const conferir = () => {
      visiveis[barra.getBoundingClientRect().width ? 'add' : 'delete'](barra);       // sem largura: aba de outra ação, escondida
      marcar();
      if (visiveis.has(barra)) document.documentElement.dataset.fintaiEstudo = d.ticker.replace(/\.SA$/, '');      // o Estudo é sempre o da ação aberta
      $('barra-listas').hidden = !lista();
      acenderModulo();
      botoes.forEach(b => { const a = aba(b.dataset.aba); b.setAttribute('aria-pressed', naLista() && !!a && a.getAttribute('aria-selected') === 'true'); });
      // cada ação tem a sua tela: ao abrir outra, ela entra no módulo em que a pessoa estava
      let salvo = null;
      try { salvo = sessionStorage.getItem('fintai-modo'); } catch (e) { /* sem armazenamento */ }
      if (visiveis.has(barra) && salvo && salvo !== modo && !(salvo === 'lynch' && !crescimentoOk)) { modo = salvo; renderModo(); }
    };
    // do Comparativo, o Estudo abre sempre na primeira da fila (27/12/2026, pedido do usuário); da tela de uma ação, abre nela
    const abrirPrimeira = () => {
      const fila = document.querySelector('.ev-troca'), nome = fila && fila.children[0] && fila.children[0].dataset.estudo;
      const a = nome && [...document.querySelectorAll('.st-key-acoes_bloco [role="tab"]')].find(x => x.textContent.trim() === nome);
      if (!a) return;
      if (window.__fintaiManterAba) window.__fintaiManterAba.ate = 0;      // senão a ação digitada há pouco voltaria sozinha
      document.documentElement.dataset.fintaiEstudo = nome;
      a.click();
      setTimeout(() => { const f = document.querySelector('.ev-troca'); if (f) f.scrollLeft = 0; }, 60);
    };
    botoes.forEach(b => { b.onclick = () => {
      const a = aba(b.dataset.aba); if (!a) return;
      if (b.dataset.aba === 'Estudo' && naLista() && a.getAttribute('aria-selected') !== 'true') abrirPrimeira();
      document.documentElement.dataset.fintaiTela = 'lista';
      a.click();
      setTimeout(() => { conferir(); if (lista()) irPara(lista(), 70); }, 60);      // a troca de aba redesenha o bloco e apagaria a folga
    }; });
    conferir();
    const olheiro = new MutationObserver(conferir), regua = new ResizeObserver(conferir);
    olheiro.observe(document.documentElement, { attributes: true, attributeFilter: ['data-fintai-tela'] });
    regua.observe(barra);
    limpar.push(() => { olheiro.disconnect(); regua.disconnect(); });
    const relogio = setInterval(conferir, 1000);       // a lista pode chegar depois da ação ou sumir com ela aberta
    limpar.push(() => { clearInterval(relogio); visiveis.delete(barra); marcar(); });
  }

  // cotação viva (tela/cotacao.js, a cada 60 s): troca só preço, variação, pré/after e zona, sem refazer a tela
  const aoCotar = e => {
    if (e.detail.ticker !== d.ticker) return;
    Object.assign(d, e.detail);
    aplicarFaixa(faixaK); cotacaoNoCabecalho(); renderDecisao(); $('etapa').innerHTML = etapaHtml(); aoCotarGrafico();
  };
  document.addEventListener('fintai-cotacao', aoCotar);
  limpar.push(() => document.removeEventListener('fintai-cotacao', aoCotar));

  return () => limpar.forEach(fn => fn());
}

export default function (component) {
  const { data, parentElement } = component;
  if (!data || !data.dados) return;
  if (parentElement.__fintaiLimpar) { try { parentElement.__fintaiLimpar(); } catch (e) { /* já desmontado */ } }
  parentElement.__fintaiLimpar = montar(parentElement, data.dados);
  return parentElement.__fintaiLimpar;
}
