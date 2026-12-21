'use strict';
/* S.S.D. — tela inicial. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- início ---------- */
async function home(_, modsP) {
  modsCache.at = 0;  // a tela inicial mostra o estado de cada módulo: busca o mais novo
  const [sys, mods] = await Promise.all([api('system/info'), modules()]);
  const m = Object.fromEntries(mods.map(x => [x.id, x]));
  const status = {
    guides: m.guides?.count ? `${m.guides.count} ${t('home.guides_n')}` : '',
    bible: m.bible?.versions?.length ? m.bible.versions.join(', ').toUpperCase() : t('home.not_installed'),
    maps: m.maps?.maps?.length ? m.maps.maps.join(', ') : t('home.no_maps'),
    wiki: { missing: t('home.ai_missing'), empty: t('home.wiki_empty'), ready: t('home.wiki_ready') }[m.wiki?.state] || '',
    ai: { missing: t('home.ai_missing'), stopped: t('home.ai_off'), ready: t('home.ai_on') }[m.ai?.state] || m.ai?.state || '',
    mesh: { on: t('home.mesh_on'), off: t('home.mesh_off'), missing: t('home.ai_missing') }[m.mesh?.state] || '',
  };
  const items = [['guias', 'guides', 'nav.guides'], ['mapa', 'maps', 'nav.map'], ['ia', 'ai', 'nav.ai'], ['wiki', 'wiki', 'nav.wiki'], ['biblia', 'bible', 'nav.bible'], ['rede', 'mesh', 'nav.net']].filter(([hh]) => can(hh));
  const addr = sys.ips.map(ip => `<code>http://${esc(ip)}:${sys.port}</code>`).join(' ');
  const saddr = sys.https_port ? sys.ips.map(ip => `<code>https://${esc(ip)}:${sys.https_port}</code>`).join(' ') : '';
  const h = new Date().getHours(), hi = t(h < 12 ? 'home.morning' : h < 18 ? 'home.afternoon' : 'home.night');
  const day = new Date().toLocaleDateString('pt-BR', { weekday: 'long', day: 'numeric', month: 'long' }).replace(/^./, c => c.toUpperCase());
  const tip = t(TIPS[Math.floor(Date.now() / 864e5) % TIPS.length]);
  const quick = [['#/guias/00-emergencia', '✚', 'home.q_first', 'alert'], ['#/mapa', '⌖', 'home.q_where', ''], ['#/ia', '✦', 'home.q_ask', ''], ['#/guias/agua', '💧', 'home.q_water', '']].filter(([href]) => can(href.split('/')[1]));
  view().innerHTML = `<section class="hero"><svg class="emb" viewBox="0 0 40 40" aria-hidden="true"><path d="M20 3 37 35H3z" fill="#f2b705"/><path d="M20 11 30 30H10z" fill="#c8102e"/><path d="M20 19l4.5 8.5h-9z" fill="#fff"/></svg><div class="grow"><p class="hello">${hi}! <span>${esc(day)}</span></p>
      <h1>S.S.D.</h1><p class="full">${t('brand.full')}</p><p class="sub">${t('home.sub')}</p></div>
      <div class="hpos" id="hpos"></div></section>
    <h2>${t('home.quick')}</h2>
    <div class="quick">${quick.map(([href, ic, k, cls]) => `<a class="qa ${cls}" href="${href}"><i aria-hidden="true">${ic}</i>${t(k)}</a>`).join('')}</div>
    <h2>${t('home.modules')}</h2>
    <div class="cards">${items.map(([hh, id, nk]) => `<a class="card" href="#/${hh}"><i class="ic" aria-hidden="true">${ICON[hh]}</i>
      <b>${t(nk)}</b><span class="desc">${t('home.desc.' + id)}</span><span class="pill">${esc(status[id])}</span></a>`).join('')}</div>
    <div class="tip"><b>🧭 ${t('home.tip')}</b><p>${esc(tip)}</p></div>
    <h2>${t('home.share')}</h2><p class="muted">${t('home.share_help')}</p>
    <p>${addr || t('home.no_net')} ${sys.host === '127.0.0.1' ? `<span class="pill">${t('home.local_only')}</span>` : ''}</p>
    ${saddr && addr ? `<p class="muted">${t('home.https')}<br>${saddr}</p>` : ''}
    ${sys.firewall === 'blocked' ? `<p class="note">${t('home.firewall')}</p>` : ''}`;
  api('gps/status').then(g => { const el = $('#hpos'); if (!el) return;
    el.innerHTML = g.fix ? `<b>📍 ${t('home.pos_ok')}</b><span>${g.fix.lat.toFixed(4)}, ${g.fix.lon.toFixed(4)}</span>` : `<b>📍 ${t('home.pos_none')}</b><a href="#/mapa">${t('home.q_where')}</a>`; }).catch(() => {});
}

const TIPS = ['tip.1', 'tip.2', 'tip.3', 'tip.4', 'tip.5', 'tip.6', 'tip.7', 'tip.8'];  // textos em locales/pt_BR.json
