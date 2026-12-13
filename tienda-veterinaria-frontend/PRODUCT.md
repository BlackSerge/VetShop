# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Dueños de mascotas:** compran alimentos, medicamentos, suplementos, higiene, accesorios, juguetes, equipamiento
  y servicios veterinarios desde el móvil o el ordenador. Necesitan encontrar el producto, confiar en el precio y el
  stock, y pagar sin fricción (también sin cuenta: el carrito funciona como invitado).
- **Personal de la clínica (staff):** usa el panel de administración a diario para gestionar productos, stock,
  imágenes, categorías, usuarios y ver ventas en el dashboard.
- **Reclutadores y perfiles técnicos:** recorren la aplicación, sobre todo en escritorio, para evaluar el nivel del
  autor. La aplicación debe sentirse como un producto real y creíble.

## Product Purpose

Tienda veterinaria online full-stack. Hoy es un proyecto de portfolio que simula una tienda real; está pensada para
poder adaptarse después a un negocio real. El éxito es que un cliente compre sin dudas y que el staff gestione el
catálogo sin errores, con una calidad visible de producto profesional.

## Operating Context

- Tienda pública: inicio, catálogo con filtros por categoría, detalle de producto con reseñas, carrito, checkout con
  Stripe, página de éxito, registro, login, recuperación de contraseña y perfil con pedidos.
- Panel `/admin-panel` (solo staff): dashboard con gráficos de ventas, listados y formularios de productos,
  categorías y usuarios, y gestor de imágenes de producto.
- Tema claro y oscuro elegible por el usuario (no sigue al sistema operativo).
- Ayuda por WhatsApp solo ante incidencias (error de pago, pedido confirmado, lista de pedidos) y solo si está
  configurado `VITE_WHATSAPP_PHONE`; no hay WhatsApp en cada producto.

## Capabilities and Constraints

- React 19 + Vite + TypeScript + Tailwind CSS 4, Zustand, React Query, Axios; Stripe Elements para el pago.
- Backend Django REST; los contratos de la API no cambian por motivos de diseño.
- Imágenes de producto en Cloudinary en producción; en local los productos de ejemplo usan imágenes locales y la
  subida de imágenes no funciona sin credenciales de Cloudinary.
- Sin dependencias nuevas sin justificarlas; la conexión de desarrollo es de datos móviles.
- Idioma de la interfaz: español.
- Undecided: si el nombre «VetShop» y el logo actual (`public/logo.png`) se mantienen; no son obligatorios.

## Brand Commitments

- El morado es el color base de la marca. Todo lo demás (tipografía, layout, formas, iconografía, movimiento) puede
  replantearse.
- Debe evitar la estética genérica de plantilla o de IA.

## Evidence on Hand

- 12 productos de ejemplo sembrados con imágenes locales e ilustraciones de categoría
  (`tienda-veterinaria-backend/media/seed`).
- No hay clínica real, testimonios, clientes, cifras de ventas ni premios: no se inventan.

## Product Principles

1. Confianza antes que adorno: precio, stock y estado del pedido siempre claros y verídicos.
2. Comprar debe ser rápido en el móvil; gestionar debe ser preciso en el escritorio.
3. Un solo sistema coherente para la tienda y el panel, en tema claro y oscuro.
4. Calidad de producto real: nada roto, nada desalineado, movimiento fluido y con propósito.
