"""Suite W23 — Presupuesto de consultas SQL por vista.

Dos reglas por vista crítica:
  1. Tope absoluto: no más de N consultas (medido en W23, ver
     docs/plain/auditoria_rendimiento_w23.md).
  2. Sin N+1: el número de consultas NO crece al pasar de 1 a 15 registros.

La segunda es la importante: un N+1 no se nota con 3 filas en desarrollo,
pero con 500 ventas en producción la página tarda segundos.

Ejecutar con:
    python manage.py test tests.test_w23_rendimiento --verbosity=2
"""
from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from tests.factories import PedidoFactory, ProductoFactory, VentaConDetallesFactory

# vista → (url o función que la arma, tope de consultas medido + margen)
PRESUPUESTO = {
    'productos lista':       (lambda d: reverse('productos:lista'), 6),
    'productos historial':   (lambda d: reverse('productos:historico', args=[d['producto'].pk]), 10),
    'clientes lista':        (lambda d: reverse('clientes:lista'), 6),
    'ventas lista':          (lambda d: reverse('ventas:lista'), 7),
    'ventas detalle':        (lambda d: reverse('ventas:detalle', args=[d['venta'].pk]), 7),
    'reporte internas':      (lambda d: reverse('reportes:reporte_ventas') + '?canal=internas', 11),
    'reporte tienda':        (lambda d: reverse('reportes:reporte_ventas') + '?canal=online', 10),
    'vista previa reporte':  (lambda d: reverse('reportes:vista_previa') + '?canal=online', 10),
    'exportar excel':        (lambda d: reverse('reportes:exportar') + '?canal=internas&formato=excel', 9),
    'historial pedido':      (lambda d: reverse('reportes:historial_pedido', args=[d['pedido'].pk]), 7),
    'dashboard':             (lambda d: reverse('reportes:inicio'), 18),
    'catalogo':              (lambda d: reverse('catalogo:catalogo'), 7),
    'admin productos':       (lambda d: '/admin/productos/producto/', 13),
    'admin ventas':          (lambda d: '/admin/ventas/venta/', 13),
    'admin pedidos':         (lambda d: '/admin/ventas/pedido/', 10),
    'api ventas':            (lambda d: '/api/ventas/', 8),
}


class PresupuestoConsultasTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser('root', 'root@test.com', 'x')
        self.client.force_login(self.admin)

    def _crear(self, n):
        datos = {}
        for _ in range(n):
            datos['producto'] = ProductoFactory()
            datos['venta'] = VentaConDetallesFactory(detalles=2)
            datos['pedido'] = PedidoFactory(producto=datos['producto'], estado='pagado',
                                            cliente=datos['venta'].cliente)
            PedidoFactory(producto=datos['producto'], estado='pendiente')
            datos['producto'].precio += 1
            datos['producto'].save()           # deja historial
        return datos

    def _contar(self, url) -> int:
        cache.clear()                          # el dashboard no debe salir de la caché
        with CaptureQueriesContext(connection) as consultas:
            r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        return len(consultas)

    def test_ninguna_vista_crece_con_los_registros(self):
        pocos = self._crear(1)
        antes = {k: self._contar(f(pocos)) for k, (f, _t) in PRESUPUESTO.items()}
        muchos = self._crear(14)
        for vista, (armar, tope) in PRESUPUESTO.items():
            despues = self._contar(armar(muchos))
            with self.subTest(vista=vista):
                self.assertLessEqual(despues, tope,
                                     f'{vista}: {despues} consultas (tope {tope})')
                # +1 de tolerancia: paginación o una consulta condicional extra
                self.assertLessEqual(despues, antes[vista] + 1,
                                     f'{vista}: {antes[vista]} → {despues} (¿N+1?)')

    def test_lista_de_ventas_calcula_totales_sin_consultas_extra(self):
        self._crear(10)
        url = reverse('ventas:lista')
        cache.clear()
        with self.assertNumQueries(5):
            # sesión + usuario + conteo (paginación) + ventas con cliente
            # + líneas precargadas (superusuario: sin consulta de permisos)
            r = self.client.get(url)
        self.assertEqual(len(r.context['ventas']), 10)

    def test_generar_excel_no_consulta_por_fila(self):
        from reportes import exports
        self._crear(12)
        _f, qs = exports.queryset_reporte('internas', {})
        with CaptureQueriesContext(connection) as consultas:
            exports.generar_excel('internas', qs)
        self.assertLessEqual(len(consultas), 5)   # ventas + líneas + productos + total


class DebugToolbarApagadaTest(TestCase):
    """La toolbar jamás debe correr en tests ni en producción."""

    def test_no_activa_en_tests(self):
        from django.conf import settings
        self.assertFalse(settings.DEBUG_TOOLBAR_ACTIVA)
        self.assertNotIn('debug_toolbar', settings.INSTALLED_APPS)
        self.assertFalse(any('debug_toolbar' in m for m in settings.MIDDLEWARE))
        self.assertEqual(self.client.get('/__debug__/render_panel/').status_code, 404)
