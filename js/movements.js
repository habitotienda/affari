/* Corregir entradas y salidas: editar, anular y restaurar (backend/movements.py).
   Usa openModal(), fld(), methodSeg(), todayISO() (views.js), api(), esc(), icon(), ars(), toast() y refresh(). */

const mvLockMsg = m => m.locked === 'comprobante'
  ? 'Viene de un comprobante: se anula desde Comprobantes.'
  : 'Es un pago a un proveedor: no se corrige desde Caja.';

/* Aviso con más tiempo que toast() (los avisos largos no se alcanzan a leer en 2 segundos) */
function mvNotice(msg) {
  const t = document.createElement('div'); t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), msg.length > 60 ? 6500 : 2600);
}
const mvDay = iso => String(iso).slice(0, 10).split('-').reverse().join('/');
/* Si el día corregido ya tenía cierre de caja, el cierre guardado no se recalcula: se avisa para que lo revisen */
const mvClosedNote = r => r && r.closed_days && r.closed_days.length
  ? ` · Ojo: ${r.closed_days.map(mvDay).join(', ')} ya tenía cierre de caja, revisalo en Flujo de caja.` : '';

/* Botones de cada fila. `compact` = solo íconos (tablas angostas). Va dentro de un <td>. */
function mvActions(m, ix, compact) {
  if (m.locked) return `<div class="act"><span class="mv-lock" role="img" title="${esc(mvLockMsg(m))}" aria-label="${esc(mvLockMsg(m))}">${icon('lock', 15)}</span></div>`;
  if (m.voided_at) return `<div class="act"><button type="button" class="btn btn-sm" data-mv="restore" data-ix="${ix}">Restaurar</button></div>`;
  return `<div class="act">
    <button type="button" class="btn btn-sm" data-mv="edit" data-ix="${ix}" title="Editar" aria-label="Editar movimiento">${icon('edit', 15)}${compact ? '' : 'Editar'}</button>
    <button type="button" class="btn btn-sm btn-danger" data-mv="void" data-ix="${ix}" title="Anular" aria-label="Anular movimiento">${icon('close', 15)}${compact ? '' : 'Anular'}</button></div>`;
}

/* En celular la columna de acciones queda fuera de pantalla (la tabla se desliza de costado): se repiten bajo el concepto, solo en pantallas angostas */
const mvInline = (m, ix) => m.locked ? '' : `<div class="mv-inline">${mvActions(m, ix)}</div>`;

function bindMoveActions(el, list) {
  const run = { edit: openMoveEdit, void: openMoveVoid, restore: restoreMove };
  el.querySelectorAll('[data-mv]').forEach(b => {
    b.onclick = e => { e.stopPropagation(); run[b.dataset.mv](list[+b.dataset.ix]); };     // sin esto la fila (venta de varios productos) también se abriría
    b.onkeydown = e => e.stopPropagation();
  });
}

/* ---------- Editar ---------- */
function openMoveEdit(m) {
  const multi = !!m.items, pay = !!m.is_payment, fiado = m.kind === 'fiado';
  const hasItem = !multi && !pay && m.kind !== 'salida' && !!m.product_id && m.qty > 0;      // vendió un producto: la cantidad toca el stock
  const plain = !multi && !pay && !hasItem && !fiado;                                       // sin producto: se puede pasar de entrada a salida
  const today = todayISO(), day = String(m.created_at).slice(0, 10);
  const title = multi ? 'Editar venta' : pay ? 'Editar cobro de fiado' : fiado ? 'Editar fiado' : m.kind === 'salida' ? 'Editar gasto' : 'Editar venta';
  const kindSeg = plain ? `<div class="field"><label>Tipo de movimiento</label><div class="seg"><label><input type="radio" name="mk" value="entrada"${m.kind === 'entrada' ? ' checked' : ''}><span>Entrada</span></label><label><input type="radio" name="mk" value="salida"${m.kind === 'salida' ? ' checked' : ''}><span>Salida</span></label></div></div>` : '';
  const concept = multi
    ? fld('Nombre de la venta', `<input id="ec" maxlength="160" value="${esc(m.title || '')}" placeholder="Opcional">`, 'ec')
    : fld('Concepto', `<input id="ec" maxlength="160" value="${esc(m.concept)}" required>`, 'ec');
  const amount = multi
    ? fld('Total de la venta', `<input value="${esc(ars(m.amount))}" disabled>`) + `<p class="muted mv-hint">Esta venta tiene ${m.items.length} productos: acá podés cambiar el nombre, el medio de pago y la fecha. Si faltó alguno, sumalo con «Agregar productos».</p>`
    : fld('Monto (ARS)', `<input id="ea" type="number" min="0.01" step="any" inputmode="decimal" value="${m.amount}" required>`, 'ea');
  const qty = hasItem
    ? fld(`Cantidad${m.product_name ? ' · ' + esc(m.product_name) : ''}`, `<input id="eq" type="number" min="1" step="1" inputmode="numeric" value="${m.qty}" required>`, 'eq') + '<p class="muted mv-hint">Al cambiar la cantidad se ajusta el stock.</p>'
    : '';
  const note = fiado && !multi ? '<p class="muted mv-hint">Si cambiás el monto, también cambia lo que debe el cliente.</p>'
    : pay ? '<p class="muted mv-hint">Si cambiás el monto, también cambia lo que debe el cliente.</p>' : '';
  const { form } = openModal({
    title, submit: 'Guardar cambios',
    html: kindSeg + concept + amount + note + qty + fld('Fecha', `<input id="ed" type="date" max="${today}" value="${day}" required>`, 'ed') + (fiado ? '' : methodSeg()),
    onSubmit: async (f, close) => {
      const v = s => f.querySelector(s), body = { concept: v('#ec').value.trim(), date: v('#ed').value };
      if (!multi) body.amount = Number(v('#ea').value);
      if (hasItem) body.qty = Number(v('#eq').value);
      if (!fiado) body.method = f.querySelector('input[name=sm]:checked').value;
      if (plain) body.kind = f.querySelector('input[name=mk]:checked').value;
      const r = await api(`/sales/${m.id}`, { method: 'PUT', body });
      close(); mvNotice('Cambios guardados' + mvClosedNote(r)); await refresh();
    }
  });
  if (!pay && m.kind !== 'salida') {
    const add = document.createElement('button'); add.type = 'button'; add.className = 'btn btn-block'; add.innerHTML = icon('plus', 16) + 'Agregar productos que faltaron';
    add.onclick = () => { form.querySelector('[data-close]').click(); setTimeout(() => openAddItems(m), 220); };
    form.querySelector('[data-submit]').before(add);
  }
  const rb = form.querySelector(`input[name=sm][value="${m.method}"]`); if (rb) rb.checked = true;      // methodSeg() trae «Efectivo» marcado
  if (hasItem) {                                                                                         // si cambia la cantidad, el monto la acompaña (salvo que lo hayan tocado a mano)
    const ea = form.querySelector('#ea'), eq = form.querySelector('#eq'), unit = m.amount / m.qty; let manual = false;
    ea.addEventListener('input', () => { manual = true; });
    eq.addEventListener('input', () => { const q = Number(eq.value); if (!manual && q >= 1) ea.value = Math.round(unit * q * 100) / 100; });
  }
}

/* ---------- Agregar productos que faltaron ---------- */
async function openAddItems(m) {
  let ps; try { ps = await api('/products'); } catch (e) { return toast(e.message); }
  const list = ps.filter(p => p.active !== false && p.active !== 0).flatMap(p => p.variants && p.variants.length
    ? p.variants.map(v => ({ pid: p.id, vid: v.id, name: `${p.name} · ${v.name}`, price: v.price || p.price, stock: v.stock }))
    : [{ pid: p.id, vid: null, name: p.name, price: p.price, stock: p.stock }]).filter(x => x.stock > 0);
  const { form } = openModal({
    title: 'Agregar productos', submit: 'Agregar',
    html: `<p class="muted mv-hint">${m.kind === 'fiado' ? 'Se suma a la deuda del cliente.' : `Se suma como cobrado con ${esc(m.method)}.`} Queda con la misma fecha.</p>
      <input class="search-in mvadd-q" type="search" placeholder="Buscar producto" aria-label="Buscar producto">
      <div class="mvadd-list">${list.map((x, i) => `<label class="mvadd-row"><span><strong>${esc(x.name)}</strong><small>${ars(x.price)} · quedan ${x.stock}</small></span><input type="number" min="0" max="${x.stock}" step="1" inputmode="numeric" placeholder="0" data-i="${i}" aria-label="Cantidad de ${esc(x.name)}"></label>`).join('') || '<div class="empty">No hay productos con stock.</div>'}</div>
      <p class="mvadd-total">Suma: <strong>${ars(0)}</strong></p>`,
    onSubmit: async (f, close) => {
      const items = [...f.querySelectorAll('[data-i]')].filter(i => Number(i.value) > 0).map(i => ({ product_id: list[i.dataset.i].pid, variant_id: list[i.dataset.i].vid, qty: Number(i.value) }));
      if (!items.length) throw new Error('Poné la cantidad de al menos un producto.');
      const r = await api(`/sales/${m.id}/items`, { method: 'POST', body: { items } });
      close(); mvNotice(`Productos agregados: ${ars(r.added)}` + mvClosedNote(r)); await refresh();
    }
  });
  form.querySelector('.mvadd-list').addEventListener('input', () => {
    form.querySelector('.mvadd-total strong').textContent = ars([...form.querySelectorAll('[data-i]')].reduce((s, i) => s + (Number(i.value) || 0) * list[i.dataset.i].price, 0));
  });
  const q = form.querySelector('.mvadd-q');
  q.onkeydown = e => { if (e.key === 'Enter') e.preventDefault(); };
  q.oninput = () => form.querySelectorAll('.mvadd-row').forEach(r => { r.hidden = !r.textContent.toLowerCase().includes(q.value.trim().toLowerCase()); });
}

/* ---------- Fiados de un cliente, para corregirlos desde el cuaderno ---------- */
async function openClientFiados(cl) {
  let rows; try { rows = (await api(`/clients/${cl.id}/moves`)).filter(x => x.kind === 'fiado' && !x.voided_at); } catch (e) { return toast(e.message); }
  const { form } = openModal({
    title: `Fiados · ${cl.name}`, hideSubmit: true,
    html: rows.map((x, i) => `<div class="mvadd-fiado"><div><strong>${esc(x.items ? x.items.map(t => `${t.qty || 1} × ${t.name}`).join(', ') : x.concept)}</strong><small>${when(x.created_at)}</small></div><b>${ars(x.amount)}</b>
      ${x.locked ? `<small>${esc(mvLockMsg(x))}</small>` : `<button type="button" class="btn btn-sm" data-e="${i}">${icon('edit', 15)}Editar</button><button type="button" class="btn btn-sm" data-p="${i}">${icon('plus', 15)}Productos</button>`}</div>`).join('') || '<div class="empty">Este cliente no tiene fiados para editar.</div>'
  });
  const run = (sel, key, fn) => form.querySelectorAll(sel).forEach(b => { b.onclick = () => { form.querySelector('[data-close]').click(); setTimeout(() => fn(rows[b.dataset[key]]), 220); }; });
  run('[data-e]', 'e', openMoveEdit); run('[data-p]', 'p', openAddItems);
}

/* ---------- Anular ---------- */
function openMoveVoid(m) {
  const sold = !!m.items || (!m.is_payment && m.kind !== 'salida' && !!m.product_id && m.qty > 0);
  const fx = [];
  if (sold) fx.push('El stock vuelve al inventario.');
  if (m.is_payment) fx.push('El cliente vuelve a deber este cobro.');
  else if (m.kind === 'fiado') fx.push('Se descuenta de lo que debe el cliente.');
  fx.push(m.kind === 'salida' ? 'Deja de contar como gasto en caja y reportes.' : 'Deja de sumar en caja, estadísticas y reportes.');
  fx.push('Queda en el historial como «Anulado» y lo podés restaurar.');
  const { form } = openModal({
    title: m.items ? 'Anular venta' : 'Anular movimiento', submit: 'Anular',
    html: `<p class="mv-what"><strong>${esc(m.concept)}</strong><span>${ars(m.amount)} · ${esc(m.method)} · ${when(m.created_at)}</span></p>
      <ul class="mv-fx">${fx.map(t => `<li>${t}</li>`).join('')}</ul>` +
      fld('Motivo (opcional)', `<input id="vr" maxlength="120" list="vrl" autocomplete="off" placeholder="Ej: Cancelaron el pedido"><datalist id="vrl"><option value="Cancelaron el pedido"><option value="Me equivoqué al cargarlo"><option value="Devolución del cliente"><option value="Estaba duplicado"></datalist>`, 'vr'),
    onSubmit: async (f, close) => {
      const r = await api(`/sales/${m.id}/void`, { method: 'POST', body: { reason: f.querySelector('#vr').value.trim() } });
      let msg = 'Movimiento anulado';
      if (r.stock_back) msg += ` · ${r.stock_back} ${r.stock_back === 1 ? 'unidad vuelve' : 'unidades vuelven'} al stock`;
      if (r.stock_lost) msg += ` · ${r.stock_lost} u. no volvieron al stock porque el producto ya no existe`;
      close(); mvNotice(msg + mvClosedNote(r)); await refresh();
    }
  });
  form.querySelector('[data-submit]').classList.add('mv-danger');          // acción destructiva: botón rojo
}

/* ---------- Restaurar ---------- */
async function restoreMove(m) {
  const stock = !!m.items || (!m.is_payment && m.kind !== 'salida' && !!m.product_id && m.qty > 0);
  if (!confirm(`¿Restaurar este movimiento? Vuelve a sumar en caja y reportes${stock ? ' y se descuenta el stock otra vez' : ''}.`)) return;
  try { const r = await api(`/sales/${m.id}/restore`, { method: 'POST', body: {} }); mvNotice('Movimiento restaurado' + mvClosedNote(r)); await refresh(); }
  catch (e) { mvNotice(e.message); }
}
