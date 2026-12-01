# Análisis de Cobertura — W22
## ERP Django · 01/12/2026

Comando: `coverage run manage.py test` y luego `coverage report` (configuración en `setup.cfg`,
cobertura de ramas activada; se excluyen migraciones, tests y settings).

## Primera corrida: 91.8 % (477 tests)

La cobertura ya superaba la meta porque cada guía desde W12 agregó sus tests.
Las brechas reales (no las de la guía) eran casos de error y bordes:

| Módulo | Cobertura | Qué faltaba |
|---|---|---|
| `catalogo/checkout_utils.py` | 81.1 % | Carrito con productos inválidos, inactivos, agotados o con precio cambiado |
| `catalogo/webhook_views.py` | 85.8 % | Sin secreto, payload o firma inválidos, metadata rota, stock insuficiente |
| `reportes/models.py` | 71.4 % | Textos de estado de la exportación |
| `reportes/tasks.py` | 82.5 % | Fallo del proveedor de correo y reintento ante un error inesperado |
| `proveedores/views.py`, `clientes/views.py` | 89–95 % | Mensajes de alta y baja |
| `core/pdf_utils.py` | 20.8 % | WeasyPrint no carga en Windows (ver abajo) |

## Acciones
- `tests/test_w22_integracion.py`: 7 flujos de punta a punta.
- `tests/test_w22_brechas.py`: 15 tests dirigidos a las brechas de la tabla.

## Segunda corrida: 93.5 % (499 tests)

| Lo que queda abajo del 90 % | Por qué |
|---|---|
| `core/pdf_utils.py` (20.8 %) | Requiere las librerías GTK de WeasyPrint: se cubre en Linux/Docker y en Render, no en Windows. Los tests de PDF se saltan solos (6 skipped). |
| `productos/admin.py`, `ventas/admin.py` (77–85 %) | Miniaturas de imagen y acciones del admin que dependen de archivos subidos y de `ADMIN_EMAIL`. |
| `ventas/management/commands/probar_correo.py` | Comando manual para probar SendGrid. |

**Conclusión:** la meta (≥ 80 %) se cumple con margen. Subir más allá del 93 % costaría
mucho más que lo que protege; lo valioso fueron los flujos E2E, que verifican que
dashboard, reportes, correo e historial dan las mismas cifras.

Reporte navegable: `coverage html` → `htmlcov/index.html` (no se sube a GitHub).
