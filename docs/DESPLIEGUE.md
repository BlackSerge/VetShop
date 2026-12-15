# Despliegue en producción

Guía para publicar VetShop: la API en **Render** (Docker), el frontend en **Vercel**, la base de datos en **Neon**,
las imágenes en **Cloudinary** y los pagos en **Stripe**. Las variables se configuran en el panel de cada servicio,
nunca en archivos del repositorio. Valores de ejemplo: `vetshop-api.onrender.com` (API) y
`vetshop-fullstack.vercel.app` (frontend); sustitúyelos por los tuyos.

## Orden recomendado

1. API en Render, con la `DATABASE_URL` de Neon. Comprueba que el despliegue queda **Live**.
2. Frontend en Vercel apuntando a la URL de la API; después, `FRONTEND_URL` en Render con el dominio final de Vercel.
3. Webhook de Stripe hacia la API.
4. `TRUSTED_PROXY_COUNT` con la prueba de proxies.
5. Mantenimiento periódico en GitHub Actions.
6. Comprobaciones finales.

Cada paso tiene su sección más abajo, con el mismo número.

## 1. API en Render

Servicio web de tipo **Docker** con *Root Directory* `tienda-veterinaria-backend`. El contenedor arranca con
`backend.settings.prod` y ejecuta `collectstatic`, `migrate` y Gunicorn, así que las migraciones se aplican solas en
cada despliegue.

Variables (Environment; la plantilla `tienda-veterinaria-backend/.env.production.example` las lista todas):

| Variable | Valor |
|---|---|
| `SECRET_KEY` | `python3 -c "import secrets; print(secrets.token_urlsafe(64))"` (50 caracteres o más) |
| `DATABASE_URL` | La cadena de conexión de Neon |
| `STRIPE_SECRET_KEY` | `sk_test_…` o `sk_live_…`, del mismo modo que la clave publicable del frontend |
| `STRIPE_WEBHOOK_SECRET` | El *signing secret* del endpoint del paso 3 (`whsec_…`) |
| `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` | Panel de Cloudinary |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Credenciales SMTP (ver «Correo») |
| `FRONTEND_URL` | El origen exacto del frontend, p. ej. `https://vetshop-fullstack.vercel.app`, sin `/` final |
| `ADMIN_URL` | Una ruta propia para el admin de Django, terminada en `/` y distinta de `admin/` |
| `TRUSTED_PROXY_COUNT` | `0` hasta hacer la prueba del paso 4 |
| `MAINTENANCE_TOKEN` | Opcional; ver paso 5 |

Producción **no arranca** si `SECRET_KEY`, las claves de Stripe, `FRONTEND_URL`, `ADMIN_URL` o las credenciales de
correo faltan o no tienen el formato esperado: el log de Render dice cuál. `DEBUG` no se configura (siempre es
`False` en producción). Render define `RENDER_EXTERNAL_HOSTNAME` y `PORT` por su cuenta.

### Correo

El plan **gratuito** de Render bloquea la salida a los puertos SMTP 25, 465 y 587, así que Gmail no funciona en él.
Opciones:

- **Plan gratuito:** un proveedor con SMTP en otro puerto, como Brevo (plan gratuito de 300 correos al día):
  `EMAIL_HOST=smtp-relay.brevo.com`, `EMAIL_PORT=2525`, `EMAIL_USE_TLS=True`, el *login* SMTP de Brevo en
  `EMAIL_HOST_USER`, su clave SMTP en `EMAIL_HOST_PASSWORD` y `DEFAULT_FROM_EMAIL=VetShop <remitente-verificado>`
  (obligatoria aquí: el login de Brevo no es una dirección de envío válida).
- **Plan de pago:** Gmail con una contraseña de aplicación (requiere la verificación en 2 pasos de la cuenta);
  basta con `EMAIL_HOST_USER` y `EMAIL_HOST_PASSWORD`.

## 2. Frontend en Vercel

Proyecto con *Root Directory* `tienda-veterinaria-frontend`. En *Build and Deployment*, el comando de instalación
debe ser el de pnpm (sin override, o `pnpm install --frozen-lockfile`): con `npm install --legacy-peer-deps` no se
instalan las dependencias *peer* y la compilación de TypeScript falla.

| Variable | Valor |
|---|---|
| `VITE_API_BASE_URL` | `https://vetshop-api.onrender.com/api`: con `https://` y terminada en `/api` |
| `VITE_STRIPE_PUBLIC_KEY` | `pk_test_…` o `pk_live_…` |
| `VITE_WHATSAPP_PHONE` | Opcional, solo dígitos con prefijo de país |

Vite incorpora estas variables al compilar: después de cambiarlas hay que lanzar un despliegue nuevo
(*Deployments → Create Deployment* con la rama `main`; *Redeploy* sobre un despliegue antiguo vuelve a compilar el
commit antiguo).

La CSP de `tienda-veterinaria-frontend/vercel.json` permite conexiones solo a la API y a Stripe
(`connect-src 'self' https://vetshop-api.onrender.com https://api.stripe.com`). Si la URL de la API cambia, hay que
cambiarla también ahí. Abre siempre la tienda desde el dominio de producción: las URL de cada despliegue de Vercel
no están en el CORS de la API.

## 3. Webhook de Stripe

En Stripe → Developers → Webhooks, crea un endpoint:

- URL: `https://vetshop-api.onrender.com/api/pedidos/webhook/`
- Eventos: `payment_intent.succeeded` y `payment_intent.payment_failed`

Copia su *signing secret* en `STRIPE_WEBHOOK_SECRET` de Render. El pedido se crea en ese webhook: si el endpoint falta o
su secreto no coincide, los pagos se cobran pero los pedidos no se crean hasta que Stripe consigue entregar el evento
(lo reintenta durante unos días).

## 4. `TRUSTED_PROXY_COUNT`

Los límites de peticiones identifican al cliente por su IP. Detrás de los proxies de Render, Django tiene que saber
cuántas entradas de `X-Forwarded-For` ha añadido la infraestructura; con `0`, todos los clientes comparten un único
límite.

1. Añade temporalmente en Render
   `GUNICORN_CMD_ARGS=--access-logformat '%(h)s xff="%({x-forwarded-for}i)s" %(r)s %(s)s'`.
2. Haz una petición normal y otra con una cabecera falsa:

   ```bash
   curl -s -o /dev/null https://vetshop-api.onrender.com/api/productos/categorias/
   curl -s -o /dev/null -H "X-Forwarded-For: 1.2.3.4" https://vetshop-api.onrender.com/api/productos/categorias/
   ```

3. En los logs, cuenta las IP que aparecen **después** de `1.2.3.4` en la segunda línea: ese número es el valor.
   Por ejemplo, `xff="1.2.3.4, <tu IP>"` da `TRUSTED_PROXY_COUNT=1`.
4. Fija `TRUSTED_PROXY_COUNT` y elimina `GUNICORN_CMD_ARGS`.

En `GUNICORN_CMD_ARGS`, el nombre va en el campo *Key* y solo lo que sigue al `=` en *Value*: si se pega la línea
entera en otra variable, producción no arranca. Medido el 2026-12-15: la cadena era
`1.2.3.4, <cliente>, <Cloudflare>, <balanceador de Render>`, así que el valor es **3**. Si Render cambia su red,
hay que repetir la prueba.

## 5. Mantenimiento periódico

El workflow `.github/workflows/maintenance.yml` llama cada hora a `POST /api/ops/maintenance/`, que reconcilia pagos
con Stripe, reintenta los correos de pedido y limpia los tokens caducados. Es gratuito y no hace nada hasta que se
configura:

1. Genera un token: `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.
2. Render: variable `MAINTENANCE_TOKEN` con ese valor.
3. GitHub → Settings → Secrets and variables → Actions:
   - pestaña *Secrets*: `MAINTENANCE_TOKEN`, con el mismo valor;
   - pestaña *Variables*: `MAINTENANCE_URL` = `https://vetshop-api.onrender.com/api/ops/maintenance/`.
4. Comprueba que GitHub Actions está habilitado en el repositorio y lanza el workflow a mano (*Run workflow*): debe
   terminar en verde con un código 200.

GitHub desactiva los workflows programados tras 60 días sin actividad en el repositorio; se reactivan desde la
pestaña Actions.

## 6. Comprobaciones finales

- La tienda carga categorías y destacados sin errores en la consola del navegador.
- Registro, inicio de sesión y «¿Olvidaste tu contraseña?» (el correo llega y el enlace funciona).
- Compra completa con la tarjeta de prueba `4242 4242 4242 4242`: el pedido aparece como pagado en el perfil y en el
  panel, y llega el correo de confirmación.
- Subida de una imagen de producto desde el panel (Cloudinary).
- El admin de Django responde en `https://<api>/<ADMIN_URL>` y `/admin/` da 404.

## Problemas frecuentes

| Síntoma | Causa |
|---|---|
| El despliegue de Render termina con `RuntimeError: <VARIABLE> no es valido en produccion` | Esa variable falta o no tiene el formato de la tabla del paso 1 |
| La consola del navegador muestra `Content-Security-Policy … connect-src` | La URL de la API no coincide con la de `vercel.json` |
| `CORS header 'Access-Control-Allow-Origin' missing` con respuesta 200 | `FRONTEND_URL` no es exactamente el dominio desde el que se abre la tienda |
| Peticiones a `…/productos/…` sin `/api` que dan 404, o la portada falla con `undefined` | `VITE_API_BASE_URL` sin `/api` o sin `https://` (en el segundo caso Vercel devuelve su propio HTML) |
| Vercel publica una versión antigua | Se usó *Redeploy* de un despliegue anterior o falta un despliegue tras cambiar variables |
| La compilación de Vercel falla en archivos `*.test.tsx` | Comando de instalación con npm en lugar de pnpm |
| Todos los webhooks devuelven 400 | `STRIPE_WEBHOOK_SECRET` no es el del endpoint, o el reloj de la máquina está desfasado (Stripe solo acepta 5 minutos de diferencia; afecta sobre todo en local) |
| El correo no se envía en Render gratuito | Puertos SMTP bloqueados: usar un proveedor con el puerto 2525 |
| `SMTPAuthenticationError: (525, … Unauthorized IP address)` con Brevo | Brevo solo acepta IP autorizadas: añadir las IP de salida de Render (Connect → Outbound) en Security → Authorised IPs |
| `SMTPSenderRefused` | `DEFAULT_FROM_EMAIL` falta o no es un remitente verificado en Brevo → Senders |
| `SMTPDataError: (502, … Your SMTP account is not yet activated …)` | Cuenta de Brevo nueva sin SMTP activado: completar el perfil o pedir la activación a su soporte |
| Los pedidos solo aparecen al empezar la compra siguiente (respuesta 409) | El webhook no llega: en Stripe sale 404 y en Render no hay `POST /api/pedidos/webhook/`. La URL del endpoint apunta a otro servidor |
| El workflow de mantenimiento sale en gris (*skipped*) | `MAINTENANCE_URL` se creó como *secret* en lugar de *variable* |
| El workflow responde `HTTP 404` | `MAINTENANCE_TOKEN` distinto en Render y GitHub, de menos de 32 caracteres o con un espacio al final en Render |
| El workflow falla con `curl: (3)` | `MAINTENANCE_URL` mal escrita: el log muestra el valor recibido |
