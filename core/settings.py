# core/settings.py
import environ
from pathlib import Path
import sys


BASE_DIR = Path(__file__).resolve().parent.parent

# ── Variables de entorno ──────────────────────────────────────────────────
env = environ.Env(DEBUG=(bool, True))
environ.Env.read_env(BASE_DIR / '.env')

SECRET_KEY  = env('SECRET_KEY', default='dev-key-insegura-solo-para-desarrollo')
DEBUG       = env('DEBUG', default=True)
ALLOWED_HOSTS = env.list('ALLOWED_HOSTS', default=[])

# ── Apps instaladas ───────────────────────────────────────────────────────
INSTALLED_APPS = [
    'jazzmin',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sites',        # requerido por allauth
    'allauth',
    'allauth.account',
    'allauth.socialaccount',
    'rest_framework',
    'rest_framework.authtoken',    # ← agrega
    'django_filters',              # W13: filtros del catálogo
    'simple_history',              # W21: historial de cambios (Producto, Pedido)
    'whitenoise.runserver_nostatic',
    'clientes',
    'proveedores',
    'productos',
    'ventas',
    'reportes',
    'configuracion',
    'catalogo',                    # W13: tienda pública y carrito
    'core',                        # necesario para el comando crear_grupos
]


MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'allauth.account.middleware.AccountMiddleware',   # requerido por allauth
    # W21: guarda en el historial QUIÉN hizo cada cambio (después de Auth).
    'simple_history.middleware.HistoryRequestMiddleware',
]

ROOT_URLCONF = 'core.urls'

# ── Frontend nuevo (carpeta frontend/) ────────────────────────────────────
# FRONTEND_V2=True en .env: Django busca las plantillas PRIMERO en
# frontend/templates/. Lo que no exista ahí sigue saliendo de templates/ y de
# cada app. Apagado por defecto: Render muestra el diseño actual hasta que se
# active allá también.
FRONTEND_V2 = env.bool('FRONTEND_V2', default=False)
_DIRS_TEMPLATES = [BASE_DIR / 'templates']
if FRONTEND_V2:
    _DIRS_TEMPLATES.insert(0, BASE_DIR / 'frontend' / 'templates')

# ── Templates ─────────────────────────────────────────────────────────────
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': _DIRS_TEMPLATES,                # frontend/ (si FRONTEND_V2) y templates/
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'catalogo.context_processors.carrito_info',   # W13
            ],
        },
    },
]

# ── Base de datos ─────────────────────────────────────────────────────────
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

# ── Internacionalización ──────────────────────────────────────────────────
LANGUAGE_CODE = 'es-mx'
TIME_ZONE     = 'America/Mexico_City'
USE_I18N      = True
USE_TZ        = True

# ── Archivos estáticos ────────────────────────────────────────────────────
STATIC_URL  = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATICFILES_DIRS = [BASE_DIR / 'static',
                    BASE_DIR / 'frontend' / 'static']   # CSS/JS del frontend nuevo
STATICFILES_STORAGE = 'whitenoise.storage.CompressedManifestStaticFilesStorage'
if 'test' in sys.argv:
    STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'

    # Tests: sin ruido en consola. Muchos tests simulan errores A PROPÓSITO
    # (Stripe caído, WeasyPrint ausente, firma inválida…) y el código los
    # registra con logger.exception. Aquí van a un NullHandler; los tests que
    # necesitan verlos usan assertLogs(), que los captura igual.
    import warnings
    LOGGING = {
        'version': 1,
        'disable_existing_loggers': False,
        'handlers': {'nulo': {'class': 'logging.NullHandler'}},
        'root': {'handlers': ['nulo'], 'level': 'WARNING'},
    }
    # WhiteNoise avisa que staticfiles/ no existe (no se corre collectstatic en tests).
    warnings.filterwarnings('ignore', message=r'No directory at: .*staticfiles')

# ── Archivos media ────────────────────────────────────────────────────────
MEDIA_URL  = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# ── Autenticación ─────────────────────────────────────────────────────────
LOGIN_URL           = '/accounts/login/'
LOGIN_REDIRECT_URL  = '/productos/'
LOGOUT_REDIRECT_URL = '/'

# ── DRF ──────────────────────────────────────────────────────────────────
# core/settings.py — reemplazar la configuración REST_FRAMEWORK de W01:
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.SessionAuthentication',   # para el navegador
        'rest_framework.authentication.TokenAuthentication',     # para clientes externos
    ],
    # Registro abierto → no basta con estar autenticado: permisos de modelo.
    # productos/categorías sobrescriben esto con lectura pública (catálogo).
    'DEFAULT_PERMISSION_CLASSES': [
        'core.permisos.PermisosDeModelo',
    ],
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 20,
}



DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# core/settings.py — agregar al final del archivo

# ── STRIPE (Pasarela de pago) — W14 ───────────────────────────────────────
# Default vacío a propósito: si falta la variable, el checkout lo detecta y
# muestra un error controlado en lugar de intentar cobrar con una clave falsa.
STRIPE_SECRET_KEY      = env('STRIPE_SECRET_KEY',      default='')
STRIPE_PUBLISHABLE_KEY = env('STRIPE_PUBLISHABLE_KEY', default='')
STRIPE_WEBHOOK_SECRET  = env('STRIPE_WEBHOOK_SECRET',  default='')   # se usa en W15

# ── JAZZMIN — Personalización del admin con Fable 5 AzulERP ───────────────
JAZZMIN_SETTINGS = {
    # Identidad
    'site_title':       'ERP Django',
    'site_header':      'ERP UTEC Celaya',
    'site_brand':       '📦 ERP Django',
    'welcome_sign':     'Bienvenido al Sistema ERP · UTEC Celaya',
    'copyright':        'MC. Román Fernando López González · UTEC Celaya',

    # Icono del sitio (usar emoji como fallback)
    'site_icon':        None,
    'site_logo':        None,    # ruta a logo en static/ (agregar en W11+)

    # Búsqueda global en el admin
    'search_model':     ['clientes.Cliente', 'productos.Producto'],

    # Menú superior (top navigation)
    'topmenu_links': [
        {'name': 'Inicio ERP',   'url': '/', 'new_window': False},
        {'name': 'Productos',    'url': '/productos/'},
        {'name': 'Clientes',     'url': '/clientes/'},
        {'name': 'Ventas',       'url': '/ventas/'},
    ],

    # Menú de usuario (avatar)
    'usermenu_links': [
        {'name': 'Ver ERP', 'url': '/', 'new_window': False},
    ],

    # Menú lateral: orden de apps y modelos
    'order_with_respect_to': [
        'clientes', 'proveedores', 'productos',
        'ventas', 'configuracion', 'auth',
    ],

    # Iconos de Font Awesome para cada modelo
    'icons': {
        'auth':                       'fas fa-users-cog',
        'auth.user':                  'fas fa-user',
        'auth.Group':                 'fas fa-users',
        'clientes.Cliente':           'fas fa-user-tie',
        'proveedores.Proveedor':      'fas fa-truck',
        'productos.Categoria':        'fas fa-tags',
        'productos.Producto':         'fas fa-box',
        'ventas.Venta':               'fas fa-file-invoice-dollar',
        'ventas.DetalleVenta':        'fas fa-list',
        'ventas.Pedido':              'fas fa-shopping-cart',
        'configuracion.ConfiguracionERP': 'fas fa-cogs',
    },
    'default_icon_parents': 'fas fa-folder',
    'default_icon_children': 'fas fa-circle',

    # Apariencia
    'related_modal_active':     True,
    'custom_css':               'erp_custom.css',   # archivo en static/
    'show_sidebar':             True,
    'navigation_expanded':      True,
    'hide_apps':                [],
    'hide_models':              [],

    # UI tweaks
    'changeform_format':        'horizontal_tabs',
    'language_chooser':         False,
}

JAZZMIN_UI_TWEAKS = {
    'navbar_small_text':        False,
    'footer_small_text':        False,
    'body_small_text':          False,
    'brand_small_text':         False,
    'brand_colour':             'navbar-dark',
    'accent':                   'accent-navy',
    'navbar':                   'navbar-dark',
    'no_navbar_border':         False,
    'navbar_fixed':             True,
    'layout_boxed':             False,
    'footer_fixed':             False,
    'sidebar_fixed':            True,
    'sidebar':                  'sidebar-dark-navy',
    'sidebar_nav_small_text':   False,
    'sidebar_disable_expand':   False,
    'sidebar_nav_child_indent': True,
    'sidebar_nav_compact_style': False,
    'sidebar_nav_legacy_style': False,
    'sidebar_nav_flat_style':   False,
    'theme':                    'default',
    'default_theme_mode':       'light',   # reemplaza a 'dark_mode_theme' (obsoleto)
    'button_classes': {
        'primary':   'btn-primary',
        'secondary': 'btn-secondary',
        'info':      'btn-info',
        'warning':   'btn-warning',
        'danger':    'btn-danger',
        'success':   'btn-success',
    },
}

SITE_ID = 1

# ── AUTHENTICATION BACKENDS ───────────────────────────────────────────────
AUTHENTICATION_BACKENDS = [
    # Backend estándar de Django (username + password en admin)
    'django.contrib.auth.backends.ModelBackend',
    # Backend de allauth (permite login por email también)
    'allauth.account.auth_backends.AuthenticationBackend',
]

ACCOUNT_LOGIN_METHODS          = {'username'}   # login por username
ACCOUNT_SIGNUP_FIELDS          = ['username*', 'password1*', 'password2*']   # correo no obligatorio
ACCOUNT_EMAIL_VERIFICATION     = 'none'         # no enviar email de verificación
ACCOUNT_LOGOUT_ON_GET          = True           # logout sin confirmar (dev)
ACCOUNT_SESSION_REMEMBER       = True           # recordar sesión

# LOGIN_URL y LOGIN_REDIRECT_URL ya definidos en W01:
# LOGIN_URL           = '/accounts/login/'
# LOGIN_REDIRECT_URL  = '/productos/'
LOGOUT_REDIRECT_URL = '/'

# ── CELERY — Cola de tareas asíncronas (W16) ──────────────────────────────
# REDIS_URL definida (Render → Key Value): las tareas se encolan en Redis y
#     las procesa el worker.
# REDIS_URL vacía (laboratorio sin Docker / tests): modo EAGER → .delay()
#     ejecuta la tarea en el mismo proceso, sin broker ni worker.
REDIS_URL = env('REDIS_URL', default='')

if REDIS_URL:
    CELERY_BROKER_URL        = REDIS_URL
    CELERY_RESULT_BACKEND    = REDIS_URL
    CELERY_TASK_ALWAYS_EAGER = False
else:
    CELERY_BROKER_URL        = 'memory://'
    CELERY_RESULT_BACKEND    = 'cache+memory://'
    CELERY_TASK_ALWAYS_EAGER = True

CELERY_RESULT_EXPIRES    = 3600          # resultados caducan en 1 hora
CELERY_ACCEPT_CONTENT    = ['json']
CELERY_TASK_SERIALIZER   = 'json'
CELERY_RESULT_SERIALIZER = 'json'
CELERY_TIMEZONE          = TIME_ZONE
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_SOFT_TIME_LIMIT = 300        # 5 min
CELERY_TASK_TIME_LIMIT      = 360        # 6 min (límite duro)
CELERY_TASK_DEFAULT_QUEUE   = 'erp_django'
CELERY_TASK_EAGER_PROPAGATES = True      # en EAGER, las excepciones se propagan
# ─── W17: Correo (django-anymail + SendGrid) ──────────────────────────────
# Con SENDGRID_API_KEY → envío real por la API HTTPS de SendGrid (Render Free
# bloquea SMTP). Sin la clave → los correos se imprimen en la consola.
# En los tests Django usa siempre el backend locmem (no envía nada).
SENDGRID_API_KEY    = env('SENDGRID_API_KEY', default='')
DEFAULT_FROM_EMAIL  = env('DEFAULT_FROM_EMAIL', default='ERP Django <noreply@localhost>')
SERVER_EMAIL        = DEFAULT_FROM_EMAIL
ADMIN_EMAIL         = env('ADMIN_EMAIL', default='')   # destino de alertas de stock
if SENDGRID_API_KEY:
    EMAIL_BACKEND = 'anymail.backends.sendgrid.EmailBackend'
    ANYMAIL = {'SENDGRID_API_KEY': SENDGRID_API_KEY}
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

# ─── W18: Celery Beat — tareas programadas ────────────────────────────────
# Beat es el "reloj": a la hora indicada mete la tarea en la cola y el worker
# la ejecuta. En Render corre embebido en el worker (docker-entrypoint.sh).
# Las horas son HH:MM en hora de México y se cambian desde Render → Environment
# sin tocar código. Un valor con formato inválido vuelve al valor por defecto.
from celery.schedules import crontab


def _hora_hhmm(valor: str, defecto: tuple) -> tuple:
    """Convierte 'HH:MM' en (hora, minuto); si es inválida usa el defecto."""
    try:
        h, m = (int(x) for x in str(valor).strip().split(':'))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h, m
    except ValueError:
        pass
    return defecto


REPORTE_DIARIO_HORA = env('REPORTE_DIARIO_HORA', default='23:00')
ALERTA_STOCK_HORA   = env('ALERTA_STOCK_HORA',   default='08:05')
_rep_h, _rep_m = _hora_hhmm(REPORTE_DIARIO_HORA, (23, 0))
_stk_h, _stk_m = _hora_hhmm(ALERTA_STOCK_HORA,   (8, 5))

# URL pública para los enlaces de los correos (Render la inyecta sola).
SITE_URL = env('SITE_URL', default=env('RENDER_EXTERNAL_URL', default=''))

CELERY_BEAT_SCHEDULE = {
    # Una vez al día revisa el stock; el correo sale SOLO si hay productos bajos.
    'alerta-stock-bajo-diaria': {
        'task':     'ventas.verificar_stock_bajo',
        'schedule': crontab(hour=_stk_h, minute=_stk_m),
        'args':     (5,),   # umbral: menos de 5 unidades
    },
    # Corte de las ventas de HOY; el correo sale SOLO si hubo ventas.
    'reporte-ventas-diario': {
        'task':     'ventas.reporte_ventas_diario',
        'schedule': crontab(hour=_rep_h, minute=_rep_m),
    },
    # W20: los reportes exportados tienen datos de clientes; no se guardan
    # para siempre (se borran los de más de 48 h).
    'limpiar-exportaciones-viejas': {
        'task':     'reportes.limpiar_exportaciones_viejas',
        'schedule': crontab(hour=3, minute=30),
    },
}
CELERY_BEAT_TIMEZONE = TIME_ZONE   # horas en México, no en UTC

# ─── W19: Caché (dashboard de KPIs) ───────────────────────────────────────
# Redis DB /1, separada del broker de Celery (/0): así un cache.clear() nunca
# borra tareas en cola. Django 5.2 trae el backend de Redis (sin django-redis).
# REDIS_CACHE_URL vacía (laboratorio sin Docker) o tests → caché en memoria,
# así el dashboard nunca da error 500 por no tener Redis encendido.
REDIS_CACHE_URL = env('REDIS_CACHE_URL', default='')

if REDIS_CACHE_URL and 'test' not in sys.argv:
    CACHES = {
        'default': {
            'BACKEND':    'django.core.cache.backends.redis.RedisCache',
            'LOCATION':   REDIS_CACHE_URL,      # termina en /1
            'TIMEOUT':    300,                  # 5 minutos por defecto
            'KEY_PREFIX': 'erp',
        }
    }
else:
    CACHES = {
        'default': {
            'BACKEND':  'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'erp-local',
        }
    }

# ── DJANGO-SIMPLE-HISTORY (W21) ────────────────────────────────────────────
# Solo auditoría: sin botón «Revertir» en el admin.
SIMPLE_HISTORY_REVERT_DISABLED = True

# ── DJANGO-DEBUG-TOOLBAR (W23) — SOLO DESARROLLO ──────────────────────────
# Se activa únicamente si: DEBUG=True, el paquete está instalado
# (requirements-dev.txt, que Render NO instala) y no se están corriendo
# tests. Así nunca llega a producción aunque settings_prod herede este archivo.
import importlib.util

DEBUG_TOOLBAR_ACTIVA = (
    DEBUG
    and 'test' not in sys.argv
    and importlib.util.find_spec('debug_toolbar') is not None
)
if DEBUG_TOOLBAR_ACTIVA:
    INSTALLED_APPS += ['debug_toolbar']
    # Va lo más arriba posible, pero después de lo que codifica la respuesta.
    MIDDLEWARE.insert(0, 'debug_toolbar.middleware.DebugToolbarMiddleware')
    INTERNAL_IPS = ['127.0.0.1', 'localhost']
