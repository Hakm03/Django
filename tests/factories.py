"""Factories con datos realistas para los tests del ERP (W22).

factory_boy + Faker (es_MX). Campos copiados de los modelos reales.

Uso:
    from tests.factories import ProductoFactory, VentaConDetallesFactory

    prod   = ProductoFactory()                       # datos aleatorios
    barato = ProductoFactory(precio=Decimal('10'))   # sobrescribir un campo
    venta  = VentaConDetallesFactory(detalles=3)     # venta con 3 líneas
    lote   = ProductoFactory.create_batch(10, stock=0)
"""
from decimal import Decimal

import factory
from factory import Faker, SubFactory, fuzzy
from factory.django import DjangoModelFactory

from clientes.models import Cliente
from productos.models import Categoria, Producto
from proveedores.models import Proveedor
from ventas.models import DetalleVenta, Pedido, Venta

LOCALE = 'es_MX'


class CategoriaFactory(DjangoModelFactory):
    class Meta:
        model = Categoria
        django_get_or_create = ('nombre',)   # nombre es único

    nombre = factory.Sequence(lambda n: f'Categoría {n}')
    descripcion = Faker('sentence', nb_words=6, locale=LOCALE)


class ProveedorFactory(DjangoModelFactory):
    class Meta:
        model = Proveedor

    nombre = Faker('company', locale=LOCALE)
    contacto = Faker('name', locale=LOCALE)
    correo = factory.Sequence(lambda n: f'proveedor{n}@erp-test.com')   # único
    telefono = Faker('numerify', text='##########')                     # ≤ 20
    activo = True


class ProductoFactory(DjangoModelFactory):
    class Meta:
        model = Producto

    nombre = Faker('catch_phrase', locale=LOCALE)
    precio = fuzzy.FuzzyDecimal(50, 5000, precision=2)
    stock = fuzzy.FuzzyInteger(10, 100)
    categoria = SubFactory(CategoriaFactory)
    proveedor = SubFactory(ProveedorFactory)
    activo = True


class ProductoBajoStockFactory(ProductoFactory):
    """Stock crítico (< 5), el mismo umbral del dashboard y la alerta."""
    stock = fuzzy.FuzzyInteger(0, 4)


class ClienteFactory(DjangoModelFactory):
    class Meta:
        model = Cliente

    nombre = Faker('name', locale=LOCALE)
    correo = factory.Sequence(lambda n: f'cliente{n}@erp-test.com')     # único
    telefono = Faker('numerify', text='##########')
    activo = True


class VentaFactory(DjangoModelFactory):
    """Encabezado de venta interna, sin líneas."""

    class Meta:
        model = Venta

    cliente = SubFactory(ClienteFactory)


class DetalleVentaFactory(DjangoModelFactory):
    class Meta:
        model = DetalleVenta

    venta = SubFactory(VentaFactory)
    producto = SubFactory(ProductoFactory)
    cantidad = fuzzy.FuzzyInteger(1, 5)
    precio_unitario = factory.LazyAttribute(lambda o: o.producto.precio)


class VentaConDetallesFactory(VentaFactory):
    """Venta con N líneas: VentaConDetallesFactory(detalles=3)."""

    @factory.post_generation
    def detalles(self, create, extracted, **kwargs):
        if create:
            DetalleVentaFactory.create_batch(extracted or 2, venta=self, **kwargs)


class PedidoFactory(DjangoModelFactory):
    """Pedido de la tienda. items_snapshot coherente con total_pagado.

    PedidoFactory(producto=p, cantidad=2) arma el snapshot con ese producto.
    """

    class Meta:
        model = Pedido
        exclude = ('producto', 'cantidad')

    producto = SubFactory(ProductoFactory)
    cantidad = 1
    numero_pedido = factory.Sequence(lambda n: f'PED-TEST-{n:04d}')
    cliente = SubFactory(ClienteFactory)
    estado = 'pendiente'
    items_snapshot = factory.LazyAttribute(lambda o: [{
        'producto_id': o.producto.pk, 'nombre': o.producto.nombre,
        'cantidad': o.cantidad, 'precio': str(o.producto.precio)}])
    total_pagado = factory.LazyAttribute(
        lambda o: (o.producto.precio * o.cantidad).quantize(Decimal('0.01')))
    correo_enviado = False
