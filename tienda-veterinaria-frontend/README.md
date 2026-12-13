# Tienda Veterinaria Frontend

Aplicación frontend de la tienda veterinaria construida con **React + Vite + TypeScript**, organizada por features y conectada al backend vía API REST.

## Stack tecnológico

- React 19
- Vite 7
- TypeScript
- React Router
- React Query
- Zustand
- Axios
- Tailwind CSS
- Stripe JS (`@stripe/stripe-js`, `@stripe/react-stripe-js`)
- Vitest + Testing Library

## Instalación

```bash
pnpm install --frozen-lockfile   # instala exactamente lo fijado en pnpm-lock.yaml (Node 20+)
```

Si `node_modules` se copió desde otro sistema operativo (p. ej. Windows), reinstálalo: contiene
binarios nativos (esbuild, rollup) específicos de cada plataforma.

## Configuración de entorno

Variables que usa el código. En local, copia la plantilla de desarrollo; en producción, pega en Vercel el contenido de
`.env.production.example` y sustituye cada valor allí (Settings > Environment Variables; Vite las incorpora al
compilar, así que hay que volver a desplegar tras cambiarlas):

```bash
cp .env.example .env.local   # .env.local no se sube al repositorio
```

| Variable | Obligatoria | Uso |
|---|---|---|
| `VITE_API_BASE_URL` | Sí en producción | URL del backend **terminada en `/api`**, p. ej. `https://<servicio>.onrender.com/api` |
| `VITE_STRIPE_PUBLIC_KEY` | Sí | Clave publicable de Stripe (mismo modo test/live que `STRIPE_SECRET_KEY` del backend) |
| `VITE_WHATSAPP_PHONE` | No | Número de WhatsApp (solo dígitos, con prefijo de país) para la ayuda con incidencias: error de pago, pedido confirmado y lista de pedidos. Sin la variable no se muestra ningún enlace |

```env
VITE_API_BASE_URL=http://127.0.0.1:8000/api
VITE_STRIPE_PUBLIC_KEY=pk_test_<REDACTED>
```

Si no defines `VITE_API_BASE_URL`, Axios usa detección automática (localhost, IP local o `/api`).
En Vercel eso **no funciona**: `/api` apunta al propio frontend (`vercel.json` reescribe todas las
rutas a `index.html`), así que la variable es obligatoria allí.

## Scripts principales

```bash
pnpm dev       # entorno desarrollo
pnpm build     # build producción
pnpm preview   # previsualizar build
pnpm lint      # linting
pnpm test      # tests interactivos
pnpm coverage  # tests con cobertura
```

## Estructura base

```text
src/
  features/
    auth/          # login, registro, perfil, recuperación de contraseña
    products/      # listado, detalle, filtros, reviews
    cart/          # carrito, checkout, success
    admin/         # dashboard y gestión administrativa
  shared/
    api/           # cliente Axios e interceptores
    components/    # layout y UI reutilizable
    store/         # estado global compartido
  pages/           # Home y NotFound
  utils/           # utilidades de formato/errores
```

## Flujo funcional

- Navegación pública: home, productos, detalle, carrito.
- Navegación privada: perfil, cambio de contraseña, checkout.
- Navegación admin: panel, productos, categorías, usuarios.
- Integración con pagos: se solicita `clientSecret` al backend para iniciar Stripe Checkout.

## Build

```bash
pnpm build
```

Los artefactos se generan en `dist/`.
