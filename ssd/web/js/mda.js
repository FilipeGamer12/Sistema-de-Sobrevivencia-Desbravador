'use strict';
/* S.S.D. — MDA Wiki. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- MDA Wiki (mda.wiki.br): online quando há internet; cada página aberta fica salva para ler offline ---------- */
async function mdaView(arg) {
  const slug = arg[0];
  view().innerHTML = `<div class="row"><h1 class="grow">${t('nav.mda')}</h1><span class="pill" id="mdst"></span></div>
    <div class="msearch mda-search" role="search"><input type="search" id="mdq" autocomplete="off" placeholder="${t('mda.buscar_mda_wiki')}" aria-label="${t('mda.buscar_mda_wiki_2')}"></div>
    <div class="mres mda-res" id="mdres" hidden></div><div id="mdbody"><p class="muted">${t('mda.carregando')}</p></div>`;
  const body = $('#mdbody'), q = $('#mdq'), res = $('#mdres'), st = $('#mdst');
  const when = ts => new Date(ts * 1000).toLocaleDateString('pt-BR');
  const item = (x, saved) => `<li><a href="#/mda/${encodeURIComponent(x.slug)}">${esc(x.title)}</a>${saved ? ' <span class="saved-mark" title="' + t('mda.salva_neste') + '">✓</span>' : ''}</li>`;

  // busca: no site quando há internet, nas páginas salvas quando não há
  let timer, seq = 0;
  q.oninput = () => { clearTimeout(timer); timer = setTimeout(async () => {
    const text = q.value.trim(), my = ++seq; if (text.length < 2) { res.hidden = true; return; }
    const r = await api('mda/search?q=' + encodeURIComponent(text)); if (my !== seq) return;
    res.innerHTML = (r.online ? '' : `<p class="mr muted">${t('mda.sem_internet_buscando')}</p>`) + (r.items.length ? r.items.map(x =>
      `<a class="mr" href="#/mda/${encodeURIComponent(x.slug)}"><b>${esc(x.title)}${x.saved ? ' <span class="saved-mark">✓</span>' : ''}</b><span>${esc(x.description || '')}</span></a>`).join('')
      : `<p class="mr muted">${t('none')}</p>`);
    res.hidden = false; }, 300); };
  q.onkeydown = e => { if (e.key === 'Enter') { const a = res.querySelector('a.mr'); if (a) location.hash = a.getAttribute('href'); } if (e.key === 'Escape') res.hidden = true; };

  if (!slug) {   // início: atalhos e páginas salvas (filtro, ordem, grupos por categoria, excluir)
    body.innerHTML = `<p class="muted">${t('mda.wiki_dos_desbravadores')} (<a href="https://mda.wiki.br" target="_blank" rel="noopener">mda.wiki.br</a>).
        ${t('mda.com_internet_paginas')}</p>
      <p class="row"><a class="btn primary" href="#/mda/Especialidades">${t('home.modules')}</a><a class="btn" href="#/mda/Classes">${t('mda.classes')}</a><a class="btn" href="#/mda/Clube-de-Desbravadores">${t('mda.clube_desbravadores')}</a><a class="btn" href="#/mda/Clube-de-Aventureiros">${t('mda.clube_aventureiros')}</a></p>
      <section class="mda-lib"><div class="mda-lib-head"><h2 class="grow">${t('mda.paginas_salvas_2')}</h2><span class="muted" id="mdcount"></span></div>
      <div class="mda-tools" id="mdtools"><input type="search" id="mdf" placeholder="${t('mda.filtrar_paginas_salvas')}" aria-label="${t('mda.filtrar_paginas_salvas_2')}">
        <select id="mdsort" aria-label="${t('mda.ordem')}"><option value="cat">${t('mda.por_categoria')}</option><option value="az">A a Z</option><option value="new">${t('mda.mais_recentes')}</option></select>
        <label class="mda-all"><input type="checkbox" id="mdall"> ${t('mda.selecionar_todas')}</label>
        <button class="btn danger" id="mddelsel" disabled>🗑 ${t('mda.excluir_selecionadas')}</button></div>
      <div id="mdl"></div></section>`;
    let pages = [], sort = store.get('mdaSort', 'cat');
    $('#mdsort').value = sort;
    const sel = () => [...$('#mdl').querySelectorAll('input[data-s]:checked')].map(x => x.dataset.s);
    const upd = () => { const n = sel().length; $('#mddelsel').disabled = !n; $('#mddelsel').textContent = n ? `🗑 ${t('map.excluir')} ${n} ${n === 1 ? 'selecionada' : 'selecionadas'}` : '🗑 Excluir selecionadas'; };
    const row = p => `<li class="mda-row"><input type="checkbox" data-s="${esc(p.slug)}" aria-label="${t('mda.selecionar')} ${esc(p.title)}">
        <div class="grow"><a href="#/mda/${encodeURIComponent(p.slug)}"><b>${esc(p.title)}</b></a>${p.description ? `<div class="muted mda-desc">${esc(p.description)}</div>` : ''}</div>
        <span class="muted mda-date" title="${t('mda.salva')}">${when(p.saved)}</span>
        <button class="fs-b mda-del" data-del="${esc(p.slug)}" title="${t('map.excluir')} ${esc(p.title)}" aria-label="${t('map.excluir')} ${esc(p.title)}">🗑</button></li>`;
    const draw = () => {
      const f = $('#mdf').value.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
      const fold = x => x.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
      const list = pages.filter(p => !f || fold(p.title + ' ' + p.categories.join(' ')).includes(f));
      if (!pages.length) { $('#mdtools').hidden = true; $('#mdl').innerHTML = `<p class="muted">${t('mda.nenhuma_pagina_salva')}</p>`; return; }
      if (!list.length) { $('#mdl').innerHTML = `<p class="muted">${t('mda.nada_com_esse')}</p>`; return upd(); }
      if (sort === 'cat') {
        const groups = {};
        for (const p of list) (groups[p.categories.find(c => c !== 'Especialidades') || p.categories[0] || 'Sem categoria'] ??= []).push(p);
        $('#mdl').innerHTML = Object.keys(groups).sort((a, b) => a === 'Sem categoria' ? 1 : b === 'Sem categoria' ? -1 : a.localeCompare(b, 'pt'))
          .map(g => `<details class="mda-group" open><summary><b>${esc(g)}</b> <span class="muted">(${groups[g].length})</span></summary><ul class="mda-rows">${groups[g].map(row).join('')}</ul></details>`).join('');
      } else {
        const l = [...list].sort(sort === 'new' ? (a, b) => b.saved - a.saved : (a, b) => a.title.localeCompare(b.title, 'pt'));
        $('#mdl').innerHTML = `<ul class="mda-rows">${l.map(row).join('')}</ul>`;
      }
      $('#mdall').checked = false; upd();
    };
    const load = async () => { const s = await api('mda/saved'); pages = s.pages;
      $('#mdcount').textContent = `${pages.length} ${pages.length === 1 ? t('mda.pagina') : t('guides.pages')} · imagens ${s.media_mb} MB`;
      st.textContent = `${pages.length} ${pages.length === 1 ? t('mda.pagina_salva') : t('mda.paginas_salvas')}`; draw(); };
    const del = async slugs => { await post('mda/delete', { slugs }); await load(); };
    $('#mdf').oninput = draw;
    $('#mdsort').onchange = e => { sort = e.target.value; store.set('mdaSort', sort); draw(); };
    $('#mdall').onchange = e => { $('#mdl').querySelectorAll('li:not([hidden]) input[data-s]').forEach(x => x.checked = e.target.checked); upd(); };
    $('#mdl').onchange = upd;
    $('#mdl').onclick = async e => { const b = e.target.closest('[data-del]'); if (!b) return;
      const p = pages.find(x => x.slug === b.dataset.del); if (confirm(`${t('mda.excluir_copia_salva', { 0: p?.title || b.dataset.del })}`)) await del([b.dataset.del]); };
    $('#mddelsel').onclick = async () => { const s = sel(); if (s.length && confirm(`${t('mda.excluir', { 0: s.length, 1: s.length === 1 ? t('mda.pagina_salva') : t('mda.paginas_salvas') })}`)) await del(s); };
    await load();
    return;
  }

  let p;
  try { p = await api('mda/page?slug=' + encodeURIComponent(slug)); }
  catch (e) { body.innerHTML = `<p class="note">${esc(e.message)}</p><p><a href="#/mda">← ${t('mda.paginas_salvas_2')}</a></p>`; st.textContent = ''; return; }
  if (p.slug !== slug) history.replaceState(null, '', '#/mda/' + encodeURIComponent(p.slug));
  const saved = new Set(p.saved_links);
  st.textContent = p.source === 'online' ? '🌐 Online · salva' : `📦 ${t('mda.offline_salva')} ${when(p.saved)}`;
  const offline = p.source === 'offline';
  const cats = p.categories || [], members = p.category_members || [], rel = p.related_pages || [];
  body.innerHTML = `<p class="mda-nav"><a href="#/mda">← ${t('mda.paginas_salvas_2')}</a>${p.canonical_url ? ` · <a href="${esc(p.canonical_url)}" target="_blank" rel="noopener">${t('mda.abrir_site')}</a>` : ''}</p>
    <article class="prose mda-article"><h1>${esc(p.title)}</h1>${p.html}</article>
    ${members.length ? `<h2>${t('mda.paginas_nesta_categoria', { 0: members.length })}</h2><ul class="mda-list">${members.map(x => item(x, saved.has(x.slug))).join('')}</ul>` : ''}
    ${rel.length ? `<h2>${t('mda.relacionadas')}</h2><ul class="mda-list">${rel.map(x => item(x, saved.has(x.slug))).join('')}</ul>` : ''}
    ${cats.length ? `<p class="mda-cats">${cats.map(c => `<a class="pill" href="#/mda/${encodeURIComponent(c.slug)}">${esc(c.title)}</a>`).join(' ')}</p>` : ''}
    <div class="row mda-actions"><button class="btn primary" id="mdask">✦ ${t('mda.pedir_explicacao')}</button>${offline ? '' : `<button class="btn" id="mdlink">${t('mda.salvar_paginas_ligadas')}</button>`}<button class="btn danger" id="mddel">${t('mda.remover_copia_salva')}</button></div>
    <p class="muted" id="mdtask"></p>`;
  // links para páginas: ✓ nas salvas; sem internet, as não salvas ficam apagadas
  body.querySelectorAll('.mda-article a[data-slug]').forEach(a => { if (saved.has(a.dataset.slug)) a.classList.add('is-saved'); else if (offline) a.classList.add('not-saved'); });
  if (offline) body.querySelectorAll('.mda-list li').forEach(li => { if (!li.querySelector('.saved-mark')) li.classList.add('not-saved'); });
  $('#mddel').onclick = async () => { if (!confirm(`${t('mda.excluir_copia_salva', { 0: p.title })}`)) return; await post('mda/delete', { slugs: [p.slug] }); location.hash = '#/mda'; };
  $('#mdask').onclick = () => askPopup({ slug: 'mda:' + p.slug, title: p.title });
  const watch = async () => { const s = await api('mda/saved'); const k = s.task; if (!$('#mdtask')) return;
    $('#mdtask').textContent = k.state === 'running' ? k.msg : k.state === 'done' ? k.msg : k.state === 'error' ? k.msg : ''; };
  if ($('#mdlink')) $('#mdlink').onclick = async () => { await post('mda/save-linked', { slug: p.slug }); $('#mdlink').disabled = true; watch(); };
  watch(); later(watch, 2000);
}
