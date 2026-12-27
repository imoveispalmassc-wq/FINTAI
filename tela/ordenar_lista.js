/* "Organizar lista": arrastar pela alça e soltar (ou setas do teclado) muda a ordem; o ✕ tira da lista salva. A ordem muda na hora; o Python só é avisado
   quando a pessoa para de mexer, para não refazer a página a cada solta. */
const ESPERA = 700;

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const caixa = parentElement.querySelector('.ordem');
  if (!caixa) return;
  const eu = caixa.__ordem || (caixa.__ordem = { relogio: null, arrasto: null, pendente: false });
  eu.avisar = setTriggerValue;

  const ordem = () => [...caixa.children].map((l) => l.dataset.ticker);
  const enviar = () => { clearTimeout(eu.relogio); eu.relogio = null; if (eu.pendente) { eu.pendente = false; eu.avisar('ordem', ordem()); } };
  const agendar = () => { eu.pendente = true; clearTimeout(eu.relogio); eu.relogio = setTimeout(enviar, ESPERA); };

  // enquanto a pessoa mexe, uma resposta atrasada do Python não desfaz o que ela já arrumou
  if (!eu.arrasto && !eu.pendente && ordem().join() !== data.tickers.join()) {
    caixa.replaceChildren(...data.tickers.map((t) => {
      const linha = document.createElement('div'), nome = document.createElement('span');
      const [tirar, alca] = ['button', 'button'].map((b) => document.createElement(b));
      linha.className = 'linha'; linha.dataset.ticker = t;
      nome.textContent = t;
      tirar.type = 'button'; tirar.className = 'tirar'; tirar.textContent = '✕'; tirar.setAttribute('aria-label', `Excluir ${t} da lista`);
      alca.type = 'button'; alca.className = 'alca'; alca.textContent = '☰'; alca.setAttribute('aria-label', `Mover ${t}`);
      linha.append(tirar, nome, alca);
      return linha;
    }));
  }

  // quem troca de lugar é sempre a linha vizinha: tirar do lugar a que está no dedo cortaria o toque
  const passar = (linha, sobe) => {
    const v = sobe ? linha.previousElementSibling : linha.nextElementSibling;
    if (v) { if (sobe) linha.after(v); else linha.before(v); }
    return !!v;
  };
  const seguir = () => {
    const a = eu.arrasto;
    if (!a) return;
    const alvo = a.y - a.pega;                                   // onde o topo da linha deveria estar na tela
    for (;;) {
      a.linha.style.transform = '';
      const topo = a.linha.getBoundingClientRect().top, d = alvo - topo;
      const v = d < 0 ? a.linha.previousElementSibling : a.linha.nextElementSibling;
      if (v && Math.abs(d) > v.offsetHeight / 2 + 4) { passar(a.linha, d < 0); a.mudou = true; continue; }
      const livre = v ? d : Math.max(-6, Math.min(6, d));        // na ponta, não sai da lista
      a.linha.style.transform = `translateY(${livre}px)`;
      return;
    }
  };

  const pegar = (e) => {
    const alca = e.target.closest('.alca');
    if (!alca || eu.arrasto || (e.pointerType === 'mouse' && e.button !== 0)) return;
    e.preventDefault();
    clearTimeout(eu.relogio);
    const linha = alca.parentElement;
    eu.arrasto = { id: e.pointerId, linha, y: e.clientY, pega: e.clientY - linha.getBoundingClientRect().top, mudou: false };
    linha.classList.add('na-mao');
  };
  const mover = (e) => { if (eu.arrasto && e.pointerId === eu.arrasto.id) { eu.arrasto.y = e.clientY; seguir(); } };
  const soltar = (e) => {
    const a = eu.arrasto;
    if (!a || e.pointerId !== a.id) return;
    eu.arrasto = null;
    a.linha.style.transform = '';
    a.linha.classList.remove('na-mao');
    if (a.mudou || eu.pendente) agendar();
  };
  const excluir = (e) => {
    const linha = e.target.closest('.tirar') && e.target.closest('.linha');
    if (!linha || eu.arrasto) return;
    linha.remove();
    clearTimeout(eu.relogio);
    eu.pendente = false;                                         // a ordem que ainda não tinha ido vai junto
    eu.avisar('excluir', { ticker: linha.dataset.ticker, ordem: ordem() });
  };
  const tecla = (e) => {
    const alca = e.target.closest('.alca'), sobe = e.key === 'ArrowUp';
    if (!alca || !(sobe || e.key === 'ArrowDown')) return;
    e.preventDefault();
    if (passar(alca.parentElement, sobe)) agendar();
  };
  caixa.addEventListener('pointerdown', pegar);
  caixa.addEventListener('click', excluir);
  caixa.addEventListener('keydown', tecla);
  document.addEventListener('pointermove', mover);
  document.addEventListener('pointerup', soltar);
  document.addEventListener('pointercancel', soltar);
  return () => {
    caixa.removeEventListener('pointerdown', pegar);
    caixa.removeEventListener('click', excluir);
    caixa.removeEventListener('keydown', tecla);
    document.removeEventListener('pointermove', mover);
    document.removeEventListener('pointerup', soltar);
    document.removeEventListener('pointercancel', soltar);
    setTimeout(() => { if (!caixa.isConnected) enviar(); });     // fechou a janelinha antes da espera: a ordem não se perde
  };
}
