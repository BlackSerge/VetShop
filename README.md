# VetShop

[![CI](https://github.com/BlackSerge/VetShop/actions/workflows/ci.yml/badge.svg)](https://github.com/BlackSerge/VetShop/actions/workflows/ci.yml)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)

Tienda online de productos veterinarios, full-stack: catálogo, carrito, pagos con Stripe y panel de administración.
Backend en **Django + DRF + PostgreSQL**, frontend en **React + TypeScript**, desplegado en **Render** y **Vercel**.

**[Ver la tienda en vivo](https://vetshop-fullstack.vercel.app)** · [Documentación de la API](https://vetshop-api.onrender.com/api/docs/) ·
[Auditoría y decisiones](docs/AUDITORIA.md) · [Diseño de pagos](docs/arquitectura/pagos.md)

> La API usa el plan gratuito de Render: tras un rato sin visitas se duerme y la primera carga puede tardar unos
> 50 segundos. Los pagos están en **modo test de Stripe**: no se cobra nada (tarjeta de prueba `4242 4242 4242 4242`,
> cualquier fecha futura y cualquier CVC).

*In English: a full-stack veterinary e-commerce (Django REST + React/TypeScript) with Stripe payments, an admin
dashboard and a documented security audit. Highlights: payment integrity under concurrency (tested with deterministic
race tests on PostgreSQL), webhook-driven order creation that never loses a paid order, JWT auth with revocation, rate
limiting, a strict CSP and fail-fast production settings.*

![Portada de VetShop](docs/screenshots/home.webp)

## Capturas

| Catálogo con filtros | Ficha de producto |
|---|---|
| ![Catálogo](docs/screenshots/catalog.webp) | ![Producto](docs/screenshots/product.webp) |
| **Carrito** | **Tema oscuro** |
| ![Carrito](docs/screenshots/cart.webp) | ![Portada en tema oscuro](docs/screenshots/home-dark.webp) |
| **Panel de administración: resumen** | **Panel de administración: productos** |
| ![Resumen del panel](docs/screenshots/admin-dashboard.webp) | ![Productos en el panel](docs/screenshots/admin-products.webp) |

<p align="center">
  <img src="docs/screenshots/mobile-home.webp" alt="Portada en el móvil" width="260">
  &nbsp;&nbsp;
  <img src="docs/screenshots/mobile-cart.webp" alt="Carrito en el móvil" width="260">
  &nbsp;&nbsp;
  <img src="docs/screenshots/login.webp" alt="Inicio de sesión" width="420">
</p>

## Funcionalidades

**Tienda**
- Catálogo con búsqueda, filtros (categoría, precio, marca y mascota), ordenación, ofertas y stock visible.
- Carrusel de destacados y fichas de producto con detalles y reseñas de clientes.
- Carrito para invitados que se fusiona con el de la cuenta al iniciar sesión.
- Pago con Stripe (Payment Element); el pedido se confirma por webhook y llega un correo de confirmación.
- Cuentas: registro, inicio de sesión, perfil editable, cambio y recuperación de contraseña por correo, historial de
  pedidos. Al eliminar la cuenta se anonimizan los datos personales y se conservan los pedidos.
- Diseño propio, responsive, con tema claro y oscuro y atención a la accesibilidad (foco visible, lectores de
  pantalla, «reducir movimiento»).

**Administración**
- Resumen con ingresos, pedidos, clientes activos, más vendidos y ventas por categoría por periodo.
- Productos (precios, ofertas, stock, activación e imágenes en Cloudinary), categorías y usuarios.
- Clientes VIP automáticos a partir de 500 USD de compras.

## Aspectos técnicos destacados

El proyecto partió de una aplicación funcional con fallos graves. Se rehízo a partir de una
[auditoría de seguridad](docs/AUDITORIA.md), en fases, con una tarea por commit y pruebas para cada corrección.

- **Pagos que no se pierden ni se duplican.** Cada pago guarda una instantánea de los precios calculados en el
  servidor; los PaymentIntents son idempotentes; el pedido se crea solo desde el webhook firmado de Stripe y un pago
  válido nunca se descarta. El stock se descuenta de forma atómica con un orden de bloqueos fijo
  (carrito → intento de pago → productos) y ninguna llamada a Stripe se hace con una transacción abierta.
  Detalle en [`docs/arquitectura/pagos.md`](docs/arquitectura/pagos.md).
- **Concurrencia probada de verdad.** Además de la suite habitual, 92 pruebas fuerzan carreras deterministas sobre
  PostgreSQL real (`FOR UPDATE`, `SKIP LOCKED`, cerrojos consultivos) y cada garantía nueva se valida con mutaciones
  (se rompe a propósito y se comprueba que una prueba falla).
- **Seguridad.** JWT con lista de revocación, límites de peticiones, permisos por objeto, CSP estricta y cabeceras de
  seguridad en Vercel, HSTS, CORS limitado al dominio del frontend y una configuración de producción que se niega a
  arrancar si falta un secreto o tiene un valor de ejemplo.
- **Operación.** Correos por patrón Outbox, congelación de operaciones para desplegar sin pagos en vuelo y
  mantenimiento periódico (reconciliación con Stripe, reintento de correos, limpieza de tokens) disparado cada hora
  por GitHub Actions, sin servicios de pago.
- **Calidad.** Más de 700 pruebas de backend (pytest), pruebas de frontend con Vitest y Testing Library,
  TypeScript estricto y ESLint. Commits con [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/)
  desde `v1.0.0`.

## Arquitectura

```mermaid
flowchart LR
    U[Navegador] -->|HTML, JS| V[Vercel<br/>React + Vite]
    U -->|API REST + JWT| R[Render<br/>Django + DRF + Gunicorn]
    U -->|datos de tarjeta| S[Stripe]
    R -->|PaymentIntents| S
    S -->|webhook firmado| R
    R --> N[(Neon<br/>PostgreSQL)]
    R --> C[Cloudinary<br/>imágenes]
    R -->|SMTP| M[Correo]
    G[GitHub Actions<br/>cada hora] -->|mantenimiento| R
```

El backend está organizado por dominios (`usuarios`, `productos`, `carrito`, `pedidos`, `operaciones`), cada uno con
una capa de servicios para la lógica de negocio y selectores para las consultas. El frontend se organiza por
features (`auth`, `products`, `cart`, `admin`) con React Query para los datos del servidor y Zustand para el estado
local. Los datos de tarjeta nunca pasan por el backend: los gestiona Stripe.

## Stack

| Parte | Tecnologías |
|---|---|
| Backend | Python 3.12, Django 6, Django REST Framework, Simple JWT, drf-spectacular (OpenAPI), Gunicorn, WhiteNoise |
| Frontend | React 19, TypeScript, Vite 7, Tailwind CSS 4, React Router, React Query, Zustand, Axios, Stripe.js |
| Datos y servicios | PostgreSQL (Neon), Stripe, Cloudinary, SMTP |
| Pruebas | pytest y pytest-django (SQLite y PostgreSQL), Vitest, Testing Library |
| Despliegue | Docker en Render (API), Vercel (frontend), GitHub Actions (mantenimiento) |

## Estructura del repositorio

```text
tienda-veterinaria-backend/    API Django: usuarios, productos, carrito, pedidos, operaciones
tienda-veterinaria-frontend/   SPA React + TypeScript
docs/
  AUDITORIA.md                 hallazgos, decisiones, estado de cada tarea, pruebas y lecciones
  arquitectura/pagos.md        diseño del flujo de pagos
  DESPLIEGUE.md                guía de producción (Render, Vercel, Stripe, mantenimiento)
  screenshots/                 capturas de este README
.github/                      CI, mantenimiento periódico y Dependabot
```

## Puesta en marcha en local

Requisitos: Python 3.12+, Node.js 20+ con pnpm, PostgreSQL (o Docker) y, para probar pagos, una cuenta de Stripe en
modo test con [Stripe CLI](https://docs.stripe.com/stripe-cli).

```bash
git clone https://github.com/BlackSerge/VetShop.git
cd VetShop

# Backend
cd tienda-veterinaria-backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                # pon tu DATABASE_URL local
python manage.py migrate
python manage.py migrate_products_from_json         # catálogo de ejemplo con imágenes
python manage.py createsuperuser
python manage.py runserver

# Frontend (en otra terminal)
cd tienda-veterinaria-frontend
pnpm install --frozen-lockfile
cp .env.example .env.local                          # pon tu clave pk_test_
pnpm dev
```

La tienda queda en `http://localhost:5173` y la API en `http://localhost:8000/api/` (documentación en `/api/docs/`).
Guía completa, con base de datos en Docker, correo en consola y pagos con Stripe CLI:
[`tienda-veterinaria-backend/SETUP_DEVELOPMENT.md`](tienda-veterinaria-backend/SETUP_DEVELOPMENT.md).

## Pruebas

```bash
cd tienda-veterinaria-backend && pytest            # SQLite en memoria, sin servicios externos
cd tienda-veterinaria-frontend && pnpm vitest run  # componentes, store y cliente de la API
```

Las pruebas de concurrencia necesitan un PostgreSQL desechable; cómo lanzarlas, en el
[README del backend](tienda-veterinaria-backend/README.md#calidad-y-pruebas).

## Documentación

| Documento | Contenido |
|---|---|
| [`tienda-veterinaria-backend/README.md`](tienda-veterinaria-backend/README.md) | API, variables de entorno, pagos, operación y pruebas |
| [`tienda-veterinaria-backend/SETUP_DEVELOPMENT.md`](tienda-veterinaria-backend/SETUP_DEVELOPMENT.md) | Entorno local paso a paso |
| [`tienda-veterinaria-frontend/README.md`](tienda-veterinaria-frontend/README.md) | Frontend, variables de Vite y scripts |
| [`tienda-veterinaria-frontend/DESIGN.md`](tienda-veterinaria-frontend/DESIGN.md) | Sistema de diseño |
| [`docs/DESPLIEGUE.md`](docs/DESPLIEGUE.md) | Producción: Render, Vercel, Stripe, correo y mantenimiento |
| [`docs/AUDITORIA.md`](docs/AUDITORIA.md) | Auditoría, decisiones, riesgos, pruebas y lecciones |
| [`docs/arquitectura/pagos.md`](docs/arquitectura/pagos.md) | Diseño del flujo de pagos |
| [`CHANGELOG.md`](CHANGELOG.md) | Versiones y cambios (actual: `v2.0.0`) |
| [`SECURITY.md`](SECURITY.md) | Cómo reportar una vulnerabilidad |

## Historia del proyecto

VetShop empezó en diciembre de 2025 como una tienda funcional. En noviembre de 2026 una auditoría encontró fallos
de seguridad y de integridad en los pagos, y además el repositorio público original resultó comprometido (commits
maliciosos publicados con la cuenta del autor). Se rotaron todos los secretos, se corrigió todo en local con pruebas
y el repositorio se volvió a crear limpio en diciembre de 2026, publicando solo la historia revisada. El proceso
completo, con lo que salió bien y lo que no, está en [`docs/AUDITORIA.md`](docs/AUDITORIA.md).

## Licencia

[MIT](LICENSE).
