"""Ayudas de permisos para los tests.

Desde el cierre de W21 las vistas internas exigen permisos de modelo (el
registro de cuentas es abierto). Los tests que antes usaban «cualquier
usuario con sesión» ahora le dan los permisos del grupo Gerente.
"""
from django.contrib.auth.models import Permission, User

APPS_ERP = ('clientes', 'proveedores', 'productos', 'ventas', 'configuracion')


def dar_permisos_gerente(user):
    """Asigna todos los permisos de los modelos del ERP (como el grupo Gerente)."""
    user.user_permissions.add(*Permission.objects.filter(
        content_type__app_label__in=APPS_ERP))
    return user


def usuario_gerente(nombre='gerente_test'):
    return dar_permisos_gerente(User.objects.create_user(nombre, password='pass'))
