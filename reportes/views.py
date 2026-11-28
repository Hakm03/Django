# reportes/views.py
"""Vistas de la app reportes — W19 (dashboard) y W20 (reportes y exportación).

DashboardView calcula 5 KPIs y 3 datasets para Chart.js y guarda el
resultado en caché 5 minutos (Redis DB /1 en Render, memoria en local).
Todas las cifras de venta salen de ventas/metricas.py, la misma fuente que
el reporte diario por correo de W18: tienda cobrada + ventas internas.

W20: reporte filtrable por canal (ventas internas / tienda en línea) con
exportación a Excel o PDF; los reportes grandes se generan con Celery y se
descargan por una vista protegida.

Acceso: solo quien puede ver pedidos (grupo Gerente y superusuario). El
registro de cuentas es abierto, así que iniciar sesión no basta para ver
el dinero del negocio.
"""
import logging
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.cache import cache
from django.db.models import Sum
from django.http import FileResponse, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.generic import ListView, TemplateView

from . import exports
from .models import ExportacionReporte

logger = logging.getLogger(__name__)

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


# ═══ W20: reporte filtrable y exportación adaptativa ═══════════════════════

PARAMETROS_NO_FILTRO = ('page', 'formato')


def _canal(params) -> str:
    canal = params.get('canal', 'internas')
    return canal if canal in exports.CANALES else 'internas'


def _sin(params, *claves):
    """Copia de los parámetros GET sin las claves indicadas."""
    copia = params.copy()
    for clave in claves:
        copia.pop(clave, None)
    return copia


def _monto_total(canal: str, queryset):
    """Suma del reporte filtrado completo (no solo de la página visible)."""
    from ventas.metricas import CERO, SUBTOTAL_DETALLE
    from ventas.models import DetalleVenta

    if canal == 'online':
        return queryset.aggregate(t=Sum('total_pagado'))['t'] or CERO
    return (DetalleVenta.objects
            .filter(venta__in=queryset.values('pk'))
            .aggregate(t=Sum(SUBTOTAL_DETALLE))['t'] or CERO)


class ReporteVentasView(LoginRequiredMixin, PermissionRequiredMixin, ListView):
    """Reporte de ventas filtrable, por canal (internas / tienda en línea)."""

    template_name = 'reportes/reporte_ventas.html'
    permission_required = PERMISO_REPORTES
    paginate_by = 25

    def get_queryset(self):
        self.canal = _canal(self.request.GET)
        self.filtro, qs = exports.queryset_reporte(self.canal, self.request.GET)
        return qs

    def get_context_data(self, **kwargs) -> dict:
        ctx = super().get_context_data(**kwargs)
        filtros = _sin(self.request.GET, *PARAMETROS_NO_FILTRO)
        filtros['canal'] = self.canal
        ctx.update({
            'filtro':         self.filtro,
            'canal':          self.canal,
            'filas':          list(exports.filas_reporte(self.canal,
                                                         ctx['object_list'])),
            'total_filtrado': ctx['paginator'].count,
            'monto_total':    f'{_monto_total(self.canal, self.object_list):.2f}',
            # Paginación y botones de exportar conservan los filtros (sin 'page').
            'qs_filtros':     filtros.urlencode(),
            # Pestañas: conservan fechas y cliente, no lo propio de cada canal.
            'qs_comun':       _sin(filtros, 'canal', 'producto', 'estado').urlencode(),
            'umbral_async':   exports.UMBRAL_ASYNC,
            'max_filas_pdf':  exports.MAX_FILAS_PDF,
            'hay_filtros':    any(k != 'canal' and v for k, v in filtros.items()),
        })
        return ctx


@login_required
@permission_required(PERMISO_REPORTES, raise_exception=True)
def exportar_reporte(request):
    """Exporta el reporte filtrado a Excel o PDF.

    ≤ UMBRAL_ASYNC registros → descarga inmediata.
    >  UMBRAL_ASYNC registros → se genera con Celery y se avisa por correo.
    PDF con más de MAX_FILAS_PDF registros → se rechaza (usar Excel).
    """
    formato = request.GET.get('formato', '')
    canal = request.GET.get('canal', 'internas')
    if formato not in exports.FORMATOS or canal not in exports.CANALES:
        return HttpResponseBadRequest('Formato o canal no válido.',
                                      content_type='text/plain; charset=utf-8')

    filtros = _sin(request.GET, *PARAMETROS_NO_FILTRO)
    filtros['canal'] = canal
    filtro, queryset = exports.queryset_reporte(canal, request.GET)
    total = queryset.count()

    if formato == 'pdf' and total > exports.MAX_FILAS_PDF:
        messages.warning(
            request,
            f'Son {total} registros: el PDF admite hasta {exports.MAX_FILAS_PDF}. '
            'Exporta en Excel o acota el rango de fechas.')
        return redirect(f"{reverse('reportes:reporte_ventas')}?{filtros.urlencode()}")

    if total > exports.UMBRAL_ASYNC:
        return _exportar_en_segundo_plano(request, canal, formato, filtros, total)

    nombre = exports.nombre_archivo(canal, formato)
    if formato == 'excel':
        respuesta = HttpResponse(
            exports.generar_excel(canal, queryset),
            content_type=('application/vnd.openxmlformats-officedocument.'
                          'spreadsheetml.sheet'))
    else:
        try:
            pdf = exports.generar_pdf(canal, queryset,
                                      exports.describir_filtros(filtro))
        except (ImportError, OSError):
            logger.exception('WeasyPrint no está disponible en este servidor')
            return HttpResponse(
                'El generador de PDF no está disponible en este servidor. '
                'Exporta en Excel.', status=503,
                content_type='text/plain; charset=utf-8')
        respuesta = HttpResponse(pdf, content_type='application/pdf')
    respuesta['Content-Disposition'] = f'attachment; filename="{nombre}"'
    return respuesta


def _exportar_en_segundo_plano(request, canal, formato, filtros, total):
    from .tasks import generar_exportacion_async

    exportacion = ExportacionReporte.objects.create(
        usuario=request.user, canal=canal, formato=formato,
        filtros=filtros.dict(), filas=total)
    try:
        generar_exportacion_async.delay(exportacion.pk)
    except Exception:
        logger.exception('No se pudo encolar la exportación %s (¿Redis?).',
                         exportacion.pk)
        exportacion.error = ('No se pudo iniciar la exportación en segundo '
                             'plano. Intenta de nuevo en unos minutos.')
        exportacion.save(update_fields=['error'])
    else:
        messages.info(request, f'Tu reporte tiene {total} registros: se está '
                               'generando en segundo plano.')
    return redirect('reportes:exportacion_en_proceso',
                    exportacion_id=exportacion.pk)


def _exportacion_propia(request, exportacion_id):
    # Solo el dueño la ve; a los demás les responde 404 (no revela que existe).
    return get_object_or_404(ExportacionReporte, pk=exportacion_id,
                             usuario=request.user)


@login_required
@permission_required(PERMISO_REPORTES, raise_exception=True)
def exportacion_en_proceso(request, exportacion_id: int):
    """Página de espera; se recarga sola mientras la exportación no termina."""
    exportacion = _exportacion_propia(request, exportacion_id)
    return render(request, 'reportes/exportacion_en_proceso.html', {
        'exportacion': exportacion,
        'pendiente':   not exportacion.completado and not exportacion.error,
    })


@login_required
@permission_required(PERMISO_REPORTES, raise_exception=True)
def descargar_exportacion(request, exportacion_id: int):
    """Descarga protegida: nunca se enlaza la URL pública de /media/."""
    exportacion = _exportacion_propia(request, exportacion_id)
    if not exportacion.completado or not exportacion.archivo:
        return redirect('reportes:exportacion_en_proceso',
                        exportacion_id=exportacion.pk)
    try:
        archivo = exportacion.archivo.open('rb')
    except OSError:
        # Render: el disco se borra en cada reinicio o despliegue.
        exportacion.completado = False
        exportacion.error = ('El archivo ya no está disponible en el servidor. '
                             'Vuelve a exportar el reporte.')
        exportacion.save(update_fields=['completado', 'error'])
        return redirect('reportes:exportacion_en_proceso',
                        exportacion_id=exportacion.pk)
    return FileResponse(
        archivo, as_attachment=True,
        filename=(f'reporte_{exportacion.canal}_{exportacion.creado:%Y-%m-%d}'
                  f'_{exportacion.pk}.{exportacion.extension}'))
