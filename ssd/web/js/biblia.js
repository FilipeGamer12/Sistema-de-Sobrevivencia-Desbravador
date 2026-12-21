'use strict';
/* S.S.D. — Bíblia. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- bíblia ---------- */
async function bible() {
  const vs = await api('bible/versions');
  const inst = vs.versions.filter(v => v.installed);
  if (!inst.length || location.hash.includes('instalar')) return bibleInstall(vs);
  let s = Object.assign({ version: inst[0].id, book: 43, chapter: 1 }, store.get('bible', {}));
  if (!inst.find(v => v.id === s.version)) s.version = inst[0].id;
  const books = await api('bible/books?version=' + s.version);
  const bk = id => books.find(b => b.id === id);
  view().innerHTML = `<h1>${t('nav.bible')}</h1>
    <div class="row" style="margin:.75rem 0 1rem">
      <select id="v" aria-label="${t('bible.version')}">${inst.map(v => `<option value="${v.id}" ${v.id === s.version ? 'selected' : ''}>${esc(v.name)} — ${esc(v.style)}</option>`).join('')}</select>
      <select id="b" aria-label="${t('bible.book')}">${['AT', 'NT'].map(tt => `<optgroup label="${t('bible.' + tt)}">${books.filter(b => b.testament === tt).map(b => `<option value="${b.id}" ${b.id === s.book ? 'selected' : ''}>${esc(b.name)}</option>`).join('')}</optgroup>`).join('')}</select>
      <select id="c" aria-label="${t('bible.chapter')}"></select>
      <button class="btn" id="prev" aria-label="${t('prev')}">←</button><button class="btn" id="next" aria-label="${t('next')}">→</button>
      <input type="search" id="q" class="grow" placeholder="${t('bible.search')}" aria-label="${t('bible.search')}">
      <a class="btn" href="#/biblia/instalar">${t('bible.more')}</a></div>
    <div id="text"></div>`;
  const save = () => store.set('bible', s);
  const fillCh = () => { $('#c').innerHTML = Array.from({ length: bk(s.book).chapters }, (_, i) => `<option ${i + 1 === s.chapter ? 'selected' : ''}>${i + 1}</option>`).join(''); };
  const load = async () => {
    fillCh(); save();
    const d = await api(`bible/chapter?version=${s.version}&book=${s.book}&chapter=${s.chapter}`);
    $('#text').innerHTML = `<h2>${esc(d.book)} ${d.chapter}</h2>` + d.images.map(i => `<figure class="engr"><img alt="${esc(i.title)}" src="/api/bible/img/${encodeURIComponent(i.src)}" loading="lazy"><figcaption>${esc(i.title)} — ${t('bible.gustave_dore')}</figcaption></figure>`).join('') +
      `<div class="verses">${d.verses.map(v => `<p id="v${v.verse}"><sup data-v="${v.verse}" title="${t('bible.compare')}">${v.verse}</sup>${esc(v.text)}</p>`).join('')}</div>`;
    window.scrollTo(0, 0); view().scrollTo(0, 0);
  };
  $('#v').onchange = async e => { s.version = e.target.value; save(); location.reload(); };
  $('#b').onchange = e => { s.book = +e.target.value; s.chapter = 1; load(); };
  $('#c').onchange = e => { s.chapter = +e.target.value; load(); };
  const step = d => { s.chapter += d; if (s.chapter < 1) { s.book = Math.max(1, s.book - 1); s.chapter = bk(s.book).chapters; } else if (s.chapter > bk(s.book).chapters) { s.book = Math.min(66, s.book + 1); s.chapter = 1; } $('#b').value = s.book; load(); };
  $('#prev').onclick = () => step(-1); $('#next').onclick = () => step(1);
  $('#text').onclick = async e => {
    const sup = e.target.closest('sup'); if (!sup) return;
    const p = sup.parentElement, old = p.querySelector('.cmp'); if (old) return old.remove();
    const r = await api(`bible/compare?book=${s.book}&chapter=${s.chapter}&verse=${sup.dataset.v}`);
    const names = Object.fromEntries(vs.versions.map(v => [v.id, v.name]));
    p.insertAdjacentHTML('beforeend', `<div class="cmp">${r.filter(x => x.version !== s.version).map(x => `<b>${esc(names[x.version] || x.version)}:</b> ${esc(x.text)}`).join('<br>')}</div>`);
  };
  let timer;
  $('#q').oninput = e => { clearTimeout(timer); timer = setTimeout(async () => {
    const q = e.target.value.trim(); if (!q) return load();
    const r = await api(`bible/search?version=${s.version}&q=${encodeURIComponent(q)}`);
    const safe = x => esc(x).replace(/&lt;mark&gt;/g, '<mark>').replace(/&lt;\/mark&gt;/g, '</mark>');
    $('#text').innerHTML = `<h2>${r.results.length} ${t('bible.results')}</h2><div class="verses">${r.results.map(x => `<p><b><a href="#/biblia" data-go="${x.book}:${x.chapter}">${esc(x.ref)}</a></b> ${r.kind === 'ref' ? esc(x.text) : safe(x.text)}</p>`).join('')}</div>`;
  }, 300); };
  $('#text').addEventListener('click', e => { const a = e.target.closest('[data-go]'); if (!a) return; e.preventDefault(); [s.book, s.chapter] = a.dataset.go.split(':').map(Number); $('#q').value = ''; $('#b').value = s.book; load(); });
  load();
}
async function bibleInstall(vs) {
  const draw = (vs) => {
    view().innerHTML = `<h1>${t('bible.install')}</h1><p class="sub">${t('bible.install_help')}</p>` + vs.versions.map(v => {
      const tk = vs.tasks[v.id] || {};
      return `<div class="region"><div class="grow"><b>${esc(v.name)}</b> <span class="pill">${esc(v.style)}</span><br><span class="muted">${esc(v.license)}</span>
        ${tk.state === 'running' ? `<br><progress ${tk.total ? `value="${tk.done}" max="${tk.total}"` : ''}></progress><span class="muted">${esc(tk.msg)}</span>` : ''}
        ${tk.state === 'error' ? `<br><span class="note">${esc(tk.msg)}</span>` : ''}</div>
        ${v.installed ? `<span class="pill">${t('installed')}</span>` : `<button class="btn primary" data-i="${v.id}" ${tk.state === 'running' ? 'disabled' : ''}>${t('install')}</button>`}</div>`; }).join('') +
      (() => { const im = vs.images, tk = im.task || {}; return `<div class="region"><div class="grow"><b>${t('bible.images')}</b> <span class="pill">${im.installed}/${im.total}</span><br><span class="muted">${t('bible.images_help')}</span>
        ${tk.state === 'running' ? `<br><progress value="${tk.done}" max="${tk.total || 1}"></progress><span class="muted">${esc(tk.msg)}</span>` : ''}${tk.state === 'error' ? `<br><span class="note">${esc(tk.msg)}</span>` : ''}</div>
        ${im.installed >= im.total ? `<span class="pill">${t('installed')}</span>` : `<button class="btn primary" data-i="images" ${tk.state === 'running' ? 'disabled' : ''}>${t('download')}</button>`}</div>`; })() +
      `<p style="margin-top:1rem"><a href="#/biblia">← ${t('bible.read')}</a></p>`;
    view().querySelectorAll('[data-i]').forEach(b => b.onclick = async () => { await post('bible/install', { id: b.dataset.i }); poll(); });
  };
  const poll = async () => { const x = await api('bible/versions'); draw(x); };
  draw(vs); later(poll, 1500);
}
