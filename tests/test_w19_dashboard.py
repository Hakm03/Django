"""Suite de pruebas W19 — Dashboard, KPIs, métricas compartidas y caché.

Los tests usan LocMemCache (core/settings.py la activa al correr tests),
así no hace falta Redis.

Ejecutar con:
    python manage.py test tests.test_w19_dashboard --verbosity=2
"""
from datetime import timedelta
from io import StringIO
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from configuracion.models import ConfiguracionERP
from productos.models import Categoria, Producto
from reportes.views import CACHE_KEY_DASHBOARD, _calcular_kpis
from ventas import metricas
from ventas.models import DetalleVenta, Pedido, Venta

URL = 'reportes:inicio'
_n = 0


def _usuario(con_permiso=True, nombre='gerente'):
    user = User.objects.create_user(nombre, password='pass')
    if con_permiso:
        user.user_permissions.add(Permission.objects.get(
            codename='view_pedido', content_type__app_label='ventas'))
    return user


class DatosBase(TestCase):
    """Catálogo mínimo: 2 categorías, 2 productos y un cliente."""

    def setUp(self):
        cache.clear()
        ConfiguracionERP.get_instance()
        self.cat_a = Categoria.objects.create(nombre='Bebidas')
        self.cat_b = Categoria.objects.create(nombre='Tazas')
        self.cafe = Producto.objects.create(
            nombre='Café', precio=Decimal('100.00'), stock=50, categoria=self.cat_a)
        self.taza = Producto.objects.create(
            nombre='Taza', precio=Decimal('50.00'), stock=2, categoria=self.cat_b)
        self.cli = Cliente.objects.create(nombre='Ana', correo='ana@test.com')

    def _pedido(self, estado, total, items=None, dias_atras=0):
        global _n
        _n += 1
        pedido = Pedido.objects.create(
            numero_pedido=f'PED-W19-{_n:04d}', cliente=self.cli, estado=estado,
            total_pagado=Decimal(total), items_snapshot=items or [])
        if dias_atras:
            Pedido.objects.filter(pk=pedido.pk).update(
                fecha_pedido=timezone.now() - timedelta(days=dias_atras))
        return pedido

    def _venta(self, producto, cantidad, dias_atras=0):
        venta = Venta.objects.create(cliente=self.cli)
        DetalleVenta.objects.create(venta=venta, producto=producto,
                                    cantidad=cantidad,
                                    precio_unitario=producto.precio)
        if dias_atras:
            Venta.objects.filter(pk=venta.pk).update(
                fecha=timezone.now() - timedelta(days=dias_atras))
        return venta

    def _item(self, producto, cantidad):
        return {'producto_id': producto.pk, 'nombre': producto.nombre,
                'cantidad': cantidad, 'precio': str(producto.precio)}


# ── Acceso ───────────────────────────────────────────────────────────────

class DashboardAccesoTest(DatosBase):

    def test_sin_sesion_redirige_a_login(self):
        r = self.client.get(reverse(URL))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_usuario_sin_permiso_recibe_403(self):
        """Cualquiera puede registrarse: iniciar sesión no basta para ver dinero."""
        self.client.force_login(_usuario(con_permiso=False, nombre='curioso'))
        self.assertEqual(self.client.get(reverse(URL)).status_code, 403)

    def test_con_permiso_devuelve_200_y_template(self):
        self.client.force_login(_usuario())
        r = self.client.get(reverse(URL))
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, 'reportes/dashboard.html')

    def test_grupo_gerente_puede_entrar(self):
        from django.core.management import call_command
        call_command('crear_grupos', stdout=StringIO())
        from django.contrib.auth.models import Group
        user = User.objects.create_user('jefa', password='pass')
        user.groups.add(Group.objects.get(name='Gerente'))
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse(URL)).status_code, 200)

    def test_grupo_vendedor_no_ve_el_dinero(self):
        from django.core.management import call_command
        call_command('crear_grupos', stdout=StringIO())
        from django.contrib.auth.models import Group
        user = User.objects.create_user('vende', password='pass')
        user.groups.add(Group.objects.get(name='Vendedor'))
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse(URL)).status_code, 403)


# ── KPIs ─────────────────────────────────────────────────────────────────

class CalcularKPIsTest(DatosBase):

    def test_incluye_los_5_kpis_y_3_datasets(self):
        kpis = _calcular_kpis()
        for clave in ('ventas_dia_total', 'clientes_nuevos', 'stock_critico',
                      'pedidos_pendientes', 'revenue_mensual',
                      'chart_dias', 'chart_productos', 'chart_categorias'):
            self.assertIn(clave, kpis)

    def test_sin_ventas_todo_en_cero(self):
        kpis = _calcular_kpis()
        self.assertEqual(kpis['ventas_dia_total'], '0.00')
        self.assertEqual(kpis['revenue_mensual'], '0.00')
        self.assertEqual(kpis['chart_productos']['labels'], [])

    def test_ventas_de_hoy_suman_tienda_cobrada_e_internas(self):
        self._pedido('pagado', '200.00')
        self._pedido('enviado', '300.00')        # enviado = ya cobrado
        self._pedido('entregado', '10.00')
        self._venta(self.cafe, 2)                # 200.00 interna
        self.assertEqual(_calcular_kpis()['ventas_dia_total'], '710.00')

    def test_pendientes_y_cancelados_no_suman_dinero(self):
        self._pedido('pendiente', '999.00')
        self._pedido('cancelado', '888.00')
        kpis = _calcular_kpis()
        self.assertEqual(kpis['ventas_dia_total'], '0.00')
        self.assertEqual(kpis['pedidos_pendientes'], 1)

    def test_ventas_de_ayer_no_cuentan_como_hoy(self):
        self._pedido('pagado', '500.00', dias_atras=1)
        self._venta(self.cafe, 1, dias_atras=1)
        self.assertEqual(_calcular_kpis()['ventas_dia_total'], '0.00')

    def test_stock_critico_cuenta_solo_activos_bajo_umbral(self):
        Producto.objects.create(nombre='Inactivo', precio=Decimal('1.00'),
                                stock=0, activo=False, categoria=self.cat_a)
        self.assertEqual(_calcular_kpis()['stock_critico'], 1)   # solo Taza

    def test_clientes_nuevos_hoy(self):
        Cliente.objects.create(nombre='Beto', correo='beto@test.com')
        self.assertEqual(_calcular_kpis()['clientes_nuevos'], 2)

    def test_top_incluye_compras_de_la_tienda(self):
        """El checkout crea Pedido (no Venta): su snapshot debe contar."""
        self._pedido('pagado', '500.00', items=[self._item(self.taza, 10)])
        self._venta(self.cafe, 1)
        top = _calcular_kpis()['chart_productos']
        self.assertEqual(top['labels'], ['Taza', 'Café'])
        self.assertEqual(top['data'], [500.0, 100.0])

    def test_categorias_incluyen_tienda_y_productos_borrados(self):
        self._pedido('pagado', '150.00', items=[
            self._item(self.taza, 1),
            {'producto_id': 99999, 'nombre': 'Ya no existe',
             'cantidad': 1, 'precio': '100.00'},
        ])
        cats = _calcular_kpis()['chart_categorias']
        self.assertEqual(dict(zip(cats['labels'], cats['data'])),
                         {'Sin categoría': 100.0, 'Tazas': 50.0})

    def test_grafica_tiene_7_dias_y_hoy_al_final(self):
        self._pedido('pagado', '120.00')
        self._pedido('pagado', '80.00', dias_atras=3)
        dias = _calcular_kpis()['chart_dias']
        self.assertEqual(len(dias['labels']), 7)
        self.assertEqual(dias['labels'][-1], timezone.localdate().strftime('%d/%m'))
        self.assertEqual(dias['data'][-1], 120.0)
        self.assertEqual(dias['data'][-4], 80.0)
        self.assertEqual(sum(dias['data']), 200.0)

    def test_datos_son_serializables_a_json(self):
        import json
        self._pedido('pagado', '10.00', items=[self._item(self.taza, 1)])
        json.dumps(_calcular_kpis())   # no debe lanzar TypeError (Decimal)

    def test_snapshot_corrupto_no_rompe_el_dashboard(self):
        self._pedido('pagado', '10.00', items=[
            {'producto_id': self.taza.pk, 'nombre': 'Taza',
             'cantidad': 'x', 'precio': 'abc'}])
        self.assertIn('Taza', _calcular_kpis()['chart_productos']['labels'])


class MetricasCompartidasTest(DatosBase):
    """El dashboard y el correo diario de W18 deben dar la misma cifra."""

    @override_settings(ADMIN_EMAIL='')
    def test_dashboard_cuadra_con_reporte_diario(self):
        from ventas.tasks import reporte_ventas_diario
        self._pedido('pagado', '200.00', items=[self._item(self.cafe, 2)])
        self._pedido('pendiente', '50.00')
        self._venta(self.taza, 3)
        reporte = reporte_ventas_diario.apply().get()
        self.assertEqual(reporte['total_facturado'],
                         _calcular_kpis()['ventas_dia_total'])

    def test_monto_vendido_del_mes_incluye_dias_anteriores(self):
        hoy = timezone.localdate()
        self._pedido('pagado', '100.00')
        self._pedido('pagado', '40.00', dias_atras=40)   # fuera del mes
        self.assertEqual(metricas.monto_vendido(hoy.replace(day=1), hoy),
                         Decimal('100.00'))


# ── Template ─────────────────────────────────────────────────────────────

class DashboardTemplateTest(DatosBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(_usuario())

    def test_muestra_kpis_y_lienzos(self):
        self._pedido('pagado', '350.00', items=[self._item(self.cafe, 1)])
        r = self.client.get(reverse(URL))
        self.assertContains(r, '$350.00', count=2)       # hoy y mes
        self.assertContains(r, 'id="chartVentasDias"')
        self.assertContains(r, 'id="chartTopProductos"')
        self.assertContains(r, 'id="datos-dias"')

    def test_sin_ventas_muestra_aviso_en_vez_de_grafica_vacia(self):
        r = self.client.get(reverse(URL))
        self.assertNotContains(r, 'id="chartTopProductos"')
        self.assertContains(r, 'Aún no hay ventas en este periodo')

    def test_nombre_malicioso_se_escapa(self):
        """json_script evita que un nombre cierre el <script> e inyecte código."""
        malo = Producto.objects.create(
            nombre='</script><script>alert(1)</script>',
            precio=Decimal('10.00'), stock=10, categoria=self.cat_a)
        self._venta(malo, 1)
        r = self.client.get(reverse(URL))
        self.assertNotContains(r, '<script>alert(1)</script>')

    def test_stock_critico_marca_alerta(self):
        r = self.client.get(reverse(URL))
        self.assertContains(r, 'kpi-tile alerta')


# ── Caché ────────────────────────────────────────────────────────────────

class CacheDashboardTest(DatosBase):

    def setUp(self):
        super().setUp()
        self.client.force_login(_usuario())

    def test_dos_visitas_calculan_una_sola_vez(self):
        with patch('reportes.views._calcular_kpis',
                   wraps=_calcular_kpis) as calc:
            self.client.get(reverse(URL))
            self.client.get(reverse(URL))
        self.assertEqual(calc.call_count, 1)

    def test_segunda_visita_no_consulta_la_bd_para_kpis(self):
        self.client.get(reverse(URL))
        with patch('ventas.metricas.monto_vendido') as monto:
            self.client.get(reverse(URL))
        monto.assert_not_called()

    def test_venta_nueva_invalida_el_cache(self):
        self.client.get(reverse(URL))
        self.assertIsNotNone(cache.get(CACHE_KEY_DASHBOARD))
        self._venta(self.cafe, 1)
        self.assertIsNone(cache.get(CACHE_KEY_DASHBOARD))
        r = self.client.get(reverse(URL))
        self.assertEqual(r.context['ventas_dia_total'], '100.00')

    @override_settings(STRIPE_WEBHOOK_SECRET='whsec_test')
    @patch('catalogo.webhook_views.enviar_confirmacion_pedido.delay')
    @patch('catalogo.webhook_views.stripe.Webhook.construct_event')
    def test_pago_por_webhook_invalida_el_cache(self, construct, _delay):
        """El webhook usa update() (sin señales): invalida a mano."""
        from catalogo.checkout_utils import a_centavos
        pedido = self._pedido('pendiente', '100.00',
                              items=[self._item(self.cafe, 1)])
        self.client.get(reverse(URL))
        self.assertIsNotNone(cache.get(CACHE_KEY_DASHBOARD))
        construct.return_value = {
            'type': 'payment_intent.succeeded',
            'data': {'object': {
                'id': 'pi_w19', 'amount': a_centavos(Decimal('100.00')),
                'currency': 'mxn', 'status': 'succeeded',
                'metadata': {'pedido_id': str(pedido.pk)}}}}
        self.client.post(reverse('catalogo:webhook'), data=b'{}',
                         content_type='application/json',
                         HTTP_STRIPE_SIGNATURE='t=1,v1=ok')
        self.assertIsNone(cache.get(CACHE_KEY_DASHBOARD))

    def test_redis_caido_al_invalidar_no_rompe_la_venta(self):
        with patch('django.core.cache.cache.delete',
                   side_effect=ConnectionError('redis caído')):
            with self.assertLogs('reportes.signals', level='WARNING'):
                self._venta(self.cafe, 1)
        self.assertEqual(Venta.objects.count(), 1)
