"""Base del frontend nuevo (carpeta frontend/, FRONTEND_V2).

Con la carpeta activa, todas las páginas deben seguir respondiendo, el menú
debe mostrar a cada rol solo lo suyo y el comando de datos demo nunca debe
correr fuera de DEBUG.

Ejecutar con:
    python manage.py test tests.test_frontend_base --verbosity=2
"""
import copy
import io

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse

from tests.factories import PedidoFactory, ProductoFactory, VentaConDetallesFactory


def _templates_v2():
    plantillas = copy.deepcopy(settings.TEMPLATES)
    plantillas[0]['DIRS'] = [settings.BASE_DIR / 'frontend' / 'templates',
                             settings.BASE_DIR / 'templates']
    return plantillas


@override_settings(TEMPLATES=_templates_v2())
class BaseFrontendTest(TestCase):

    def setUp(self):
        call_command('crear_grupos', stdout=io.StringIO())
        self.prod = ProductoFactory()
        self.venta = VentaConDetallesFactory(detalles=1)
        self.pedido = PedidoFactory(producto=self.prod, estado='pagado')

    def _usuario(self, grupo=None):
        user = User.objects.create_user(f'u_{grupo or "cliente"}', password='x')
        if grupo:
            user.groups.add(Group.objects.get(name=grupo))
        self.client.force_login(user)
        return user

    def test_usa_la_base_nueva(self):
        r = self.client.get('/')
        self.assertTemplateUsed(r, 'base.html')
        self.assertContains(r, 'frontend/css/app.css')
        self.assertContains(r, 'data-rol="visitante"')

    def test_todas_las_paginas_responden_con_la_base_nueva(self):
        self.client.force_login(User.objects.create_superuser('root', 'r@t.com', 'x'))
        urls = [
            '/', reverse('productos:lista'), reverse('productos:detalle', args=[self.prod.pk]),
            reverse('productos:crear'), reverse('productos:editar', args=[self.prod.pk]),
            reverse('productos:historico', args=[self.prod.pk]),
            reverse('clientes:lista'), reverse('clientes:crear'),
            reverse('proveedores:lista'), reverse('proveedores:crear'),
            reverse('ventas:lista'), reverse('ventas:crear'),
            reverse('ventas:detalle', args=[self.venta.pk]),
            reverse('reportes:inicio'), reverse('reportes:reporte_ventas'),
            reverse('reportes:reporte_ventas') + '?canal=online',
            reverse('reportes:historial_pedido', args=[self.pedido.pk]),
            reverse('catalogo:catalogo'), reverse('catalogo:carrito'),
        ]
        for url in urls:
            with self.subTest(url=url):
                r = self.client.get(url)
                self.assertEqual(r.status_code, 200)
                self.assertContains(r, 'class="fe-barra"')

    def test_formularios_de_cuenta_con_la_base_nueva(self):
        for nombre in ('account_login', 'account_signup'):
            with self.subTest(vista=nombre):
                self.assertContains(self.client.get(reverse(nombre)), 'csrfmiddlewaretoken')

    def test_menu_por_rol(self):
        casos = {
            'Gerente':  ('gerente', ['reportes:inicio', 'clientes:lista', 'proveedores:lista']),
            'Vendedor': ('vendedor', ['ventas:lista', 'clientes:lista']),
            'Almacén':  ('almacen', ['proveedores:lista']),
        }
        ocultos = {
            'Vendedor': ['reportes:inicio', 'proveedores:lista'],
            'Almacén':  ['reportes:inicio', 'clientes:lista', 'ventas:lista'],
        }
        for grupo, (rol, visibles) in casos.items():
            with self.subTest(grupo=grupo):
                self._usuario(grupo)
                r = self.client.get(reverse('productos:lista'))
                self.assertContains(r, f'data-rol="{rol}"')
                for nombre in visibles:
                    self.assertContains(r, f'href="{reverse(nombre)}"')
                for nombre in ocultos.get(grupo, []):
                    self.assertNotContains(r, f'class="fe-link " href="{reverse(nombre)}"')
                    self.assertNotContains(r, f'href="{reverse(nombre)}">')

    def test_cliente_de_la_tienda(self):
        self._usuario()
        r = self.client.get(reverse('catalogo:catalogo'))
        self.assertContains(r, 'data-rol="cliente"')
        self.assertNotContains(r, f'href="{reverse("reportes:inicio")}"')
        self.assertContains(r, reverse('account_logout'))

    def test_seccion_activa(self):
        self._usuario('Gerente')
        r = self.client.get(reverse('ventas:lista'))
        self.assertContains(r, f'class="fe-link active" href="{reverse("ventas:lista")}"')


class FrontendApagadoTest(TestCase):

    def test_por_defecto_usa_el_diseno_actual(self):
        self.assertFalse(settings.FRONTEND_V2)
        r = self.client.get('/')
        self.assertNotContains(r, 'frontend/css/app.css')
        self.assertContains(r, 'erp-navbar')


class ComandoDemoTest(TestCase):

    @override_settings(DEBUG=False)
    def test_se_niega_sin_debug(self):
        with self.assertRaisesMessage(CommandError, 'DEBUG=True'):
            call_command('preparar_demo_frontend', stdout=io.StringIO())

    @override_settings(DEBUG=True)
    def test_crea_usuarios_y_datos_sin_duplicar(self):
        from productos.models import Producto
        from ventas.models import Pedido
        salida = io.StringIO()
        call_command('preparar_demo_frontend', stdout=salida)
        for usuario in ('gerente_demo', 'vendedor_demo', 'almacen_demo', 'cliente_demo'):
            self.assertTrue(User.objects.filter(username=usuario).exists())
        self.assertTrue(User.objects.get(username='gerente_demo')
                        .groups.filter(name='Gerente').exists())
        self.assertEqual(Producto.objects.count(), 20)
        self.assertEqual(set(Pedido.objects.values_list('estado', flat=True)),
                         {'pendiente', 'pagado', 'enviado', 'entregado', 'cancelado'})
        call_command('preparar_demo_frontend', stdout=io.StringIO())   # segunda vez
        self.assertEqual(Producto.objects.count(), 20)


class ModoDisenoTest(TestCase):

    def test_settings_de_diseno_aislan_la_base_y_activan_el_frontend(self):
        import importlib
        diseno = importlib.import_module('core.settings_diseno')
        self.assertTrue(diseno.FRONTEND_V2)
        self.assertEqual(diseno.TEMPLATES[0]['DIRS'][0],
                         settings.BASE_DIR / 'frontend' / 'templates')
        self.assertEqual(diseno.DATABASES['default']['NAME'].name, 'db_diseno.sqlite3')
        self.assertEqual(diseno.STRIPE_SECRET_KEY, '')
        self.assertIn('console', diseno.EMAIL_BACKEND)

    @override_settings(DEBUG=False)
    def test_comando_diseno_se_niega_sin_debug(self):
        with self.assertRaisesMessage(CommandError, 'DEBUG=True'):
            call_command('diseno', stdout=io.StringIO())
