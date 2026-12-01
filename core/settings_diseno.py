# core/settings_diseno.py
"""Modo diseño: el ERP completo con el frontend nuevo y datos de mentira.

Lo usa `python manage.py diseno` (no lo uses en Render). Diferencias con
settings.py:
  - frontend/templates/ siempre activo (como FRONTEND_V2=True);
  - base de datos APARTE: db_diseno.sqlite3 (tus datos de db.sqlite3 no se tocan);
  - correos a la consola, caché en memoria y tareas de Celery al instante;
  - sin Stripe real (el pago en línea responde "no disponible").
"""
from .settings import *   # noqa: F401,F403

DEBUG = True
FRONTEND_V2 = True
TEMPLATES[0]['DIRS'] = [BASE_DIR / 'frontend' / 'templates', BASE_DIR / 'templates']

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3',
                         'NAME': BASE_DIR / 'db_diseno.sqlite3'}}

EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                      'LOCATION': 'erp-diseno'}}
CELERY_TASK_ALWAYS_EAGER = True
CELERY_BROKER_URL = 'memory://'
STRIPE_SECRET_KEY = ''
STRIPE_PUBLISHABLE_KEY = ''
STRIPE_WEBHOOK_SECRET = ''
ALLOWED_HOSTS = ['127.0.0.1', 'localhost']
