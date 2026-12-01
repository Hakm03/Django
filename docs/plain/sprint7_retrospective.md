# Sprint 7 Retrospective — ERP Django
## Semanas W22–W24 · Espiral 8: Calidad y Entrega

**Fecha:** 01/12/2026

## ¿Qué funcionó bien? (Keep)
1. **Medir antes de corregir.** La cobertura ya era 91.8 % y la mayoría de los "N+1" de
   la guía ya estaban resueltos; medir evitó trabajo inútil y encontró los 3 reales.
2. **Tests de flujo completo** que verifican cifras: dashboard, reporte, correo e
   historial dan el mismo número en una compra real simulada.
3. **Herramientas de desarrollo separadas** (`requirements-dev.txt`): Render no instala
   coverage ni la debug-toolbar.

## ¿Qué mejorar? (Improve)
1. Los PDF no se pueden probar en Windows (WeasyPrint necesita GTK): falta correr la
   suite en Docker o en un CI con Linux.
2. El frontend sigue siendo plantillas con el mismo diseño para todos los roles.

## Acción de mejora (Kaizen)
Frontend propio con vistas distintas por rol (Gerente, Vendedor, Almacén) sobre la base
de permisos que ya existe.

## Velocidad del Sprint 7

| HU | Puntos | Estado |
|---|---|---|
| HU-E8-01 · Cobertura ≥ 80 % (93.5 %) | 5 | ✅ |
| HU-E8-02 · Tests de integración E2E | 5 | ✅ |
| HU-E8-03 · Factories realistas | 3 | ✅ |
| HU-E8-04 · N+1 identificado y corregido | 3 | ✅ |
| HU-E8-05 · debug-toolbar solo en desarrollo | 2 | ✅ |
| HU-E8-06 · Documentación técnica | 3 | ✅ |
| HU-E8-07 · Sistema desplegado y funcional | 5 | ✅ (tras el push del sprint) |

**Velocidad Sprint 7:** 26 puntos.
