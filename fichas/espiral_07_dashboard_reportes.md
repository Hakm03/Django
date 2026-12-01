# Ficha de Sistematización — Espiral 7
## ERP Django · Espiral E7: Dashboard y Reportes

| Campo | Contenido |
|---|---|
| **Número de espiral** | 7 |
| **Nombre del ciclo** | Dashboard y Reportes |
| **Semanas** | W19 – W21 |
| **Fecha de inicio** | ___/___/_____ |
| **Fecha de cierre** | 30/11/2026 |
| **Responsable** | [Nombre del estudiante] |
| **Asesor** | MC. Román Fernando López González |

## 1. Objetivo del ciclo
Implementar un módulo de inteligencia de negocio con dashboard de KPIs
cacheados, reportes filtrables con exportación adaptativa e histórico
completo de cambios de precio, con cifras idénticas en todo el sistema.

## 2. Tareas realizadas

| # | Tarea | Estado | Semana |
|---|---|---|---|
| 1 | Fix: recibo solo con pago confirmado; el webhook no retrocede estados | ✅ | W19 |
| 2 | `ventas/metricas.py`: cálculos compartidos (tienda cobrada + internas) | ✅ | W19 |
| 3 | CACHES con Redis DB `/1` (separada del broker `/0`) y plan B en memoria | ✅ | W19 |
| 4 | `DashboardView` con permiso y `cache.get_or_set()`; invalidación por señales | ✅ | W19 |
| 5 | `dashboard.html`: 5 KPIs + 3 gráficas Chart.js con tema claro/oscuro | ✅ | W19 |
| 6 | `reportes/filters.py`: filtros por canal (internas / tienda) | ✅ | W20 |
| 7 | `ExportacionReporte` + exportación Excel/PDF/CSV, síncrona o con Celery | ✅ | W20 |
| 8 | Pendientes de pago aparte, vista previa y envío del reporte por correo | ✅ | W20+ |
| 9 | django-simple-history 3.10.1 en `Producto` y `Pedido` | ✅ | W21 |
| 10 | `HistoricoProductoView`: línea de tiempo, variación de precio y gráfica | ✅ | W21 |
| 11 | Historial de estados del webhook de Stripe | ✅ | W21 |

## 3. Evidencias
- Dashboard: `/reportes/` → 5 KPIs + 3 gráficas (solo Gerente/superusuario).
- Reporte: `/reportes/ventas/?canal=online` → cobrados + panel de pendientes.
- Vista previa: `/reportes/vista-previa/` → Imprimir ▾, Exportar ▾, Enviar por correo.
- Histórico: `/productos/<id>/historico/` → línea de tiempo de cambios.
- Admin: botón «Historial» en productos y pedidos.
- Tests: `python manage.py test` → Ran 458 tests, OK (skipped=6).

## 4. Criterios de aceptación

| Criterio | Estado |
|---|---|
| GET /reportes/ → 5 KPIs cacheados; sin permiso → 403 | ✅ |
| 3 gráficas Chart.js renderizadas | ✅ |
| Reporte filtrado por fecha / cliente / producto / estado | ✅ |
| Exportación Excel, PDF y CSV; asíncrona > 1000 filas | ✅ |
| Pendientes de pago nunca suman al total cobrado | ✅ |
| Histórico de precios en línea de tiempo | ✅ |
| `history_type` '+' en creación, '~' en edición, '-' en borrado | ✅ |
| `diff_against()` detecta el campo precio | ✅ |
| 458 tests OK | ✅ |

## 5. Problemas encontrados
- La guía pedía `django-simple-history==3.5.0`, incompatible con Django 5.2 → 3.10.1.
- `RangeWidget` usa `_min/_max`, no `_after/_before` → el filtro de fechas se ignoraba.
- `.update()` no dispara señales ni historial → invalidación del caché y
  registro del historial hechos a mano en el webhook.
- La base local quedó vacía (0 bytes) tras restaurar el proyecto → `migrate`.

## 6. Lecciones aprendidas
1. Una cifra de negocio debe calcularse en un solo lugar.
2. Un pago «pendiente» no es una venta: separarlo evita reportes inflados.
3. Leer el código fuente de la versión instalada antes de seguir una guía.

## 7. Tiempo total invertido

| Categoría | Horas |
|---|---|
| Diseño | |
| Implementación | |
| Pruebas | |
| Documentación | |
| **Total Espiral 7** | |
