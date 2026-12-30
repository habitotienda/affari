/* Historial de comprobantes dentro de «Caja y Ventas»: reenviar los que quedaron sin mandar.
   Backend: backend/receipts.py. Usa drawReceiptView() (sale-flow.js), api(), esc(), ars(), Back. */
(() => {
  const when = s => new Date(String(s).replace(' ', 'T'));
  const long = s => when(s).toLocaleDateString('es-AR', { day: 'numeric', month: 'long', year: 'numeric' })
    + (String(s).endsWith('12:00:00') ? '' : ' · ' + when(s).toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit' }));
  const short = s => when(s).toLocaleDateString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric' });

  function openReceipt(m) {
    const r = { ...m, date: long(m.created_at), business: state.user.business, seller: state.user.name };
    const ov = document.createElement('div'); ov.className = 'sv';
    ov.innerHTML = `<div class="sv-box" role="dialog" aria-modal="true" aria-label="Comprobante N.º ${r.number}"><header class="sv-head"><span style="width:36px"></span><h2>Comprobante N.º ${r.number}</h2><button type="button" class="icon-btn" data-x aria-label="Cerrar">${icon('close')}</button></header>
      <div class="sv-body" data-body></div><div class="sv-foot"><button type="button" class="btn btn-block" data-mark></button></div></div>`;
    document.body.appendChild(ov);
    const onKey = e => { if (e.key === 'Escape') close(); }; document.addEventListener('keydown', onKey);
    const bh = Back.open({ onBack: () => { close(); } });
    let changed = false;
    const close = () => { document.removeEventListener('keydown', onKey); Back.release(bh); ov.remove(); if (changed) refresh(); };
    const btn = ov.querySelector('[data-mark]');
    const label = () => { btn.textContent = r.sent_at ? 'Marcar como sin enviar' : 'Marcar como enviado'; };
    const mark = async sent => {
      try { r.sent_at = (await api(`/receipts/${r.number}/sent`, { method: 'POST', body: { sent } })).sent_at; changed = true; label(); } catch (e) { toast(e.message); } };
    btn.onclick = () => mark(!r.sent_at);
    ov.querySelector('[data-x]').onclick = close;
    drawReceiptView(ov.querySelector('[data-body]'), r, () => mark(true));
    label();
  }

  async function drawHistory(box) {
    const all = await api('/receipts'), pend = all.filter(r => !r.sent_at);
    const list = state.rcPend ? pend : all;
    box.innerHTML = `<div class="sv-chips q-filter"><button type="button" class="${state.rcPend ? '' : 'on'}" data-f="0">Todos (${all.length})</button><button type="button" class="${state.rcPend ? 'on' : ''}" data-f="1">Sin enviar (${pend.length})</button></div>
      <div class="card q-list">${list.length ? `<ul>${list.map(r => `<li class="q-row" data-n="${r.number}" tabindex="0" role="button" aria-label="Abrir comprobante ${r.number}">
        <div class="q-top"><strong>N.º ${r.number} · ${esc(r.client ? r.client.name : 'Consumidor final')}</strong><b>${ars(r.total)}</b></div>
        <div class="q-sub"><span>${short(r.created_at)} · ${r.paid ? esc(r.method) : 'Fiado'}</span><span class="q-st ${r.sent_at ? 'aceptado' : 'pendiente'}">${r.sent_at ? 'Enviado' : 'Sin enviar'}</span></div></li>`).join('')}</ul>`
        : `<div class="empty">${all.length ? 'No queda ningún comprobante sin enviar.' : 'Todavía no hay comprobantes. Aparecen acá con cada venta.'}</div>`}</div>`;
    box.querySelectorAll('[data-f]').forEach(b => b.onclick = () => { state.rcPend = b.dataset.f === '1'; drawHistory(box).catch(e => toast(e.message)); });
    box.querySelectorAll('.q-row').forEach(li => { const open = () => openReceipt(all.find(r => r.number == li.dataset.n)); li.onclick = open;
      li.onkeydown = e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); open(); } }; });
  }

  const caja = VIEWS.caja;
  VIEWS.caja = async function (el) {
    await caja(el);
    const table = el.querySelector('.tbl-wrap'); if (!table) return;
    const tabs = document.createElement('div'); tabs.className = 'sv-chips q-filter';
    tabs.innerHTML = '<button type="button" data-t="mov">Movimientos</button><button type="button" data-t="rc">Historial de comprobantes</button>';
    const box = document.createElement('div');
    table.before(tabs, box);
    const show = async () => {
      const rc = state.cajaTab === 'rc';
      tabs.querySelectorAll('button').forEach(b => b.classList.toggle('on', b.dataset.t === (rc ? 'rc' : 'mov')));
      table.hidden = rc; box.hidden = !rc;
      if (rc) try { await drawHistory(box); } catch (e) { toast(e.message); }
    };
    tabs.onclick = e => { const b = e.target.closest('[data-t]'); if (b) { state.cajaTab = b.dataset.t; show(); } };
    await show();
  };
})();
