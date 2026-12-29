/* Botão da tela inicial que manda o app para outra pessoa (29/12/2026, pedido do usuário): abre a janela de compartilhar do aparelho e,
   onde ela não existe, copia o link. O link é sempre a entrada do app, sem nada depois da barra: o endereço da página carrega a lista de
   quem está usando (?w=) e quem recebesse abriria com ela. */
export default function (component) {
  const botao = component.parentElement.querySelector('button');
  const aviso = component.parentElement.querySelector('small');
  if (!botao) return;
  botao.onclick = async () => {
    const link = window.location.origin + '/';
    aviso.textContent = '';
    if (navigator.share) {
      try { await navigator.share({ title: 'FINTAI', text: component.data.texto, url: link }); return; }
      catch (e) { if (e && e.name === 'AbortError') return; }      // a pessoa fechou a janela: não é erro
    }
    try { await navigator.clipboard.writeText(link); aviso.textContent = 'Link copiado. Agora é só colar na conversa.'; }
    catch (_) { aviso.textContent = 'Copie o link: ' + link; }
  };
}
