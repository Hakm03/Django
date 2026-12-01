"""Suite W21 (cierre) — prevenciones de acceso y ajustes finales.

El registro de cuentas es abierto: una cuenta recién creada NO debe poder
ver datos de clientes/ventas ni modificar nada, ni en la web ni en la API.

Ejecutar con:
    python manage.py test tests.test_w21_permisos --verbosity=2
"""
import io
from decimal import Decimal

from django.contrib.auth.models import Group, Permission, User
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from clientes.models import Cliente
from productos.models import Categoria, Producto
from proveedores.models import Proveedor
from ventas.models import Pedido, Venta

from tests.permisos import usuario_gerente


class Base(TestCase):

    def setUp(self):
        self.cat = Categoria.objects.create(nombre='General')
        self.prod = Producto.objects.create(nombre='Café', precio=Decimal('100.00'),
                                            stock=10, categoria=self.cat)
        self.cli = Cliente.objects.create(nombre='Ana', correo='ana@test.com')
        self.prov = Proveedor.objects.create(nombre='Prov', correo='prov@test.com')
        self.venta = Venta.objects.create(cliente=self.cli)
        self.registrado = User.objects.create_user('nuevo', password='pass')


class CuentaSinGrupoWebTest(Base):
    """Una cuenta recién registrada (sin grupo) no entra a lo interno."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.registrado)

    def test_no_ve_clientes_ventas_ni_proveedores(self):
        for url in (reverse('clientes:lista'),
                    reverse('clientes:detalle', args=[self.cli.pk]),
                    reverse('ventas:lista'),
                    reverse('ventas:detalle', args=[self.venta.pk]),
                    reverse('ventas:ticket', args=[self.venta.pk]),
                    reverse('proveedores:lista'),
                    reverse('proveedores:detalle', args=[self.prov.pk])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_no_puede_crear_ni_editar(self):
        for url in (reverse('productos:crear'),
                    reverse('productos:editar', args=[self.prod.pk]),
                    reverse('clientes:crear'),
                    reverse('clientes:editar', args=[self.cli.pk]),
                    reverse('proveedores:crear'),
                    reverse('proveedores:editar', args=[self.prov.pk])):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_no_puede_cambiar_un_precio_por_post(self):
        r = self.client.post(reverse('productos:editar', args=[self.prod.pk]), {
            'nombre': 'Café', 'precio': '1.00', 'stock': 10,
            'categoria': self.cat.pk, 'activo': 'on'})
        self.assertEqual(r.status_code, 403)
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.precio, Decimal('100.00'))

    def test_no_puede_borrar_proveedores(self):
        r = self.client.post(reverse('proveedores:eliminar', args=[self.prov.pk]))
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Proveedor.objects.filter(pk=self.prov.pk).exists())

    def test_no_exporta_el_inventario(self):
        for url in (reverse('productos:exportar'), reverse('productos:imprimir')):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)

    def test_catalogo_de_productos_sigue_publico_sin_botones(self):
        r = self.client.get(reverse('productos:lista'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, reverse('productos:crear'))
        self.assertNotContains(r, reverse('productos:editar', args=[self.prod.pk]))
        r = self.client.get(reverse('productos:detalle', args=[self.prod.pk]))
        self.assertNotContains(r, reverse('productos:editar', args=[self.prod.pk]))


class SinSesionTest(Base):

    def test_paginas_internas_piden_login(self):
        for url in (reverse('clientes:lista'), reverse('ventas:lista'),
                    reverse('proveedores:lista'), reverse('productos:crear')):
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 302)
                self.assertIn('/accounts/login/', r['Location'])


class GruposTest(Base):
    """Los grupos de crear_grupos siguen funcionando con las nuevas reglas."""

    def setUp(self):
        super().setUp()
        call_command('crear_grupos', stdout=io.StringIO())

    def _en_grupo(self, grupo):
        user = User.objects.create_user(f'u_{grupo}', password='pass')
        user.groups.add(Group.objects.get(name=grupo))
        self.client.force_login(user)
        return user

    def test_vendedor_ve_clientes_y_ventas_pero_no_edita_productos(self):
        self._en_grupo('Vendedor')
        self.assertEqual(self.client.get(reverse('clientes:lista')).status_code, 200)
        self.assertEqual(self.client.get(reverse('ventas:lista')).status_code, 200)
        self.assertEqual(self.client.get(
            reverse('productos:editar', args=[self.prod.pk])).status_code, 403)
        self.assertEqual(self.client.get(
            reverse('productos:historico', args=[self.prod.pk])).status_code, 200)

    def test_almacen_edita_productos_pero_no_ve_clientes(self):
        self._en_grupo('Almacén')
        self.assertEqual(self.client.get(
            reverse('productos:editar', args=[self.prod.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse('clientes:lista')).status_code, 403)

    def test_gerente_entra_a_todo(self):
        self._en_grupo('Gerente')
        for url in (reverse('clientes:crear'), reverse('proveedores:crear'),
                    reverse('productos:crear'), reverse('ventas:lista')):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)


class ApiPermisosTest(Base):

    def setUp(self):
        super().setUp()
        self.api = APIClient()

    def test_anonimo_no_lee_clientes_ni_ventas(self):
        for url in ('/api/clientes/', '/api/ventas/', '/api/proveedores/'):
            with self.subTest(url=url):
                self.assertIn(self.api.get(url).status_code, (401, 403))

    def test_cuenta_sin_grupo_no_lee_ni_escribe(self):
        self.api.force_authenticate(self.registrado)
        self.assertEqual(self.api.get('/api/clientes/').status_code, 403)
        r = self.api.post('/api/clientes/', {'nombre': 'X', 'correo': 'x@x.com'})
        self.assertEqual(r.status_code, 403)
        r = self.api.patch(f'/api/productos/{self.prod.pk}/', {'precio': '1.00'})
        self.assertEqual(r.status_code, 403)
        r = self.api.delete(f'/api/proveedores/{self.prov.pk}/')
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Proveedor.objects.filter(pk=self.prov.pk).exists())

    def test_catalogo_de_productos_se_lee_sin_sesion(self):
        self.assertEqual(self.api.get('/api/productos/').status_code, 200)
        self.assertEqual(self.api.get('/api/categorias/').status_code, 200)
        r = self.api.post('/api/productos/', {'nombre': 'X', 'precio': '1.00',
                                              'stock': 1, 'categoria': self.cat.pk})
        self.assertIn(r.status_code, (401, 403))

    def test_con_permisos_si_puede(self):
        self.api.force_authenticate(usuario_gerente())
        self.assertEqual(self.api.get('/api/clientes/').status_code, 200)
        r = self.api.patch(f'/api/productos/{self.prod.pk}/', {'precio': '120.00'},
                           format='json')
        self.assertEqual(r.status_code, 200)


class HistorialPedidoVistaTest(TestCase):

    def setUp(self):
        self.pedido = Pedido.objects.create(
            numero_pedido='PED-W21-0500', total_pagado=Decimal('50.00'),
            cliente=Cliente.objects.create(nombre='Beto', correo='beto@test.com'),
            items_snapshot=[{'producto_id': 1, 'nombre': 'Café', 'cantidad': 1,
                             'precio': '50.00'}])
        self.url = reverse('reportes:historial_pedido', args=[self.pedido.pk])
        self.gerente = User.objects.create_user('ger', password='pass')
        self.gerente.user_permissions.add(Permission.objects.get(
            codename='view_pedido', content_type__app_label='ventas'))

    def test_permisos(self):
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.client.force_login(User.objects.create_user('otro', password='x'))
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_muestra_cambio_de_stripe_con_motivo(self):
        from catalogo.webhook_views import registrar_en_historial
        Pedido.objects.filter(pk=self.pedido.pk).update(estado='pagado')
        registrar_en_historial(self.pedido.pk, 'Stripe: pago confirmado')
        self.client.force_login(self.gerente)
        r = self.client.get(self.url)
        self.assertEqual(r.status_code, 200)
        evento = r.context['eventos'][0]
        self.assertEqual(evento['usuario'], 'Sistema')
        self.assertEqual(evento['cambios'][0]['anterior'], 'Pendiente de pago')
        self.assertEqual(evento['cambios'][0]['nuevo'], 'Pago confirmado')
        self.assertContains(r, 'Stripe: pago confirmado')
        self.assertContains(r, 'Café × 1')

    def test_folio_del_reporte_enlaza_al_historial(self):
        Pedido.objects.filter(pk=self.pedido.pk).update(estado='pagado')
        self.client.force_login(self.gerente)
        r = self.client.get(reverse('reportes:reporte_ventas'), {'canal': 'online'})
        self.assertContains(r, self.url)

    def test_reporte_sin_botones_de_exportar_sueltos(self):
        self.client.force_login(self.gerente)
        r = self.client.get(reverse('reportes:reporte_ventas'), {'canal': 'online'})
        self.assertNotContains(r, 'formato=excel')
        self.assertNotContains(r, 'formato=csv')
        self.assertContains(r, reverse('reportes:vista_previa'))
        self.assertContains(r, 'Enviar por correo')


class PiePaginaTest(TestCase):

    def test_version_de_django_correcta(self):
        r = self.client.get('/')
        self.assertContains(r, 'Django 5.2 LTS')
        self.assertNotContains(r, 'Django 4.2')
