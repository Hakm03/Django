# reportes/admin.py
"""Admin de reportes — W20: exportaciones (útil para revisar tareas fallidas)."""
from django.contrib import admin

from .models import ExportacionReporte


@admin.register(ExportacionReporte)
class ExportacionReporteAdmin(admin.ModelAdmin):
    list_display = ['pk', 'usuario', 'canal', 'formato', 'filas',
                    'completado', 'correo_enviado', 'creado']
    list_filter = ['canal', 'formato', 'completado']
    search_fields = ['usuario__username', 'usuario__email']
    date_hierarchy = 'creado'
    # El archivo no se enlaza aquí: /media/ es público. Se descarga con
    # la vista protegida reportes:descargar_exportacion.
    exclude = ['archivo']
    readonly_fields = ['usuario', 'canal', 'formato', 'filtros', 'filas',
                       'completado', 'error', 'correo_enviado', 'creado']

    def has_add_permission(self, request):
        return False   # se crean desde el reporte, no a mano
