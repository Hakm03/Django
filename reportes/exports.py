# reportes/exports.py
"""Construcción y exportación del reporte de ventas — W20.

Lo usan la vista (exportación inmediata) y la tarea de Celery (exportación
grande en segundo plano), así las dos producen exactamente el mismo archivo.

Reglas del proyecto aplicadas:
    - Excel: todo texto con data_type = 's' (_celda_texto) → sin inyección
      de fórmulas aunque un cliente se llame "=HYPERLINK(...)".
    - PDF: WeasyPrint vía core.pdf_utils, importado dentro de la función.
"""
from decimal import Decimal

from django.utils import timezone

CANALES = ('internas', 'online')
FORMATOS = ('excel', 'pdf')

UMBRAL_ASYNC = 1000     # más registros → se genera en segundo plano
MAX_FILAS_PDF = 500     # WeasyPrint usa mucha RAM (Render Free: 512 MB)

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

    for obj in queryset.iterator(chunk_size=500) if canal == 'online' else queryset:
        if canal == 'online':
            items = filas_snapshot(obj.items_snapshot)
            productos = ', '.join(f"{i['nombre']} x{i['cantidad']}" for i in items)
            yield {
                'folio':     obj.numero_pedido,
                'fecha':     timezone.localtime(obj.fecha_pedido).strftime('%d/%m/%Y %H:%M'),
                'cliente':   obj.cliente.nombre,
                'productos': productos or '—',
                'estado':    obj.get_estado_display(),
                'total':     obj.total_pagado or Decimal('0.00'),
            }
        else:
            detalles = list(obj.detalles.all())
            productos = ', '.join(f'{d.producto.nombre} x{d.cantidad}' for d in detalles)
            yield {
                'folio':     f'V-{obj.pk:05d}',
                'fecha':     timezone.localtime(obj.fecha).strftime('%d/%m/%Y %H:%M'),
                'cliente':   obj.cliente.nombre,
                'productos': productos or 'Sin productos',
                'estado':    'Venta interna',
                'total':     sum((d.subtotal for d in detalles), Decimal('0.00')),
            }


def nombre_archivo(canal: str, formato: str) -> str:
    extension = 'xlsx' if formato == 'excel' else 'pdf'
    return f'reporte_{canal}_{timezone.localdate():%Y-%m-%d}.{extension}'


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
    total = Decimal('0.00')
    for fila, datos in enumerate(filas_reporte(canal, queryset), start=2):
        _celda_texto(hoja, fila, 1, datos['folio'])
        _celda_texto(hoja, fila, 2, datos['fecha'])
        _celda_texto(hoja, fila, 3, datos['cliente'])
        _celda_texto(hoja, fila, 4, datos['productos'])
        _celda_texto(hoja, fila, 5, datos['estado'])
        hoja.cell(row=fila, column=6, value=datos['total']).number_format = '#,##0.00'
        total += datos['total']

    pie = fila + 1
    celda = hoja.cell(row=pie, column=5, value='TOTAL')
    celda.font = Font(bold=True)
    celda = hoja.cell(row=pie, column=6, value=total)
    celda.font = Font(bold=True)
    celda.number_format = '#,##0.00'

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
        'total_general': sum((f['total'] for f in filas), Decimal('0.00')),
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
