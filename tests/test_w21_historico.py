"""Suite de pruebas W21 — Historial de cambios con django-simple-history.

Cubre: registros automáticos en Producto y Pedido, vista del historial
(permisos, cambios de precio, nombres de FK, imagen), admin con botón
«Historial» y los cambios de estado del webhook de Stripe (que usan
.update() y se registran aparte).

Ejecutar con:
    python manage.py test tests.test_w21_historico --verbosity=2
"""
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.test import TestCase
from django.urls import reverse

from clientes.models import Cliente
from productos.models import Categoria, Producto
from proveedores.models import Proveedor
from ventas.models import Pedido


def _con_permiso(nombre='almacen', codename='view_producto', app='productos'):
    user = User.objects.create_user(nombre, password='pass')
    user.user_permissions.add(Permission.objects.get(
        codename=codename, content_type__app_label=app))
    return user


class HistorialProductoModelTest(TestCase):

    def setUp(self):
        self.cat = Categoria.objects.create(nombre='Cat Hist')

    def _producto(self, **extra):
        datos = {'nombre': 'Laptop', 'precio': Decimal('10000.00'), 'stock': 5,
                 'categoria': self.cat}
        datos.update(extra)
        return Producto.objects.create(**datos)

    def test_crear_deja_un_registro_de_alta(self):
        prod = self._producto()
        self.assertEqual(prod.history.count(), 1)
        self.assertEqual(prod.history.last().history_type, '+')

    def test_editar_deja_registro_de_modificacion(self):
        prod = self._producto()
        prod.stock = 8
        prod.save()
        self.assertEqual(prod.history.count(), 2)
        self.assertEqual(prod.history.first().history_type, '~')

    def test_conserva_el_precio_historico(self):
        prod = self._producto()
        prod.precio = Decimal('999.00')
        prod.save()
        self.assertEqual(prod.history.last().precio, Decimal('10000.00'))
        self.assertEqual(prod.history.first().precio, Decimal('999.00'))

    def test_diff_against_detecta_el_precio(self):
        prod = self._producto()
        prod.precio = Decimal('4500.00')
        prod.save()
        delta = prod.history.first().diff_against(prod.history.last())
        self.assertIn('precio', [c.field for c in delta.changes])

    def test_borrar_deja_registro_de_baja(self):
        prod = self._producto()
        pk = prod.pk
        prod.delete()
        self.assertEqual(Producto.history.filter(id=pk).first().history_type, '-')

    def test_update_no_deja_registro(self):
        """Documenta la trampa: .update() se salta el historial."""
        prod = self._producto()
        Producto.objects.filter(pk=prod.pk).update(stock=1)
        self.assertEqual(prod.history.count(), 1)


class HistoricoVistaTest(TestCase):

    def setUp(self):
        self.cat = Categoria.objects.create(nombre='Cómputo')
        self.otra = Categoria.objects.create(nombre='Oficina')
        self.prov = Proveedor.objects.create(nombre='Prov Uno')
        self.prod = Producto.objects.create(
            nombre='Cámara', precio=Decimal('8000.00'), stock=2, categoria=self.cat)
        self.user = _con_permiso()
        self.url = reverse('productos:historico', args=[self.prod.pk])

    def _get(self):
        self.client.force_login(self.user)
        return self.client.get(self.url)

    def test_sin_sesion_redirige_a_login(self):
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 302)
        self.assertIn('/accounts/login/', r['Location'])

    def test_cuenta_sin_permiso_recibe_403(self):
        self.client.force_login(User.objects.create_user('registrado', password='x'))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_producto_inexistente_404(self):
        self.client.force_login(self.user)
        r = self.client.get(reverse('productos:historico', args=[99999]))
        self.assertEqual(r.status_code, 404)

    def test_con_permiso_200_y_template(self):
        r = self._get()
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, 'productos/historico.html')
        self.assertEqual(len(r.context['registros']), 1)
        self.assertEqual(r.context['registros'][0]['tipo'], 'Creación')

    def test_cambios_de_precio_se_cuentan_en_la_vista(self):
        for precio in ('7500.00', '7500.00', '9000.00'):
            self.prod.precio = Decimal(precio)
            self.prod.save()
        self.prod.stock = 10
        self.prod.save()
        r = self._get()
        self.assertEqual(r.context['total'], 5)
        self.assertEqual(r.context['cambios_precio'], 2)
        cambio = r.context['registros'][1]          # 7500 → 9000
        self.assertTrue(cambio['precio_cambio'])
        self.assertEqual(cambio['precio']['variacion'], Decimal('20.0'))
        self.assertTrue(r.context['registros'][0]['stock_cambio'])
        self.assertTrue(r.context['registros'][2]['sin_cambios'])   # guardado igual
        self.assertEqual(r.context['precio_original'], Decimal('8000.00'))
        self.assertContains(r, 'Cambio de precio')

    def test_grafica_solo_con_precios_distintos(self):
        self.prod.precio = Decimal('7000.00')
        self.prod.save()
        self.prod.stock = 9
        self.prod.save()
        r = self._get()
        self.assertEqual(r.context['grafica_precio']['data'], [8000.0, 7000.0])
        self.assertContains(r, 'id="datos-precio"')

    def test_fk_se_muestran_por_nombre(self):
        self.prod.categoria = self.otra
        self.prod.proveedor = self.prov
        self.prod.save()
        cambios = {c['campo']: c for c in self._get().context['registros'][0]['cambios']}
        self.assertEqual(cambios['categoria']['anterior'], 'Cómputo')
        self.assertEqual(cambios['categoria']['nuevo'], 'Oficina')
        self.assertEqual(cambios['proveedor']['nuevo'], 'Prov Uno')

    def test_imagen_se_muestra_como_actualizada(self):
        self.prod.imagen = 'productos/foto.png'
        self.prod.save()
        cambios = self._get().context['registros'][0]['cambios']
        self.assertEqual(cambios[0]['nuevo'], 'Imagen actualizada')

    def test_registra_el_usuario_que_edito_desde_la_web(self):
        editor = _con_permiso('editor', 'change_producto')
        editor.user_permissions.add(Permission.objects.get(codename='view_producto'))
        self.client.force_login(editor)
        self.client.post(reverse('productos:editar', args=[self.prod.pk]), {
            'nombre': 'Cámara', 'precio': '8500.00', 'stock': 2,
            'categoria': self.cat.pk, 'activo': 'on'})
        registro = self.prod.history.first()
        self.assertEqual(registro.precio, Decimal('8500.00'))
        self.assertEqual(registro.history_user, editor)

    def test_detalle_muestra_boton_solo_con_permiso(self):
        detalle = reverse('productos:detalle', args=[self.prod.pk])
        self.client.force_login(User.objects.create_user('sinperm', password='x'))
        self.assertNotContains(self.client.get(detalle), self.url)
        self.client.force_login(self.user)
        self.assertContains(self.client.get(detalle), self.url)


class HistorialAdminTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser('root', 'root@test.com', 'pass')
        self.client.force_login(self.admin)
        cat = Categoria.objects.create(nombre='Admin')
        self.prod = Producto.objects.create(
            nombre='Silla', precio=Decimal('900.00'), stock=3, categoria=cat)
        self.pedido = Pedido.objects.create(
            numero_pedido='PED-W21-0001',
            cliente=Cliente.objects.create(nombre='Ana', correo='ana@test.com'),
            total_pagado=Decimal('900.00'))

    def test_history_de_producto_en_admin(self):
        r = self.client.get(f'/admin/productos/producto/{self.prod.pk}/history/')
        self.assertEqual(r.status_code, 200)

    def test_history_de_pedido_en_admin(self):
        r = self.client.get(f'/admin/ventas/pedido/{self.pedido.pk}/history/')
        self.assertEqual(r.status_code, 200)

    def test_editar_desde_el_admin_guarda_al_usuario(self):
        self.pedido.estado = 'enviado'
        self.pedido._history_user = self.admin
        self.pedido.save()
        self.assertEqual(self.pedido.history.first().history_user, self.admin)
        self.assertEqual(self.pedido.history.first().estado, 'enviado')


class HistorialPedidoWebhookTest(TestCase):
    """Los cambios de estado del webhook usan .update() y se registran aparte."""

    def setUp(self):
        cat = Categoria.objects.create(nombre='Tienda')
        self.cafe = Producto.objects.create(
            nombre='Café', precio=Decimal('100.00'), stock=10, categoria=cat)
        self.pedido = Pedido.objects.create(
            numero_pedido='PED-W21-0100',
            cliente=Cliente.objects.create(nombre='Beto', correo='beto@test.com'),
            total_pagado=Decimal('200.00'),
            items_snapshot=[{'producto_id': self.cafe.pk, 'nombre': 'Café',
                             'cantidad': 2, 'precio': '100.00'}])

    def _intent(self):
        return {'id': 'pi_test', 'amount': 20000,
                'metadata': {'pedido_id': str(self.pedido.pk)}}

    @patch('catalogo.webhook_views.enviar_confirmacion_pedido')
    def test_pago_confirmado_queda_en_el_historial(self, _correo):
        from catalogo.webhook_views import _manejar_pago_exitoso
        _manejar_pago_exitoso(self._intent())
        registro = self.pedido.history.first()
        self.assertEqual(self.pedido.history.count(), 2)
        self.assertEqual(registro.estado, 'pagado')
        self.assertEqual(registro.history_change_reason, 'Stripe: pago confirmado')
        self.assertIsNone(registro.history_user)
        self.cafe.refresh_from_db()
        self.assertEqual(self.cafe.stock, 8)

    @patch('catalogo.webhook_views.enviar_confirmacion_pedido')
    def test_evento_duplicado_no_duplica_el_historial(self, _correo):
        from catalogo.webhook_views import _manejar_pago_exitoso
        _manejar_pago_exitoso(self._intent())
        _manejar_pago_exitoso(self._intent())
        self.assertEqual(self.pedido.history.count(), 2)

    def test_pago_rechazado_queda_en_el_historial(self):
        from catalogo.webhook_views import _manejar_pago_fallido
        _manejar_pago_fallido(self._intent())
        registro = self.pedido.history.first()
        self.assertEqual(registro.estado, 'cancelado')
        self.assertEqual(registro.history_change_reason, 'Stripe: pago rechazado')

    def test_fallo_del_historial_no_frena_el_pago(self):
        from catalogo.webhook_views import _manejar_pago_exitoso
        with patch('catalogo.webhook_views.enviar_confirmacion_pedido'), \
             patch.object(Pedido, 'save', side_effect=RuntimeError('bd')):
            _manejar_pago_exitoso(self._intent())
        self.pedido.refresh_from_db()
        self.assertEqual(self.pedido.estado, 'pagado')
        self.cafe.refresh_from_db()
        self.assertEqual(self.cafe.stock, 8)
