'use strict';
/* S.S.D. — guias, leitor de PDF e imagem ampliada. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- guias ---------- */
async function guides(arg) {
  const cats = await api('guides/categories');
  let cur = store.get('gcat', cats[0]?.id);
  view().innerHTML = `<h1>${t('guides.title')}</h1><p class="sub">${t('guides.sub')}</p>
    <div class="split"><aside><input type="search" id="q" placeholder="${t('guides.search')}" aria-label="${t('guides.search')}" style="width:100%;margin-bottom:.75rem">
    <nav class="cats" id="cats"></nav>
    <details class="imp"><summary>${t('guides.import')}</summary><p class="muted">${t('guides.import_help')}</p>
    <input type="text" id="ptitle" placeholder="${t('guides.import_name')}" aria-label="${t('guides.import_title')}" maxlength="80" style="width:100%;margin-bottom:.4rem">
    <input type="file" id="pfile" accept="application/pdf" aria-label="PDF"><p class="muted" id="pstat"></p></details></aside><section id="pane"></section></div>`;
  const drawCats = () => $('#cats').innerHTML = cats.map(c => `<a href="#/guias" data-cat="${esc(c.id)}" class="${c.id === cur ? 'on' : ''}">${t('cat.' + c.id)}<span class="muted">${c.count}</span></a>`).join('');
  drawCats();
  $('#pfile').onchange = async e => {
    const f = e.target.files[0]; if (!f) return;
    if (!$('#ptitle').value.trim()) { e.target.value = ''; $('#pstat').textContent = t('guides.import_need_name'); $('#ptitle').focus(); return; }
    $('#pstat').textContent = t('guides.uploading');
    try {
      const r = await fetch('/api/guides/import', { method: 'POST', headers: { 'X-Title': encodeURIComponent($('#ptitle').value) }, body: f });
      if (!r.ok) throw new Error(await r.text());
      const tick = async () => { const s = await api('guides/import/status'); $('#pstat').textContent = s.msg || '';
        if (s.state === 'running') setTimeout(tick, 1000); else if (s.state === 'done') setTimeout(() => location.reload(), 800); };
      tick();
    } catch (er) { $('#pstat').textContent = er.message; }
  };
  $('#cats').onclick = e => { const a = e.target.closest('a'); if (!a) return; store.set('gcat', cur = a.dataset.cat); drawCats(); $('#q').value = ''; if (arg[0]) return; e.preventDefault(); showList(); };
  const showList = async () => {
    const l = await api('guides/list?category=' + encodeURIComponent(cur));
    const href = g => g.book ? store.get('bk.' + g.slug.replace(/-p\d+$/, ''), g.slug) : g.slug;  // livro: volta à última página lida
    $('#pane').innerHTML = `<div class="hits">${l.map(g => `<a href="#/guias/${encodeURIComponent(href(g))}"><b>${esc(g.title)}</b>${g.book ? `<span>${t('guides.book')} · ${g.pages} ${t('guides.pages')}</span>` : ''}</a>`).join('')}</div>`;
  };
  let timer;
  $('#q').oninput = e => { clearTimeout(timer); timer = setTimeout(async () => {
    const q = e.target.value.trim(); if (!q) return showList();
    const r = await api('guides/search?q=' + encodeURIComponent(q));
    const safe = s => esc(s).replace(/&lt;mark&gt;/g, '<mark>').replace(/&lt;\/mark&gt;/g, '</mark>');
    $('#pane').innerHTML = r.length ? `<div class="hits">${r.map(x => `<a href="#/guias/${encodeURIComponent(x.slug)}"><b>${esc(x.title)}</b><span>${safe(x.snip)}</span></a>`).join('')}</div>` : `<p class="muted">${t('none')}</p>`;
  }, 250); };
  if (!arg[0]) return showList();
  $('.split').classList.add('reading');
  const g = await api('guides/get?slug=' + encodeURIComponent(arg[0]));
  cur = g.category; store.set('gcat', cur); drawCats();
  const ask = `<p class="row" style="margin-top:1.5rem"><button class="btn" data-ask>✦ ${t('guides.ask_ai')}</button></p>`;
  if (g.pdf_url) {  // página de livro importado: mostra a própria página do PDF
    const link = (s, txt) => s ? `<a class="btn" href="#/guias/${encodeURIComponent(s)}">${txt}</a>` : `<span class="btn" aria-disabled="true">${txt}</span>`;
    $('#pane').innerHTML = `<p><a href="#/guias">← ${t('back')}</a></p><h1 class="pdf-title">${esc(g.title)}</h1>
      <div class="pager">${link(g.prev, '‹ ' + t('guides.prev'))}<span class="muted">${g.page} / ${g.pages}</span>${link(g.next, t('guides.next') + ' ›')}
        <button class="btn" id="fsbtn" title="${t('guides.fullscreen')} (F)">⛶ ${t('guides.fullscreen')}</button></div>
      <div class="pdfpage" id="pdfpage"><p class="muted">${t('guides.loading_page')}</p></div>
      <div class="pager">${link(g.prev, '‹ ' + t('guides.prev'))}${link(g.next, t('guides.next') + ' ›')}</div>${ask}`;
    store.set('bk.' + g.slug.replace(/-p\d+$/, ''), g.slug);
    const onKey = e => { if (e.target.closest?.('input,textarea') || $('#pdffs, #lbox, #aipop, #unpop')) return;
      if (e.key === 'f' || e.key === 'F') return pdfFullscreen(g);
      const s = e.key === 'ArrowLeft' ? g.prev : e.key === 'ArrowRight' ? g.next : null; if (s) location.hash = '#/guias/' + encodeURIComponent(s); };
    document.addEventListener('keydown', onKey); cleanups.push(() => document.removeEventListener('keydown', onKey));
    $('#fsbtn').onclick = () => pdfFullscreen(g);
    showPdfPage(g, $('#pdfpage'));
  } else {
    $('#pane').innerHTML = `<p><a href="#/guias">← ${t('back')}</a></p><article class="prose"><h1>${esc(g.title)}</h1>${md(g.body)}</article>
      ${g.category === 'livro' ? `<p class="note">${t('guides.reimport')}</p>` : ''}${ask}
      <p class="muted">${t('guides.disclaimer')}</p>`;
  }
  $('[data-ask]').onclick = () => askPopup(g);
  cleanups.push(() => $('#aipop')?.remove());
}

/* página de PDF com o pdf.js (baixado uma vez, servido localmente) */
const PDFJS = '/api/maps/vendor/pdfjs/';
const pdfDocs = {};
async function showPdfPage(g, box) {
  const vs = await api('guides/viewer');
  if (!vs.installed) {
    box.innerHTML = `<div class="note">${t('guides.viewer_help')} <button class="btn primary" id="pdfv">${t('guides.viewer_btn')}</button> <span class="muted" id="pdfvs"></span></div>`;
    $('#pdfv').onclick = async () => {
      $('#pdfv').disabled = true; await post('guides/viewer/install');
      const tick = async () => { const s = await api('guides/viewer'); $('#pdfvs') && ($('#pdfvs').textContent = s.task.msg || '');
        if (s.installed) return showPdfPage(g, box); if (s.task.state === 'running') setTimeout(tick, 800); else $('#pdfv') && ($('#pdfv').disabled = false); };
      tick();
    };
    return;
  }
  try {
    const cv = await renderPdfPage(g.pdf_url, g.page, Math.min(box.clientWidth || 800, 1000), Infinity, g.title);
    if (box.isConnected) box.replaceChildren(cv);
  } catch (e) {
    box.innerHTML = `<p class="note">${esc(e.message || e)}</p>`;
  }
}

async function pdfDoc(url) {
  if (!window.pdfjsLib) {
    await loadScript(PDFJS + 'pdf.min.js');
    pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS + 'pdf.worker.min.js';
  }
  pdfDocs[url] ??= pdfjsLib.getDocument({ url, standardFontDataUrl: PDFJS + 'standard_fonts/' }).promise;
  try { return await pdfDocs[url]; } catch (e) { delete pdfDocs[url]; throw e; }
}

/* desenha a página n numa caixa de maxW × maxH (pixels CSS), vezes o zoom: imagem nítida da página
   e, por cima, uma camada de texto invisível que permite selecionar e copiar (PDFs digitalizados não têm texto) */
async function renderPdfPage(url, n, maxW, maxH, label, zoom = 1) {
  const doc = await pdfDoc(url);
  const page = await doc.getPage(n);
  const base = page.getViewport({ scale: 1 });
  const css = Math.min(maxW / base.width, maxH / base.height) * zoom;
  const v1 = page.getViewport({ scale: css });
  // nitidez de até 2× a densidade da tela, sem passar de ~16 milhões de pixels (memória do celular)
  const dpr = Math.min(window.devicePixelRatio || 1, 2, Math.sqrt(16e6 / (v1.width * v1.height)));
  const vp = page.getViewport({ scale: css * dpr });
  const box = document.createElement('div'); box.className = 'pdfp';
  box.style.width = Math.floor(v1.width) + 'px'; box.style.height = Math.floor(v1.height) + 'px';
  box.style.setProperty('--scale-factor', css);
  const cv = document.createElement('canvas');
  cv.width = Math.floor(vp.width); cv.height = Math.floor(vp.height);
  cv.setAttribute('role', 'img'); cv.setAttribute('aria-label', label || `p. ${n}`);
  const tl = document.createElement('div'); tl.className = 'textLayer';
  box.append(cv, tl);
  await page.render({ canvasContext: cv.getContext('2d'), viewport: vp }).promise;
  // o texto vem logo depois, sem atrasar a imagem
  page.getTextContent().then(tc => pdfjsLib.renderTextLayer({ textContentSource: tc, container: tl, viewport: v1 }).promise).catch(() => {});
  if (n < doc.numPages) doc.getPage(n + 1).catch(() => {});  // adianta a próxima página
  return box;
}

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
let SBW;  // largura da barra de rolagem (0 no celular)
const scrollbarW = () => SBW ??= (() => { const d = document.createElement('div'); d.style.cssText = 'position:absolute;top:-99px;width:60px;height:60px;overflow:scroll'; document.body.append(d); const w = d.offsetWidth - d.clientWidth; d.remove(); return w; })();

/* leitor em tela cheia: página inteira ou largura; zoom (botões, Ctrl+roda, pinça, teclas + − 0);
   texto selecionável; setas/deslizar trocam de página; Esc sai */
async function pdfFullscreen(g) {
  if ($('#pdffs')) return;
  const book = g.slug.replace(/-p\d+$/, ''), ZMAX = 5;
  let n = g.page, fitWidth = store.get('pdffit', false), zoom = 1, busy = 0;
  const ov = document.createElement('div');
  ov.id = 'pdffs'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-label', g.title);
  ov.innerHTML = `<div class="fs-stage" id="fsstage" tabindex="-1"></div>
    <div class="fs-bar">
      <button class="fs-b" id="fsprev" aria-label="${t('guides.prev')}">‹</button>
      <span id="fsnum"></span>
      <button class="fs-b" id="fsnext" aria-label="${t('guides.next')}">›</button>
      <span class="fs-sep"></span>
      <button class="fs-b" id="fszo" aria-label="${t('zoom.out')}" title="${t('zoom.out')} (−)">−</button>
      <button class="fs-b fs-z" id="fszl" title="${t('zoom.reset')} (0)"></button>
      <button class="fs-b" id="fszi" aria-label="${t('zoom.in')}" title="${t('zoom.in')} (+)">+</button>
      <button class="fs-b" id="fsfit"></button>
      <button class="fs-b" id="fsclose" aria-label="${t('guides.fs_close')}">✕</button>
      <span class="fs-help" title="${t('guides.fs_help')}" aria-label="${t('guides.fs_help')}">?</span>
    </div>`;
  document.body.append(ov);
  const stage = $('#fsstage', ov);
  const label = () => `${g.title.replace(/\d+$/, n)}`;
  // keep = ponto da tela (relativo ao palco) que deve continuar no mesmo lugar depois do zoom
  const draw = async keep => {
    const my = ++busy;
    $('#fsnum', ov).textContent = `${n} / ${g.pages}`;
    $('#fsprev', ov).disabled = n <= 1; $('#fsnext', ov).disabled = n >= g.pages;
    $('#fsfit', ov).textContent = fitWidth ? t('guides.fs_fit_page') : t('guides.fs_fit_width');
    $('#fszl', ov).textContent = Math.round(zoom * 100) + '%';
    $('#fszo', ov).disabled = zoom <= 1; $('#fszi', ov).disabled = zoom >= ZMAX;
    const fx = keep && (stage.scrollLeft + keep.x) / stage.scrollWidth, fy = keep && (stage.scrollTop + keep.y) / stage.scrollHeight;
    stage.classList.toggle('width', fitWidth || zoom > 1);
    try {
      const r = stage.getBoundingClientRect();
      const W = r.width - 8 - (fitWidth ? scrollbarW() : 0), H = r.height - 8;
      const el = await renderPdfPage(g.pdf_url, n, fitWidth ? Math.min(W, 1400) : W, fitWidth ? Infinity : H, label(), zoom);
      if (my !== busy) return;
      stage.replaceChildren(el);
      if (keep) { stage.scrollLeft = fx * stage.scrollWidth - keep.x; stage.scrollTop = fy * stage.scrollHeight - keep.y; }
      else { stage.scrollTop = 0; stage.scrollLeft = (stage.scrollWidth - stage.clientWidth) / 2; }
    } catch (e) { if (my === busy) stage.innerHTML = `<p class="note">${esc(e.message || e)}</p>`; }
  };
  const center = () => ({ x: stage.clientWidth / 2, y: stage.clientHeight / 2 });
  const setZoom = (z, at = center()) => { z = clamp(Math.round(z * 100) / 100, 1, ZMAX); if (z !== zoom) { zoom = z; draw(at); } else preview(zoom, at, 0); };
  // mostra o zoom na hora (esticando a imagem atual) e redesenha nítido quando o gesto para
  let pend = null, pt;
  const preview = (z, at, ms = 160) => {
    z = clamp(z, 1, ZMAX); pend = { z, at };
    const el = stage.firstElementChild;
    if (el?.classList.contains('pdfp')) {
      const er = el.getBoundingClientRect(), sr = stage.getBoundingClientRect();
      el.style.transformOrigin = `${at.x + sr.left - er.left}px ${at.y + sr.top - er.top}px`;
      el.style.transform = z === zoom ? '' : `scale(${z / zoom})`;
    }
    clearTimeout(pt);
    if (ms) pt = setTimeout(() => { const p = pend; pend = null; if (p) setZoom(p.z, p.at); }, ms);
  };
  const go = d => { const m = Math.min(g.pages, Math.max(1, n + d)); if (m !== n) { n = m; draw(); } };
  const close = () => {
    document.removeEventListener('keydown', onKey); removeEventListener('resize', onResize);
    document.removeEventListener('fullscreenchange', onFs);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    ov.remove();
    if (n !== g.page) location.hash = '#/guias/' + encodeURIComponent(`${book}-p${n}`);
  };
  const onKey = e => {
    if (e.ctrlKey && (e.key === '+' || e.key === '=' || e.key === '-' || e.key === '0')) e.preventDefault();  // não deixa o navegador ampliar a janela
    if (e.key === 'Escape') close();
    else if (e.key === '+' || e.key === '=') setZoom(zoom * 1.25);
    else if (e.key === '-' || e.key === '_') setZoom(zoom / 1.25);
    else if (e.key === '0') setZoom(1);
    else if (zoom > 1 && e.key.startsWith('Arrow')) return;  // ampliado: as setas rolam a página
    else if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(-1); }
    else if (e.key === 'ArrowRight' || e.key === 'PageDown' || (e.key === ' ' && !fitWidth && zoom === 1)) { e.preventDefault(); go(1); }
  };
  let rt; const onResize = () => { clearTimeout(rt); rt = setTimeout(() => draw(), 150); };
  const onFs = () => { if (!document.fullscreenElement && $('#pdffs')) close(); };  // saiu com Esc do navegador
  document.addEventListener('keydown', onKey); addEventListener('resize', onResize);
  $('#fsprev', ov).onclick = () => go(-1); $('#fsnext', ov).onclick = () => go(1); $('#fsclose', ov).onclick = close;
  $('#fszi', ov).onclick = () => setZoom(zoom * 1.25); $('#fszo', ov).onclick = () => setZoom(zoom / 1.25); $('#fszl', ov).onclick = () => setZoom(1);
  $('#fsfit', ov).onclick = () => { fitWidth = !fitWidth; zoom = 1; store.set('pdffit', fitWidth); draw(); };
  // roda do mouse: amplia no ponto do cursor · Ctrl + roda: troca de página · Shift + roda: rola a página ampliada
  let acc = 0, accT = 0, turned = 0;
  stage.addEventListener('wheel', e => {
    e.preventDefault();
    const px = e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? stage.clientHeight : 1;
    // a pinça do touchpad chega como Ctrl + roda com passos pequenos e quebrados: continua sendo zoom
    const pinch = e.ctrlKey && Math.abs(e.deltaY) < 50 && !Number.isInteger(e.deltaY);
    if (e.ctrlKey && !pinch) {
      const now = Date.now();
      if (now - accT > 400) acc = 0;
      accT = now; acc += e.deltaY * px;
      if (Math.abs(acc) >= 80 && now - turned > 250) { go(acc > 0 ? 1 : -1); acc = 0; turned = now; }
    } else if (e.shiftKey) {
      // Shift + roda: alguns navegadores já trocam para deltaX
      stage.scrollBy({ left: e.deltaX * px, top: (e.deltaX ? 0 : e.deltaY) * px });
    } else {
      const r = stage.getBoundingClientRect();
      preview((pend?.z ?? zoom) * Math.exp(-e.deltaY * px * (pinch ? 0.01 : 0.0025)), { x: e.clientX - r.left, y: e.clientY - r.top });
    }
  }, { passive: false });
  // botão do meio (roda) pressionado e arrastado: move a página ampliada
  stage.addEventListener('mousedown', e => {
    if (e.button !== 1) return; e.preventDefault();
    const x0 = e.clientX, y0 = e.clientY, l0 = stage.scrollLeft, t0 = stage.scrollTop;
    stage.style.cursor = 'grabbing';
    const mv = ev => { stage.scrollLeft = l0 - (ev.clientX - x0); stage.scrollTop = t0 - (ev.clientY - y0); };
    const up = () => { stage.style.cursor = ''; removeEventListener('mousemove', mv); removeEventListener('mouseup', up); };
    addEventListener('mousemove', mv); addEventListener('mouseup', up);
  });
  // toque: pinça amplia; deslizar para os lados (sem zoom) troca de página
  let sx = 0, sy = 0, pinch = null, pinched = false;
  const dist = e => Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY);
  const mid = e => { const r = stage.getBoundingClientRect(); return { x: (e.touches[0].clientX + e.touches[1].clientX) / 2 - r.left, y: (e.touches[0].clientY + e.touches[1].clientY) / 2 - r.top }; };
  stage.addEventListener('touchstart', e => {
    if (e.touches.length === 2) { pinch = { d: dist(e), z: zoom, at: mid(e) }; pinched = true; }
    else if (e.touches.length === 1) { sx = e.touches[0].clientX; sy = e.touches[0].clientY; pinched = false; }
  }, { passive: true });
  stage.addEventListener('touchmove', e => {
    if (!pinch || e.touches.length !== 2) return;
    e.preventDefault(); pinch.at = mid(e); preview(pinch.z * dist(e) / pinch.d, pinch.at, 600);
  }, { passive: false });
  stage.addEventListener('touchend', e => {
    if (pinch) { if (e.touches.length < 2) { const p = pend; pinch = null; clearTimeout(pt); if (p) { pend = null; setZoom(p.z, p.at); } } return; }
    if (pinched || zoom > 1 || !getSelection().isCollapsed) return;
    const dx = e.changedTouches[0].clientX - sx, dy = e.changedTouches[0].clientY - sy;
    if (Math.abs(dx) > 60 && Math.abs(dx) > 1.5 * Math.abs(dy)) go(dx < 0 ? 1 : -1);
  }, { passive: true });
  draw(); stage.focus({ preventScroll: true });
  // tela cheia de verdade quando o navegador deixa (iPhone e algumas janelas não deixam: fica como sobreposição)
  if (ov.requestFullscreen) ov.requestFullscreen().then(() => document.addEventListener('fullscreenchange', onFs), () => {});
}

/* ---------- ver imagem ampliada (qualquer imagem: guias, Bíblia, Wikipédia) ---------- */
function lightbox(src, alt = '') {
  if ($('#lbox')) return;
  const ov = document.createElement('div');
  ov.id = 'lbox'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true'); ov.setAttribute('aria-label', alt || t('zoom.image'));
  ov.innerHTML = `<div class="lb-stage"><img alt="${esc(alt)}" src="${esc(src)}" draggable="false"></div>
    <div class="fs-bar">
      <button class="fs-b" data-z="out" aria-label="${t('zoom.out')}">−</button>
      <button class="fs-b fs-z" data-z="reset" title="${t('zoom.reset')}">100%</button>
      <button class="fs-b" data-z="in" aria-label="${t('zoom.in')}">+</button>
      ${alt ? `<span class="lb-cap">${esc(alt)}</span>` : ''}
      <button class="fs-b" data-close aria-label="${t('close')}">✕</button>
    </div>`;
  document.body.append(ov);
  const stage = $('.lb-stage', ov), img = $('img', ov), zl = $('[data-z=reset]', ov);
  let z = 1, x = 0, y = 0;
  const apply = () => { img.style.transform = `translate(${x}px,${y}px) scale(${z})`; zl.textContent = Math.round(z * 100) + '%'; stage.classList.toggle('zoomed', z > 1); };
  // at: ponto relativo ao centro do palco que fica parado durante o zoom
  const zoomAt = (nz, at = { x: 0, y: 0 }) => {
    nz = clamp(nz, 1, 10); const k = nz / z;
    x = at.x - (at.x - x) * k; y = at.y - (at.y - y) * k; z = nz;
    if (z === 1) x = y = 0;
    apply();
  };
  const rel = (cx, cy) => { const r = stage.getBoundingClientRect(); return { x: cx - r.left - r.width / 2, y: cy - r.top - r.height / 2 }; };
  const close = () => { document.removeEventListener('keydown', onKey); ov.remove(); };
  const onKey = e => {
    if (e.key === 'Escape') { e.stopPropagation(); close(); }
    else if (e.key === '+' || e.key === '=') zoomAt(z * 1.5);
    else if (e.key === '-') zoomAt(z / 1.5);
    else if (e.key === '0') zoomAt(1);
  };
  document.addEventListener('keydown', onKey);
  ov.querySelector('.fs-bar').onclick = e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.close !== undefined) return close();
    zoomAt(b.dataset.z === 'in' ? z * 1.5 : b.dataset.z === 'out' ? z / 1.5 : 1);
  };
  stage.addEventListener('wheel', e => { e.preventDefault(); zoomAt(z * Math.exp(-e.deltaY * (e.deltaMode ? 0.05 : 0.002)), rel(e.clientX, e.clientY)); }, { passive: false });
  stage.addEventListener('dblclick', e => zoomAt(z > 1 ? 1 : 2.5, rel(e.clientX, e.clientY)));
  // arrastar (mouse ou um dedo) move; dois dedos ampliam
  const pts = new Map(); let pinch = null, moved = false, lastTap = 0;
  stage.addEventListener('pointerdown', e => {
    stage.setPointerCapture(e.pointerId); pts.set(e.pointerId, { x: e.clientX, y: e.clientY }); moved = false;
    if (pts.size === 2) { const [a, b] = [...pts.values()]; pinch = { d: Math.hypot(a.x - b.x, a.y - b.y), z }; }
  });
  stage.addEventListener('pointermove', e => {
    const p = pts.get(e.pointerId); if (!p) return;
    const dx = e.clientX - p.x, dy = e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
    if (Math.abs(dx) + Math.abs(dy) > 2) moved = true;
    if (pinch && pts.size === 2) {
      const [a, b] = [...pts.values()];
      zoomAt(pinch.z * Math.hypot(a.x - b.x, a.y - b.y) / pinch.d, rel((a.x + b.x) / 2, (a.y + b.y) / 2));
    } else if (z > 1) { x += dx; y += dy; apply(); }
  });
  const up = e => {
    pts.delete(e.pointerId); if (pts.size < 2) pinch = null;
    if (e.type !== 'pointerup' || moved || pts.size) return;
    if (e.pointerType === 'touch') {  // toque duplo amplia/volta
      if (Date.now() - lastTap < 300) { zoomAt(z > 1 ? 1 : 2.5, rel(e.clientX, e.clientY)); lastTap = 0; return; }
      lastTap = Date.now();
    }
    if (e.target === stage && z === 1) close();  // toque fora da imagem fecha
  };
  stage.addEventListener('pointerup', up); stage.addEventListener('pointercancel', up);
  $('[data-close]', ov).focus();
}
const ZOOMABLE = '.prose img, .engr img, img.zoomable';
document.addEventListener('click', e => {
  const img = e.target.closest?.(ZOOMABLE); if (!img) return;
  e.preventDefault();
  lightbox(img.currentSrc || img.src, img.alt || img.closest('figure')?.querySelector('figcaption')?.textContent || '');
});
/* imagens dentro de páginas embutidas (Wikipédia): mesmo endereço, então dá para ouvir os cliques lá dentro */
function zoomImagesIn(frame) {
  try {
    const d = frame.contentDocument; if (!d || d.__ssdZoom) return; d.__ssdZoom = true;
    const st = d.createElement('style'); st.textContent = 'img{cursor:zoom-in}'; (d.head || d.documentElement).append(st);
    d.addEventListener('click', e => {
      const img = e.target.closest?.('img'); if (!img || img.naturalWidth < 60 || img.naturalHeight < 60) return;  // ícones abrem normalmente
      e.preventDefault(); e.stopPropagation();
      lightbox(img.currentSrc || img.src, img.alt || '');
    }, true);
  } catch {}
}
