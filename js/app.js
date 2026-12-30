/* Frontend principal: ruteo de vistas y dashboard */
const root = document.getElementById('root');
const ars = n => new Intl.NumberFormat('es-AR', { style: 'currency', currency: 'ARS', maximumFractionDigits: 0 }).format(n || 0);
const NAV = [
  ['dashboard', 'Inicio', 'dashboard'], ['caja', 'Caja y Ventas', 'cash'], ['balance', 'Balance', 'balance'], ['presupuestos', 'Presupuestos', 'quote'], ['flujo', 'Flujo de caja', 'wallet'], ['reportes', 'Estadísticas', 'trend'],
  ['inventario', 'Inventario & Stock', 'box'], ['asistente', 'Asistente IA', 'spark'], ['fiados', 'Cuaderno de Fiados', 'book'], ['deudas', 'Deudas', 'scale'], ['clientes', 'Clientes', 'users'],
  ['proveedores', 'Proveedores', 'truck'], ['catalogo', 'Catálogo Digital', 'store'], ['estudio', 'Estudio de Diseño', 'palette'], ['config', 'Configuración', 'settings']
];
/* Menú ordenado por tarea: cada grupo lleva su título */
const NAV_GROUPS = [['', ['dashboard', 'caja']], ['Vender', ['presupuestos', 'fiados', 'clientes', 'catalogo', 'estudio']], ['Stock', ['inventario', 'proveedores']], ['Dinero', ['balance', 'flujo', 'reportes', 'estadisticas', 'deudas']], ['Ayuda y ajustes', ['asistente', 'config']]];
const navRank = id => { const i = NAV_GROUPS.flatMap(g => g[1]).indexOf(id); return i < 0 ? 99 : i; };
NAV.sort((a, b) => navRank(a[0]) - navRank(b[0]));
const navHead = id => { const g = NAV_GROUPS.find(x => x[0] && x[1].find(v => NAV.some(n => n[0] === v)) === id); return g ? `<p class="nav-head">${g[0]}</p>` : ''; };
const state = { user: null, view: 'dashboard', tk: 0 };
/* ---------- Rutas con # (recargar no te lleva al inicio; «atrás» del celular vuelve a la sección anterior) ----------
   #/inicio · #/caja · #/productos (inventario) · #/catalogo · #/clientes … */
const ROUTE_SLUG = { dashboard: 'inicio', inventario: 'productos' };
const routeOf = v => '#/' + (ROUTE_SLUG[v] || v);
const viewFromHash = () => {
  let s = ''; try { s = decodeURIComponent(location.hash.replace(/^#\/?/, '').split(/[/?]/)[0]); } catch {}
  s = s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const v = { inicio: 'dashboard', productos: 'inventario', stock: 'inventario' }[s] || s;
  return NAV.some(n => n[0] === v) ? v : null;
};
const initialView = () => { const v = viewFromHash() || 'dashboard'; try { history.replaceState(history.state, '', routeOf(v)); } catch {} return v; };
window.addEventListener('hashchange', () => {       // botón atrás/adelante, o cambio manual del link
  if (!state.user) return;
  if (location.hash === '#/menu' && hasMenu()) { if (!state.menu) showMenu(true); return; }   // «atrás» vuelve al menú
  const v = viewFromHash() || 'dashboard';
  if (state.menu) { state.menu = false; state.view = v; renderShell(); renderView(); return; }
  if (v !== state.view) go(v, true);
});
/* ---------- PWA: instalación y Service Worker ---------- */
const PWA = (() => {
  let deferred = null;                                       // evento beforeinstallprompt guardado
  const standalone = () => matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  const btn = () => document.getElementById('install-app');
  const sync = () => { const b = btn(); if (b) b.style.display = deferred && !standalone() ? '' : 'none'; };

  window.addEventListener('beforeinstallprompt', e => { e.preventDefault(); deferred = e; sync(); });
  window.addEventListener('appinstalled', () => { deferred = null; sync(); });

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', () => {
      navigator.serviceWorker.register('/sw.js').catch(err => console.warn('[affari] Service Worker no registrado:', err));
    });
  }
  return {
    bindButton() {                                           // se llama cada vez que se dibuja el menú
      const b = btn(); if (!b) return;
      b.onclick = async () => {
        if (!deferred) return;
        deferred.prompt();
        await deferred.userChoice.catch(() => {});
        deferred = null; sync();
      };
      sync();
    }
  };
})();

const refresh = () => renderView(true);
window.addEventListener('hashchange', () => { if (state.cbFull) { state.cbFull = false; document.body.classList.remove('no-scroll'); } });

/* ---------- Velocidad entre secciones ----------
   Los datos viven en DataStore (js/datastore.js): una pestaña ya visitada se dibuja al instante desde memoria y se actualiza sola de fondo. */
/* Vistas de solo lectura: si llegan datos nuevos mientras se miran, se redibujan solas. Las demás (editor del catálogo, estudio, asistente, configuración)
   nunca se pisan: tienen formularios o un borrador en curso. */
const LIVE_SAFE = new Set(['dashboard', 'caja', 'fiados', 'inventario', 'clientes', 'proveedores', 'deudas']);
/* Rutas de cada vista la primera vez (después se aprenden solas de lo que realmente pide cada una) */
const WARM = { dashboard: ['/dashboard'], caja: ['/dashboard', '/sales'], inventario: ['/products'], fiados: ['/clients'], clientes: ['/clients'],
  proveedores: ['/suppliers'], deudas: ['/debts'], catalogo: ['/products'] };
const viewPaths = v => DataStore.depsOf(v).length ? DataStore.depsOf(v) : (WARM[v] || []);
const SKELETON = '<div class="aff-load" aria-busy="true" aria-label="Cargando"><img src="/assets/icons/logo.svg" alt=""></div>';
/* Con localStorage.affariPerf = 1 la consola muestra cuánto tarda cada cambio de sección */
const perf = (view, t0, silent) => { try { if (localStorage.getItem('affariPerf')) console.log(`[affari] ${view}${silent ? ' (en segundo plano)' : ''}: ${Math.round(performance.now() - t0)} ms`); } catch {} };
/* Precalienta en tiempo libre las pantallas principales: cuando la persona hace clic, los datos ya están */
function warmIdle() { (window.requestIdleCallback || (f => setTimeout(f, 1500)))(() => DataStore.prefetch(Object.values(WARM).flat()), { timeout: 4000 }); }

DataStore.onChange(path => {                         // una revalidación de fondo trajo datos distintos
  if (!state.user || !LIVE_SAFE.has(state.view) || !DataStore.depsOf(state.view).includes(path)) return;
  const v = document.getElementById('view'), a = document.activeElement;
  if (document.querySelector('.modal-overlay') || (v && v.contains(a) && /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return;   // no pisar un diálogo ni lo que se está escribiendo
  renderView(true);
});
window.addEventListener('affari:unauthorized', () => { if (state.user) logout(); });
let hiddenAt = 0;                                   // al volver a la pestaña después de un rato, se refrescan los datos de fondo
document.addEventListener('visibilitychange', () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  if (state.user && Date.now() - hiddenAt > 30000) { DataStore.stale(); viewPaths(state.view).forEach(p => DataStore.get(p).catch(() => {})); }
});

function toast(msg) {
  const t = document.createElement('div'); t.className = 'toast'; t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), 2400);
}

function logout() { if (state.stop) state.stop(); Back.drop(state.drawerH); state.drawerH = null; setDrawer(false); Session.clear(); state.user = null; state.draft = null; try { history.replaceState(null, '', location.pathname); } catch {} boot(); }

/* Menú lateral en celular (botón de tres rayas): se abre como cajón sobre el contenido */
function setDrawer(open) {
  open = !!open;
  if (open && !state.drawer) state.drawerH = Back.open({ onBack: () => { setDrawer(false); } });   // «atrás» cierra el cajón
  if (!open && state.drawerH) { Back.release(state.drawerH); state.drawerH = null; }
  state.drawer = open;
  const app = root.querySelector('.app'); if (!app) return;
  app.classList.toggle('drawer-open', state.drawer);
  document.body.classList.toggle('no-scroll', state.drawer);
  const b = root.querySelector('.tabbar [data-more]'); if (b) b.setAttribute('aria-expanded', String(state.drawer));
  if (state.drawer) root.querySelector('.nav button.active')?.focus({ preventScroll: true });
}
document.addEventListener('keydown', e => { if (e.key === 'Escape' && state.drawer) setDrawer(false); });
window.matchMedia('(min-width:901px)').addEventListener('change', e => { if (e.matches) setDrawer(false); });

/* ---------- Menú de catálogos: aparece al entrar o iniciar sesión ---------- */
const hasMenu = () => (state.user.billing || {}).catalog_limit > 0;     // plan gratis: sin catálogos, entra directo
function enterApp() {
  if (hasMenu()) return showMenu(true);
  state.menu = false; state.view = initialView(); renderShell(); renderView();
}
function showMenu(replace) {
  const u = state.user, cats = u.catalogs || [], full = cats.length >= u.billing.catalog_limit;
  if (state.stop) state.stop();
  state.menu = true; state.tk++; state.drawer = false; document.body.classList.remove('no-scroll');
  if (location.hash !== '#/menu') try { replace ? history.replaceState(history.state, '', '#/menu') : history.pushState(null, '', '#/menu'); } catch {}
  root.innerHTML = `<div class="menu">
    <header class="menu-top"><div class="brand">${LOGO_SVG}${WORDMARK_SVG}</div>${Notif.button}</header>
    <main><header class="page-head"><div><h1>Tus catálogos</h1><p>Elegí con cuál querés trabajar.</p></div></header>
      ${cats.map(c => `<button type="button" class="card shortcut" data-cat="${c.id}">${icon('store', 22)}<span><strong>${esc(c.name)}</strong><small>${c.paused ? 'En pausa por el cupo de tu plan' : esc(c.type)}</small></span></button>`).join('')}
      <button type="button" class="btn btn-primary btn-block" data-new ${full ? 'disabled' : ''}>${icon('plus')}Nuevo catálogo</button>
      <p class="hint">${cats.length} de ${u.billing.catalog_limit} catálogos de tu plan</p></main></div>`;
  Notif.refresh();
  root.querySelectorAll('[data-cat]').forEach(b => b.onclick = () => openCatalog(+b.dataset.cat));
  const add = root.querySelector('[data-new]');
  add.onclick = () => {                      // el formulario se abre en el mismo lugar del botón
    const form = document.createElement('form'); form.className = 'card menu-form';
    form.innerHTML = `<div class="error hidden" data-err role="alert"></div>
      ${fld('Nombre del catálogo', '<input id="kn" required maxlength="80" placeholder="Ej: Almacén Don Pepe">', 'kn')}
      ${fld('Tipo de negocio', `<select id="kt">${BUSINESS_TYPES.map(t => `<option>${t}</option>`).join('')}</select>`, 'kt')}
      <button class="btn btn-primary btn-block">Crear catálogo</button>`;
    add.replaceWith(form); form.querySelector('#kn').focus();
    form.onsubmit = async e => {
      e.preventDefault();
      const btn = form.querySelector('button'), known = cats.map(c => c.id); btn.disabled = true;
      try {
        state.user = await api('/catalogs', { method: 'POST', body: { name: form.querySelector('#kn').value, type: form.querySelector('#kt').value } });
        openCatalog(state.user.catalogs.find(c => !known.includes(c.id)).id);
      } catch (err) { const m = form.querySelector('[data-err]'); m.textContent = err.message; m.classList.remove('hidden'); btn.disabled = false; }
    };
  };
}
function openCatalog(id) {
  useCatalog(id); state.menu = false; state.view = 'dashboard';
  try { history.pushState(null, '', routeOf('dashboard')); } catch {}
  renderShell(); renderView();
}

function renderShell() {
  if (state.menu) return;
  const u = state.user, initial = esc(u.name[0].toUpperCase());
  state.drawer = false; document.body.classList.remove('no-scroll');
  root.innerHTML = `<div class="app">
    <header class="topbar">
      <div class="brand">${LOGO_SVG}${WORDMARK_SVG}</div>
      ${Notif.button}
      <button type="button" class="avatar" data-photo aria-label="Cambiar foto de perfil">${avatarHTML(u)}</button>
    </header>
    <div class="scrim" id="scrim"></div>
    <aside class="sidebar" id="sidebar" aria-label="Menú principal">
      <div class="sheet-head"><button type="button" class="grab" aria-label="Cerrar menú"></button><div class="brand">${LOGO_SVG}${WORDMARK_SVG}${Notif.button}<button class="icon-btn drawer-close" id="menu-close" type="button" aria-label="Cerrar menú">${icon('close', 22)}</button></div></div><div class="sheet-body">
      <nav class="nav" aria-label="Principal">${NAV.map(([id, label, ic]) => navHead(id) +
        `<button data-view="${id}" class="${state.view === id ? 'active' : ''}" ${state.view === id ? 'aria-current="page"' : ''}>${icon(ic, 20)}<span>${label}</span></button>`).join('')}</nav>
      <div class="side-foot">
        <button class="btn" id="install-app" type="button" style="display:none">${icon('box')}Instalar aplicación</button>
        ${Billing.chipHtml()}
        <div class="who"><button type="button" class="avatar" data-photo aria-label="Cambiar foto de perfil">${avatarHTML(u)}</button><div><strong>${esc(u.name.split(' ')[0])}</strong><small>${esc(u.business)}</small></div></div>
        <button class="btn" id="logout">${icon('logout')}Cerrar sesión</button>
      </div></div>
    </aside>
    <main class="main" id="view"></main>
    <nav class="tabbar" aria-label="Accesos rápidos">${[['dashboard', 'Inicio', 'dashboard'], ['caja', 'Caja', 'cash'], ['', 'Vender', 'plus'], ['inventario', 'Stock', 'box'], ['', 'Más', 'menu']].map(([id, label, ic]) =>
      `<button type="button" ${id ? `data-tab="${id}"` : ''} class="${label === 'Vender' ? 'sell' : ''}${state.view === id ? ' active' : ''}" ${label === 'Más' ? 'data-more aria-haspopup="true" aria-expanded="false" aria-controls="sidebar"' : ''}>${label === 'Vender' ? `<i>${icon(ic, 26)}</i>` : icon(ic, 22)}${label}</button>`).join('')}</nav></div>`;
  root.querySelector('.app').dataset.page = state.view;
  Notif.refresh();
  root.querySelectorAll('[data-tab]').forEach(b => { b.onclick = () => go(b.dataset.tab); });
  if (hasMenu()) root.querySelectorAll('.topbar .brand, .sheet-head .brand').forEach(b => {   // tocar el logo vuelve al menú
    b.style.cursor = 'pointer';
    b.onclick = e => { if (e.target.closest('button')) return; if (state.drawerH) { Back.drop(state.drawerH); state.drawerH = null; } showMenu(); };
  });
  root.querySelector('.tabbar .sell').onclick = () => openSaleModal();
  root.querySelector('.tabbar [data-more]').onclick = () => setDrawer(true);
  root.querySelectorAll('[data-view]').forEach(b => {
    b.onclick = () => go(b.dataset.view);
    const warm = () => DataStore.prefetch(viewPaths(b.dataset.view));          // los datos empiezan a bajar antes del clic
    b.addEventListener('pointerenter', warm); b.addEventListener('focus', warm); b.addEventListener('touchstart', warm, { passive: true });
  });
  root.querySelector('#logout').onclick = logout;
  PWA.bindButton(); Billing.bindChip();
  root.querySelector('#menu-close').onclick = () => setDrawer(false);
  root.querySelector('#scrim').onclick = () => setDrawer(false);
  // La hoja sigue al dedo: desde la cabecera siempre; desde el contenido, solo si está arriba de todo
  const side = root.querySelector('#sidebar'), head = side.querySelector('.sheet-head'), body = side.querySelector('.sheet-body');
  let y0 = null, dy = 0, fromHead = false;
  side.querySelector('.grab').onclick = () => setDrawer(false);
  side.addEventListener('touchstart', e => { fromHead = head.contains(e.target); dy = 0; y0 = innerWidth <= 900 && (fromHead || body.scrollTop <= 0) ? e.touches[0].clientY : null; }, { passive: true });
  side.addEventListener('touchmove', e => {
    if (y0 === null) return; dy = e.touches[0].clientY - y0;
    if (dy <= 0) { if (!fromHead) y0 = null; side.style.transform = ''; return; }
    e.preventDefault(); side.style.transition = 'none'; side.style.transform = `translateY(${dy}px)`;
  }, { passive: false });
  const end = () => { side.style.transition = side.style.transform = ''; if (y0 !== null && dy > 80) setDrawer(false); y0 = null; };
  side.addEventListener('touchend', end); side.addEventListener('touchcancel', end);
}
function go(view, fromRoute) {
  /* Con el cajón abierto su entrada del historial se REEMPLAZA por la de la sección (así «atrás» no vuelve a un cajón fantasma) */
  const dh = Back.has(state.drawerH);
  if (!fromRoute && location.hash !== routeOf(view)) { try { dh ? history.replaceState(null, '', routeOf(view)) : history.pushState(null, '', routeOf(view)); } catch {} if (dh) { Back.drop(state.drawerH); state.drawerH = null; } }
  if (state.stop) state.stop();          // corta la actualización en vivo de la vista anterior
  state.view = view;
  root.querySelectorAll('[data-view]').forEach(b => {
    const on = b.dataset.view === view; b.classList.toggle('active', on);
    on ? b.setAttribute('aria-current', 'page') : b.removeAttribute('aria-current');
  });
  root.querySelectorAll('[data-tab]').forEach(b => b.classList.toggle('active', b.dataset.tab === view));
  const shell = root.querySelector('.app'); if (shell) shell.dataset.page = view;
  setDrawer(false); window.scrollTo(0, 0);
  renderView();
}

async function renderView(silent) {
  const el = document.getElementById('view'); if (!el) return;
  const view = state.view, tk = ++state.tk, tmp = document.createElement('div'), t0 = performance.now(), deps = DataStore.begin();
  // El esqueleto aparece solo si la vista tarda más de 120 ms (con datos en caché nunca se ve: no hay «Cargando…» entre secciones)
  const loader = silent ? 0 : setTimeout(() => { if (tk === state.tk) el.innerHTML = SKELETON; }, 120);
  try {
    if (Billing.viewLocked(view)) tmp.appendChild(Billing.lockPanel(view));      // función avanzada sin plan: panel de bloqueo en vez de la vista
    else if (view === 'dashboard') drawDashboard(tmp, await api('/dashboard')); else await VIEWS[view](tmp);
    if (tk === state.tk) {
      el.classList.toggle('still', !!silent || performance.now() - t0 < 100);   // render instantáneo → sin animación de entrada
      el.dataset.page = view; el.replaceChildren(...tmp.childNodes); perf(view, t0, silent);
    }
  } catch (e) { if (e.status === 401) return logout(); if (e.status === 402) { if (tk === state.tk) el.replaceChildren(Billing.lockPanel(view)); return; } if (tk === state.tk) el.innerHTML = `<div class="error">${esc(e.message)}</div>`; }
  finally { clearTimeout(loader); DataStore.end(view, deps); }
}

function drawDashboard(el, d) {
  const h = new Date().getHours(), hi = h < 12 ? 'Buenos días' : h < 20 ? 'Buenas tardes' : 'Buenas noches';
  const date = new Date().toLocaleDateString('es-AR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  const k = d.kpis, label = { entrada: 'Entrada', salida: 'Salida', fiado: 'Fiado' };
  el.innerHTML = `
    <header class="page-head">
      <div><h1>${hi}, ${esc(state.user.name.split(' ')[0])}</h1><p>${esc(state.user.business)} · ${date}</p></div>
      <button class="btn btn-primary" data-sale>${icon('plus')}Nueva venta</button>
    </header>
    <section class="kpis">
      <div class="card kpi pos"><span>Ventas del día</span><strong>${ars(k.sales_today)}</strong><small>${k.sales_count} operaciones</small></div>
      <div class="card kpi"><span>Flujo de caja</span><strong>${ars(k.cash + k.transfer + k.card)}</strong><small>Efvo ${ars(k.cash)} · Transf. ${ars(k.transfer)} · Tarj. ${ars(k.card)}</small></div>
      <div class="card kpi"><span>Fiados pendientes</span><strong>${ars(k.fiados)}</strong><small>${k.fiados_clients} ${k.fiados_clients === 1 ? 'cliente' : 'clientes'} por cobrar · debés ${ars(k.payable)}</small></div>
      <div class="card kpi pos"><span>Ganancia estimada</span><strong>${ars(k.profit)}</strong><small>Ventas menos costo</small></div>
    </section>
    <section class="shortcuts">
      <button class="card shortcut" data-sale>${icon('cash', 22)}Registrar venta</button>
      <button class="card shortcut" data-fiado>${icon('book', 22)}Anotar fiado</button>
      <button class="card shortcut" data-stock>${icon('box', 22)}Ingresar stock</button>
      <button class="card shortcut" id="wa">${icon('whatsapp', 22)}Recordatorio WhatsApp</button>
    </section>
    <section class="cols">
      <div class="card"><div class="section-title">Últimos movimientos</div>
        ${d.movements.length ? `<table><thead><tr><th>Concepto</th><th>Tipo</th><th>Medio</th><th class="num">Monto</th></tr></thead><tbody>
          ${d.movements.map((m, ix) => `<tr${tkAttr(m, ix)}><td>${esc(m.concept)}${tkChip(m)}</td><td><span class="badge b-${m.kind}">${label[m.kind]}</span></td><td>${esc(m.method)}</td><td class="num">${m.kind === 'salida' ? '−' : ''}${ars(m.amount)}</td></tr>`).join('')}
        </tbody></table>` : '<div class="empty">Todavía no registraste movimientos. Empezá con tu primera venta.</div>'}
      </div>
      <aside class="card"><div class="section-title">Stock bajo ${icon('alert', 16)}</div>
        ${d.low_stock.length ? `<ul class="alert-list">${d.low_stock.map(p => `<li><div>${esc(p.name)}<small>Mínimo ${p.min_stock}</small></div><span class="stock-n">${p.stock} u.</span></li>`).join('')}</ul>` : '<div class="empty">Todo el stock está en orden.</div>'}
      </aside>
    </section>`;
  bindTickets(el, d.movements);
  el.querySelectorAll('[data-sale]').forEach(b => b.onclick = () => openSaleModal());
  el.querySelector('[data-fiado]').onclick = () => openFiadoModal();
  el.querySelector('[data-stock]').onclick = () => openStockModal();
  el.querySelector('#wa').onclick = openReminderModal;
}

async function boot() {
  const reset = location.hash.match(/^#reset=([\w.-]+)$/);
  if (reset) {                                                 // enlace del correo de recuperación
    history.replaceState(null, '', location.pathname);
    return renderReset(root, reset[1], () => { location.href = '/'; });
  }
  if (Session.token) {
    DataStore.prefetch(['/dashboard']);                       // el dashboard baja en paralelo con /me (antes iban uno detrás del otro)
    try { state.user = await api('/me'); enterApp(); warmIdle(); Billing.afterLogin(); return; }
    catch (e) {
      if (e.status !== 401) {                                 // sin internet o servidor caído: no se cierra la sesión, se ofrece reintentar
        root.innerHTML = `<div class="empty" style="margin:20vh auto;max-width:360px">${esc(e.message)}<br><br><button class="btn btn-primary" id="retry">Reintentar</button></div>`;
        return root.querySelector('#retry').addEventListener('click', boot);
      }
      Session.clear();
    }
  }
  const onAuth = u => { state.user = u; state.catId = null; state.draft = null; enterApp(); warmIdle(); Billing.afterLogin(); };
  const showAuth = mode => { window.scrollTo(0, 0); renderAuth(root, onAuth, mode, showLanding); };
  function showLanding() { window.scrollTo(0, 0); GoogleAuth.preload(); renderLanding(root, { onLogin: () => showAuth('login'), onRegister: () => showAuth('register') }); }
  showLanding();
}
boot();
