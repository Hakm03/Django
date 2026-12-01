from django.apps import AppConfig


class ReportesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'reportes'

    def ready(self):
        # W19: borrar los KPIs cacheados cuando cambian ventas, pedidos,
        # productos o clientes.
        from . import signals
        signals.conectar()
