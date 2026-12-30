/* Personalización libre: cada parte de la tienda se toca y se ajusta. Solo se guardan valores; el CSS sale de estas tablas. */
/* zona: [nombre, selector, propiedades]. El orden importa: lo más específico primero. */
const TX = {
  logo: ['Logo', '.sf-logo', 'box round border line tilt shadow hide motion'], title: ['Nombre', '.sf-id h1', 'fg size font space caps tilt'],
  name: ['Producto', '.sf-info h3', 'fg size font caps'], price: ['Precio', '.sf-price', 'fg bg size font round motion'],
  buy: ['Botón', '.sf-add', 'bg fg high round size border line shadow caps motion'], photo: ['Fotos', '.sf-gal', 'round border line motion'],
  card: ['Tarjeta', '.sf-card', 'bg round border line shadow tilt motion'], banner: ['Aviso', '.sf-banner', 'bg fg size round tilt hide motion'],
  tools: ['Buscador', '.sf-tools', 'bg hide'], foot: ['Pie', '.sf-foot', 'bg fg size font'], head: ['Cabecera', '.sf-hero', 'bg pad round hide'],
  page: ['Fondo', '', 'bg'],
};
const list = o => ({ list: o });
/* propiedad: [nombre, propiedad CSS, tipo, mínimo, máximo] */
const TP = {
  bg: ['Color de fondo', 'background', 'color'], fg: ['Color del texto', 'color', 'color'], line: ['Color del borde', 'border-color', 'color'],
  size: ['Tamaño de letra', 'font-size', 10, 56], round: ['Redondeo', 'border-radius', 0, 60], pad: ['Aire', 'padding-block', 0, 90],
  box: ['Tamaño', 'width height', 32, 160], high: ['Alto', 'height', 28, 68], border: ['Borde', 'border-width', 0, 8],
  space: ['Separación de letras', 'letter-spacing', -2, 8], tilt: ['Inclinación', 'rotate', -10, 10],
  font: ['Letra', 'font-family', list({ modern: 'Moderna', classic: 'Clásica', tech: 'Técnica', elegant: 'Elegante', friendly: 'Amigable', bold: 'Impacto' })],
  caps: ['Mayúsculas', 'text-transform', list({ none: 'Normal', uppercase: 'MAYÚSCULAS' })],
  shadow: ['Sombra', 'box-shadow', list({ none: 'Sin sombra', soft: 'Suave', hard: 'Sólida', glow: 'Brillo' })],
  hide: ['Visibilidad', 'display', list({ show: 'Visible', none: 'Oculto' })],
};
TP.motion = ['Movimiento', 'animation', list({ still: 'Quieto', float: 'Flota', pulse: 'Late', swing: 'Se balancea' })];
const TMOTION = { still: 'none', float: 'tfloat 3s ease-in-out infinite', pulse: 'tpulse 1.6s ease-in-out infinite', swing: 'tswing 2.5s ease-in-out infinite' };
const TSEC = { h: ['Cabecera', '.sf-hero'], b: ['Aviso', '.sf-banner'], p: ['Banners', '.sf-promos'], t: ['Buscador', '.sf-tools'], g: ['Productos', '.sf-grid'] };
const torder = c => { const o = String(c?.['page.order'] || ''); return o.length === 5 && [...'hbptg'].every(k => o.includes(k)) ? o : 'hbptg'; };
const TCAM = { bg: 'backgroundColor', fg: 'color', line: 'borderTopColor', size: 'fontSize', round: 'borderTopLeftRadius', pad: 'paddingTop', box: 'width', high: 'height', border: 'borderTopWidth', space: 'letterSpacing' };
Object.assign(TP, { tl: ['↖', 'border-top-left-radius', 0, 60], tr: ['↗', 'border-top-right-radius', 0, 60], bl: ['↙', 'border-bottom-left-radius', 0, 60], br: ['↘', 'border-bottom-right-radius', 0, 60] });
Object.assign(TCAM, { tl: 'borderTopLeftRadius', tr: 'borderTopRightRadius', bl: 'borderBottomLeftRadius', br: 'borderBottomRightRadius' });
const TCARD = ['card', 'photo', 'name', 'price', 'buy'];
const TG = { Color: 'bg fg line', Forma: 'round box high pad border tilt', Texto: 'size font space caps', Efectos: 'shadow motion hide' };
const tsel = (z, pid) => pid ? `.sf-card[data-id="${+pid}"]${z === 'card' ? '' : ' ' + TX[z][1]}` : TX[z][1];
const TSHADOW = { none: 'none', soft: '0 10px 26px #0003', hard: '5px 5px 0 var(--tx)', glow: '0 0 20px var(--ac)' };

function sfCustom(root, custom) {
  const id = root.dataset.cu ||= Math.random().toString(36).slice(2, 8);
  const st = root.querySelector(':scope>style') || root.appendChild(document.createElement('style'));
  st.textContent = Object.entries(custom || {}).map(([key, v]) => {
    const [zz, p] = key.split('.'), [z, n] = zz.split('-'), Z = TX[z], P = TP[p]; if (!Z || !P) return '';
    let val;
    if (P[2] === 'color') val = /^#[0-9a-f]{6}$/i.test(v) && v;
    else if (P[2].list) val = Object.hasOwn(P[2].list, v) && v !== 'show' && (p === 'font' ? SF_FONTS[v] : p === 'shadow' ? TSHADOW[v] : p === 'motion' ? TMOTION[v] : v);
    else if (Number.isFinite(+v)) val = Math.min(P[3], Math.max(P[2], +v)) + (p === 'tilt' ? 'deg' : 'px');
    if (!val) return '';
    const css = P[1].split(' ').map(n => `${n}:${val}!important`).join(';') + (p === 'border' ? ';border-style:solid!important' : '');
    const rule = `[data-cu="${id}"] ${tsel(z, n)}{${css}}`;
    return p === 'motion' ? `@media(prefers-reduced-motion:no-preference){${rule}}` : rule;
  }).join('\n') + '\n@keyframes tfloat{50%{translate:0 -7px}}@keyframes tpulse{50%{scale:1.05}}@keyframes tswing{25%{translate:-5px}75%{translate:5px}}';
  if (custom?.['page.order']) st.textContent += `[data-cu="${id}"] [data-hero]{display:contents}[data-cu="${id}"] :is(.sf-foot,.sf-bar){order:9}`
    + [...torder(custom)].map((k, i) => `[data-cu="${id}"] ${TSEC[k][1]}{order:${i + 1}}`).join('');
}

/* Estudio a pantalla completa: tocás la tienda y ajustás lo que tocaste, en todos los productos o en uno solo */
function sfStudio({ dr, preview, products, done, save }) {
  const t = dr.theme, o = document.createElement('div'), hist = [];
  let z = 'card', pid = null, only = false, tab = '', linked = true, last = '';
  const scope = () => only && pid && TCARD.includes(z) ? pid : null;
  const id = () => scope() ? `${z}-${pid}` : z;
  o.className = 'tx';
  o.innerHTML = `<style>.tx{position:fixed;inset:0;z-index:200;display:flex;flex-direction:column;background:#0b1020;color:#e2e8f0;font-size:14px}.tx-bar{display:flex;gap:8px;align-items:center;justify-content:space-between;padding:calc(8px + env(safe-area-inset-top)) 10px 8px}.tx-bar button,.tx-sheet button{border:0;border-radius:999px;background:#1e293b;color:#e2e8f0;padding:9px 14px;font-weight:700;white-space:nowrap}.tx .tx-bar .on,.tx .tx-sheet .on{background:#10b981;color:#04130d}.tx-view{position:relative;flex:1;min-height:0;margin:0 8px;border-radius:18px;overflow:hidden;background:#fff;color:#0f172a}.tx-sheet{max-height:44vh;overflow:auto;padding:4px 12px calc(12px + env(safe-area-inset-bottom))}.tx-row{display:flex;gap:6px;overflow-x:auto;padding:4px 0;flex:none}.tx-ctl{display:grid;grid-template-columns:minmax(0,1fr);gap:12px;padding:8px 0}.tx-ctl label,.tx-ctl .ln{display:flex;align-items:center;justify-content:space-between;gap:10px}.tx-ctl input[type=range]{flex:1;min-width:0;accent-color:#10b981}.tx-ctl output{width:28px;text-align:right}.tx-ctl select{padding:8px;border-radius:10px;background:#1e293b;color:#e2e8f0}.tx-cn{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;border:2px solid #334155;border-radius:18px;padding:12px}.tx .tx-sheet .sw{width:32px;height:32px;padding:0;flex:none;border:2px solid #64748b}.tx.min .tx-body,.tx.min .tx-chips{display:none}</style>
    <div class="tx-bar"><button data-a="done">← Volver</button><button data-a="undo" aria-label="Deshacer">↶</button><button data-a="dice">🎲 Único</button><button class="on" data-a="save">Guardar</button></div>
    <div class="tx-view"><div class="vp"></div></div><div class="tx-sheet"><div style="text-align:center"><button data-a="min" aria-label="Mostrar u ocultar controles" style="padding:2px 34px;margin:6px">━</button></div><div class="tx-row tx-chips"></div><div class="tx-body"></div></div><style data-mark></style>`;
  document.body.append(o);
  const q = s => o.querySelector(s), ctl = mountStore(q('.vp'), { store: preview(), products });
  const draw = () => { dr.dirty = true; ctl.update({ store: preview() }); BDX.record(dr); };
  const keep = key => { if (key && key === last) return; last = key; hist.push({ ...t }); if (hist.length > 40) hist.shift(); };
  const set = (p, v) => { t.custom = { ...t.custom, [`${id()}.${p}`]: v }; };
  const drop = test => { t.custom = Object.fromEntries(Object.entries(t.custom || {}).filter(([k]) => !test(k))); };
  const cur = p => {
    const saved = (t.custom || {})[`${id()}.${p}`]; if (saved != null) return saved;
    const el = q(`.tx-view ${tsel(z, scope()) || '.sf-shell'}`), v = el && TCAM[p] ? getComputedStyle(el)[TCAM[p]] : '';
    if (TP[p][2] !== 'color') return Math.round(parseFloat(v) || 0);
    const m = v.startsWith('rgb') && v.match(/[\d.]+/g);
    return m && m[3] !== '0' ? '#' + m.slice(0, 3).map(n => Math.round(n).toString(16).padStart(2, '0')).join('') : '#ffffff';
  };
  const range = p => { const [label, , min, max] = TP[p], v = cur(p); return `<label>${label}<input type="range" data-p="${p}" min="${min}" max="${max}" value="${v}"><output>${v}</output></label>`; };
  const control = p => {
    const [label, , type] = TP[p];
    if (p === 'round') return `<label><b>Esquinas</b><span><input type="checkbox" data-link ${linked ? 'checked' : ''}> Todas juntas</span></label>` + (linked ? range('round') : `<div class="tx-cn">${['tl', 'tr', 'bl', 'br'].map(range).join('')}</div>`);
    if (type === 'color') return `<div><div class="ln">${label}<input type="color" data-p="${p}" value="${cur(p)}"></div><div class="tx-row">${[t.accent, t.text, t.bg, '#ffffff', '#000000', '#ef4444', '#f59e0b', '#8b5cf6'].map(c => `<button class="sw" data-sw="${c}" data-for="${p}" style="background:${c}" aria-label="${c}"></button>`).join('')}</div></div>`;
    if (type.list) return `<label>${label}<select data-p="${p}"><option value="">Automático</option>${Object.entries(type.list).map(([k, l]) => `<option value="${k}" ${k === (t.custom || {})[`${id()}.${p}`] ? 'selected' : ''}>${l}</option>`).join('')}</select></label>`;
    return range(p);
  };
  const panel = () => {
    const btn = (attr, on, text) => `<button ${attr} class="${on ? 'on' : ''}">${text}</button>`;
    q('.tx-chips').innerHTML = btn('data-z="order"', z === 'order', '↕ Orden') + Object.entries(TX).map(([k, Z]) => btn(`data-z="${k}"`, k === z, Z[0])).join('');
    q('[data-mark]').textContent = TX[z]?.[1] ? `.tx-view ${tsel(z, scope())}{outline:2px dashed #10b981!important;outline-offset:2px}` : '';
    if (z === 'order') return q('.tx-body').innerHTML = `<div class="tx-ctl">${[...torder(t.custom)].map(k => `<div class="ln">${TSEC[k][0]}<span><button data-a="up" data-k="${k}">↑</button> <button data-a="down" data-k="${k}">↓</button></span></div>`).join('')}</div>`;
    const props = TX[z][2].split(' '), groups = Object.entries(TG).map(([name, g]) => [name, g.split(' ').filter(p => props.includes(p))]).filter(g => g[1].length);
    if (!groups.some(g => g[0] === tab)) tab = groups[0][0];
    const name = sfEsc(products.find(p => p.id == pid)?.name || '');
    q('.tx-body').innerHTML = (!TCARD.includes(z) ? '' : pid ? `<div class="tx-row">${btn('data-s="0"', !only, 'Todos los productos')}${btn('data-s="1"', only, 'Solo ' + name)}</div>` : '<small>Tocá un producto para cambiar solo ese.</small>')
      + `<div class="tx-row">${groups.map(g => btn(`data-tab="${g[0]}"`, g[0] === tab, g[0])).join('')}</div><div class="tx-ctl">${groups.find(g => g[0] === tab)[1].map(control).join('')}<button data-a="reset">Restablecer ${scope() ? 'este producto' : 'esta parte'}</button></div>`;
  };
  const dice = () => {
    const pick = a => a[Math.random() * a.length | 0], h = Math.random() * 360, dark = Math.random() < .4;
    const hex = (h, s, l) => '#' + [0, 8, 4].map(n => { const k = (n + h / 30) % 12; return Math.round(255 * (l - s * Math.min(l, 1 - l) * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, '0'); }).join('');
    drop(k => !k.includes('-') && k !== 'page.order');
    Object.assign(t, { bg: hex(h, .4, dark ? .09 : .96), text: hex(h, .35, dark ? .95 : .14), accent: hex((h + pick([0, 40, 150, 200])) % 360, .7, dark ? .68 : .36),
      headColor: '', priceColor: '', cardColor: '', patColor: '', font: pick(Object.keys(TP.font[2].list)), pattern: pick(SF_PATTERNS)[0], radius: pick(['sharp', 'round', 'industrial']),
      cardStyle: pick(['solid', 'glass', 'outline', 'soft']), logoShape: pick(['rounded', 'circle', 'square']), heroAlign: pick(['left', 'center']),
      custom: { ...t.custom, 'card.tl': pick([0, 24, 40]), 'card.br': pick([0, 24, 40]), 'buy.round': pick([0, 10, 40]), 'title.font': pick(['elegant', 'bold', 'friendly', 'tech']) } });
  };
  o.addEventListener('input', e => {
    const p = e.target.dataset.p; if (!p) return;
    keep(`${id()}.${p}`);
    if (p === 'round') drop(k => ['tl', 'tr', 'bl', 'br'].some(c => k === `${id()}.${c}`));
    set(p, e.target.value);
    if (e.target.type === 'range') e.target.nextElementSibling.textContent = e.target.value;
    draw();
  });
  o.addEventListener('change', e => { last = ''; if (e.target.hasAttribute('data-link')) { linked = e.target.checked; panel(); } });
  o.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b || b.closest('.tx-view')) return;
    const d = b.dataset, a = d.a;
    if (d.z) { z = d.z; return panel(); }
    if (d.tab) { tab = d.tab; return panel(); }
    if (d.s) { only = d.s === '1'; return panel(); }
    if (a === 'min') return o.classList.toggle('min');
    if (a === 'done' || a === 'save') { o.remove(); return a === 'save' ? save() : done(); }
    if (a === 'undo') { if (!hist.length) return; Object.assign(t, hist.pop()); last = ''; }
    else {
      keep();
      if (d.sw) set(d.for, d.sw);
      else if (a === 'dice') dice();
      else if (a === 'reset') drop(k => k.startsWith(id() + '.'));
      else {
        const s = [...torder(t.custom)], i = s.indexOf(d.k), n = i + (a === 'up' ? -1 : 1);
        if (s[n]) { [s[i], s[n]] = [s[n], s[i]]; t.custom = { ...t.custom, 'page.order': s.join('') }; }
      }
    }
    draw(); panel();
  });
  q('.tx-view').addEventListener('click', e => {
    e.preventDefault(); e.stopPropagation();
    pid = e.target.closest('.sf-card')?.dataset.id || pid;
    z = Object.keys(TX).find(k => TX[k][1] && e.target.closest(TX[k][1])) || 'page'; o.classList.remove('min'); panel();
  }, true);
  panel();
}
