# reportes/urls.py
"""URLs de la app reportes — W19 (dashboard) y W20 (reportes y exportación)."""
from django.urls import path

from . import views

app_name = 'reportes'

urlpatterns = [
    # Dashboard (W19). Conserva name='inicio': lo usa el navbar de base.html.
    path('', views.DashboardView.as_view(), name='inicio'),

    # Reporte filtrable (W20): ?canal=internas|online + filtros
    path('ventas/', views.ReporteVentasView.as_view(), name='reporte_ventas'),
    path('exportar/', views.exportar_reporte, name='exportar'),
    path('exportacion/<int:exportacion_id>/', views.exportacion_en_proceso,
         name='exportacion_en_proceso'),
    path('exportacion/<int:exportacion_id>/descargar/',
         views.descargar_exportacion, name='descargar_exportacion'),
]
