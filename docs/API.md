# API REST — ERP Django

Base: `/api/` · Formato: JSON · Paginación: 20 elementos (`?page=2`) · Navegable desde el
navegador (Browsable API de DRF) con sesión iniciada.

## Autenticación

| Método | Uso |
|---|---|
| **Token** | Clientes externos. Cabecera `Authorization: Token <token>` |
| **Sesión** | El navegador, tras iniciar sesión en `/accounts/login/` |

Obtener un token:

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/token/ `
  -Body @{ username = 'usuario'; password = 'contraseña' }
# → { "token": "…" }
```

## Permisos

El registro de cuentas es abierto, por eso **autenticarse no basta**: cada operación exige
el permiso del modelo, que dan los grupos Gerente, Vendedor y Almacén
(`core/permisos.py`).

| Recurso | Leer (GET) | Crear / editar / borrar |
|---|---|---|
| `categorias`, `productos` | **Público** (es el catálogo de la tienda) | `add` / `change` / `delete` del modelo |
| `clientes`, `proveedores`, `ventas` | `view` del modelo (datos personales y de negocio) | `add` / `change` / `delete` del modelo |

Sin sesión ni token → `401`/`403`. Con sesión pero sin el permiso → `403`.

## Endpoints

| Método | Ruta | Descripción |
|---|---|---|
| GET, POST | `/api/categorias/` | Lista / crea categorías |
| GET, PUT, PATCH, DELETE | `/api/categorias/<id>/` | Detalle de una categoría |
| GET, POST | `/api/productos/` | Lista / crea productos |
| GET, PUT, PATCH, DELETE | `/api/productos/<id>/` | Detalle de un producto |
| GET, POST | `/api/clientes/` | Lista (solo activos) / crea clientes |
| GET, PUT, PATCH, DELETE | `/api/clientes/<id>/` | Detalle de un cliente |
| GET, POST | `/api/proveedores/` | Lista / crea proveedores |
| GET, PUT, PATCH, DELETE | `/api/proveedores/<id>/` | Detalle de un proveedor |
| GET, POST | `/api/ventas/` | Lista / crea ventas internas |
| GET, PUT, PATCH, DELETE | `/api/ventas/<id>/` | Detalle con líneas y total |
| POST | `/api/auth/token/` | Obtiene el token de un usuario |

### Campos

**Categoría:** `id`, `nombre`, `descripcion`

**Cliente:** `id`, `nombre`, `correo` (único), `telefono`, `activo`, `creado` (solo lectura)

**Proveedor:** `id`, `nombre`, `contacto`, `correo` (único), `telefono`, `activo`, `creado`

**Venta:** `id`, `cliente`, `cliente_nombre`, `fecha`, `detalles[]`, `total`
(todo de solo lectura excepto `cliente`). Cada línea: `id`, `producto`, `cantidad`,
`precio_unitario`, `subtotal`.

### Ejemplos

```powershell
# Catálogo público (sin token)
Invoke-RestMethod http://127.0.0.1:8000/api/productos/

# Clientes (token de un usuario con permiso clientes.view_cliente)
$h = @{ Authorization = "Token $token" }
Invoke-RestMethod http://127.0.0.1:8000/api/clientes/ -Headers $h

# Cambiar un precio (permiso productos.change_producto)
Invoke-RestMethod -Method Patch -Uri http://127.0.0.1:8000/api/productos/5/ `
  -Headers $h -ContentType 'application/json' -Body '{"precio": "129.90"}'
```

## Códigos de respuesta

| Código | Significado |
|---|---|
| 200 / 201 / 204 | OK / creado / borrado |
| 400 | Datos inválidos (el cuerpo dice qué campo) |
| 401 / 403 | Sin credenciales / sin permiso |
| 404 | No existe |

> Los cambios de precio hechos por la API también quedan en el historial del producto
> (`/productos/<id>/historico/`), con el usuario del token.
