# Sprint 6 Planning — ERP Django
## Semanas W19–W21 · Espiral 7: Dashboard y Reportes

**Sprint Goal:**
Al finalizar el Sprint 6, el ERP mostrará un dashboard con 5 KPIs y 3 gráficas,
reportes filtrables con exportación a Excel/PDF y el historial de cambios de
precio. Las cifras de venta serán siempre las mismas en el dashboard, los
reportes y el correo diario.

> Las guías W19–W21 traen al inicio una sección de correcciones para este
> proyecto; esa sección manda sobre el resto de la guía.

## HUs seleccionadas

| ID | Historia | Puntos | Semana |
|---|---|---|---|
| HU-E7-01 | Como gerente, quiero ver 5 KPIs clave del negocio | 3 | W19 |
| HU-E7-02 | Como gerente, quiero ver las ventas de los últimos 7 días en una gráfica | 3 | W19 |
| HU-E7-03 | Como gerente, quiero ver el top 5 de productos más vendidos | 2 | W19 |
| HU-E7-04 | Como admin, quiero exportar reportes filtrados por fecha | 3 | W20 |
| HU-E7-05 | Como admin, quiero filtrar reportes por producto y cliente | 2 | W20 |
| HU-E7-06 | Como admin, quiero ver el histórico de cambios de precio | 3 | W21 |
| HU-E7-07 | Como dev, quiero que el dashboard cargue en menos de 1 segundo | 2 | W19 |

**Total Sprint 6:** 18 puntos

## Decisiones del Sprint
- **Dos canales siempre sumados:** tienda en línea (pedidos pagados, enviados
  o entregados) + ventas internas. Todo sale de `ventas/metricas.py`, que
  también usa el reporte diario de W18.
- **Acceso por permiso**, no solo por login: `ventas.view_pedido` (Gerente y
  superusuario). El registro de cuentas es abierto.
- **Caché:** Redis DB `/1` con `REDIS_CACHE_URL`; si está vacía, caché en
  memoria. Se invalida al cambiar ventas, pedidos, productos o clientes.

## DoD — Sprint 6
- GET /reportes/ con permiso → 5 KPIs y 3 gráficas con datos reales.
- Sin sesión → login; con sesión sin permiso → 403.
- Segunda carga del dashboard sin recalcular (caché).
- Exportación de reportes filtrados a Excel/PDF (W20).
- Histórico de precios con django-simple-history (W21).
- `python manage.py test` → todo OK.

## Sprint Backlog — actualización W19

| Tarea | Estado |
|---|---|
| Fix: recibo solo con pago confirmado y webhook sin retroceder estados | ✅ W19 |
| `ventas/metricas.py`: cálculos compartidos (W18 reutiliza el mismo código) | ✅ W19 |
| CACHES con Redis /1 y plan B en memoria | ✅ W19 |
| `_calcular_kpis()`: 5 KPIs + 3 datasets (ambos canales) | ✅ W19 |
| `DashboardView` con permiso y `cache.get_or_set()` | ✅ W19 |
| `dashboard.html`: Chart.js, `json_script`, colores del tema claro/oscuro | ✅ W19 |
| Invalidación del caché por señales y en el webhook | ✅ W19 |
| Tests W19 (+33) y W02 actualizado → 355 tests OK (5 skipped) | ✅ W19 |

## Sprint Backlog — actualización W20

| Tarea | Estado |
|---|---|
| `reportes/filters.py`: ventas internas (fecha, cliente, producto) y tienda (fecha, cliente, estado; por defecto cobrados) | ✅ W20 |
| `ExportacionReporte` + migración `reportes/0001_exportacion_reporte` | ✅ W20 |
| Reporte `/reportes/ventas/` con pestañas por canal, total del filtro completo y paginación | ✅ W20 |
| `reportes/exports.py`: Excel sin inyección de fórmulas y PDF con WeasyPrint (máx. 500 filas, 503 sin WeasyPrint) | ✅ W20 |
| Exportación en segundo plano (> 1000 filas) con aviso por correo | ✅ W20 |
| Descarga protegida (dueño + permiso), nunca la URL pública de `/media/` | ✅ W20 |
| Limpieza diaria de exportaciones de más de 48 h (Celery Beat 03:30) | ✅ W20 |
| Tests W20 (+41) → 396 tests OK (6 skipped) | ✅ W20 |

## Sprint Backlog — ampliación W20 (pedida por el desarrollador)

| Tarea | Estado |
|---|---|
| Pedidos pendientes de pago (Stripe aún no confirma) en un panel aparte; nunca suman al total; > 24 h = sin pago | ✅ W20+ |
| «Todos los estados» desglosa cobrado / por confirmar / cancelado (pantalla, Excel, CSV, PDF) | ✅ W20+ |
| Exportación a CSV (siempre inmediata, sin inyección de fórmulas) | ✅ W20+ |
| Vista previa imprimible del reporte (Imprimir ▾ / Exportar ▾) | ✅ W20+ |
| Enviar el reporte filtrado por correo como adjunto (máx. 5 destinatarios, 10 envíos/hora) | ✅ W20+ |
| Tests de la ampliación (+39) → 435 tests OK | ✅ W20+ |

## Sprint Backlog — actualización W21

| Tarea | Estado |
|---|---|
| `django-simple-history==3.10.1` + middleware de usuario + sin «Revertir» | ✅ W21 |
| `HistoricalRecords` en `Producto` y `Pedido` (migraciones `0005` en cada app) | ✅ W21 |
| Webhook y checkout registran sus cambios de estado hechos con `.update()` | ✅ W21 |
| `HistoricoProductoView`: línea de tiempo, cambios de precio con variación %, gráfica | ✅ W21 |
| Admin con botón «Historial» (`SimpleHistoryAdmin`) en productos y pedidos | ✅ W21 |
| `populate_history --auto` en local (en Render, tras desplegar) | ✅ local / ⏳ Render |
| Tests W21 (+23) → 458 tests OK (6 skipped) | ✅ W21 |
