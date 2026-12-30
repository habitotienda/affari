/* Aviso de logo nuevo. La web no puede saber qué ícono tiene la app instalada, así que se muestra
   al abrir la app instalada hasta que la persona toca «Ya lo cambié» (o la instala de nuevo). */
(() => {
  const KEY = 'affariIconV', VER = '2';
  const get = s => { try { return s.getItem(KEY); } catch { return null; } };
  const set = s => { try { s.setItem(KEY, VER); } catch {} };
  window.addEventListener('appinstalled', () => set(localStorage));        // instalada ahora = ya trae el logo nuevo
  const installed = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
  if (!installed || get(localStorage) === VER || get(sessionStorage) === VER) return;

  const show = () => {
    const d = document.createElement('div');
    d.className = 'iu'; d.setAttribute('role', 'dialog'); d.setAttribute('aria-labelledby', 'iu-t');
    d.innerHTML = `<div class="iu-top">
        <img src="/assets/icons/icon-old.svg" alt="Logo anterior"><span aria-hidden="true">→</span><img src="/assets/icons/icon-192.png?v=2" alt="Logo nuevo">
        <div><h2 id="iu-t">¡Logo nuevo!</h2><p>Reinstalá la app para verlo.</p></div>
      </div>
      <div class="iu-btns"><button type="button" class="iu-later">Más tarde</button><button type="button" class="iu-ok">Ya lo cambié</button></div>`;
    document.body.appendChild(d);
    d.querySelector('.iu-ok').onclick = () => { set(localStorage); d.remove(); };
    d.querySelector('.iu-later').onclick = () => { set(sessionStorage); d.remove(); };
  };
  document.readyState === 'complete' ? show() : window.addEventListener('load', show);
})();
