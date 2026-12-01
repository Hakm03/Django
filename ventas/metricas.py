# ventas/metricas.py
"""Cálculos de ventas compartidos — W19.

Una sola fuente de verdad para el reporte diario (W18), el dashboard (W19)
y los reportes (W20). El ERP tiene DOS canales de venta y siempre se suman:

    online:   Pedido de la tienda (checkout + Stripe). Cuenta solo si está
              cobrado (ESTADOS_COBRADOS). Sus productos viven en
              Pedido.items_snapshot (el checkout crea Pedido, nunca Venta).
    internas: Venta + DetalleVenta (módulo de ventas / admin).

Las fechas son días locales (America/Mexico_City). Para Pedido se usa
fecha_pedido, igual que el reporte de W18.
"""
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.db.models.functions import TruncDate

# Estados de Pedido que significan dinero cobrado.
ESTADOS_COBRADOS = ('pagado', 'enviado', 'entregado')

CERO = Decimal('0.00')

SUBTOTAL_DETALLE = ExpressionWrapper(
    F('cantidad') * F('precio_unitario'),
    output_field=DecimalField(max_digits=12, decimal_places=2),
)


def filas_snapshot(snapshot) -> list:
    """Normaliza Pedido.items_snapshot a filas con Decimal.

    Tolera datos incompletos: un item con precio o cantidad inválidos
    cuenta como precio 0 y cantidad 1 en vez de romper el cálculo.

    Returns:
        [{'producto_id', 'nombre', 'cantidad': int, 'precio': Decimal,
          'subtotal': Decimal}, ...]
    """
    filas = []
    for item in snapshot or []:
        try:
            precio = Decimal(str(item.get('precio', '0')))
            cantidad = int(item.get('cantidad', 1))
        except (InvalidOperation, ValueError, TypeError, AttributeError):
            precio, cantidad = Decimal('0'), 1
        if not precio.is_finite():
            precio = Decimal('0')
        filas.append({
            'producto_id': item.get('producto_id') if isinstance(item, dict) else None,
            'nombre':      item.get('nombre', '?') if isinstance(item, dict) else '?',
            'cantidad':    cantidad,
            'precio':      precio,
            'subtotal':    precio * cantidad,
        })
    return filas


# ── Consultas base ───────────────────────────────────────────────────────

def pedidos_cobrados(desde: date, hasta: date):
    """Pedidos de la tienda cobrados con fecha_pedido entre desde y hasta."""
    from ventas.models import Pedido
    return Pedido.objects.filter(
        fecha_pedido__date__gte=desde,
        fecha_pedido__date__lte=hasta,
        estado__in=ESTADOS_COBRADOS,
    )


def detalles_internos(desde: date, hasta: date):
    """Líneas de ventas internas cuya venta cae entre desde y hasta."""
    from ventas.models import DetalleVenta
    return DetalleVenta.objects.filter(
        venta__fecha__date__gte=desde,
        venta__fecha__date__lte=hasta,
    )


# ── Totales ──────────────────────────────────────────────────────────────

def monto_online(desde: date, hasta: date) -> Decimal:
    return (pedidos_cobrados(desde, hasta)
            .aggregate(t=Sum('total_pagado'))['t'] or CERO)


def monto_internas(desde: date, hasta: date) -> Decimal:
    return (detalles_internos(desde, hasta)
            .aggregate(t=Sum(SUBTOTAL_DETALLE))['t'] or CERO)


def monto_vendido(desde: date, hasta: date) -> Decimal:
    """Total vendido en el rango: tienda cobrada + ventas internas."""
    return monto_online(desde, hasta) + monto_internas(desde, hasta)


def ventas_por_dia(desde: date, hasta: date) -> list:
    """Monto vendido por día (ambos canales), incluyendo días en cero.

    Dos consultas agrupadas (una por canal) en vez de una por día.

    Returns:
        [(date, Decimal), ...] en orden cronológico.
    """
    por_dia = {}
    online = (pedidos_cobrados(desde, hasta)
              .annotate(dia=TruncDate('fecha_pedido'))
              .values('dia').annotate(t=Sum('total_pagado')))
    for fila in online:
        por_dia[fila['dia']] = por_dia.get(fila['dia'], CERO) + (fila['t'] or CERO)

    internas = (detalles_internos(desde, hasta)
                .annotate(dia=TruncDate('venta__fecha'))
                .values('dia').annotate(t=Sum(SUBTOTAL_DETALLE)))
    for fila in internas:
        por_dia[fila['dia']] = por_dia.get(fila['dia'], CERO) + (fila['t'] or CERO)

    dias = (hasta - desde).days + 1
    return [(desde + timedelta(days=i), por_dia.get(desde + timedelta(days=i), CERO))
            for i in range(dias)]


# ── Productos y categorías ───────────────────────────────────────────────

def _acumulado_por_producto(desde: date, hasta: date) -> dict:
    """{clave: {'nombre', 'producto_id', 'unidades', 'ingreso'}} de ambos canales.

    Ventas internas: agregadas en SQL. Tienda: se recorre items_snapshot
    (es JSON, no se puede agregar en SQL de forma portable).
    """
    acumulado = {}

    internas = (
        detalles_internos(desde, hasta)
        .values('producto_id', nombre=F('producto__nombre'))
        .annotate(unidades=Sum('cantidad'), ingreso=Sum(SUBTOTAL_DETALLE))
    )
    for fila in internas:
        dato = acumulado.setdefault(fila['nombre'], {
            'nombre': fila['nombre'], 'producto_id': fila['producto_id'],
            'unidades': 0, 'ingreso': CERO})
        dato['unidades'] += fila['unidades'] or 0
        dato['ingreso'] += fila['ingreso'] or CERO

    for pedido in pedidos_cobrados(desde, hasta).only('items_snapshot'):
        for item in filas_snapshot(pedido.items_snapshot):
            dato = acumulado.setdefault(item['nombre'], {
                'nombre': item['nombre'], 'producto_id': item['producto_id'],
                'unidades': 0, 'ingreso': CERO})
            dato['unidades'] += item['cantidad']
            dato['ingreso'] += item['subtotal']
            if dato['producto_id'] is None:
                dato['producto_id'] = item['producto_id']
    return acumulado


def top_productos(desde: date, hasta: date, n: int = 5) -> list:
    """Los n productos con más ingreso en el rango (ambos canales).

    Returns:
        [{'nombre', 'unidades': int, 'ingreso': Decimal}, ...]
    """
    filas = sorted(_acumulado_por_producto(desde, hasta).values(),
                   key=lambda d: d['ingreso'], reverse=True)[:n]
    return [{'nombre': d['nombre'], 'unidades': d['unidades'],
             'ingreso': d['ingreso']} for d in filas]


def ventas_por_categoria(desde: date, hasta: date) -> list:
    """Ingreso por categoría en el rango (ambos canales), de mayor a menor.

    Los productos de la tienda se ubican por producto_id del snapshot; si el
    producto ya no existe, cuentan como 'Sin categoría'.

    Returns:
        [{'categoria': str, 'ingreso': Decimal}, ...]
    """
    from productos.models import Producto

    acumulado = _acumulado_por_producto(desde, hasta)
    ids = {d['producto_id'] for d in acumulado.values() if d['producto_id']}
    categoria_de = dict(
        Producto.objects.filter(pk__in=ids)
        .values_list('pk', 'categoria__nombre'))

    por_categoria = {}
    for dato in acumulado.values():
        nombre = categoria_de.get(dato['producto_id']) or 'Sin categoría'
        por_categoria[nombre] = por_categoria.get(nombre, CERO) + dato['ingreso']
    return [{'categoria': c, 'ingreso': t}
            for c, t in sorted(por_categoria.items(), key=lambda kv: kv[1],
                               reverse=True)]


def conteo_operaciones(desde: date, hasta: date) -> dict:
    """Cuántos pedidos cobrados y ventas internas (con productos) hubo."""
    from ventas.models import Venta
    internas = (Venta.objects
                .filter(fecha__date__gte=desde, fecha__date__lte=hasta,
                        detalles__isnull=False)
                .aggregate(n=Count('pk', distinct=True))['n'])
    return {'pedidos': pedidos_cobrados(desde, hasta).count(),
            'internas': internas}
