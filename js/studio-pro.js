/* Estudio · extras: guías magnéticas, efectos, filtros, alinear, agrupar, bloquear y atajos */
(() => {
  const Studio = window.Studio; if (!Studio) return;
  const LOCKS = ['lockMovementX', 'lockMovementY', 'lockScalingX', 'lockScalingY', 'lockRotation'];
  const F = () => window.fabric;
  const isText = o => /text/.test(o.type), isImg = o => o.type === 'image';

  const done = (fc, o) => { o.dirty = true; o.setCoords(); fc.requestRenderAll(); fc.fire('object:modified', { target: o }); };
  const SHADOWS = { none: null, soft: ['rgba(0,0,0,.28)', 24, 0, 12], hard: ['rgba(0,0,0,.85)', 0, 10, 10], neon: ['#34d399', 40, 0, 0] };
  const FILTERS = { brillo: ['Brightness', 'brightness'], contraste: ['Contrast', 'contrast'], saturacion: ['Saturation', 'saturation'] };
  const filterOf = (o, type) => (o.filters || []).find(f => f && f.type === type);
  function setFilter(o, type, filter) {
    const prev = o.filters || [];
    o.filters = prev.filter(f => f && f.type !== type).concat(filter ? [filter] : []);
    try { o.applyFilters(); } catch (_) { o.filters = prev; o.applyFilters(); throw new Error('Esa imagen no permite filtros'); }
  }

  function align(fc, side) {
    const sel = fc.getActiveObject(); if (!sel) return;
    const many = sel.type === 'activeSelection', items = many ? sel.getObjects().slice() : [sel];
    const box = many ? sel.getBoundingRect(true, true) : { left: 0, top: 0, width: fc.width / fc.getZoom(), height: fc.height / fc.getZoom() };
    if (many) fc.discardActiveObject();
    items.filter(o => !o.lockMovementX).forEach(o => {
      o.setCoords(); const r = o.getBoundingRect(true, true);
      const dx = { left: box.left - r.left, center: box.left + box.width / 2 - r.left - r.width / 2, right: box.left + box.width - r.left - r.width }[side] || 0;
      const dy = { top: box.top - r.top, middle: box.top + box.height / 2 - r.top - r.height / 2, bottom: box.top + box.height - r.top - r.height }[side] || 0;
      o.set({ left: o.left + dx, top: o.top + dy }); o.setCoords();
    });
    if (many) fc.setActiveObject(new (F().ActiveSelection)(items, { canvas: fc }));
    done(fc, fc.getActiveObject());
  }

  function command(fc, id, o) {
    if (id === 'group' && o.type === 'activeSelection') done(fc, o.toGroup());
    else if (id === 'ungroup' && o.type === 'group') { o.toActiveSelection(); fc.requestRenderAll(); fc.fire('object:modified', {}); }
    else if (id === 'lock') { const on = !o.lockMovementX; LOCKS.forEach(k => o.set(k, on)); o.set('hasControls', !on); done(fc, o); }
    else if (id === 'flipX' || id === 'flipY') { o.set(id, !o[id]); done(fc, o); }
  }

  /* ---------- Controles extra debajo de «Ajustes» ---------- */
  const btn = (p, v, t, on) => `<button type="button" data-p="${p}" data-v="${v}" aria-pressed="${!!on}">${t}</button>`;
  const seg = (title, html) => `<div class="st-field"><span class="st-lbl">${title}</span><div class="st-seg st-wrap">${html}</div></div>`;
  const range = (p, label, min, max, val) => `<label class="st-field"><span class="st-lbl">${label}</span><input type="range" data-p="${p}" min="${min}" max="${max}" value="${Math.round(val)}"></label>`;
  function html(o) {
    const many = o.type === 'activeSelection';
    let s = seg(many ? 'Alinear entre sí' : 'Alinear en el lienzo', [['left', 'Izq.'], ['center', 'Centro'], ['right', 'Der.'], ['top', 'Arriba'], ['middle', 'Medio'], ['bottom', 'Abajo']].map(([v, t]) => btn('align', v, t)).join(''));
    s += seg('Organizar', many ? btn('cmd', 'group', 'Agrupar') : btn('cmd', 'lock', o.lockMovementX ? 'Desbloquear' : 'Bloquear', o.lockMovementX) + (o.type === 'group' ? btn('cmd', 'ungroup', 'Desagrupar') : '') + btn('cmd', 'flipX', 'Voltear ↔', o.flipX) + btn('cmd', 'flipY', 'Voltear ↕', o.flipY));
    if (many) return s;
    s += seg('Sombra', [['none', 'Sin'], ['soft', 'Suave'], ['hard', 'Marcada'], ['neon', 'Neón']].map(([v, t]) => btn('shadow', v, t)).join(''));
    if (isText(o)) s += range('charSpacing', 'Espacio entre letras', -100, 800, o.charSpacing || 0) + range('lineHeight', 'Interlineado', 60, 250, o.lineHeight * 100) + range('outline', 'Contorno del texto', 0, 20, o.strokeWidth || 0);
    if (isImg(o)) {
      s += Object.entries(FILTERS).map(([k, [type, prop]]) => range(k, k === 'saturacion' ? 'Saturación' : k[0].toUpperCase() + k.slice(1), -100, 100, ((filterOf(o, type) || {})[prop] || 0) * 100)).join('');
      s += seg('Filtro', btn('gray', '1', 'Blanco y negro', filterOf(o, 'Grayscale')));
    }
    return s;
  }

  function apply(api, fc, o, p, v, final) {
    if (p === 'align') return align(fc, v);
    if (p === 'cmd') return command(fc, v, o);
    if (p === 'shadow') { const s = SHADOWS[v]; o.set('shadow', s ? new (F().Shadow)({ color: s[0], blur: s[1], offsetX: s[2], offsetY: s[3] }) : null); }
    else if (p === 'charSpacing') o.set(p, +v);
    else if (p === 'lineHeight') o.set(p, v / 100);
    else if (p === 'outline') o.set({ strokeWidth: +v, stroke: +v ? (o.stroke || (o.fill === '#000000' ? '#ffffff' : '#000000')) : null, paintFirst: 'stroke' });
    else {
      if (!final && p !== 'gray') return;                       // los filtros se aplican al soltar: son pesados
      try {
        if (p === 'gray') setFilter(o, 'Grayscale', filterOf(o, 'Grayscale') ? null : new (F().Image.filters.Grayscale)());
        else { const [type, prop] = FILTERS[p]; setFilter(o, type, +v ? new (F().Image.filters[type])({ [prop]: v / 100 }) : null); }
      } catch (err) { return api.toast(err.message); }
    }
    o.dirty = true; fc.requestRenderAll(); if (final) done(fc, o);
  }

  const original = Studio.propsRenderer;
  Studio.propsRenderer = function (box, o, api) {
    original && original(box, o, api);
    const fc = api.canvas(); let pro = box.querySelector('.st-pro');
    if (!o || !fc) return pro && pro.remove();
    if (pro && pro._o === o) return;
    if (pro) pro.remove();
    pro = document.createElement('div'); pro.className = 'st-pro'; pro._o = o; pro.innerHTML = html(o); box.append(pro);
    const run = (e, final) => {
      const t = e.target.closest('[data-p]'); if (!t || (t.tagName === 'BUTTON') !== (e.type === 'click')) return;
      e.stopPropagation(); apply(api, fc, o, t.dataset.p, t.dataset.v ?? t.value, final);
      if (e.type === 'click' && pro.isConnected) pro.innerHTML = html(o);
    };
    pro.oninput = e => run(e, false); pro.onchange = e => run(e, true); pro.onclick = e => run(e, true);
  };

  /* ---------- Guías magnéticas y atajos ---------- */
  Studio.use(api => {
    const fc = api.canvas();
    const clear = () => fc.contextTop && fc.clearContext(fc.contextTop);
    fc.on('object:moving', ({ target: o }) => {
      clear();
      const { w, h } = api.size(), z = fc.getZoom(), tol = 7 / z;
      o.setCoords(); const me = o.getBoundingRect(true, true);
      const others = fc.getObjects().filter(x => x !== o && x.visible && !(o.contains && o.contains(x))).map(x => x.getBoundingRect(true, true));
      const marks = (r, a, s) => [r[a], r[a] + r[s] / 2, r[a] + r[s]];
      [['left', 'width', w, h], ['top', 'height', h, w]].forEach(([a, s, size, cross]) => {
        let best = null;
        [0, size / 2, size, ...others.flatMap(r => marks(r, a, s))].forEach(t => marks(me, a, s).forEach(m => { if (Math.abs(t - m) < tol && (!best || Math.abs(t - m) < Math.abs(best.d))) best = { d: t - m, t }; }));
        if (!best) return;
        o.set(a, o[a] + best.d);
        const c = fc.contextTop, p = best.t * z;
        c.save(); c.strokeStyle = '#ec4899'; c.lineWidth = 1; c.beginPath();
        if (a === 'left') { c.moveTo(p, 0); c.lineTo(p, cross * z); } else { c.moveTo(0, p); c.lineTo(cross * z, p); }
        c.stroke(); c.restore();
      });
      o.setCoords();
    });
    fc.on('mouse:up', clear);

    let clip = null;
    const paste = src => src && src.clone(c => {
      fc.discardActiveObject(); c.set({ left: c.left + 30, top: c.top + 30 });
      if (c.type === 'activeSelection') { c.canvas = fc; c.forEachObject(x => fc.add(x)); c.setCoords(); } else fc.add(c);
      fc.setActiveObject(c); fc.requestRenderAll();
    }, ['name']);
    const onKey = e => {
      if (!api.root.isConnected || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return;
      const o = fc.getActiveObject(); if (o && o.isEditing) return;
      const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey, step = e.shiftKey ? 10 : 1;
      const move = { arrowleft: [-step, 0], arrowright: [step, 0], arrowup: [0, -step], arrowdown: [0, step] }[k];
      if (mod && k === 'c' && o) o.clone(c => { clip = c; }, ['name']);
      else if (mod && k === 'v' && clip) paste(clip);
      else if (mod && k === 'd' && o) paste(o);
      else if (mod && k === 'g' && o) command(fc, e.shiftKey ? 'ungroup' : 'group', o);
      else if (move && o && !o.lockMovementX) { o.set({ left: o.left + move[0], top: o.top + move[1] }); done(fc, o); }
      else return;
      e.preventDefault();
    };
    document.addEventListener('keydown', onKey);
    api.on('destroy', () => document.removeEventListener('keydown', onKey));
  });
})();
