'use strict';
/* S.S.D. — céu noturno, modo imersivo (carregado só quando a pessoa toca em "Modo imersivo").
   Tela cheia: aponte o celular para o céu e veja as estrelas, constelações, planetas, Lua e Sol naquela direção.
   Dois fundos: "Céu" (desenhado, só com os sensores de movimento) e "Câmera" (a imagem da câmera de trás por baixo).
   A câmera só é pedida quando a pessoa escolhe esse fundo. Sem sensores (computador), arraste para olhar em volta. */
window.SkyImmersive = (() => {
  const R = Math.PI / 180;
  const norm = x => ((x % 360) + 360) % 360;
  // eixos do aparelho (direita, topo, frente da tela) em coordenadas do lugar (leste, norte, cima)
  function deviceAxes(al, be, ga) {
    const cA = Math.cos(al * R), sA = Math.sin(al * R), cB = Math.cos(be * R), sB = Math.sin(be * R), cG = Math.cos(ga * R), sG = Math.sin(ga * R);
    return [[cA * cG - sA * sB * sG, sA * cG + cA * sB * sG, -cB * sG],
            [-sA * cB, cA * cB, sB],
            [cA * sG + sA * sB * cG, sA * sG - cA * sB * cG, cB * cG]];
  }
  // olhar sem sensor (arrastando): para onde a câmera aponta (azimute, altura) e eixos equivalentes
  function lookAxes(az, alt) {
    const f = [Math.cos(alt * R) * Math.sin(az * R), Math.cos(alt * R) * Math.cos(az * R), Math.sin(alt * R)];
    const x = [Math.cos(az * R), -Math.sin(az * R), 0];                         // direita: horizontal
    const y = [x[1] * f[2] - x[2] * f[1], x[2] * f[0] - x[0] * f[2], x[0] * f[1] - x[1] * f[0]];   // topo = direita × frente
    return [x, y, f.map(v => -v)];                                              // a tela olha para trás da câmera
  }
  const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
  const enu = (alt, az) => [Math.cos(alt * R) * Math.sin(az * R), Math.cos(alt * R) * Math.cos(az * R), Math.sin(alt * R)];

  function open({ pos, CEU, red, offset = () => 0 }) {
    const T = k => t('sky.im_' + k);
    const box = document.createElement('div');
    box.className = 'sky-im' + (red ? ' red' : '');
    box.innerHTML = `<video playsinline muted autoplay></video><canvas></canvas>
      <div class="sky-im-top"><button class="btn" data-a="sair">✕ ${T('sair')}</button><span class="grow"></span>
        <button class="btn" data-a="cam" aria-pressed="false">📷 ${T('camera')}</button></div>
      <div class="sky-im-bot"><p class="sky-im-info" aria-live="polite">${T('aponte')}</p>
        <div class="row"><button class="btn" data-a="menos" aria-label="${T('afastar')}">−</button><button class="btn" data-a="mais" aria-label="${T('aproximar')}">+</button></div></div>`;
    document.body.append(box);
    const cv = box.querySelector('canvas'), ctx = cv.getContext('2d'), video = box.querySelector('video'), info = box.querySelector('.sky-im-info');
    let fov = store.get('ceu.fov', 65), axes = null, sensor = false, drag = { az: pos.lat < 0 ? 180 : 0, alt: 35 }, stream = null, hits = [], raf = 0, iosOff = null, closed = false;
    let cache = null, cacheT = 0, lock = null;
    const hint = k => T(k) + (sky().sunAlt > -6 ? ' ' + T('dia') : '');
    info.textContent = hint('aponte');

    // posições no céu (leste, norte, cima): recalculadas a cada 20 s, o desenho só gira
    function sky() {
      const now = Date.now() + offset() * 60000; if (cache && Math.abs(now - cacheT) < 20000) return cache;
      const date = new Date(now), st = Ceu.lst(date, pos.lon), aa = (ra, dec) => Ceu.altAz(ra, dec, pos.lat, st);
      const pt = (ra, dec) => { const [alt, az] = aa(ra, dec); return { v: enu(alt, az), alt, az }; };
      const S = Ceu.sun(date), M = Ceu.moon(date);
      cache = {
        stars: CEU.estrelas.map(([ra, dec, mag, bv], i) => ({ ...pt(ra, dec), mag, bv, name: CEU.nomes[i]?.[0] })).filter(s => s.mag < 5.5),
        lines: Object.values(CEU.linhas).flatMap(segs => segs.map(seg => seg.map(([ra, dec]) => pt(ra, dec).v))),
        cons: CEU.constelacoes.filter(k => k.rank <= 2 || k.id === 'Cru').map(k => ({ ...pt(...k.c), name: k.pt })),
        planets: Ceu.planets(date).map(p => ({ ...pt(...p.eq), name: p.name })),
        moon: { ...pt(...M.eq), name: Ceu.moonName(M), lit: M.lit }, sun: { ...pt(...S.eq), name: t('sky.sol') },
        sunAlt: aa(...S.eq)[0],
      };
      cacheT = now; return cache;
    }

    // sensores: orientação completa do celular, com o norte de verdade
    const onOri = e => {
      if (e.alpha == null || e.beta == null || e.gamma == null) return;
      let al = e.alpha;
      if (e.webkitCompassHeading != null) {
        if (iosOff == null || (Math.abs(e.beta) < 40 && Math.abs(e.gamma) < 40)) iosOff = 360 - e.webkitCompassHeading - e.alpha;
        al += iosOff;
      } else if (!e.absolute) return;
      const a = deviceAxes(al, e.beta, e.gamma);
      // suaviza o tremor do sensor (média móvel dos eixos)
      axes = axes && sensor ? axes.map((v, i) => v.map((x, j) => x + .3 * (a[i][j] - x))) : a;
      if (!sensor) { sensor = true; info.textContent = hint('aponte'); }
    };
    const evName = 'ondeviceorientationabsolute' in window ? 'deviceorientationabsolute' : 'deviceorientation';
    window.addEventListener(evName, onOri);
    const noSensor = setTimeout(() => { if (!sensor) info.textContent = hint('sem_sensor'); }, 1500);

    // computador ou celular sem sensor: arrastar para olhar em volta
    let down = null;
    cv.onpointerdown = e => { down = { x: e.clientX, y: e.clientY, moved: false }; cv.setPointerCapture(e.pointerId); };
    cv.onpointermove = e => { if (!down || sensor) return; const k = fov / cv.clientHeight, dx = e.clientX - down.x, dy = e.clientY - down.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) down.moved = true;
      drag.az = norm(drag.az - dx * k); drag.alt = Math.max(-80, Math.min(89, drag.alt + dy * k)); down.x = e.clientX; down.y = e.clientY; };
    cv.onpointerup = e => { const was = down; down = null; if (was && !was.moved) tap(e); };

    function tap(e) {
      const r = cv.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
      let best = null, bd = 30 * 30;
      for (const h of hits) { const d = (h.x - x) ** 2 + (h.y - y) ** 2; if (d < bd) { bd = d; best = h; } }
      info.textContent = best ? `${best.name}: ${Math.round(best.alt)}° ${t('sky.acima_horizonte_para', { 0: Ceu.dirName(best.az) })}` : t('sky.nada_com_nome');
    }

    function frame() {
      raf = requestAnimationFrame(frame);
      const dpr = window.devicePixelRatio || 1, W = box.clientWidth, H = box.clientHeight;
      if (cv.width !== Math.round(W * dpr) || cv.height !== Math.round(H * dpr)) { cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const [X, Y, Z] = sensor && axes ? axes : lookAxes(drag.az, drag.alt);
      // eixos da tela (a tela pode estar deitada: o desenho acompanha a rotação da tela)
      const ang = (screen.orientation?.angle ?? window.orientation ?? 0) * R, ca = Math.cos(ang), sa = Math.sin(ang);
      const up = sensor ? X.map((v, i) => sa * v + ca * Y[i]) : Y, right = sensor ? X.map((v, i) => ca * v - sa * Y[i]) : X, fwd = Z.map(v => -v);
      const f = (H / 2) / Math.tan(fov * R / 2), cx = W / 2, cy = H / 2;
      const proj = v => { const z = dot(v, fwd); if (z < .05) return null; return [cx + f * dot(v, right) / z, cy - f * dot(v, up) / z]; };
      const S = sky(), cam = !!stream, P = red ? { star: '#ff5a4a', line: 'rgba(255,70,60,.45)', text: '#ff7a60', ground: 'rgba(40,0,0,.85)', hz: '#ff5a4a' }
        : { star: '#fff', line: 'rgba(140,190,255,.5)', text: '#cfe0ff', ground: cam ? 'rgba(10,20,10,.35)' : '#0d1a10', hz: '#f2b705' };
      // fundo: céu desenhado (cor pelo Sol) ou transparente sobre a câmera
      // o céu desenhado é sempre o da noite: de dia as estrelas também aparecem (o Sol continua no lugar certo)
      const day = 0;
      ctx.clearRect(0, 0, W, H);
      if (!cam) { ctx.fillStyle = red ? '#120000' : `rgb(${7 + day * 40},${18 + day * 80},${36 + day * 130})`; ctx.fillRect(0, 0, W, H); }
      // chão: metade da tela abaixo do horizonte (o horizonte é uma reta na imagem)
      const zU = [0, 0, 1], a = dot(right, zU) / f, b = -dot(up, zU) / f, c0 = dot(fwd, zU) - a * cx - b * cy;   // a·x + b·y + c0 > 0: céu
      const side = (x, y) => a * x + b * y + c0, corners = [[0, 0], [W, 0], [W, H], [0, H]], poly = [];
      corners.forEach((p, i) => { const q = corners[(i + 1) % 4], sp = side(...p), sq = side(...q);
        if (sp <= 0) poly.push(p); if ((sp <= 0) !== (sq <= 0)) { const k = sp / (sp - sq); poly.push([p[0] + k * (q[0] - p[0]), p[1] + k * (q[1] - p[1])]); } });
      const dim = 1 - day * .85;
      // linhas das constelações
      ctx.strokeStyle = P.line; ctx.lineWidth = 1;
      for (const seg of S.lines) { ctx.beginPath(); let pen = false;
        for (const v of seg) { const p = proj(v); if (!p) { pen = false; continue; } pen ? ctx.lineTo(...p) : ctx.moveTo(...p); pen = true; } ctx.stroke(); }
      hits = [];
      const zoom = 65 / fov;
      // todas as estrelas, também sobre a câmera
      for (const s of S.stars) { if (s.mag > 5 + Math.log2(zoom)) continue; const p = proj(s.v); if (!p || p[0] < -10 || p[1] < -10 || p[0] > W + 10 || p[1] > H + 10) continue;
        const r = Math.max(.7, (5.6 - s.mag) * .8) * Math.min(2, zoom ** .5);
        ctx.globalAlpha = dim * (s.alt < 0 ? .35 : 1); ctx.fillStyle = red ? P.star : s.bv < 0 ? '#bcd2ff' : s.bv < .5 ? '#f4f6ff' : s.bv < 1 ? '#fff2c8' : '#ffd9a0';
        ctx.beginPath(); ctx.arc(p[0], p[1], r, 0, 7); ctx.fill();
        if (s.name) { hits.push({ x: p[0], y: p[1], name: s.name, alt: s.alt, az: s.az }); if (s.mag < 1.6) { ctx.fillStyle = P.text; ctx.font = '12px system-ui'; ctx.fillText(s.name, p[0] + 6, p[1] + 4); } } }
      ctx.globalAlpha = 1; ctx.font = '12px system-ui'; ctx.textAlign = 'center';
      for (const k of S.cons) { const p = proj(k.v); if (!p) continue; ctx.fillStyle = P.text; ctx.globalAlpha = .75; ctx.fillText(k.name.toUpperCase(), ...p);
        hits.push({ x: p[0], y: p[1], name: k.name, alt: k.alt, az: k.az }); }
      ctx.globalAlpha = 1; ctx.textAlign = 'left';
      for (const pl of S.planets) { const p = proj(pl.v); if (!p) continue; ctx.fillStyle = red ? P.star : '#ffe9b0'; ctx.beginPath(); ctx.arc(...p, 3.5, 0, 7); ctx.fill();
        ctx.fillText(pl.name, p[0] + 7, p[1] + 4); hits.push({ x: p[0], y: p[1], name: pl.name, alt: pl.alt, az: pl.az }); }
      for (const [o, col, rad] of [[S.moon, red ? '#ff8a70' : '#f4f1e4', 10], [S.sun, red ? '#ff6a3a' : '#ffd34d', 13]]) { const p = proj(o.v); if (!p) continue;
        ctx.fillStyle = col; ctx.beginPath(); ctx.arc(...p, rad * Math.min(2, zoom), 0, 7); ctx.fill(); ctx.fillStyle = P.text; ctx.fillText(o.name, p[0] + rad + 4, p[1] + 4);
        hits.push({ x: p[0], y: p[1], name: o.name, alt: o.alt, az: o.az }); }
      if (poly.length > 2) { ctx.fillStyle = P.ground; ctx.beginPath(); poly.forEach((p, i) => i ? ctx.lineTo(...p) : ctx.moveTo(...p)); ctx.fill(); }
      // horizonte e pontos cardeais
      ctx.strokeStyle = P.hz; ctx.lineWidth = 1.5; ctx.beginPath(); let pen = false;
      for (let az = 0; az <= 360; az += 3) { const p = proj(enu(0, az)); if (!p) { pen = false; continue; } pen ? ctx.lineTo(...p) : ctx.moveTo(...p); pen = true; } ctx.stroke();
      ctx.font = 'bold 18px system-ui'; ctx.textAlign = 'center'; ctx.fillStyle = P.hz;
      for (const [az, l] of [[0, 'N'], [45, 'NE'], [90, 'L'], [135, 'SE'], [180, 'S'], [225, 'SO'], [270, 'O'], [315, 'NO']]) { const p = proj(enu(0, az)); if (p) ctx.fillText(l, p[0], p[1] + 22); }
      ctx.textAlign = 'left';
    }

    async function camera(on) {
      const btn = box.querySelector('[data-a=cam]');
      if (!on) { stream?.getTracks().forEach(tr => tr.stop()); stream = null; video.srcObject = null; btn.setAttribute('aria-pressed', 'false'); btn.textContent = '📷 ' + T('camera'); return; }
      try {
        if (!navigator.mediaDevices?.getUserMedia) throw new Error(window.isSecureContext ? T('camera_sem_suporte') : T('camera_https'));
        stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: 'environment' } }, audio: false });
        if (closed) { stream.getTracks().forEach(tr => tr.stop()); return; }
        video.srcObject = stream; btn.setAttribute('aria-pressed', 'true'); btn.textContent = '✨ ' + T('ceu_desenhado');
        info.textContent = T('camera_dica');
      } catch (er) { stream = null; info.textContent = `${T('camera_falhou')} ${er.message || ''}`.trim(); }
    }

    function close() {
      if (closed) return; closed = true;
      cancelAnimationFrame(raf); clearTimeout(noSensor); window.removeEventListener(evName, onOri); camera(false);
      lock?.release?.().catch(() => {}); if (document.fullscreenElement) document.exitFullscreen?.().catch(() => {});
      window.removeEventListener('hashchange', close); box.remove();
    }
    box.onclick = e => { const a = e.target.closest('[data-a]')?.dataset.a; if (!a) return;
      if (a === 'sair') close();
      else if (a === 'cam') camera(!stream);
      else { fov = Math.max(20, Math.min(100, fov * (a === 'mais' ? .8 : 1.25))); store.set('ceu.fov', fov); } };
    window.addEventListener('hashchange', close);   // botão Voltar / trocar de tela fecha o modo imersivo
    // tela cheia quando o navegador deixa; no app Android (e em quem não deixa) a camada fixa já cobre a tela toda.
    // Sair da tela cheia (gesto do sistema) não fecha o modo: antes, no app, a tela cheia entrava e saía na hora e o modo fechava sozinho.
    try { box.requestFullscreen?.()?.catch?.(() => {}); } catch {}
    navigator.wakeLock?.request('screen').then(l => { lock = l; }).catch(() => {});   // tela não apaga enquanto olha o céu
    frame();
    return close;
  }
  return { open, deviceAxes, lookAxes };
})();
