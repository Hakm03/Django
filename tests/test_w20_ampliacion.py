"""Suite W20 (ampliación) — tienda en línea al 100 %, pendientes aparte,
CSV, vista previa del reporte y envío por correo.

Ejecutar con:
    python manage.py test tests.test_w20_ampliacion --verbosity=2
"""
import csv
import io
from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from ventas.models import Pedido

from .test_w20_reportes import Base, _usuario


class TiendaBase(Base):

    def setUp(self):
        super().setUp()
        cache.clear()   # el límite de envíos por hora vive en la caché
        self.p_pagado = self._pedido(self.ana, 'pagado', '100.00')
        self.p_enviado = self._pedido(self.ana, 'enviado', '200.00')
        self.p_entregado = self._pedido(self.beto, 'entregado', '300.00')
        self.p_pendiente = self._pedido(self.ana, 'pendiente', '40.00')
        self.p_cancelado = self._pedido(self.beto, 'cancelado', '70.00')

    def _folios(self, r):
        return {f['folio'] for f in r.context['filas']}

    def _hace(self, pedido, **delta):
        Pedido.objects.filter(pk=pedido.pk).update(
            fecha_pedido=timezone.now() - timedelta(**delta))


# ── Filtros de la tienda en línea ───────────────────────────────────────

class FiltrosTiendaTest(TiendaBase):

    def test_por_defecto_solo_cobrados(self):
        r = self._get(canal='online')
        self.assertEqual(self._folios(r), {self.p_pagado.numero_pedido,
                                           self.p_enviado.numero_pedido,
                                           self.p_entregado.numero_pedido})
        self.assertEqual(r.context['monto_total'], '600.00')

    def test_cada_estado_filtra_exactamente(self):
        casos = {
            'pendiente': self.p_pendiente, 'pagado': self.p_pagado,
            'enviado': self.p_enviado, 'entregado': self.p_entregado,
            'cancelado': self.p_cancelado,
        }
        for estado, pedido in casos.items():
            with self.subTest(estado=estado):
                r = self._get(canal='online', estado=estado)
                self.assertEqual(self._folios(r), {pedido.numero_pedido})

    def test_todos_incluye_los_cinco(self):
        r = self._get(canal='online', estado='todos')
        self.assertEqual(len(r.context['filas']), 5)

    def test_estado_invalido_cae_en_cobrados(self):
        r = self._get(canal='online', estado='hackeado')
        self.assertEqual(len(r.context['filas']), 3)
        self.assertNotIn(self.p_pendiente.numero_pedido, self._folios(r))

    def test_cliente_y_estado_combinados(self):
        r = self._get(canal='online', cliente=self.ana.pk, estado='enviado')
        self.assertEqual(self._folios(r), {self.p_enviado.numero_pedido})
        r = self._get(canal='online', cliente=self.beto.pk)
        self.assertEqual(self._folios(r), {self.p_entregado.numero_pedido})

    def test_rango_de_fechas_en_la_tienda(self):
        self._hace(self.p_pagado, days=10)
        hoy = timezone.localdate()
        r = self._get(canal='online', fecha_after=str(hoy - timedelta(days=1)),
                      fecha_before=str(hoy))
        self.assertNotIn(self.p_pagado.numero_pedido, self._folios(r))
        self.assertIn(self.p_enviado.numero_pedido, self._folios(r))
        r = self._get(canal='online', fecha_before=str(hoy - timedelta(days=5)))
        self.assertEqual(self._folios(r), {self.p_pagado.numero_pedido})

    def test_fecha_hasta_incluye_todo_el_dia(self):
        hoy = timezone.localdate()
        r = self._get(canal='online', fecha_after=str(hoy), fecha_before=str(hoy))
        self.assertEqual(len(r.context['filas']), 3)

    def test_fecha_invalida_muestra_error_y_no_rompe(self):
        r = self._get(canal='online', fecha_after='no-es-fecha')
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context['filtro'].form.errors)


# ── Pendientes de pago, aparte ──────────────────────────────────────────

class PendientesAparteTest(TiendaBase):

    def test_panel_aparte_y_no_suma_al_total(self):
        r = self._get(canal='online')
        panel = r.context['pendientes']
        self.assertEqual(panel['cantidad'], 1)
        self.assertEqual(panel['monto'], '40.00')
        self.assertEqual(panel['filas'][0]['folio'], self.p_pendiente.numero_pedido)
        self.assertEqual(r.context['monto_total'], '600.00')
        self.assertContains(r, 'Pendientes de pago')
        self.assertContains(r, 'Esperando a Stripe')

    def test_panel_respeta_el_filtro_de_cliente(self):
        r = self._get(canal='online', cliente=self.beto.pk)
        self.assertIsNone(r.context['pendientes'])
        r = self._get(canal='online', cliente=self.ana.pk)
        self.assertEqual(r.context['pendientes']['cantidad'], 1)

    def test_panel_respeta_el_rango_de_fechas(self):
        self._hace(self.p_pendiente, days=10)
        hoy = timezone.localdate()
        r = self._get(canal='online', fecha_after=str(hoy))
        self.assertIsNone(r.context['pendientes'])

    def test_sin_panel_si_ya_se_ven_en_la_tabla(self):
        for estado in ('pendiente', 'todos'):
            with self.subTest(estado=estado):
                self.assertIsNone(self._get(canal='online', estado=estado)
                                  .context['pendientes'])

    def test_sin_panel_en_ventas_internas(self):
        self.assertIsNone(self._get(canal='internas').context['pendientes'])

    def test_ver_todos_lleva_a_estado_pendiente_con_filtros(self):
        r = self._get(canal='online', cliente=self.ana.pk)
        qs = r.context['pendientes']['qs_ver_todos']
        self.assertIn('estado=pendiente', qs)
        self.assertIn(f'cliente={self.ana.pk}', qs)

    def test_pendiente_de_mas_de_24h_se_marca_sin_pago(self):
        self._hace(self.p_pendiente, hours=30)
        r = self._get(canal='online')
        self.assertTrue(r.context['pendientes']['filas'][0]['demorado'])
        self.assertContains(r, 'Sin pago (+24 h)')

    def test_solo_pendientes_etiqueta_por_confirmar(self):
        r = self._get(canal='online', estado='pendiente')
        self.assertEqual(r.context['resumen']['etiqueta'], 'Por confirmar')
        self.assertEqual(r.context['monto_total'], '40.00')

    def test_todos_separa_cobrado_por_confirmar_y_cancelado(self):
        r = self._get(canal='online', estado='todos')
        resumen = r.context['resumen']
        self.assertTrue(resumen['mixto'])
        self.assertEqual(r.context['monto_total'], '600.00')   # solo lo cobrado
        self.assertEqual(resumen['por_confirmar'], Decimal('40.00'))
        self.assertEqual(resumen['cancelado'], Decimal('70.00'))
        self.assertContains(r, 'Solo lo cobrado se suma al total')

    def test_kpi_del_dashboard_enlaza_a_los_pendientes(self):
        r = self.client.get(reverse('reportes:inicio'))
        self.assertContains(r, '?canal=online&amp;estado=pendiente')


# ── CSV y totales separados en los archivos ─────────────────────────────

class ExportacionesTest(TiendaBase):

    def _csv(self, r):
        texto = r.content.decode('utf-8')
        self.assertTrue(texto.startswith('﻿'))
        return list(csv.reader(io.StringIO(texto.lstrip('﻿'))))

    def test_csv_de_la_tienda_con_total(self):
        r = self._exportar(canal='online', formato='csv')
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r['Content-Type'])
        self.assertIn('.csv', r['Content-Disposition'])
        filas = self._csv(r)
        self.assertEqual(filas[0][0], 'Folio')
        self.assertEqual(len(filas), 1 + 3 + 1)
        self.assertEqual(filas[-1][4:], ['Total cobrado', '600.00'])

    def test_csv_sin_inyeccion_de_formulas(self):
        self.ana.nombre = '=HYPERLINK("http://malo")'
        self.ana.save()
        filas = self._csv(self._exportar(canal='online', formato='csv'))
        self.assertTrue(any(f[2].startswith("'=") for f in filas[1:]))

    def test_csv_nunca_va_a_segundo_plano(self):
        with patch('reportes.exports.UMBRAL_ASYNC', 1):
            r = self._exportar(canal='online', formato='csv')
        self.assertEqual(r.status_code, 200)
        self.assertIn('text/csv', r['Content-Type'])

    def test_excel_con_todos_separa_los_totales(self):
        from openpyxl import load_workbook
        r = self._exportar(canal='online', formato='excel', estado='todos')
        hoja = load_workbook(io.BytesIO(r.content)).active
        pie = {hoja.cell(row=f, column=5).value: hoja.cell(row=f, column=6).value
               for f in range(7, hoja.max_row + 1)}
        self.assertEqual(pie['Total cobrado'], 600)
        self.assertEqual(pie['Por confirmar (no cobrado)'], 40)
        self.assertEqual(pie['Cancelado (no cobrado)'], 70)


# ── Vista previa ────────────────────────────────────────────────────────

class VistaPreviaTest(TiendaBase):

    def _vp(self, **params):
        return self.client.get(reverse('reportes:vista_previa'), params)

    def test_muestra_reporte_formatos_y_correo(self):
        r = self._vp(canal='online')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'vista previa')
        for texto in ('formato=pdf', 'formato=excel', 'formato=csv',
                      'Enviar por correo', 'dialogo-correo'):
            self.assertContains(r, texto)
        self.assertContains(r, self.p_pagado.numero_pedido)
        self.assertContains(r, 'Pendientes de pago')

    def test_conserva_los_filtros_en_los_formatos(self):
        r = self._vp(canal='online', cliente=self.beto.pk)
        self.assertEqual(len(r.context['filas']), 1)
        self.assertIn(f'cliente={self.beto.pk}', r.context['formatos'][1]['url'])
        self.assertNotIn('papel=', r.context['formatos'][1]['url'])

    def test_papel_invalido_400(self):
        self.assertEqual(self._vp(papel='<script>').status_code, 400)

    def test_sin_permiso_403_y_sin_sesion_login(self):
        self.client.force_login(_usuario('curioso', con_permiso=False))
        self.assertEqual(self._vp().status_code, 403)
        self.client.logout()
        self.assertEqual(self._vp().status_code, 302)

    def test_recorta_filas_pero_no_los_totales(self):
        with patch('reportes.exports.MAX_FILAS_VISTA_PREVIA', 1):
            r = self._vp(canal='online')
        self.assertEqual(len(r.context['filas']), 1)
        self.assertTrue(r.context['recortado'])
        self.assertEqual(r.context['monto_total'], '600.00')

    def test_reporte_tiene_boton_de_vista_previa(self):
        r = self._get(canal='online')
        self.assertContains(r, reverse('reportes:vista_previa'))


# ── Enviar por correo ───────────────────────────────────────────────────

class EnviarCorreoTest(TiendaBase):

    def _enviar(self, **datos):
        base = {'canal': 'online', 'destinatarios': 'contador@empresa.com',
                'formato': 'csv', 'origen': 'reporte'}
        base.update(datos)
        return self.client.post(reverse('reportes:enviar_correo'), base)

    def test_envia_el_reporte_adjunto(self):
        r = self._enviar(formato='excel', mensaje='Te comparto el mes')
        self.assertEqual(r.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        correo = mail.outbox[0]
        self.assertEqual(correo.to, ['contador@empresa.com'])
        self.assertEqual(correo.reply_to, ['gerente@test.com'])
        nombre, contenido, tipo = correo.attachments[0]
        self.assertTrue(nombre.endswith('.xlsx'))
        self.assertIn('spreadsheetml', tipo)
        self.assertIn('Te comparto el mes', correo.body)
        self.assertIn('Total cobrado: $600.00', correo.body)

    def test_adjunto_respeta_los_filtros(self):
        self._enviar(cliente=self.beto.pk)
        _n, contenido, _t = mail.outbox[0].attachments[0]
        texto = contenido.decode('utf-8') if isinstance(contenido, bytes) else contenido
        self.assertIn(self.p_entregado.numero_pedido, texto)
        self.assertNotIn(self.p_pagado.numero_pedido, texto)

    def test_varios_destinatarios_y_copia_para_mi(self):
        self._enviar(destinatarios='a@x.com; b@x.com, A@x.com', copia_para_mi='on')
        self.assertEqual(mail.outbox[0].to, ['a@x.com', 'b@x.com', 'gerente@test.com'])

    def test_correo_invalido_no_envia(self):
        r = self._enviar(destinatarios='a@x.com, no-es-correo')
        self.assertEqual(len(mail.outbox), 0)
        mensajes = [str(m) for m in r.wsgi_request._messages]
        self.assertTrue(any('no es un correo válido' in m for m in mensajes))

    def test_maximo_de_destinatarios(self):
        lista = ', '.join(f'u{i}@x.com' for i in range(6))
        self._enviar(destinatarios=lista)
        self.assertEqual(len(mail.outbox), 0)

    def test_limite_de_envios_por_hora(self):
        with patch('reportes.views.MAX_ENVIOS_POR_HORA', 1):
            self._enviar()
            self._enviar()
        self.assertEqual(len(mail.outbox), 1)

    def test_pdf_sin_weasyprint_avisa_y_no_envia(self):
        with patch('core.pdf_utils.generar_pdf', side_effect=OSError('sin gtk')):
            r = self._enviar(formato='pdf', origen='vista_previa')
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn(reverse('reportes:vista_previa'), r['Location'])

    def test_pdf_demasiado_grande_se_rechaza(self):
        with patch('reportes.exports.MAX_FILAS_PDF', 1):
            self._enviar(formato='pdf')
        self.assertEqual(len(mail.outbox), 0)

    def test_asunto_sin_saltos_de_linea_y_mensaje_escapado(self):
        self._enviar(asunto='Hola\r\nBcc: espia@x.com', mensaje='<script>x</script>')
        correo = mail.outbox[0]
        self.assertEqual(correo.subject, 'Hola Bcc: espia@x.com')
        html = correo.alternatives[0][0]
        self.assertNotIn('<script>x</script>', html)
        self.assertIn('&lt;script&gt;', html)

    def test_solo_post_y_con_permiso(self):
        self.assertEqual(self.client.get(reverse('reportes:enviar_correo')).status_code, 405)
        self.client.force_login(_usuario('curioso', con_permiso=False))
        self.assertEqual(self._enviar().status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_regresa_al_origen_con_los_filtros(self):
        r = self._enviar(cliente=self.ana.pk, origen='https://malo.com')
        self.assertTrue(r['Location'].startswith(reverse('reportes:reporte_ventas')))
        self.assertIn(f'cliente={self.ana.pk}', r['Location'])
