'use strict';
/* S.S.D. — rede, internet compartilhada e sincronizar estações. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- rede ---------- */
async function netView() {
  const [sys, ms] = await Promise.all([api('system/info'), api('mesh/status')]);
  view().innerHTML = `<h1>${t('nav.net')}</h1><p class="sub">${t('net.sub')}</p>
    <h2>${t('net.addr')}</h2><p>${sys.ips.map(ip => `<code>http://${esc(ip)}:${sys.port}</code>`).join(' ') || t('home.no_net')} <code>http://ssd.local:${sys.port}</code></p><p class="muted">${t('net.addr_help')}</p>
    <p><a class="btn" href="#/sala">💬 ${t('net.room_open')}</a></p>
    <h2>${t('net.internet_compartilhada')}</h2><div id="hot"><p class="muted">${t('net.verificando')}</p></div>
    <h2>${t('net.mesh')}</h2><div id="mesh"></div>
    ${ACCESS.local ? '<h2>' + t('net.sincronizar_estacoes') + '</h2><div id="sync"></div>' : ''}`;
  drawHotspot($('#hot'));
  if (ACCESS.local) drawSync($('#sync'));
  const drawMesh = async () => {
    const s = await api('mesh/status'); const box = $('#mesh'); if (!box || box.dataset.peer) return;
    if (s.state === 'missing') box.innerHTML = `<p class="note">${t('net.mesh_missing')}<br><code>${esc(await hint('mesh'))}</code></p>`;
    else if (s.state === 'stopped') box.innerHTML = `<p class="note">${t('net.mesh_stopped')}</p>`;
    else if (s.state !== 'on') box.innerHTML = `<p class="muted">${t('net.mesh_help')}</p>${s.error ? `<p class="note">${esc(s.error)}</p>` : ''}<button class="btn primary" id="en">${t('net.mesh_on')}</button>`;
    else {
      const peers = await api('mesh/peers');
      box.innerHTML = `<p><button class="btn danger" id="moff">${t('net.mesh_off')}</button></p><dl class="kv"><dt>${t('net.my_addr')}</dt><dd><code>${esc(s.me)}</code></dd><dt>${t('net.ifaces')}</dt><dd>${s.interfaces.map(i => esc(i.name)).join('<br>')}</dd></dl>
        <p class="muted">${t('net.ifaces_help')} <code>${esc(s.config_dir)}/config</code></p><h3>${t('net.peers')}</h3>
        ${peers.length ? peers.map(p => `<div class="region"><div class="grow"><b>${esc(p.name)}</b> <code>${esc(p.hash)}</code></div><button class="btn" data-p="${p.hash}" data-n="${esc(p.name)}">${t('net.talk')}</button></div>`).join('') : `<p class="muted">${t('net.no_peers')}</p>`}`;
      box.querySelectorAll('[data-p]').forEach(b => b.onclick = () => peerChat(b.dataset.p, b.dataset.n));
      $('#moff').onclick = async () => { if (!confirm(t('net.mesh_off_confirm'))) return; await post('mesh/enable', { enabled: false }); drawMesh(); };
    }
    if ($('#en')) $('#en').onclick = async () => { await post('mesh/enable', { enabled: true }); setTimeout(drawMesh, 2500); };
  };
  const peerChat = async (hash, nm) => {
    const box = $('#mesh'); box.dataset.peer = hash;
    box.innerHTML = `<p><a href="#/rede" id="bk">← ${t('back')}</a> <b>${esc(nm)}</b></p><div class="chat" id="pl"></div><form class="compose" id="pf"><input type="text" id="pt" autocomplete="off" placeholder="${t('net.msg')}"><button class="btn primary">${t('send')}</button></form><p class="muted" id="perr"></p>`;
    $('#bk').onclick = e => { e.preventDefault(); delete box.dataset.peer; drawMesh(); };
    const load = async () => { if (box.dataset.peer !== hash) return; const r = await api('mesh/inbox?peer=' + hash); $('#pl').innerHTML = r.map(m => `<div class="msg ${m.outgoing ? 'mine' : 'bot'}">${esc(m.text)}</div>`).join(''); };
    load(); later(load, 3000);
    $('#pf').onsubmit = async e => { e.preventDefault(); const v = $('#pt').value.trim(); if (!v) return; try { await post('mesh/send', { to: hash, text: v }); $('#pt').value = ''; $('#perr').textContent = ''; load(); } catch (er) { $('#perr').textContent = er.message; } };
  };
  drawMesh(); later(drawMesh, 8000);
}

/* ---------- internet compartilhada: a estação com internet (cabo, celular por USB…) cria uma rede Wi-Fi ---------- */
async function drawHotspot(box) {
  if (!box) return;
  let h;
  try { h = await api('mesh/hotspot'); } catch (e) { box.innerHTML = `<p class="note">${esc(e.message)}</p>`; return; }
  const others = (h.stations || []).map(s => `<div class="region"><div class="grow">📶 <b>${esc(s.name)}</b> ${t('hot.compartilha_internet_rede')} <b>${esc(s.net)}</b></div></div>`).join('');
  if (!h.local) {
    box.innerHTML = others ? `${others}<p class="muted">${t('hot.conecte_este_aparelho')}</p>`
      : `<p class="muted">${t('hot.nenhuma_estacao_por')}</p>`;
    return;
  }
  const on = h.state === 'on';
  const why = !h.internet ? t('hot.este_computador_esta')
    : !h.capable ? (h.error || t('hot.este_computador_nao')) : '';
  box.innerHTML = `<p class="muted">${t('hot.este_computador_tem')}</p>
    <dl class="kv"><dt>${t('hot.internet')}</dt><dd>${h.internet ? '✅ ' + esc(h.via || 'conectado') : t('hot.sem_internet')}</dd>
      <dt>${t('hot.situacao')}</dt><dd>${on ? `🟢 compartilhando${h.max ? ` · ${h.clients} ${t('hot.aparelhos_conectados', { 0: h.max })}` : ` · ${h.clients || 0} aparelhos conectados`}` : '⚪ desligado'}</dd></dl>
    ${why && !on ? `<p class="note">${esc(why)}</p>` : ''}${h.error && (on || !why) ? `<p class="note">${esc(h.error)}</p>` : ''}
    <form id="hotf" class="row" onsubmit="return false">
      <label>${t('hot.nome_rede')} <input type="text" id="hssid" maxlength="32" value="${esc(h.ssid || '')}" ${on ? 'disabled' : ''}></label>
      <label>${t('hot.senha')} <input type="text" id="hpass" minlength="8" maxlength="63" value="${esc(h.password || '')}" ${on ? 'disabled' : ''}></label>
    </form>
    <p><button class="btn ${on ? 'danger' : 'primary'}" id="hbtn" ${!on && why ? 'disabled' : ''}>${on ? t('hot.parar_compartilhar') : t('hot.compartilhar_internet_por')}</button></p>
    ${on ? `<p class="muted">${t('hot.nos_celulares_entre')} <b>${esc(h.ssid)}</b>, senha <code>${esc(h.password)}</code>. ${t('hot.fica')} <code>http://192.168.137.1:${location.port || 8765}</code> ${t('hot.windows')}</p>` : ''}
    ${others ? `<h3>${t('hot.outras_estacoes_compartilhando')}</h3>${others}` : ''}`;
  $('#hbtn', box).onclick = async () => {
    const b = { on: !on };
    if (!on) {
      b.ssid = $('#hssid', box).value.trim(); b.password = $('#hpass', box).value;
      if (b.password.length < 8) { alert(t('hot.senha_precisa_ter')); return; }
    }
    drawHotspot(box, true);
    try { const r = await post('mesh/hotspot', b); if (r.error) alert(r.error); } catch (e) { alert(e.message); }
    drawHotspot(box);
  };
}

/* ---------- sincronizar estações: copiar de outra estação o que falta aqui ---------- */
async function drawSync(box) {
  const s = await api('sync/status');
  const fmt = b => b >= 1e9 ? (b / 1e9).toFixed(1) + ' GB' : b >= 1e6 ? Math.round(b / 1e6) + ' MB' : Math.max(1, Math.round(b / 1e3)) + ' KB';
  box.innerHTML = `<p class="muted">${t('sync.copie_outra_estacao')}</p>
    <label class="switch"><input type="checkbox" id="syshare" ${s.share ? 'checked' : ''}><span>${t('sync.deixar_outras_estacoes')}</span></label>
    <h3>${t('sync.copiar_outra_estacao')}</h3>
    ${s.stations.length ? s.stations.map((st, i) => `<div class="region"><div class="grow"><b>${esc(st.name)}</b> <span class="muted">${esc(st.addr.join(' '))}</span></div><button class="btn" data-st="${i}">${t('sync.ver_que_tem')}</button></div>`).join('')
      : '<p class="muted">' + t('sync.nenhuma_estacao_foi') + '</p>'}
    <form class="row" id="syf"><input type="text" id="syaddr" placeholder="${t('sync.192_168_8765')}" autocomplete="off" aria-label="${t('sync.endereco_outra_estacao')}"><button class="btn">${t('sync.ver_que_tem')}</button></form>
    <div id="syres"></div><div id="sytask"></div>`;
  $('#syshare', box).onchange = async e => { await post('sync/share', { on: e.target.checked }); };
  const res = $('#syres', box);
  const look = async addrs => {
    res.innerHTML = '<p class="muted">' + t('sync.consultando_outra_estacao') + '</p>';
    let r; try { r = await post('sync/compare', { addrs }); } catch (e) { res.innerHTML = `<p class="note">${esc(e.message)}</p>`; return; }
    const groups = {}; for (const it of r.items) (groups[it.kind] ??= []).push(it);
    const names = { mapa: '🗺️ Mapas', wiki: t('sync.wikipedia'), proprio: t('sync.mapas_proprios'), guia: '✚ Guias', mda: '⚜ MDA Wiki' };
    const row = it => `<label class="switch"><input type="checkbox" data-id="${esc(it.id)}" ${it.state === 'falta' ? 'checked' : ''}><span>${esc(it.title)}
      <span class="muted">${it.size ? fmt(it.size) : ''}${it.state === 'diferente' ? (' ' + t('sync.versao_diferente_daqui')) : ''}</span></span></label>`;
    const html = Object.entries(names).map(([k, label]) => { const g = groups[k] || []; if (!g.length) return '';
      const need = g.filter(i => i.state !== 'tem'), have = g.length - need.length;
      if (k === 'mda') return `<h4>${label}</h4>${need.length ? `<label class="switch"><input type="checkbox" data-mda checked><span>${need.length} ${t('sync.pagina_que_faltam')}</span></label>` : ''}${have ? `<p class="muted">${have} ${t('sync.pagina_estao_aqui')}</p>` : ''}`;
      return `<h4>${label}</h4>${need.map(row).join('')}${have ? `<p class="muted">${have} ${t('sync.aqui', { 0: have > 1 ? t('sync.estao') : t('sync.esta') })}</p>` : ''}`; }).join('');
    const mdaIds = (groups.mda || []).filter(i => i.state !== 'tem').map(i => i.id);
    res.innerHTML = `<h3>${esc(r.name)} <span class="muted">${esc(r.url)}</span></h3>${html || '<p class="muted">' + t('sync.outra_estacao_nao') + '</p>'}
      ${r.items.some(i => i.state !== 'tem') ? '<p><button class="btn primary" id="sygo">' + t('sync.copiar_que_esta') + '</button> <span class="muted" id="sysum"></span></p>' : '<p>✅ ' + t('sync.esta_estacao_tem') + '</p>'}`;
    const sum = () => { const ids = [...res.querySelectorAll('[data-id]:checked')].map(x => x.dataset.id);
      const b = r.items.filter(i => ids.includes(i.id)).reduce((a, i) => a + i.size, 0); if ($('#sysum')) $('#sysum').textContent = b ? `${t('sync.total')} ${fmt(b)}` : ''; return ids; };
    res.onchange = sum; sum();
    if ($('#sygo')) $('#sygo').onclick = async () => {
      const ids = sum().concat($('[data-mda]', res)?.checked ? mdaIds : []);
      if (!ids.length) return alert(t('sync.marque_que_deseja'));
      try { await post('sync/pull', { url: r.url, ids }); res.innerHTML = ''; watch(); } catch (e) { alert(e.message); }
    };
  };
  box.querySelectorAll('[data-st]').forEach(b => b.onclick = () => look(s.stations[+b.dataset.st].addr));
  $('#syf', box).onsubmit = e => { e.preventDefault(); const v = $('#syaddr', box).value.trim(); if (v) look([v]); };
  const tbox = $('#sytask', box);
  const watch = async () => {
    const tk = (await api('sync/status')).task; if (!tbox.isConnected) return;
    if (tk.state === 'running') { const pc = tk.total ? Math.round(100 * tk.done / tk.total) : 0;
      tbox.innerHTML = `<p>⏳ ${esc(tk.msg || t('sync.copiando'))}</p><progress max="100" value="${pc}"></progress>`; setTimeout(watch, 1500); }
    else if (tk.state === 'done') tbox.innerHTML = `<p>✅ ${esc(tk.msg)}</p>`;
    else if (tk.state === 'error') tbox.innerHTML = `<p class="note">${t('sync.copia_parou_tente', { 0: esc(tk.msg) })}</p>`;
  };
  if (s.task.state === 'running') watch();
}
