# Sprint 7 Planning — ERP Django
## Semanas W22–W24 · Espiral 8: Calidad y Entrega

**Sprint Goal:**
Al finalizar el Sprint 7, el ERP tendrá cobertura ≥ 80 %, tests de integración
para los flujos críticos, consultas SQL medidas y acotadas, y documentación
completa para la entrega final.

> Las guías W22–W24 traen al inicio una sección de correcciones para este
> proyecto; esa sección manda sobre el resto de la guía.
> Todo el sprint se trabaja en la rama `sprint7`; el push es al terminar W24.

## HUs seleccionadas

| ID | Historia | Puntos | Semana |
|---|---|---|---|
| HU-E8-01 | Como dev, quiero cobertura de código ≥ 80 % | 5 | W22 |
| HU-E8-02 | Como dev, quiero tests de integración de punta a punta | 5 | W22 |
| HU-E8-03 | Como dev, quiero factories con datos realistas | 3 | W22 |
| HU-E8-04 | Como admin, quiero el N+1 identificado y corregido | 3 | W23 |
| HU-E8-05 | Como dev, quiero django-debug-toolbar solo en desarrollo | 2 | W23 |
| HU-E8-06 | Como evaluador, quiero documentación técnica completa | 3 | W24 |
| HU-E8-07 | Como evaluador, quiero el sistema desplegado y funcional | 5 | W24 |

**Total Sprint 7:** 26 puntos

## DoD — Sprint 7
- `coverage report` → TOTAL ≥ 80 % (sin bajar `fail_under`).
- Flujos E2E verifican resultados reales (estado, stock, correo, historial, cifras).
- debug-toolbar solo con `DEBUG=True`, nunca en tests ni en Render.
- Presupuesto de consultas por vista que no crece con el número de filas.
- README y `docs/API.md` con el stack y los permisos reales, sin secretos.
- `python manage.py test` → todo OK.

## Sprint Backlog — actualización W22

| Tarea | Estado |
|---|---|
| `requirements-dev.txt`: coverage 7.8.2, factory-boy 3.3.3, Faker 37.12.0, debug-toolbar 5.2.0 | ✅ W22 |
| `setup.cfg` con cobertura de ramas y `fail_under = 80` | ✅ W22 |
| `tests/factories.py` con los campos reales (Producto, Cliente, Proveedor, Venta, Pedido…) | ✅ W22 |
| Primera corrida: 91.8 % → análisis en `cobertura_analisis_w22.md` | ✅ W22 |
| 7 tests de integración (compra completa, rechazo, monto alterado, venta interna, precio, correo, cuenta nueva) | ✅ W22 |
| 15 tests dirigidos a brechas reales (carrito, webhook, exportación, CRUD) | ✅ W22 |
| Segunda corrida: **93.5 %** · 499 tests OK (6 skipped) | ✅ W22 |

## Sprint Backlog — actualización W23

| Tarea | Estado |
|---|---|
| django-debug-toolbar 5.2.0 solo en desarrollo (`DEBUG_TOOLBAR_ACTIVA`, rutas condicionadas) | ✅ W23 |
| Medición de 25 vistas con 1 y 21 registros (`auditoria_rendimiento_w23.md`) | ✅ W23 |
| Fix N+1: lista de ventas (24 → 5 consultas) | ✅ W23 |
| Fix N+1: admin de productos (74 → 11) y admin de ventas (31 → 11) | ✅ W23 |
| Tests de presupuesto de consultas y de toolbar apagada | ✅ W23 |

## Sprint Backlog — actualización W24

| Tarea | Estado |
|---|---|
| `README.md` profesional (stack real, roles, instalación, variables sin valores) | ✅ W24 |
| `docs/API.md` con endpoints, campos y permisos reales | ✅ W24 |
| 8 smoke tests (inicio/health check, tienda, login real, dashboard, módulos, API con token) | ✅ W24 |
| `healthCheckPath: /` ya estaba en `render.yaml` (sin cambios) | ✅ W24 |
| Retrospectiva del Sprint 7, retrospectiva global y ficha de la Espiral 8 | ✅ W24 |
