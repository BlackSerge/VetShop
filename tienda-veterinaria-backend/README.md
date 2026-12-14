# VetShop · Backend

API de la tienda construida con **Django + Django REST Framework**, organizada por dominios con una capa de servicios
para la lógica de negocio. En producción: `https://vetshop-api.onrender.com` (documentación en `/api/docs/`).
Visión general del proyecto en el [README principal](../README.md); despliegue en [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md).

## Stack tecnológico

- Python 3.12+ (requerido por Django 6.0)
- Django 6
- Django REST Framework
- JWT (`djangorestframework-simplejwt`)
- PostgreSQL (vía `dj-database-url`)
- Stripe (pagos)
- Cloudinary (gestión de imágenes)
- Pytest (tests)

## Estructura principal

```text
backend/                 # Configuración global Django (settings, urls, wsgi/asgi)
usuarios/                # Autenticación, perfil, administración de usuarios
productos/               # Catálogo, categorías, reseñas, imágenes
carrito/                 # Carrito anónimo/autenticado
pedidos/                 # Checkout, órdenes, Stripe webhook
operaciones/             # Congelación de operaciones, estado y mantenimiento periódico
tests/                   # Pruebas de integración
templates/               # Plantillas de correo/HTML
```

## Variables de entorno

1. Copia la plantilla de desarrollo:

```bash
cp .env.example .env
```

   Para desplegar, `.env.production.example` lista todas las variables de Render con `<placeholders>`: pégala en
   Render (Environment > Add from .env) y sustituye cada valor en el panel. No guardes valores reales en el archivo.

2. Variables que lee el código (desarrollo local y Render):

| Variable | Obligatoria | Uso |
|---|---|---|
| `SECRET_KEY` | Sí | Clave de Django y firma de JWT (el código **no** lee `DJANGO_SECRET_KEY`); mínimo 50 caracteres. Producción no arranca si falta, es la de ejemplo o no cumple el formato (tampoco con `STRIPE_SECRET_KEY` `sk_…` ni `STRIPE_WEBHOOK_SECRET` `whsec_…`) |
| `DATABASE_URL` | Sí | PostgreSQL. En producción se exige SSL (Neon) |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Sí en producción | Imágenes de productos. En local no hacen falta (el catálogo usa imágenes de ejemplo); solo la subida de imágenes desde el panel de administración las necesita |
| `STRIPE_SECRET_KEY` | Sí | Creación de PaymentIntents |
| `STRIPE_WEBHOOK_SECRET` | Sí | Verificación de la firma del webhook `/api/pedidos/webhook/` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Sí en producción | Credenciales SMTP. Sin ellas el contenedor no arranca. El plan gratuito de Render bloquea los puertos 25, 465 y 587: allí hace falta un proveedor con el puerto 2525, como Brevo (ver [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md#correo)). En local no hacen falta: los correos se imprimen en la consola del servidor |
| `FRONTEND_URL` | Sí en producción | Origen del frontend: base de los enlaces de recuperación de contraseña y único origen admitido por CORS y CSRF en producción (por defecto `http://localhost:5173`); en producción debe ser un origen `https://` sin ruta ni `/` final (p. ej. `https://vetshop-fullstack.vercel.app`) o el servicio no arranca |
| `RENDER_EXTERNAL_HOSTNAME` | Sí en producción | `ALLOWED_HOSTS`. Render la define automáticamente |
| `DEFAULT_FROM_EMAIL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS` | No | Por defecto, Gmail (`smtp.gmail.com`, 587, TLS) y el remitente `VetShop <EMAIL_HOST_USER>`. `DEFAULT_FROM_EMAIL` es obligatoria si `EMAIL_HOST_USER` no es una dirección de envío (p. ej. el login de Brevo) |
| `PORT`, `WEB_CONCURRENCY` | No | Puerto y workers de Gunicorn en Docker (Render define `PORT`) |
| `TRUSTED_PROXY_COUNT` | **Sí en producción** | Proxies de confianza delante de Django para identificar al cliente en los límites de peticiones (0 por defecto: con 0 detrás de Render todos los clientes compartirían un único límite). Cómo medirlo: [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md#4-trusted_proxy_count) |
| `ADMIN_URL` | **Sí en producción** | Ruta del admin de Django terminada en `/` y distinta de `admin/` (p. ej. una ruta difícil de adivinar); en local, `admin/` |
| `MAINTENANCE_TOKEN` | No | Token del disparador del mantenimiento periódico (`/api/ops/maintenance/`, ver «Mantenimiento periódico»); vacío lo desactiva |
| `HSTS_SECONDS` | No | Duración de HSTS en segundos (3600 por defecto; subir, p. ej. a 31536000, cuando todo funcione bien por HTTPS) |
| `STRIPE_PUBLIC_KEY` | No | Se lee pero el backend no la usa (la usa el frontend como `VITE_STRIPE_PUBLIC_KEY`) |

`DEBUG` no se lee del entorno: es `True` en `backend/settings/dev.py` y `False` en `backend/settings/prod.py`.

> Plantillas versionadas: `.env.example` (desarrollo local, la que copias a `.env`) y `.env.production.example`
> (variables de producción en Render). `.env` y cualquier otro `.env*` real están en `.gitignore`. `.env` es tu copia local: está en `.gitignore` y nunca se sube.
> Guía paso a paso del entorno local: [`SETUP_DEVELOPMENT.md`](SETUP_DEVELOPMENT.md).

## Instalación y ejecución local

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt   # producción + herramientas de test
```

Dependencias:

- `requirements.txt`: solo lo necesario para ejecutar la aplicación. Es lo que instala la imagen Docker.
- `requirements-dev.txt`: incluye `requirements.txt` y añade pytest, pytest-django y sus dependencias
  exclusivas. Úsalo en desarrollo; para solo ejecutar la aplicación basta `pip install -r requirements.txt`.

### Migraciones y base de datos

```bash
python manage.py migrate
python manage.py createsuperuser
```

### (Opcional) Cargar datos de ejemplo

```bash
python manage.py migrate_products_from_json
```

Carga 12 productos de ejemplo (5 destacados) desde `backend/data/products_db/productos_todos.json`. En desarrollo
copia las imágenes de `backend/data/products_db/images/` a `media/seed/` y las enlaza a cada producto, de modo que el
catálogo tiene fotos sin Cloudinary; con `DEBUG` desactivado no toca ninguna imagen. En productos que ya existen no se
toca el stock (reflejaría ventas ya hechas; `--overwrite-stock` lo sobrescribe) ni las imágenes que ya tienen. Si el
servidor no corre en `http://localhost:8000`, usa `--media-base-url`.

### Correo en desarrollo

`backend.settings.dev` no envía correos: `backend.dev_email.ReadableConsoleEmailBackend` los imprime en la consola
del servidor con los enlaces completos (recuperación de contraseña, confirmación de pedido). Cómo probarlo, en
[`SETUP_DEVELOPMENT.md`](SETUP_DEVELOPMENT.md#probar-el-correo-recuperar-contraseña).

### Levantar servidor

```bash
python manage.py runserver
```

Backend local:
- API: `http://127.0.0.1:8000/`
- Admin: `http://127.0.0.1:8000/admin/`

## Endpoints base

- `/api/cuentas/` → auth y usuarios
- `/api/productos/` → catálogo
- `/api/carrito/` → carrito
- `/api/pedidos/` → checkout, órdenes, webhook
- `/api/ops/` → estado de la congelación (staff) y disparador del mantenimiento (token propio)

## Documentación API (Swagger / OpenAPI)

`drf-spectacular` genera el contrato OpenAPI 3:

- Esquema: `/api/schema/`
- Swagger UI: `/api/docs/` (en producción, `https://vetshop-api.onrender.com/api/docs/`)

Para guardar el contrato en un archivo: `python manage.py spectacular --file schema.yml`. El frontend tiene sus tipos
generados a partir de él en `src/shared/types/api-generated.d.ts`.

## Calidad y pruebas

Requiere las dependencias de desarrollo (`pip install -r requirements-dev.txt`):

```bash
pytest -v
```

Las pruebas se ejecutan en el entorno de desarrollo, **no dentro del contenedor de producción**: la
imagen Docker no incluye pytest ni los archivos de pruebas (`.dockerignore` excluye `pytest.ini`,
`conftest.py`, `tests/`, `**/test/`, `**/test_*.py`, `**/tests.py` y `backend/settings/test.py`).

Los tests usan `backend.settings.test`: SQLite en memoria (pytest-django crea y destruye la base de
datos de test), correo en memoria y credenciales ficticias de Stripe y Cloudinary que sustituyen a las
del `.env`. Dos barreras impiden ejecutarlos contra otra base de datos:

1. `pytest.ini` incluye `addopts = --ds=backend.settings.test`, que tiene prioridad sobre la variable
   de entorno `DJANGO_SETTINGS_MODULE` (la imagen Docker define `backend.settings.prod`).
2. `conftest.py` aborta antes de recoger ningún test si alguna base de datos no es SQLite `:memory:`
   (por ejemplo, si se pasa `--ds` con otra configuración). Solo lee `settings.DATABASES`; no conecta.

Limitación: si se desactivan las dos a la vez (`--noconftest -o addopts=`) con `DJANGO_SETTINGS_MODULE`
apuntando a `dev` o `prod`, pytest usaría esa configuración. No combines esas opciones.
Cómo se prueba y qué se aprendió: `docs/AUDITORIA.md` (§8 y §10).

Puedes complementar con checks puntuales por módulo:

```bash
pytest usuarios -v
pytest productos -v
pytest carrito -v
pytest pedidos -v
```

## Pagos (`pedidos`)

`create-payment-intent` usa siempre el carrito de `request.user` (un `cart_id` ajeno responde 404) y
persiste una instantánea (`PaymentAttempt`) con los precios del servidor. El pedido se crea en el webhook
`payment_intent.succeeded` únicamente desde esa instantánea; si el cobro no puede generar pedido queda como
`PAID_UNFULFILLED` con una incidencia (`PaymentIncident`) que bloquea nuevos pagos del usuario hasta
registrarla desde el admin de Django (solo superusuarios; no hace reembolsos ni pedidos). El webhook responde
500 mientras no quede un estado final registrado: **el endpoint público de Stripe debe estar configurado**
(`/api/pedidos/webhook/`, evento `payment_intent.succeeded`, `STRIPE_WEBHOOK_SECRET`). Orden de bloqueos:
`Cart` → `PaymentAttempt` → `Producto`. Detalle: `docs/arquitectura/pagos.md`.

## Correo de confirmación de pedidos (Outbox)

El correo se registra como un evento (`OrderNotification`) en la misma transacción que el pedido y se envía
fuera de ella (entrega *at-least-once*: ante una caída justo después de que SMTP lo acepte puede llegar
duplicado). Los envíos fallidos se reintentan con backoff mediante el comando

```bash
python manage.py process_order_notifications [--limit 20] [--requeue-failed]
```

En producción lo ejecuta el mantenimiento periódico (ver «Mantenimiento periódico» más abajo), que también procesa
esta cola. Detalle: `docs/arquitectura/pagos.md` (§7).

## Congelación de operaciones (mantenimiento)

Para desplegar cambios incompatibles sin riesgo existe una congelación en base de datos
(`operaciones.OperationsFreeze`, estados `OFF` → `DRAINING` → `FROZEN`):

- **Qué bloquea:** creación de pagos (`create-payment-intent`, 503) y escrituras de productos,
  categorías e imágenes (API: 503; admin de Django: 403; comandos de gestión: error).
- **Qué no bloquea:** el webhook de Stripe, la navegación, el carrito, el login y los pedidos.
- **Cómo se usa:** admin de Django → «Congelación de operaciones» (solo superusuarios), acciones
  1, 2 y 3; o `python manage.py ops_freeze status|begin|complete|off`. Si una transición no obtiene
  la fila en su plazo (`--lock-timeout`, 10 s por defecto), no cambia nada y se puede repetir.
- **Si falta la fila de congelación:** el sistema se comporta como congelado.
  `python manage.py ops_freeze repair` la recrea siempre en `FROZEN` (nunca en `OFF`) tras comprobar
  el drenaje, y no modifica una fila existente. Para reanudar: `ops_freeze off`.
- `FROZEN` solo se alcanza cuando ninguna llamada a Stripe iniciada antes sigue en curso: lo demuestra
  un cerrojo consultivo de PostgreSQL.
- **Estado:** `GET /api/ops/status/` (solo staff): versión (`backend/release.py`), estado de la
  congelación, sesiones con el cerrojo, llamadas externas abiertas o huérfanas y últimas migraciones.

Detalle y procedimiento: `docs/arquitectura/pagos.md` (§9).

Pruebas de concurrencia en PostgreSQL (solo un servidor local y desechable):

```bash
VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 \
VETSHOP_CONCURRENCY_DB_URL=postgres://<usuario>:<clave>@vetshop-concurrency-pg:5432/vetshop_concurrency \
pytest --ds=backend.settings.pg_concurrency -m postgres
```

## Despliegue con Docker (Render)

Pasos de producción completos (Render, Vercel, Stripe, correo y mantenimiento): [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md).

El `Dockerfile` usa `python:3.12-slim` e instala únicamente `requirements.txt`, donde todas las
dependencias (también las transitivas) están fijadas y se instalan desde wheels, sin compilador.
Arranca con `backend.settings.prod` y, al iniciar el contenedor, ejecuta en este orden:

1. `collectstatic --no-input`
2. `migrate --no-input`
3. `gunicorn` en `0.0.0.0:$PORT` (Render define `PORT`; en local, 8000) con `$WEB_CONCURRENCY`
   workers (2 por defecto).

El `CMD` está en forma exec y usa `exec gunicorn`, así que Gunicorn es el PID 1 y recibe el
`SIGTERM` de Render (apagado ordenado). Si `collectstatic` o `migrate` fallan, Gunicorn no arranca y
el contenedor termina con error.

Almacenamiento (`STORAGES` en `backend/settings/prod.py`):

- Estáticos: `whitenoise.storage.CompressedManifestStaticFilesStorage`, servidos por WhiteNoise
  desde `staticfiles/` (local al contenedor).
- Media por defecto: `FileSystemStorage` de Django, que ningún modelo usa. Las imágenes de productos
  usan `CloudinaryField` (librería `cloudinary`), que sube directamente a Cloudinary con la
  configuración de `cloudinary.config()` en los settings.

`collectstatic` es el comando estándar de Django y escribe todo en `staticfiles/`; no sube nada a
Cloudinary. (Hasta la Fase 4 se usaba `django-cloudinary-storage`, sin mantenimiento desde 2020, que
sustituía ese comando y obligaba a mantener `STATICFILES_STORAGE` y `--upload-unhashed-files`.)

### Mantenimiento periódico

`python manage.py run_maintenance` confirma con Stripe las cancelaciones de pago pendientes, reconcilia los
intentos sin PaymentIntent conocido, busca los abandonados cuyo pedido ya se generó por otro intento, procesa la
cola de correos de pedido y borra los tokens JWT caducados. Solo toca intentos sin cambios desde hace
`--min-age` minutos (5 por defecto) y como mucho `--limit` de cada tipo (20). Es seguro repetirlo o que coincida
con peticiones de usuarios: cada intento se bloquea y revalida antes de cambiar. Termina con código distinto de 0
si algún intento dio un error inesperado.

Sin una ejecución periódica, esos estados solo avanzan cuando el usuario vuelve a pagar o un administrador actúa.
En local basta con ejecutarlo a mano.

En producción, sin coste, lo dispara cada hora el workflow `.github/workflows/maintenance.yml` de GitHub Actions
llamando a `POST /api/ops/maintenance/`:

- El endpoint no usa JWT: exige la cabecera `X-Maintenance-Token` con el valor de `MAINTENANCE_TOKEN` (al menos 32
  caracteres aleatorios; genéralo con `python -c "import secrets; print(secrets.token_urlsafe(48))"`). Sin token
  configurado o con uno más corto, el endpoint queda desactivado; con un token incorrecto responde 404 sin ejecutar
  nada (la protección es el token, no que la ruta esté oculta). Límite: 12 llamadas válidas por hora con un cupo
  global; las de token incorrecto no cuentan, para que nadie pueda agotar el cupo y bloquear la llamada legítima.
- Cada llamada procesa como mucho 3 intentos de cada tipo y 2 correos, no empieza trabajo nuevo pasados 10 s y
  solo procesa los correos si quedan al menos 5 s de margen, para caber en el límite de 30 s de Gunicorn. Responde 500 si algún intento dio error, y el workflow falla.
- Configuración: `MAINTENANCE_TOKEN` en Render, y en GitHub (Settings > Secrets and variables > Actions) el secreto
  `MAINTENANCE_TOKEN` con el mismo valor y la variable `MAINTENANCE_URL` con
  `https://<servicio>.onrender.com/api/ops/maintenance/`. Sin la variable, el workflow no hace nada.
  El log del workflow solo muestra el código HTTP, no el cuerpo de la respuesta.
- Plan gratuito de Render (consultado el 2026-12-10): 750 horas al mes por workspace y la API se duerme tras 15 min
  sin tráfico. Un mes tiene como mucho 744 h, así que un único servicio web gratuito no puede agotarlas aunque esté
  siempre despierto; la llamada horaria lo mantiene despierto unos 15-20 min por hora. Si el workspace tuviera otros
  servicios web gratuitos, comparten esas horas. GitHub desactiva los workflows programados tras 60 días sin
  actividad en el repositorio.

`python manage.py check --deploy` solo deja `security.W005` y `security.W021` (HSTS sin `includeSubDomains` ni
`preload`, a propósito: el dominio es un subdominio compartido de `onrender.com`) y avisos de esquema de
drf-spectacular.
