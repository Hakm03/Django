# reportes/filters.py
"""Filtros del reporte de ventas — W20.

El ERP tiene dos canales y cada uno tiene su filtro:
    internas → VentaReporteFilter  (Venta / DetalleVenta)
    online   → PedidoReporteFilter (Pedido de la tienda; productos en items_snapshot)

Los dos usan los mismos nombres de parámetro (fecha_after, fecha_before,
cliente) para que los filtros se conserven al cambiar de pestaña.
"""
import django_filters
from django import forms

from clientes.models import Cliente
from productos.models import Producto
from ventas.models import Pedido, Venta


def _widget_fecha():
    # DateRangeWidget (no RangeWidget): sus parámetros son fecha_after y
    # fecha_before. Con RangeWidget serían fecha_min/fecha_max.
    return django_filters.widgets.DateRangeWidget(
        attrs={'type': 'date', 'class': 'erp-input'})


def _clientes(request=None):
    # Todos, no solo activos: un cliente dado de baja tiene ventas históricas.
    return Cliente.objects.order_by('nombre')


class VentaReporteFilter(django_filters.FilterSet):
    """Ventas internas por rango de fechas, cliente y producto."""

    fecha = django_filters.DateFromToRangeFilter(
        field_name='fecha', label='Rango de fechas', widget=_widget_fecha())
    cliente = django_filters.ModelChoiceFilter(
        queryset=_clientes, label='Cliente', empty_label='Todos los clientes',
        widget=forms.Select(attrs={'class': 'erp-input'}))
    producto = django_filters.ModelChoiceFilter(
        field_name='detalles__producto',
        queryset=lambda request=None: Producto.objects.order_by('nombre'),
        label='Producto', empty_label='Todos los productos',
        distinct=True,   # una venta con 2 líneas del producto no se duplica
        widget=forms.Select(attrs={'class': 'erp-input'}))

    class Meta:
        model = Venta
        fields = ['fecha', 'cliente', 'producto']


class PedidoReporteFilter(django_filters.FilterSet):
    """Pedidos de la tienda por rango de fechas, cliente y estado.

    Por defecto (sin elegir estado) muestra solo los COBRADOS, para que el
    total coincida con el dashboard y el reporte diario.
    """

    ESTADO_COBRADOS = 'cobrados'

    fecha = django_filters.DateFromToRangeFilter(
        field_name='fecha_pedido', label='Rango de fechas', widget=_widget_fecha())
    cliente = django_filters.ModelChoiceFilter(
        queryset=_clientes, label='Cliente', empty_label='Todos los clientes',
        widget=forms.Select(attrs={'class': 'erp-input'}))
    estado = django_filters.ChoiceFilter(
        choices=[('cobrados', 'Cobrados (pagado, enviado, entregado)')]
        + Pedido.ESTADO_CHOICES
        + [('todos', 'Todos (con pendientes y cancelados)')],
        label='Estado', empty_label=None, method='filtrar_estado',
        widget=forms.Select(attrs={'class': 'erp-input'}))

    class Meta:
        model = Pedido
        fields = ['fecha', 'cliente', 'estado']

    def filtrar_estado(self, queryset, name, value):
        from ventas.metricas import ESTADOS_COBRADOS
        if value == 'todos':
            return queryset
        if value in ('', None, self.ESTADO_COBRADOS):
            return queryset.filter(estado__in=ESTADOS_COBRADOS)
        return queryset.filter(estado=value)

    @property
    def qs(self):
        # Sin parámetro 'estado' el ChoiceFilter no se ejecuta: aplicamos el
        # valor por defecto (cobrados) a mano.
        # Un estado inválido en la URL también cae en el valor por defecto.
        qs = super().qs
        if not getattr(self.form, 'cleaned_data', {}).get('estado'):
            qs = self.filtrar_estado(qs, 'estado', self.ESTADO_COBRADOS)
        return qs
