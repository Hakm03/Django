# reportes/tasks.py
"""Tareas asíncronas de la app reportes — W20.

generar_exportacion_async:   genera el archivo de una exportación grande
                             y avisa por correo con un enlace PROTEGIDO.
limpiar_exportaciones_viejas: borra archivos con más de
                             EXPORTACION_HORAS_VIDA horas (Celery Beat).

Descubiertas por app.autodiscover_tasks() (core/celery.py).
"""
import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

EXPORTACION_HORAS_VIDA = 48


@shared_task(
    bind=True,
    max_retries=2,
    default_retry_delay=120,
    name='reportes.generar_exportacion_async',
)
def generar_exportacion_async(self, exportacion_id: int) -> dict:
    """Genera el Excel/PDF de una ExportacionReporte y avisa al usuario.

    Idempotente: si ya está completada no la vuelve a generar.
    Si WeasyPrint no está disponible o hay demasiadas filas para un PDF,
    se guarda el error (sin reintentos: reintentar no lo arreglaría).
    """
    from django.core.files.base import ContentFile

    from reportes import exports
    from reportes.models import ExportacionReporte

    try:
        exportacion = ExportacionReporte.objects.select_related('usuario').get(
            pk=exportacion_id)
    except ExportacionReporte.DoesNotExist:
        logger.error('[exportacion_async] Exportación %s no existe.', exportacion_id)
        return {'estado': 'error', 'razon': 'no encontrada'}

    if exportacion.completado:
        return {'estado': 'omitido', 'exportacion_id': exportacion_id}

    filtro, queryset = exports.queryset_reporte(exportacion.canal,
                                                exportacion.filtros)
    total = queryset.count()

    if exportacion.formato == 'pdf' and total > exports.MAX_FILAS_PDF:
        return _marcar_error(
            exportacion,
            f'Son {total} registros y el PDF admite hasta '
            f'{exports.MAX_FILAS_PDF}. Exporta en Excel o acota las fechas.')

    try:
        if exportacion.formato == 'excel':
            contenido = exports.generar_excel(exportacion.canal, queryset)
        else:
            contenido = exports.generar_pdf(
                exportacion.canal, queryset, exports.describir_filtros(filtro))
    except (ImportError, OSError):
        logger.exception('[exportacion_async] WeasyPrint no disponible.')
        return _marcar_error(exportacion,
                             'El generador de PDF no está disponible en este '
                             'servidor. Exporta en Excel.')
    except Exception as exc:
        logger.exception('[exportacion_async] Falló la exportación %s.',
                         exportacion_id)
        exportacion.error = 'No se pudo generar el archivo. Se reintentará.'
        exportacion.save(update_fields=['error'])
        raise self.retry(exc=exc)

    nombre = f'reporte_{exportacion.canal}_{exportacion.pk}.{exportacion.extension}'
    exportacion.archivo.save(nombre, ContentFile(contenido), save=False)
    exportacion.completado = True
    exportacion.error = ''
    exportacion.filas = total
    exportacion.save(update_fields=['archivo', 'completado', 'error', 'filas'])
    logger.info('[exportacion_async] Exportación %s lista: %s (%s filas).',
                exportacion.pk, nombre, total)

    _avisar_por_correo(exportacion)
    return {'estado': 'ok', 'exportacion_id': exportacion_id, 'filas': total}


def _marcar_error(exportacion, mensaje: str) -> dict:
    exportacion.error = mensaje
    exportacion.save(update_fields=['error'])
    logger.warning('[exportacion_async] Exportación %s: %s', exportacion.pk, mensaje)
    return {'estado': 'error', 'exportacion_id': exportacion.pk, 'razon': mensaje}


def _avisar_por_correo(exportacion) -> None:
    """Correo con el enlace a la descarga protegida (una sola vez).

    Sin correo del usuario no se envía nada: el enlace queda en la página
    de espera. Un fallo del proveedor no deshace la exportación.
    """
    from django.core.mail import send_mail
    from django.urls import reverse

    from reportes.models import ExportacionReporte

    if exportacion.correo_enviado:
        return
    destino = exportacion.usuario.email
    if not destino:
        logger.warning('[exportacion_async] Usuario %s sin correo; el enlace '
                       'queda solo en la página de espera.', exportacion.usuario_id)
        return

    ruta = reverse('reportes:descargar_exportacion', args=[exportacion.pk])
    enlace = (f"{settings.SITE_URL.rstrip('/')}{ruta}" if settings.SITE_URL
              else ruta)
    cuerpo = (
        f'Hola {exportacion.usuario.get_username()},\n\n'
        f'Tu reporte de {exportacion.get_canal_display().lower()} en '
        f'{exportacion.get_formato_display()} está listo '
        f'({exportacion.filas} registros).\n\n'
        f'Descárgalo aquí (necesitas iniciar sesión): {enlace}\n\n'
        f'El archivo estará disponible unas {EXPORTACION_HORAS_VIDA} horas.\n'
    )
    try:
        send_mail(
            subject=f'Tu reporte de ventas está listo (#{exportacion.pk})',
            message=cuerpo,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[destino],
            fail_silently=False,
        )
    except Exception:
        logger.exception('[exportacion_async] No se pudo enviar el aviso de '
                         'la exportación %s.', exportacion.pk)
        return
    ExportacionReporte.objects.filter(pk=exportacion.pk).update(correo_enviado=True)


@shared_task(name='reportes.limpiar_exportaciones_viejas')
def limpiar_exportaciones_viejas(horas: int = EXPORTACION_HORAS_VIDA) -> dict:
    """Borra el archivo y el registro de exportaciones con más de `horas`.

    Los reportes contienen datos de clientes y ventas: no deben quedarse
    guardados para siempre.
    """
    from reportes.models import ExportacionReporte

    limite = timezone.now() - timedelta(hours=horas)
    borradas = 0
    for exportacion in ExportacionReporte.objects.filter(creado__lt=limite):
        if exportacion.archivo:
            try:
                exportacion.archivo.delete(save=False)
            except Exception:
                logger.warning('No se pudo borrar el archivo de la exportación %s.',
                               exportacion.pk, exc_info=True)
        exportacion.delete()
        borradas += 1
    if borradas:
        logger.info('[limpiar_exportaciones] %s exportación(es) borradas.', borradas)
    return {'borradas': borradas}
