# core/permisos.py
"""Permisos de la API REST.

El registro de cuentas es abierto (allauth), así que "estar autenticado" no
basta: cada acción exige el permiso del modelo que dan los grupos Gerente,
Vendedor y Almacén (o el superusuario).
"""
from rest_framework.permissions import DjangoModelPermissions


class PermisosDeModelo(DjangoModelPermissions):
    """Lectura con view_<modelo>; alta, cambio y borrado con add/change/delete.

    DjangoModelPermissions deja leer a cualquier usuario autenticado; aquí la
    lectura también exige permiso porque clientes y ventas tienen datos
    personales. Sin sesión ni token → 401/403.
    """

    perms_map = {
        **DjangoModelPermissions.perms_map,
        'GET':     ['%(app_label)s.view_%(model_name)s'],
        'HEAD':    ['%(app_label)s.view_%(model_name)s'],
        'OPTIONS': ['%(app_label)s.view_%(model_name)s'],
    }


class CatalogoPublicoOPermisos(DjangoModelPermissions):
    """Productos y categorías: leer es público (es el catálogo de la tienda);
    escribir exige permisos de modelo."""

    authenticated_users_only = False

    def has_permission(self, request, view):
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return True
        if not (request.user and request.user.is_authenticated):
            return False
        return super().has_permission(request, view)
