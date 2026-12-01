# Sprint 6 Retrospective — ERP Django
## Semanas W19–W21 · Espiral 7: Dashboard y Reportes

**Fecha:** 30/11/2026

## ¿Qué funcionó bien? (Keep)
1. **Una sola fuente para las cifras** (`ventas/metricas.py`): dashboard, reporte
   filtrable y correo diario siempre dan el mismo total.
2. **`reportes/exports.py` compartido**: la vista, la tarea de Celery y el envío
   por correo producen exactamente el mismo archivo.
3. **Revisar las guías antes de programar** evitó errores reales: versión de
   simple-history incompatible, `DateRangeWidget` vs `RangeWidget`, `.update()`
   que se salta el historial, ajustes que no existen.

## ¿Qué mejorar? (Improve)
1. Los pedidos pendientes se mezclaban con las ventas en «Todos los estados».
   Ahora van aparte, pero debió pensarse desde el diseño de W20.
2. Las ediciones de productos solo piden iniciar sesión y el registro es
   abierto: cualquier cuenta nueva podría editar precios. Pasa al Sprint 7.
3. El descuento de stock del webhook no queda en el historial (usa `.update()`
   atómico). Se explica en la vista; un registro de movimientos de inventario
   lo resolvería.

## Acción de mejora (Kaizen) para Sprint 7
Exigir permisos de modelo (`add/change_producto`, etc.) en las vistas de
escritura, no solo login, con tests de 403 para cuentas sin grupo.

## Velocidad del Sprint 6

| HU | Puntos | Estado |
|---|---|---|
| HU-E7-01 · 5 KPIs | 3 | ✅ |
| HU-E7-02 · Gráfica 7 días | 3 | ✅ |
| HU-E7-03 · Top 5 productos | 2 | ✅ |
| HU-E7-04 · Exportar reportes por fecha | 3 | ✅ |
| HU-E7-05 · Filtrar por producto y cliente | 2 | ✅ |
| HU-E7-06 · Histórico de precios | 3 | ✅ |
| HU-E7-07 · Dashboard < 1 s (caché) | 2 | ✅ |

**Velocidad Sprint 6:** 18 puntos (más la ampliación de reportes fuera de plan).
**Tests al cierre:** 458 OK (6 skipped por WeasyPrint/Redis no disponibles en Windows).
