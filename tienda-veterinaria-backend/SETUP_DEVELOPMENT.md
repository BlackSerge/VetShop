# Desarrollo local del backend

Guía para ejecutar VetShop en tu máquina con una base de datos desechable. No necesitas cuentas en Neon, Render,
Vercel ni Cloudinary: solo Stripe en modo test si quieres probar pagos.

## Qué usa cada entorno

| Parte | Local | Producción |
|---|---|---|
| Base de datos | PostgreSQL local (`DATABASE_URL`) | Neon |
| Imágenes de productos | Archivos de ejemplo servidos por Django (`/media/seed/`) | Cloudinary |
| Correo | Se imprime en la consola del servidor | SMTP (ver [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md#correo)) |
| Stripe | Claves `sk_test_…` y webhook con Stripe CLI | Claves del entorno de Render |
| Ajustes | `backend.settings.dev` (`DEBUG=True`) | `backend.settings.prod` |

Nunca apuntes `DATABASE_URL` a la base de producción: las migraciones y los tests escriben datos.

## 1. Variables de entorno

```bash
cp .env.example .env
```

`.env` es tuyo: está en `.gitignore` y no se sube al repositorio. `.env.example` es la plantilla de desarrollo que
se versiona y no contiene secretos; `.env.production.example` es la de producción (ver más abajo). Variables que
hacen falta en local:

```env
DATABASE_URL=postgresql://postgres:<contraseña-local>@localhost:5432/tienda_vet_db
STRIPE_SECRET_KEY=sk_test_<tu-clave-de-prueba>
STRIPE_WEBHOOK_SECRET=whsec_<lo-imprime-stripe-listen>
```

- `DATABASE_URL` es la única imprescindible para arrancar. Las de Stripe solo hacen falta para probar pagos.
- `SECRET_KEY` no hace falta: en desarrollo hay una clave de relleno (producción se niega a arrancar con ella).
- `FRONTEND_URL` vale `http://localhost:5173` por defecto. Si Vite arranca en otro puerto (5174, por ejemplo),
  añádela con ese puerto: los enlaces de los correos se construyen con ella.
- La clave publicable `pk_test_…` va en el frontend (`tienda-veterinaria-frontend/.env.local`), no aquí.
- Cloudinary y SMTP no hacen falta en local. Solo son obligatorios en producción (ver `README.md`).
- La subida de imágenes desde el panel de administración sí necesita las tres variables `CLOUDINARY_*`; sin ellas
  el resto de la aplicación funciona, pero esa subida falla.

## 2. Base de datos

Con PostgreSQL instalado, o con Docker:

```bash
docker run -d --name vetshop-pg -e POSTGRES_PASSWORD=<contraseña-local> -e POSTGRES_DB=tienda_vet_db \
  -p 127.0.0.1:5432:5432 postgres:18
```

## 3. Dependencias y migraciones

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python manage.py migrate
python manage.py createsuperuser
```

`requirements-dev.txt` añade pytest a las dependencias de `requirements.txt`.

## 4. Datos de ejemplo

```bash
python manage.py migrate_products_from_json
```

Carga 12 productos en 5 categorías, 5 de ellos destacados (los del carrusel de la portada). En desarrollo copia
las imágenes de ejemplo de `backend/data/products_db/images/` a `media/seed/` y las enlaza a cada producto, así
que el catálogo tiene fotos sin depender de Cloudinary. Se puede repetir sin duplicar nada: no toca el stock de
los productos que ya existen (`--overwrite-stock` lo sobrescribe) ni las imágenes que ya tienen. Si el servidor no
corre en `http://localhost:8000`, indícalo con `--media-base-url`. Con `DEBUG` desactivado (producción) el comando
no copia ni enlaza ninguna imagen.

## 5. Servidor

```bash
python manage.py runserver
```

API en `http://127.0.0.1:8000/`, administración en `http://127.0.0.1:8000/admin/` y documentación de la API en
`/api/docs/`. El frontend se arranca aparte (ver `tienda-veterinaria-frontend/README.md`).

## Probar el correo (recuperar contraseña)

En local no se envía ningún correo real: `backend.settings.dev` usa un backend de consola que imprime el mensaje
en la terminal donde corre `runserver` (con Docker, `docker logs <contenedor>`).

1. Regístrate en el frontend con cualquier email (no tiene que existir).
2. En «¿Olvidaste tu contraseña?» pide el restablecimiento para ese email.
3. En la consola del servidor aparece el correo con un bloque `Enlaces:`. Copia la URL completa y ábrela en el
   navegador para fijar la nueva contraseña.

La respuesta de la API es siempre la misma exista o no el email (para no revelar qué cuentas existen): si no
aparece ningún correo en la consola, el email no está registrado en esa base de datos. El correo de confirmación
de pedido se imprime igual al confirmarse el pago; si quedó pendiente, se envía al ejecutar
`python manage.py process_order_notifications`.

Para probar el envío real por SMTP, usa un entorno propio con `EMAIL_HOST_USER` y `EMAIL_HOST_PASSWORD`, nunca
las credenciales de producción.

## Probar pagos con Stripe

1. Usa solo claves de prueba: `sk_test_…` en el backend y `pk_test_…` en el frontend (`VITE_STRIPE_PUBLIC_KEY`),
   las dos de la misma cuenta de Stripe.
2. Reenvía los eventos al backend con Stripe CLI:

   ```bash
   stripe listen --forward-to localhost:8000/api/pedidos/webhook/
   ```

   El comando imprime un `whsec_…`: ponlo en `STRIPE_WEBHOOK_SECRET` y reinicia el servidor.
3. Paga con datos de prueba. En modo test Stripe acepta datos inventados:

   | Campo | Valor |
   |---|---|
   | Tarjeta | `4242 4242 4242 4242` |
   | Fecha | Cualquier fecha futura |
   | CVC | Cualquier número de 3 cifras |
   | Código postal | Cualquiera con el formato del país: `12345` (EE. UU.) o `K1A 0B1` (Canadá) |

   Otras tarjetas de prueba: `4000 0000 0000 9995` (rechazada por fondos insuficientes) y `4000 0025 0000 3155`
   (pide autenticación 3D Secure).

## Producción

Guía paso a paso: [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md). Las plantillas `.env.production.example` del backend (Render) y del frontend (Vercel) listan todas las variables
con `<placeholders>`. Pega su contenido en el panel de cada servicio (Render: Environment > Add from .env; Vercel:
Settings > Environment Variables, pegando el bloque en el primer campo) y sustituye cada valor allí. No rellenes
los archivos del repositorio con valores reales. Render define `RENDER_EXTERNAL_HOSTNAME` y `PORT`: no las pegues.

## Tests

```bash
pytest -v
```

Usan SQLite en memoria y credenciales ficticias; no tocan tu base de datos. Más detalles en `README.md`.

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `connection refused` al migrar | PostgreSQL no está en marcha o `DATABASE_URL` apunta a otro puerto. |
| El navegador bloquea las peticiones (CORS) | El puerto del frontend no está en `CORS_ALLOWED_ORIGINS` de `backend/settings/dev.py` (5173, 5174, 5176 y 3000 lo están). |
| El catálogo no muestra imágenes | Ejecuta `migrate_products_from_json` con el servidor en `http://localhost:8000`, o pasa `--media-base-url`. |
| Los enlaces del correo apuntan a otro puerto | Ajusta `FRONTEND_URL` y reinicia el servidor. |
| `Stripe webhook signature invalid` | `STRIPE_WEBHOOK_SECRET` no es el `whsec_…` que imprime `stripe listen` en esta sesión. |
| Todos los webhooks dan 400 aunque el secreto es correcto | El reloj del equipo está desfasado: Stripe rechaza firmas con más de 5 minutos de diferencia. Sincroniza la hora. |
| Demasiados intentos al iniciar sesión o pedir un restablecimiento | Los límites de peticiones se aplican también en local; espera un minuto. |
