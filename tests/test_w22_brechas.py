"""Suite W22 — Tests dirigidos a las brechas reales de cobertura.

Salieron de la primera corrida de `coverage report` (docs/plain/
cobertura_analisis_w22.md): casos de error y bordes que ningún test
ejercía. Cada uno protege una regla de negocio, no solo una línea.

Ejecutar con:
    python manage.py test tests.test_w22_brechas --verbosity=2
"""
import tempfile
from decimal import Decimal
from unittest.mock import patch

import stripe
from django.contrib.auth.models import User
from django.core import mail
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from catalogo.checkout_utils import validar_carrito
from catalogo.context_processors import carrito_info
from reportes.models import ExportacionReporte

from tests.factories import PedidoFactory, ProductoFactory
from tests.permisos import usuario_gerente

CONSTRUCT = 'catalogo.webhook_views.stripe.Webhook.construct_event'


class ValidarCarritoTest(TestCase):
    """Nunca se cobra un carrito desactualizado en silencio."""

    def _linea(self, prod, cantidad, precio=None):
        return {'nombre': prod.nombre, 'cantidad': cantidad,
                'precio': str(precio if precio is not None else prod.precio)}

    def test_quita_invalidos_inactivos_y_agotados(self):
        inactivo = ProductoFactory(activo=False)
        agotado = ProductoFactory(stock=0)
        carrito = {'abc': {'cantidad': 1}, '999999': {'nombre': 'Fantasma', 'cantidad': 1},
                   str(inactivo.pk): self._linea(inactivo, 1),
                   str(agotado.pk): self._linea(agotado, 1)}
        limpio, avisos = validar_carrito(carrito)
        self.assertEqual(limpio, {})
        self.assertEqual(len(avisos), 4)

    def test_ajusta_cantidad_al_stock_y_refresca_precio(self):
        prod = ProductoFactory(stock=3, precio=Decimal('120.00'))
        limpio, avisos = validar_carrito({str(prod.pk): self._linea(prod, 10, '99.00')})
        self.assertEqual(limpio[str(prod.pk)]['cantidad'], 3)
        self.assertEqual(Decimal(limpio[str(prod.pk)]['precio']), Decimal('120.00'))
        self.assertTrue(avisos)

    def test_carrito_correcto_sin_avisos(self):
        prod = ProductoFactory(stock=5)
        limpio, avisos = validar_carrito({str(prod.pk): self._linea(prod, 2)})
        self.assertEqual(avisos, [])
        self.assertEqual(limpio[str(prod.pk)]['cantidad'], 2)

    def test_contador_tolera_sesion_corrupta(self):
        request = RequestFactory().get('/')
        request.session = {'carrito': {'1': {'cantidad': 'muchos'}}}
        self.assertEqual(carrito_info(request)['carrito_total_items'], 0)


@override_settings(STRIPE_WEBHOOK_SECRET='whsec_test',
                   CELERY_TASK_ALWAYS_EAGER=True,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class WebhookBordesTest(TestCase):

    def _post(self):
        return self.client.post(reverse('catalogo:webhook'), data=b'{}',
                                content_type='application/json',
                                HTTP_STRIPE_SIGNATURE='t=1,v1=x')

    def _evento(self, objeto, tipo='payment_intent.succeeded'):
        return {'type': tipo, 'data': {'object': objeto}}

    @override_settings(STRIPE_WEBHOOK_SECRET='')
    def test_sin_secreto_500(self):
        self.assertEqual(self._post().status_code, 500)

    def test_payload_o_firma_invalidos_400(self):
        with patch(CONSTRUCT, side_effect=ValueError('json')):
            self.assertEqual(self._post().status_code, 400)
        with patch(CONSTRUCT, side_effect=stripe.SignatureVerificationError('x', 'sig')):
            self.assertEqual(self._post().status_code, 400)

    def test_metadata_ausente_invalida_o_pedido_inexistente(self):
        for metadata in ({}, {'pedido_id': 'abc'}, {'pedido_id': '999999'}):
            with self.subTest(metadata=metadata), \
                 patch(CONSTRUCT, return_value=self._evento(
                     {'id': 'pi', 'amount': 100, 'metadata': metadata})):
                self.assertEqual(self._post().status_code, 200)   # Stripe no reintenta

    def test_evento_desconocido_se_ignora(self):
        with patch(CONSTRUCT, return_value=self._evento({}, 'customer.created')):
            self.assertEqual(self._post().status_code, 200)

    def test_pago_sin_stock_suficiente_se_registra_sin_negativos(self):
        prod = ProductoFactory(stock=1, precio=Decimal('50.00'))
        pedido = PedidoFactory(producto=prod, cantidad=3)
        objeto = {'id': 'pi', 'amount': 15000, 'metadata': {'pedido_id': str(pedido.pk)}}
        with patch(CONSTRUCT, return_value=self._evento(objeto)), \
             self.assertLogs('catalogo.webhook_views', level='WARNING'):
            self._post()
        pedido.refresh_from_db()
        prod.refresh_from_db()
        self.assertEqual(pedido.estado, 'pagado')   # el dinero sí entró
        self.assertEqual(prod.stock, 1)             # nunca stock negativo

    def test_snapshot_con_cantidad_invalida_se_salta(self):
        prod = ProductoFactory(stock=5, precio=Decimal('10.00'))
        pedido = PedidoFactory(producto=prod, cantidad=1)
        pedido.items_snapshot = [{'producto_id': prod.pk, 'cantidad': 'x'},
                                 {'producto_id': None, 'cantidad': 2}]
        pedido.save()
        objeto = {'id': 'pi', 'amount': 1000, 'metadata': {'pedido_id': str(pedido.pk)}}
        with patch(CONSTRUCT, return_value=self._evento(objeto)):
            self._post()
        prod.refresh_from_db()
        self.assertEqual(prod.stock, 5)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   CELERY_TASK_ALWAYS_EAGER=True, SITE_URL='',
                   MEDIA_ROOT=tempfile.mkdtemp(prefix='erp_w22_'))
class ExportacionBordesTest(TestCase):

    def setUp(self):
        self.user = User.objects.create_user('exp', password='x', email='exp@test.com')

    def test_estado_texto_y_extension(self):
        exp = ExportacionReporte.objects.create(usuario=self.user, formato='pdf')
        self.assertEqual(exp.estado_texto, 'en proceso')
        self.assertIn('en proceso', str(exp))
        exp.error = 'falló'
        self.assertEqual(exp.estado_texto, 'con error')
        exp.completado = True
        self.assertEqual(exp.estado_texto, 'lista')
        self.assertEqual(exp.extension, 'pdf')

    def test_fallo_del_proveedor_no_deshace_la_exportacion(self):
        from reportes.tasks import generar_exportacion_async
        exp = ExportacionReporte.objects.create(usuario=self.user, formato='excel')
        with patch('django.core.mail.send_mail', side_effect=OSError('smtp caído')), \
             self.assertLogs('reportes.tasks', level='ERROR'):
            resultado = generar_exportacion_async(exp.pk)
        exp.refresh_from_db()
        self.assertEqual(resultado['estado'], 'ok')
        self.assertTrue(exp.completado)
        self.assertFalse(exp.correo_enviado)    # se podrá avisar después
        exp.archivo.delete(save=False)

    def test_error_inesperado_queda_registrado_y_reintenta(self):
        from reportes.tasks import generar_exportacion_async
        exp = ExportacionReporte.objects.create(usuario=self.user, formato='excel')
        with patch('reportes.exports.generar_excel', side_effect=RuntimeError('bug')), \
             patch.object(generar_exportacion_async, 'retry',
                          side_effect=RuntimeError('reintento')), \
             self.assertLogs('reportes.tasks', level='ERROR'):
            with self.assertRaisesMessage(RuntimeError, 'reintento'):
                generar_exportacion_async(exp.pk)
        exp.refresh_from_db()
        self.assertIn('reintentará', exp.error)


class MensajesCrudTest(TestCase):
    """Altas y bajas muestran su mensaje de confirmación."""

    def setUp(self):
        self.client.force_login(usuario_gerente())

    def test_crear_y_borrar_proveedor(self):
        from proveedores.models import Proveedor
        r = self.client.post(reverse('proveedores:crear'), {
            'nombre': 'Distribuidora Norte', 'correo': 'norte@dist.mx', 'activo': 'on'},
            follow=True)
        self.assertContains(r, 'creado exitosamente')
        prov = Proveedor.objects.get(correo='norte@dist.mx')
        r = self.client.post(reverse('proveedores:eliminar', args=[prov.pk]), follow=True)
        self.assertContains(r, 'eliminado')

    def test_borrar_cliente(self):
        from clientes.models import Cliente
        cli = Cliente.objects.create(nombre='Temporal', correo='tmp@test.com')
        r = self.client.post(reverse('clientes:eliminar', args=[cli.pk]), follow=True)
        self.assertContains(r, 'eliminado')
        self.assertFalse(Cliente.objects.filter(pk=cli.pk).exists())
