# Ficha de Sistematización — Espiral 8
## ERP Django · Espiral E8: Calidad y Entrega

| Campo | Contenido |
|---|---|
| **Número de espiral** | 8 |
| **Nombre del ciclo** | Calidad y Entrega |
| **Semanas** | W22 – W24 |
| **Fecha de inicio** | 01/12/2026 |
| **Fecha de cierre** | 01/12/2026 |
| **Responsable** | [Nombre del estudiante] |
| **Asesor** | MC. Román Fernando López González |

## 1. Objetivo del ciclo
Certificar que el ERP funciona de punta a punta: cobertura de pruebas medida, flujos
críticos verificados, consultas SQL acotadas y documentación para la entrega final.

## 2. Tareas realizadas

| # | Tarea | Estado | Semana |
|---|---|---|---|
| 1 | Corrección de las guías W22–W24 | ✅ | W22 |
| 2 | coverage con ramas + factories (factory_boy/Faker) | ✅ | W22 |
| 3 | 7 flujos E2E y 15 tests dirigidos a brechas | ✅ | W22 |
| 4 | debug-toolbar solo en desarrollo | ✅ | W23 |
| 5 | Medición de 25 vistas y 3 N+1 corregidos | ✅ | W23 |
| 6 | Presupuesto de consultas con tests | ✅ | W23 |
| 7 | README, docs/API.md y 8 smoke tests | ✅ | W24 |

## 3. Evidencias
- `coverage report` → TOTAL 93.5 % (meta 80 %).
- `docs/plain/auditoria_rendimiento_w23.md`: lista de ventas 24 → 5 consultas,
  admin productos 74 → 11, admin ventas 31 → 11.
- `python manage.py test` → Ran 511 tests, OK (skipped=6).

## 4. Criterios de aceptación

| Criterio | Estado |
|---|---|
| Cobertura ≥ 80 % | ✅ 93.5 % |
| Flujos E2E con resultados verificados | ✅ |
| Ninguna vista crítica crece en consultas con los registros | ✅ |
| debug-toolbar nunca en tests ni en producción | ✅ |
| README y API documentados sin secretos | ✅ |
| Smoke tests de las rutas críticas | ✅ |

## 5. Problemas encontrados
- `django-debug-toolbar==4.3.0` (guía) no soporta Django 5.2 → 5.2.0.
- Tests de la guía que no verificaban nada (`assertGreaterEqual(len(outbox), 0)`).
- WeasyPrint no carga en Windows → los PDF se prueban en Linux/Docker.

## 6. Lecciones aprendidas
1. La cobertura alta no basta: los flujos E2E con cifras son los que dan confianza.
2. Un N+1 no se ve con 3 filas; se ve comparando 1 contra 20.
3. Las herramientas de desarrollo no deben llegar a producción.

## 7. Tiempo total invertido

| Categoría | Horas |
|---|---|
| Diseño | |
| Implementación | |
| Pruebas | |
| Documentación | |
| **Total Espiral 8** | |
