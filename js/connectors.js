const CB_ICONS = {
  receipt: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6"/>',
  trophy: '<path d="M8 4h8v5a4 4 0 0 1-8 0zM8 6H5c0 3 1.5 4 3 4M16 6h3c0 3-1.5 4-3 4M12 13v4M8 20h8"/>',
  vault: '<rect x="3" y="4" width="18" height="15" rx="3"/><circle cx="12" cy="11.5" r="3.5"/><path d="M12 8v2M6 19v2M18 19v2"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M3 20c0-4 3-6 6-6s6 2 6 6M16 5a3.5 3.5 0 0 1 0 6.500M18 14c2 1 3 3 3 6"/>',
  tag: '<path d="M4 4h8l8 8-8 8-8-8z"/><circle cx="8.500" cy="8.500" r="1.500"/>',
  star: '<path d="M12 3.500l2.500 5.300 5.800.7-4.300 4 1.100 5.800-5.100-2.900-5.100 2.900 1.100-5.800-4.300-4 5.800-.7z"/>',
  search: '<circle cx="11" cy="11" r="6.500"/><path d="M16 16l5 5"/>',
  calc: '<rect x="5" y="3" width="14" height="18" rx="3"/><path d="M8 7h8M8 12h1M12 12h1M16 12h0M8 16h1M12 16h1M16 16h0"/>',
  note: '<path d="M5 4h14v11l-5 5H5zM14 20v-5h5M8 9h8M8 12h5"/>',
  download: '<path d="M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 20h14"/>',
  spark: '<path d="M12 3c1 5 4 8 9 9-5 1-8 4-9 9-1-5-4-8-9-9 5-1 8-4 9-9z"/>',
  chart: '<path d="M4 20h16M7 16v-5M12 16V5M17 16v-8"/>',
  box: '<path d="M4 8l8-4 8 4v8l-8 4-8-4zM4 8l8 4 8-4M12 12v8"/>',
  coins: '<ellipse cx="9" cy="7" rx="5" ry="3"/><path d="M4 7v5c0 1.7 2.2 3 5 3M14 7v3"/><ellipse cx="15" cy="14" rx="5" ry="3"/><path d="M10 14v3c0 1.7 2.2 3 5 3s5-1.3 5-3v-3"/>',
  truck: '<path d="M3 6h11v10H3zM14 10h4l3 3v3h-7"/><circle cx="7" cy="17" r="2"/><circle cx="17" cy="17" r="2"/>',
  calendar: '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M8 3v4M16 3v4M8 14h3"/>',
  mail: '<rect x="3" y="6" width="18" height="13" rx="3"/><path d="M5 9l7 5 7-5"/>',
  chat: '<path d="M4 5h16v11H10l-5 4v-4H4zM8 9h8M8 12h5"/>',
  pin: '<path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
  folder: '<path d="M3 7h6l2 2h10v10H3zM12 12v5M9.5 14.5L12 17l2.5-2.5"/>',
  image: '<rect x="3" y="4" width="18" height="16" rx="4"/><circle cx="9" cy="10" r="2"/><path d="M4 18l6-5 4 3 3-2 4 3"/>',
  camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
  send: '<path d="M4 12l16-8-5 16-3-6zM12 14l8-10"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
};
const cbIcon = n => `<svg class="cb-ic" viewBox="0 0 24 24" aria-hidden="true">${CB_ICONS[n]}</svg>`;

/* Conectores propios del asistente: todo pasa dentro de Affari, sin gastar tokens */
function assistantConnectors(box, say) {
  const post = (url, body) => api(url, { method: 'POST', body: body || {} });
  const bubble = html => say('cb-bot', html);
  const show = el => { box.closest('details').open = false; setTimeout(() => el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }), 60); return el; };
  /* Resultado: título, cifra principal y filas {name, value, sub, bar, wa} */
  const report = (title, rows, { total, note, empty = 'Nada para mostrar.' } = {}) => {
    const text = [title, total, note, ...rows.map(r => `• ${r.name}: ${r.value}`)].filter(Boolean).join('\n') + (rows.length || total ? '' : '\n' + empty);
    const d = bubble(`<div class="cb-res"><h3>${esc(title)}</h3>${total ? `<strong class="cb-total">${esc(total)}</strong>` : ''}${note ? `<small>${esc(note)}</small>` : ''}
      ${rows.length ? `<ul>${rows.map(r => `<li><span>${esc(r.name)}${r.sub ? `<small>${esc(r.sub)}</small>` : ''}</span><b>${esc(r.value)}</b>${r.wa ? `<a href="${esc(r.wa)}" target="_blank" rel="noopener">Recordar</a>` : ''}${r.bar ? `<i style="width:${r.bar}%"></i>` : ''}</li>`).join('')}</ul>` : total ? '' : `<p>${esc(empty)}</p>`}
      <div class="cb-acts"><button type="button" data-a="copy">Copiar</button><button type="button" data-a="save">Guardar en notas</button></div></div>`);
    d.onclick = async e => {
      const b = e.target.closest('[data-a]'); if (!b) return;
      try {
        if (b.dataset.a === 'copy') { await navigator.clipboard.writeText(text); toast('Copiado'); }
        else { await post('/chat/items', { kind: 'nota', text: text.slice(0, 1000) }); b.disabled = true; toast('Guardado en notas'); }
      } catch (err) { toast(err.message); }
    };
    show(d);
  };
  const form = (title, html, onSubmit) => openModal({ title, html, onSubmit: async (f, close) => { await onSubmit(id => f.querySelector('#' + id).value.trim()); close(); } });
  const input = (id, label, type = 'text', extra = '') => fld(label, `<input id="${id}" type="${type}" ${extra}>`, id);
  const products = () => api('/products');
  const month = () => api('/reports');

  /* Agenda y notas propias */
  const items = async kind => {
    const name = kind === 'agenda' ? 'Agenda' : 'Notas';
    const list = await post('/chat/items/list', { kind });
    const d = bubble(`<p><strong>${name}</strong></p>` + (list.map(i => `<div class="cb-item ${i.done ? 'done' : ''}"><span>${esc(i.text)}${i.due ? `<small>${sfWhen(i.due)}</small>` : ''}</span>
      <button type="button" data-done="${i.id}" aria-label="Marcar como hecho">✓</button><button type="button" data-del="${i.id}" aria-label="Borrar">×</button></div>`).join('') || '<p>Todavía no hay nada.</p>') + '<button type="button" class="btn btn-sm btn-primary" data-new>Agregar</button>');
    show(d);
    d.onclick = async e => {
      const b = e.target.closest('button'); if (!b) return;
      try {
        if (b.dataset.done) { await post(`/chat/items/${b.dataset.done}/done`); b.parentElement.classList.toggle('done'); }
        else if (b.dataset.del) { await api(`/chat/items/${b.dataset.del}`, { method: 'DELETE' }); b.parentElement.remove(); }
        else form(kind === 'agenda' ? 'Nuevo recordatorio' : 'Nueva nota',
          fld('Texto', '<textarea id="c1" rows="3" maxlength="1000" required></textarea>', 'c1') + (kind === 'agenda' ? input('c2', 'Cuándo avisarte', 'datetime-local', 'required') : ''),
          async v => { await post('/chat/items', { kind, text: v('c1'), due: kind === 'agenda' ? v('c2') : '' }); d.remove(); await items(kind); });
      } catch (err) { toast(err.message); }
    };
  };

  /* Imagen para promocionar, dibujada en la app */
  const draw = async p => {
    const cv = document.createElement('canvas'); cv.width = cv.height = 1080;
    const g = cv.getContext('2d'), center = (t, y, size, color) => { g.font = `700 ${size}px Poppins, sans-serif`; g.fillStyle = color; g.textAlign = 'center'; g.fillText(t, 540, y, 980); };
    g.fillStyle = '#0b2a21'; g.fillRect(0, 0, 1080, 1080);
    if (p.images && p.images[0]) try {
      const img = new Image(); img.crossOrigin = 'anonymous'; img.src = p.images[0]; await img.decode();
      const k = Math.min(900 / img.width, 680 / img.height);
      g.drawImage(img, 540 - img.width * k / 2, 380 - img.height * k / 2, img.width * k, img.height * k);
    } catch {}
    center(p.name, 820, 64, '#fff');
    if (p.promo_on) center(`Antes ${ars(p.price)}`, 900, 44, '#9fbfb2');
    center(ars(p.promo_on ? p.promo_price : p.price), 1020, 110, '#8af0c0');
    const url = cv.toDataURL('image/png');
    const d = bubble(`<img class="cb-promo" src="${url}" alt="Imagen de ${esc(p.name)}"><a class="btn btn-sm" download="promo.png" href="${url}">Guardar imagen</a>`);
    show(d);
  };
  const pick = async (title, run) => {
    const ps = await products();
    if (!ps.length) return toast('Primero creá un producto');
    form(title, fld('Producto', `<select id="c1">${ps.map((p, i) => `<option value="${i}">${esc(p.name)}</option>`).join('')}</select>`, 'c1'), v => run(ps[v('c1')]));
  };
  const csv = async () => {
    const cell = v => `"${String(v ?? '').replace(/^[=+\-@]/, "'$&").replace(/"/g, '""')}"`;
    const rows = [['Producto', 'Categoría', 'Precio', 'Costo', 'Stock'], ...(await products()).map(p => [p.name, p.category, p.price, p.cost, p.stock])];
    const url = URL.createObjectURL(new Blob(['\ufeff' + rows.map(r => r.map(cell).join(';')).join('\n')], { type: 'text/csv' }));
    show(bubble(`<p>Inventario listo.</p><a class="btn btn-sm" download="inventario.csv" href="${url}">Guardar archivo</a>`));
  };

  const low = async () => (await products()).filter(p => p.active && p.stock <= p.min_stock);
  const owed = async () => (await api('/clients')).filter(c => c.balance > 0);
  const toPay = async () => (await api('/debts')).payable.items.filter(x => x.balance > 0);
  const sum = (l, f) => l.reduce((t, x) => t + f(x), 0);
  const money = (l, extra = () => ({})) => l.map(x => ({ name: x.name, value: ars(x.balance), ...extra(x) }));

  /* [grupo, [nombre, ícono, qué hace, acción]] */
  const groups = [
    ['Números', [
      ['Hoy', 'chart', 'Ventas y cobros', async () => { const k = (await api('/dashboard')).kpis; report('Ventas de hoy', [['Efectivo', k.cash], ['Transferencia', k.transfer], ['Tarjeta', k.card]].map(([name, v]) => ({ name, value: ars(v) })), { total: ars(k.sales_today), note: `${k.sales_count} ventas` }); }],
      ['Balance', 'coins', 'Ganancia del período', async () => { const t = (await month()).totals; report('Balance del período', [{ name: 'Ventas', value: ars(t.sales) }, { name: 'Margen', value: `${t.margin}%` }, { name: 'Ticket promedio', value: ars(t.avg_ticket) }], { total: ars(t.net), note: 'Ganancia neta' }); }],
      ['Más vendidos', 'trophy', 'Tus 5 mejores', async () => { const top = [...(await month()).products].sort((a, b) => b.units - a.units).slice(0, 5); report('Más vendidos', top.map(p => ({ name: p.name, value: `${p.units} u.`, bar: Math.round(p.units / (top[0].units || 1) * 100) })), { empty: 'Todavía no hay ventas en el período.' }); }],
      ['Gastos', 'receipt', 'En qué se fue', async () => { const x = (await month()).expenses; report('Gastos del período', x.map(g => ({ name: g.concept, value: ars(g.total) })), { total: ars(sum(x, g => +g.total)), empty: 'No hay gastos cargados.' }); }]
    ]],
    ['Stock', [
      ['Stock bajo', 'box', 'Qué reponer', async () => report('Stock bajo', (await low()).map(p => ({ name: p.name, value: `${p.stock} u.`, sub: `Mínimo: ${p.min_stock}` })), { empty: 'Todo el stock está en orden.' })],
      ['Reponer', 'plus', 'Sumar unidades', () => openStockModal()],
      ['Buscar', 'search', 'Precio y stock', () => form('Buscar producto', input('c1', 'Nombre', 'text', 'required'), async v => report(`Resultados de «${v('c1')}»`, (await products()).filter(p => p.name.toLowerCase().includes(v('c1').toLowerCase())).slice(0, 10).map(p => ({ name: p.name, value: ars(p.price), sub: `Stock: ${p.stock}` })), { empty: 'No encontré ese producto.' }))],
      ['Valor stock', 'vault', 'Cuánto tenés', async () => { const ps = (await products()).filter(p => !p.combo), val = k => sum(ps, p => p[k] * Math.max(0, p.stock)); report('Valor del inventario', [{ name: 'A precio de venta', value: ars(val('price')) }], { total: ars(val('cost')), note: 'Al costo' }); }]
    ]],
    ['Cuentas', [
      ['Me deben', 'users', 'Cobrar fiados', async () => { const l = await owed(); report('Te deben', money(l, c => ({ wa: c.phone && typeof waLink === 'function' ? waLink(c) : '' })), { total: ars(sum(l, c => +c.balance)), empty: 'Nadie te debe.' }); }],
      ['A pagar', 'truck', 'Proveedores', async () => { const l = await toPay(); report('Proveedores a pagar', money(l), { total: ars(sum(l, c => +c.balance)), empty: 'No debés nada.' }); }]
    ]],
    ['Vender', [
      ['Precio', 'calc', 'Calcular venta', () => form('Calcular precio de venta', input('c1', 'Costo', 'number', 'min="0" step="any" required') + input('c2', 'Ganancia sobre el costo (%)', 'number', 'min="0" step="any" required'),
        async v => report('Precio sugerido', [{ name: 'Ganancia por unidad', value: ars(Math.round(v('c1') * v('c2') / 100)) }], { total: ars(Math.round(v('c1') * (1 + v('c2') / 100))) }))],
      ['Promos', 'tag', 'Las activas', async () => report('Promos activas', (await products()).filter(p => p.promo_on).map(p => ({ name: p.name, value: ars(p.promo_price), sub: `Hasta ${sfWhen(p.promo_end)}` })), { empty: 'No hay promos activas.' })],
      ['Imagen promo', 'image', 'Para compartir', () => pick('Crear imagen de promo', draw)],
      ['Opiniones', 'star', 'De tus clientes', async () => report('Últimas opiniones', (await api('/notifications')).filter(n => n.title.includes(' valoró ')).slice(0, 5).map(n => ({ name: n.title, value: '', sub: n.text })), { empty: 'Todavía no hay opiniones.' })]
    ]],
    ['Organizar', [
      ['Agenda', 'calendar', 'Recordatorios', () => items('agenda')],
      ['Notas', 'note', 'Tus apuntes', () => items('nota')],
      ['Exportar', 'download', 'Inventario en CSV', csv]
    ]]
  ];
  const list = groups.flatMap(g => g[1]);
  let i = 0;
  box.innerHTML = groups.map(([g, l]) => `<h4>${g}</h4>` + l.map(([name, icon, hint]) => `<button type="button" class="cb-tile" data-c="${name}" data-i="${i++}">${cbIcon(icon)}<span><b>${name}</b><small>${hint}</small></span></button>`).join('')).join('');
  box.onclick = async e => {
    const b = e.target.closest('[data-c]'); if (!b || b.disabled) return;
    b.disabled = true;
    try { await list[b.dataset.i][3](); } catch (err) { toast(err.message); }
    b.disabled = false;
  };
  /* Datos en vivo sobre los botones que piden atención; si uno falla queda la descripción */
  const live = (name, text, alert) => { const b = box.querySelector(`[data-c="${name}"]`); b.querySelector('small').textContent = text; b.classList.toggle('cb-alert', !!alert); };
  const refresh = () => Promise.allSettled([
    api('/dashboard').then(d => live('Hoy', ars(d.kpis.sales_today))),
    low().then(l => l.length && live('Stock bajo', `${l.length} por reponer`, true)),
    owed().then(l => l.length && live('Me deben', ars(sum(l, c => +c.balance)), true)),
    toPay().then(l => l.length && live('A pagar', ars(sum(l, c => +c.balance)), true))
  ]);
  refresh();
  box.closest('details').addEventListener('toggle', e => e.target.open && refresh());
}
