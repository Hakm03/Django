# reportes/views.py
"""Vistas de la app reportes — W19 (dashboard de KPIs).

DashboardView calcula 5 KPIs y 3 datasets para Chart.js y guarda el
resultado en caché 5 minutos (Redis DB /1 en Render, memoria en local).
Todas las cifras de venta salen de ventas/metricas.py, la misma fuente que
el reporte diario por correo de W18: tienda cobrada + ventas internas.

Acceso: solo quien puede ver pedidos (grupo Gerente y superusuario). El
registro de cuentas es abierto, así que iniciar sesión no basta para ver
el dinero del negocio.
"""
from datetime import timedelta

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.cache import cache
from django.utils import timezone
from django.views.generic import TemplateView

CACHE_KEY_DASHBOARD = 'dashboard_kpis_v1'
CACHE_TTL_SEGUNDOS = 300            # 5 minutos
DIAS_GRAFICA = 7                    # gráfica de línea: últimos 7 días
DIAS_RANKING = 30                   # top productos y categorías: 30 días
UMBRAL_STOCK_CRITICO = 5            # igual que la alerta de stock de W17/W18
PERMISO_REPORTES = 'ventas.view_pedido'


def _calcular_kpis() -> dict:
    """Calcula los 5 KPIs y los 3 datasets del dashboard.

    Es costosa (varias consultas), por eso se llama a través de
    cache.get_or_set(). Devuelve solo tipos simples (str, int, float, list)
    para que se pueda guardar en Redis y pasar a json_script.
    """
    from clientes.models import Cliente
    from productos.models import Producto
    from ventas import metricas
    from ventas.models import Pedido

    hoy = timezone.localdate()
    inicio_mes = hoy.replace(day=1)
    inicio_grafica = hoy - timedelta(days=DIAS_GRAFICA - 1)
    inicio_ranking = hoy - timedelta(days=DIAS_RANKING - 1)

    por_dia = metricas.ventas_por_dia(inicio_grafica, hoy)
    top = metricas.top_productos(inicio_ranking, hoy, n=5)
    categorias = metricas.ventas_por_categoria(inicio_ranking, hoy)

    return {
        # KPIs (texto con 2 decimales para mostrar el dinero exacto)
        'ventas_dia_total':   f'{metricas.monto_vendido(hoy, hoy):.2f}',
        'clientes_nuevos':    Cliente.objects.filter(creado__date=hoy).count(),
        'stock_critico':      Producto.objects.filter(
            activo=True, stock__lt=UMBRAL_STOCK_CRITICO).count(),
        'pedidos_pendientes': Pedido.objects.filter(estado='pendiente').count(),
        'revenue_mensual':    f'{metricas.monto_vendido(inicio_mes, hoy):.2f}',
        # Datasets para Chart.js (float: JSON no conoce Decimal)
        'chart_dias': {
            'labels': [dia.strftime('%d/%m') for dia, _ in por_dia],
            'data':   [float(monto) for _, monto in por_dia],
        },
        'chart_productos': {
            'labels': [p['nombre'] for p in top],
            'data':   [float(p['ingreso']) for p in top],
        },
        'chart_categorias': {
            'labels': [c['categoria'] for c in categorias],
            'data':   [float(c['ingreso']) for c in categorias],
        },
        'calculado_en': timezone.localtime().strftime('%d/%m/%Y %H:%M'),
    }


class DashboardView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Dashboard con 5 KPIs y 3 gráficas, cacheado 5 minutos.

    Sin sesión → login. Con sesión pero sin permiso → 403.
    """

    template_name = 'reportes/dashboard.html'
    permission_required = PERMISO_REPORTES

    def get_context_data(self, **kwargs) -> dict:
        ctx = super().get_context_data(**kwargs)
        # Si la clave existe y no expiró, NO se recalcula. Ojo: get_or_set no
        # es atómico; con dos peticiones simultáneas y caché vacía se puede
        # calcular dos veces. Para un dashboard no importa.
        kpis = cache.get_or_set(CACHE_KEY_DASHBOARD, _calcular_kpis,
                                CACHE_TTL_SEGUNDOS)
        ctx.update(kpis)
        ctx['cache_ttl_minutos'] = CACHE_TTL_SEGUNDOS // 60
        ctx['dias_grafica'] = DIAS_GRAFICA
        ctx['dias_ranking'] = DIAS_RANKING
        ctx['umbral_stock'] = UMBRAL_STOCK_CRITICO
        return ctx
