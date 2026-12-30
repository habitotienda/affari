/* Estrellas y comentarios dentro de la ficha del producto */
const sfRateWord = n => n >= 4.75 ? 'Excelente' : n >= 4 ? 'Muy bueno' : n >= 3 ? 'Bueno' : n >= 2 ? 'Regular' : 'Malo';
const sfStars = n => `<span class="sf-stars" style="--v:${n / 5 * 100}%" aria-hidden="true">★★★★★</span>`;
const sfRating = p => p.reviews ? `<div class="sf-rate">${sfStars(p.rating)} ${(+p.rating).toFixed(1)} (${p.reviews})</div>` : '';

async function sfReviews(box, p, preview) {
  const req = async (url, body) => {
    let token = null; try { token = localStorage.getItem('affari_token'); } catch {}
    const r = await fetch('/api' + url, { method: body ? 'POST' : 'GET', body: body && JSON.stringify(body),
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { if (r.status === 401 && token && url.startsWith('/reviews')) localStorage.removeItem('affari_token'); throw new Error(typeof d.detail === 'string' ? d.detail : 'No se pudo completar. Probá de nuevo.'); }
    return d;
  };
  if (preview) { box.innerHTML = ''; return; }
  let list = [], logged = false;
  try { list = await req('/reviews/' + p.id); } catch { return; }
  try { logged = !!localStorage.getItem('affari_token'); } catch {}
  const field = (name, type, label) => `<input name="${name}" type="${type}" placeholder="${label}" aria-label="${label}" required>`;
  box.innerHTML = `<h3>Opiniones</h3>` + (list.map(r => `<div class="sf-rev">${r.has_photo ? `<img src="/api/reviews/photo/${r.id}" alt="">` : `<span class="sf-ava">${sfEsc((r.name[0] || '?').toUpperCase())}</span>`}
      <div><strong>${sfEsc(r.name)}</strong><div>${sfStars(r.stars)} ${r.stars}: ${sfRateWord(r.stars)}</div><p>${sfEsc(r.comment)}</p></div></div>`).join('') || '<p>Todavía no hay opiniones.</p>')
    + (logged ? `<form data-f="rev"><label>Tu puntuación: <b data-v>5: Excelente</b><input name="stars" type="range" min="1" max="5" step="0.5" value="5"></label>
        <textarea name="comment" maxlength="500" placeholder="Contá qué te pareció" aria-label="Comentario"></textarea><button>Publicar opinión</button></form>`
    : `<p>Para opinar necesitás una cuenta. <a href="/">Entrar con Google</a></p>
      <form data-f="login">${field('identifier', 'text', 'Email o teléfono')}${field('password', 'password', 'Contraseña')}<button>Entrar</button></form>
      <details><summary>Crear cuenta</summary><form data-f="register">${field('name', 'text', 'Nombre')}${field('email', 'email', 'Email')}${field('phone', 'tel', 'Teléfono')}${field('password', 'password', 'Contraseña (8 o más)')}<button>Crear cuenta</button></form></details>`)
    + (logged ? '<label class="sf-photo">Cambiar mi foto de perfil <input type="file" accept="image/*" data-photo></label>' : '') + '<p role="alert" data-err></p>';
  const fail = e => { box.querySelector('[data-err]').textContent = e.message; };
  box.oninput = e => { if (e.target.name === 'stars') box.querySelector('[data-v]').textContent = `${e.target.value}: ${sfRateWord(+e.target.value)}`; };
  box.onsubmit = async e => {
    e.preventDefault();
    const kind = e.target.dataset.f, d = Object.fromEntries(new FormData(e.target));
    try {
      if (kind === 'rev') await req('/reviews/' + p.id, { stars: +d.stars, comment: d.comment });
      else localStorage.setItem('affari_token', (await req('/' + kind, d)).token);
      sfReviews(box, p);
    } catch (err) { fail(err); }
  };
  const photo = box.querySelector('[data-photo]');
  if (photo) photo.onchange = async () => {
    try {
      const img = await createImageBitmap(photo.files[0]), cv = document.createElement('canvas'), s = Math.min(img.width, img.height);
      cv.width = cv.height = 160; cv.getContext('2d').drawImage(img, (img.width - s) / 2, (img.height - s) / 2, s, s, 0, 0, 160, 160);
      const r = await fetch('/api/me/photo', { method: 'PUT', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + localStorage.getItem('affari_token') }, body: JSON.stringify({ photo: cv.toDataURL('image/jpeg', .85) }) });
      if (!r.ok) throw new Error('No se pudo guardar la foto.');
      sfReviews(box, p);
    } catch (err) { fail(err); }
  };
}
