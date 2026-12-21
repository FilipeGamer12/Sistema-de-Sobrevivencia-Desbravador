'use strict';
/* S.S.D. — sala local (chat). Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- sala local ---------- */
async function roomView() {
  const me = await api('mesh/nick');
  view().innerHTML = `<div class="room-page"><div class="row"><h1 class="grow">${t('nav.room')}</h1>
      <span class="nick">${t('net.you_are')} <b id="nk">${esc(me.name)}</b> <button class="btn" id="nked">${t('net.nick_change')}</button></span></div>
    <p class="muted"><span>${t('net.room_help')}</span> <span id="rinfo"></span>${ACCESS.local ? ` <button class="btn danger" id="rclr">${t('room.limpar_sala')}</button>` : ''}</p>
    <div class="chat room-log" id="room" aria-live="polite"></div>
    <form class="compose" id="rf"><input type="text" id="rt" class="grow" autocomplete="off" placeholder="${t('net.msg')}" aria-label="${t('net.msg')}"><button class="btn primary">${t('send')}</button></form></div>`;
  let last = 0; const room = $('#room');
  const poll = async () => {
    const r = await api('mesh/room/poll?after=' + last);
    for (const m of r) {
      if (m.id <= last) continue;
      if (m.system) { room.innerHTML = ''; last = m.id; const p = document.createElement('p'); p.className = 'muted'; p.textContent = m.text; room.append(p); continue; }
      last = m.id; const d = document.createElement('div'); d.className = 'msg ' + (m.mine ? 'mine' : 'bot') + (m.mesh ? ' mesh' : '');
      d.innerHTML = `<small>${esc(m.name)} · ${new Date(m.ts * 1000).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}</small>${esc(m.text)}`;
      room.append(d);
    }
    if (r.length) room.scrollTop = room.scrollHeight;
    if (!room.children.length) room.innerHTML = `<p class="muted" id="empty">${t('net.room_empty')}</p>`; else $('#empty')?.remove();
  };
  poll(); later(poll, 2500);
  // malha: mostra com quantas outras estações S.S.D. a sala está ligada
  const info = async () => { const i = await api('mesh/room/info'); const n = i.stations.length;
    $('#rinfo').textContent = i.mesh === 'on' ? `📡 ${t('room.ligada_malha', { 0: n ? `: ${n} ${n === 1 ? t('room.outra_estacao') : t('room.outras_estacoes')} (${i.stations.map(x => x.name).join(', ')})` : t('room.nenhuma_outra_estacao') })}` : ''; };
  info().catch(() => {}); later(info, 30000);
  if ($('#rclr')) $('#rclr').onclick = async () => { if (!confirm(t('room.apagar_todas_mensagens'))) return; await post('mesh/room/clear', {}); poll(); };
  $('#rf').onsubmit = async e => { e.preventDefault(); const v = $('#rt').value.trim(); if (!v) return; $('#rt').value = ''; await post('mesh/room/send', { text: v }); poll(); };
  $('#nked').onclick = async () => {
    const v = prompt(t('net.nick_prompt'), $('#nk').textContent); if (!v || v.trim() === $('#nk').textContent) return;
    try { const r = await post('mesh/nick', { name: v }); $('#nk').textContent = r.name; } catch (er) { alert(er.message); }
  };
  $('#rt').focus();
}
