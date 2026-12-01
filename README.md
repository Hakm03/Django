# 📦 ERP Django

Sistema de planificación de recursos empresariales para un negocio real: inventario,
clientes, proveedores, ventas internas, **tienda en línea con pagos Stripe**, correos
automáticos, **dashboard de KPIs**, reportes exportables e historial de auditoría.

Proyecto del programa *Técnico en Programación* (UTEC Celaya) desarrollado en 8 espirales
(W01–W24) con Scrum.

---

## Contenido
- [Características](#características)
- [Stack](#stack)
- [Roles y permisos](#roles-y-permisos)
- [Instalación local (Windows / PowerShell)](#instalación-local-windows--powershell)
- [Instalación con Docker](#instalación-con-docker)
- [Variables de entorno](#variables-de-entorno)
- [Comandos útiles](#comandos-útiles)
- [Tests y calidad](#tests-y-calidad)
- [Arquitectura](#arquitectura)
- [Despliegue en Render](#despliegue-en-render)
- [Estructura del proyecto](#estructura-del-proyecto)

---

## Características

| Módulo | Qué hace | Espiral |
|---|---|---|
| 🗂️ Catálogo interno | CRUD de productos, categorías, clientes y proveedores | E2–E3 |
| 🔐 Acceso por roles | Grupos Gerente / Vendedor / Almacén con permisos por modelo | E3 |
| 🌐 API REST | DRF con token y sesión, permisos por modelo | E4 |
| 🧾 Documentos | Tickets y facturas (vista previa, PDF, Excel, CSV) | E4 |
| 🛒 Tienda en línea | Carrito en sesión, checkout con Stripe, webhook firmado e idempotente | E5 |
| ✉️ Automatización | Recibos, alerta de stock y reporte diario con Celery + SendGrid | E6 |
| 📊 Dashboard | 5 KPIs y 3 gráficas (Chart.js) con caché en Redis | E7 |
| 📋 Reportes | Filtros por canal, pendientes de pago aparte, exportación y envío por correo | E7 |
| 📜 Auditoría | Historial de cambios de precios y de estados de pedidos | E7 |
| ✅ Calidad | 500+ tests, cobertura > 90 %, presupuesto de consultas SQL | E8 |

## Stack

```
Backend      Python 3.11 · Django 5.2 LTS · Django REST Framework 3.17
Auth         django-allauth 65 (registro abierto) + permisos de modelo
Base datos   SQLite (local) · PostgreSQL (Render, dj-database-url)
Asíncrono    Celery 5.3 · Redis 5 (broker /0, caché /1) · Celery Beat
Correo       django-anymail 13 + SendGrid
Pagos        Stripe 16 (PaymentIntent + webhook con firma)
Documentos   WeasyPrint 60 (PDF, Linux/Docker) · openpyxl (Excel)
Auditoría    django-simple-history 3.10
Frontend     Plantillas Django · Bootstrap 5 · tema "Fable 5 AzulERP" claro/oscuro · Chart.js
Despliegue   Render (gunicorn + WhiteNoise) · Docker Compose en local
```

## Roles y permisos

El registro de cuentas es **abierto** (los clientes de la tienda se registran solos), así
que tener sesión **no** da acceso a nada interno: todo exige el permiso del modelo.

| Rol | Puede |
|---|---|
| **Gerente** | Todo: dashboard, reportes, clientes, proveedores, productos, ventas, configuración |
| **Vendedor** | Ver productos y clientes, registrar y consultar ventas |
| **Almacén** | Crear y editar productos y categorías, ver proveedores |
| Cuenta sin grupo | Solo la tienda en línea |

Los grupos se crean con `python manage.py crear_grupos` y se asignan en `/admin/` → Usuarios.

## Instalación local (Windows / PowerShell)

```powershell
git clone https://github.com/Hakm03/Django.git
cd Django
python -m venv env_erp
.\env_erp\Scripts\Activate.ps1
pip install -r requirements-dev.txt      # incluye requirements.txt + herramientas de tests
Copy-Item .env.example .env              # luego edita .env con tus valores
python manage.py migrate
python manage.py crear_grupos
python manage.py createsuperuser
python manage.py runserver               # http://127.0.0.1:8000/
```

> En Windows los PDF de WeasyPrint necesitan GTK; si no está, el ERP responde con un aviso
> y ofrece Excel/CSV. Con Docker funciona todo.

## Instalación con Docker

```powershell
docker compose up --build                # PostgreSQL + Redis + web en http://localhost:8000
```

## Variables de entorno

Se leen de `.env` (local) o del panel de Render. **Nunca subas `.env` a Git.** La plantilla
completa, sin valores reales, está en [`.env.example`](.env.example).

| Variable | Para qué |
|---|---|
| `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS` | Básicas de Django |
| `DATABASE_URL` | PostgreSQL en Render (en local siempre se usa SQLite) |
| `REDIS_URL` | Broker de Celery, DB `/0` (vacía = tareas en modo EAGER) |
| `REDIS_CACHE_URL` | Caché del dashboard, DB `/1` (vacía = caché en memoria) |
| `SENDGRID_API_KEY`, `DEFAULT_FROM_EMAIL`, `ADMIN_EMAIL` | Correo (vacía = correos en consola) |
| `STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`, `STRIPE_WEBHOOK_SECRET` | Pagos |
| `REPORTE_DIARIO_HORA`, `ALERTA_STOCK_HORA` | Horarios de Celery Beat (hora de México) |
| `SITE_URL` | Enlaces absolutos en los correos |

## Comandos útiles

```powershell
python manage.py crear_grupos            # crea/actualiza Gerente, Vendedor y Almacén
python manage.py populate_history --auto # historial inicial de productos y pedidos
python manage.py probar_correo tu@correo.com   # prueba el envío con SendGrid
celery -A core worker -l info            # worker (solo con REDIS_URL)
celery -A core beat -l info              # tareas programadas
```

## Tests y calidad

```powershell
python manage.py test                    # 500+ tests
coverage run manage.py test              # medir cobertura (configuración en setup.cfg)
coverage report                          # resumen (meta mínima: 80 %)
coverage html                            # reporte navegable en htmlcov/index.html
```

- **Cobertura:** 93.5 % con ramas (W22). Detalle en `docs/plain/cobertura_analisis_w22.md`.
- **Rendimiento:** cada vista crítica tiene un tope de consultas SQL y un test que falla si
  aparece un N+1 (`docs/plain/auditoria_rendimiento_w23.md`).
- **debug-toolbar:** solo en desarrollo (`DEBUG=True` y paquete instalado), nunca en Render.

## Arquitectura

```
                         ┌──────────────── Render ────────────────┐
 Navegador ──HTTPS──▶   │ gunicorn + Django 5.2 (WhiteNoise)      │
 (ERP, tienda, API)     │   ├─ PostgreSQL                          │
                         │   ├─ Redis /0 ◀── Celery worker + Beat   │──▶ SendGrid
 Stripe ──webhook──▶    │   └─ Redis /1  (caché del dashboard)     │
                         └─────────────────────────────────────────┘
```

Flujo de una compra: carrito (sesión) → checkout crea el `Pedido` *pendiente* y el
PaymentIntent → Stripe cobra → webhook firmado marca *pagado* (una sola vez), descuenta
stock, registra el historial e invalida el caché → Celery envía el recibo.

## Despliegue en Render

El servicio se define en [`render.yaml`](render.yaml) (Blueprint). Cada `git push` a `main`
despliega: instala dependencias, `collectstatic`, `migrate` y `populate_history`.
Render revisa que `/` responda (`healthCheckPath`). Las claves se configuran en el panel
de Render, nunca en el repositorio.

## Estructura del proyecto

```
core/          settings, urls, celery, permisos de la API, comando crear_grupos
catalogo/      tienda pública: carrito, checkout, webhook de Stripe
clientes/  proveedores/  productos/  ventas/   módulos del ERP (web + API)
reportes/      dashboard, reporte filtrable, exportaciones, envío por correo
configuracion/ datos de la empresa (singleton)
templates/     base.html y componentes compartidos (tema AzulERP)
frontend/      diseño nuevo en construcción (se activa con FRONTEND_V2=True; ver frontend/README.md)
tests/         suites por semana, factories y helpers de permisos
docs/          guías, planeación de sprints, auditorías; docs/API.md
fichas/        fichas de sistematización por espiral
```

---

Repositorio: <https://github.com/Hakm03/Django> · Documentación de la API: [`docs/API.md`](docs/API.md)
