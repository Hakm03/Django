"""Datos y usuarios de prueba para diseñar el frontend (SOLO desarrollo).

    python manage.py preparar_demo_frontend            # crea lo que falte
    python manage.py preparar_demo_frontend --claves   # nuevas contraseñas a los demo

Crea un usuario por rol (gerente_demo, vendedor_demo, almacen_demo, cliente_demo)
con contraseña aleatoria que se muestra UNA vez, además de productos, clientes,
ventas internas de los últimos 14 días y pedidos de la tienda en todos los estados.

Se niega a correr si DEBUG no es True: nunca debe tocar la base de producción.
Necesita requirements-dev.txt (usa factory_boy/Faker).
"""
import random
import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Group, User
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

PRODUCTOS = [
    ('Café de olla 500 g', 'Abarrotes', '89.00'), ('Chocolate de mesa', 'Abarrotes', '65.50'),
    ('Miel de abeja 1 kg', 'Abarrotes', '180.00'), ('Vainilla de Papantla', 'Abarrotes', '120.00'),
    ('Taza de barro', 'Cocina', '75.00'), ('Molcajete de piedra', 'Cocina', '420.00'),
    ('Comal de hierro', 'Cocina', '310.00'), ('Jarro de cobre', 'Cocina', '560.00'),
    ('Rebozo de algodón', 'Textil', '650.00'), ('Huipil bordado', 'Textil', '1450.00'),
    ('Mantel tejido', 'Textil', '380.00'), ('Sombrero de palma', 'Textil', '240.00'),
    ('Libreta artesanal', 'Papelería', '95.00'), ('Set de plumas', 'Papelería', '130.00'),
    ('Agenda 2027', 'Papelería', '210.00'), ('Lámpara de hojalata', 'Hogar', '480.00'),
    ('Vela aromática', 'Hogar', '110.00'), ('Maceta de talavera', 'Hogar', '275.00'),
    ('Espejo de latón', 'Hogar', '890.00'), ('Alebrije mediano', 'Hogar', '720.00'),
]
ROLES = [('gerente_demo', 'Gerente'), ('vendedor_demo', 'Vendedor'),
         ('almacen_demo', 'Almacén'), ('cliente_demo', None)]


class Command(BaseCommand):
    help = 'Crea usuarios por rol y datos de prueba para diseñar el frontend (solo DEBUG).'

    def add_arguments(self, parser):
        parser.add_argument('--claves', action='store_true',
                            help='Asigna contraseñas nuevas a los usuarios demo existentes.')

    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError('Solo funciona con DEBUG=True (nunca en producción).')
        try:
            from tests.factories import ClienteFactory, PedidoFactory, VentaFactory
        except ImportError as exc:
            raise CommandError('Falta requirements-dev.txt (factory_boy): '
                               'pip install -r requirements-dev.txt') from exc

        call_command('crear_grupos', stdout=self.stdout)
        self._usuarios(opciones['claves'])

        from productos.models import Categoria, Producto
        from ventas.models import DetalleVenta, Pedido, Venta

        if Producto.objects.filter(nombre=PRODUCTOS[0][0]).exists():
            self.stdout.write(self.style.WARNING('Los datos demo ya existen: no se duplican.'))
            return

        productos = []
        for nombre, cat, precio in PRODUCTOS:
            categoria, _ = Categoria.objects.get_or_create(nombre=cat)
            productos.append(Producto.objects.create(
                nombre=nombre, categoria=categoria, precio=Decimal(precio),
                stock=random.choice([0, 2, 4, 8, 15, 30, 60])))
        clientes = ClienteFactory.create_batch(12)

        ahora = timezone.now()
        for dia in range(14):
            for _ in range(random.randint(1, 4)):
                venta = VentaFactory(cliente=random.choice(clientes))
                for prod in random.sample(productos, random.randint(1, 3)):
                    DetalleVenta.objects.create(venta=venta, producto=prod,
                                                cantidad=random.randint(1, 4),
                                                precio_unitario=prod.precio)
                Venta.objects.filter(pk=venta.pk).update(
                    fecha=ahora - timedelta(days=dia, hours=random.randint(0, 9)))

        estados = ['pagado'] * 6 + ['enviado'] * 4 + ['entregado'] * 5 + \
                  ['pendiente'] * 3 + ['cancelado'] * 2
        for estado in estados:
            pedido = PedidoFactory(producto=random.choice(productos),
                                   cantidad=random.randint(1, 3),
                                   cliente=random.choice(clientes), estado=estado)
            horas = random.randint(1, 30) if estado == 'pendiente' else random.randint(0, 13 * 24)
            Pedido.objects.filter(pk=pedido.pk).update(
                fecha_pedido=ahora - timedelta(hours=horas))

        # Unos cambios de precio para que el historial tenga algo que mostrar.
        for prod in random.sample(productos, 5):
            prod.precio = (prod.precio * Decimal('1.08')).quantize(Decimal('0.01'))
            prod.save()

        from django.core.cache import cache
        cache.clear()   # el dashboard se recalcula con los datos nuevos
        self.stdout.write(self.style.SUCCESS(
            f'\nDatos demo listos: {len(productos)} productos, {len(clientes)} clientes, '
            f'{Venta.objects.count()} ventas y {Pedido.objects.count()} pedidos.'))

    def _usuarios(self, nuevas_claves: bool):
        self.stdout.write('\nUsuarios demo (anota las contraseñas: no se vuelven a mostrar):')
        for usuario, grupo in ROLES:
            user, creado = User.objects.get_or_create(
                username=usuario, defaults={'email': f'{usuario}@demo.local'})
            if creado or nuevas_claves:
                clave = secrets.token_urlsafe(9)
                user.set_password(clave)
                user.save()
                self.stdout.write(f'  {usuario:<15} {clave:<14} rol: {grupo or "cliente (sin grupo)"}')
            else:
                self.stdout.write(f'  {usuario:<15} (ya existía; usa --claves para cambiarla)')
            if grupo:
                user.groups.add(Group.objects.get(name=grupo))
