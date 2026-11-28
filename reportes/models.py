# reportes/models.py
"""Modelos de la app reportes — W20.

ExportacionReporte registra las exportaciones grandes que se generan en
segundo plano (Celery). Guarda los filtros para que la tarea reconstruya
exactamente el mismo reporte, y el archivo resultante.

El archivo NO se ofrece por su URL de /media/ (pública): solo se descarga
con la vista protegida reportes:descargar_exportacion (dueño + permiso).
En Render el disco es efímero: el archivo dura hasta el siguiente reinicio
o hasta que la limpieza diaria lo borre (EXPORTACION_HORAS_VIDA).
"""
from django.conf import settings
from django.db import models


class ExportacionReporte(models.Model):
    """Una exportación de reporte generada en background."""

    FORMATO_CHOICES = [
        ('excel', 'Excel (.xlsx)'),
        ('pdf',   'PDF'),
    ]
    CANAL_CHOICES = [
        ('internas', 'Ventas internas'),
        ('online',   'Tienda en línea'),
    ]

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='exportaciones',
        verbose_name='Usuario solicitante',
    )
    canal = models.CharField(
        max_length=10, choices=CANAL_CHOICES, default='internas',
        verbose_name='Canal',
    )
    formato = models.CharField(
        max_length=10, choices=FORMATO_CHOICES, verbose_name='Formato',
    )
    filtros = models.JSONField(
        default=dict, blank=True, verbose_name='Filtros aplicados',
        help_text='Parámetros GET del reporte, para reconstruirlo en la tarea.',
    )
    filas = models.PositiveIntegerField(
        default=0, verbose_name='Registros',
    )
    archivo = models.FileField(
        upload_to='exportaciones/', null=True, blank=True,
        verbose_name='Archivo generado',
    )
    completado = models.BooleanField(default=False, verbose_name='Completado')
    error = models.TextField(blank=True, verbose_name='Mensaje de error')
    correo_enviado = models.BooleanField(
        default=False, verbose_name='Aviso enviado',
        help_text='True cuando ya se avisó por correo (evita duplicados).',
    )
    creado = models.DateTimeField(auto_now_add=True,
                                  verbose_name='Fecha de solicitud')

    class Meta:
        verbose_name = 'Exportación de reporte'
        verbose_name_plural = 'Exportaciones de reportes'
        ordering = ['-creado']

    def __str__(self) -> str:
        return (f'Exportación {self.get_formato_display()} #{self.pk} '
                f'({self.estado_texto})')

    @property
    def estado_texto(self) -> str:
        if self.completado:
            return 'lista'
        if self.error:
            return 'con error'
        return 'en proceso'

    @property
    def extension(self) -> str:
        return 'xlsx' if self.formato == 'excel' else 'pdf'
