# 🐾 Tienda Veterinaria Full-Stack

Plataforma **e-commerce veterinaria integral** para centralizar catálogo, carrito, checkout y gestión administrativa en una sola solución moderna.

---

## ✨ Key Features

| Feature | Descripción |
|---|---|
| 🧴 **Gestión de productos** | Catálogo con categorías, filtros y búsqueda optimizada. |
| 🛒 **Carrito funcional** | Flujo completo de compra con actualización de cantidades y resumen de pedido. |
| 💳 **Pagos con Stripe** | Integración de pagos reales con soporte para webhooks y pruebas locales con Stripe CLI. |
| 🔐 **Autenticación segura** | Registro/login y control de acceso para usuarios y administradores. |
| 🛠️ **Panel de administración** | Gestión de productos, categorías, usuarios y operación comercial. |

---

## 🔐 Auditoría y calidad

El proyecto se está reconstruyendo a partir de una auditoría de seguridad completa, con una tarea por commit, pruebas (incluida concurrencia real en PostgreSQL) y todo el proceso documentado, con sus puntos fuertes y débiles:

- [`docs/AUDITORIA.md`](docs/AUDITORIA.md): hallazgos, estado de cada tarea, decisiones, riesgos y hoja de ruta.
- [`docs/arquitectura/pagos.md`](docs/arquitectura/pagos.md): diseño del flujo de pagos (instantánea, idempotencia, bloqueos, webhook, congelación).

Desde `v1.0.0` (la reestructuración del proyecto) los commits siguen [Conventional Commits](https://www.conventionalcommits.org/es/v1.0.0/) (`feat`, `fix`, `refactor`, `perf`, `docs`, `test`, `build`, `chore`, `style`); la relación entre commits y tareas de la auditoría está en [`docs/AUDITORIA.md`](docs/AUDITORIA.md) §9. Los commits anteriores conservan sus mensajes originales.

---

## 🧰 Stack Tecnológico

### Backend
- **Python**
- **Django / Django REST Framework**
- **PostgreSQL** con migración cloud en **Neon / Render**

### Frontend
- **React / Vite**
- **Tailwind CSS**

### Herramientas
- **Docker**
- **GitHub Actions**
- **Stripe CLI**
- **Cloudinary**

### ☁️ Infraestructura de datos y media
- **Base de datos** en PostgreSQL cloud (**Neon/Render**).
- **Media e imágenes** gestionadas en **Cloudinary** en producción. En local no hace falta: el catálogo de ejemplo
  incluye sus propias imágenes.

---

## 🏗️ Arquitectura y Diseño

El proyecto sigue una organización **Feature-Based** y una **Service Layer** para separar lógica de negocio, acceso a datos y capa de entrega (API/UI).

Beneficios clave:
- Mejor mantenibilidad y escalabilidad.
- Menor acoplamiento entre módulos.
- Testing más claro por casos de uso.

---

## ⚡ Guía de Instalación Rápida

> Requisitos: **Python 3.12+**, **Node.js 20+**, **PostgreSQL**, **Git**.

### 1) Clonar repositorio

```bash
git clone https://github.com/BlackSerge/vetshop-fullstack.git
cd vetshop-fullstack
```

### 2) Backend (Django)

```bash
cd tienda-veterinaria-backend
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt   # producción + tests; la imagen Docker usa requirements.txt
cp .env.example .env
python manage.py migrate
python manage.py runserver
```

### 3) Frontend

```bash
cd ../tienda-veterinaria-frontend
pnpm install
pnpm dev
```

### 4) Datos de ejemplo

```bash
cd tienda-veterinaria-backend
python manage.py migrate_products_from_json   # 12 productos con imágenes de ejemplo
```

### 5) Variables de entorno

Backend: copia `tienda-veterinaria-backend/.env.example` a `.env`. Frontend: copia `tienda-veterinaria-frontend/.env.example` a `.env.local`. Cada proyecto tiene además un `.env.production.example` con las variables de Render y Vercel para pegar en sus paneles. Las variables necesarias en local, Render y Vercel están en `tienda-veterinaria-backend/README.md` y `tienda-veterinaria-frontend/README.md`. Para montar todo el entorno local paso a paso (base de datos, imágenes, correo en consola, Stripe), sigue `tienda-veterinaria-backend/SETUP_DEVELOPMENT.md`.

### 6) Stripe local (webhooks + CLI)

```bash
stripe listen --forward-to localhost:8000/api/pedidos/webhook/
```

---

## 📚 Documentación de la API

Swagger/OpenAPI 3.0 está operativo en:
- **Schema JSON/YAML**: `/api/schema/`
- **Swagger UI**: `/api/docs/`

Con el contrato OpenAPI generado (`schema.yml`), el frontend **React/Vite** puede tipar clientes HTTP y reducir/eliminar usos de `any` en servicios y modelos.

Para regenerar el contrato OpenAPI en backend:

```bash
cd tienda-veterinaria-backend
python manage.py spectacular --file schema.yml
```

---

## 🖼️ Capturas de Pantalla

> Esta sección usa imágenes desde la carpeta `docs/` de tu proyecto local.

### 🔐 Login
![Login](./docs/login.png)

### 🛍️ Tienda
![Tienda](./docs/store.png)

### 💳 Checkout
![Checkout](./docs/checkout.png)

---

## 📄 Licencia

Este proyecto está licenciado bajo **MIT**. Ver archivo `LICENSE`.
