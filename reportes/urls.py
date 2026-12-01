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
    path('vista-previa/', views.vista_previa_reporte, name='vista_previa'),
    path('enviar-correo/', views.enviar_reporte_correo, name='enviar_correo'),
    # Historial de un pedido de la tienda (W21)
    path('pedido/<int:pedido_id>/historial/', views.HistorialPedidoView.as_view(),
         name='historial_pedido'),
    path('exportacion/<int:exportacion_id>/', views.exportacion_en_proceso,
         name='exportacion_en_proceso'),
    path('exportacion/<int:exportacion_id>/descargar/',
         views.descargar_exportacion, name='descargar_exportacion'),
]
