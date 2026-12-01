"""Suite W22 — Tests de integración de punta a punta.

Cada test recorre un flujo completo atravesando varios módulos (tienda,
Stripe, webhook, Celery, correo, historial, dashboard, reportes, permisos)
y verifica el RESULTADO real en cada paso, no solo que "no truene".

Stripe nunca se llama de verdad: PaymentIntent.create y la verificación
de firma del webhook se simulan con mock.

Ejecutar con:
    python manage.py test tests.test_w22_integracion --verbosity=2
"""
import io
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.contrib.auth.models import Group, User
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from catalogo.checkout_utils import a_centavos
from configuracion.models import ConfiguracionERP
from ventas.models import Pedido, Venta

from tests.factories import (ClienteFactory, PedidoFactory, ProductoFactory,
                             VentaConDetallesFactory)

CONFIG = dict(
    EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
    CELERY_TASK_ALWAYS_EAGER=True,
    CELERY_TASK_EAGER_PROPAGATES=True,
    STRIPE_SECRET_KEY='sk_test_fake',
    STRIPE_PUBLISHABLE_KEY='pk_test_fake',
    STRIPE_WEBHOOK_SECRET='whsec_test',
)
CONSTRUCT = 'catalogo.webhook_views.stripe.Webhook.construct_event'


def _en_grupo(nombre_usuario, grupo, **extra):
    user = User.objects.create_user(nombre_usuario, password='pass', **extra)
    user.groups.add(Group.objects.get(name=grupo))
    return user


@override_settings(**CONFIG)
class Base(TestCase):

    def setUp(self):
        cache.clear()
        ConfiguracionERP.get_instance()
        call_command('crear_grupos', stdout=io.StringIO())
        self.gerente = _en_grupo('gerente', 'Gerente', email='gerente@test.com')

    def _webhook(self, tipo, pedido, monto=None):
        evento = {'type': tipo, 'data': {'object': {
            'id': 'pi_test',
            'amount': a_centavos(pedido.total_pagado) if monto is None else monto,
            'metadata': {'pedido_id': str(pedido.pk)},
        }}}
        with patch(CONSTRUCT, return_value=evento):
            return self.client.post(reverse('catalogo:webhook'), data=b'{}',
                                    content_type='application/json',
                                    HTTP_STRIPE_SIGNATURE='t=1,v1=firma')

    def _como(self, user):
        self.client.force_login(user)


# ── Flujo 1: compra en la tienda, de punta a punta ───────────────────────

class FlujoCompraTiendaTest(Base):
    """carrito → checkout → pendiente aparte → webhook → pagado → stock,
    recibo, historial, dashboard y reporte coinciden."""

    def setUp(self):
        super().setUp()
        self.prod = ProductoFactory(nombre='Café de Olla', precio=Decimal('100.00'),
                                    stock=10)
        self.comprador = User.objects.create_user(
            'comprador', password='pass', email='comprador@test.com')

    @patch('catalogo.views.stripe.PaymentIntent.create')
    def test_compra_completa(self, mock_pi):
        mock_pi.return_value = MagicMock(id='pi_test', client_secret='secret')

        # 1. El cliente agrega 2 unidades y paga
        self._como(self.comprador)
        self.client.post(reverse('catalogo:agregar', args=[self.prod.pk]),
                         {'cantidad': 2})
        self.assertEqual(self.client.session['carrito'][str(self.prod.pk)]['cantidad'], 2)
        r = self.client.post(reverse('catalogo:checkout'))
        self.assertEqual(r.status_code, 200)
        pedido = Pedido.objects.get()
        self.assertEqual(pedido.estado, 'pendiente')
        self.assertEqual(pedido.total_pagado, Decimal('232.00'))   # 200 + IVA 16 %
        self.assertEqual(mock_pi.call_args.kwargs['amount'], 23200)

        # 2. Mientras Stripe no confirma: va APARTE y no cuenta como venta
        self._como(self.gerente)
        r = self.client.get(reverse('reportes:reporte_ventas'), {'canal': 'online'})
        self.assertEqual(r.context['monto_total'], '0.00')
        self.assertEqual(r.context['pendientes']['cantidad'], 1)
        r = self.client.get(reverse('reportes:inicio'))
        self.assertEqual(r.context['pedidos_pendientes'], 1)
        self.assertEqual(r.context['ventas_dia_total'], '0.00')
        self.assertEqual(len(mail.outbox), 0)            # aún sin recibo

        # 3. Stripe confirma el pago
        self.assertEqual(self._webhook('payment_intent.succeeded', pedido).status_code, 200)
        pedido.refresh_from_db()
        self.prod.refresh_from_db()
        self.assertEqual(pedido.estado, 'pagado')
        self.assertEqual(self.prod.stock, 8)
        self.assertTrue(pedido.correo_enviado)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['comprador@test.com'])
        self.assertIn(pedido.numero_pedido, mail.outbox[0].subject + mail.outbox[0].body)
        historial = pedido.history.first()
        self.assertEqual(historial.history_change_reason, 'Stripe: pago confirmado')

        # 4. Dashboard (caché invalidada por el webhook) y reporte coinciden
        r = self.client.get(reverse('reportes:inicio'))
        self.assertEqual(r.context['ventas_dia_total'], '232.00')
        self.assertEqual(r.context['pedidos_pendientes'], 0)
        r = self.client.get(reverse('reportes:reporte_ventas'), {'canal': 'online'})
        self.assertEqual(r.context['monto_total'], '232.00')
        self.assertIsNone(r.context['pendientes'])

        # 5. Stripe reenvía el evento: nada se duplica
        self._webhook('payment_intent.succeeded', pedido)
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.stock, 8)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(pedido.history.count(), 2)

    def test_monto_distinto_no_marca_pagado(self):
        pedido = PedidoFactory(producto=self.prod, cantidad=1)
        self._webhook('payment_intent.succeeded', pedido, monto=1)
        pedido.refresh_from_db()
        self.prod.refresh_from_db()
        self.assertEqual(pedido.estado, 'pendiente')
        self.assertEqual(self.prod.stock, 10)
        self.assertEqual(len(mail.outbox), 0)

    def test_pago_rechazado(self):
        pedido = PedidoFactory(producto=self.prod, cantidad=3)
        self._webhook('payment_intent.payment_failed', pedido)
        pedido.refresh_from_db()
        self.prod.refresh_from_db()
        self.assertEqual(pedido.estado, 'cancelado')
        self.assertEqual(self.prod.stock, 10)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(pedido.history.first().history_change_reason,
                         'Stripe: pago rechazado')
        # Cancelado: fuera del total cobrado, visible con "Todos"
        self._como(self.gerente)
        r = self.client.get(reverse('reportes:reporte_ventas'),
                            {'canal': 'online', 'estado': 'todos'})
        resumen = r.context['resumen']
        self.assertEqual(resumen['cancelado'], pedido.total_pagado)
        self.assertEqual(resumen['cobrado'], Decimal('0'))
        self.assertEqual(resumen['etiqueta'], 'Cancelado')   # nunca "cobrado"
        r = self.client.get(reverse('reportes:reporte_ventas'), {'canal': 'online'})
        self.assertEqual(r.context['monto_total'], '0.00')    # vista por defecto


# ── Flujo 2: venta interna → reportes → exportación ──────────────────────

class FlujoVentaInternaTest(Base):

    def setUp(self):
        super().setUp()
        self.vendedor = _en_grupo('vendedor', 'Vendedor')
        self.cliente = ClienteFactory(nombre='Ferretería López')
        self.prod = ProductoFactory(nombre='Martillo', precio=Decimal('150.00'), stock=20)

    def test_vendedor_registra_y_gerente_reporta(self):
        # 1. El vendedor registra la venta desde la web
        self._como(self.vendedor)
        r = self.client.post(reverse('ventas:crear'), {
            'cliente': self.cliente.pk, 'producto': self.prod.pk,
            'cantidad': 3, 'precio_unitario': '150.00'})
        venta = Venta.objects.get()
        self.assertRedirects(r, reverse('ventas:detalle', args=[venta.pk]))
        self.assertEqual(venta.total, Decimal('450.00'))
        # …pero no puede ver los reportes del negocio
        self.assertEqual(self.client.get(reverse('reportes:inicio')).status_code, 403)

        # 2. El gerente la ve en el dashboard y en el reporte filtrado
        VentaConDetallesFactory()                       # otra venta, otro cliente
        self._como(self.gerente)
        r = self.client.get(reverse('reportes:reporte_ventas'),
                            {'canal': 'internas', 'cliente': self.cliente.pk})
        self.assertEqual(r.context['total_filtrado'], 1)
        self.assertEqual(r.context['monto_total'], '450.00')

        # 3. Exporta a Excel solo ese cliente: 1 fila de datos + TOTAL
        from openpyxl import load_workbook
        r = self.client.get(reverse('reportes:exportar'), {
            'canal': 'internas', 'formato': 'excel', 'cliente': self.cliente.pk})
        hoja = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual(hoja.cell(row=2, column=3).value, 'Ferretería López')
        self.assertEqual(hoja.cell(row=3, column=5).value, 'TOTAL')
        self.assertEqual(hoja.cell(row=3, column=6).value, 450)

    def test_cambio_de_precio_no_altera_ventas_pasadas(self):
        venta = VentaConDetallesFactory(detalles=1, detalles__producto=self.prod,
                                        detalles__cantidad=2)
        almacen = _en_grupo('almacen', 'Almacén')
        self._como(almacen)
        self.client.post(reverse('productos:editar', args=[self.prod.pk]), {
            'nombre': 'Martillo', 'precio': '199.00', 'stock': 20,
            'categoria': self.prod.categoria.pk, 'activo': 'on'})
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.precio, Decimal('199.00'))
        # La venta conserva el precio de cuando se hizo (D-06)
        self.assertEqual(venta.total, Decimal('300.00'))
        # Y el historial registra quién lo cambió
        r = self.client.get(reverse('productos:historico', args=[self.prod.pk]))
        cambio = r.context['registros'][0]
        self.assertEqual(cambio['usuario'], 'almacen')
        self.assertEqual(cambio['precio']['nuevo'], Decimal('199.00'))


# ── Flujo 3: reporte por correo ──────────────────────────────────────────

class FlujoReportePorCorreoTest(Base):

    def test_gerente_envia_reporte_al_contador(self):
        prod = ProductoFactory(precio=Decimal('80.00'))
        PedidoFactory(producto=prod, cantidad=2, estado='pagado')
        PedidoFactory(producto=prod, cantidad=1, estado='pendiente')
        self._como(self.gerente)
        r = self.client.post(reverse('reportes:enviar_correo'), {
            'canal': 'online', 'destinatarios': 'contador@despacho.mx',
            'formato': 'csv', 'mensaje': 'Cierre del día', 'origen': 'vista_previa'})
        self.assertIn(reverse('reportes:vista_previa'), r['Location'])
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ['contador@despacho.mx'])
        self.assertEqual(correo.reply_to, ['gerente@test.com'])
        nombre, contenido, _tipo = correo.attachments[0]
        texto = contenido.decode('utf-8') if isinstance(contenido, bytes) else contenido
        self.assertTrue(nombre.endswith('.csv'))
        self.assertIn('Total cobrado,160.00', texto)   # el pendiente NO suma


# ── Flujo 4: una cuenta nueva de la tienda no ve nada interno ────────────

class FlujoCuentaClienteTest(Base):

    def test_cliente_registrado_solo_usa_la_tienda(self):
        r = self.client.post(reverse('account_signup'), {
            'username': 'nuevo', 'email': 'nuevo@test.com',
            'password1': 'ClaveSegura#2026', 'password2': 'ClaveSegura#2026'})
        self.assertEqual(r.status_code, 302)
        user = User.objects.get(username='nuevo')
        self.assertFalse(user.groups.exists())
        self.assertEqual(self.client.get(reverse('catalogo:catalogo')).status_code, 200)
        for url in (reverse('reportes:inicio'), reverse('clientes:lista'),
                    reverse('ventas:lista'), reverse('productos:crear')):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
        self.assertEqual(self.client.get('/api/clientes/').status_code, 403)
