"""Suite W24 — Smoke tests (pruebas de humo).

Lo mínimo que debe funcionar tras cada despliegue: si uno de estos falla,
no tiene sentido revisar lo demás. Son rápidos y no dependen de servicios
externos (Stripe, SendGrid, Redis).

Ejecutar con:
    python manage.py test tests.test_w24_smoke --verbosity=2
"""
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from rest_framework.authtoken.models import Token
from rest_framework.test import APIClient

from tests.factories import ProductoFactory
from tests.permisos import dar_permisos_gerente


class SmokePublicoTest(TestCase):

    def test_inicio_y_health_check(self):
        """Render revisa '/' (healthCheckPath): debe dar 200 sin sesión."""
        r = self.client.get('/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'ERP Django')

    def test_tienda_publica(self):
        ProductoFactory(nombre='Producto Visible')
        r = self.client.get(reverse('catalogo:catalogo'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Producto Visible')
        self.assertEqual(self.client.get(reverse('catalogo:carrito')).status_code, 200)

    def test_login_registro_y_admin_accesibles(self):
        for url in (reverse('account_login'), reverse('account_signup'), '/admin/login/'):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 200)

    def test_archivos_estaticos_configurados(self):
        from django.conf import settings
        self.assertTrue(settings.STATIC_URL)
        self.assertIn('whitenoise.middleware.WhiteNoiseMiddleware', settings.MIDDLEWARE)


class SmokeSesionTest(TestCase):

    def setUp(self):
        self.user = dar_permisos_gerente(
            User.objects.create_user('smoke', password='Smoke#2026pass'))

    def test_login_real_y_logout(self):
        r = self.client.post(reverse('account_login'),
                             {'login': 'smoke', 'password': 'Smoke#2026pass'})
        self.assertEqual(r.status_code, 302)
        self.assertIn('_auth_user_id', self.client.session)
        self.client.post(reverse('account_logout'))
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_dashboard_pide_login_y_abre_con_permiso(self):
        r = self.client.get(reverse('reportes:inicio'))
        self.assertEqual(r.status_code, 302)
        self.client.force_login(self.user)
        r = self.client.get(reverse('reportes:inicio'))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Dashboard')

    def test_modulos_internos_abren_con_permiso(self):
        self.client.force_login(self.user)
        for nombre in ('productos:lista', 'clientes:lista', 'proveedores:lista',
                       'ventas:lista', 'reportes:reporte_ventas'):
            with self.subTest(vista=nombre):
                self.assertEqual(self.client.get(reverse(nombre)).status_code, 200)


class SmokeApiTest(TestCase):

    def test_catalogo_publico_y_token(self):
        api = APIClient()
        self.assertEqual(api.get('/api/productos/').status_code, 200)
        user = dar_permisos_gerente(User.objects.create_user('api', password='Api#2026pass'))
        r = api.post('/api/auth/token/', {'username': 'api', 'password': 'Api#2026pass'})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()['token'], Token.objects.get(user=user).key)
        api.credentials(HTTP_AUTHORIZATION=f"Token {r.json()['token']}")
        self.assertEqual(api.get('/api/clientes/').status_code, 200)
