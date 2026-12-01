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
from django.db.models import Count, Sum
from django.http import FileResponse, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST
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

PARAMETROS_NO_FILTRO = ('page', 'formato', 'papel')
MAX_DESTINATARIOS = 5          # «Enviar por correo»: evita usar el ERP para spam
MAX_ENVIOS_POR_HORA = 10       # por usuario


def _canal(params) -> str:
    canal = params.get('canal', 'internas')
    return canal if canal in exports.CANALES else 'internas'


def _sin(params, *claves):
    """Copia de los parámetros GET sin las claves indicadas."""
    copia = params.copy()
    for clave in claves:
        copia.pop(clave, None)
    return copia


MAX_PENDIENTES_PANEL = 10


def _filtros_de(params, canal: str):
    """Parámetros del reporte (sin paginación ni formato) con el canal fijo."""
    filtros = _sin(params, *PARAMETROS_NO_FILTRO)
    filtros['canal'] = canal
    return filtros


def _estado_elegido(filtro) -> str:
    form = filtro.form
    if form.is_valid() and form.cleaned_data.get('estado'):
        return form.cleaned_data['estado']
    return 'cobrados'


def _panel_pendientes(canal: str, filtro, filtros) -> dict | None:
    """Pedidos pendientes de pago, mostrados APARTE del reporte de la tienda.

    Solo aparece en la pestaña de la tienda y cuando el estado elegido no
    los incluye ya en la tabla principal ('pendiente' o 'todos').
    """
    if canal != 'online' or _estado_elegido(filtro) in ('pendiente', 'todos'):
        return None
    qs = exports.pendientes_de_pago(filtros)
    resumen = qs.order_by().aggregate(n=Count('pk'), monto=Sum('total_pagado'))
    if not resumen['n']:
        return None
    ver_todos = _sin(filtros, 'estado')
    ver_todos['estado'] = 'pendiente'
    return {
        'filas':      list(exports.filas_reporte('online', qs[:MAX_PENDIENTES_PANEL])),
        'cantidad':   resumen['n'],
        'monto':      f"{resumen['monto'] or 0:.2f}",
        'qs_ver_todos': ver_todos.urlencode(),
    }


def _contexto_reporte(canal: str, filtro, queryset, filtros) -> dict:
    """Datos comunes de la página del reporte y de su vista previa."""
    resumen = exports.resumen_montos(canal, queryset)
    return {
        'filtro':         filtro,
        'canal':          canal,
        'canal_texto':    'Tienda en línea' if canal == 'online' else 'Ventas internas',
        'monto_total':    f"{resumen['total']:.2f}",
        'resumen':        resumen,
        'totales':        exports.filas_de_totales(resumen),
        'pendientes':     _panel_pendientes(canal, filtro, filtros),
        'qs_filtros':     filtros.urlencode(),
        # Campos ocultos del formulario «Enviar por correo».
        'filtros_ocultos': [(k, v) for k, v in filtros.items()
                            if k in exports.PARAMETROS_FILTRO and v],
        'umbral_async':   exports.UMBRAL_ASYNC,
        'max_filas_pdf':  exports.MAX_FILAS_PDF,
        'max_filas_correo': exports.MAX_FILAS_CORREO,
        'max_destinatarios': MAX_DESTINATARIOS,
        'horas_espera_stripe': exports.HORAS_ESPERA_STRIPE,
    }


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
        filtros = _filtros_de(self.request.GET, self.canal)
        ctx.update(_contexto_reporte(self.canal, self.filtro, self.object_list,
                                     filtros))
        ctx.update({
            'filas':          list(exports.filas_reporte(self.canal,
                                                         ctx['object_list'])),
            'total_filtrado': ctx['paginator'].count,
            # Pestañas: conservan fechas y cliente, no lo propio de cada canal.
            'qs_comun':       _sin(filtros, 'canal', 'producto', 'estado').urlencode(),
            'hay_filtros':    any(k != 'canal' and v for k, v in filtros.items()),
            'origen':         'reporte',
        })
        return ctx


# Hojas para imprimir la vista previa. La llave llega por ?papel= y SOLO se
# usa para buscar en este diccionario.
PAPELES_REPORTE = {
    'a4h':    {'etiqueta': 'A4 horizontal', 'detalle': '297 × 210 mm',
               'pagina': 'A4 landscape', 'margen': '12mm', 'ancho': '297mm',
               'ancho_impresion': '100%', 'fuente': '9pt'},
    'cartah': {'etiqueta': 'Carta horizontal', 'detalle': '279 × 216 mm',
               'pagina': 'letter landscape', 'margen': '12mm', 'ancho': '279mm',
               'ancho_impresion': '100%', 'fuente': '9pt'},
    'a4':     {'etiqueta': 'A4 vertical', 'detalle': '210 × 297 mm',
               'pagina': 'A4', 'margen': '12mm', 'ancho': '210mm',
               'ancho_impresion': '100%', 'fuente': '8.5pt'},
    'carta':  {'etiqueta': 'Carta vertical', 'detalle': '216 × 279 mm',
               'pagina': 'letter', 'margen': '12mm', 'ancho': '216mm',
               'ancho_impresion': '100%', 'fuente': '8.5pt'},
}


@login_required
@permission_required(PERMISO_REPORTES, raise_exception=True)
def vista_previa_reporte(request):
    """Vista previa del reporte filtrado: Imprimir ▾, Exportar ▾ y Enviar por correo.

    Muestra hasta MAX_FILAS_VISTA_PREVIA registros; los totales siempre son
    del reporte completo.
    """
    from configuracion.models import ConfiguracionERP

    papel = request.GET.get('papel', 'a4h').strip().lower()
    if papel not in PAPELES_REPORTE:
        return HttpResponseBadRequest(
            'Papel no válido. Permitidos: ' + ', '.join(PAPELES_REPORTE) + '.',
            content_type='text/plain; charset=utf-8')

    canal = _canal(request.GET)
    filtros = _filtros_de(request.GET, canal)
    filtro, queryset = exports.queryset_reporte(canal, request.GET)
    total = queryset.count()
    limite = exports.MAX_FILAS_VISTA_PREVIA

    def _url(formato):
        return f"{reverse('reportes:exportar')}?{filtros.urlencode()}&formato={formato}"

    formatos = [
        {'etiqueta': 'PDF', 'detalle': ('Documento (.pdf)' if total <= limite
                                        else f'Solo hasta {limite} registros'),
         'url': _url('pdf')},
        {'etiqueta': 'Excel', 'detalle': 'Hoja de cálculo (.xlsx)', 'url': _url('excel')},
        {'etiqueta': 'CSV', 'detalle': 'Texto separado por comas (.csv)', 'url': _url('csv')},
    ]
    ctx = _contexto_reporte(canal, filtro, queryset, filtros)
    ctx.update({
        'filas':          list(exports.filas_reporte(canal, queryset[:limite])),
        'total_filtrado': total,
        'recortado':      total > limite,
        'limite_vista':   limite,
        'descripcion_filtros': exports.describir_filtros(filtro),
        'empresa':        ConfiguracionERP.get_instance(),
        'emitido':        timezone.localtime(),
        'papel_info':     PAPELES_REPORTE[papel],
        'vp_titulo':      f'Reporte de ventas · {ctx["canal_texto"]} — vista previa',
        'vp_correo':      True,
        'hojas_js': {
            'actual': papel,
            'clave_guardado': 'erp_hoja_reporte_ventas',
            'hojas': PAPELES_REPORTE,
        },
        'formatos':       formatos,
        'origen':         'vista_previa',
        'url_volver':     f"{reverse('reportes:reporte_ventas')}?{filtros.urlencode()}",
    })
    return render(request, 'reportes/reporte_vista_previa.html', ctx)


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

    filtros = _filtros_de(request.GET, canal)
    filtro, queryset = exports.queryset_reporte(canal, request.GET)
    total = queryset.count()

    if formato == 'pdf' and total > exports.MAX_FILAS_PDF:
        messages.warning(
            request,
            f'Son {total} registros: el PDF admite hasta {exports.MAX_FILAS_PDF}. '
            'Exporta en Excel o CSV, o acota el rango de fechas.')
        return redirect(f"{reverse('reportes:reporte_ventas')}?{filtros.urlencode()}")

    if total > exports.UMBRAL_ASYNC and formato in exports.FORMATOS_ASYNC:
        return _exportar_en_segundo_plano(request, canal, formato, filtros, total)

    try:
        contenido = exports.generar_archivo(canal, formato, queryset, filtro)
    except (ImportError, OSError):
        logger.exception('WeasyPrint no está disponible en este servidor')
        return HttpResponse(
            'El generador de PDF no está disponible en este servidor. '
            'Exporta en Excel o CSV.', status=503,
            content_type='text/plain; charset=utf-8')
    respuesta = HttpResponse(contenido, content_type=exports.TIPOS_CONTENIDO[formato])
    respuesta['Content-Disposition'] = (
        f'attachment; filename="{exports.nombre_archivo(canal, formato)}"')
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


# ═══ W20 (ampliación): enviar el reporte por correo ═══════════════════════

def _volver(origen: str, filtros) -> str:
    """URL a la que se regresa después de enviar (lista blanca de orígenes)."""
    nombre = ('reportes:vista_previa' if origen == 'vista_previa'
              else 'reportes:reporte_ventas')
    return f'{reverse(nombre)}?{filtros.urlencode()}'


def _cupo_de_envios(usuario) -> bool:
    """True si el usuario aún puede enviar correos esta hora (y lo cuenta)."""
    clave = f'reportes_envios_correo_{usuario.pk}'
    if cache.add(clave, 1, 3600):
        return True
    try:
        usados = cache.incr(clave)
    except ValueError:              # la clave caducó entre add() e incr()
        cache.set(clave, 1, 3600)
        return True
    return usados <= MAX_ENVIOS_POR_HORA


@login_required
@permission_required(PERMISO_REPORTES, raise_exception=True)
@require_POST
def enviar_reporte_correo(request):
    """Envía el reporte filtrado como adjunto a los correos que elija el usuario.

    El archivo se genera en Celery (en local, modo EAGER: al momento).
    Límites: MAX_DESTINATARIOS por envío, MAX_ENVIOS_POR_HORA por usuario,
    MAX_FILAS_PDF para PDF y MAX_FILAS_CORREO para Excel/CSV.
    """
    from django.http import QueryDict

    from .forms import EnviarReporteForm
    from .tasks import enviar_reporte_por_correo

    canal = _canal(request.POST)
    filtros = QueryDict(mutable=True)
    for clave in exports.PARAMETROS_FILTRO:
        valor = request.POST.get(clave, '').strip()
        if valor:
            filtros[clave] = valor
    filtros['canal'] = canal
    volver = _volver(request.POST.get('origen', ''), filtros)

    form = EnviarReporteForm(request.POST, max_destinatarios=MAX_DESTINATARIOS)
    if not form.is_valid():
        errores = ' '.join(e for lista in form.errors.values() for e in lista)
        messages.error(request, f'No se envió el correo. {errores}')
        return redirect(volver)

    datos = form.cleaned_data
    _filtro, queryset = exports.queryset_reporte(canal, filtros)
    total = queryset.count()
    limite = (exports.MAX_FILAS_PDF if datos['formato'] == 'pdf'
              else exports.MAX_FILAS_CORREO)
    if total > limite:
        messages.error(request, f'Son {total} registros: para enviarlo por correo '
                                f'en {datos["formato"].upper()} el límite es {limite}. '
                                'Acota las fechas o descárgalo con Exportar.')
        return redirect(volver)

    if not _cupo_de_envios(request.user):
        messages.error(request, f'Llegaste al límite de {MAX_ENVIOS_POR_HORA} '
                                'envíos por hora. Intenta más tarde.')
        return redirect(volver)

    destinatarios = list(datos['destinatarios'])
    if datos['copia_para_mi'] and request.user.email and \
            request.user.email.lower() not in (d.lower() for d in destinatarios):
        destinatarios.append(request.user.email)

    try:
        resultado = enviar_reporte_por_correo.delay(
            request.user.pk, canal, datos['formato'], filtros.dict(),
            destinatarios, datos['asunto'], datos['mensaje'])
    except Exception:
        logger.exception('No se pudo enviar el reporte por correo.')
        messages.error(request, 'No se pudo enviar el correo. Intenta de nuevo '
                                'en unos minutos.')
        return redirect(volver)

    # En modo EAGER (local/tests) ya sabemos cómo terminó; con Redis, aún no.
    info = resultado.result if resultado.ready() else None
    if isinstance(info, dict) and info.get('estado') == 'error':
        messages.error(request, f"No se envió el correo: {info.get('razon')}")
    elif info is None:
        messages.info(request, 'El reporte se está enviando a: '
                               f"{', '.join(destinatarios)}.")
    else:
        messages.success(request, f'Reporte enviado a: {", ".join(destinatarios)}.')
    return redirect(volver)


# ═══ W21: historial de un pedido de la tienda ══════════════════════════════

CAMPOS_PEDIDO_OCULTOS = ('items_snapshot',)   # no cambia; solo ensuciaría


def _valor_pedido(campo: str, valor, estados: dict) -> str:
    from decimal import Decimal

    if valor in (None, ''):
        return '—'
    if campo == 'estado':
        return estados.get(valor, valor)
    if isinstance(valor, bool):
        return 'Sí' if valor else 'No'
    if isinstance(valor, Decimal):
        return f'${valor:,.2f}'
    return str(valor)


class HistorialPedidoView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Línea de tiempo de un pedido: estados, quién los cambió y por qué.

    Los cambios de Stripe aparecen con su motivo («Stripe: pago confirmado»)
    y usuario «Sistema»; los del admin, con el usuario que los hizo.
    """

    template_name = 'reportes/pedido_historial.html'
    permission_required = PERMISO_REPORTES
    MAX_REGISTROS = 100

    def get_context_data(self, **kwargs) -> dict:
        from ventas.metricas import filas_snapshot
        from ventas.models import Pedido

        ctx = super().get_context_data(**kwargs)
        pedido = get_object_or_404(Pedido.objects.select_related('cliente'),
                                   pk=kwargs['pedido_id'])
        estados = dict(Pedido.ESTADO_CHOICES)
        etiquetas = {f.name: str(f.verbose_name) for f in Pedido._meta.fields}
        registros = list(pedido.history.select_related('history_user')
                         .order_by('-history_date', '-history_id')[:self.MAX_REGISTROS + 1])
        eventos = []
        for i, registro in enumerate(registros[:self.MAX_REGISTROS]):
            anterior = registros[i + 1] if i + 1 < len(registros) else None
            cambios = []
            if anterior is not None and registro.history_type == '~':
                delta = registro.diff_against(anterior,
                                              excluded_fields=CAMPOS_PEDIDO_OCULTOS)
                for c in delta.changes:
                    cambios.append({
                        'campo':    c.field,
                        'etiqueta': etiquetas.get(c.field, c.field),
                        'anterior': _valor_pedido(c.field, c.old, estados),
                        'nuevo':    _valor_pedido(c.field, c.new, estados),
                    })
            usuario = registro.history_user
            eventos.append({
                'registro': registro,
                'tipo':     {'+': 'Pedido creado', '-': 'Pedido eliminado'}.get(
                    registro.history_type, 'Cambio'),
                'clave':    {'+': 'alta', '-': 'baja'}.get(registro.history_type, 'cambio'),
                'usuario':  (usuario.get_full_name() or usuario.get_username())
                            if usuario else 'Sistema',
                'motivo':   registro.history_change_reason or '',
                'cambios':  cambios,
                'estado':   estados.get(registro.estado, registro.estado),
            })
        ctx.update({
            'pedido':    pedido,
            'items':     filas_snapshot(pedido.items_snapshot),
            'eventos':   eventos,
            'total':     pedido.history.count(),
            'recortado': len(registros) > self.MAX_REGISTROS,
            'volver':    f"{reverse('reportes:reporte_ventas')}?canal=online&estado=todos",
        })
        return ctx
