'use strict';
/* S.S.D. — assistente (IA). Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- assistente (IA) ---------- */
const srcHref = slug => slug.startsWith('mda:') ? '#/mda/' + encodeURIComponent(slug.slice(4)) : slug.startsWith('wiki:') ? '#/wiki/a/' + slug.slice(5).split('/').map(encodeURIComponent).join('/') : '#/guias/' + encodeURIComponent(slug);
/* conversa reutilizável: a tela do assistente e a janela "pedir explicação" usam a mesma.
   opts: hist (lista guardada por quem chama), save(), context (guia aberto), greeting, suggestions */
function chatBox(root, opts) {
  root.classList.add('chatbox');
  root.innerHTML = `<div class="chat" role="log" aria-live="polite"></div><div class="sugs"></div>
    <form class="compose"><textarea rows="1" placeholder="${t('ai.ask')}" aria-label="${t('ai.ask')}"></textarea>
      <button class="btn primary" type="submit">${t('send')}</button>
      <button class="btn" type="button" data-stop hidden>■ ${t('ai.stop')}</button></form>
    <p class="muted ai-state" aria-live="polite"></p>`;
  const log = $('.chat', root), ta = $('textarea', root), state = $('.ai-state', root), sugs = $('.sugs', root);
  const sendB = $('[type=submit]', root), stopB = $('[data-stop]', root);
  const hist = opts.hist, save = opts.save || (() => {});
  let ctl = null;
  const near = () => log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  const bottom = () => { log.scrollTop = log.scrollHeight; };
  const add = (role, text, cls = '') => {
    const d = document.createElement('div'); d.className = `msg ${role === 'user' ? 'user' : 'bot'} ${cls}`;
    if (role === 'user') d.textContent = text; else d.innerHTML = md(text);
    log.append(d); bottom(); return d;
  };
  const draw = () => {
    log.innerHTML = '';
    if (opts.greeting) opts.greetEl = add('assistant', opts.greeting, 'hello');
    hist.forEach(m => add(m.role, m.content));
    sugs.innerHTML = hist.length ? '' : (opts.suggestions || []).map(x => `<button class="chip" type="button">${esc(x)}</button>`).join('');
  };
  const busy = on => { sendB.hidden = on; stopB.hidden = !on; };
  const send = async text => {
    if (ctl) return;
    sugs.innerHTML = '';
    hist.push({ role: 'user', content: text }); add('user', text);
    const out = add('assistant', '', 'typing'); let acc = '';
    state.textContent = t('ai.thinking'); ctl = new AbortController(); busy(true);
    try {
      const r = await fetch('/api/ai/chat', { method: 'POST', signal: ctl.signal, headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: hist, context: opts.context || null }) });
      if (!r.ok) throw new Error(await r.text());
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = '';
      while (true) {
        const { value, done } = await rd.read(); if (done) break; buf += dec.decode(value, { stream: true });
        let i; while ((i = buf.indexOf('\n\n')) >= 0) {
          const blk = buf.slice(0, i); buf = buf.slice(i + 2); let ev = 'message', data = '';
          for (const l of blk.split('\n')) { if (l.startsWith('event:')) ev = l.slice(6).trim(); else if (l.startsWith('data:')) data += l.slice(5).trim(); }
          if (!data) continue; const v = JSON.parse(data);
          if (ev === 'sources') {
            if (v.length && !opts.context) { const sp = document.createElement('div'); sp.className = 'srcs'; sp.innerHTML = t('ai.sources') + ' ' + v.map(x => `<a href="${srcHref(x.slug)}">${x.slug.startsWith('wiki:') ? (t('ai.wikipedia') + ' ') : x.slug.startsWith('mda:') ? 'MDA Wiki: ' : ''}${esc(x.title)}</a>`).join(' · '); out.after(sp); }
          } else if (ev === 'error') throw new Error(v);
          else if (ev === 'message') { const stick = near(); acc += v; out.innerHTML = md(acc); out.classList.remove('typing'); state.textContent = ''; if (stick) bottom(); }
        }
      }
      hist.push({ role: 'assistant', content: acc || '…' });
    } catch (e) {
      if (e.name === 'AbortError') { if (acc) hist.push({ role: 'assistant', content: acc }); else { hist.pop(); out.remove(); } }
      else { out.classList.add('err'); out.textContent = '⚠ ' + e.message; hist.pop(); }
    }
    out.classList.remove('typing'); ctl = null; busy(false); state.textContent = ''; save();
  };
  const grow = () => { ta.style.height = 'auto'; ta.style.height = Math.min(ta.scrollHeight + 2, 160) + 'px'; ta.style.overflowY = ta.scrollHeight > 160 ? 'auto' : 'hidden'; };
  const submit = () => { const v = ta.value.trim(); if (!v || ctl) return; ta.value = ''; grow(); send(v); };
  $('form', root).onsubmit = e => { e.preventDefault(); submit(); };
  ta.oninput = grow;
  ta.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); } };  // Shift+Enter: nova linha
  stopB.onclick = () => ctl?.abort();
  sugs.onclick = e => { const b = e.target.closest('.chip'); if (b) send(b.textContent); };
  draw();
  return {
    send, state, focus: () => { if (matchMedia('(pointer: fine)').matches) ta.focus(); },  // no celular não abre o teclado sozinho
    reset() { ctl?.abort(); hist.length = 0; save(); draw(); ta.focus(); },
    greet(text) { if (opts.greetEl) { opts.greetEl.innerHTML = md(text); opts.greetEl.classList.remove('typing'); } opts.greeting = text; },
    stop: () => ctl?.abort(),
  };
}

async function aiView() {
  const s = await api('ai/status'), llamaCmd = s.binary ? '' : await hint('llama');
  view().innerHTML = `<div class="ai-page">
    <div class="row ai-head"><div class="grow"><h1>${t('nav.ai')}</h1><p class="sub">${t('ai.sub')}</p></div>
      <button class="btn" id="newc" title="${t('ai.new')}">＋ <span>${t('ai.new')}</span></button></div>
    ${!s.enabled ? `<p class="note">${t('ai.disabled')}</p>` : ''}${!s.binary ? `<p class="note">${t('ai.install')}<br><code>${esc(llamaCmd)}</code></p>` : ''}
    <div id="chat"></div>
    <p class="muted small ai-warn">${t('ai.warn')} <span class="keys">${t('ai.keys')}</span></p></div>`;
  const hist = store.get('aihist', []);
  const c = chatBox($('#chat'), {
    hist, save: () => store.set('aihist', hist.slice(-20)), greeting: t('ai.hello'),
    suggestions: [t('ai.sug1'), t('ai.sug2'), t('ai.sug3'), t('ai.sug4')],
  });
  $('#newc').onclick = () => c.reset();
  c.focus();
  const st = async () => { const x = await api('ai/status'); if (!['ready', 'stopped'].includes(x.state) && !c.state.textContent.startsWith('⚠')) c.state.textContent = `${t('ai.state.' + x.state)} ${x.msg || ''}`; };
  later(st, 2000);
}

/* janela de conversa sobre o guia aberto: já entrega o guia à IA e pergunta como ajudar */
const popHist = {};  // conversa de cada guia, enquanto a página estiver aberta
function askPopup(g) {
  if ($('#aipop')) return $('#aipop textarea')?.focus();
  const ov = document.createElement('div');
  ov.id = 'aipop'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-label', t('ai.about') + ': ' + g.title);
  ov.innerHTML = `<div class="pop-head"><span class="grow"><b>✦ ${t('nav.ai')}</b><span class="muted">${esc(g.title)}</span></span>
      <button class="fs-b" data-new title="${t('ai.new')}" aria-label="${t('ai.new')}">＋</button>
      <button class="fs-b" data-close aria-label="${t('close')}">✕</button></div>
    <div class="pop-body"></div><p class="muted pop-foot">${t('ai.warn')}</p>`;
  document.body.append(ov);
  const hist = popHist[g.slug] ??= [];
  const c = chatBox($('.pop-body', ov), { hist, context: g.slug, greeting: t('ai.reading') });
  $('.msg.hello', ov)?.classList.add('typing');
  const close = () => { c.stop(); document.removeEventListener('keydown', onKey); ov.remove(); };
  const onKey = e => { if (e.key === 'Escape' && !$('#lbox')) close(); };
  document.addEventListener('keydown', onKey);
  $('[data-close]', ov).onclick = close;
  $('[data-new]', ov).onclick = () => { c.reset(); c.greet(t('ai.how_help').replace('{t}', g.title)); };
  c.focus();
  // liga o modelo e faz ele ler o guia agora: a primeira resposta já sai rápida
  const ready = () => c.greet(t('ai.how_help').replace('{t}', g.title));
  const fail = msg => { c.greet('⚠ ' + msg); $('.msg.hello', ov)?.classList.add('err'); };
  post('ai/warm', { context: g.slug }).then(function tick(w) {
    if (!ov.isConnected) return;
    if (w.state === 'ready') return ready();
    if (w.state === 'error') return fail(w.msg);
    if (w.ai_state === 'downloading') c.greet(`${t('ai.reading')}\n\n*${t('ai.state.downloading')} ${w.ai_msg || ''}*`);
    $('.msg.hello', ov)?.classList.add('typing');
    setTimeout(() => api('ai/warm?context=' + encodeURIComponent(g.slug)).then(tick, e => fail(e.message)), 800);
  }, e => fail(e.message));
}
