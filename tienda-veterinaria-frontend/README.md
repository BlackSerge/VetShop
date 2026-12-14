# VetShop · Frontend

SPA de la tienda construida con **React + Vite + TypeScript**, organizada por features y conectada a la API REST del
backend. En producción: `https://vetshop-fullstack.vercel.app`. Visión general del proyecto y capturas en el
[README principal](../README.md); sistema de diseño en [`DESIGN.md`](DESIGN.md).

## Stack tecnológico

- React 19 y TypeScript
- Vite 7
- Tailwind CSS 4, con tokens propios y tema claro/oscuro
- React Router
- React Query (datos del servidor) y Zustand (sesión, carrito y tema)
- Axios, con renovación automática del token JWT
- Stripe.js (`@stripe/stripe-js`, `@stripe/react-stripe-js`) con el Payment Element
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
| `VITE_API_BASE_URL` | Sí en producción | URL completa del backend, con `https://` y **terminada en `/api`**, p. ej. `https://vetshop-api.onrender.com/api` |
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
pnpm dev          # servidor de desarrollo en http://localhost:5173
pnpm build        # comprobación de tipos (tsc) y build de producción en dist/
pnpm preview      # previsualizar el build
pnpm lint         # ESLint
pnpm test         # Vitest en modo observación
pnpm vitest run   # Vitest una sola vez
pnpm coverage     # Vitest con cobertura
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
- Pagos: el checkout pide al backend un `clientSecret` y muestra el Payment Element de Stripe; los datos de tarjeta
  van directamente a Stripe y el pedido lo crea el backend al recibir el webhook.

## Despliegue en Vercel

- *Root Directory*: `tienda-veterinaria-frontend`. Comando de instalación de pnpm (sin override o
  `pnpm install --frozen-lockfile`); con `npm install --legacy-peer-deps` falla la compilación de los tests.
- `vercel.json` reescribe todas las rutas a `index.html` (SPA) y define las cabeceras de seguridad, incluida una CSP
  cuyo `connect-src` solo permite la API (`https://vetshop-api.onrender.com`) y Stripe: si la URL de la API cambia,
  hay que cambiarla también ahí.
- Tras cambiar una variable de entorno hay que crear un despliegue nuevo desde `main`.

Guía completa y problemas frecuentes: [`docs/DESPLIEGUE.md`](../docs/DESPLIEGUE.md).
