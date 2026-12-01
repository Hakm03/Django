# Auditoría de Rendimiento SQL — W23
## ERP Django · 01/12/2026

## Método
Se contaron las consultas SQL de 25 vistas con `CaptureQueriesContext`, primero con
1 registro de cada tipo y luego con 21. **Si el número crece con los registros, hay
un N+1** (una consulta extra por cada fila). En el navegador se puede ver lo mismo con
`django-debug-toolbar` → panel *SQL* (solo en desarrollo, con `DEBUG=True`).

## Resultados

| Vista | 1 registro | 21 registros | Estado |
|---|---|---|---|
| `/ventas/` (lista) | 5 | **24** | ❌ N+1 → corregido: **5 / 5** |
| Admin · productos | 14 | **74** | ❌ N+1 → corregido: **11 / 11** |
| Admin · ventas | 11 | **31** | ❌ N+1 → corregido: **11 / 11** |
| Productos (lista, detalle, historial, impresión) | 3–8 | 3–8 | ✅ |
| Clientes y proveedores (lista y detalle) | 4–5 | 4–5 | ✅ |
| Ventas (detalle, tickets en lote) | 5–6 | 5–6 | ✅ |
| Reporte (internas, tienda, vista previa) | 8–9 | 8–9 | ✅ |
| Exportar Excel / CSV | 5–7 | 5–7 | ✅ |
| Historial de pedido | 5 | 5 | ✅ |
| Dashboard (sin caché) | 16 | 16 | ✅ (con caché: casi 0) |
| Catálogo, admin pedidos, API | 4–8 | 4–8 | ✅ |

## Causas y arreglos

1. **`/ventas/`**: cada fila mostraba `venta.total`, que suma las líneas → 1 consulta
   por venta. Arreglo: `.prefetch_related('detalles')` en `VentaListView`.
2. **Admin de productos**: `categoria` y `proveedor` en la lista → 2–3 consultas por
   fila. Arreglo: `list_select_related = ['categoria', 'proveedor']`.
3. **Admin de ventas**: `cliente` y `total_admin` por fila. Arreglo:
   `list_select_related = ['cliente']` + `prefetch_related('detalles')` en `get_queryset`.

Lo que la guía señalaba como N+1 (`reportes/exports.py`, reporte de ventas) **ya estaba
resuelto** desde W20 con `select_related`/`prefetch_related`.

## Protección a futuro
`tests/test_w23_rendimiento.py` fija un tope de consultas por vista y falla si alguna
vuelve a crecer al pasar de 1 a 15 registros.

## debug-toolbar
- Se instala con `requirements-dev.txt` (Render no lo instala).
- Se activa solo con `DEBUG=True`, paquete instalado y fuera de tests
  (`DEBUG_TOOLBAR_ACTIVA` en `core/settings.py`). Rutas `__debug__/` condicionadas.
- Para usarla: `python manage.py runserver` → abre cualquier página → pestaña
  lateral **DjDT** → panel **SQL**.
