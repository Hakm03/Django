"""`python manage.py diseno` — levanta el ERP en MODO DISEÑO.

    python manage.py diseno              # http://127.0.0.1:8001/
    python manage.py diseno --puerto 9000
    python manage.py diseno --reiniciar  # borra db_diseno.sqlite3 y la vuelve a llenar

Hace tres cosas, todas con core.settings_diseno:
  1. migrate sobre db_diseno.sqlite3 (base aparte; db.sqlite3 no se toca);
  2. la primera vez, preparar_demo_frontend (usuarios por rol + datos demo);
  3. runserver con el frontend nuevo activo.
Las plantillas, el CSS y el JS se recargan al guardar: solo refresca el navegador.

Usa el puerto 8001 para poder tener abierto a la vez el sitio normal (8000).
"""
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

SETTINGS_DISENO = 'core.settings_diseno'


class Command(BaseCommand):
    help = 'Levanta el ERP en modo diseño (frontend nuevo + base de datos demo aparte).'

    def add_arguments(self, parser):
        parser.add_argument('--puerto', default='8001')
        parser.add_argument('--reiniciar', action='store_true',
                            help='Borra la base de diseño y la crea de nuevo con datos demo.')

    def handle(self, *args, **opciones):
        if not settings.DEBUG:
            raise CommandError('El modo diseño es solo para desarrollo (DEBUG=True).')
        base = Path(settings.BASE_DIR)
        bd = base / 'db_diseno.sqlite3'
        manage = str(base / 'manage.py')
        entorno = {**os.environ, 'DJANGO_SETTINGS_MODULE': SETTINGS_DISENO}

        def correr(*argumentos):
            resultado = subprocess.run([sys.executable, manage, *argumentos], env=entorno)
            if resultado.returncode != 0:
                raise CommandError(f'Falló: manage.py {" ".join(argumentos)}')

        if opciones['reiniciar'] and bd.exists():
            bd.unlink()
            self.stdout.write('Base de diseño borrada.')
        nueva = not bd.exists()

        self.stdout.write(self.style.MIGRATE_HEADING('1/3 Preparando db_diseno.sqlite3…'))
        correr('migrate', '--verbosity', '0')
        if nueva:
            self.stdout.write(self.style.MIGRATE_HEADING('2/3 Datos y usuarios demo…'))
            correr('preparar_demo_frontend')
        else:
            self.stdout.write('2/3 Datos demo ya cargados (usa --reiniciar para empezar de cero; '
                              '"preparar_demo_frontend --claves" con --settings=core.settings_diseno '
                              'para nuevas contraseñas).')

        self.stdout.write(self.style.SUCCESS(
            f'3/3 Modo diseño en http://127.0.0.1:{opciones["puerto"]}/  (Ctrl+C para salir)'))
        try:
            subprocess.run([sys.executable, manage, 'runserver', opciones['puerto']], env=entorno)
        except KeyboardInterrupt:
            pass
