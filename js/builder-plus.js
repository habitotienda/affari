/* Mejoras del editor del catálogo: estilos completos, deshacer/rehacer, color desde el logo y contraste. */
const BDX = (() => {
  /* nombre, fondo, acento, texto, fuente, bordes, tarjeta, logo, alineación, efecto */
  const STYLES = [
    ['Minimal', '#ffffff', '#111827', '#111827', 'modern', 'sharp', 'outline', 'square', 'left', 'none'],
    ['Boutique', '#faf7f2', '#9d5c63', '#2d2424', 'classic', 'round', 'soft', 'circle', 'center', 'grain'],
    ['Gastronómico', '#fff7ed', '#c2410c', '#431407', 'classic', 'round', 'solid', 'circle', 'center', 'dots'],
    ['Tecno', '#0b1220', '#38bdf8', '#f8fafc', 'tech', 'industrial', 'glass', 'rounded', 'left', 'grid'],
    ['Fresco', '#ecfdf5', '#059669', '#064e3b', 'modern', 'round', 'solid', 'rounded', 'left', 'bubbles'],
    ['Fiesta', '#fdf2f8', '#db2777', '#500724', 'modern', 'round', 'glass', 'circle', 'center', 'sparkles'],
  ];
  const KEYS = ['bg', 'accent', 'text', 'font', 'radius', 'cardStyle', 'logoShape', 'heroAlign', 'pattern'];
  const snap = t => ({ ...t, promos: [...(t.promos || [])] });
  const S = v => v && typeof v === 'object' ? JSON.stringify(v) : String(v), same = (a, b) => Object.keys(a).every(k => S(a[k]) === S(b[k]));
  let timer, buttons = () => {};

  function record(dr) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      const now = snap(dr.theme);
      if (same(now, dr.last)) return;
      dr.undo.push(dr.last); if (dr.undo.length > 40) dr.undo.shift();
      dr.last = now; dr.redo = []; buttons();
    }, 350);
  }

  /* Color más presente y vivo del logo */
  const logoColor = src => new Promise((ok, fail) => {
    const img = new Image();
    img.onload = () => {
      const c = document.createElement('canvas'); c.width = c.height = 48;
      const x = c.getContext('2d'); x.drawImage(img, 0, 0, 48, 48);
      const d = x.getImageData(0, 0, 48, 48).data, box = {};
      for (let i = 0; i < d.length; i += 4) {
        const [r, g, b, a] = d.slice(i, i + 4), max = Math.max(r, g, b), min = Math.min(r, g, b);
        if (a < 200 || max - min < 40) continue; // transparente o gris
        const s = box[`${r >> 5},${g >> 5},${b >> 5}`] ||= [0, 0, 0, 0];
        s[0]++; s[1] += r; s[2] += g; s[3] += b;
      }
      const top = Object.values(box).sort((a, b) => b[0] - a[0])[0];
      top ? ok('#' + top.slice(1).map(v => Math.round(v / top[0]).toString(16).padStart(2, '0')).join('')) : fail();
    };
    img.onerror = fail; img.src = src;
  });

  const OPTS = [['btnShape', 'Botón', 'auto:Normal pill:Píldora square:Recto'], ['cardAlign', 'Texto de la tarjeta', 'left:Izquierda center:Centrado'], ['priceStyle', 'Precio', 'plain:Simple tag:Etiqueta']];
  const EXTRA = [['modern', 'square', 'plain'], ['elegant', 'pill', 'plain'], ['elegant', 'auto', 'tag'], ['tech', 'square', 'plain'], ['friendly', 'pill', 'plain'], ['friendly', 'pill', 'tag']];

  function products(form, t) {
    const c = document.createElement('div'); c.className = 'card';
    c.innerHTML = `<div class="section-title">Botones y precios</div><div class="cfg-body">${OPTS.map(([n, label, list]) => `<div class="field"><label>${label}</label><div class="seg">${list.split(' ').map(o => { const [v, l] = o.split(':'); return `<label><input type="radio" name="${n}" value="${v}" ${(t[n] || list.split(':')[0]) === v ? 'checked' : ''}><span>${l}</span></label>`; }).join('')}</div></div>`).join('')}</div>`;
    form.querySelector('[data-sec=estilo]').prepend(c);
  }

  function mount(form, dr, sync, refresh, toast, shop) {
    const open = document.createElement('button'); open.type = 'button'; open.className = 'btn btn-primary'; open.textContent = '✨ Personalizar tocando la tienda';
    open.style.cssText = 'width:100%;justify-content:center;min-height:52px;margin-bottom:12px';
    open.onclick = () => sfStudio({ dr, ...shop, done: refresh, save: () => form.querySelector('[data-save]').click() });
    form.prepend(open);
    products(form, dr.theme);
    dr.undo ||= []; dr.redo ||= []; dr.last ||= snap(dr.theme);
    const box = document.createElement('div'); box.className = 'card';
    box.innerHTML = `<div class="section-title">Estilos completos</div><div class="cfg-body">
      <p class="hint">Cambian colores, letra, tarjetas, logo y fondo con un toque. No tocan tus textos ni imágenes.</p>
      <div class="presets">${STYLES.map((s, i) => `<button type="button" class="preset" data-style="${i}"><i style="background:linear-gradient(135deg,${s[1]} 50%,${s[2]} 50%)"></i>${s[0]}</button>`).join('')}</div>
      <div style="display:flex;flex-wrap:wrap;gap:8px;margin-top:12px">
        ${[['undo', '↶ Deshacer'], ['redo', '↷ Rehacer'], ['logo', 'Usar color del logo'], ['fix', 'Corregir contraste']].map(([k, l]) => `<button type="button" class="btn btn-sm" data-x="${k}">${l}</button>`).join('')}
      </div></div>`;
    form.querySelector('[data-sec=plantillas]').append(box);
    buttons = () => ['undo', 'redo'].forEach(k => { box.querySelector(`[data-x=${k}]`).disabled = !dr[k].length; });
    buttons();
    const put = (name, v) => {
      const els = form.querySelectorAll(`[name=${name}]`);
      if (els[0]?.type === 'radio') els.forEach(e => { e.checked = e.value === v; });
      else if (els[0]) els[0].value = v;
    };
    box.onclick = async e => {
      const b = e.target.closest('button'); if (!b) return;
      if (b.dataset.style) {
        const s = STYLES[b.dataset.style];
        KEYS.forEach((k, i) => put(k, s[i + 1]));
        ['font', 'btnShape', 'priceStyle'].forEach((k, i) => put(k, EXTRA[b.dataset.style][i]));
        form.querySelectorAll('[data-opt]').forEach(f => { delete f.dataset.set; });
        form.querySelectorAll('[data-auto]').forEach(f => { f.hidden = true; });
        return sync();
      }
      const x = b.dataset.x;
      if (x === 'undo' || x === 'redo') {
        clearTimeout(timer);
        const from = dr[x], to = dr[x === 'undo' ? 'redo' : 'undo'];
        if (!from.length) return;
        to.push(dr.last); dr.last = from.pop(); Object.assign(dr.theme, snap(dr.last)); dr.dirty = true;
        return refresh();
      }
      if (x === 'logo') {
        try { put('accent', await logoColor(dr.logo)); sync(); }
        catch { toast('Subí un logo a color para usar esta opción.'); }
      } else {
        const bg = dr.theme.bg;
        put('text', sfContrast('#0f172a', bg) > sfContrast('#f8fafc', bg) ? '#0f172a' : '#f8fafc');
        form.querySelector('[data-auto=headColor]').hidden = true; delete form.querySelector('[name=headColor]').dataset.set; sync();
      }
    };
  }
  return { mount, record };
})();
