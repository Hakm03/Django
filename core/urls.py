# core/urls.py
"""Enrutador principal del ERP Django — W09 + API (W10/W11)."""
from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from rest_framework.authtoken.views import obtain_auth_token
from . import views

# Importar y combinar todas las URLs de la API
from productos.api_urls   import urlpatterns as productos_api
from clientes.api_urls    import urlpatterns as clientes_api
from proveedores.api_urls import urlpatterns as proveedores_api
from ventas.api_urls      import urlpatterns as ventas_api

api_urlpatterns = (
    productos_api +
    clientes_api  +
    proveedores_api +
    ventas_api
)

urlpatterns = [
    path('admin/',      admin.site.urls),
    path('',            views.bienvenida, name='inicio'),
    # Allauth (login / logout / registro)
    path('accounts/',   include('allauth.urls')),
    # API REST
    path('api/',        include((api_urlpatterns, 'api'))),
    path('api/auth/token/', obtain_auth_token, name='api_token'),
    # Tienda pública — W13
    path('catalogo/',    include('catalogo.urls',    namespace='catalogo')),
    # Apps del ERP (interfaz web)
    path('clientes/',    include('clientes.urls',    namespace='clientes')),
    path('proveedores/', include('proveedores.urls', namespace='proveedores')),
    path('productos/',   include('productos.urls',   namespace='productos')),
    path('ventas/',      include('ventas.urls',      namespace='ventas')),
    path('reportes/',    include('reportes.urls',    namespace='reportes')),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

# W23: panel de depuración (solo si settings lo activó: DEBUG y paquete instalado)
if getattr(settings, 'DEBUG_TOOLBAR_ACTIVA', False):
    from debug_toolbar.toolbar import debug_toolbar_urls
    urlpatterns += debug_toolbar_urls()
