/* Campanita de avisos: arriba en el celular y junto al logo del menú en la compu. */
const Notif = (() => {
  let items = [], busy = false;
  const call = (path, body) => fetch('/api/notifications' + path, { method: body ? 'POST' : 'GET', body: body && JSON.stringify(body),
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + Session.token } }).then(r => r.ok ? r.json() : Promise.reject());
  const paint = () => {
    const n = items.filter(i => i.new).length;
    document.querySelectorAll('.bell b').forEach(b => { b.textContent = n > 9 ? '9+' : n; b.hidden = !n; });
  };
  const load = async () => {
    if (busy || !Session.token || !document.querySelector('.bell')) return;
    busy = true;
    try { items = await call(''); paint(); } catch {} finally { busy = false; }
  };
  const open = async () => {
    await load();
    const box = document.createElement('div');
    box.className = 'notif-ov';
    box.innerHTML = `<section class="notif" role="dialog" aria-label="Notificaciones"><header><strong>Notificaciones</strong><button type="button" class="btn btn-sm" data-x>Cerrar</button></header>
      ${items.map(i => `<article class="${i.new ? 'new' : ''}"><strong>${esc(i.title)}</strong><p>${esc(i.text)}</p><small>${new Date(i.at.replace(' ', 'T') + 'Z').toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })}</small></article>`).join('') || '<p>No tenés avisos todavía.</p>'}</section>`;
    box.onclick = e => { if (e.target === box || e.target.closest('[data-x]')) box.remove(); };
    document.body.appendChild(box);
    if (items[0]?.new) { try { await call('/seen', { at: items[0].at }); items.forEach(i => { i.new = false; }); paint(); } catch {} }
  };
  document.addEventListener('click', e => { if (e.target.closest('.bell')) { e.stopPropagation(); open(); } }, true);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
  setInterval(() => { if (!document.hidden) load(); }, 60000);
  return {
    button: '<button type="button" class="bell" aria-label="Notificaciones"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 9a6 6 0 0 1 12 0c0 6 2 7 2 8H4c0-1 2-2 2-8zM10 20a2 2 0 0 0 4 0"/></svg><b hidden></b></button>',
    refresh: () => { paint(); load(); }
  };
})();
