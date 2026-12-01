/* app.js — comportamiento básico del esqueleto. Amplíalo a tu gusto.
 * - Tema claro/oscuro guardado en localStorage['erpTheme'] (la misma clave que
 *   usan las vistas previas imprimibles, así todo el ERP comparte el tema).
 * - Menú desplegable en móvil y cierre de avisos.
 */
(function () {
    'use strict';
    var html = document.documentElement;

    // ── Tema ──
    var botonTema = document.querySelector('[data-fe-tema]');
    function pintarBoton() {
        if (!botonTema) return;
        var oscuro = html.getAttribute('data-theme') === 'dark';
        botonTema.textContent = oscuro ? '☀️' : '🌙';
        botonTema.setAttribute('aria-label', oscuro ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro');
    }
    if (botonTema) {
        botonTema.addEventListener('click', function () {
            var siguiente = html.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            html.setAttribute('data-theme', siguiente);
            try { localStorage.setItem('erpTheme', siguiente); } catch (e) {}
            pintarBoton();
        });
    }
    pintarBoton();

    // ── Menú móvil ──
    var botonMenu = document.querySelector('[data-fe-menu]');
    var nav = document.getElementById('fe-nav');
    if (botonMenu && nav) {
        botonMenu.addEventListener('click', function () {
            var abierto = nav.classList.toggle('abierto');
            botonMenu.setAttribute('aria-expanded', abierto ? 'true' : 'false');
        });
    }

    // ── Avisos ──
    document.querySelectorAll('[data-fe-cerrar]').forEach(function (b) {
        b.addEventListener('click', function () { b.parentElement.remove(); });
    });
})();
