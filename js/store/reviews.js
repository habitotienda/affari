/* Estrellas y comentarios dentro de la ficha del producto */
const sfRateWord = n => n >= 4.75 ? 'Excelente' : n >= 4 ? 'Muy bueno' : n >= 3 ? 'Bueno' : n >= 2 ? 'Regular' : 'Malo';
const sfStarRow = `<svg viewBox="0 0 24 24"><path d="M12 3.2l2.6 5.4 6 .8-4.4 4.2 1.1 5.9-5.3-2.9-5.3 2.9 1.1-5.9-4.4-4.2 6-.8z"/></svg>`.repeat(5);
const sfStars = n => `<span class="sf-stars" aria-hidden="true">${sfStarRow}<span style="width:${n * 20}%">${sfStarRow}</span></span>`;
const sfRating = p => p.reviews ? `<div class="sf-rate">${sfStars(p.rating)} ${(+p.rating).toFixed(1)} (${p.reviews})</div>` : '';

async function sfReviews(box, p, preview, posted) {
  const req = async (url, body) => {
    let token = null; try { token = localStorage.getItem('affari_token'); } catch {}
    const r = await fetch('/api' + url, { method: body ? 'POST' : 'GET', body: body && JSON.stringify(body),
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: 'Bearer ' + token } : {}) } });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { if (r.status === 401 && token && url.startsWith('/reviews')) localStorage.removeItem('affari_token'); throw new Error(typeof d.detail === 'string' ? d.detail : 'No se pudo completar. Probá de nuevo.'); }
    return d;
  };
  if (preview) { box.innerHTML = ''; return; }
  let list = [], logged = false, mine = {};
  try { list = await req('/reviews/' + p.id); } catch { return; }
  if (posted) box.dispatchEvent(new CustomEvent('sf-rated', { bubbles: true, detail: { id: p.id, reviews: list.length, rating: list.reduce((t, r) => t + r.stars, 0) / list.length } }));
  try { logged = !!localStorage.getItem('affari_token'); } catch {}
  if (logged) try { mine = await req(`/reviews/${p.id}/me`); } catch { logged = false; }
  const field = (name, type, label) => `<input name="${name}" type="${type}" placeholder="${label}" aria-label="${label}" required>`;
  box.innerHTML = `<h3>Opiniones</h3>` + (list.map(r => `<div class="sf-rev">${r.has_photo ? `<img src="/api/reviews/photo/${r.id}" alt="">` : `<span class="sf-ava">${sfEsc((r.name[0] || '?').toUpperCase())}</span>`}
      <div><strong>${sfEsc(r.name)}</strong><div>${sfStars(r.stars)} ${r.stars}: ${sfRateWord(r.stars)}</div><p>${sfEsc(r.comment)}</p></div></div>`).join('') || '<p>Todavía no hay opiniones.</p>')
    + (mine.owner ? '<p>Es tu producto: no podés valorarlo.</p>' : logged ? `<form data-f="rev"><div>Tu puntuación: <b data-v></b></div>
        <div class="sf-pick" data-pick role="slider" tabindex="0" aria-label="Tu puntuación" aria-valuemin="1" aria-valuemax="5">${sfStars(0)}</div><input type="hidden" name="stars">
        <textarea name="comment" maxlength="500" placeholder="Contá qué te pareció" aria-label="Comentario">${sfEsc(mine.comment || '')}</textarea><button>Publicar opinión</button></form>`
    : `<p>Para opinar necesitás una cuenta. <a href="/">Entrar con Google</a></p>
      <form data-f="login">${field('identifier', 'text', 'Email o teléfono')}${field('password', 'password', 'Contraseña')}<button>Entrar</button></form>
      <details><summary>Crear cuenta</summary><form data-f="register">${field('name', 'text', 'Nombre')}${field('email', 'email', 'Email')}${field('phone', 'tel', 'Teléfono')}${field('password', 'password', 'Contraseña (8 o más)')}<button>Crear cuenta</button></form></details>`)
    + '<p role="alert" data-err></p>';
  const fail = e => { box.querySelector('[data-err]').textContent = e.message; };
  const pick = box.querySelector('[data-pick]');
  if (pick) {
    let val = 0;
    const set = n => {
      val = Math.min(5, Math.max(1, n));
      pick.querySelector('.sf-stars > span').style.width = val * 20 + '%';
      pick.setAttribute('aria-valuenow', val); pick.setAttribute('aria-valuetext', `${val} estrellas`);
      box.querySelector('[name=stars]').value = val;
      box.querySelector('[data-v]').textContent = `${val}: ${sfRateWord(val)}`;
    };
    const at = e => { const r = pick.querySelector('.sf-stars').getBoundingClientRect(); set(Math.ceil((e.clientX - r.left) / r.width * 10) / 2); };
    pick.onpointerdown = e => { pick.setPointerCapture(e.pointerId); at(e); };
    pick.onpointermove = e => { if (pick.hasPointerCapture(e.pointerId)) at(e); };
    pick.onkeydown = e => { const d = { ArrowRight: .5, ArrowUp: .5, ArrowLeft: -.5, ArrowDown: -.5 }[e.key]; if (d) { e.preventDefault(); set(val + d); } };
    if (mine.stars) set(mine.stars);
  }
  box.onsubmit = async e => {
    e.preventDefault();
    const kind = e.target.dataset.f, d = Object.fromEntries(new FormData(e.target));
    try {
      if (kind === 'rev' && !+d.stars) throw new Error('Tocá las estrellas para puntuar.');
      if (kind === 'rev') await req('/reviews/' + p.id, { stars: +d.stars, comment: d.comment });
      else localStorage.setItem('affari_token', (await req('/' + kind, d)).token);
      sfReviews(box, p, false, kind === 'rev');
    } catch (err) { fail(err); }
  };
}
