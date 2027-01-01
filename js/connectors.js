/* Conectores del asistente: datos del negocio y apps de organización. No gastan tokens ni necesitan configuración. */
function assistantConnectors(box, say) {
  const q = encodeURIComponent;
  const link = (url, label) => `<a class="btn btn-sm" target="_blank" rel="noopener" href="${esc(url)}">${label}</a>`;
  const gmail = (to, su, body) => `https://mail.google.com/mail/?view=cm&fs=1&to=${q(to)}&su=${q(su)}&body=${q(body)}`;
  const whats = (phone, text) => `https://wa.me/${phone.replace(/\D/g, '')}?text=${q(text)}`;
  const calendar = (title, when, details) => {
    const f = d => d.toISOString().replace(/[-:]|\.\d{3}Z/g, '');          // UTC
    const a = new Date(when), b = new Date(+a + 36e5);
    return `https://calendar.google.com/calendar/render?action=TEMPLATE&text=${q(title)}&dates=${f(a)}/${f(b)}&details=${q(details)}`;
  };
  const report = (title, lines) => {
    const text = `${title}\n${lines.join('\n') || 'Nada para mostrar.'}`, short = text.slice(0, 1500);
    say('cb-bot', `<p>${esc(text).replace(/\n/g, '<br>')}</p><div class="cb-row">${link(whats('', short), 'WhatsApp')}${link(gmail('', title, short), 'Gmail')}</div>`);
  };
  const form = (title, fields, build) => openModal({
    title,
    html: fields.map(([id, label, type]) => fld(label, type === 'area' ? `<textarea id="${id}" rows="3" maxlength="1000"></textarea>` : `<input id="${id}" type="${type || 'text'}" ${type === 'datetime-local' || id === 'c1' ? 'required' : ''}>`, id)).join(''),
    onSubmit: async (f, close) => {
      const [url, label] = build(id => f.querySelector('#' + id).value.trim());
      close(); say('cb-bot', `<p>Listo, revisalo y confirmá:</p>${link(url, label)}`);
    }
  });
  const csv = async () => {
    const cell = v => `"${String(v ?? '').replace(/^[=+\-@]/, "'$&").replace(/"/g, '""')}"`;
    const rows = [['Producto', 'Categoría', 'Precio', 'Costo', 'Stock'], ...(await api('/products')).map(p => [p.name, p.category, p.price, p.cost, p.stock])];
    const url = URL.createObjectURL(new Blob(['\ufeff' + rows.map(r => r.map(cell).join(';')).join('\n')], { type: 'text/csv' }));
    say('cb-bot', `<p>Inventario listo. Descargalo y subilo a Drive para abrirlo con Sheets.</p><div class="cb-row"><a class="btn btn-sm" download="inventario.csv" href="${url}">Descargar</a>${link('https://drive.google.com/drive/my-drive', 'Abrir Drive')}</div>`);
  };
  const canva = async () => {
    const items = (await api('/products')).filter(p => p.images && p.images.length);
    const open = link('https://www.canva.com/', 'Abrir Canva');
    if (!items.length) return say('cb-bot', `<p>Todavía no tenés productos con foto. Podés crear tu diseño desde cero.</p>${open}`);
    openModal({
      title: 'Diseñar en Canva', submit: 'Preparar foto',
      html: fld('Producto', `<select id="c1">${items.map((p, i) => `<option value="${i}">${esc(p.name)}</option>`).join('')}</select>`, 'c1'),
      onSubmit: async (f, close) => {
        const p = items[f.querySelector('#c1').value];
        close();
        say('cb-bot', `<p>Descargá la foto de ${esc(p.name)} y subila en Canva, en «Subidos».</p><div class="cb-row"><a class="btn btn-sm" download="producto.jpg" href="${esc(p.images[0])}">Descargar foto</a>${open}</div>`);
      }
    });
  };
  const list = {
    '🎨 Canva': canva,
    '📊 Hoy': async () => { const k = (await api('/dashboard')).kpis; report('Resumen de hoy', [`Ventas: ${ars(k.sales_today)} (${k.sales_count})`, `Efectivo: ${ars(k.cash)}`, `Transferencia: ${ars(k.transfer)}`, `Tarjeta: ${ars(k.card)}`]); },
    '📦 Stock bajo': async () => report('Stock bajo', (await api('/products')).filter(p => p.active && p.stock <= p.min_stock).map(p => `• ${p.name}: ${p.stock}`)),
    '💰 Me deben': async () => report('Clientes que deben', (await api('/clients')).filter(c => c.balance > 0).map(c => `• ${c.name}: ${ars(c.balance)}`)),
    '🚚 A pagar': async () => report('Proveedores a pagar', (await api('/debts')).payable.items.filter(s => s.balance > 0).map(s => `• ${s.name}: ${ars(s.balance)}`)),
    '📅 Calendar': () => form('Agendar en Google Calendar', [['c1', 'Qué'], ['c2', 'Cuándo', 'datetime-local'], ['c3', 'Detalle', 'area']], v => [calendar(v('c1'), v('c2'), v('c3')), 'Abrir Calendar']),
    '✉️ Gmail': () => form('Escribir un correo', [['c1', 'Para', 'email'], ['c2', 'Asunto'], ['c3', 'Mensaje', 'area']], v => [gmail(v('c1'), v('c2'), v('c3')), 'Abrir Gmail']),
    '💬 WhatsApp': () => form('Enviar un WhatsApp', [['c1', 'Teléfono con código de país', 'tel'], ['c3', 'Mensaje', 'area']], v => [whats(v('c1'), v('c3')), 'Abrir WhatsApp']),
    '📍 Maps': () => form('Buscar en Google Maps', [['c1', 'Dirección o lugar']], v => [`https://www.google.com/maps/search/?api=1&query=${q(v('c1'))}`, 'Abrir Maps']),
    '📁 Drive / Sheets': csv
  };
  box.innerHTML = Object.keys(list).map(name => `<button type="button" class="btn btn-sm" data-c="${name}">${name}</button>`).join('');
  box.onclick = async e => {
    const b = e.target.closest('[data-c]'); if (!b) return;
    try { await list[b.dataset.c](); } catch (err) { toast(err.message); }
  };
}
