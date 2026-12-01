# productos/historial.py
"""Historial de cambios de un producto — W21 (django-simple-history).

Cada save() o delete() de un Producto deja una copia en HistoricalProducto.
Esta vista compara cada copia con la anterior y muestra qué cambió, quién y
cuándo, resaltando los cambios de precio.

No aparecen aquí los descuentos de stock que hace el webhook de Stripe: se
hacen con .update(F('stock') - n), que es atómico pero no pasa por save().
"""
from decimal import Decimal

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.generic import TemplateView

from .models import Producto

MAX_REGISTROS = 100
TIPOS = {'+': 'Creación', '~': 'Modificación', '-': 'Eliminación'}
CAMPOS_OCULTOS = {'creado'}       # nunca cambia; solo ensuciaría la tabla


def _texto(campo: str, valor, nombres_fk: dict) -> str:
    """Valor legible de un campo histórico."""
    if valor in (None, ''):
        return '—'
    if campo in nombres_fk:
        return nombres_fk[campo].get(valor, f'#{valor} (eliminado)')
    if isinstance(valor, bool):
        return 'Sí' if valor else 'No'
    if isinstance(valor, Decimal):
        return f'${valor:,.2f}'
    return str(valor)


def _nombres_fk(registros) -> dict:
    """{campo: {pk: nombre}} para categoría y proveedor (una consulta c/u)."""
    from proveedores.models import Proveedor

    from .models import Categoria

    ids_cat = {r.categoria_id for r in registros if r.categoria_id}
    ids_prov = {r.proveedor_id for r in registros if r.proveedor_id}
    return {
        'categoria': dict(Categoria.objects.filter(pk__in=ids_cat)
                          .values_list('pk', 'nombre')),
        'proveedor': dict(Proveedor.objects.filter(pk__in=ids_prov)
                          .values_list('pk', 'nombre')),
    }


def anotar_historial(registros: list) -> list:
    """Compara cada registro (más reciente primero) con el anterior.

    Args:
        registros: HistoricalProducto ordenados del más reciente al más
            antiguo. El último solo sirve de base de comparación si la lista
            viene con un elemento extra.

    Returns:
        Lista de dicts con registro, tipo, usuario, motivo, cambios y los
        datos del cambio de precio (anterior, nuevo, variación %).
    """
    etiquetas = {f.name: str(f.verbose_name) for f in Producto._meta.fields}
    nombres_fk = _nombres_fk(registros)
    anotados = []
    for i, registro in enumerate(registros):
        anterior = registros[i + 1] if i + 1 < len(registros) else None
        cambios = []
        precio = None
        if anterior is not None and registro.history_type == '~':
            delta = registro.diff_against(anterior)
            for cambio in delta.changes:
                if cambio.field in CAMPOS_OCULTOS:
                    continue
                if cambio.field == 'imagen':
                    cambios.append({'campo': 'imagen', 'etiqueta': 'Imagen',
                                    'anterior': '', 'nuevo': 'Imagen actualizada'})
                    continue
                cambios.append({
                    'campo':    cambio.field,
                    'etiqueta': etiquetas.get(cambio.field, cambio.field),
                    'anterior': _texto(cambio.field, cambio.old, nombres_fk),
                    'nuevo':    _texto(cambio.field, cambio.new, nombres_fk),
                })
                if cambio.field == 'precio' and cambio.old:
                    variacion = (cambio.new - cambio.old) / cambio.old * 100
                    precio = {'anterior': cambio.old, 'nuevo': cambio.new,
                              'variacion': round(variacion, 1),
                              'sube': cambio.new > cambio.old}
        usuario = registro.history_user
        anotados.append({
            'registro':      registro,
            'tipo':          TIPOS.get(registro.history_type, registro.history_type),
            'tipo_clave':    {'+': 'alta', '~': 'cambio', '-': 'baja'}.get(
                registro.history_type, 'cambio'),
            'usuario':       (usuario.get_full_name() or usuario.get_username())
                             if usuario else 'Sistema',
            'motivo':        registro.history_change_reason or '',
            'cambios':       cambios,
            'sin_cambios':   registro.history_type == '~' and not cambios,
            'precio':        precio,
            'precio_cambio': precio is not None,
            'stock_cambio':  any(c['campo'] == 'stock' for c in cambios),
        })
    return anotados


class HistoricoProductoView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Historial de cambios de un producto con resaltado de precios.

    Requiere poder ver productos (grupos Gerente, Vendedor, Almacén o
    superusuario): el historial muestra quién hizo cada cambio, y el
    registro de cuentas es abierto.
    """

    template_name = 'productos/historico.html'
    permission_required = 'productos.view_producto'

    def get_context_data(self, **kwargs) -> dict:
        ctx = super().get_context_data(**kwargs)
        producto = get_object_or_404(Producto, pk=kwargs['producto_id'])

        # Uno de más para poder comparar el registro número MAX_REGISTROS.
        crudos = list(producto.history.select_related('history_user')
                      .order_by('-history_date', '-history_id')[:MAX_REGISTROS + 1])
        anotados = anotar_historial(crudos)[:MAX_REGISTROS]
        total = producto.history.count()

        # Evolución del precio (de lo más antiguo a lo más reciente) para la gráfica.
        puntos = list(producto.history.order_by('history_date', 'history_id')
                      .values_list('history_date', 'precio'))
        serie, ultimo = [], None
        for fecha, precio in puntos:
            if precio != ultimo:
                serie.append((fecha, precio))
                ultimo = precio
        precio_original = puntos[0][1] if puntos else producto.precio

        ctx.update({
            'producto':        producto,
            'registros':       anotados,
            'total':           total,
            'recortado':       total > MAX_REGISTROS,
            'max_registros':   MAX_REGISTROS,
            'cambios_precio':  sum(1 for r in anotados if r['precio_cambio']),
            'precio_original': precio_original,
            'variacion_total': (round((producto.precio - precio_original)
                                      / precio_original * 100, 1)
                                if precio_original else None),
            'ultima':          anotados[0]['registro'].history_date if anotados else None,
            'grafica_precio':  {
                'labels': [timezone.localtime(f).strftime('%d/%m/%y %H:%M')
                           for f, _ in serie],
                'data':   [float(p) for _, p in serie],
            },
        })
        return ctx
