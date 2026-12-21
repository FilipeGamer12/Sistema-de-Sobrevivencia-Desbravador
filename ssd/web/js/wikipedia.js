'use strict';
/* S.S.D. — Wikipédia (arquivos ZIM). Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- wikipédia ---------- */
async function wikiView(arg) {
  const st = await api('wiki/status');
  if (!st.libzim) { view().innerHTML = `<h1>${t('nav.wiki')}</h1><p class="note">${t('wiki.missing')}<br><code>${esc(await hint('libzim'))}</code></p>`; return; }
  if (!st.installed.length || arg[0] === 'gerenciar') return wikiManager(st);
  let cur = store.get('zim', st.installed[0].id); if (!st.installed.find(z => z.id === cur)) cur = st.installed[0].id;
  const direct = arg[0] === 'a' && st.installed.find(z => z.id === arg[1]) ? arg.slice(2).join('/') : '';  // #/wiki/a/<pacote>/<artigo>
  if (direct) cur = arg[1];
  view().innerHTML = `<div class="row"><h1 class="grow">${t('nav.wiki')}</h1>
    ${st.installed.length > 1 ? `<select id="z" aria-label="${t('wiki.which')}">${st.installed.map(z => `<option value="${esc(z.id)}" ${z.id === cur ? 'selected' : ''}>${esc(z.title)}</option>`).join('')}</select>` : ''}
    <button class="btn" id="wask">✦ ${t('guides.ask_ai')}</button><a class="btn" href="#/wiki/gerenciar">${t('wiki.manage')}</a></div>
    <div class="row" style="margin:.5rem 0"><input type="search" id="q" class="grow" placeholder="${t('wiki.search')}" aria-label="${t('wiki.search')}"><button class="btn" id="home">${t('wiki.home')}</button></div>
    <div id="hits" class="hits"></div><iframe id="art" class="wikiframe" title="${t('nav.wiki')}" src="/api/wiki/c/${encodeURIComponent(cur)}${direct ? '/' + direct.split('/').map(encodeURIComponent).join('/') : ''}"></iframe>`;
  // artigo aberto agora (o leitor pode ter seguido links dentro da página)
  const current = () => { try { const f = $('#art').contentWindow; const p = decodeURIComponent(f.location.pathname).replace(/^\/api\/wiki\/c\/[^/]+\//, '');
    return { slug: `wiki:${cur}/${p}`, title: (f.document.title || p).replace(/ [-—|] Wiki.*$/, '') }; } catch { return null; } };
  $('#wask').onclick = () => { const a = current(); if (a) askPopup(a); };
  cleanups.push(() => $('#aipop')?.remove());
  $('#art').addEventListener('load', e => zoomImagesIn(e.target));
  const open = path => { $('#hits').innerHTML = ''; $('#art').src = `/api/wiki/c/${encodeURIComponent(cur)}/${path.split('/').map(encodeURIComponent).join('/')}`; };
  if ($('#z')) $('#z').onchange = e => { store.set('zim', cur = e.target.value); $('#art').src = '/api/wiki/c/' + encodeURIComponent(cur); };
  $('#home').onclick = () => { $('#hits').innerHTML = ''; $('#art').src = '/api/wiki/c/' + encodeURIComponent(cur); };
  let timer;
  $('#q').oninput = e => { clearTimeout(timer); timer = setTimeout(async () => {
    const q = e.target.value.trim(); if (!q) { $('#hits').innerHTML = ''; return; }
    const r = await api(`wiki/s/${encodeURIComponent(cur)}?q=${encodeURIComponent(q)}`);
    $('#hits').innerHTML = r.length ? r.map(x => `<a href="#/wiki" data-p="${esc(x.path)}"><b>${esc(x.title)}</b></a>`).join('') : `<p class="muted">${t('none')}</p>`;
  }, 300); };
  $('#q').onkeydown = e => { if (e.key === 'Enter') { const a = $('#hits [data-p]'); if (a) open(a.dataset.p); } };
  $('#hits').onclick = e => { const a = e.target.closest('[data-p]'); if (!a) return; e.preventDefault(); open(a.dataset.p); };
}
async function wikiManager(st) {
  const libzimCmd = st.libzim ? '' : await hint('libzim');
  view().innerHTML = `<h1>${t('wiki.manage')}</h1><p class="sub">${t('wiki.manage_help')} <span class="pill" id="free">${st.free_gb} GB ${t('free')}</span></p>
    ${st.libzim ? '' : `<p class="note">${t('wiki.missing')} <code>${esc(libzimCmd)}</code></p>`}
    <div id="inst"></div><h2>${t('wiki.catalog')}</h2><div class="row"><input type="search" id="cq" value="wikipedia" class="grow" aria-label="${t('wiki.catalog')}"><button class="btn" id="cs">${t('wiki.find')}</button></div>
    <p class="muted">${t('wiki.flavours')}</p>
    <div id="cat"><p class="muted">${t('wiki.loading')}</p></div><p style="margin-top:1rem">${st.installed.length ? `<a href="#/wiki">← ${t('nav.wiki')}</a>` : ''}</p>`;
  let cat = [];
  const busy = id => st.tasks['zim:' + id]?.state === 'running';
  const drawInst = () => {
    const parts = st.partial.map(p => {
      const k = st.tasks['zim:' + p.id] || {};
      const pct = p.total_mb ? Math.round(100 * p.size_mb / p.total_mb) : 0;
      return `<div class="region"><div class="grow"><b>${esc(p.title)}</b> <span class="pill">${t('wiki.downloading')}</span><br>
        ${k.state === 'running' ? `<progress value="${k.done || pct}" max="100"></progress> <span class="muted">${esc(k.msg || '')}</span>`
          : `<progress value="${pct}" max="100"></progress> <span class="muted">${p.size_mb}${p.total_mb ? (' ' + t('wiki.de') + ' ') + p.total_mb : ''} MB</span>${k.state === 'error' ? `<br><span class="note">${esc(k.msg)}</span>` : ''}`}</div>
        ${k.state === 'running' ? '' : `<button class="btn primary" data-go="${esc(p.id)}">${t('wiki.resume')}</button>`}
        <button class="btn" data-x="${esc(p.id)}">${t('cancel')}</button></div>`;
    }).join('');
    const done = Object.entries(st.tasks).filter(([k, v]) => v.state === 'error' && !st.partial.some(p => 'zim:' + p.id === k))
      .map(([k, v]) => `<p class="note">${esc(k.slice(4))}: ${esc(v.msg)}</p>`).join('');
    $('#inst').innerHTML = (st.installed.length || parts ? `<h2>${t('wiki.installed')}</h2>` : '') +
      st.installed.map(z => `<div class="region"><div class="grow"><b>${esc(z.title)}</b> <span class="pill">${mb(z.size_mb)}</span></div>
        <a class="btn" href="#/wiki/a/${encodeURIComponent(z.id)}">${t('open')}</a><button class="btn danger" data-d="${esc(z.id)}">${t('remove')}</button></div>`).join('') + parts + done;
  };
  const drawCat = () => {
    const have = new Set([...st.installed.map(z => z.id), ...st.partial.map(p => p.id)]);
    $('#cat').innerHTML = cat.length ? cat.map(x => `<div class="region"><div class="grow"><b>${esc(x.title)}</b> <span class="pill">${mb(x.size_mb)}</span> ${x.flavour ? `<span class="pill">${esc(T['flav.' + x.flavour] ?? x.flavour)}</span>` : ''}<br><span class="muted">${esc(x.summary)} · ${esc(x.updated)}${x.articles ? ` · ${(+x.articles).toLocaleString('pt-BR')} ${t('wiki.articles')}` : ''}</span></div>
      ${have.has(x.id) ? `<span class="pill">${st.installed.some(z => z.id === x.id) ? t('wiki.have') : t('wiki.downloading')}</span>`
        : `<button class="btn primary" data-u="${esc(x.url)}" data-i="${esc(x.id)}" data-s="${x.size_mb}" data-t="${esc(x.title)}">${t('download')}</button>`}</div>`).join('') : `<p class="muted">${t('none')}</p>`;
  };
  const refresh = async () => { st = await api('wiki/status'); $('#free').textContent = `${st.free_gb} GB ${t('free')}`; drawInst(); if (cat.length) drawCat(); };
  const load = async () => {
    $('#cat').innerHTML = `<p class="muted">${t('wiki.loading')}</p>`;
    try { const r = await api('wiki/catalog?q=' + encodeURIComponent($('#cq').value)); if (r.error) throw new Error(r.error); cat = r; drawCat(); }
    catch (e) { $('#cat').innerHTML = `<p class="note">${t('wiki.offline')}</p>`; }
  };
  view().addEventListener('click', async e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.u) {
      if (+b.dataset.s > st.free_gb * 1000 * 0.9) return alert(t('wiki.no_space'));
      b.disabled = true; await post('wiki/download', { url: b.dataset.u, id: b.dataset.i, title: b.dataset.t }); refresh();
    } else if (b.dataset.go) { b.disabled = true; await post('wiki/download', { id: b.dataset.go }); refresh(); }
    else if (b.dataset.x) { if (confirm(t('wiki.cancel_confirm'))) { await post('wiki/cancel?id=' + encodeURIComponent(b.dataset.x)); setTimeout(refresh, 800); } }
    else if (b.dataset.d) { if (confirm(t('confirm'))) { await post('wiki/delete?id=' + encodeURIComponent(b.dataset.d)); refresh(); } }
  });
  $('#cs').onclick = load; $('#cq').onkeydown = e => { if (e.key === 'Enter') load(); };
  drawInst(); load();
  let was = 0;
  later(async () => { const n = Object.values(st.tasks).filter(v => v.state === 'running').length; if (n || was) { await refresh(); } was = Object.values(st.tasks).filter(v => v.state === 'running').length; }, 1500);
}
