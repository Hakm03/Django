# Retrospectiva global — ERP Django (W01–W24)

| Espiral | Semanas | Resultado |
|---|---|---|
| E1 Infraestructura | W01–W03 | Proyecto, entorno, primer despliegue |
| E2 Modelos | W04–W06 | Esquema ER, validaciones, decisiones de diseño D-01…D-06 |
| E3 CRUD y autenticación | W07–W09 | Vistas web, allauth, grupos y permisos |
| E4 API y documentos | W10–W12 | DRF con token, imágenes, PDF/Excel/CSV |
| E5 Tienda en línea | W13–W15 | Carrito, checkout Stripe, webhook firmado e idempotente |
| E6 Automatización | W16–W18 | Celery + Redis, SendGrid, Celery Beat |
| E7 Dashboard y reportes | W19–W21 | KPIs con caché, reportes por canal, historial de auditoría |
| E8 Calidad y entrega | W22–W24 | 500+ tests, 93.5 % de cobertura, N+1 corregidos, README y API |

## Lecciones que me llevo
1. **Una cifra de negocio se calcula en un solo lugar** (`ventas/metricas.py`).
2. **Un pago pendiente no es una venta**: separarlo evita reportes inflados.
3. **El registro abierto obliga a permisos por modelo**: "tener sesión" no es autorización.
4. **Las guías se verifican contra el código y la versión instalada** antes de seguirlas.
5. **Medir antes de optimizar** (cobertura y consultas SQL).
6. **Cero secretos en el repositorio**: todo por variables de entorno.

## Lo siguiente
Un frontend propio, con una interfaz distinta para cada rol.
