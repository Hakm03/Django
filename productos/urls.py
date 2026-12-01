# productos/urls.py
"""URLs de la app productos — W08 (CRUD completo)."""
from django.urls import path
from . import views
from .historial import HistoricoProductoView

app_name = 'productos'

urlpatterns = [
    # Lectura (W07)
    path('',
         views.ProductoListView.as_view(),
         name='lista'),
    path('<int:producto_id>/',
         views.ProductoDetailView.as_view(),
         name='detalle'),
    # Escritura (W08) — descomentadas
    path('nuevo/',
         views.ProductoCreateView.as_view(),
         name='crear'),
    path('<int:producto_id>/editar/',
         views.ProductoUpdateView.as_view(),
         name='editar'),
    path('<int:producto_id>/eliminar/',
         views.ProductoDeleteView.as_view(),
         name='eliminar'),
    # Exportación del inventario (W12)
    path('exportar/',
         views.exportar_inventario,
         name='exportar'),
    # Vista previa e impresión del inventario (ampliación W12)
    path('imprimir/',
         views.inventario_imprimir,
         name='imprimir'),
    path('exportar-excel/',
         views.exportar_excel,
         name='exportar_excel'),
    # Historial de cambios (W21)
    path('<int:producto_id>/historico/',
         HistoricoProductoView.as_view(),
         name='historico'),
]
