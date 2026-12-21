'use strict';
/* S.S.D. — ajustes. Parte da interface: os arquivos são carregados em ordem pelo index.html e compartilham as funções de app.js. */

/* ---------- ajustes ---------- */
async function settings() {
  const [cfg, sys, ai] = await Promise.all([api('system/settings'), api('system/info'), api('ai/status')]);
  const sw = (k, label, help) => `<label class="switch"><input type="checkbox" data-k="${k}" ${cfg[k] ? 'checked' : ''}><span>${t(label)}${help ? `<br><span class="muted">${t(help)}</span>` : ''}</span></label>`;
  const hw = sys.hardware;
  view().innerHTML = `<h1>${t('nav.settings')}</h1>
    <h2>${t('set.system')}</h2><dl class="kv"><dt>${t('set.version')}</dt><dd>${esc(sys.version)}</dd><dt>CPU</dt><dd>${esc(hw.cpu)} (${hw.cores})</dd><dt>RAM</dt><dd>${hw.available_mb} / ${hw.total_mb} MB</dd><dt>${t('set.disk')}</dt><dd>${hw.disk_free_gb} GB</dd><dt>${t('set.data')}</dt><dd><code>${esc(sys.data_dir)}</code></dd>
    <dt>${t('set.tools')}</dt><dd>${Object.entries(sys.tools).map(([k, v]) => `<span class="pill">${v ? '✓' : '✗'} ${k}</span>`).join(' ')}</dd></dl>
    <h2>${t('set.network')}</h2><label class="switch"><input type="checkbox" data-k="host" ${cfg.host === '0.0.0.0' ? 'checked' : ''}><span>${t('set.lan')}<br><span class="muted">${t('set.lan_help')}</span></span></label>${sw('mdns', 'set.mdns')}
    <h2>${t('nav.ai')}</h2>${sw('ai_enabled', 'set.ai_on')}
    <p><label>${t('set.ai_model')} <select data-k="ai_model">${Object.entries(ai.models).map(([k, v]) => `<option value="${k}" ${cfg.ai_model === k ? 'selected' : ''}>${esc(v.label)} — RAM ${esc(v.ram)}</option>`).join('')}</select></label></p>
    <p><label>${t('set.ai_idle')} <input type="number" min="1" max="120" data-k="ai_idle_minutes" value="${cfg.ai_idle_minutes}" style="width:5rem"></label></p>
    <h2>${t('gps.title')}</h2>${sw('allow_ip_geolocation', 'set.ip_geo', 'set.ip_geo_help')}${sw('online_search', 'set.online_search', 'set.online_search_help')}
    <h2>${t('set.clients')}</h2>${ACCESS.local ? `<p class="muted">${t('set.clients_help')}</p>
      <div class="menus-pick">${NAV.filter(([h]) => h).map(([h, k]) => `<label class="switch"><input type="checkbox" data-menu="${h}" ${(cfg.client_menus || []).includes(h) ? 'checked' : ''}><span>${ICON[h]} ${t(k)}</span></label>`).join('')}</div>`
      : `<p class="muted">${t('set.clients_local')}</p>`}
    <p class="note">${t('set.restart')}</p>
    <h2>${t('un.title')}</h2><p class="muted">${t('un.help')}</p><button class="btn danger" id="unb">${t('un.btn')}</button>`;
  $('#unb').onclick = uninstallDialog;
  view().onchange = async e => {
    if (e.target.dataset.menu) return post('system/settings', { client_menus: [...view().querySelectorAll('[data-menu]:checked')].map(x => x.dataset.menu) });
    const el = e.target.closest('[data-k]'); if (!el) return;
    let v = el.type === 'checkbox' ? el.checked : el.type === 'number' ? +el.value : el.value;
    if (el.dataset.k === 'host') v = v ? '0.0.0.0' : '127.0.0.1';
    await post('system/settings', { [el.dataset.k]: v });
  };
}

async function uninstallDialog() {
  const p = await api('system/uninstall');
  const ov = document.createElement('div'); ov.id = 'unpop'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true'); ov.setAttribute('aria-label', t('un.title'));
  const ck = (id, on, label, path, ok = true) => ok ? `<label class="switch"><input type="checkbox" id="${id}" ${on ? 'checked' : ''}><span>${label}${path ? `<br><code>${esc(path)}</code>` : ''}</span></label>` : '';
  ov.innerHTML = `<div class="unbox"><h2>${t('un.title')}</h2>
    ${!p.allowed ? `<p class="note">${t('un.not_here')}</p><div class="row"><button class="btn" data-close>${t('close')}</button></div>` : `
    <p>${t('un.choose')}</p>
    ${ck('und', true, `${t('un.data')} <span class="pill">${mb(p.data_mb)}</span>`, p.data_dir, p.data_ok)}
    ${ck('unp', true, t('un.program'), p.venv, p.venv_ok)}
    ${ck('unf', true, t('un.firewall'), '', p.firewall)}
    <p class="note">${t('un.keep').replace('{dir}', `<code>${esc(p.program_dir)}</code>`)}</p>
    <p><label>${t('un.type')} <input id="unc" autocomplete="off" spellcheck="false" style="width:12rem"></label></p>
    <div class="row"><button class="btn" data-close>${t('cancel')}</button><button class="btn danger" id="ungo" disabled>${t('un.go')}</button></div><p id="unerr" class="note" hidden></p>`}</div>`;
  document.body.append(ov);
  const close = () => { ov.remove(); document.removeEventListener('keydown', onKey); };
  const onKey = e => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  ov.onclick = e => { if (e.target === ov || e.target.closest('[data-close]')) close(); };
  if (!p.allowed) return;
  const go = $('#ungo', ov), any = () => ['#und', '#unp', '#unf'].some(s => $(s, ov)?.checked);
  const check = () => { go.disabled = $('#unc', ov).value.trim().toUpperCase() !== 'DESINSTALAR' || !any(); };
  ov.oninput = check; ov.onchange = check; $('#unc', ov).focus();
  go.onclick = async () => {
    go.disabled = true;
    try {
      const r = await post('system/uninstall', { confirm: 'DESINSTALAR', data: !!$('#und', ov)?.checked, program: !!$('#unp', ov)?.checked, firewall: !!$('#unf', ov)?.checked });
      if (r.error) throw new Error(r.error);
      close(); cleanups.splice(0).forEach(f => { try { f(); } catch {} });
      document.body.innerHTML = `<main style="max-width:640px;margin:4rem auto;padding:1rem;font-family:system-ui"><h1>${t('un.done_title')}</h1>
        <p>${t('un.done').replace('{dir}', `<code>${esc(r.program_dir)}</code>`)}</p></main>`;
    } catch (e) { const el = $('#unerr', ov); el.hidden = false; el.textContent = e.message; go.disabled = false; }
  };
}
