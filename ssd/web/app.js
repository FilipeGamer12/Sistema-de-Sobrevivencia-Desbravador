'use strict';
/* S.S.D. — interface. JS puro, sem dependências nem etapa de build.
   app.js: utilidades, menu, rotas e a partida. Cada tela fica no seu arquivo em js/ (ver index.html). */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let T = {};
// texto da interface (locales/pt_BR.json); {nome} no texto é trocado pelo valor em v
const t = (k, v) => { const s = T[k] ?? k; return v ? s.replace(/\{(\w+)\}/g, (m, n) => (n in v ? v[n] : m)) : s; };
// comando de instalação certo para o sistema do computador da estação (Windows, macOS ou a distribuição Linux)
let HINTS = null;
const hint = async k => { HINTS ??= api('system/info').then(i => i.hints || {}, () => ({})); return (await HINTS)[k] || ''; };
const view = () => $('#view');
const cleanups = [];
/* consulta periódica que dorme com a aba escondida ou o celular bloqueado (poupa CPU, bateria e o servidor) */
const later = (fn, ms) => {
  let busy = false;
  const tick = async () => { if (document.hidden || busy) return; busy = true; try { await fn(); } catch {} finally { busy = false; } };
  const id = setInterval(tick, ms);
  const onVis = () => { if (!document.hidden) tick(); };  // ao voltar, atualiza na hora
  document.addEventListener('visibilitychange', onVis);
  cleanups.push(() => { clearInterval(id); document.removeEventListener('visibilitychange', onVis); });
  return id;
};

async function api(path, opts = {}) {
  const r = await fetch('/api/' + path, { ...opts, headers: { ...(opts.headers || {}), 'X-SSD-Client': CLIENT } });
  if (!r.ok) throw new Error((await r.text()) || r.status);
  return r.json();
}
const post = (p, body) => api(p, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
const store = { get: (k, d) => { try { return JSON.parse(localStorage.getItem('ssd.' + k)) ?? d; } catch { return d; } },
                set: (k, v) => { try { localStorage.setItem('ssd.' + k, JSON.stringify(v)); } catch {} } };
/* identificador deste aparelho (cada celular/computador tem a própria localização no servidor) */
const CLIENT = (() => { let id = store.get('cid'); if (!id) { id = Date.now().toString(36) + Math.random().toString(36).slice(2, 10); store.set('cid', id); } return id; })();
const loadScript = src => new Promise((ok, no) => { const s = document.createElement('script'); s.src = src; s.onload = ok; s.onerror = no; document.head.append(s); });
const loadCss = href => { const l = document.createElement('link'); l.rel = 'stylesheet'; l.href = href; document.head.append(l); };
const mb = n => n >= 1000 ? (n / 1000).toFixed(1) + ' GB' : n + ' MB';

/* ---------- markdown mínimo (já escapado) ---------- */
function md(src) {
  const img = (alt, src) => /^(\/|https?:\/\/|[\w.-]+\/)/.test(src) && !/^\/\//.test(src)
    ? `<img src="${/^(\/|https?:)/.test(src) ? src : '/api/guides/files/' + src}" alt="${alt}" loading="lazy">` : alt;
  const inline = s => s.replace(/!\[([^\]]*)\]\(([^)\s]+)\)/g, (_, a, b) => img(a, b)).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>').replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>').replace(/`(.+?)`/g, '<code>$1</code>');
  let out = [], list = null, para = [];
  const endP = () => { if (para.length) out.push('<p>' + inline(para.join(' ')) + '</p>'); para = []; };
  const endL = () => { if (list) out.push(`</${list}>`); list = null; };
  for (const raw of esc(src).split('\n')) {
    const l = raw.trimEnd(); let m;
    if (!l.trim()) { endP(); endL(); }
    else if ((m = l.match(/^(#{1,3})\s+(.*)/))) { endP(); endL(); out.push(`<h${m[1].length}>${inline(m[2])}</h${m[1].length}>`); }
    else if (list && /^\s{2,}\S/.test(l) && !/^\s*([-*]|\d+\.)\s/.test(l)) {  // linha recuada: continua o item da lista
      out[out.length - 1] = out[out.length - 1].replace(/<\/li>$/, ' ' + inline(l.trim()) + '</li>'); }
    else if ((m = l.match(/^\s*[-*]\s+(.*)/))) { endP(); if (list !== 'ul') { endL(); out.push('<ul>'); list = 'ul'; } out.push('<li>' + inline(m[1]) + '</li>'); }
    else if ((m = l.match(/^\s*\d+\.\s+(.*)/))) { endP(); if (list !== 'ol') { endL(); out.push('<ol>'); list = 'ol'; } out.push('<li>' + inline(m[1]) + '</li>'); }
    else if ((m = l.match(/^&gt;\s?(.*)/))) { endP(); endL(); out.push('<blockquote>' + inline(m[1]) + '</blockquote>'); }
    else { endL(); para.push(l.trim()); }
  }
  endP(); endL(); return out.join('\n');
}

/* ---------- estrutura ---------- */
const NAV = [['', 'nav.home'], ['guias', 'nav.guides'], ['biblia', 'nav.bible'], ['wiki', 'nav.wiki'], ['mda', 'nav.mda'], ['mapa', 'nav.map'], ['ceu', 'nav.sky'], ['ia', 'nav.ai'], ['sala', 'nav.room'], ['rede', 'nav.net'], ['ajustes', 'nav.settings']];
const ICON = { sala: '💬', '': '⌂', guias: '✚', biblia: '✝', wiki: 'Ⓦ', mda: '⚜', mapa: '⌖', ceu: '✧', ia: '✦', rede: '⇄', ajustes: '⚙' };
let ACCESS = { local: true, menus: null, all: [] };            // telas liberadas para este aparelho
const can = h => !h || !ACCESS.menus || ACCESS.menus.includes(h);
const MODID = { guias: 'guides', biblia: 'bible', wiki: 'wiki', mda: 'mda', mapa: 'maps', ia: 'ai', rede: 'mesh' };

function drawChrome(mods = []) {
  const st = Object.fromEntries(mods.map(m => [m.id, m.state]));
  $('#sos').innerHTML = `<span>${t('sos.label')}</span><a href="tel:192">${t('sos.samu')}</a><a href="tel:193">${t('sos.fire')}</a><a href="tel:190">${t('sos.police')}</a><a href="tel:199">${t('sos.civil')}</a><a class="first" href="#/guias/00-emergencia">${t('sos.first')}</a>`;
  const cur = location.hash.split('/')[1] || '';
  const curNav = NAV.find(([h]) => h === cur); $('#tbtitle').textContent = cur && curNav ? t(curNav[1]) : '';
  $('#rail').innerHTML = `<a class="brand" href="#/"><svg class="emb" viewBox="0 0 40 40" aria-hidden="true"><path d="M20 3 37 35H3z" fill="#f2b705"/><path d="M20 11 30 30H10z" fill="#c8102e"/><path d="M20 19l4.5 8.5h-9z" fill="#fff"/></svg><span><b>S.S.D.</b><small>${t('brand.full')}</small></span></a>` + NAV.filter(([h]) => can(h)).map(([h, k]) =>
    `<a href="#/${h}" title="${t(k)}" ${cur === h ? 'aria-current="page"' : ''}><i class="ic" aria-hidden="true">${ICON[h]}</i><span>${t(k)}</span>${st[MODID[h]] ? `<i class="dot ${st[MODID[h]]}"></i>` : ''}</a>`).join('');
}

/* estado dos módulos (bolinhas do menu): no máximo uma consulta a cada 10 s, sem atrasar a tela */
let modsCache = { at: 0, data: [], p: null };
function modules() {
  if (Date.now() - modsCache.at < 10000) return Promise.resolve(modsCache.data);
  return modsCache.p ??= api('modules').then(d => (modsCache = { at: Date.now(), data: d, p: null }, d))
    .catch(() => (modsCache.p = null, modsCache.data));
}

async function route() {
  cleanups.splice(0).forEach(f => f());
  const [, name = '', ...rest] = location.hash.split('/');
  const arg = rest.map(decodeURIComponent);
  drawChrome(modsCache.data);                       // menu na hora, com o último estado conhecido
  const modsP = modules();
  modsP.then(drawChrome);
  if (!can(name)) { location.replace('#/'); return; }  // tela bloqueada para os aparelhos da rede
  const V = { '': home, guias: guides, biblia: bible, wiki: wikiView, mda: mdaView, mapa: mapView, ceu: skyView, ia: aiView, sala: roomView, rede: netView, ajustes: settings };
  try { await (V[name] || home)(arg, modsP); }
  catch (e) { view().innerHTML = `<h1>${t('error')}</h1><p class="note">${esc(e.message)}</p>`; }
  view().focus({ preventScroll: true });
}


/* ---------- início ---------- */
document.addEventListener('DOMContentLoaded', async () => {   // depois de todos os arquivos de js/
  const texts = api('system/i18n');
  modules();  // em paralelo com os textos
  const acc = api('system/access').then(a => { ACCESS = a; }).catch(() => {});
  try { T = await texts; } catch {}
  await acc;
  window.addEventListener('hashchange', route);
  setupMobileChrome();
  route();
});

/* celular: menu em gaveta (☰) e números de emergência no botão SOS */
function setupMobileChrome() {
  const body = document.body, mb = $('#menubtn'), sb = $('#sosbtn');
  const set = (menu, sos) => {
    body.classList.toggle('menu-open', menu); body.classList.toggle('sos-open', sos);
    mb.setAttribute('aria-expanded', menu); sb.setAttribute('aria-expanded', sos);
    mb.setAttribute('aria-label', menu ? t('mobile.fechar_menu') : t('mobile.abrir_menu')); mb.textContent = menu ? '✕' : '☰';
    if (menu) setTimeout(() => $('#rail a[aria-current]')?.focus({ preventScroll: true }), 50);
  };
  mb.onclick = () => set(!body.classList.contains('menu-open'), false);
  sb.onclick = () => set(false, !body.classList.contains('sos-open'));
  $('#scrim').onclick = () => set(false, false);
  $('#rail').addEventListener('click', e => { if (e.target.closest('a')) set(false, false); });
  $('#sos').addEventListener('click', e => { if (e.target.closest('a')) set(false, false); });
  window.addEventListener('hashchange', () => set(false, false));
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && (body.classList.contains('menu-open') || body.classList.contains('sos-open'))) { set(false, false); mb.focus(); } });
  // arrastar a gaveta para a esquerda fecha
  let x0 = null;
  $('#rail').addEventListener('touchstart', e => { x0 = e.touches[0].clientX; }, { passive: true });
  $('#rail').addEventListener('touchend', e => { if (x0 != null && x0 - e.changedTouches[0].clientX > 60) set(false, false); x0 = null; }, { passive: true });
}
