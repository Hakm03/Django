"""Pedido y recibo: el recibo solo sale con pago confirmado (fix 2026-11).

Contexto: la página de "pago recibido" mostraba "Pendiente de pago" porque se
dibuja antes de que llegue el webhook, mientras el recibo llegaba segundos
después. Estos tests fijan el comportamiento correcto.

Ejecutar con:
    python manage.py test tests.test_fix_recibo_estado --verbosity=2
"""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from catalogo.checkout_utils import a_centavos
from clientes.models import Cliente
from configuracion.models import ConfiguracionERP
from productos.models import Categoria, Producto
from ventas.models import Pedido
from ventas.tasks import enviar_confirmacion_pedido

CONSTRUCT = 'catalogo.webhook_views.stripe.Webhook.construct_event'
TOTAL = Decimal('200.00')


def _evento_pagado(pedido_id: int) -> dict:
    return {
        'type': 'payment_intent.succeeded',
        'data': {'object': {
            'id': f'pi_fix_{pedido_id}', 'amount': a_centavos(TOTAL),
            'currency': 'mxn', 'status': 'succeeded',
            'metadata': {'pedido_id': str(pedido_id)},
        }},
    }


def _post_webhook(client):
    return client.post(reverse('catalogo:webhook'), data=b'{}',
                       content_type='application/json',
                       HTTP_STRIPE_SIGNATURE='t=1,v1=ok')


class FixReciboBase(TestCase):
    def setUp(self):
        ConfiguracionERP.get_instance()
        cat = Categoria.objects.create(nombre='Cat Fix')
        self.prod = Producto.objects.create(
            nombre='Taza', precio=Decimal('100.00'), stock=10, categoria=cat)
        self.cli = Cliente.objects.create(nombre='Ana', correo='ana@test.com')

    def _pedido(self, estado):
        return Pedido.objects.create(
            numero_pedido=f'PED-FIX-{estado[:4].upper()}', cliente=self.cli,
            estado=estado, total_pagado=TOTAL,
            items_snapshot=[{'producto_id': self.prod.pk, 'nombre': 'Taza',
                             'cantidad': 2, 'precio': '100.00'}])


@override_settings(CELERY_TASK_ALWAYS_EAGER=True,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ReciboSoloConPagoTest(FixReciboBase):

    def test_pedido_pendiente_no_recibe_recibo(self):
        pedido = self._pedido('pendiente')
        data = enviar_confirmacion_pedido.delay(pedido.pk).get()
        self.assertEqual(data['estado'], 'no_pagado')
        self.assertEqual(len(mail.outbox), 0)
        pedido.refresh_from_db()
        self.assertFalse(pedido.correo_enviado)

    def test_pedido_cancelado_no_recibe_recibo(self):
        pedido = self._pedido('cancelado')
        self.assertEqual(
            enviar_confirmacion_pedido.delay(pedido.pk).get()['estado'],
            'no_pagado')
        self.assertEqual(len(mail.outbox), 0)

    def test_pedido_enviado_si_puede_recibir_recibo(self):
        """'enviado' ya está cobrado: el reenvío del admin debe funcionar."""
        pedido = self._pedido('enviado')
        self.assertEqual(
            enviar_confirmacion_pedido.delay(pedido.pk).get()['estado'], 'ok')
        self.assertEqual(len(mail.outbox), 1)


@override_settings(STRIPE_WEBHOOK_SECRET='whsec_test',
                   CELERY_TASK_ALWAYS_EAGER=True,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class WebhookNoRetrocedeEstadoTest(FixReciboBase):

    @patch(CONSTRUCT)
    def test_evento_tardio_no_regresa_enviado_a_pagado(self, mock_construct):
        """Stripe reenvía el evento cuando el pedido ya se envió."""
        pedido = self._pedido('enviado')
        mock_construct.return_value = _evento_pagado(pedido.pk)
        self.assertEqual(_post_webhook(self.client).status_code, 200)
        pedido.refresh_from_db()
        self.prod.refresh_from_db()
        self.assertEqual(pedido.estado, 'enviado')
        self.assertEqual(self.prod.stock, 10)     # no se descuenta otra vez

    @patch(CONSTRUCT)
    def test_pago_de_pedido_cancelado_si_se_registra(self, mock_construct):
        """Si el cliente pagó un intento viejo, el dinero entró: se marca pagado."""
        pedido = self._pedido('cancelado')
        mock_construct.return_value = _evento_pagado(pedido.pk)
        _post_webhook(self.client)
        pedido.refresh_from_db()
        self.prod.refresh_from_db()
        self.assertEqual(pedido.estado, 'pagado')
        self.assertEqual(self.prod.stock, 8)


class PaginaPagoExitosoEstadoTest(FixReciboBase):

    @patch('catalogo.views._pago_verificado', return_value=True)
    def test_pendiente_se_muestra_como_pago_en_confirmacion(self, _verificado):
        pedido = self._pedido('pendiente')
        user = User.objects.create_user('comprador', password='pass')
        self.client.force_login(user)
        sesion = self.client.session
        sesion['pedidos_checkout'] = [pedido.pk]
        sesion.save()
        r = self.client.get(reverse('catalogo:pago_exitoso', args=[pedido.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Pago en confirmación')
        self.assertNotContains(r, 'Pendiente de pago')
