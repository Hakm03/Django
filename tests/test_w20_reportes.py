"""Suite de pruebas W20 — Reporte filtrable y exportación adaptativa.

Cubre: permisos, filtros por canal, exportación inmediata (Excel/PDF),
exportación en segundo plano (Celery en modo EAGER), descarga protegida,
correo de aviso y limpieza de exportaciones viejas.

Ejecutar con:
    python manage.py test tests.test_w20_reportes --verbosity=2
"""
import io
import shutil
import tempfile
from datetime import timedelta
from decimal import Decimal
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth.models import Permission, User
from django.core import mail
from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from clientes.models import Cliente
from configuracion.models import ConfiguracionERP
from productos.models import Categoria, Producto
from reportes.models import ExportacionReporte
from reportes.tasks import generar_exportacion_async, limpiar_exportaciones_viejas
from ventas.models import DetalleVenta, Pedido, Venta

XLSX = 'spreadsheetml'


def _hay_weasyprint() -> bool:
    try:
        import weasyprint  # noqa: F401
        return True
    except (ImportError, OSError):
        return False


HAY_WEASYPRINT = _hay_weasyprint()
MEDIA_TMP = tempfile.mkdtemp(prefix='erp_w20_')
_n = 0


def _usuario(nombre='gerente', con_permiso=True, email='gerente@test.com'):
    user = User.objects.create_user(nombre, password='pass', email=email)
    if con_permiso:
        user.user_permissions.add(Permission.objects.get(
            codename='view_pedido', content_type__app_label='ventas'))
    return user


@override_settings(MEDIA_ROOT=MEDIA_TMP,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   CELERY_TASK_ALWAYS_EAGER=True,
                   CELERY_TASK_EAGER_PROPAGATES=True,
                   SITE_URL='https://erp.test')
class Base(TestCase):

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        ConfiguracionERP.get_instance()
        cat = Categoria.objects.create(nombre='General')
        self.cafe = Producto.objects.create(
            nombre='Café', precio=Decimal('100.00'), stock=50, categoria=cat)
        self.taza = Producto.objects.create(
            nombre='Taza', precio=Decimal('50.00'), stock=50, categoria=cat)
        self.ana = Cliente.objects.create(nombre='Ana', correo='ana@test.com')
        self.beto = Cliente.objects.create(nombre='Beto', correo='beto@test.com')
        self.user = _usuario()
        self.client.force_login(self.user)

    def _venta(self, cliente, *lineas, dias_atras=0):
        venta = Venta.objects.create(cliente=cliente)
        for producto, cantidad in lineas:
            DetalleVenta.objects.create(venta=venta, producto=producto,
                                        cantidad=cantidad,
                                        precio_unitario=producto.precio)
        if dias_atras:
            Venta.objects.filter(pk=venta.pk).update(
                fecha=timezone.now() - timedelta(days=dias_atras))
        return venta

    def _pedido(self, cliente, estado, total='100.00'):
        global _n
        _n += 1
        return Pedido.objects.create(
            numero_pedido=f'PED-W20-{_n:04d}', cliente=cliente, estado=estado,
            total_pagado=Decimal(total),
            items_snapshot=[{'producto_id': self.cafe.pk, 'nombre': 'Café',
                             'cantidad': 1, 'precio': total}])

    def _get(self, **params):
        return self.client.get(reverse('reportes:reporte_ventas'), params)

    def _exportar(self, **params):
        return self.client.get(reverse('reportes:exportar'), params)


# ── Acceso ───────────────────────────────────────────────────────────────

class AccesoTest(Base):

    def test_sin_sesion_redirige_a_login(self):
        self.client.logout()
        for url in (reverse('reportes:reporte_ventas'), reverse('reportes:exportar')):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 302, url)
            self.assertIn('/accounts/login/', r['Location'])

    def test_sin_permiso_recibe_403(self):
        self.client.force_login(_usuario('curioso', con_permiso=False))
        self.assertEqual(self._get().status_code, 403)
        self.assertEqual(self._exportar(formato='excel').status_code, 403)

    def test_con_permiso_200(self):
        r = self._get()
        self.assertEqual(r.status_code, 200)
        self.assertTemplateUsed(r, 'reportes/reporte_ventas.html')

    def test_dashboard_enlaza_al_reporte(self):
        r = self.client.get(reverse('reportes:inicio'))
        self.assertContains(r, reverse('reportes:reporte_ventas'))


# ── Filtros ──────────────────────────────────────────────────────────────

class FiltrosInternasTest(Base):

    def test_filtra_por_cliente(self):
        self._venta(self.ana, (self.cafe, 1))
        self._venta(self.beto, (self.taza, 1))
        r = self._get(canal='internas', cliente=self.ana.pk)
        self.assertEqual([f['cliente'] for f in r.context['filas']], ['Ana'])

    def test_filtra_por_producto_sin_duplicar(self):
        self._venta(self.ana, (self.cafe, 1), (self.cafe, 2))   # 2 líneas de café
        self._venta(self.beto, (self.taza, 1))
        r = self._get(canal='internas', producto=self.cafe.pk)
        self.assertEqual(r.context['total_filtrado'], 1)
        self.assertEqual(r.context['monto_total'], '300.00')

    def test_filtra_por_rango_de_fechas(self):
        self._venta(self.ana, (self.cafe, 1), dias_atras=10)
        self._venta(self.beto, (self.taza, 1))
        hoy = timezone.localdate()
        r = self._get(canal='internas',
                      fecha_after=(hoy - timedelta(days=1)).isoformat(),
                      fecha_before=hoy.isoformat())
        self.assertEqual([f['cliente'] for f in r.context['filas']], ['Beto'])

    def test_cliente_inactivo_sigue_en_el_filtro(self):
        self.ana.activo = False
        self.ana.save()
        r = self._get(canal='internas')
        self.assertIn(self.ana, list(r.context['filtro'].form.fields['cliente'].queryset))

    def test_total_es_del_reporte_completo_no_de_la_pagina(self):
        for _ in range(30):                       # paginate_by = 25
            self._venta(self.ana, (self.taza, 1))
        r = self._get(canal='internas')
        self.assertEqual(len(r.context['filas']), 25)
        self.assertEqual(r.context['monto_total'], '1500.00')

    def test_paginacion_no_repite_page(self):
        for _ in range(30):
            self._venta(self.ana, (self.taza, 1))
        r = self._get(canal='internas', page=2)
        self.assertNotIn('page=', r.context['qs_filtros'])
        self.assertContains(r, 'page=1')


class FiltrosTiendaTest(Base):

    def setUp(self):
        super().setUp()
        self.pagado = self._pedido(self.ana, 'pagado', '200.00')
        self.enviado = self._pedido(self.ana, 'enviado', '300.00')
        self.pendiente = self._pedido(self.beto, 'pendiente', '999.00')

    def _folios(self, r):
        return {f['folio'] for f in r.context['filas']}

    def test_por_defecto_solo_cobrados(self):
        r = self._get(canal='online')
        self.assertEqual(self._folios(r),
                         {self.pagado.numero_pedido, self.enviado.numero_pedido})
        self.assertEqual(r.context['monto_total'], '500.00')

    def test_filtrar_pendientes(self):
        r = self._get(canal='online', estado='pendiente')
        self.assertEqual(self._folios(r), {self.pendiente.numero_pedido})

    def test_todos_los_estados(self):
        self.assertEqual(len(self._get(canal='online', estado='todos').context['filas']), 3)

    def test_estado_invalido_cae_en_cobrados(self):
        r = self._get(canal='online', estado='<script>')
        self.assertEqual(len(r.context['filas']), 2)

    def test_canal_invalido_usa_internas(self):
        self.assertEqual(self._get(canal='hack').context['canal'], 'internas')

    def test_productos_del_pedido_salen_del_snapshot(self):
        self.assertContains(self._get(canal='online'), 'Café x1')


# ── Exportación inmediata ────────────────────────────────────────────────

class ExportacionInmediataTest(Base):

    def test_excel_descarga_con_filtros(self):
        self._venta(self.ana, (self.cafe, 2))
        self._venta(self.beto, (self.taza, 1))
        r = self._exportar(canal='internas', formato='excel', cliente=self.ana.pk)
        self.assertEqual(r.status_code, 200)
        self.assertIn(XLSX, r['Content-Type'])
        self.assertIn('attachment', r['Content-Disposition'])
        from openpyxl import load_workbook
        hoja = load_workbook(io.BytesIO(r.content)).active
        self.assertEqual(hoja.cell(row=2, column=3).value, 'Ana')
        self.assertEqual(hoja.cell(row=3, column=5).value, 'TOTAL')   # solo 1 fila
        self.assertEqual(Decimal(str(hoja.cell(row=3, column=6).value)),
                         Decimal('200.00'))

    def test_excel_no_ejecuta_formulas(self):
        malo = Cliente.objects.create(nombre='=HYPERLINK("http://x","clic")',
                                      correo='m@test.com')
        self._venta(malo, (self.cafe, 1))
        r = self._exportar(canal='internas', formato='excel')
        from openpyxl import load_workbook
        celda = load_workbook(io.BytesIO(r.content)).active.cell(row=2, column=3)
        self.assertEqual(celda.data_type, 's')

    def test_excel_de_la_tienda(self):
        self._pedido(self.ana, 'pagado', '120.00')
        r = self._exportar(canal='online', formato='excel')
        self.assertIn(XLSX, r['Content-Type'])
        self.assertIn('reporte_online_', r['Content-Disposition'])

    def test_formato_o_canal_invalido_400(self):
        self.assertEqual(self._exportar(formato='zip').status_code, 400)
        self.assertEqual(self._exportar(formato='excel', canal='x').status_code, 400)

    def test_pdf_sin_weasyprint_responde_503(self):
        self._venta(self.ana, (self.cafe, 1))
        with patch('core.pdf_utils.generar_pdf', side_effect=OSError('sin gtk')), \
             self.assertLogs('reportes.views', level='ERROR'):
            r = self._exportar(canal='internas', formato='pdf')
        self.assertEqual(r.status_code, 503)

    @patch('reportes.exports.MAX_FILAS_PDF', 1)
    def test_pdf_demasiado_grande_regresa_con_aviso(self):
        self._venta(self.ana, (self.cafe, 1))
        self._venta(self.beto, (self.cafe, 1))
        r = self._exportar(canal='internas', formato='pdf', cliente='')
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse('reportes:reporte_ventas'), r['Location'])
        self.assertIn('canal=internas', r['Location'])

    def test_plantilla_pdf_se_dibuja_con_filtros_y_total(self):
        """Prueba la plantilla aunque no haya WeasyPrint (se simula la conversión)."""
        self._venta(self.ana, (self.cafe, 2))
        with patch('core.pdf_utils.generar_pdf', return_value=b'%PDF-falso') as conv:
            r = self._exportar(canal='internas', formato='pdf', cliente=self.ana.pk)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content, b'%PDF-falso')
        html = conv.call_args.args[0]
        self.assertIn('Ventas internas', html)
        self.assertIn('Cliente: Ana', html)
        self.assertIn('$200.00', html)

    @skipUnless(HAY_WEASYPRINT, 'WeasyPrint no disponible (usar Docker)')
    def test_pdf_real(self):
        self._venta(self.ana, (self.cafe, 1))
        r = self._exportar(canal='internas', formato='pdf')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b'%PDF'))


# ── Exportación en segundo plano ─────────────────────────────────────────

class ExportacionAsincronaTest(Base):

    @patch('reportes.exports.UMBRAL_ASYNC', 0)
    def test_supera_umbral_crea_registro_genera_y_avisa(self):
        self._venta(self.ana, (self.cafe, 1))
        r = self._exportar(canal='internas', formato='excel', cliente=self.ana.pk)
        exp = ExportacionReporte.objects.get()
        self.assertRedirects(r, reverse('reportes:exportacion_en_proceso', args=[exp.pk]),
                             fetch_redirect_response=False)
        self.assertEqual(exp.filtros, {'canal': 'internas', 'cliente': str(self.ana.pk)})
        self.assertTrue(exp.completado)          # EAGER: ya corrió
        self.assertTrue(exp.correo_enviado)
        self.assertEqual(len(mail.outbox), 1)
        cuerpo = mail.outbox[0].body
        self.assertIn('https://erp.test' + reverse(
            'reportes:descargar_exportacion', args=[exp.pk]), cuerpo)
        self.assertNotIn('/media/', cuerpo)

    @patch('reportes.exports.UMBRAL_ASYNC', 0)
    def test_broker_caido_no_rompe_la_pagina(self):
        self._venta(self.ana, (self.cafe, 1))
        with patch('reportes.tasks.generar_exportacion_async.delay',
                   side_effect=ConnectionError('redis')), \
             self.assertLogs('reportes.views', level='ERROR'):
            r = self._exportar(canal='internas', formato='excel')
        self.assertEqual(r.status_code, 302)
        self.assertIn('No se pudo iniciar', ExportacionReporte.objects.get().error)

    def _exportacion(self, **extra):
        datos = {'usuario': self.user, 'canal': 'internas', 'formato': 'excel',
                 'filtros': {}}
        datos.update(extra)
        return ExportacionReporte.objects.create(**datos)

    def test_tarea_reconstruye_los_filtros(self):
        self._venta(self.ana, (self.cafe, 1))
        self._venta(self.beto, (self.taza, 1))
        exp = self._exportacion(filtros={'cliente': str(self.beto.pk)})
        resultado = generar_exportacion_async.delay(exp.pk).get()
        self.assertEqual(resultado['filas'], 1)
        exp.refresh_from_db()
        from openpyxl import load_workbook
        with exp.archivo.open('rb') as f:
            hoja = load_workbook(f).active
        self.assertEqual(hoja.cell(row=2, column=3).value, 'Beto')

    def test_tarea_es_idempotente(self):
        exp = self._exportacion()
        generar_exportacion_async.delay(exp.pk)
        self.assertEqual(generar_exportacion_async.delay(exp.pk).get()['estado'], 'omitido')
        self.assertEqual(len(mail.outbox), 1)

    def test_usuario_sin_correo_no_recibe_nada_pero_se_completa(self):
        self.user.email = ''
        self.user.save()
        exp = self._exportacion()
        with self.assertLogs('reportes.tasks', level='WARNING'):
            generar_exportacion_async.delay(exp.pk)
        exp.refresh_from_db()
        self.assertTrue(exp.completado)
        self.assertEqual(len(mail.outbox), 0)

    @patch('reportes.exports.MAX_FILAS_PDF', 0)
    def test_pdf_demasiado_grande_queda_como_error(self):
        self._venta(self.ana, (self.cafe, 1))
        exp = self._exportacion(formato='pdf')
        with self.assertLogs('reportes.tasks', level='WARNING'):
            generar_exportacion_async.delay(exp.pk)
        exp.refresh_from_db()
        self.assertFalse(exp.completado)
        self.assertIn('Excel', exp.error)

    def test_pdf_sin_weasyprint_queda_como_error(self):
        exp = self._exportacion(formato='pdf')
        with patch('core.pdf_utils.generar_pdf', side_effect=OSError('sin gtk')), \
             self.assertLogs('reportes.tasks', level='ERROR'):
            generar_exportacion_async.delay(exp.pk)
        exp.refresh_from_db()
        self.assertIn('no está disponible', exp.error)

    def test_exportacion_inexistente(self):
        with self.assertLogs('reportes.tasks', level='ERROR'):
            self.assertEqual(generar_exportacion_async.delay(9999).get()['estado'], 'error')


# ── Página de espera y descarga protegida ────────────────────────────────

class DescargaProtegidaTest(Base):

    def setUp(self):
        super().setUp()
        self.exp = ExportacionReporte.objects.create(
            usuario=self.user, canal='internas', formato='excel', filtros={})

    def _lista(self):
        self.exp.archivo.save('r.xlsx', ContentFile(b'contenido'), save=False)
        self.exp.completado = True
        self.exp.save()

    def test_pendiente_se_recarga_sola(self):
        r = self.client.get(reverse('reportes:exportacion_en_proceso', args=[self.exp.pk]))
        self.assertContains(r, 'http-equiv="refresh"')

    def test_lista_muestra_boton_de_descarga_protegida(self):
        self._lista()
        r = self.client.get(reverse('reportes:exportacion_en_proceso', args=[self.exp.pk]))
        self.assertNotContains(r, 'http-equiv="refresh"')
        self.assertContains(r, reverse('reportes:descargar_exportacion', args=[self.exp.pk]))
        self.assertNotContains(r, self.exp.archivo.url)

    def test_duenio_descarga(self):
        self._lista()
        r = self.client.get(reverse('reportes:descargar_exportacion', args=[self.exp.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIn('attachment', r['Content-Disposition'])
        self.assertEqual(b''.join(r.streaming_content), b'contenido')

    def test_otro_usuario_recibe_404(self):
        self._lista()
        self.client.force_login(_usuario('otro_gerente'))
        for nombre in ('descargar_exportacion', 'exportacion_en_proceso'):
            r = self.client.get(reverse(f'reportes:{nombre}', args=[self.exp.pk]))
            self.assertEqual(r.status_code, 404, nombre)

    def test_sin_sesion_no_descarga(self):
        self._lista()
        self.client.logout()
        r = self.client.get(reverse('reportes:descargar_exportacion', args=[self.exp.pk]))
        self.assertEqual(r.status_code, 302)

    def test_no_lista_redirige_a_espera(self):
        r = self.client.get(reverse('reportes:descargar_exportacion', args=[self.exp.pk]))
        self.assertRedirects(r, reverse('reportes:exportacion_en_proceso', args=[self.exp.pk]))

    def test_archivo_borrado_del_disco_avisa(self):
        """Render borra el disco al reiniciar: se avisa en vez de dar 500."""
        self._lista()
        self.exp.archivo.storage.delete(self.exp.archivo.name)
        r = self.client.get(reverse('reportes:descargar_exportacion', args=[self.exp.pk]))
        self.assertEqual(r.status_code, 302)
        self.exp.refresh_from_db()
        self.assertFalse(self.exp.completado)
        self.assertIn('ya no está disponible', self.exp.error)


# ── Limpieza y admin ─────────────────────────────────────────────────────

class LimpiezaYAdminTest(Base):

    def test_limpieza_borra_solo_las_viejas_y_su_archivo(self):
        vieja = ExportacionReporte.objects.create(
            usuario=self.user, formato='excel', completado=True)
        vieja.archivo.save('vieja.xlsx', ContentFile(b'x'))
        nombre = vieja.archivo.name
        ExportacionReporte.objects.filter(pk=vieja.pk).update(
            creado=timezone.now() - timedelta(hours=49))
        nueva = ExportacionReporte.objects.create(usuario=self.user, formato='excel')
        self.assertEqual(limpiar_exportaciones_viejas()['borradas'], 1)
        self.assertEqual(list(ExportacionReporte.objects.all()), [nueva])
        self.assertFalse(vieja.archivo.storage.exists(nombre))

    def test_admin_lista_sin_boton_agregar(self):
        admin = User.objects.create_superuser('root', 'root@test.com', 'pass')
        self.client.force_login(admin)
        url = reverse('admin:reportes_exportacionreporte_changelist')
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('admin:reportes_exportacionreporte_add')).status_code, 403)
