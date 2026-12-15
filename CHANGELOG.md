# Cambios

Formato basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) y versiones con
[Semantic Versioning](https://semver.org/lang/es/). El detalle de cada tarea, con sus commits, está en
[`docs/AUDITORIA.md`](docs/AUDITORIA.md).

## [2.0.0] - 2026-12-15

Resultado de la auditoría de seguridad y de la remediación por fases (de noviembre a diciembre de 2026). Es una
versión mayor porque cambia la configuración de producción y parte del contrato de la API.

### Cambios que requieren acción al desplegar

- Producción no arranca si `SECRET_KEY` (50 caracteres o más), las claves de Stripe, `FRONTEND_URL`, `ADMIN_URL` o
  las credenciales de correo faltan o tienen un valor de ejemplo.
- `FRONTEND_URL` es ahora el único origen admitido por CORS y CSRF: debe ser el origen exacto del frontend.
- `ADMIN_URL` sustituye a `admin/` como ruta del admin de Django.
- `TRUSTED_PROXY_COUNT` debe ajustarse a los proxies de la plataforma (3 en Render).
- El pedido se crea solo desde el webhook firmado de Stripe: el endpoint debe estar configurado.
- Migraciones nuevas en `pedidos` y `operaciones`; se aplican al arrancar el contenedor.

### Seguridad

- El pago usa siempre el carrito del usuario autenticado (antes se podía pagar el carrito de otro).
- El importe cobrado se comprueba frente a una instantánea de precios calculada en el servidor.
- JWT con lista de revocación; las sesiones se cierran al cambiar la contraseña o eliminar la cuenta.
- Límites de peticiones en inicio de sesión, registro, recuperación de contraseña y pagos.
- Permisos de cuentas y del panel de administración revisados; validación de entradas.
- CSP estricta y cabeceras de seguridad en Vercel; HSTS y cookies `Secure` en la API.
- Dependencias actualizadas y fijadas (Django 6, DRF 3.18, React 19, Vite 7); fuera `django-cloudinary-storage`.
- Repositorio comprometido sustituido por uno limpio y todos los secretos rotados.

### Integridad de pagos

- PaymentIntents idempotentes, pagos tardíos y múltiples recuperados, sin cancelar nunca un pago sin confirmación
  de Stripe.
- Stock descontado de forma atómica con un orden de bloqueos fijo, sin descuentos perdidos ni stock negativo.
- Incidencias de pago (`PAID_UNFULFILLED`) con reembolso desde el admin.
- Congelación de operaciones para desplegar sin pagos en vuelo.
- 92 pruebas de concurrencia deterministas sobre PostgreSQL.

### Añadido

- Correo de confirmación de pedido con patrón Outbox y reintentos.
- Mantenimiento periódico gratuito con GitHub Actions (reconciliación con Stripe, correos, tokens caducados).
- Documentación OpenAPI en `/api/docs/`.
- Rediseño completo de la tienda y del panel con sistema de diseño propio, tema claro y oscuro y mejoras de
  accesibilidad; carrusel de destacados.
- Perfil editable; eliminar la cuenta la anonimiza y conserva los pedidos.
- Guía de despliegue (`docs/DESPLIEGUE.md`), auditoría documentada y capturas en el README.

### Corregido

- Borrar un producto vendido ya no borra las líneas de los pedidos.
- Cifras del panel de administración, fusión del carrito al iniciar sesión, precios de oferta y decenas de fallos
  encontrados en la revisión de la tienda y del panel.

### Calidad

- Más de 700 pruebas de backend y pruebas de frontend con Vitest; TypeScript estricto y ESLint.
- Commits con Conventional Commits.

## [1.0.0] - 2026-04-02

Reestructuración del proyecto: backend Django organizado por dominios con capa de servicios y frontend React con
TypeScript organizado por features.

[2.0.0]: https://github.com/BlackSerge/VetShop/compare/v1.0.0...v2.0.0
[1.0.0]: https://github.com/BlackSerge/VetShop/releases/tag/v1.0.0
