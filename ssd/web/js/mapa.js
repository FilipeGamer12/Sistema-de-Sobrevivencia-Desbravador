'use strict';
/* S.S.D. — mapas, rotas, navegação e mapas próprios. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- mapas ---------- */
const decodePoly = (str, p = 1e6) => { let i = 0, lat = 0, lon = 0, out = []; while (i < str.length) { for (const k of [0, 1]) { let r = 0, sh = 0, b; do { b = str.charCodeAt(i++) - 63; r |= (b & 31) << sh; sh += 5; } while (b >= 32); const d = (r & 1) ? ~(r >> 1) : r >> 1; if (k) lon += d; else lat += d; } out.push([lon / p, lat / p]); } return out; };
const hav = (a, b) => { const R = 6371000, rad = Math.PI / 180, dLa = (b[1] - a[1]) * rad, dLo = (b[0] - a[0]) * rad; const x = Math.sin(dLa / 2) ** 2 + Math.cos(a[1] * rad) * Math.cos(b[1] * rad) * Math.sin(dLo / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(x)); };

async function mapView(arg) {
  const st = await api('maps/regions');
  if (!st.vendor || !st.regions.some(r => r.installed) || arg[0] === 'gerenciar') return mapManager(st);
  view().innerHTML = `<div class="row"><h1 class="grow">${t('nav.map')}</h1><button class="btn" id="cmbtn">🗺 ${t('map.mapas_proprios')}</button><a class="btn" href="#/mapa/gerenciar">${t('map.manage')}</a></div>
    <div class="mapwrap"><div id="map"></div><div class="maptools">
      <div class="msearch" role="search"><input type="search" id="mq" autocomplete="off" placeholder="${t('map.search')}" aria-label="${t('map.search')}" aria-controls="mres" aria-expanded="false">
        <div class="mres" id="mres" role="listbox" hidden></div></div>
      <div class="box" id="pos"></div><div class="box cm-box" id="cmbox" hidden></div></div>
      <div class="cm-banner" id="cmban" hidden><span></span><button class="btn">${t('cancel')}</button></div>
      <div class="navbar" id="nbar" hidden aria-live="polite"></div><div class="navsheet" id="nav" hidden></div></div>
    <p class="muted">${t('map.help')}</p>`;
  loadCss('/api/maps/vendor/maplibre-gl.css');
  for (const f of ['maplibre-gl.js', 'pmtiles.js', 'basemaps.js']) if (!window[{ 'maplibre-gl.js': 'maplibregl', 'pmtiles.js': 'pmtiles', 'basemaps.js': 'basemaps' }[f]]) await loadScript('/api/maps/vendor/' + f);
  if (!window._pmproto) { window._pmproto = new pmtiles.Protocol(); maplibregl.addProtocol('pmtiles', window._pmproto.tile); }
  const have = st.regions.filter(r => r.installed).sort((a, b) => (a.id === 'mundo-base' ? -1 : b.id === 'mundo-base' ? 1 : b.size_mb - a.size_mb));
  const dark = matchMedia('(prefers-color-scheme: dark)').matches, flavor = basemaps.namedFlavor(dark ? 'dark' : 'light');
  const sources = {}, layers = [];
  have.forEach((r, i) => {
    sources[r.id] = { type: 'vector', url: `pmtiles://${location.origin}/api/maps/tiles/${r.id}.pmtiles`, attribution: '© OpenStreetMap · Protomaps' };
    let ls = basemaps.layers(r.id, flavor, { lang: 'pt' });
    if (i > 0) ls = ls.filter(l => l.type !== 'background');
    if (r.id === 'mundo-base' && have.length > 1) ls = ls.filter(l => l.type !== 'symbol');
    layers.push(...ls.map(l => ({ ...l, id: r.id + ':' + l.id })));
  });
  const focus = have[have.length - 1];
  let center = [-52, -14], zoom = 3.5;
  try { const h = await new pmtiles.PMTiles(sources[focus.id].url.replace('pmtiles://', '')).getHeader(); center = [h.centerLon, h.centerLat]; zoom = Math.max(2, h.centerZoom - 1); } catch {}
  const map = new maplibregl.Map({ container: 'map', center, zoom, attributionControl: { compact: true },
    style: { version: 8, glyphs: location.origin + '/api/maps/vendor/fonts/{fontstack}/{range}.pbf', sprite: location.origin + '/api/maps/vendor/sprites/v4/' + (dark ? 'dark' : 'light'), sources, layers } });
  map.addControl(new maplibregl.NavigationControl({ showCompass: true }), 'top-right');
  cleanups.push(() => map.remove());

  /* mapas próprios (PDF ou imagem) por cima do mapa */
  let cmList = [], calibPick = null;
  const cmBox = $('#cmbox'), cmBan = $('#cmban');
  const styleReady = fn => map.isStyleLoaded() ? fn() : map.once('load', fn);
  const drawOverlays = () => styleReady(() => {
    const want = new Set();
    for (const m of cmList) {
      if (!m.corners || !m.visible) continue;
      const id = 'cm-' + m.id; want.add(id);
      if (map.getSource(id)) map.getSource(id).setCoordinates(m.corners);
      else {
        map.addSource(id, { type: 'image', url: cmImg(m), coordinates: m.corners });
        map.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': m.opacity, 'raster-fade-duration': 0 } }, map.getLayer('route-casing') ? 'route-casing' : undefined);
      }
      map.setPaintProperty(id, 'raster-opacity', m.opacity);
    }
    for (const l of map.getStyle().layers) if (l.id.startsWith('cm-') && !want.has(l.id)) { map.removeLayer(l.id); map.removeSource(l.id); }
  });
  const cmSave = async (m, patch) => { Object.assign(m, await post('maps/custom/update', { id: m.id, ...patch })); drawCm(); drawOverlays(); };
  const cmLoad = async () => { cmList = await api('maps/custom'); drawCm(); drawOverlays(); };
  const cmDims = async m => { if (m.width) return; const im = new Image(); im.src = cmImg(m); await im.decode(); m.width = im.naturalWidth; m.height = im.naturalHeight; };
  const cmGo = m => { const xs = m.corners.map(c => c[0]), ys = m.corners.map(c => c[1]); map.fitBounds([[Math.min(...xs), Math.min(...ys)], [Math.max(...xs), Math.max(...ys)]], { padding: 40 }); };
  const banner = msg => { cmBan.hidden = !msg; $('span', cmBan).textContent = msg || ''; };
  $('button', cmBan).onclick = () => { const f = calibPick; calibPick = null; banner(''); f?.(null); };
  async function calibrate(m) {
    await cmDims(m);
    const pts = [], mp = [];
    for (let i = 0; i < 2; i++) {
      const p = await pickOnImage(m, i ? '<b>' + t('map.ponto') + '</b> ' + t('map.toque_num_segundo') + ''
        : '<b>' + t('map.ponto_2') + '</b> ' + t('map.toque_num_ponto') + '', pts[0]);
      if (!p) return;
      pts.push(p);
      banner(`${t('map.agora_toque_nesse', { 0: i + 1 })}`);
      const q = await new Promise(res => { calibPick = res; });
      banner('');
      if (!q) return;
      mp.push(q);
    }
    if (Math.hypot(pts[0][0] - pts[1][0], pts[0][1] - pts[1][1]) < .08 * Math.hypot(m.width, m.height)) return alert(t('map.dois_pontos_ficaram'));
    await cmSave(m, { corners: cornersFrom2(m, pts, mp), visible: true }); cmGo(m);
  }
  function drawCm() {
    cmBox.innerHTML = `<div class="cm-head"><b class="grow">🗺 ${t('map.mapas_proprios')}</b><button class="btn primary" id="cmadd">＋ ${t('map.importar')}</button><button class="cm-b" id="cmclose" aria-label="${t('close')}">✕</button></div>
      <p class="muted" id="cmst">${cmList.length ? '' : t('map.importe_pdf_uma')}</p>
      <ul class="cm-list">${cmList.map(m => `<li data-id="${m.id}"><div class="cm-row">
          ${m.corners ? `<input type="checkbox" data-vis ${m.visible ? 'checked' : ''} aria-label="${t('map.mostrar_mapa', { 0: esc(m.name) })}">` : ''}<span class="grow cm-name">${esc(m.name)}</span>
          <button class="cm-b" data-act="view" title="${t('map.ver_tela_cheia')}" aria-label="${t('map.ver_tela_cheia')}">👁</button>
          <button class="cm-b" data-act="pos" title="${m.corners ? t('map.ajustar_posicao') : t('map.posicionar_mapa')}" aria-label="${t('map.posicionar_mapa')}">📍</button>
          ${m.corners ? `<button class="cm-b" data-act="go" title="${t('map.ate_ele')}" aria-label="${t('map.ate_ele')}">⌖</button>` : ''}
          <button class="cm-b" data-act="ren" title="${t('map.renomear')}" aria-label="${t('map.renomear')}">✎</button>
          <button class="cm-b" data-act="del" title="${t('map.excluir')}" aria-label="${t('map.excluir')}">🗑</button></div>
        <div class="cm-pos" hidden><button class="btn primary" data-act="p2">${t('map.por_pontos_preciso')}</button><button class="btn" data-act="fit">${t('map.encaixar_tela_rapido')}</button></div>
        ${m.corners ? `<label class="cm-op">${t('map.transparencia')} <input type="range" min="0.1" max="1" step="0.05" value="${m.opacity}" data-op></label>` : '<span class="muted cm-op">' + t('map.ainda_nao_posicionado') + '</span>'}</li>`).join('')}</ul>`;
    $('#cmclose').onclick = () => { cmBox.hidden = true; };
    $('#cmadd').onclick = async () => {
      try { const m = await importCustomMap(s => { if ($('#cmst')) $('#cmst').textContent = s; }); if (!m) return;
        cmList.unshift(m); drawCm(); cmBox.querySelector(`li[data-id="${m.id}"] .cm-pos`).hidden = false; }
      catch (e) { $('#cmst').innerHTML = `<span class="note" style="display:block">${esc(e.message)}</span>`; }
    };
    cmBox.querySelectorAll('li').forEach(li => {
      const m = cmList.find(x => x.id === li.dataset.id);
      li.onclick = async e => { const b = e.target.closest('[data-act]'); if (!b) return;
        const a = b.dataset.act;
        if (a === 'view') lightbox(cmImg(m), m.name);
        else if (a === 'pos') $('.cm-pos', li).hidden = !$('.cm-pos', li).hidden;
        else if (a === 'p2') calibrate(m);
        else if (a === 'fit') { await cmDims(m); await cmSave(m, { corners: cornersFit(m, map), visible: true }); }
        else if (a === 'go') cmGo(m);
        else if (a === 'ren') { const v = prompt(t('map.nome_mapa'), m.name); if (v) await cmSave(m, { name: v }); }
        else if (a === 'del' && confirm(`${t('map.excluir_mapa', { 0: m.name })}`)) { await post('maps/custom/delete', { id: m.id }); cmList = cmList.filter(x => x !== m); drawCm(); drawOverlays(); } };
      const vis = $('[data-vis]', li); if (vis) vis.onchange = () => cmSave(m, { visible: vis.checked });
      const op = $('[data-op]', li); if (op) { op.oninput = () => { m.opacity = +op.value; map.getLayer('cm-' + m.id) && map.setPaintProperty('cm-' + m.id, 'raster-opacity', m.opacity); }; op.onchange = () => cmSave(m, { opacity: +op.value }); }
    });
  }
  $('#cmbtn').onclick = () => { cmBox.hidden = !cmBox.hidden; };
  cmLoad().catch(() => {});

  /* posição */
  const el = document.createElement('div'); el.className = 'me';
  const marker = new maplibregl.Marker({ element: el }); let fix = null, live = null, quality = '', followed = false, manualNext = false, A = null, B = null, trip = null, nextIdx = 0;
  let lastSent = 0;  // o GPS do celular pode avisar várias vezes por segundo: envia no máximo a cada 2 s
  const watch = navigator.geolocation?.watchPosition(p => {
      // posição deste aparelho, direto do GPS dele: a navegação usa esta (a cada segundo), sem esperar o servidor
      live = { lon: p.coords.longitude, lat: p.coords.latitude, accuracy: p.coords.accuracy, heading: p.coords.heading, speed: p.coords.speed, t: Date.now() };
      if (navOn) update();
      if (Date.now() - lastSent < 2000) return; lastSent = Date.now();
      post('gps/fix', { source: 'browser', lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy, alt: p.coords.altitude, speed: p.coords.speed, heading: p.coords.heading }).catch(() => {}); },
    err => { geoErr = err.code === 1 ? t('map.geo_denied') : t('map.geo_insecure'); }, { enableHighAccuracy: true, maximumAge: 1000 });
  let geoErr = navigator.geolocation ? '' : t('map.geo_none');
  cleanups.push(() => watch != null && navigator.geolocation.clearWatch(watch));
  const drawPos = async () => {
    const g = await api('gps/status'); fix = g.fix; quality = g.quality;
    const gpsdCmd = g.serial?.length ? await hint('gpsd') : '';
    const msg = { gps: t('gps.gps'), good: t('gps.good'), approx: t('gps.approx'), none: t('gps.none') }[g.quality];
    const acc = fix?.accuracy ? ` ±${fix.accuracy > 1000 ? (fix.accuracy / 1000).toFixed(0) + ' km' : Math.round(fix.accuracy) + ' m'}` : '';
    // celular abrindo por http: o navegador não entrega o GPS; oferece o endereço seguro (https) do próprio S.S.D.
    const secure = !window.isSecureContext && g.https_port && g.quality !== 'gps'
      ? `<br><span class="muted">${t('map.geo_https')}</span> <a class="btn" href="https://${esc(location.hostname)}:${g.https_port}/#/mapa">${t('map.open_https')}</a>` : '';
    const html = `<b>${msg}</b>${acc}${secure || (g.quality === 'none' || g.quality === 'approx' ? `<br><span class="muted">${esc(geoErr || (g.serial.length && !g.sources[0].available ? t('gps.serial_no_gpsd') + (gpsdCmd ? ` (${gpsdCmd})` : '') : t('gps.tip')))}</span>` : '')}
      <br><button class="btn" id="here">${t('map.here')}</button> ${fix ? `<button class="btn" id="goto">${t('map.center')}</button>` : ''}`;
    if (fix) { if (!navOn) { marker.setLngLat([fix.lon, fix.lat]).addTo(map); if (followed) map.easeTo({ center: [fix.lon, fix.lat] }); } update(); }
    if (html === $('#pos').dataset.html || manualNext) return;  // nada mudou: não redesenha (e não desfaz o "toque no mapa")
    $('#pos').dataset.html = html; $('#pos').innerHTML = html;
    $('#here').onclick = () => { manualNext = true; $('#here').textContent = t('map.tap'); };
    if ($('#goto')) $('#goto').onclick = () => { followed = !followed; map.easeTo({ center: [fix.lon, fix.lat], zoom: Math.max(map.getZoom(), 14) }); };
  };
  later(drawPos, 3000); drawPos();

  /* rotas e navegação, no estilo dos aplicativos de GPS: manobra no topo, resumo embaixo, mapa livre no meio */
  const wrap = $('.mapwrap'), sheetEl = $('#nav'), bar = $('#nbar');
  let mode = 'auto', shape = [], cum = [], near = 0, navOn = false, follow = true, offCount = 0, lastRecalc = 0,
      spoken = -1, alerted = -1, arrived = false, wake = null, listOpen = false, voiceOn = store.get('navVoice', true);
  const ARROW = { 1: '↑', 2: '↱', 3: '↰', 4: '🏁', 5: '🏁', 6: '🏁', 7: '↑', 8: '↑', 9: '↗', 10: '↱', 11: '↘', 12: '⤸', 13: '⤹', 14: '↙', 15: '↰', 16: '↖',
    17: '↑', 18: '↗', 19: '↖', 20: '↗', 21: '↖', 22: '↑', 23: '↗', 24: '↖', 25: '↑', 26: '⟳', 27: '⟳', 37: '↗', 38: '↖' };
  const arrow = ty => ARROW[ty] || '↑';
  const fmtD = m => m >= 1000 ? (m / 1000).toFixed(m >= 10000 ? 0 : 1).replace('.', ',') + ' km' : (m >= 100 ? Math.round(m / 50) * 50 : Math.max(10, Math.round(m / 10) * 10)) + ' m';
  const fmtSay = m => m >= 1000 ? (m / 1000).toFixed(1).replace('.', ',').replace(',0', '') + (' ' + t('map.quilometros')) : (m >= 100 ? Math.round(m / 50) * 50 : Math.round(m / 10) * 10) + ' metros';
  const fmtT = s => s < 3600 ? Math.max(1, Math.round(s / 60)) + ' min' : Math.floor(s / 3600) + ' h ' + Math.round(s % 3600 / 60) + ' min';
  const say = s => { if (!voiceOn || !s || !window.speechSynthesis) return; const u = new SpeechSynthesisUtterance(s); u.lang = 'pt-BR'; speechSynthesis.cancel(); speechSynthesis.speak(u); };
  // distância (m) de p até o segmento a-b, e onde cai nele (0..1)
  const proj = (p, a, b) => { const k = Math.cos(p[1] * Math.PI / 180) * 111320, K = 110540;
    const ax = (a[0] - p[0]) * k, ay = (a[1] - p[1]) * K, dx = (b[0] - a[0]) * k, dy = (b[1] - a[1]) * K, L = dx * dx + dy * dy;
    const u = L ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / L)) : 0; return [Math.hypot(ax + u * dx, ay + u * dy), u]; };
  const brg = (a, b) => { const r = Math.PI / 180, y = Math.sin((b[0] - a[0]) * r) * Math.cos(b[1] * r),
    x = Math.cos(a[1] * r) * Math.sin(b[1] * r) - Math.sin(a[1] * r) * Math.cos(b[1] * r) * Math.cos((b[0] - a[0]) * r); return (Math.atan2(y, x) / r + 360) % 360; };
  const manualPos = () => fix?.source === 'manual';   // ponto marcado à mão no mapa: nada de modo navegação
  const here = () => manualPos() ? { lon: fix.lon, lat: fix.lat } : live && Date.now() - live.t < 15000 ? live : fix ? { lon: fix.lon, lat: fix.lat, accuracy: fix.accuracy, heading: fix.heading, speed: fix.speed } : null;
  const gpsOk = () => !manualPos() && ((live && Date.now() - live.t < 15000 && live.accuracy <= 100) || quality === 'gps');
  const line = (coords) => { const gj = { type: 'Feature', geometry: { type: 'LineString', coordinates: coords } }; if (map.getSource('route')) map.getSource('route').setData(gj); else { map.addSource('route', { type: 'geojson', data: gj }); map.addLayer({ id: 'route-casing', type: 'line', source: 'route', paint: { 'line-color': '#0b4fa8', 'line-width': 10 }, layout: { 'line-cap': 'round', 'line-join': 'round' } }); map.addLayer({ id: 'route', type: 'line', source: 'route', paint: { 'line-color': '#2b8cff', 'line-width': 6 }, layout: { 'line-cap': 'round', 'line-join': 'round' } }); } };
  const sheet = (html) => { sheetEl.hidden = !html; sheetEl.innerHTML = html || ''; };
  const clearRoute = () => { if (navOn) stopNav(); A = B = trip = null; sheet(''); for (const l of ['route', 'route-casing']) if (map.getLayer(l)) map.removeLayer(l); if (map.getSource('route')) map.removeSource('route'); };
  const listHtml = () => `<ol class="dir" id="dirl" ${listOpen ? '' : 'hidden'}>${trip.legs[0].maneuvers.map((m, i) =>
    `<li data-i="${i}"><span class="ic">${arrow(m.type)}</span><span>${esc(m.instruction)}${m.length ? ` <span class="muted">· ${fmtD(m.length * 1000)}</span>` : ''}</span></li>`).join('')}</ol>`;
  const wireList = () => { $('#lst').onclick = () => { listOpen = !listOpen; $('#dirl').hidden = !listOpen; $('#lst').setAttribute('aria-expanded', listOpen);
    if (!navOn) $('#lst').textContent = listOpen ? t('map.ocultar_instrucoes') : t('map.ver_instrucoes'); if (navOn && follow) camera(); }; };

  async function calc(m = mode, reroute = false) {
    mode = m;
    const h = here(), from = reroute ? (h && [h.lon, h.lat]) : (A || (h ? [h.lon, h.lat] : null));
    if (!from || !B) return sheet(`<span class="muted">${t('nav.need_points')}</span>`);
    if (!reroute) sheet(`<span class="muted">${t('nav.calc')}</span>`);
    try {
      const r = await post('maps/route', { points: [from, B], mode });
      trip = r.trip; shape = decodePoly(trip.legs[0].shape); cum = [0];
      for (let i = 1; i < shape.length; i++) cum.push(cum[i - 1] + hav(shape[i - 1], shape[i]));
      near = 0; nextIdx = 0; spoken = alerted = -1; arrived = false; line(shape);
      if (reroute) { say(t('map.rota_recalculada')); return update(); }
      const bb = shape.reduce((b, p) => [[Math.min(b[0][0], p[0]), Math.min(b[0][1], p[1])], [Math.max(b[1][0], p[0]), Math.max(b[1][1], p[1])]], [[180, 90], [-180, -90]]);
      listOpen = !gpsOk();   // sem GPS automático: a rota inteira com as instruções à vista
      drawSheet();
      map.fitBounds(bb, { padding: { top: 70, left: 40, right: 40, bottom: sheetEl.offsetHeight + 30 }, maxZoom: 16 });
      if (!A && gpsOk()) startNav();   // saindo daqui com GPS: começa a navegar na hora, como no Google Maps
    } catch (e) {
      if (reroute) return;
      let code = ''; try { code = JSON.parse(e.message).error || ''; } catch {}
      const known = ['no_valhalla', 'no_routing_data', 'cross_region', 'far_from_road', 'too_far', 'no_path', 'route_failed'];
      const msg = code === 'no_routing_data' ? t('nav.no_data') : known.includes(code) ? t('nav.' + code) : esc(String(e.message));
      // outro meio de transporte costuma resolver (ex.: destino numa trilha, só a pé)
      const alt = ['no_path', 'too_far'].includes(code) ? ['auto', 'pedestrian', 'bicycle'].filter(x => x !== mode) : [];
      sheet(`<span class="note" style="display:block">${msg}</span>${alt.length ? `<div class="ns-modes">${alt.map(x => `<button class="btn" data-m="${x}">${t('nav.try_mode')} ${t('mode.' + x).toLowerCase()}</button>`).join('')}</div>` : ''}
        <button class="btn" id="clr">${t('nav.clear')}</button>`);
      sheetEl.querySelectorAll('[data-m]').forEach(b => b.onclick = () => calc(b.dataset.m));
      $('#clr').onclick = clearRoute;
    }
  }

  let sheetOk = null;
  function drawSheet() {   // prévia da rota (antes de iniciar)
    sheetOk = gpsOk();
    sheet(`<div class="ns-head"><div class="grow"><b class="ns-time">${fmtT(trip.summary.time)}</b> <span class="muted">(${fmtD(trip.summary.length * 1000)})</span></div>
        ${gpsOk() ? '<button class="btn primary" id="go">▶ ' + t('map.iniciar') + '</button>' : ''}<button class="btn" id="clr" title="${t('nav.clear')}" aria-label="${t('nav.clear')}">✕</button></div>
      <div class="ns-modes">${['auto', 'pedestrian', 'bicycle'].map(m => `<button class="btn${m === mode ? ' on' : ''}" data-m="${m}">${t('mode.' + m)}</button>`).join('')}</div>
      ${gpsOk() ? '' : `<p class="muted" style="margin:.3rem 0">${manualPos() ? t('map.posicao_marcada_mao') : t('map.sem_gps_automatico')}: ${t('map.mostrando_rota_inteira')}</p>`}
      <button class="ns-toggle" id="lst" aria-expanded="${listOpen}">${listOpen ? t('map.ocultar_instrucoes') : t('map.ver_instrucoes')}</button>${listHtml()}`);
    sheetEl.querySelectorAll('[data-m]').forEach(b => b.onclick = () => calc(b.dataset.m));
    if ($('#go')) $('#go').onclick = startNav; $('#clr').onclick = clearRoute; wireList();
  }

  function drawNavSheet() {   // durante a navegação: tempo, distância e hora de chegada
    sheet(`<button class="recenter" id="rc" hidden>⌖ ${t('map.centralizar')}</button>
      <div class="ns-head"><div class="grow"><b class="ns-time" id="nrt"></b><div class="muted" id="nri"></div></div>
        <button class="btn" id="voice" title="${t('map.voz')}" aria-label="${t('map.voz')}">${voiceOn ? '🔊' : '🔇'}</button>
        <button class="btn" id="lst" aria-expanded="${listOpen}" title="${t('map.instrucoes')}" aria-label="${t('map.instrucoes')}">☰</button>
        <button class="btn danger" id="stop">${t('map.sair')}</button></div>${listHtml()}`);
    $('#stop').onclick = stopNav; wireList();
    $('#rc').onclick = () => { follow = true; $('#rc').hidden = true; camera(); };
    $('#voice').onclick = () => { voiceOn = !voiceOn; store.set('navVoice', voiceOn); $('#voice').textContent = voiceOn ? '🔊' : '🔇'; if (!voiceOn) window.speechSynthesis?.cancel(); };
    $('#dirl').onclick = e => { const li = e.target.closest('li'); if (!li) return; const m = trip.legs[0].maneuvers[+li.dataset.i];
      follow = false; $('#rc').hidden = false; map.easeTo({ center: shape[m.begin_shape_index], zoom: 17 }); };
  }

  function startNav() {
    if (!trip || !gpsOk()) return;
    navOn = true; follow = true; listOpen = false; spoken = alerted = -1; arrived = false;
    wrap.classList.add('navmode'); el.classList.add('nav'); marker.setRotationAlignment('map');
    navigator.wakeLock?.request('screen').then(w => { wake = w; }).catch(() => {});   // tela não apaga
    drawNavSheet(); map.resize(); update();
    if (!here()) bar.hidden = false, bar.innerHTML = `<div class="nb-t">${t('map.esperando_gps')}</div>`;
  }

  function stopNav() {
    navOn = false; bar.hidden = true; wrap.classList.remove('navmode'); el.classList.remove('nav'); marker.setRotation(0);
    wake?.release?.().catch?.(() => {}); wake = null; window.speechSynthesis?.cancel();
    map.resize(); map.easeTo({ pitch: 0, bearing: 0, padding: { top: 0, bottom: 0, left: 0, right: 0 } });
    if (trip) drawSheet();
  }

  let camB = 0, camZ = 17, camP = null;
  function camera() {
    if (!camP) return;
    const H = wrap.clientHeight, S = sheetEl.hidden ? 0 : sheetEl.offsetHeight, top = Math.max(0, Math.min(.44 * H + S, H - S - 60));
    map.easeTo({ center: camP, bearing: camB, zoom: camZ, pitch: 55, duration: 900, padding: { top, bottom: S, left: 0, right: 0 } });
  }

  function update() {
    if (navOn && manualPos()) { listOpen = true; return stopNav(); }
    if (trip && !navOn && sheetOk !== null && gpsOk() !== sheetOk) drawSheet();   // GPS chegou ou foi trocado por ponto manual
    const h = here(); if (!trip || !h || !shape.length) return;
    const me = [h.lon, h.lat], mv = trip.legs[0].maneuvers;
    // onde estou na rota (procura adiante do último ponto, para não pular para ruas que se cruzam)
    let best = Infinity, bi = near, bu = 0;
    const scan = (lo, hi) => { for (let i = lo; i < hi; i++) { const [d, u] = proj(me, shape[i], shape[i + 1]); if (d < best) { best = d; bi = i; bu = u; } } };
    scan(Math.max(0, near - 3), Math.min(shape.length - 1, near + 300));
    if (best > 50) scan(0, shape.length - 1);
    if (shape.length < 2) bi = 0;
    const along = cum[bi] + bu * ((cum[bi + 1] ?? cum[bi]) - cum[bi]);
    const off = best > Math.max(50, (h.accuracy || 0) * 1.5);
    if (navOn && off) { if (++offCount >= 2 && Date.now() - lastRecalc > 10000) { lastRecalc = Date.now(); offCount = 0; calc(mode, true); } }
    else { offCount = 0; near = bi; }
    let k = mv.findIndex((m, i) => i > 0 && cum[m.begin_shape_index] > along + 8); if (k < 0) k = mv.length - 1;
    nextIdx = k;
    const m = mv[k], dist = Math.max(0, cum[m.begin_shape_index] - along), total = cum[cum.length - 1] || 1;
    const remD = Math.max(0, total - along), remT = trip.summary.time * remD / total;
    if (!navOn) return;
    if (remD < 25 && !arrived) { arrived = true; say(t('map.voce_chegou_destino')); }
    bar.hidden = false;
    bar.innerHTML = arrived ? `<div class="nb-ic">🏁</div><div><b class="nb-d">${t('map.voce_chegou')}</b><div class="nb-t">${esc(mv[mv.length - 1].instruction)}</div></div>`
      : `<div class="nb-ic">${arrow(m.type)}</div><div class="grow"><b class="nb-d">${fmtD(dist)}</b><div class="nb-t">${esc(m.instruction)}</div></div>`
        + (off ? `<div class="nb-off">${t('map.fora_rota')}</div>` : '')
        + (mv[k + 1] && m.length * 1000 < 400 ? `<div class="nb-then">depois ${arrow(mv[k + 1].type)}</div>` : '');
    $('#nrt') && ($('#nrt').textContent = fmtT(remT));
    $('#nri') && ($('#nri').textContent = `${fmtD(remD)} · chegada ${new Date(Date.now() + remT * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`);
    $('#dirl')?.querySelectorAll('li').forEach(li => li.classList.toggle('cur', +li.dataset.i === k));
    // voz: avisa a próxima manobra assim que ela vira a próxima, e de novo quando está perto
    const fast = (h.speed || 0) > 12, nearM = fast ? 300 : 120;
    if (!arrived && k !== spoken) { spoken = k;
      if (dist > nearM + 50) say(`${t('map.em')} ${fmtSay(dist)}, ${(m.verbal_transition_alert_instruction || m.instruction).replace(/^./, c => c.toLowerCase())}`);
      else { alerted = k; say(m.verbal_pre_transition_instruction || m.instruction); } }
    else if (!arrived && dist <= nearM && alerted !== k) { alerted = k; say(m.verbal_pre_transition_instruction || m.instruction); }
    // câmera: segue a posição, virada para onde se vai
    let j = bi + 1; while (j < shape.length - 1 && cum[j] < along + 25) j++;
    const routeB = brg(me, shape[Math.min(j, shape.length - 1)]);
    const head = h.heading != null && !isNaN(h.heading) && (h.speed || 0) > 2 ? h.heading : off ? camB : routeB;
    camB = head; camZ = (h.speed || 0) > 20 ? 15.5 : (h.speed || 0) > 8 ? 16.5 : 17.5; camP = me;
    marker.setLngLat(me).addTo(map); marker.setRotation(head);
    if (follow) camera();
  }
  map.on('dragstart', () => { if (navOn && follow) { follow = false; $('#rc') && ($('#rc').hidden = false); } });
  cleanups.push(() => { wake?.release?.().catch?.(() => {}); window.speechSynthesis?.cancel(); });
  let pop;
  map.on('click', async e => {
    const p = [e.lngLat.lng, e.lngLat.lat];
    if (calibPick) { const f = calibPick; calibPick = null; return f(p); }   // posicionando um mapa próprio
    if (manualNext) { manualNext = false; delete $('#pos').dataset.html; await post('gps/fix', { source: 'manual', lat: p[1], lon: p[0] }); return drawPos(); }
    pop?.remove();
    pop = new maplibregl.Popup({ closeButton: false }).setLngLat(e.lngLat).setHTML(`<div class="row"><button class="btn" id="pa">${t('nav.from')}</button><button class="btn primary" id="pb">${t('nav.to')}</button></div>`).addTo(map);
    pop.getElement().querySelector('#pa').onclick = () => { A = p; pop.remove(); if (B) calc(); };
    pop.getElement().querySelector('#pb').onclick = () => { B = p; pop.remove(); calc(); };
  });

  /* busca de endereços e lugares: primeiro no índice offline (instantâneo); pela internet quando pedir */
  const q = $('#mq'), box = $('#mres');
  const pin = new maplibregl.Marker({ color: '#d93025' });
  let res = [], sel = -1, seq = 0, timer, lastQ = '', shownFor = '';
  const fmtKm = k => k == null ? '' : k < 1 ? Math.round(k * 1000) + ' m' : (k < 10 ? k.toFixed(1) : Math.round(k)) + ' km';
  const show = (list, extra = '') => {
    res = list; sel = -1;
    box.innerHTML = list.map((r, i) => `<button type="button" class="mr" role="option" data-i="${i}">
        <b>${esc(r.name)}</b><span>${esc([r.tipo, r.near].filter(Boolean).join(' · '))}${r.km != null && map.getZoom() >= 6 ? ` · ${fmtKm(r.km)}` : ''}${r.online ? ' · 🌐' : ''}</span></button>`).join('') + extra;
    box.hidden = !box.innerHTML; q.setAttribute('aria-expanded', String(!box.hidden));
  };
  const centerQ = () => { const c = map.getCenter(); return `&lat=${c.lat.toFixed(5)}&lon=${c.lng.toFixed(5)}`; };
  const onlineBtn = ok => ok ? `<button type="button" class="mr web" data-web="1">🌐 ${t('map.search_web')}</button>` : '';
  const find = async (online = false) => {
    const text = q.value.trim(), my = ++seq;
    if (!text) return show([]);
    if (online) show([], `<p class="mr muted">${t('map.searching_web')}</p>`);
    let r; try { r = await api(`maps/search?q=${encodeURIComponent(text)}${centerQ()}${online ? '&online=1' : ''}`); } catch (e) { r = { results: [], error: e.message }; }
    if (my !== seq) return;  // chegou resposta de uma busca antiga
    const note = r.error ? `<p class="mr note">${esc(r.error)}</p>`
      : r.indexing?.length ? `<p class="mr muted">${t('map.indexing')}</p>` : !r.results.length ? `<p class="mr muted">${t('map.search_none')}</p>` : '';
    show(r.results, note + (online ? '' : onlineBtn(r.online_ok !== false))); shownFor = text;
    // número da casa (ou nada achado): o endereço exato só existe na busca pela internet
    if (!online && r.online_ok !== false && (!r.results.length || /\d/.test(text) && !/^-?\d/.test(text)) && text !== lastQ && navigator.onLine) { lastQ = text; find(true); }
  };
  const go = r => {
    show([]); q.value = r.name; q.blur();
    map.flyTo({ center: [r.lon, r.lat], zoom: Math.max(map.getZoom(), ['cidade', 'estado', 'país'].includes(r.tipo) ? 11 : 16) });
    pin.setLngLat([r.lon, r.lat]).addTo(map);
    pop?.remove();
    pop = new maplibregl.Popup({ offset: 30, closeButton: true, maxWidth: '300px' }).setLngLat([r.lon, r.lat])
      .setHTML(`<b>${esc(r.name)}</b><div class="muted">${esc(r.full || [r.tipo, r.near].filter(Boolean).join(' · '))}</div>
        <div class="row" style="margin-top:.4rem"><button class="btn primary" id="sb">${t('nav.to')}</button><button class="btn" id="sa">${t('nav.from')}</button></div>`).addTo(map);
    const p = [r.lon, r.lat];
    pop.getElement().querySelector('#sb').onclick = () => { B = p; pop.remove(); calc(); };
    pop.getElement().querySelector('#sa').onclick = () => { A = p; pop.remove(); if (B) calc(); };
  };
  q.oninput = () => { clearTimeout(timer); timer = setTimeout(() => find(false), 220); };
  q.onfocus = () => { if (res.length) box.hidden = false; };
  q.onkeydown = e => {
    const items = [...box.querySelectorAll('[data-i]')];
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault(); if (!items.length) return;
      sel = (sel + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
      items.forEach((b, i) => b.classList.toggle('on', i === sel)); items[sel].scrollIntoView({ block: 'nearest' });
    } else if (e.key === 'Enter') {
      e.preventDefault(); clearTimeout(timer);
      if (sel >= 0 && res[sel]) go(res[sel]); else if (res.length && q.value.trim() === shownFor) go(res[0]); else find(false);
    } else if (e.key === 'Escape') { show([]); if (!q.value) pin.remove(); }
  };
  box.onclick = e => { const b = e.target.closest('button'); if (!b) return; if (b.dataset.web) find(true); else go(res[+b.dataset.i]); };
  map.on('mousedown', () => { box.hidden = true; });
  if (arg[0] === 'busca' && arg[1]) { q.value = arg[1]; map.once('load', () => find(false)); }
}

async function mapManager(st) {
  const fmtAge = s => s < 60 ? Math.round(s) + ' s' : s < 3600 ? Math.round(s / 60) + ' min' : Math.floor(s / 3600) + ' h ' + Math.round(s % 3600 / 60) + ' min';
  const draw = st => {
    const running = Object.values(st.tasks).some(x => x.state === 'running');
    view().innerHTML = `<h1>${t('map.manage')}</h1><p class="sub">${t('map.manage_help')} <span class="pill">${st.free_gb} GB ${t('free')}</span></p>
    ${st.vendor ? '' : `<div class="note">${t('map.vendor_help')} <button class="btn primary" id="vend">${t('map.vendor_btn')}</button>${vTask(st.tasks.vendor)}</div>`}
    ${st.regions.map(r => { const k = st.tasks['map:' + r.id] || {}, kr = st.tasks['route:' + r.id] || {};
      return `<div class="region"><div class="grow"><b>${esc(r.name)}</b> ${r.hint ? `<span class="muted">${esc(r.hint)}</span>` : ''}
        ${r.installed ? `<span class="pill">${mb(r.size_mb)}</span> ${r.routing ? `<span class="pill">${t('map.routes_on')}</span>` : ''}` : (r.can_route && st.valhalla ? `<span class="pill">${t('map.with_routes')}</span>` : '')}
        ${k.state === 'running' ? `<br><progress ${k.total ? `value="${k.done}" max="${k.total}"` : ''}></progress><span class="muted">${esc(k.msg)}</span>` : ''}${k.state === 'error' ? `<br><span class="note">${esc(k.msg)}</span>` : ''}
        ${kr.state === 'running' ? `<br><progress ${kr.total ? `value="${kr.done}" max="${kr.total}"` : ''}></progress><span class="muted">${esc(kr.msg)}${kr.started && st.now ? ` · ${t('map.ha')} ${fmtAge(st.now - kr.started)}` : ''}</span>` : ''}${kr.state === 'error' ? `<br><span class="note">${esc(kr.msg)}</span>` : ''}</div>
        ${r.installed ? `${r.can_route && st.valhalla && !r.routing ? `<button class="btn" data-r="${r.id}" ${running ? 'disabled' : ''}>${t('map.build_routes')}</button>` : ''}<button class="btn danger" data-d="${r.id}">${t('remove')}</button>`
          : `<button class="btn primary" data-dl="${r.id}" ${running ? 'disabled' : ''}>${t('download')}</button>`}</div>`; }).join('')}
    ${st.valhalla ? '' : `<p class="note">${t('map.no_valhalla')}</p>`}
    <h2>${t('map.mapas_proprios_pdf')}</h2><p class="muted">${t('map.trilhas_acampamentos_croquis')}</p>
    <p><button class="btn primary" id="cmimp">＋ ${t('map.importar_pdf_imagem')}</button> <span class="muted" id="cmst"></span></p><ul class="cm-list" id="cml"></ul>
    <p style="margin-top:1rem"><a href="#/mapa">← ${t('nav.map')}</a></p>`;
    const cml = async () => { const l = await api('maps/custom'); if (!$('#cml')) return; $('#cml').innerHTML = l.map(m => `<li><div class="cm-row"><span class="grow cm-name">${esc(m.name)} ${m.corners ? '<span class="pill">posicionado</span>' : ''}</span>
        <button class="cm-b" data-v="${m.id}" title="${t('map.ver')}" aria-label="${t('map.ver')}">👁</button><button class="cm-b" data-x="${m.id}" title="${t('map.excluir')}" aria-label="${t('map.excluir')}">🗑</button></div></li>`).join('') || '<li class="muted">' + t('map.nenhum_ainda') + '</li>';
      $('#cml').onclick = async e => { const v = e.target.closest('[data-v]'), x = e.target.closest('[data-x]'), m = l.find(y => y.id === (v || x)?.dataset[v ? 'v' : 'x']); if (!m) return;
        if (v) lightbox(cmImg(m), m.name); else if (confirm(`${t('map.excluir_mapa', { 0: m.name })}`)) { await post('maps/custom/delete', { id: m.id }); cml(); } }; };
    cml();
    $('#cmimp').onclick = async () => { try { if (await importCustomMap(s => $('#cmst').textContent = s)) cml(); } catch (e) { $('#cmst').textContent = e.message; } };
    $('#vend') && ($('#vend').onclick = async () => { await post('maps/vendor/install'); poll(); });
    view().querySelectorAll('[data-dl]').forEach(b => b.onclick = async () => { if (b.dataset.dl === 'mundo' && !confirm(t('map.confirm_world'))) return; if (b.dataset.dl === 'brasil' && st.valhalla && !confirm(t('map.confirm_brasil'))) return; await post('maps/download', { id: b.dataset.dl }); poll(); });
    view().querySelectorAll('[data-r]').forEach(b => b.onclick = async () => { await post('maps/routing/build', { id: b.dataset.r }); poll(); });
    view().querySelectorAll('[data-d]').forEach(b => b.onclick = async () => { if (confirm(t('confirm'))) { await post('maps/delete?id=' + b.dataset.d); poll(); } });
  };
  const vTask = k => k?.state === 'running' ? `<br><progress></progress> ${esc(k.msg)}` : k?.state === 'error' ? `<br>${esc(k.msg)}` : '';
  const poll = async () => draw(await api('maps/regions'));
  // Redesenha enquanto algo roda e sempre que uma tarefa muda (terminou, deu erro, mudou de etapa).
  // Só espera quando a pessoa está digitando num campo desta tela; aí tenta de novo no próximo ciclo
  // (antes, o estado novo era guardado mesmo sem redesenhar e, com o foco em qualquer botão ou link, a tela
  // ficava parada na última etapa para sempre, mesmo com as rotas prontas).
  const sig = s => JSON.stringify(Object.entries(s.tasks).map(([k, v]) => [k, v.state, v.msg, v.done]));
  const typing = () => { const a = document.activeElement; return a && view().contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName); };
  draw(st); later(async () => { const s = await api('maps/regions'); const busy = Object.values(s.tasks).some(x => x.state === 'running');
    if ((busy || sig(s) !== sig(st)) && !typing()) { st = s; draw(s); } }, 2000);
}

/* ---------- mapas personalizados (PDF ou imagem): ver em tela cheia ou posicionar sobre o mapa ---------- */
const CM_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];
// escolhe um arquivo e envia; PDF vira imagem aqui mesmo (pdf.js), na página escolhida
function importCustomMap(onStatus = () => {}) {
  return new Promise((resolve, reject) => {
    const inp = document.createElement('input'); inp.type = 'file'; inp.accept = 'application/pdf,image/png,image/jpeg,image/webp,image/gif';
    inp.onchange = async () => {
      const f = inp.files[0]; if (!f) return resolve(null);
      try {
        let blob = f, type = f.type, w = 0, h = 0, name = f.name.replace(/\.[^.]+$/, ''), source = 'imagem';
        if (f.type === 'application/pdf' || /\.pdf$/i.test(f.name)) {
          onStatus(t('cm.preparando_leitor_pdf'));
          if (!(await api('guides/viewer')).installed) {
            await post('guides/viewer/install');
            for (let i = 0; i < 120 && !(await api('guides/viewer')).installed; i++) await new Promise(r => setTimeout(r, 1000));
          }
          if (!window.pdfjsLib) { await loadScript(PDFJS + 'pdf.min.js'); pdfjsLib.GlobalWorkerOptions.workerSrc = PDFJS + 'pdf.worker.min.js'; }
          const doc = await pdfjsLib.getDocument({ data: await f.arrayBuffer(), standardFontDataUrl: PDFJS + 'standard_fonts/' }).promise;
          let n = 1;
          if (doc.numPages > 1) { n = parseInt(prompt(`${t('cm.este_pdf_tem', { 0: doc.numPages })}`, '1'), 10); if (!(n >= 1 && n <= doc.numPages)) return resolve(null); name += ` (${t('cm.pag', { 0: n })}`; }
          onStatus(t('cm.convertendo_pagina_imagem'));
          const page = await doc.getPage(n), v1 = page.getViewport({ scale: 1 });
          const scale = Math.min(6, 4096 / Math.max(v1.width, v1.height)), vp = page.getViewport({ scale });
          const cv = document.createElement('canvas'); cv.width = Math.round(vp.width); cv.height = Math.round(vp.height);
          const ctx = cv.getContext('2d'); ctx.fillStyle = '#fff'; ctx.fillRect(0, 0, cv.width, cv.height);
          await page.render({ canvasContext: ctx, viewport: vp }).promise;
          blob = await new Promise(r => cv.toBlob(r, 'image/jpeg', 0.9)); type = 'image/jpeg'; w = cv.width; h = cv.height; source = 'pdf';
        } else if (!CM_TYPES.includes(f.type)) {
          throw new Error(t('cm.formato_nao_aceito'));
        } else {
          const bmp = await createImageBitmap(f); w = bmp.width; h = bmp.height; bmp.close?.();
        }
        onStatus(t('guides.uploading'));
        const r = await fetch('/api/maps/custom/upload', { method: 'POST', body: blob, headers: { 'Content-Type': type, 'X-Name': encodeURIComponent(name),
          'X-Width': w, 'X-Height': h, 'X-Source': source, 'X-SSD-Client': CLIENT } });
        if (!r.ok) throw new Error(await r.text());
        onStatus(''); resolve(await r.json());
      } catch (e) { onStatus(''); reject(e); }
    };
    inp.click();
  });
}
const cmImg = m => '/api/maps/custom/img/' + m.file;

// passo da calibração: mostra o mapa importado e devolve o ponto tocado nele (em pixels da imagem)
function pickOnImage(m, msg, prev) {
  return new Promise(resolve => {
    const ov = document.createElement('div'); ov.id = 'cmcal'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true');
    ov.innerHTML = `<div class="cmcal-bar"><span class="grow">${msg}</span><button class="btn" data-x>${t('cancel')}</button></div>
      <div class="cmcal-stage"><div class="cmcal-wrap"><img src="${cmImg(m)}" alt="${esc(m.name)}" draggable="false">${prev ? `<i class="cmcal-dot old" style="left:${prev[0] / m.width * 100}%;top:${prev[1] / m.height * 100}%"></i>` : ''}</div></div>`;
    document.body.append(ov);
    const img = $('img', ov);
    img.onload = () => { if (!m.width) { m.width = img.naturalWidth; m.height = img.naturalHeight; } };
    img.onclick = e => { const r = img.getBoundingClientRect(); const W = m.width || img.naturalWidth, H = m.height || img.naturalHeight;
      const p = [(e.clientX - r.left) / r.width * W, (e.clientY - r.top) / r.height * H]; ov.remove(); resolve(p); };
    $('[data-x]', ov).onclick = () => { ov.remove(); resolve(null); };
  });
}
// Mercator (metros) <-> lon/lat, para a conta de encaixe ficar certa também longe do equador
const merc = ([lon, lat]) => [6378137 * lon * Math.PI / 180, 6378137 * Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360))];
const unmerc = ([x, y]) => [x / 6378137 * 180 / Math.PI, (2 * Math.atan(Math.exp(y / 6378137)) - Math.PI / 2) * 180 / Math.PI];
// 2 pares de pontos (imagem -> mapa): escala, giro e posição; devolve os 4 cantos da imagem
function cornersFrom2(m, imgPts, mapPts) {
  const z = ([u, v]) => [u, -v];                      // na imagem o "para baixo" é o sul
  const [z1, z2] = imgPts.map(z), [Z1, Z2] = mapPts.map(merc);
  const dz = [z2[0] - z1[0], z2[1] - z1[1]], dZ = [Z2[0] - Z1[0], Z2[1] - Z1[1]], n = dz[0] ** 2 + dz[1] ** 2;
  const a = [(dZ[0] * dz[0] + dZ[1] * dz[1]) / n, (dZ[1] * dz[0] - dZ[0] * dz[1]) / n];   // a = dZ / dz (números complexos)
  const T = p => { const q = z(p); return [a[0] * (q[0] - z1[0]) - a[1] * (q[1] - z1[1]) + Z1[0], a[1] * (q[0] - z1[0]) + a[0] * (q[1] - z1[1]) + Z1[1]]; };
  return [[0, 0], [m.width, 0], [m.width, m.height], [0, m.height]].map(p => unmerc(T(p)));
}
// encaixe rápido: a imagem inteira no centro da área visível do mapa, sem girar
function cornersFit(m, map) {
  const b = map.getBounds(), [x0, y0] = merc([b.getWest(), b.getSouth()]), [x1, y1] = merc([b.getEast(), b.getNorth()]);
  const W = (x1 - x0) * .8, H = (y1 - y0) * .8, k = Math.min(W / m.width, H / m.height), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const w = m.width * k / 2, h = m.height * k / 2;
  return [[cx - w, cy + h], [cx + w, cy + h], [cx + w, cy - h], [cx - w, cy - h]].map(unmerc);
}
