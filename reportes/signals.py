# reportes/signals.py
"""Invalidación del caché del dashboard — W19.

Sin esto, una venta nueva tardaría hasta 5 minutos en verse. Cada vez que
cambia algo que alimenta un KPI se borra la clave y la siguiente visita
recalcula. Borrar una clave es barato; recalcular solo ocurre al visitar.

Ojo: QuerySet.update() no dispara señales. Por eso el webhook de Stripe
(que marca 'pagado' y descuenta stock con update) llama a
invalidar_dashboard() a mano.
"""
import logging

from django.db.models.signals import post_delete, post_save

logger = logging.getLogger(__name__)


def invalidar_dashboard(**_kwargs) -> None:
    """Borra los KPIs cacheados. Nunca rompe la operación que la llamó."""
    from django.core.cache import cache

    from reportes.views import CACHE_KEY_DASHBOARD
    try:
        cache.delete(CACHE_KEY_DASHBOARD)
    except Exception:   # Redis caído: el KPI caduca solo en 5 minutos
        logger.warning('No se pudo invalidar el caché del dashboard.',
                       exc_info=True)


def conectar() -> None:
    """Conecta la invalidación a los modelos que alimentan los KPIs."""
    from clientes.models import Cliente
    from productos.models import Producto
    from ventas.models import DetalleVenta, Pedido, Venta

    for modelo in (Cliente, Producto, Venta, DetalleVenta, Pedido):
        nombre = modelo.__name__.lower()
        post_save.connect(invalidar_dashboard, sender=modelo,
                          dispatch_uid=f'dashboard_save_{nombre}')
        post_delete.connect(invalidar_dashboard, sender=modelo,
                            dispatch_uid=f'dashboard_delete_{nombre}')
