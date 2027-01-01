/* Asistente multi-proveedor: chat, alta de productos con fotos, API key propia, modelos y consumo */
const CB_ICONS = {
  camera: '<path d="M4 8h3l2-3h6l2 3h3v11H4z"/><circle cx="12" cy="13" r="3.5"/>',
  send: '<path d="M4 12l16-8-5 16-3-6zM12 14l8-10"/>',
  sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
};
const cbIcon = n => `<svg class="cb-ic" viewBox="0 0 24 24" aria-hidden="true">${CB_ICONS[n]}</svg>`;

function aiFmt(text) {
  const lines = esc(text).split('\n'), out = []; let list = false;
  for (const raw of lines) {
    const b = raw.match(/^\s*(?:[-*•])\s+(.*)$/), html = (b ? b[1] : raw).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    if (b) { if (!list) { out.push('<ul>'); list = true; } out.push(`<li>${html}</li>`); }
    else { if (list) { out.push('</ul>'); list = false; } out.push(html.trim() ? `<p>${html}</p>` : ''); }
  }
  if (list) out.push('</ul>');
  return out.join('');
}

const AI_IMG_OK = f => /^image\/(jpeg|png|webp|gif|heic|heif)$/i.test(f.type) || /\.(jpe?g|png|webp|gif|heic|heif)$/i.test(f.name);
/* Achica la foto en el celular antes de subirla (la IA y el catálogo no necesitan 12 megapíxeles): decodifica una sola vez y prueba tamaños hasta que pese poco */
async function aiPrepareImage(file) {
  let bmp = null;
  if (window.createImageBitmap) { try { bmp = await createImageBitmap(file, { imageOrientation: 'from-image' }); } catch { /* cae al método clásico */ } }
  try {
    for (const [max, q] of [[1024, .78], [900, .7], [760, .62], [600, .55]]) {
      let d;
      if (bmp) {
        const k = Math.min(1, max / Math.max(bmp.width, bmp.height)), c = document.createElement('canvas');
        c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
        const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(bmp, 0, 0, c.width, c.height);
        d = c.toDataURL('image/jpeg', q);
      } else d = await imgToData(file, max, 'image/jpeg', q);
      if (d.length <= 330000) return d;
    }
  } catch (err) {
    if (/heic|heif/i.test(file.type + file.name)) throw new Error('Esa foto está en formato HEIC y el navegador no la lee. Sacala en JPG o mandá una captura.');
    throw err;
  } finally { bmp && bmp.close && bmp.close(); }
  throw new Error('Esa foto es demasiado pesada. Probá con otra.');
}

/* Barra de uso: muestra lo que queda. Verde, ámbar con 30% o menos y roja con 10% o menos */
const cbWave = color => `url('data:image/svg+xml,${encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40" preserveAspectRatio="none"><path d="M0 14C20 4 40 4 60 14S100 24 120 14V40H0z" fill="${color}"/></svg>`).replace(/'/g, '%27')}')`;
function cbMeter(used) {
  const left = Math.max(0, 100 - used);
  const [color, note] = !left ? ['#d13b3b', 'Vuelve a llenarse a la medianoche.'] : left <= 10 ? ['#d13b3b', 'Queda muy poco por hoy.']
    : left <= 30 ? ['#c77700', 'Se renueva a la medianoche.'] : ['#0f7a5c', 'Se renueva a la medianoche.'];
  return `<div style="--u:${color};display:grid;gap:10px"><div class="cb-u-top"><strong>Uso de hoy</strong><b>${left}% disponible</b></div>
    <div class="cb-wave" role="meter" aria-label="Uso disponible hoy" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${left}"><i style="width:${left}%;--w:${cbWave(color)}"></i></div><small>${note}</small></div>`;
}

VIEWS.asistente = async function (el) {
  const KEY = 'affari_byok';
  let key = sessionStorage.getItem(KEY) || '', history = [], images = [], busy = false, model = 'auto';
  el.innerHTML = `<header class="cb-hero"><i class="cb-logo" role="img" aria-label="Logo del asistente"></i><div><h1>Affi</h1><p><b></b> Tu asistente de Affari</p></div><button type="button" data-toggle aria-label="Panel de configuración">${cbIcon('sliders')}</button></header>
  <section class="card cb-panel" data-panel hidden>
    <label>Tu API key <span class="pill-stock" data-prov hidden></span></label>
    <div class="cb-row"><input type="password" data-key placeholder="AQ.… AIza… gsk_… sk-…" autocomplete="off" aria-label="Tu API key"><button type="button" class="btn btn-sm" data-show>Mostrar</button></div>
    <label>Proveedor<select data-pv><option value="">Detectar solo</option><option value="google">Google AI Studio (Gemini)</option><option value="mistral">Mistral</option><option value="deepseek">DeepSeek</option><option value="together">Together</option></select></label>
    <label><input type="checkbox" data-save> Guardar cifrada en mi cuenta</label>
    <div class="cb-row"><button type="button" class="btn btn-sm" data-test>Probar conexión</button><button type="button" class="btn btn-sm btn-primary" data-connect>Conectar</button><button type="button" class="btn btn-sm" data-off>Desconectar</button></div>
    <label>Modelo<select data-model></select></label>
  </section>
  <section class="card cb-usage" data-usage></section>
  <section class="card cb-chat"><div class="cb-log" data-log aria-live="polite"><div class="cb-welcome"><i class="cb-logo"></i><h2>Hola, soy Affi</h2><p>Preguntame algo, cargá productos o mandame una foto.</p>
      <div class="cb-chips"><button type="button" data-q="Agregá 10 remeras a $5000">Cargar un producto</button><button type="button" data-q="¿Cómo puedo vender más esta semana?">Vender más</button><button type="button" data-q="Diseñá una historia para mi oferta">Diseñar una placa</button></div></div></div>
    <button type="button" class="btn btn-sm" data-studio>Abrir Estudio de Diseño</button>
    <details><summary>Usar Affari desde Claude o ChatGPT</summary><div data-mcp></div></details>
    <div class="cb-files" data-files></div>
    <label class="cb-mode"><input type="checkbox" data-product><span>${cbIcon('plus')} Añadir producto · no gasta tu límite</span></label>
    <div class="cb-row cb-composer"><label class="cb-round" aria-label="Adjuntar foto">${cbIcon('camera')}<input type="file" accept="image/*" multiple hidden data-file></label>
      <textarea data-text rows="1" maxlength="500" placeholder="Escribí tu mensaje" aria-label="Mensaje"></textarea><button type="button" class="cb-round cb-send" data-send aria-label="Enviar">${cbIcon('send')}</button></div></section>`;
  // La app dibuja en un contenedor temporal y después mueve los nodos: se guardan las referencias ahora
  const refs = {};
  el.querySelectorAll('*').forEach(node => Object.keys(node.dataset).forEach(k => { refs[k] = node; }));
  const $ = s => refs[s], n = v => v.toLocaleString('es-AR');
  const paintUsage = (u, own) => {     // en porcentaje: no hace falta saber qué es un token
    const pct = !u.tokens || u.tokens - u.tokens_used < 200 ? 100 : Math.round(u.tokens_used / u.tokens * 100);
    $('usage').innerHTML = `<strong>Plan ${esc(u.label)}</strong>` + (own
      ? '<span>Uso ilimitado con tu API key</span>'
      : u.tokens ? cbMeter(pct)
      : '<span>Tu plan no incluye uso de IA. Podés conectar tu API key.</span>');
  };
  let own = false;
  const load = async () => {
    try {
      const st = await api('/chat/state', { method: 'POST', body: { key } });
      own = !!(key || st.saved);
      paintUsage(st.usage, own);
      $('prov').hidden = !st.provider; if (st.provider) $('prov').textContent = 'Detectado: ' + st.provider;
      $('model').innerHTML = '<option value="auto">Automático</option>' + st.models.map(m =>
        `<option value="${esc(m.id)}" ${m.locked ? 'disabled' : ''}>${esc(m.model)} · ${esc(m.provider)} ${m.isPaid ? '(Paga)' : '(Gratis)'}${m.locked ? ' 🔒 ' + esc(m.locked) : ''}</option>`).join('');
      $('model').value = model; if (!$('model').value) model = $('model').value = 'auto';
    } catch (err) { toast(err.message); }
  };
  const say = (cls, html) => { const d = document.createElement('div'); d.className = cls; d.innerHTML = html; $('log').appendChild(d); $('log').scrollTop = 1e9; return d; };
  const files = () => { $('files').innerHTML = images.map((s, i) => `<button type="button" data-i="${i}" aria-label="Quitar foto"><img src="${s}" alt=""></button>`).join(''); };
  const send = async () => {
    const message = $('text').value.trim();
    if (busy || (!message && !images.length)) return;
    busy = true; $('send').disabled = true;
    const mine = say('cb-me', esc(message || 'Foto')), wait = say('cb-bot', '<span class="cb-typing" role="status" aria-label="Pensando"><i></i><i></i><i></i></span>');
    try {
      const r = await api('/chat', { method: 'POST', timeout: 120000, body: { message, images, history, model, key, product: $('product').checked } });
      wait.innerHTML = aiFmt(r.reply) + (r.actions || []).map(a => a.studio ? `<button type="button" class="btn btn-sm btn-primary" data-open>${esc(a.text)}</button>` : a.url ? `<a class="btn btn-sm" href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.text)}</a>` : `<div class="pill-stock ${a.ok ? '' : 'pill-off'}">${esc(a.text)}</div>`).join('') +
        `<small>${r.cached ? 'Respuesta guardada · no gasta uso' : esc(r.model)}${r.product ? ' · no gasta tu límite' : ''}</small>`;
      const spec = (r.actions || []).find(a => a.studio), open = wait.querySelector('[data-open]');
      if (spec && open) open.onclick = () => { window.affiDesign = spec.studio; go('estudio'); };
      history = [...history, { role: 'user', content: message || 'Foto' }, { role: 'assistant', content: r.reply.slice(0, 500) }].slice(-4);
      $('text').value = ''; images = []; $('product').checked = false; files(); paintUsage(r.usage, own);
    } catch (err) { wait.textContent = err.message; mine.classList.add('cb-failed'); }
    busy = false; $('send').disabled = false;
  };
  const connect = async save => {
    const raw = $('key').value.trim().replace(/^["']|["']$/g, '');
    const typed = raw && $('pv').value ? `${$('pv').value}|${raw}` : raw;
    try {
      const r = await api('/chat/key', { method: 'POST', body: { key: typed || key, save } });
      toast(`${r.provider}: conexión correcta (${r.models} modelos)`); return typed;
    } catch (err) { toast(err.message); return null; }
  };
  $('toggle').onclick = () => { $('panel').hidden = !$('panel').hidden; };
  $('show').onclick = () => { const i = $('key'); i.type = i.type === 'password' ? 'text' : 'password'; $('show').textContent = i.type === 'password' ? 'Mostrar' : 'Ocultar'; };
  $('key').oninput = () => {
    const p = [['sk-or-', 'OpenRouter'], ['sk-ant-', 'Anthropic'], ['gsk_', 'Groq'], ['AIza', 'Google AI Studio'], ['AQ.', 'Google AI Studio'], ['xai-', 'xAI (Grok)'], ['nvapi-', 'NVIDIA'], ['hf_', 'Hugging Face'], ['fw_', 'Fireworks'], ['csk-', 'Cerebras'], ['sk-', 'OpenAI']].find(x => $('key').value.trim().startsWith(x[0]));
    $('prov').hidden = !p; if (p) $('prov').textContent = 'Detectado: ' + p[1];
  };
  $('test').onclick = () => connect(false);
  $('connect').onclick = async () => {
    const save = $('save').checked, typed = await connect(save);
    if (typed === null) return;
    if (typed) { key = save ? '' : typed; save ? sessionStorage.removeItem(KEY) : sessionStorage.setItem(KEY, typed); }
    $('key').value = ''; model = 'auto'; load();
  };
  $('off').onclick = async () => {
    try { await api('/chat/key', { method: 'DELETE' }); key = ''; sessionStorage.removeItem(KEY); model = 'auto'; toast('Clave desconectada'); load(); }
    catch (err) { toast(err.message); }
  };
  $('model').onchange = () => { model = $('model').value; };
  $('studio').onclick = () => go('estudio');
  const box = $('mcp');
  const mcp = async () => {
    const d = await api('/mcp/connections');
    box.innerHTML = `<p>En Claude o ChatGPT agregá un conector personalizado con esta dirección:</p><div class="cb-row"><input readonly value="${esc(d.url)}" aria-label="Dirección del conector"><button type="button" class="btn btn-sm" data-copy>Copiar</button></div>` +
      d.connections.map(c => `<div class="cb-row"><span>${esc(c.client)}</span><button type="button" class="btn btn-sm" data-off="${c.id}">Desconectar</button></div>`).join('');
  };
  box.parentElement.ontoggle = () => { if (box.parentElement.open) mcp().catch(err => toast(err.message)); };
  box.onclick = async e => {
    const b = e.target.closest('button'); if (!b) return;
    try {
      if (b.dataset.off) { await api(`/mcp/connections/${b.dataset.off}`, { method: 'DELETE' }); await mcp(); }
      else { await navigator.clipboard.writeText(box.querySelector('input').value); toast('Dirección copiada'); }
    } catch (err) { toast(err.message); }
  };
  $('log').onclick = e => { const b = e.target.closest('[data-q]'); if (b) { $('text').value = b.dataset.q; $('text').focus(); } };
  $('send').onclick = send;
  $('text').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && matchMedia('(pointer:fine)').matches) { e.preventDefault(); send(); } };
  $('file').onchange = async e => {
    for (const f of [...e.target.files].filter(AI_IMG_OK).slice(0, 4 - images.length)) {
      try { images.push(await aiPrepareImage(f)); } catch (err) { toast(err.message); }
    }
    e.target.value = ''; files();
  };
  $('files').onclick = e => { const b = e.target.closest('[data-i]'); if (b) { images.splice(+b.dataset.i, 1); files(); } };
  await load();
};
