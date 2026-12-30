/* Dejar presionado un producto lo selecciona: eliminar (1 o más) o armar un combo (2 o más). */
function productSelect(rows, products, combos = true) {
  document.querySelector('.selbar')?.remove();
  const sel = new Set(), bar = document.createElement('div');
  bar.className = 'selbar';
  bar.innerHTML = '<strong data-n></strong><button class="btn btn-sm btn-danger" data-a="del">Eliminar</button><button class="btn btn-sm btn-primary" data-a="combo">Hacer combo</button><button class="btn btn-sm" data-a="x">Cancelar</button>';
  if (!combos) bar.querySelector('[data-a=combo]').remove();
  const paint = () => {
    rows.forEach(r => r.classList.toggle('picked', sel.has(+r.dataset.row)));
    if (!sel.size) return bar.remove();
    bar.querySelector('[data-n]').textContent = sel.size === 1 ? '1 seleccionado' : sel.size + ' seleccionados';
    const cb = bar.querySelector('[data-a=combo]'); if (cb) cb.disabled = sel.size < 2;
    if (!bar.isConnected) document.body.appendChild(bar);
  };
  const toggle = id => { sel.has(id) ? sel.delete(id) : sel.add(id); paint(); };
  const clear = () => { sel.clear(); paint(); };
  addEventListener('hashchange', clear, { once: true });
  rows.forEach(r => {
    let timer, x, y, held = false;
    const stop = () => clearTimeout(timer);
    r.addEventListener('pointerdown', e => {
      held = false; if (e.button || e.target.closest('button, a')) return;
      x = e.clientX; y = e.clientY;
      timer = setTimeout(() => { held = true; document.activeElement?.blur(); navigator.vibrate?.(30); toggle(+r.dataset.row); }, 500);
    });
    r.addEventListener('pointermove', e => { if (Math.hypot(e.clientX - x, e.clientY - y) > 10) stop(); });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(t => r.addEventListener(t, stop));
    r.addEventListener('contextmenu', e => e.preventDefault());
    r.addEventListener('click', e => {
      if (!held && !sel.size) return;
      e.preventDefault(); e.stopPropagation();
      if (!held) toggle(+r.dataset.row);
      held = false;
    }, true);
  });
  bar.onclick = async e => {
    const a = e.target.dataset.a, list = products.filter(p => sel.has(p.id));
    if (a === 'x') return clear();
    if (a === 'del') {
      const hit = products.filter(c => c.combo && !sel.has(c.id) && JSON.parse(c.combo).some(i => sel.has(i))).map(c => c.name);
      if (!confirm(`¿Eliminar ${list.length === 1 ? `"${list[0].name}"` : list.length + ' productos'}?` + (hit.length ? `\n\nQuedarán agotados estos combos: ${hit.join(', ')}` : ''))) return;
      try { for (const p of list) await api(`/products/${p.id}`, { method: 'DELETE' }); toast('Eliminado'); }
      catch (err) { toast(err.message); }
      clear(); refresh();
    }
    if (a === 'combo') {
      openModal({ title: 'Nuevo combo',
        html: fld('Nombre del combo', `<input id="kn" required maxlength="120" value="${esc('Combo ' + list.map(p => p.name).join(' + ').slice(0, 100))}">`, 'kn') +
          fld(`Precio del combo (por separado: ${ars(list.reduce((t, p) => t + p.price, 0))})`, '<input id="kp" type="number" min="1" step="any" required>', 'kp'),
        onSubmit: async (f, close) => {
          await api('/products/combo', { method: 'POST', body: { ids: list.map(p => p.id), name: f.querySelector('#kn').value, price: Number(f.querySelector('#kp').value) } });
          clear(); close(); toast('Combo creado'); refresh();
        } });
    }
  };
}
