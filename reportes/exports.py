# reportes/exports.py
"""Construcción y exportación del reporte de ventas — W20.

Lo usan la vista (exportación inmediata) y la tarea de Celery (exportación
grande en segundo plano), así las dos producen exactamente el mismo archivo.

Reglas del proyecto aplicadas:
    - Excel: todo texto con data_type = 's' (_celda_texto) → sin inyección
      de fórmulas aunque un cliente se llame "=HYPERLINK(...)".
    - PDF: WeasyPrint vía core.pdf_utils, importado dentro de la función.
"""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

CANALES = ('internas', 'online')
FORMATOS = ('excel', 'pdf', 'csv')
# CSV es texto plano y muy ligero: siempre se descarga al momento (nunca
# en segundo plano), así ExportacionReporte no necesita una migración.
FORMATOS_ASYNC = ('excel', 'pdf')

TIPOS_CONTENIDO = {
    'excel': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    'pdf':   'application/pdf',
    'csv':   'text/csv; charset=utf-8',
}
EXTENSIONES = {'excel': 'xlsx', 'pdf': 'pdf', 'csv': 'csv'}

UMBRAL_ASYNC = 1000     # más registros → se genera en segundo plano
MAX_FILAS_PDF = 500     # WeasyPrint usa mucha RAM (Render Free: 512 MB)
MAX_FILAS_VISTA_PREVIA = MAX_FILAS_PDF
MAX_FILAS_CORREO = 5000  # adjuntos razonables (SendGrid admite ~30 MB)

# Únicos parámetros que viajan en el formulario «Enviar por correo».
PARAMETROS_FILTRO = ('canal', 'fecha_after', 'fecha_before', 'cliente',
                     'producto', 'estado')

# Un pedido 'pendiente' suele ser un pago que Stripe aún no confirma (el
# webhook tarda segundos o minutos). La sesión de pago de Stripe caduca a
# las 24 h: después de eso es casi seguro un carrito abandonado.
HORAS_ESPERA_STRIPE = 24

ENCABEZADOS = ('Folio', 'Fecha', 'Cliente', 'Productos', 'Estado', 'Total ($)')


def queryset_reporte(canal: str, params):
    """Aplica el filtro del canal a su queryset base.

    Args:
        canal:  'internas' o 'online'.
        params: QueryDict o dict con los parámetros GET del reporte.

    Returns:
        (filterset, queryset filtrado y ordenado)
    """
    from ventas.models import Pedido, Venta

    from .filters import PedidoReporteFilter, VentaReporteFilter

    if canal == 'online':
        base = Pedido.objects.select_related('cliente').order_by('-fecha_pedido', '-pk')
        filtro = PedidoReporteFilter(params, queryset=base)
        return filtro, filtro.qs
    base = (Venta.objects.select_related('cliente')
            .prefetch_related('detalles__producto')
            .order_by('-fecha', '-pk'))
    filtro = VentaReporteFilter(params, queryset=base)
    return filtro, filtro.qs.distinct()


def filas_reporte(canal: str, queryset):
    """Filas uniformes para la tabla, el Excel y el PDF.

    Yields:
        dict con folio, fecha (texto local), cliente, productos, estado, total.
    """
    from ventas.metricas import filas_snapshot

    limite_espera = timezone.now() - timedelta(hours=HORAS_ESPERA_STRIPE)
    for obj in queryset.iterator(chunk_size=500) if canal == 'online' else queryset:
        if canal == 'online':
            items = filas_snapshot(obj.items_snapshot)
            productos = ', '.join(f"{i['nombre']} x{i['cantidad']}" for i in items)
            yield {
                'pk':           obj.pk,
                'folio':        obj.numero_pedido,
                'fecha':        timezone.localtime(obj.fecha_pedido).strftime('%d/%m/%Y %H:%M'),
                'fecha_dt':     obj.fecha_pedido,
                'cliente':      obj.cliente.nombre,
                'productos':    productos or '—',
                'estado':       obj.get_estado_display(),
                'estado_clave': obj.estado,
                # Pendiente con más de 24 h: la sesión de Stripe ya caducó.
                'demorado':     (obj.estado == 'pendiente'
                                 and obj.fecha_pedido < limite_espera),
                'total':        obj.total_pagado or Decimal('0.00'),
            }
        else:
            detalles = list(obj.detalles.all())
            productos = ', '.join(f'{d.producto.nombre} x{d.cantidad}' for d in detalles)
            yield {
                'folio':        f'V-{obj.pk:05d}',
                'fecha':        timezone.localtime(obj.fecha).strftime('%d/%m/%Y %H:%M'),
                'fecha_dt':     obj.fecha,
                'cliente':      obj.cliente.nombre,
                'productos':    productos or 'Sin productos',
                'estado':       'Venta interna',
                'estado_clave': 'interna',
                'demorado':     False,
                'total':        sum((d.subtotal for d in detalles), Decimal('0.00')),
            }


def resumen_montos(canal: str, queryset) -> dict:
    """Montos del reporte filtrado COMPLETO, separados por grupo de estado.

    En la tienda en línea nunca se mezcla en una sola cifra el dinero
    cobrado con el que Stripe aún no confirma (ni con lo cancelado).

    Returns:
        dict con total, cobrado, por_confirmar, cancelado (Decimal),
        etiqueta (texto para el total) y mixto (True si hay varios grupos).
    """
    from ventas.metricas import CERO, ESTADOS_COBRADOS, SUBTOTAL_DETALLE
    from ventas.models import DetalleVenta

    if canal != 'online':
        total = (DetalleVenta.objects
                 .filter(venta__in=queryset.values('pk'))
                 .aggregate(t=Sum(SUBTOTAL_DETALLE))['t'] or CERO)
        return {'total': total, 'cobrado': total, 'por_confirmar': CERO,
                'cancelado': CERO, 'etiqueta': 'Total', 'mixto': False}

    datos = queryset.order_by().aggregate(
        cobrado=Sum('total_pagado', filter=Q(estado__in=ESTADOS_COBRADOS)),
        por_confirmar=Sum('total_pagado', filter=Q(estado='pendiente')),
        cancelado=Sum('total_pagado', filter=Q(estado='cancelado')),
        n_cobrado=Count('pk', filter=Q(estado__in=ESTADOS_COBRADOS)),
        n_pendiente=Count('pk', filter=Q(estado='pendiente')),
        n_cancelado=Count('pk', filter=Q(estado='cancelado')),
    )
    cobrado = datos['cobrado'] or CERO
    por_confirmar = datos['por_confirmar'] or CERO
    cancelado = datos['cancelado'] or CERO
    grupos = sum(1 for n in (datos['n_cobrado'], datos['n_pendiente'],
                             datos['n_cancelado']) if n)
    # La cifra principal es SOLO lo cobrado, salvo que el filtro muestre
    # únicamente pendientes o únicamente cancelados.
    if grupos == 1 and datos['n_pendiente']:
        etiqueta, total = 'Por confirmar', por_confirmar
    elif grupos == 1 and datos['n_cancelado']:
        etiqueta, total = 'Cancelado', cancelado
    else:
        etiqueta, total = 'Total cobrado', cobrado
    return {
        'total':         total,
        'cobrado':       cobrado,
        'por_confirmar': por_confirmar,
        'cancelado':     cancelado,
        'etiqueta':      etiqueta,
        'mixto':         grupos > 1,
    }


def pendientes_de_pago(params):
    """Pedidos 'pendiente' con las mismas fechas y cliente del reporte.

    Se muestran APARTE del reporte de la tienda: son pagos que Stripe puede
    confirmar en unos minutos (o carritos abandonados si pasan 24 h), así
    que no son ventas todavía.
    """
    copia = params.copy() if hasattr(params, 'copy') else dict(params)
    if hasattr(copia, 'setlist'):
        copia.setlist('estado', ['pendiente'])
    else:
        copia['estado'] = 'pendiente'
    _filtro, qs = queryset_reporte('online', copia)
    return qs


def nombre_archivo(canal: str, formato: str) -> str:
    return f'reporte_{canal}_{timezone.localdate():%Y-%m-%d}.{EXTENSIONES[formato]}'


def filas_de_totales(resumen: dict) -> list:
    """Renglones de total para Excel, CSV, PDF y vista previa.

    Si el reporte mezcla estados (p. ej. «Todos los estados»), cada grupo
    va en su propio renglón y el dinero sin confirmar no se suma al cobrado.
    """
    if resumen['mixto']:
        filas = [('Total cobrado', resumen['cobrado'])]
        if resumen['por_confirmar']:
            filas.append(('Por confirmar (no cobrado)', resumen['por_confirmar']))
        if resumen['cancelado']:
            filas.append(('Cancelado (no cobrado)', resumen['cancelado']))
        return filas
    return [(resumen['etiqueta'].upper() if resumen['etiqueta'] == 'Total'
             else resumen['etiqueta'], resumen['total'])]


def generar_csv(canal: str, queryset) -> bytes:
    """CSV UTF-8 con BOM (Excel muestra bien los acentos), sin fórmulas."""
    import csv
    import io

    from productos.views import _texto_csv_seguro

    buffer = io.StringIO()
    escritor = csv.writer(buffer)
    escritor.writerow(ENCABEZADOS)
    for datos in filas_reporte(canal, queryset):
        escritor.writerow([
            _texto_csv_seguro(datos['folio']),
            _texto_csv_seguro(datos['fecha']),
            _texto_csv_seguro(datos['cliente']),
            _texto_csv_seguro(datos['productos']),
            _texto_csv_seguro(datos['estado']),
            f"{datos['total']:.2f}",
        ])
    for etiqueta, monto in filas_de_totales(resumen_montos(canal, queryset)):
        escritor.writerow(['', '', '', '', etiqueta, f'{monto:.2f}'])
    return ('﻿' + buffer.getvalue()).encode('utf-8')


def generar_archivo(canal: str, formato: str, queryset, filtro=None) -> bytes:
    """Genera el reporte en el formato pedido (lo usan vista, tarea y correo).

    Raises:
        ImportError / OSError: PDF pedido y WeasyPrint no disponible.
    """
    if formato == 'excel':
        return generar_excel(canal, queryset)
    if formato == 'csv':
        return generar_csv(canal, queryset)
    return generar_pdf(canal, queryset,
                       describir_filtros(filtro) if filtro is not None else '')


def generar_excel(canal: str, queryset) -> bytes:
    """Excel con estilos AzulERP; todos los textos marcados como texto."""
    import io

    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    from productos.views import _celda_texto

    libro = Workbook()
    hoja = libro.active
    hoja.title = 'Tienda en línea' if canal == 'online' else 'Ventas internas'
    for col, texto in enumerate(ENCABEZADOS, start=1):
        celda = hoja.cell(row=1, column=col, value=texto)
        celda.font = Font(bold=True, color='FFFFFF')
        celda.fill = PatternFill('solid', fgColor='0A2342')
        celda.alignment = Alignment(horizontal='center', vertical='center')
    hoja.row_dimensions[1].height = 22

    fila = 1
    for fila, datos in enumerate(filas_reporte(canal, queryset), start=2):
        _celda_texto(hoja, fila, 1, datos['folio'])
        _celda_texto(hoja, fila, 2, datos['fecha'])
        _celda_texto(hoja, fila, 3, datos['cliente'])
        _celda_texto(hoja, fila, 4, datos['productos'])
        _celda_texto(hoja, fila, 5, datos['estado'])
        hoja.cell(row=fila, column=6, value=datos['total']).number_format = '#,##0.00'

    ultima_fila_datos = fila
    for pie, (etiqueta, monto) in enumerate(
            filas_de_totales(resumen_montos(canal, queryset)), start=fila + 1):
        celda = _celda_texto(hoja, pie, 5, etiqueta)
        celda.font = Font(bold=True)
        celda = hoja.cell(row=pie, column=6, value=monto)
        celda.font = Font(bold=True)
        celda.number_format = '#,##0.00'
    fila = ultima_fila_datos

    hoja.freeze_panes = 'A2'
    hoja.auto_filter.ref = f'A1:F{max(fila, 1)}'
    for letra, ancho in zip('ABCDEF', (16, 18, 30, 48, 18, 14)):
        hoja.column_dimensions[letra].width = ancho

    buffer = io.BytesIO()
    libro.save(buffer)
    return buffer.getvalue()


def generar_pdf(canal: str, queryset, descripcion_filtros: str = '') -> bytes:
    """PDF A4 horizontal con WeasyPrint.

    Raises:
        ImportError / OSError: WeasyPrint no disponible (Windows sin Docker).
            La vista lo convierte en 503; la tarea lo guarda como error.
    """
    from django.template.loader import render_to_string

    from configuracion.models import ConfiguracionERP
    from core.pdf_utils import generar_pdf as html_a_pdf

    filas = list(filas_reporte(canal, queryset))
    html = render_to_string('reportes/reporte_ventas_pdf.html', {
        'filas':         filas,
        'totales':       filas_de_totales(resumen_montos(canal, queryset)),
        'config':        ConfiguracionERP.get_instance(),
        'canal_texto':   'Tienda en línea' if canal == 'online' else 'Ventas internas',
        'filtros':       descripcion_filtros,
        'emitido':       timezone.localtime(),
    })
    return html_a_pdf(html)


def describir_filtros(filtro) -> str:
    """Texto legible de los filtros aplicados (para el encabezado del PDF)."""
    if not filtro.form.is_valid():
        return ''
    partes = []
    datos = filtro.form.cleaned_data
    rango = datos.get('fecha')
    if rango and (rango.start or rango.stop):
        desde = rango.start.strftime('%d/%m/%Y') if rango.start else 'inicio'
        hasta = rango.stop.strftime('%d/%m/%Y') if rango.stop else 'hoy'
        partes.append(f'Fechas: {desde} – {hasta}')
    if datos.get('cliente'):
        partes.append(f"Cliente: {datos['cliente'].nombre}")
    if datos.get('producto'):
        partes.append(f"Producto: {datos['producto'].nombre}")
    estado = datos.get('estado')
    if estado and estado not in ('cobrados',):
        etiquetas = dict(filtro.filters['estado'].extra['choices'])
        partes.append(f'Estado: {etiquetas.get(estado, estado)}')
    return ' · '.join(partes)
