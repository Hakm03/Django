# frontend/ — tu espacio de diseño

Aquí vive **todo el diseño nuevo**: plantillas, CSS, JS e imágenes. El backend (vistas,
modelos, URLs, permisos) se queda **fuera** de esta carpeta y no hace falta tocarlo:
las rutas, formularios, redirecciones y permisos siguen funcionando igual.

```
frontend/
├── README.md                 ← esta guía (con el mapa de vistas abajo)
├── templates/
│   ├── base.html             ← esqueleto nuevo: menú por rol, tema, avisos
│   └── frontend/             ← tus parciales (_tarjeta.html, _tabla.html…)
└── static/frontend/
    ├── css/compat.css        ← clases del diseño ACTUAL (para que nada se rompa)
    ├── css/app.css           ← TU diseño
    └── js/app.js             ← tema claro/oscuro, menú móvil, avisos
```

## 0. Modo diseño (recomendado para jugar con el diseño)

```powershell
python manage.py diseno              # http://127.0.0.1:8001/
python manage.py diseno --reiniciar  # empezar de cero con datos nuevos
```

Levanta el ERP **completo** con el frontend nuevo, pero sobre una base de datos **aparte**
(`db_diseno.sqlite3`, ignorada por Git) llena de datos de prueba. La primera vez muestra las
contraseñas de `gerente_demo`, `vendedor_demo`, `almacen_demo` y `cliente_demo`. Tus datos
de `db.sqlite3` no se tocan; correos a la consola y sin Stripe real. Usa el puerto 8001,
así puedes tener el sitio normal (8000) abierto al mismo tiempo para comparar.

Flujo: editas en `frontend/` → guardas → refrescas el navegador. Cuando te guste, lo
"acoplas" sin hacer nada extra: es el mismo código que usa el sitio real.

## 1. Encenderlo en el sitio normal (solo en tu PC)

Agrega a tu `.env`:

```
FRONTEND_V2=True
```

y reinicia `python manage.py runserver`. Con `False` (o sin la variable) el sitio usa el
diseño de siempre. **Render no cambia** hasta que pongas la variable allá también.

## 2. Datos y usuarios para ver cada rol

```powershell
python manage.py preparar_demo_frontend
```

Crea `gerente_demo`, `vendedor_demo`, `almacen_demo` y `cliente_demo` (contraseña aleatoria
que se muestra **una vez**; `--claves` genera nuevas) más productos, ventas de 14 días y
pedidos en todos los estados. Solo corre con `DEBUG=True`.

Para ver cómo luce cada rol, abre otra ventana en modo incógnito y entra con otro usuario.

## 3. Cómo funciona

Django busca cada plantilla **primero en `frontend/templates/`** y si no la encuentra usa
la original. Por eso:

- `frontend/templates/base.html` ya cambia **las 38 páginas** (todas heredan de `base.html`).
- Para rediseñar una página, **cópiala con la misma ruta** y edítala:

  ```powershell
  New-Item -ItemType Directory -Force frontend\templates\productos
  Copy-Item productos\templates\productos\lista.html frontend\templates\productos\
  ```

  Lo que no copies sigue con el diseño de siempre. Para volver atrás, borra tu copia.

### Reglas para no romper nada
1. **Mantén los bloques** de `base.html`: `title`, `content`, `extra_css`, `extra_js` y
   `nav_<sección>` (las páginas escriben `active` en el suyo).
2. **Enlaces siempre con `{% url 'nombre' %}`**, nunca rutas escritas a mano (ver mapa).
3. **Formularios:** conserva `method="post"`, `{% csrf_token %}` y los `name=` de los campos
   (`{{ form.campo }}` o `name="campo"`). Puedes cambiar todo lo visual.
4. **Botones según permiso:** `{% if perms.productos.change_producto %}…{% endif %}`.
   Ocultar un botón es estética; la seguridad real ya está en las vistas (403).
5. **Archivos estáticos:** `{% load static %}` y `{% static 'frontend/…' %}`.
6. Las vistas previas imprimibles (`ventas/ticket.html`, `productos/inventario_imprimir.html`,
   `reportes/reporte_vista_previa.html`) **no** heredan de `base.html`: se rediseñan aparte.

## 4. Interfaz distinta por rol

`base.html` pone en el `<body>` el atributo `data-rol`:

| `data-rol` | Quién | Permiso que lo define |
|---|---|---|
| `gerente` | Grupo Gerente o superusuario | `ventas.view_pedido` |
| `almacen` | Grupo Almacén | `productos.change_producto` |
| `vendedor` | Grupo Vendedor | `ventas.add_venta` |
| `cliente` | Cuenta de la tienda, sin grupo | sesión iniciada |
| `visitante` | Sin sesión | — |

En CSS: `body[data-rol="almacen"] .fe-barra { … }`. En plantillas, con `perms`:
`{% if perms.ventas.view_pedido %}…{% endif %}`. El menú de `base.html` ya muestra a cada
rol solo lo que puede abrir.

## 5. Variables disponibles en todas las plantillas

`user`, `perms`, `messages`, `request`, `carrito_total_items`, `carrito_total_productos`.
Cada página agrega las suyas (por ejemplo, el dashboard: `ventas_dia_total`,
`clientes_nuevos`, `stock_critico`, `pedidos_pendientes`, `revenue_mensual`, `chart_dias`,
`chart_productos`, `chart_categorias`). Abre la plantilla original para ver cuáles usa.

## 6. Mapa de vistas

"Acceso" es lo que exige la vista: `público`, `login` o el permiso de modelo.
Las rutas marcadas como POST o archivo no tienen plantilla propia.

| Nombre (`{% url %}`) | Ruta | Plantilla | Acceso |
|---|---|---|---|
| `account_login` | `/accounts/login/` | `account/login.html` | público |
| `account_logout` | `/accounts/logout/` | `account/logout.html` | público |
| `account_signup` | `/accounts/signup/` | `account/signup.html` | público |
| `catalogo:actualizar` | `/catalogo/carrito/actualizar/<int:producto_id>/` | `POST → redirección` | público |
| `catalogo:agregar` | `/catalogo/carrito/agregar/<int:producto_id>/` | `POST → redirección` | público |
| `catalogo:carrito` | `/catalogo/carrito/` | `catalogo/carrito.html` | público |
| `catalogo:catalogo` | `/catalogo/` | `catalogo/catalogo.html` | público |
| `catalogo:checkout` | `/catalogo/checkout/` | `catalogo/checkout.html` | login |
| `catalogo:pago_error` | `/catalogo/pago-error/` | `catalogo/pago_error.html` | público |
| `catalogo:pago_exitoso` | `/catalogo/pago-exitoso/<int:pedido_id>/` | `catalogo/pago_exitoso.html` | login |
| `catalogo:remover` | `/catalogo/carrito/remover/<int:producto_id>/` | `POST → redirección` | público |
| `catalogo:vaciar` | `/catalogo/carrito/vaciar/` | `POST → redirección` | público |
| `clientes:crear` | `/clientes/nuevo/` | `clientes/crear.html` | clientes.add_cliente |
| `clientes:detalle` | `/clientes/<int:cliente_id>/` | `clientes/detalle.html` | clientes.view_cliente |
| `clientes:editar` | `/clientes/<int:cliente_id>/editar/` | `clientes/editar.html` | clientes.change_cliente |
| `clientes:eliminar` | `/clientes/<int:cliente_id>/eliminar/` | `clientes/eliminar.html` | clientes.delete_cliente |
| `clientes:lista` | `/clientes/` | `clientes/lista.html` | clientes.view_cliente |
| `inicio` | `/` | `bienvenida.html` | público |
| `productos:crear` | `/productos/nuevo/` | `productos/crear.html` | productos.add_producto |
| `productos:detalle` | `/productos/<int:producto_id>/` | `productos/detalle.html` | público |
| `productos:editar` | `/productos/<int:producto_id>/editar/` | `productos/editar.html` | productos.change_producto |
| `productos:eliminar` | `/productos/<int:producto_id>/eliminar/` | `productos/eliminar.html` | productos.delete_producto |
| `productos:exportar` | `/productos/exportar/` | `archivo xlsx/csv/pdf` | productos.view_producto |
| `productos:exportar_excel` | `/productos/exportar-excel/` | `archivo xlsx` | productos.view_producto |
| `productos:historico` | `/productos/<int:producto_id>/historico/` | `productos/historico.html` | productos.view_producto |
| `productos:imprimir` | `/productos/imprimir/` | `productos/inventario_imprimir.html` | productos.view_producto |
| `productos:lista` | `/productos/` | `productos/lista.html` | público |
| `proveedores:crear` | `/proveedores/nuevo/` | `proveedores/crear.html` | proveedores.add_proveedor |
| `proveedores:detalle` | `/proveedores/<int:proveedor_id>/` | `proveedores/detalle.html` | proveedores.view_proveedor |
| `proveedores:editar` | `/proveedores/<int:proveedor_id>/editar/` | `proveedores/editar.html` | proveedores.change_proveedor |
| `proveedores:eliminar` | `/proveedores/<int:proveedor_id>/eliminar/` | `proveedores/eliminar.html` | proveedores.delete_proveedor |
| `proveedores:lista` | `/proveedores/` | `proveedores/lista.html` | proveedores.view_proveedor |
| `reportes:descargar_exportacion` | `/reportes/exportacion/<int:exportacion_id>/descargar/` | `archivo` | ventas.view_pedido |
| `reportes:enviar_correo` | `/reportes/enviar-correo/` | `POST → redirección` | ventas.view_pedido |
| `reportes:exportacion_en_proceso` | `/reportes/exportacion/<int:exportacion_id>/` | `reportes/exportacion_en_proceso.html` | ventas.view_pedido |
| `reportes:exportar` | `/reportes/exportar/` | `archivo xlsx/csv/pdf` | ventas.view_pedido |
| `reportes:historial_pedido` | `/reportes/pedido/<int:pedido_id>/historial/` | `reportes/pedido_historial.html` | ventas.view_pedido |
| `reportes:inicio` | `/reportes/` | `reportes/dashboard.html` | ventas.view_pedido |
| `reportes:reporte_ventas` | `/reportes/ventas/` | `reportes/reporte_ventas.html` | ventas.view_pedido |
| `reportes:vista_previa` | `/reportes/vista-previa/` | `reportes/reporte_vista_previa.html` | ventas.view_pedido |
| `ventas:crear` | `/ventas/nueva/` | `ventas/crear.html` | ventas.add_venta |
| `ventas:detalle` | `/ventas/<int:venta_id>/` | `ventas/detalle.html` | ventas.view_venta |
| `ventas:eliminar` | `/ventas/<int:venta_id>/eliminar/` | `ventas/eliminar.html` | ventas.delete_venta |
| `ventas:lista` | `/ventas/` | `ventas/lista.html` | ventas.view_venta |
| `ventas:pdf` | `/ventas/<int:venta_id>/pdf/` | `archivo pdf` | ventas.view_venta |
| `ventas:ticket` | `/ventas/<int:venta_id>/ticket/` | `ventas/ticket.html` | ventas.view_venta |
| `ventas:tickets` | `/ventas/tickets/` | `ventas/ticket.html` | ventas.view_venta |
