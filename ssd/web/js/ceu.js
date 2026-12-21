'use strict';
/* S.S.D. — céu noturno (tela); as contas ficam em ceu-calculo.js, carregado só nesta tela. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- céu noturno offline: estrelas e constelações para se orientar sem bússola ---------- */
let CEU = null;
async function skyView() {
  if (!window.Ceu) await loadScript('/js/ceu-calculo.js');
  CEU ??= await (await fetch('/ceu-dados.json')).json();
  let pos = { lat: -15.79, lon: -47.88, src: t('sky.brasilia_posicao_padrao') };
  try { const g = await api('gps/status'); if (g.fix) pos = { lat: g.fix.lat, lon: g.fix.lon, src: t('sky.sua_posicao') }; } catch {}
  const night = store.get('ceu.red', false);
  view().innerHTML = `<div class="row"><h1 class="grow">${t('nav.sky')}</h1><button class="btn" id="skim">🌌 ${t('sky.im_modo_imersivo')}</button><button class="btn" id="skred" aria-pressed="${night}">🔴 ${t('sky.modo_noturno')}</button></div>
    <p class="sub">${t('sky.ceu_agora_calculado')}</p>
    <div class="sky-wrap"><canvas id="sky" aria-label="${t('sky.mapa_ceu')}"></canvas></div>
    <div class="sky-ctl">
      <div class="row"><b id="sktime" class="grow"></b><button class="btn" id="sknow">${t('sky.agora_2')}</button></div>
      <input type="range" id="skh" min="-720" max="720" step="10" value="0" aria-label="${t('sky.mudar_horario')}">
      <div class="row"><button class="btn" id="skrot">↻ ${t('sky.virar_para')} ${pos.lat < 0 ? t('sky.norte') : t('sky.sul')}</button><button class="btn" id="skcmp">🧭 ${t('sky.girar_com_bussola')}</button></div>
      <p class="muted" id="skinfo">${t('sky.toque_numa_estrela')}</p>
      <p class="muted" id="skpos"></p>
    </div>
    <div class="tip"><b>🧭 ${t('sky.achando_sul_pelo')}</b><p>${t('sky.prolongue_braco_maior')}</p>
      <p><b>${t('sky.outras_dicas')}</b> ${t('sky.tres_marias_cinturao')}</p></div>
    <p class="muted">${t('sky.estrelas_constelacoes_celestial')}</p>`;
  const cv = $('#sky'), ctx = cv.getContext('2d');
  let offset = 0, face = pos.lat < 0 ? 180 : 0, compass = null, flat = false, hits = [], last = null;
  $('#skpos').innerHTML = `${t('sky.calculado_para', { 0: esc(pos.src), 1: pos.lat.toFixed(2), 2: pos.lon.toFixed(2) })} ${pos.src.startsWith('Bras') ? '<a href="#/mapa">' + t('sky.defina_sua_posicao') + '</a> ' + t('sky.para_ceu_ficar') + '' : ''}`;
  const pal = red => red ? { bg: '#120000', ring: '#3a0a0a', star: '#ff5a4a', line: 'rgba(255,70,60,.35)', text: '#d04030', guide: '#ff7a3a', sun: '#ff6a3a', moon: '#ff8a70' }
    : { bg: '#071224', ring: '#24344f', star: '#fff', line: 'rgba(120,170,255,.4)', text: '#9db4d8', guide: '#f2b705', sun: '#ffd34d', moon: '#f4f1e4' };
  const bvColor = bv => bv < 0 ? '#bcd2ff' : bv < .5 ? '#f4f6ff' : bv < 1 ? '#fff2c8' : bv < 1.5 ? '#ffd9a0' : '#ffb47a';
  function draw() {
    const red = document.body.classList.contains('red-night'), P = pal(red);
    // computador: o círculo ocupa a altura da janela; celular: até 72% da altura (sobra espaço para os controles)
    const desk = matchMedia('(min-width: 761px) and (min-height: 501px)').matches;
    const dpr = window.devicePixelRatio || 1, W = Math.floor(Math.max(240, Math.min(cv.parentElement.clientWidth, desk ? innerHeight - Math.max(0, cv.parentElement.getBoundingClientRect().top) - 24 : Math.max(280, innerHeight * .72))));
    if (cv.width !== Math.round(W * dpr)) { cv.width = cv.height = Math.round(W * dpr); cv.style.width = cv.style.height = W + 'px'; }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const date = new Date(Date.now() + offset * 60000), st = Ceu.lst(date, pos.lon), c = W / 2, Rr = c - 22;
    const rot = compass ?? face;
    // celular deitado com a bússola: vista "de cima", como uma bússola: a frente fica em cima e cada ponto cardeal
    // aponta para a direção real (o desenho fica espelhado em relação ao céu visto de baixo).
    // Em pé (ou sem bússola): a frente fica embaixo, como o céu visto à sua frente.
    const fy = compass != null && flat ? -1 : 1;
    // projeção estereográfica com o zênite no centro e o horizonte na borda
    const proj = (ra, dec, any) => { const [alt, az] = Ceu.altAz(ra, dec, pos.lat, st); if (alt < -2 && !any) return null;
      const r = Rr * Math.tan((90 - alt) * Math.PI / 360), a = (az - rot) * Math.PI / 180;
      return [c + r * Math.sin(a), c + fy * r * Math.cos(a), alt, az]; };
    const S = Ceu.sun(date), sAlt = Ceu.altAz(...S.eq, pos.lat, st)[0];
    const day = Math.max(0, Math.min(1, (sAlt + 12) / 12));      // 0 = noite fechada, 1 = dia
    ctx.clearRect(0, 0, W, W);
    ctx.save(); ctx.beginPath(); ctx.arc(c, c, Rr, 0, 7); ctx.fillStyle = red ? P.bg : `rgb(${7 + day * 40},${18 + day * 80},${36 + day * 130})`; ctx.fill(); ctx.clip();
    hits = [];
    ctx.lineWidth = 1; ctx.strokeStyle = P.line;
    for (const segs of Object.values(CEU.linhas)) for (const seg of segs) {
      ctx.beginPath(); let pen = false;
      for (const [ra, dec] of seg) { const p = proj(ra, dec); if (!p) { pen = false; continue; } pen ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); pen = true; }
      ctx.stroke();
    }
    const dim = 1 - day * .85;
    CEU.estrelas.forEach(([ra, dec, mag, bv], i) => {
      const p = proj(ra, dec); if (!p || mag > 5 - day * 4) return;
      const r = Math.max(.6, (5.6 - mag) * .75) * (W / 600 + .4);
      ctx.globalAlpha = Math.min(1, dim * (p[2] < 5 ? .6 : 1)); ctx.fillStyle = red ? P.star : bvColor(bv);
      ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 7); ctx.fill();
      const nm = CEU.nomes[i]; if (nm) hits.push({ x: p[0], y: p[1], name: nm[0], con: nm[1], mag, alt: p[2], az: p[3] });
    });
    ctx.globalAlpha = 1;
    // Cruzeiro do Sul -> Polo Sul celeste -> Sul no horizonte
    const gac = [187.792, -57.113], acr = [186.65, -63.099];
    ctx.setLineDash([5, 5]); ctx.strokeStyle = P.guide; ctx.lineWidth = 2; ctx.beginPath(); let pen = false;
    for (let t = 1; t <= 4.6; t += .1) { const p = proj(...Ceu.slerp(gac, acr, t)); if (!p) { pen = false; continue; } pen ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1]); pen = true; }
    ctx.stroke();
    const scp = proj(0, -90), ncp = proj(0, 90);
    for (const [pp, lb, az] of [[scp, t('sky.polo_sul_celeste'), 180], [ncp, t('sky.polo_norte_celeste'), 0]]) if (pp) {
      const a = (az - rot) * Math.PI / 180;
      ctx.beginPath(); ctx.moveTo(pp[0], pp[1]); ctx.lineTo(c + Rr * Math.sin(a), c + fy * Rr * Math.cos(a)); ctx.stroke();
      ctx.setLineDash([]); ctx.beginPath(); ctx.arc(pp[0], pp[1], 4, 0, 7); ctx.stroke(); ctx.setLineDash([5, 5]);
      ctx.fillStyle = P.guide; ctx.font = '11px system-ui'; ctx.fillText(lb, pp[0] + 7, pp[1] - 5);
    }
    ctx.setLineDash([]);
    // constelações (nomes em português)
    ctx.font = `${W < 420 ? 10 : 12}px system-ui`; ctx.textAlign = 'center'; ctx.fillStyle = P.text;
    for (const k of CEU.constelacoes) { if (k.rank > (W < 420 ? 1 : 2) && k.id !== 'Cru') continue; const p = proj(...k.c); if (!p || p[2] < 4) continue;
      ctx.globalAlpha = dim * .9; ctx.fillText(k.pt.toUpperCase(), p[0], p[1]); hits.push({ x: p[0], y: p[1], con: k.id, cname: k.pt, alt: p[2], az: p[3], label: true }); }
    ctx.globalAlpha = 1; ctx.textAlign = 'left'; ctx.font = '11px system-ui';
    for (const h of hits) if (!h.label && h.mag < (W < 420 ? .9 : 1.3)) { ctx.fillStyle = P.text; ctx.fillText(h.name, h.x + 5, h.y + 4); }
    // planetas, Lua e Sol
    for (const pl of Ceu.planets(date)) { const p = proj(...pl.eq); if (!p) continue;
      ctx.fillStyle = red ? P.star : '#ffe9b0'; ctx.beginPath(); ctx.arc(p[0], p[1], 3.2, 0, 7); ctx.fill();
      ctx.fillStyle = red ? P.text : '#ffe9b0'; ctx.fillText(pl.name, p[0] + 6, p[1] + 4); hits.push({ x: p[0], y: p[1], name: pl.name, planet: true, alt: p[2], az: p[3] }); }
    const M = Ceu.moon(date), mp = proj(...M.eq);
    if (mp) { const r = 9, toward = proj(...Ceu.slerp(M.eq, S.eq, .03), true), ang = Math.atan2(toward[1] - mp[1], toward[0] - mp[0]), k = 1 - 2 * M.lit;
      const dark = red ? '#300' : '#333a48';
      ctx.save(); ctx.translate(mp[0], mp[1]); ctx.rotate(ang);   // +x aponta para o Sol: o lado aceso da Lua
      ctx.fillStyle = dark; ctx.beginPath(); ctx.arc(0, 0, r, 0, 7); ctx.fill();
      ctx.fillStyle = P.moon; ctx.beginPath(); ctx.arc(0, 0, r, -Math.PI / 2, Math.PI / 2); ctx.fill();
      ctx.fillStyle = k > 0 ? dark : P.moon; ctx.beginPath(); ctx.ellipse(0, 0, Math.abs(k) * r + .01, r, 0, k > 0 ? -Math.PI / 2 : Math.PI / 2, k > 0 ? Math.PI / 2 : Math.PI * 1.5); ctx.fill();
      ctx.restore();
      ctx.fillStyle = P.text; ctx.fillText(`${t('sky.lua', { 0: Math.round(M.lit * 100) })}`, mp[0] + 12, mp[1] + 4); hits.push({ x: mp[0], y: mp[1], name: Ceu.moonName(M), moon: M, alt: mp[2], az: mp[3] }); }
    const sp = proj(...S.eq);
    if (sp) { ctx.fillStyle = P.sun; ctx.beginPath(); ctx.arc(sp[0], sp[1], 10, 0, 7); ctx.fill(); hits.push({ x: sp[0], y: sp[1], name: 'Sol', alt: sp[2], az: sp[3] }); }
    ctx.restore();
    // horizonte e pontos cardeais
    ctx.strokeStyle = P.ring; ctx.lineWidth = 2; ctx.beginPath(); ctx.arc(c, c, Rr, 0, 7); ctx.stroke();
    ctx.font = 'bold 14px system-ui'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
    for (const [az, l] of [[0, 'N'], [90, 'L'], [180, 'S'], [270, 'O']]) { const a = (az - rot) * Math.PI / 180;
      ctx.fillStyle = l === 'S' || l === 'N' ? P.guide : P.text; ctx.fillText(l, c + (Rr + 12) * Math.sin(a), c + fy * (Rr + 12) * Math.cos(a)); }
    ctx.textBaseline = 'alphabetic'; ctx.textAlign = 'left';
    $('#sktime').textContent = (offset ? '' : (t('sky.agora') + ' ')) + date.toLocaleString('pt-BR', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
      + (sAlt > -6 ? (' ' + t('sky.dia_estrelas_nao')) : '') + ` · ${Ceu.moonName(M)}`;
    if (last) showHit(last);
  }
  const showHit = h => { const alt = Math.round(h.alt), dir = Ceu.dirName(h.az);
    const what = h.label ? `${t('sky.constelacao')} <b>${esc(h.cname)}</b>` : h.moon ? `<b>${esc(h.name)}</b>, ${Math.round(h.moon.lit * 100)}% iluminada`
      : h.planet ? `${t('sky.planeta')} <b>${esc(h.name)}</b>` : h.name === 'Sol' ? '<b>' + t('sky.sol') + '</b>'
      : `${t('sky.estrela')} <b>${esc(h.name)}</b>${h.con ? ` (${esc(CEU.constelacoes.find(k => k.id === h.con)?.pt || h.con)})` : ''}`;
    $('#skinfo').innerHTML = `${what}: ${alt}° ${t('sky.acima_horizonte_para', { 0: dir })}`; };
  cv.onclick = e => { const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    let best = null, bd = 28 * 28;
    for (const h of hits) { const d = (h.x - x) ** 2 + (h.y - y) ** 2 - (h.label ? 200 : 0); if (d < bd) { bd = d; best = h; } }
    last = best; if (best) showHit(best); else $('#skinfo').textContent = t('sky.nada_com_nome'); };
  $('#skh').oninput = e => { offset = +e.target.value; draw(); };
  $('#sknow').onclick = () => { offset = 0; $('#skh').value = 0; draw(); };
  $('#skrot').onclick = e => { face = (face + 180) % 360; e.target.textContent = `↻ ${t('sky.virar_para')} ${face === 180 ? t('sky.norte') : t('sky.sul')}`; compass = null; stopCompass(); draw(); };
  $('#skred').onclick = e => { const on = !document.body.classList.contains('red-night'); document.body.classList.toggle('red-night', on); store.set('ceu.red', on); e.target.setAttribute('aria-pressed', on); draw(); };
  document.body.classList.toggle('red-night', night);
  cleanups.push(() => document.body.classList.remove('red-night'));
  // bússola do celular: a direção para onde a pessoa olha fica embaixo no mapa.
  // Antes só o alpha era usado; ele só vale com o celular deitado e, com o celular em pé (como o mapa pede), trava
  // e passa a mudar com a inclinação para os lados. Agora a direção sai da orientação completa (alpha, beta e gamma):
  // soma do topo da tela com a traseira do celular, projetada no chão, que funciona em pé, deitado ou inclinado.
  const heading = (al, be, ga, ang) => {
    const r = Math.PI / 180, cA = Math.cos(al * r), sA = Math.sin(al * r), cB = Math.cos(be * r), sB = Math.sin(be * r),
      cG = Math.cos(ga * r), sG = Math.sin(ga * r), ux = Math.sin(ang * r), uy = Math.cos(ang * r);   // topo da tela no aparelho
    // eixos do aparelho em (leste, norte): direita, topo e traseira (para onde a câmera olha)
    const X = [cA * cG - sA * sB * sG, sA * cG + cA * sB * sG], Y = [-sA * cB, cA * cB], B = [-cA * sG - sA * sB * cG, -sA * sG + cA * sB * cG];
    const e = ux * X[0] + uy * Y[0] + B[0], n = ux * X[1] + uy * Y[1] + B[1];
    return Math.hypot(e, n) < 1e-3 ? null : Ceu.norm(Math.atan2(e, n) / r);
  };
  let iosOff = null;   // iPhone: o alpha é relativo; o norte vem do webkitCompassHeading, medido com o celular quase deitado
  const onOri = e => { if (e.alpha == null || e.beta == null || e.gamma == null) return;
    let al = e.alpha;
    if (e.webkitCompassHeading != null) {
      if (iosOff == null || (Math.abs(e.beta) < 40 && Math.abs(e.gamma) < 40)) iosOff = 360 - e.webkitCompassHeading - e.alpha;
      al += iosOff;
    } else if (!e.absolute) return;   // sem norte de verdade, girar só confundiria
    const hd = heading(al, e.beta, e.gamma, screen.orientation?.angle ?? window.orientation ?? 0); if (hd == null) return;
    // deitado = tela virada para cima (com folga para não ficar trocando de vista perto de 50°)
    const up = Math.cos(e.beta * Math.PI / 180) * Math.cos(e.gamma * Math.PI / 180); flat = flat ? up > .55 : up > .7;
    compass = compass == null ? hd : Ceu.norm(compass + .35 * (((hd - compass + 540) % 360) - 180));   // suaviza o tremor do sensor
    if (!onOri.t) onOri.t = requestAnimationFrame(() => { onOri.t = 0; draw(); }); };
  const evName = 'ondeviceorientationabsolute' in window ? 'deviceorientationabsolute' : 'deviceorientation';
  const stopCompass = () => { window.removeEventListener(evName, onOri); flat = false; iosOff = null; $('#skcmp')?.setAttribute('aria-pressed', 'false'); };
  $('#skcmp').onclick = async e => {
    if (e.target.getAttribute('aria-pressed') === 'true') { stopCompass(); compass = null; draw(); return; }
    try { if (typeof DeviceOrientationEvent?.requestPermission === 'function' && await DeviceOrientationEvent.requestPermission() !== 'granted') throw 0; }
    catch { $('#skinfo').textContent = t('sky.navegador_nao_liberou'); return; }
    if (!window.isSecureContext) $('#skinfo').textContent = t('sky.mapa_nao_girar');
    else $('#skinfo').textContent = t('sky.segure_celular_deitado');
    window.addEventListener(evName, onOri); e.target.setAttribute('aria-pressed', 'true');
  };
  cleanups.push(stopCompass);
  // modo imersivo: tela cheia, aponte o celular para o céu (céu desenhado ou câmera)
  $('#skim').onclick = async () => {
    try { if (typeof DeviceOrientationEvent?.requestPermission === 'function') await DeviceOrientationEvent.requestPermission(); } catch {}
    try {
      if (!window.SkyImmersive) await loadScript('/js/ceu-imersivo.js?v=2');
      stopCompass(); compass = null; draw();
      const close = SkyImmersive.open({ pos, CEU, red: document.body.classList.contains('red-night'), offset: () => offset }); cleanups.push(close);
    } catch (er) { $('#skinfo').textContent = `${t('sky.im_falhou')} ${er?.message || ''}`.trim(); }   // mostra o erro em vez de não fazer nada
  };
  const ro = new ResizeObserver(() => draw()); ro.observe(cv.parentElement); cleanups.push(() => ro.disconnect());
  draw(); later(() => { if (!offset) draw(); }, 30000);
}
