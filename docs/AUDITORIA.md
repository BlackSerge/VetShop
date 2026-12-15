# VetShop — Auditoría de seguridad y plan de remediación

Fuente única de verdad sobre el estado del proyecto. Última actualización: **2026-12-15**.
Diseño técnico del flujo de pagos: [arquitectura/pagos.md](arquitectura/pagos.md).

## Dónde estamos

**Auditoría terminada (2026-12-15), versión `v2.0.0`.** El repositorio se recreó limpio como `BlackSerge/VetShop` y la aplicación está desplegada y comprobada en Render y Vercel. Queda un pendiente externo: el envío de correo, a la espera de que Brevo active la cuenta (§7). Las secciones del documento (§1…§11) y las fases del trabajo
(0…9) son numeraciones distintas: por ejemplo, §4 describe el incidente de GitHub y la Fase 4 son las dependencias.

| Fase | Contenido | Estado |
|---|---|---|
| 0 | Preservar y diagnosticar Git | Diagnóstico hecho; la recuperación, en la 6 |
| 1 | Despliegue y compatibilidad | Completada |
| 2 | Tests y validación de contraseñas | Completada |
| 3 | Seguridad: pagos, autenticación, configuración, CSP (B3) | Completada (2026-12-09) |
| 4 | Dependencias: 4a backend, 4b frontend, 4c `django-cloudinary-storage` | Completada (2026-12-10) |
| 5 | Stripe: `charges`, reembolsos, mantenimiento periódico (la reserva de stock, descartada) | Completada (2026-12-11) |
| 6 | Recuperación del historial de Git | Completada (2026-12-11) |
| 7 | Calidad y mantenibilidad (TS/ESLint, tests de frontend, logging, carga diferida del admin) | Completada (2026-12-11) |
| 8 | Frontend: verificación en el navegador (tienda y admin), rediseño profesional con un sistema de diseño propio y tema claro/oscuro sincronizado; validación integral | Completada (2026-12-13) |
| 9 | Publicación y limpieza del repositorio de GitHub comprometido (§4) | Completada (2026-12-15) |

Mapa: §1 resumen · §2 estado detallado · §3 hallazgos · §4 incidente de GitHub · §5 decisiones · §6 hoja de ruta ·
§7 riesgos vigentes · §8 pruebas · §9 commits · §10 lecciones.

## 1. Resumen

- **Qué se hizo:** una auditoría completa (código, dependencias, Git, despliegue) y una remediación por fases,
  cada tarea en su propio commit con pruebas. El 2026-12-13 se borró el repositorio comprometido, se creó
  `BlackSerge/VetShop` con solo `main` y el tag `v1.0.0`, y se desplegó en Render (API) y Vercel (frontend).
- **Corregido:** despliegue y compatibilidad (Fase 1), tests y contraseñas (Fase 2), congelación operativa para
  desplegar sin pagos en vuelo, y el núcleo de pagos: IDOR del pago (V1), importe pagado frente al pedido (V2),
  PaymentIntents idempotentes, pagos tardíos y múltiples, inventario atómico en pagos, correo por Outbox,
  administración de pagos fuera de la transacción del admin y fusión atómica del carrito.
  Autenticación y configuración (Fase 3): límites de peticiones, JWT con blacklist, permisos de cuentas, secretos y HSTS
  en producción, login y perfil endurecidos y entradas validadas.
- **Después:** dependencias (Fase 4), Stripe y reembolsos (Fase 5), recuperación del historial Git (Fase 6), calidad
  (Fase 7) y verificación y rediseño del frontend (Fase 8), todas completadas. **Pendiente:** cerrar la Fase 9 con las
  comprobaciones de producción (§6) y el barrido de A-03, aplazado. **Hecho el 2026-12-15**, salvo el barrido de A-03 (sigue aplazado) y el correo (§7).
- **Incidente:** el repositorio público de GitHub fue comprometido (§4). La copia local está limpia y el propietario
  confirmó la rotación de secretos y la revisión de cuentas (2026-12-03). El repositorio remoto se borró y se creó de
  nuevo limpio el 2026-12-13 (§4.2).
- **Entorno local (2026-12-09):** la aplicación corre en local con Docker (PostgreSQL 18 desechable, API en `dev`, Stripe CLI
  para el webhook) y el backend está verificado con Stripe en modo test (§8.1). Falta confirmar el pago desde la interfaz
  de React (pago completo de 115,00 USD con webhook entregado por el CLI, pedido `PAID` y stock descontado).
- **Riesgo global actual: bajo.** Producción comprobada el 2026-12-15 (pago con webhook, mantenimiento,
  `TRUSTED_PROXY_COUNT`); el correo está bloqueado por el proveedor, no por el código (§7).

## 2. Estado de las tareas

| Tarea | Objetivo | Estado | Commit |
|---|---|---|---|
| Fase 0 | Preservar y diagnosticar Git | Completada con la Fase 6 | — |
| Fase 1 | Despliegue y compatibilidad | Completada | `645a039`, `f7eaf55`, `55288b2` |
| Fase 2 | Tests y validación de contraseñas | Completada | `8f231d8`, `e13526e`, `03eebac` |
| Fase 3 · B0 | Congelación de operaciones | Completada | `a0e5e82`, `644a47a` |
| Fase 3 · Etapa 1 | Núcleo de pagos (V1, V2) | Implementada; sus reservas son A-01…A-10 | `d5345aa` |
| A-09 | Pruebas deterministas de carreras | Completada | `a21b12c` |
| A-10 | Fusión del carrito del login atómica | Completada | `b29220c` |
| A-01 | Correo de pedido por Outbox | Completada | `7488623` |
| A-02 | Acciones del admin fuera de la transacción | Completada | `fb5cc99`, `356e333` |
| A-04 | `CREATING` sin llamadas no se retoma obsoleto | Completada | `b9f3a41` |
| A-03 | `PENDING` inviable deja de ser cobrable | Completada la corrección en `_plan`; el barrido tras escrituras del carrito, aplazado | ver `git log --grep=A-03` |
| A-07 | Campos de resolución coherentes | Completada | ver `git log --grep=A-07` |
| A-08 | Código muerto y `discover_and_cancel` | Completada | ver `git log --grep=A-08` |
| A-06 | Duración acotada de la reconciliación | Completada | ver `git log --grep=A-06` |
| A-05 | Escrituras de stock sin descuentos perdidos | Completada (backend y panel) | ver `git log --grep=A-05` |
| V11, V12 | `user_id` inválido y orden del middleware | Completadas | ver `git log --grep=V11`, `--grep=V12` |
| V9, V10 | HSTS progresivo y permiso por defecto `IsAuthenticated` | Completadas | ver `git log --grep=V9`, `--grep=V10` |
| V3 | Solo un superusuario gestiona cuentas privilegiadas | Completada | ver `git log --grep=V3` |
| V4 | Límites de peticiones con caché compartida | Completada; antes de desplegar hay que fijar `TRUSTED_PROXY_COUNT` (§6) | ver `git log --grep=V4` |
| V6 | Refresh tokens invalidados al rotar y al cerrar sesión | Completada (backend y panel) | ver `git log --grep=V6` |
| V5, V7 | Secretos obligatorios en producción y login/registro | Completadas | ver `git log --grep=V5`, `--grep=V7` |
| V8, P8 | Contraseña actual para cambiar el email y borrar la cuenta | Completadas | ver `git log --grep=V8`, `--grep=P8` |
| P1–P6 | IP, logging, restablecimiento, carrito, imágenes, cuentas | Completadas | ver `git log --grep=P1`… `--grep=P6` |
| Entorno local | Pnpm como único gestor, semilla de 12 productos con imágenes locales, correo de desarrollo legible, plantillas `.env` por proyecto y guía local | Completada | `3509dd9`, `81b9fb5`, `0164f92`, `b6d8f35`, `67c6192`, `0667476`, `b9134a8` |
| B3 | Cabeceras de seguridad y CSP en `vercel.json`; fuera el catálogo inventado del frontend | Completada (la prueba definitiva, en Vercel, queda para la Fase 9) | `57eda85`, `456f3ac`, `6827426` |
| 4a | Dependencias del backend con avisos de seguridad (§3.5) | Completada: `pip-audit` sin avisos en producción ni en desarrollo | ver `git log --grep=4a` |
| 4b | Dependencias del frontend con avisos de seguridad (§3.5) | Completada: `pnpm audit` sin avisos | ver `git log --grep=4b` |
| 4c | Retirar `django-cloudinary-storage` (abandonado) y sus apaños de `collectstatic` | Completada | ver `git log --grep=4c` |
| 5a | Dirección del pedido sin `charges` (API actual de Stripe) | Completada | ver `git log --grep=5a` |
| 5b | Reembolso desde el admin para cobros sin pedido | Completada | ver `git log --grep=5b` |
| 5c | Comando de mantenimiento periódico (`run_maintenance`) | Completada; programarlo en Render es tarea del despliegue (§6) | ver `git log --grep=5c` |
| 5e | Disparo gratuito del mantenimiento: endpoint con token propio y workflow horario de GitHub Actions | Completada; el workflow se activa al publicar (Fase 9) | ver `git log --grep=5e` |
| 5d | Reserva de stock | Descartada: desproporcionada para el alcance; el caso se resuelve con el reembolso de la 5b (§7) | — |
| Fase 6 | Recuperar la historia anterior a 2026-04 en `main`, limpia de secretos | Completada (2026-12-11), §4.3 | reescritura (sin commit propio) |
| 7a, 7b | Comprobación de tipos (`tsc --noEmit` antes de `vite build`) y ESLint con `typescript-eslint` para `.ts`/`.tsx`, sin `any` | Completada: 0 errores de `tsc`, lint limpio. Salieron a la luz y se corrigieron 9 bugs (import de `LoadingSpinner` en `PrivateRoute`, tema y `class` en el restablecimiento de contraseña, valoración y precio tachado de la tarjeta, descripción corta del detalle, campos muertos del checkout, `clearCart` silencioso, fila de usuarios del admin, tipos de ventas por categoría) y, en la prueba en el navegador, 3 más: booleanos del admin siempre «No» (regresión de la 7b, con test), precios «$$» en las tarjetas y la imagen del detalle invisible si estaba en caché | ver `git log --grep=7a` |
| 7c | Tests de frontend (Vitest + Testing Library) de lo que más importa: refresco único del token y logout, store del carrito, `expected_stock` del formulario de producto y tabla del admin | Completada: 12 tests; las mutaciones (sin refresco único, sin `expected_stock`, booleano evaluado sobre el valor equivocado) los hacen fallar | ver `git log --grep=7c` |
| 7d | Las variantes `dark:` siguen el tema elegido en la app (`@custom-variant dark` sobre la clase `.dark`) y no el del sistema; fuera `allowedHosts: true` del servidor de desarrollo y el `tailwind.config.js` que Tailwind 4 ya no leía | Completada; la transición desigual entre elementos al cambiar de tema es estructural (293 condicionales `isDark ?`) y se resuelve en la Fase 8 | ver `git log --grep=7d` |
| 7e · P2 | Logging de los errores inesperados del backend: los `except Exception` que devolvían 500 sin rastro registran la traza con `logger.exception`, cada app tiene su logger en `LOGGING` y el error de subida de imágenes ya no reenvía al cliente el mensaje interno (p. ej. de Cloudinary) | Completada | ver `git log --grep=P2` |
| 7e · I2 | Las ediciones de cuentas de clientes por el staff quedan en el registro de actividad (`ADMIN_UPDATE`), con el administrador y los nombres de los campos, nunca sus valores | Completada | ver `git log --grep=I2` |
| 7f | El panel de administración (con `recharts`) se descarga aparte, solo al entrar en él (`React.lazy`) | Completada: el bundle principal baja de 1056 kB a 660 kB; el del admin, 421 kB | ver `git log --grep=7f` |
| 8a | Rediseño de la tienda y del panel con un sistema de diseño propio («Lámina de consulta», `DESIGN.md`): tokens de color claro/oscuro, cambio de tema en un solo fundido (View Transitions), fuente Archivo servida desde el propio sitio, láminas de color por categoría e ilustraciones de ejemplo nuevas, accesibilidad (labels, `aria`, `lang="es"`), sin afirmaciones inventadas; WhatsApp solo ante incidencias y sin número fijo en el código; fuera `AdminDashboardPage` (sin uso) y `canvas-confetti` | Completada (2026-12-13): `tsc`, ESLint, 12 tests y build correctos; verificado en el navegador en escritorio, oscuro y móvil (390 px). Arreglados en el camino: columna «Activo» de productos, nombre en el modal de borrado, gráfico de ingresos vacío con un solo día y desbordes horizontales del admin en móvil. Pendiente: comprobar la fuente en el navegador | ver `git log --grep=8a` |
| 8b | Cifras del panel: los ingresos de «Más vendidos» y «Ventas por categoría» sumaban el precio unitario sin multiplicar por la cantidad; la tendencia sin periodo anterior era un «+100 %» ficticio (ahora `null`) y la de pedidos contaba también los no pagados | Completada (2026-12-13) con pruebas de regresión (`pedidos/test_dashboard_selectors.py`) | ver `git log --grep=8b` |
| 8c | Ficha de usuario del admin editable (nombre, email, VIP; activo y staff solo con permiso) y acciones según permisos: el staff no actúa sobre cuentas de staff, solo un superusuario da o quita el staff y nadie se borra, se desactiva ni se quita el staff a sí mismo desde el panel (comprobado también en el backend); la API indica `is_superuser` (solo lectura) | Completada (2026-12-13) con pruebas de backend y de frontend; verificado en el navegador | ver `git log --grep=8c` |
| 8d | Redirecciones con rutas de tipo hash en una app con rutas normales: la sesión caducada enviaba a `/#/login` (mostraba la portada) y la vuelta de Stripe tras 3D Secure a `/#/success` (el cliente no veía la confirmación) | Completada (2026-12-13) | ver `git log --grep=8d` |
| 8e | Estilo «Lámina viva» elegido por el propietario entre tres propuestas: categorías en colores saturados con degradado, icono y su nombre (sin «Lámina NN»), papel más luminoso, esquinas más redondeadas, subrayado amarillo en el titular y etiqueta «Destacado» amarilla; ilustraciones de ejemplo y `DESIGN.md` actualizados | Completada (2026-12-13): `tsc`, ESLint, 15 tests y build correctos; verificado en el navegador en claro y oscuro | ver `git log --grep=8e` |
| 8f | Barrido de bugs en el navegador (2026-12-13): un precio de oferta igual o mayor que el precio se aceptaba y la tienda cobraba la «oferta» (más que el precio anunciado); ahora el backend lo rechaza al crear y al editar | Completada con pruebas (`productos/test_offer_price.py`) | ver `git log --grep=8f` |
| 8g | Detalles del barrido en el navegador: un solo botón de borrar en los buscadores, errores de la API con el nombre del campo en español, `/register` con sesión iniciada lleva al inicio, el carrito indica líneas y unidades, modales de quitar y vaciar con textos claros, la paginación vuelve arriba, rol «Superusuario» en el perfil, título de pestaña en cada página del panel y 404 en rutas desconocidas del panel | Completada (2026-12-13), con tests de `getErrorMessage` | ver `git log --grep=8g` |
| 8h | Borrar un producto ya vendido borraba sus líneas de pedido (`OrderItem.product` con `on_delete=CASCADE`): el pedido conservaba el total pero perdía qué se compró. Ahora `PROTECT` (migración `pedidos.0006`, sin cambios en las tablas) y el panel responde 409 con «desactívalo en lugar de borrarlo» | Completada (2026-12-13), aprobada por el propietario, con pruebas; verificada en el navegador. Al desplegar: aplicar la migración (Fase 9) | ver `git log --grep=8h` |
| 8i | Flujos de cuenta probados en el navegador (registro, fusión del carrito de invitado, login y logout, cambio de contraseña, pago con 3D Secure): el login fallido recargaba la página y borraba el usuario escrito; el checkout no rellenaba el email de la cuenta; el aria del carrito decía «1 productos» | Completada (2026-12-13) | ver `git log --grep=8i` |
| 8j | Pagos de prueba sin pedido en local: el webhook respondía 400 sin decir por qué. Causas del entorno, no del código: el contenedor del API tenía `STRIPE_WEBHOOK_SECRET` fijado como variable propia (con prioridad sobre el `.env`) y el reloj del equipo iba una hora adelantado, así que la firma de Stripe quedaba fuera de la tolerancia de 300 s. El secreto del listener no cambia al reiniciarlo (comprobado por huella). Ahora el rechazo queda en el log con su motivo, sin cuerpo ni cabecera de firma | Completada (2026-12-13) con pruebas (`pedidos/test_webhook_rejections.py`); los dos pagos de prueba pendientes crearon sus pedidos al reenviar los eventos, sin duplicados | ver `git log --grep=8j` |
| 8k | Borrar una cuenta (el cliente desde su perfil o el admin) borraba en cascada sus pedidos e intentos de pago, incluido un pago cobrado cuyo webhook aún no había llegado. Decisión del propietario: anonimizar. `UserService.anonymize_account` desactiva la cuenta, cambia usuario y email por `borrado-<id>`, vacía nombre y apellidos, quita staff, superusuario y VIP, invalida la contraseña y las sesiones, y borra carrito, reseñas e historial de actividad (guarda IPs); pedidos e intentos se conservan con sus datos de envío como registro de la venta. `Order.user`, `PaymentAttempt.user` y `PaymentIncident.user` pasan a `PROTECT` (migración `pedidos.0007`, sin cambios en las tablas). Textos del perfil y del panel actualizados | Completada (2026-12-13) con pruebas y mutaciones (`usuarios/test/test_account_anonymization.py`); verificada en el navegador (cuenta de prueba `qa_fase8` anonimizada, su pedido se conserva). Al desplegar: aplicar la migración (Fase 9) | ver `git log --grep=8k` |
| 8l | Vuelve el carrusel de destacados que se perdió en el rediseño (8a): cinta que avanza sola con los productos destacados y se para con el ratón, el foco o un botón de pausa; con «reducir movimiento» queda una fila que se desliza a mano, y la copia que cierra el bucle no la recorren el teclado ni los lectores de pantalla | Completada (2026-12-13), pedida por el propietario antes de la Fase 9; verificada en el navegador en escritorio y móvil (390 px) | ver `git log --grep=8l` |
| 9a | Preparación local de la publicación: nota en el README sobre Conventional Commits desde `v1.0.0` (los 99 commits posteriores la cumplen), gitleaks sobre la historia de `main` (solo los 3 falsos positivos conocidos: contraseñas ficticias de tests y un marcador de token en un documento antiguo), las firmas del incidente (`workers.dev`, `toJSON(secrets)`) solo aparecen en la documentación que lo describe, un único autor, y tag `v1.0.0` sobre `e5aec30`. Decisión del propietario (2026-12-13): borrar el repositorio de GitHub y crearlo de nuevo, y publicar solo `main` y `v1.0.0` | Completada (2026-12-13) | ver `git log --grep=9a` |
| 9b | Primer despliegue en Vercel. La CSP de `vercel.json` se cambió a `https://vetshop.onrender.com` porque el navegador bloqueaba las llamadas a ese dominio, pero era un error: ese dominio salía de una `VITE_API_BASE_URL` mal puesta y el servicio real es `https://vetshop-api.onrender.com` (lo corrige 9d). En Vercel, el comando de instalación heredado del proyecto anterior (`npm install --legacy-peer-deps`) no instalaba `@testing-library/dom` y rompía `tsc`; el propietario lo cambió a pnpm con el lockfile | Completada (2026-12-13) | ver `git log --grep=9b` |
| 9c | El dominio del frontend estaba escrito a mano en `CORS_ALLOWED_ORIGINS` y `CSRF_TRUSTED_ORIGINS` de `prod.py`, repetido respecto a `FRONTEND_URL`. Ahora ambos salen de `FRONTEND_URL`, que en producción debe ser un origen `https://` sin ruta ni `/` final (así los enlaces de recuperación tampoco quedan con `//`). La CSP de `vercel.json` mantiene el dominio de la API escrito: Vercel no admite variables en ese archivo y una CSP debe ser explícita. No se admiten las URLs de cada despliegue de Vercel ni comodines `*.vercel.app` | Completada (2026-12-13), aprobada por el propietario, con pruebas y mutaciones (`tests/test_prod_settings.py`) | ver `git log --grep=9c` |
| 9d | Corrección de 9b: la CSP de `vercel.json` vuelve a permitir `connect-src` hacia `https://vetshop-api.onrender.com`, la URL real de la API (comprobada en el log de despliegue de Render y con `GET /api/productos/categorias/`, que responde 200). Causa del error: se dedujo el dominio de un mensaje del navegador sin comprobarlo en Render. En Vercel, `VITE_API_BASE_URL` debe ser `https://vetshop-api.onrender.com/api` (con `https://` y terminada en `/api`): sin `/api` las rutas dan 404 y sin `https://` el navegador pide a la propia web y recibe su HTML | Completada (2026-12-14) | ver `git log --grep=9d` |
| 9e | Documentación final: README principal reescrito (demo en vivo, capturas nuevas de la tienda, el panel y el móvil en `docs/screenshots/`, funcionalidades, aspectos técnicos, arquitectura y puesta en marcha), guía de producción `docs/DESPLIEGUE.md` con los problemas encontrados en el primer despliegue, archivo `LICENSE` (MIT, ya anunciada en el README), y READMEs del backend y del frontend al día (Swagger ya publicado, SMTP en el plan gratuito de Render, mantenimiento, Vercel). Se retiran las capturas antiguas (`docs/*.PNG`) | Completada (2026-12-14) | ver `git log --grep=9e` |
| 9f | El workflow de mantenimiento fallaba con `curl: (3) URL rejected: Malformed input to a URL function` aunque `MAINTENANCE_URL` parecía correcta. Ahora quita espacios y saltos de línea de la variable y del token, comprueba que la URL tenga la forma `https://<servicio>/api/ops/maintenance/` y, si no, muestra en el log lo recibido (la URL no es secreta; el token nunca se muestra) | Completada (2026-12-15); simulado el paso con valores correctos, con salto de línea final, con `MAINTENANCE_URL=` delante y con comillas | ver `git log --grep=9f` |
| 9g | Comprobaciones de producción y cierre. **Webhook:** el endpoint de Stripe apuntaba a otra URL (404 sin rastro en Render), así que cada pedido solo se creaba al empezar la compra siguiente (la protección de pagos tardíos respondía 409 y recuperaba el pago); corregido a `https://vetshop-api.onrender.com/api/pedidos/webhook/` y comprobado con 200 en Stripe. **`TRUSTED_PROXY_COUNT` = 3**, medido con el formato de log de Gunicorn: la cadena es `<falsa>, <cliente>, <Cloudflare>, <balanceador de Render>`. **Mantenimiento:** el workflow termina en verde (tras 9f y quitar un espacio final del token en Render). **Correo:** Brevo rechazó sucesivamente la IP de Render (`525 Unauthorized IP`, autorizada), el remitente y por último la cuenta (`502 Your SMTP account is not yet activated`); pendiente de que Brevo la active. Versión `2.0.0` en `backend/release.py`, el esquema OpenAPI y `package.json`; `CHANGELOG.md` nuevo | Completada (2026-12-15), salvo el correo | ver `git log --grep=9g` |
| 9h | Repositorio: CI en GitHub Actions (pytest del backend con SQLite; lint, Vitest y build del frontend) en cada push y pull request a `main`, con permisos de solo lectura y sin secretos; Dependabot semanal (pip, npm) y mensual (Actions); `SECURITY.md` con el reporte privado de GitHub; insignias de CI y licencia en el README | Completada (2026-12-15); lint, Vitest (18) y build verificados en local; el CI se comprueba en el primer push | ver `git log --grep=9h` |
| 9i | El primer CI falló en el build del frontend: `tsconfig.json(20,5): error TS5101: Option 'baseUrl' is deprecated` (en GitHub, `tsc` lo trató como TypeScript 6). Con `moduleResolution: bundler`, `paths` se resuelve respecto al `tsconfig.json` sin `baseUrl`, así que se elimina la opción en lugar de silenciar el aviso | Completada (2026-12-15); build, lint y Vitest (18) correctos en local con TypeScript 5.9.3; pendiente de confirmar en el CI | ver `git log --grep=9i` |
| Fase 9 | Publicación: recrear el repositorio, subir `main` y `v1.0.0`, reconectar Render y Vercel, desplegar y comprobar | Completada (2026-12-15) | — |

**Fase 3 cerrada por el propietario el 2026-12-09**, tras la prueba local de extremo a extremo (§8.1). El barrido de A-03
queda aplazado (no hay presupuesto de tiempo que lo justifique). B3 (cabeceras de seguridad y CSP) se completó el
2026-12-10; la siguiente es la Fase 4.

## 3. Hallazgos

### 3.1. Auditoría de seguridad (2026-11-23)

| # | Hallazgo | Sev. | Estado |
|---|---|---|---|
| V1 | IDOR: PaymentIntent con el carrito de otro usuario | Alta | **Corregido** (`d5345aa`) |
| V2 | Lo pagado no se compara con el pedido | Alta | **Corregido** (`d5345aa`) |
| V3 | Escalada staff → superusuario (`UserAdminRetrieveUpdateDestroyAPIView`, `IsAdminUser`) | Media/Alta | Corregido (staff gestiona solo clientes; `is_staff` solo lo cambia un superusuario) |
| V4 | Sin límites de peticiones (`DEFAULT_THROTTLE_RATES` comentado) | Alta | Corregido (límites por IP y por usuario; el webhook está exento) |
| V5 | Secretos ficticios por defecto en producción (`SECRET_KEY`, Stripe) | Alta | Corregido (producción no arranca sin secretos válidos) |
| V6 | Logout sin efecto: falta `token_blacklist` | Media | Corregido (blacklist activa; el logout invalida el refresh propio) |
| V7 | Login defectuoso: doble autenticación, `LOGIN` duplicado, `print()` | Media | Corregido (también `REGISTRATION` duplicado) |
| V8 | Cambio de email sin pedir la contraseña | Media-baja | Corregido (contraseña actual obligatoria al cambiar el email) |
| V9 | HSTS desactivado | Media | Corregido (empieza en 3600 s, sin `includeSubDomains` ni `preload`; `HSTS_SECONDS` lo sube) |
| V10 | Permiso por defecto `AllowAny` | Media | Corregido (`IsAuthenticated`; una prueba fija la lista de rutas públicas) |
| V11 | 500 con un `user_id` no numérico | Baja | Corregido (400; el filtro `status` ya no ignora a `user_id`) |
| V12 | WhiteNoise antes de `SecurityMiddleware` | Baja | Corregido (CORS → Security → WhiteNoise → Common) |

| # | Debilidad | Estado |
|---|---|---|
| P1 | IP registrada desde `X-Forwarded-For` sin criterio de proxies | Corregido (mismo criterio que los límites de peticiones) |
| P2 | `except Exception` sin rastro, `LOGGING = {}` | Corregido (login y restablecimiento en la Fase 3; el resto en la 7e) |
| P3 | El restablecimiento de contraseña revela qué cuentas existen | Corregido (respuesta genérica; el tiempo de respuesta aún puede diferir) |
| P4 | Usuario autenticado sin carrito recibe un carrito anónimo | Corregido |
| P5 | Imágenes del admin sin validación de tipo y tamaño | Corregido (JPG, PNG, WebP o GIF de hasta 5 MB) |
| P6 | Usuarios creados por la API admin con contraseña `''` | Corregido (contraseña no usable) |
| P7 | Error de Stripe devuelto con 403 | Corregido en pagos (`d5345aa`) |
| P8 | Borrado de cuenta sin confirmar la contraseña | Corregido |

### 3.2. Revisión del núcleo de pagos (2026-11-26, sobre `d5345aa`)

Sin defectos críticos. Cada uno se reprodujo con una sonda.

| # | Defecto | Estado |
|---|---|---|
| A-01 | Correo duplicado en cada reentrega del webhook | Corregido (`7488623`) |
| A-02 | Acciones del admin llamaban a Stripe dentro de la transacción del admin | Corregido (`fb5cc99`) |
| A-03 | Un `PENDING` sigue cobrable si el carrito se vacía o baja el stock | Corregido al pedir pago; barrido aplazado |
| A-04 | Un `CREATING` se retomaba con una instantánea de cualquier antigüedad | Corregido (`b9f3a41`) |
| A-05 | El inventario solo es atómico en pagos; un `PATCH` del panel pisa un descuento concurrente | Corregido (concurrencia optimista con `expected_stock`) |
| A-06 | Una reconciliación hace hasta 10 llamadas `list` por petición (supera los 30 s de Gunicorn) | Corregido (2 páginas como máximo) |
| A-07 | Campos de resolución obsoletos tras el cobro tardío de un `ABANDONED` | Corregido |
| A-08 | Código muerto: rama inalcanzable de `_supersede_siblings`, `discover_and_cancel` incompleto, excepciones sin uso | Corregido |
| A-09 | Pruebas con aserciones de rango y carreras no deterministas | Corregido (`a21b12c`) |
| A-10 | El merge del carrito al iniciar sesión escribía sin transacción ni bloqueo | Corregido (`b29220c`) |

Riesgos plausibles sin demostrar: **R-01** el peor caso de `create-payment-intent` puede superar los 30 s de
Gunicorn (lo acota A-06); **R-02** el pooler de Neon (PgBouncer en modo transacción) rompería los cerrojos
consultivos de sesión de la congelación; **R-03** un `cartId` obsoleto en el frontend da 404; **R-04**
`PaymentAttempt.user` es `CASCADE`: borrar la cuenta destruiría la evidencia de un cobro sin resolver; **R-05**
cambiar los parámetros de `create` entre despliegues daría `IdempotencyError` hasta 23 h; **R-06**
`OrderItem.product` es `CASCADE` (preexistente).

### 3.3. Revisión de seguridad de la Fase 3 (2026-12-03)

Auditoría estática de autenticación, permisos y configuración tras V1–V12 y P1–P8. Sin hallazgos críticos ni altos;
confirma resueltos V3–V12, P1, P3–P6 y P8.

| # | Hallazgo | Sev. | Estado |
|---|---|---|---|
| M1 | Cambiar o restablecer la contraseña no cerraba las sesiones; cada rotación renueva la caducidad del refresh | Media | Corregido: se ponen en la blacklist todos los refresh del usuario |
| M2 | `?ordering=` del catálogo sin lista blanca: oráculo de datos de otros usuarios (`reviews__user__email`) y 500 con campos inválidos | Media | Corregido: lista blanca |
| M3 | `/admin/` de Django sin límite de intentos | Media | Mitigado: ruta propia obligatoria en producción (`ADMIN_URL`) |
| B1 | `username` editable desde el perfil y sin validadores del modelo en el registro | Baja | Corregido |
| B2 | El perfil permitía probar la contraseña actual 1000 veces por hora | Baja | Corregido: comparte el límite del cambio de contraseña |
| B3 | Frontend sin CSP ni cabeceras de seguridad | Baja | Corregido: CSP, `nosniff`, referrer, `X-Frame-Options` y `Permissions-Policy` en `vercel.json`. `connect-src` fija `https://vetshop-api.onrender.com` (cambiar si cambia el servicio); permite `*.js.stripe.com` y `worker-src blob:`, que Stripe.js necesita (comprobado en el navegador con el build servido con esas cabeceras, sin avisos de CSP) y `style-src` conserva `'unsafe-inline'` por los estilos en línea de React y framer-motion |
| B6 | Un `X-Cart-Session` sin carrito (carrito anónimo fusionado al iniciar sesión o base recreada) hacía fallar con 500 el alta en el carrito | Media | Corregido: se crea un carrito nuevo y se devuelve la clave nueva |
| B7 | `DELETE /carrito/cart/` con el carrito vacío respondía 400: tras un pago el webhook ya lo vacía, la página de éxito lo vaciaba otra vez y la interfaz seguía mostrando los productos pagados | Baja | Corregido: vaciar es idempotente (200 con el carrito vacío). Cambio de respuesta acotado al caso del carrito vacío |
| B5 | Si el backend no respondía, el frontend inventaba productos, categorías y marcas (también en producción) | Media | Corregido: solo muestra el error de conexión |
| B4 | `FRONTEND_URL` no obligatoria en producción | Baja | Corregido: obligatoria y `https://` |
| I1 | La confirmación del restablecimiento distingue uid inexistente de token inválido; el token dura 3 días | Info | Aceptado (los ids son secuenciales) |
| I2 | Las ediciones de clientes por el staff no quedan en el registro de actividad | Info | Corregido (7e) |
| I3 | Un login fallido disparaba un refresco y repetía el intento; con varias pestañas cada una refresca por su cuenta | Info | Corregido lo primero; lo segundo, aceptado |
| I6 | `.env.*` (plantillas) entraba en la imagen Docker | Info | Corregido en `.dockerignore` (también `*.pem` y `*.key`) |

### 3.4. Otros hallazgos (Fases 0–2)

Corregidos: tests rotos y BD de test sin aislar, validadores de contraseña ausentes, webhook que devolvía 200
aunque fallara el pedido, idempotencia débil e importe sin comparar.
Corregido en la 5a: `extract_shipping_from_payment_intent` usaba `payment_intent["charges"]`, ausente en las versiones
actuales de la API de Stripe; ahora usa `latest_charge` (expandido al recuperar el PaymentIntent; en el webhook es un
id y el respaldo no aplica), conserva la forma antigua y registra un aviso si no hay ninguna dirección.
Abiertos: `@extend_schema` duplicado en el webhook; carrito anónimo
identificado solo por el UUID de `X-Cart-Session` (riesgo bajo si es imprevisible); `CORS_ALLOW_CREDENTIALS=True`
innecesario y dominio de Vercel fijo en `prod.py`; teléfono personal como valor por defecto de
`VITE_WHATSAPP_PHONE`; `BrowserRouter` con redirecciones de hash (`/#/success`, `/#/login`); JWT en
`localStorage`; contenedor ejecutado como root; `asgi.py` apunta a un paquete vacío; `/api/docs/` y `/api/schema/`
públicos (decisión: mantenerlos).
Dependencias: ver §3.5 (auditoría del 2026-12-10, que sustituye a la del 2026-11-23).

### 3.5. Auditoría de dependencias (2026-12-10, Fase 4)

Herramientas: `pip-audit` sobre `requirements.txt` (versiones fijadas, en un contenedor desechable) y `pnpm audit`
sobre `pnpm-lock.yaml`.

Backend (33 avisos distintos en 5 paquetes):

| Paquete | Versión | Corregido en | Alcance |
|---|---|---|---|
| Django | 6.0.3 | 6.0.8 (se usa 6.0.11) | ~20 avisos: caché, cabeceras, correo, validadores, admin |
| djangorestframework | 3.16.1 | 3.18.2 (se usa 3.18.3) | Límite de subida, negociación de contenido, `AdminRenderer` |
| PyJWT | 2.12.1 | 2.15.0 (se usa 2.15.1) | Sobre todo `PyJWKClient` (no se usa); también `decode` y HMAC |
| sqlparse | 0.5.5 | 0.6.0 (se usa 0.6.1) | ReDoS y DoS al formatear SQL |
| idna | 3.11 | 3.15 (se usa 3.21) | DoS en la validación de dominios |

Corrección (4a): versiones fijadas de arriba, más `Pygments` 2.20.0 y `pytest` 9.0.3 en `requirements-dev.txt`. DRF 3.17–3.18
retira coreapi y cambia el formato de errores de `many=True`, que el proyecto no usa para escritura. Verificado:
SQLite 655 passed (también con `DJANGO_SETTINGS_MODULE=prod`), PostgreSQL 18 89 passed en 3 rondas, `check`,
`makemigrations --check` y esquema OpenAPI idéntico al anterior; la API local arranca con las versiones nuevas.

`django-cloudinary-storage` 0.3.0 no tiene avisos pero no publica versiones desde 2020-08-23 (abandonado). Retirado en
la 4c: las imágenes usan `CloudinaryField` de la librería `cloudinary` (mantenida), que sube directamente a Cloudinary;
el almacenamiento por defecto no lo usaba ningún modelo y el paquete solo sustituía `collectstatic`, lo que obligaba a
mantener `STATICFILES_STORAGE` en `prod.py` y `--upload-unhashed-files` en el `Dockerfile`. Ahora `collectstatic` es el
estándar de Django, `STORAGES['default']` es `FileSystemStorage` y `dev.py` llama a `cloudinary.config()` (antes lo
hacía la app retirada). Verificado: SQLite 655 passed (también con `prod`), PostgreSQL 89 passed, `collectstatic` real
con `backend.settings.prod` y variables ficticias sin red (167 archivos, 483 con hash, manifiesto de WhiteNoise) y
`check --deploy` sin errores (solo los avisos de HSTS progresivo y de drf-spectacular ya conocidos). La subida real a
Cloudinary se comprobará en producción (Fase 9).

Frontend: 139 avisos (3 críticos, 77 altos). Llegan al navegador `axios` 1.13.2 (corregido en ≥1.20.0) y
`react-router-dom` 7.9.4 (≥7.18.5). El resto son de desarrollo o compilación y no se envían al usuario: `vite`,
`rollup`, `postcss`, `tar` (vía `@tailwindcss/oxide`), `eslint` y sus dependencias, `vitest` (crítico solo con su
servidor UI abierto), `jsdom`/`ws`, `browserslist`, `nanoid` y `cross-spawn` (críticos solo en Windows).

Corrección (4b): `pnpm update` dentro de la misma versión mayor de los paquetes directos afectados (`axios` 1.22.0,
`react-router-dom` 7.18.7, `vite` 7.3.8, `vitest` 4.1.12, `tailwindcss` y `@tailwindcss/vite` 4.3.5, `postcss`,
`autoprefixer`, `eslint` 9.39.5, `jsdom`, `@vitejs/plugin-react`) y `pnpm update --depth Infinity` de las
dependencias transitivas que seguían fijadas en el lockfile (`brace-expansion`, `cross-spawn`, `flatted`, `picomatch`,
`rollup`, `source-map-js`, `ws`, `yaml`, `browserslist`, `@humanfs/node`, `css-tree`). Sin `--force`, sin saltos de
versión mayor ni `overrides`. Verificado: `pnpm audit` y `pnpm peers check` limpios, `pnpm build` y `pnpm lint`
correctos (el lint no cubre `.ts`/`.tsx`, Fase 7) y prueba de compra en el navegador.

### 3.6. Auditoría del disparador de mantenimiento (2026-12-11, tarea 5e)

Auditoría estática del endpoint `api/ops/maintenance/` y del workflow. Sin hallazgos críticos ni altos; el token no
da acceso a datos y solo ejecuta pasos idempotentes.

| Id | Sev. | Hallazgo | Estado |
|---|---|---|---|
| M-1 | Media | El límite se contaba antes del token y por IP: tras el proxy de Render cualquiera podía agotar el cupo y bloquear la llamada legítima | Corregido: solo cuentan las llamadas con token válido, con un cupo global (12/h); un token incorrecto nunca da 429 |
| B-1 | Baja | El workflow escribía la respuesta del endpoint en un log potencialmente público | Corregido: solo se muestra el código HTTP; `--proto '=https'` |
| B-2 | Baja | El plazo de 10 s no se aplicaba durante la Outbox ni dentro de una reconciliación lenta (Gunicorn corta a los 30 s) | Mitigado: la Outbox solo arranca con 5 s de margen y procesa 2 correos por llamada; el resto lo cubren los reintentos y las concesiones de 2 minutos |
| I-1 | Info | El 404 no oculta que el endpoint existe | Documentado: la protección real es el token |
| I-5 | Info | Las ramas remotas comprometidas contienen workflows que vuelcan secretos | Pendiente: no crear el secreto `MAINTENANCE_TOKEN` en GitHub hasta limpiar el remoto (Fase 9) |

Pruebas: la suite de SQLite y la de PostgreSQL pasan; las mutaciones (cupo por IP, contar tokens incorrectos, sin
margen de la Outbox, sin plazo, sin longitud mínima, sin límite) las detecta alguna prueba. No verificado: la IP real que
llega a Render, la visibilidad de los logs de Actions y dos llamadas válidas simultáneas en PostgreSQL.

## 4. Incidente de GitHub

### 4.1. Hechos (confirmados el 2026-11-21 con la API pública de GitHub)

`BlackSerge/vetshop-fullstack` es público y contiene commits maliciosos publicados con la cuenta del propietario:

| Rama remota | Commit | Contenido |
|---|---|---|
| `main` (2026-11-13) | `031f724` | `.github/workflows/ci-loader.yml`: ejecuta `curl … \| sh` de un dominio `workers.dev` en cada push, con `id-token: write` |
| `ci-sync-*` (2026-10-17 → 22) | `ce270ea`, `4902665`, `b681857`, `9aeb564` | `sync-check.yml` vuelca `env` y `toJSON(secrets)` en base32 en logs públicos; además añaden JavaScript ofuscado a `tailwind.config.js` |
| `codex/analyze-…` (2026-04-02) | `06e5127` | Commit raíz único |

- La historia de `main` se sustituyó el 2026-04-02 por un commit raíz huérfano (`964b6c0`, push forzado). La
  historia anterior (60 commits) solo existe en local.
- La copia local está limpia (búsqueda de firmas en el árbol, `node_modules`, `venv` y todos los blobs locales).
- No se sabe quién hizo esos pushes ni si los workflows llegaron a ejecutarse.
- Secretos expuestos en el historial público: `.env_db` (Neon y BD local), la clave privada de mkcert y una
  contraseña de PostgreSQL local en versiones antiguas de `dev.py` y `SETUP_DEVELOPMENT.md`. Los workflows
  pudieron publicar además los secretos de los environments de GitHub.

### 4.2. Contención

| Acción | Estado |
|---|---|
| Copia local revisada y limpia | Confirmado |
| Sin operaciones remotas de Git durante la auditoría | Confirmado |
| Copia manual del proyecto hecha por el propietario | Sin verificar que se pueda restaurar |
| Rotar la contraseña de Neon | Confirmado por el propietario (2026-12-03) |
| Variables de Render y Vercel configuradas con las claves nuevas | Confirmado por el propietario (2026-12-03) |
| Confirmar que Render usa `SECRET_KEY` (no `DJANGO_SECRET_KEY`) y que Vercel coincide con CORS | Confirmado por el propietario (2026-12-03) |
| Desactivar GitHub Actions y revisar el Security log de la cuenta | Confirmado por el propietario (2026-12-03) |
| Revocar tokens, claves SSH y apps OAuth; cambiar contraseña y 2FA de GitHub | Confirmado por el propietario (2026-12-03) |
| Rotar `SECRET_KEY`, Stripe (secreta y webhook), Cloudinary, contraseña de aplicación de Gmail y los secretos de los environments de GitHub | Confirmado por el propietario (2026-12-03) |
| Regenerar la CA y el certificado de mkcert | Confirmado por el propietario (2026-12-03) |
| Revisar Render y Vercel por variables, deployments o integraciones ajenos | Confirmado por el propietario (2026-12-03) |
| Limpiar el repositorio remoto (ramas y workflows maliciosos, secretos del historial) | Hecho (2026-12-13): el propietario borró `BlackSerge/vetshop-fullstack` (sin forks) y creó `BlackSerge/VetShop`; solo se publicaron `main` y `v1.0.0`, comprobado con `git ls-remote` |

### 4.3. Restricciones

- Nunca integrar, hacer checkout, copiar ni ejecutar contenido de las ramas remotas comprometidas; si hace falta
  inspeccionarlas, en un mirror aislado y sin ejecutar nada.
- Ninguna operación remota sin autorización expresa.
- Antes de publicar: contención completa, rotación de secretos y limpieza del historial (`git filter-repo`) o
  repositorio nuevo.
- Recuperación del historial (Fase 6, 2026-12-11, autorizada por el propietario como única excepción a «no reescribir
  commits»): con `git filter-repo`, en un clon desechable, `964b6c0` («Initial commit») se colgó del último commit
  antiguo (`19fddfe`) y pasó a llamarse `refactor: restructure the project (v1.0.0)` (`e5aec30`). `main` tiene ahora
  139 commits en orden cronológico desde `4d1c81a` (2025-12-06). En la misma pasada:
  - se quitaron de toda la historia `.env_db`, los `.pem` de mkcert y `__pycache__`/`.pyc`;
  - se sustituyeron por `***REMOVED***` la contraseña de aplicación de Gmail, la API key de Cloudinary y la contraseña
    de PostgreSQL local de los archivos de configuración antiguos (`.env.example`, `.env.template`,
    `SETUP_DEVELOPMENT.md`; ya estaban rotadas);
  - los 14 commits con la identidad `Collaborative Board Dev Team` se reasignaron a BlackSerge: el reflog prueba que se
    crearon en este equipo (identidad heredada de otro proyecto) y no contienen firmas del incidente.

  Verificado: árbol final idéntico al anterior (`0f23482`), un solo autor y gitleaks sin hallazgos reales (3 falsos
  positivos: contraseñas ficticias de tests y un marcador `$TOKEN`). Los hashes de este documento se actualizaron; los
  posteriores a `964b6c0` cambiaron todos. Vuelta atrás: `refs/archivo/main-antes-fase6` (`0f23482`, historia anterior a
  la reescritura).
- **Las ramas `codex/analyze-project-architecture-and-context` y `archivo/historia-anterior` (`19fddfe`) y
  `refs/archivo/*` conservan la historia antigua sin limpiar: solo locales, nunca se publican.** `refs/archivo/stash-1`
  protege `stash@{1}`. El tag `v1.0.0` sobre `e5aec30` se crea en la Fase 9. Nunca recuperar los commits remotos
  maliciosos.

## 5. Decisiones de diseño

| Decisión | Motivo |
|---|---|
| Instantánea persistente del pedido (`PaymentAttempt` + líneas, firma SHA-256); el pedido sale solo de ella | El carrito puede cambiar tras iniciar el pago |
| Idempotencia con la clave `vetshop-attempt-<public_id>`; contador de llamadas confirmado antes de cada petición HTTP; sin `create` pasadas 23 h | Evitar PaymentIntents duplicados y saber si Stripe pudo recibir una llamada |
| Orden de bloqueos `Cart` → `PaymentAttempt` → `Producto`; ninguna llamada a Stripe con transacción o bloqueos abiertos | Evitar interbloqueos y bloqueos retenidos durante la red |
| Reconciliación solo por prueba positiva; `CANCELLED` solo con `canceled` confirmado por Stripe | Stripe no garantiza consistencia en el listado |
| `PAID_UNFULFILLED` e incidencias bloquean nuevos pagos; sin reembolsos automáticos (Fase 5) | No crear pedidos incorrectos y conservar la evidencia |
| Congelación en base de datos (`OFF`/`DRAINING`/`FROZEN`) con cerrojo consultivo y tickets | Desplegar sin pagos en vuelo y con instancias antiguas |
| Despliegue: backend nuevo primero, frontend después, con la congelación activa | El backend antiguo aceptaría escrituras de stock obsoletas |
| Correo por Outbox, al menos una vez | Un fallo SMTP no pierde el correo ni una reentrega lo duplica; un duplicado tras una caída es aceptable |
| Acciones del admin como vistas POST propias, sin hooks transaccionales | `ModelAdmin` envuelve todo POST en `transaction.atomic` |
| A-04: con `started == 0` el intento se descarta si cambió el carrito; con `started >= 1` se retoma con su clave y no se entrega el secreto sin volver a decidir | Con 0 llamadas descartar no puede producir un cobro; con ≥ 1 solo la misma clave evita un segundo PaymentIntent |
| A-03: en la rama `PENDING` de `_plan`, capturar `(PaymentFlowError, CartEmptyError, InsufficientStockError)` y cancelar el intento (`cart_not_viable`); el barrido tras escrituras del carrito queda aplazado | La corrección en `_plan` cierra el caso al volver a pagar con 5 líneas; el barrido añadiría una llamada a Stripe en las escrituras del carrito para reducir una ventana que sin reserva de stock no desaparece |
| V4: `DatabaseCache` sin Redis, sin límite por cuenta en el login, `NUM_PROXIES = 0` hasta verificar Render; límites: login 5/min, registro 10/h, solicitud de restablecimiento 5/h, confirmación 10/h, refresh 30/min, cambio de contraseña 10/h, anónimo 300/h, autenticado 1000/h | Límites compartidos entre workers sin infraestructura nueva; el límite por cuenta permitiría bloquear a terceros |
| V1–V12 y P1–P8 dentro de la Fase 3; `/api/docs/` público; fuera: JWT en cookies, refactor de logging, reglas de reseñas, actualización masiva de dependencias, reembolsos | Alcance proporcionado a un proyecto de portfolio |
| Al entrar en `PAID_UNFULFILLED` se limpian los campos de resolución (la decisión de abandono queda en su incidencia) y una restricción de base de datos exige coherencia entre `resolution_status`, `resolved_at`, `resolved_by` y `resolution_kind` | Un cobro tardío de un intento abandonado no debe heredar su resolución ni permitir que la siguiente la sobrescriba |
| A-06: como máximo 2 páginas de `list` por reconciliación (200 PaymentIntents); el resto, búsqueda incompleta con incidencia. Se descarta el presupuesto de tiempo por petición y el campo `last_reconciled_at` | 2 × 8 s cabe en los 30 s de Gunicorn sin migración ni lógica nueva; la repetición la limitará V4 |
| A-05: el stock solo cambia con un `UPDATE` condicional (`stock = expected_stock`), con 409 si cambió; un `stock` sin `expected_stock` solo se acepta si no cambia el valor (compatibilidad con el panel anterior); el resto de campos se guarda sin la columna `stock`; el admin de Django lo muestra de solo lectura al editar; la importación JSON no pisa el stock existente sin `--overwrite-stock`. Se descarta `stock_version` con triggers | Cubre la pérdida de descuentos sin columna nueva ni triggers por motor. Límite aceptado: si el stock vuelve exactamente al mismo número (vendo 2 y repongo 2) el guardado no lo detecta |
| `CheckConstraint(stock >= 0)` solo tras comprobar en Neon que no hay stock negativo | Una migración fallaría con datos existentes |

## 6. Hoja de ruta

Definición de lo pendiente (detalle del diseño de pagos en [arquitectura/pagos.md](arquitectura/pagos.md)):

- **Barrido de A-03 (aplazado):** cancelar también el `PENDING` inviable justo tras `remove_item_from_cart`,
  `clear_cart` y `update_cart_item` (transacción Cart → intentos y cancelación fuera de transacción con
  `on_commit`), sin tocar el merge del login. Hoy el caso se cierra cuando el usuario vuelve a pedir el pago.

Dependencias: V4 (límites de peticiones) cubre la repetición de reconciliaciones y R-01; la Fase 9 depende de la 6 y del incidente.

Tareas manuales del propietario (fuera del alcance del asistente). El procedimiento de producción completo está en
[`DESPLIEGUE.md`](DESPLIEGUE.md).

- Comprobar en Neon antes de añadir `CHECK (stock >= 0)`: `SELECT count(*) FROM productos_producto WHERE stock < 0;` (debe dar 0).
- Cancelar en Stripe los PaymentIntents del flujo anterior antes de desplegar la Etapa 1.
- Prueba manual de la topología de proxies de Render y fijar `TRUSTED_PROXY_COUNT` **antes de desplegar V4**: añadir
  temporalmente `GUNICORN_CMD_ARGS=--access-logformat '%(h)s xff="%({x-forwarded-for}i)s" %(r)s %(s)s'`, hacer una
  petición normal y otra con un `X-Forwarded-For` falso, y contar cuántas entradas añade la infraestructura de Render
  (la de más a la derecha la pone el último proxy). Retirar la variable después. **Hecho (2026-12-15): valor 3.**
- Confirmar las variables de Render (`SECRET_KEY` con ese nombre, de 50 caracteres o más, y las claves de Stripe) **antes
  de desplegar V5**: producción ya no arranca sin ellas. Confirmar también que arranca con
  `backend.settings.prod`.
- Mejora posterior a la auditoría: un `docker-compose.yml` de desarrollo (PostgreSQL y API) para que un clon arranque con
  `docker compose up` y la base de datos no dependa del `.env`.
- Al publicar (Fase 9): aplicar las migraciones `pedidos.0006` y `pedidos.0007` (solo cambian el comportamiento al
  borrar; no alteran las tablas). **Hecho:** el contenedor las aplica al arrancar; el log del despliegue de `221287a`
  (2026-12-14) muestra «No migrations to apply».
- Al publicar (Fase 9): definir `MAINTENANCE_TOKEN` en Render y, en GitHub, el secreto `MAINTENANCE_TOKEN` y la variable
  `MAINTENANCE_URL` para activar `.github/workflows/maintenance.yml` (gratis; sin Cron Job de pago). Añadir
  `MAINTENANCE_TOKEN` a `.env.production.example`. El remoto ya está limpio (2026-12-13), así que el secreto puede
  crearse; GitHub Actions tiene que estar habilitado en el repositorio nuevo.

Frontend (Fase 8): desde la Fase 7 el build comprueba los tipos, ESLint cubre `.ts`/`.tsx` y hay tests de Vitest
(el `expected_stock` de A-05 y el refresco único de V6 están cubiertos). La Fase 8 (cerrada el 2026-12-13) verificó en
el navegador la tienda, el panel y los flujos de cuenta y pago (8a–8k) y añadió un rediseño profesional
(`tienda-veterinaria-frontend/PRODUCT.md`): sistema de diseño con tokens, tema claro/oscuro con una sola transición
y pulido de cada pantalla, conservando funciones y contratos de la API. La subida de imágenes en local falla sin
credenciales de Cloudinary (`Must supply api_key`); su prueba real queda para la Fase 9. Las cabeceras de seguridad y la CSP (B3) ya están en
`vercel.json` y se probaron en local sirviendo el build con esas cabeceras (pago con Stripe incluido); la comprobación
en Vercel queda para la Fase 9.

Alcance previsto de las fases 4–9: **4** auditoría npm y Python sin `npm audit fix --force` indiscriminado y
revisando el mantenimiento de `django-cloudinary-storage`; **5** reembolsos, comando periódico para `CANCELLING` y
`RECONCILING`, reserva de stock y el campo `charges`; **6** recuperación del historial; **7** calidad y
mantenibilidad; **8** verificación y rediseño del frontend y validación integral; **9** publicación, solo con la contención completa y la estrategia
aprobada.

## 7. Riesgos residuales vigentes

- Incidente de GitHub: cerrado. Secretos rotados (2026-12-03) y repositorio comprometido borrado; el nuevo solo
  contiene `main` y los tags revisados (2026-12-13).
- **Correo (2026-12-15):** la recuperación de contraseña y las confirmaciones de pedido no se envían hasta que Brevo
  active la cuenta SMTP. El código responde igual (no revela qué emails existen) y las confirmaciones se reintentan
  desde la Outbox hasta 10 veces (unas 14 h); las que se agoten quedan `FAILED` y se reencolan con
  `process_order_notifications --requeue-failed`. El plan gratuito de Render bloquea los puertos 25, 465 y 587.
- Límites de peticiones (V4): protección básica por IP, no frente a ataques distribuidos; los throttles de DRF no
  son atómicos y bajo concurrencia dejan pasar alguna petición de más. `TRUSTED_PROXY_COUNT = 3` (medido el
  2026-12-15) depende de la cadena de proxies de Render (Cloudflare y su balanceador): si Render la cambia, los límites
  pasarían a identificar mal al cliente y hay que repetir la prueba de `DESPLIEGUE.md` §4.
- La regla de V3 cubre la API. En el admin de Django (`/admin/`) un staff solo gestiona usuarios si se le conceden
  permisos de modelo explícitos; no concederlos a cuentas que no sean de superusuario.
- Sin reserva de stock (5d, descartada): un PaymentIntent pagado con el stock agotado termina en `PAID_UNFULFILLED`;
  el superusuario lo reembolsa desde el admin (5b). Los reembolsos parciales siguen siendo manuales en Stripe.
- Mantenimiento (5e): activo desde el 2026-12-15; `CANCELLING`, `RECONCILING`, la Outbox y los tokens caducados avanzan
  con un retraso de hasta una hora. GitHub desactiva el workflow tras 60 días sin actividad en el repositorio.
- Correo de pedido al menos una vez: puede duplicarse si el proceso muere tras aceptar SMTP.
- R-01 a R-06 (§3.2). Producción solo se ha probado con Stripe en modo test; no hay pagos reales (`sk_live_`).
- `VETSHOP_ALLOW_GATE_IN_ATOMIC` (desactiva las guardas contra transacciones abiertas) solo vale `True` en
  `backend.settings.test`; en prod, dev y `pg_concurrency` no está definido o es `False`. Verificado leyendo los
  settings; Render arranca con `backend.settings.prod` (lo fija el `Dockerfile` y lo confirman sus validaciones, que
  detuvieron el primer despliegue por un `ADMIN_URL` mal formado).
- Tokens JWT en `localStorage`; vulnerabilidades de dependencias sin evaluar.
- V6: la tabla de tokens emitidos crece con cada inicio de sesión; `python manage.py flushexpiredtokens` la limpia
  (sin scheduler, como el Outbox). Si el access caduca justo al cerrar sesión, el reintento tras el refresco envía el
  refresh anterior y el backend responde 400: la sesión local se cierra igual y el refresh nuevo caduca en 1 día.

## 8. Pruebas y criterio de cierre

- SQLite: `pytest -v` desde `tienda-veterinaria-backend/` (`backend.settings.test`: SQLite en memoria, correo en
  memoria, Stripe y Cloudinary ficticios). `pytest.ini` fuerza `--ds=backend.settings.test` y `conftest.py` aborta si
  la base de datos no es SQLite en memoria. No combinar `--noconftest` con `-o addopts=`.
- PostgreSQL (concurrencia): `-m postgres --ds=backend.settings.pg_concurrency` con
  `VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1` y `VETSHOP_CONCURRENCY_DB_URL` hacia un PostgreSQL desechable en una red
  Docker `--internal` (host `vetshop-concurrency-pg`, `localhost` o `127.0.0.1`; base `vetshop_concurrency*`). SQLite
  no sustituye a PostgreSQL para `FOR UPDATE`, `SKIP LOCKED`, cerrojos consultivos ni `lock_timeout`. Las carreras se
  fuerzan con `pause_at`, `pause_after`, `Worker` y `wait_for_lock_waiters()` (`pedidos/test_support.py`).
- Estado actual (2026-12-15, cierre de la Fase 9): SQLite 734 passed y 92 skipped. Anterior (2026-12-13, cierre de la Fase 8): SQLite 731 passed y 92 skipped; PostgreSQL 18: 92 passed en 3 rondas;
  frontend: 18 tests de Vitest y build correctos. Anterior (2026-12-10, tras la 5c): SQLite 684 passed y 92 skipped. Más antiguo: SQLite 651 passed y 89 skipped (los de PostgreSQL; 2026-12-09), con `DJANGO_SETTINGS_MODULE` sin
  definir; con `prod` 640 en la última comprobación; PostgreSQL 18: 89 passed en 3 rondas (sin cambios en pagos desde
  entonces).
- **Criterio de cierre de una tarea:** suite SQLite y PostgreSQL en verde, `manage.py check` en test, dev y prod,
  `makemigrations --check`, mutación de cada garantía nueva, diff revisado sin secretos ni archivos generados y un
  commit local. No se da una vulnerabilidad por corregida sin evidencia y pruebas.

### 8.1. Prueba local con Stripe en modo test (2026-12-09)

Entorno: PostgreSQL 18 desechable y API en `backend.settings.dev` dentro de Docker, `stripe listen` reenviando a
`/api/pedidos/webhook/` y claves `sk_test_` de la cuenta del propietario (nunca Neon ni claves live). Se condujo por
API: inicio de sesión, carrito, `create-payment-intent`, confirmación con el método de prueba `pm_card_visa` y webhook.

- Verificado: dos pagos de prueba (13,80 USD cada uno) crearon pedidos `PAID`; el stock bajó de 130 a 126
  (2 unidades por pago); se imprimieron 2 correos de confirmación en la consola; reenviar un evento ya procesado no
  descontó stock ni duplicó el correo (idempotencia).
- Hallazgo de entorno: el reloj del equipo iba 58 minutos adelantado (sin NTP; Cuba no cambió la hora este año). Stripe
  firma los webhooks con su hora y el backend rechaza marcas con más de 300 s de diferencia: respondía 400 a todo lo
  reenviado por el CLI, y los pagos solo se registraron al reenviar a mano los eventos con una firma local. En Render
  no ocurre porque el reloj está sincronizado. Con el reloj corregido hay que repetir la entrega por el CLI.
- Hallazgo de código (corregido): el carrito devolvía la URL de las imágenes de ejemplo sin su extensión (404);
  `product_main_image` y el administrador de imágenes usan ahora el mismo `image_url` que el catálogo.
- Resuelto: la pantalla de pago se quedaba cargando porque el frontend tenía mal el nombre de la variable de la clave
  publicable (debe ser `VITE_STRIPE_PUBLIC_KEY`; Vite solo lee los `.env*` al arrancar).
- Verificado desde la interfaz de React: registro, carrito, pago con `4242 4242 4242 4242` y webhook entregado por el
  CLI con el reloj ya corregido (`[200]`): pedido de 115,00 USD en `PAID`, stock descontado y correo de confirmación
  en la consola.
- Reembolso real en modo test (2026-12-10, 5b): pago de 6,50 USD con el producto sin stock al llegar el webhook →
  `PAID_UNFULFILLED` (`insufficient_stock`); reembolso desde el servicio del admin → Stripe confirma `succeeded`, se
  registra `REFUNDED` con el id del reembolso, repetir la llamada con la misma clave devuelve el mismo reembolso, un
  segundo reembolso se rechaza antes de llamar a Stripe y Stripe muestra un único reembolso de 650 céntimos.
  El propietario repitió el caso (intento 14) con el botón «Reembolsar en Stripe» del admin de Django: correcto
  (2026-12-11).
- Hallazgo de esa prueba (corregido): `stripe.api_key` solo se fijaba al importar `pedidos/services.py`; en la consola
  y en los comandos de gestión Stripe respondía `No API key provided`. Ahora la fija la capa única de Stripe
  (`stripe_gateway`) antes de cada llamada. El reembolso fallido no se registró (se trató como respuesta incierta).
- No probado: `payment_failed`, 3D Secure ni nada contra Neon, Stripe live o Render.

## 9. Historial de commits

```text
25b8b23 9f     fix(ci): trim and check the maintenance URL before calling it
ef273d2 9e     docs: rewrite the README with screenshots and add the deployment guide
3f442d3 9d     fix(frontend): point the CSP back to the real API URL
221287a 9c     fix(settings): derive the CORS and CSRF origins from FRONTEND_URL
7cb4e3d 9b     fix(frontend): allow the new Render API URL in the CSP
0fa979a 9a     docs: note the commit convention and prepare the publication
fb269ae 8l     feat(ui): bring back the featured products carousel
baffe0c Cierre 8  docs: close phase 8 (frontend verification and redesign)
a637b06 8k     feat(usuarios): deleting an account anonymizes it and keeps its orders
6a2de3b 8j     fix(pedidos): log why a Stripe webhook is rejected
710904e 8i     fix(frontend): keep the username after a failed login and prefill the checkout email
f60d359 8h     fix(pedidos): never delete the order lines of a sold product
c30c9ff 8g     fix(frontend): small issues found in the browser sweep
4f4ed68 8f     fix(productos): an offer price must be lower than the price
d99c95e 8e     style(ui): livelier category colours and accents
b671e0f 8d     fix(frontend): send expired sessions and Stripe returns to the right page
8db00f6 8c     feat(usuarios): editable account page and permission-aware actions
304083c 8b     fix(pedidos): correct the admin dashboard figures
7257f77 8a     feat(ui): redesign the store and admin panel
59e686c Cierre 7  docs: close phase 7 and open the frontend redesign (phase 8)
95e0fad 7f     perf(frontend): load the admin panel on demand
f123f89 I2     feat(usuarios): record staff edits of customer accounts
6ffe427 P2     fix(logging): log unexpected errors and stop leaking upload errors
5ebab1c 7d     fix(frontend): dark mode follows the app theme; tighten the dev server
5eed91b 7c     test(frontend): API client, cart store, product form and admin table
ea5846d 7a/7b  build(frontend): type-check and lint the TypeScript sources
154b6f5 Local  fix(carrito): clearing an empty cart is not an error
5da5f95 Local  fix(carrito): create a new cart when the session key has no cart
6827426 B3     fix(frontend): allow Stripe subdomains and blob workers in the CSP
57eda85 B3     feat(frontend): add a content security policy and security headers
456f3ac B3     fix(frontend): stop inventing products when the backend is unreachable
40284ef Local  docs(auditoria): close phase 3 after the local end-to-end test
5cbf93a Local  docs: record the local Stripe test and add the test payment data
b9134a8 Local  fix(carrito): return the full URL of local product images in the cart
0667476 Local  build(env): one development and one production template per project
67c6192 Local  docs: local-first setup guide with sample images, console email and Stripe
b6d8f35 Local  feat(productos): seed 12 sample products with local images
0164f92 Local  feat(settings): print development emails decoded with complete links
81b9fb5 Local  build(frontend): use pnpm as the only package manager
3509dd9 Local  fix(settings): send dev emails to the console and allow the Vite fallback port
b9f3a41 A-04  fix(pagos): do not resume a stale CREATING attempt that never reached Stripe
356e333 A-02  test(admin): assert persisted state in the read-only form test
fb5cc99 A-02  feat(admin): payment actions as POST-only views outside the admin transaction
7488623 A-01  feat(pedidos): transactional outbox for order confirmation emails
b29220c A-10  fix(carrito): make the login cart merge atomic and lock both carts
a21b12c A-09  test(pagos): deterministic race tests and exact assertions for stage 1
d5345aa Etapa 1  feat(pagos): persistent payment snapshot, idempotent PaymentIntents and safe webhook
644a47a B0   fix(ops): bound freeze waits, scope lock cleanup and add row repair
a0e5e82 B0   feat(ops): add verifiable operations freeze for deployments
03eebac Fase 2  build(deps): separate test tooling from the production image
e13526e Fase 2  fix(tests): force isolated settings and block unsafe test databases
8f231d8 Fase 2  fix(tests): isolate test database and enforce password validation
55288b2 Fase 1  build(deploy): verify and complete phase 1 deployment fixes
f7eaf55 Fase 1  build(deploy): fix Docker/requirements/storage blockers for production
645a039        fix(email): configure Gmail SMTP through environment variables
e5aec30        refactor: restructure the project (v1.0.0) (2026-04-02; antes «Initial commit», `964b6c0`)
…              60 commits anteriores, de `4d1c81a` (2025-12-06) a `989d6bc` (2026-03-27)
```

Referencias Git: `codex/analyze-project-architecture-and-context` y `archivo/historia-anterior` = `19fddfe` (historia
anterior sin limpiar, solo local); `refs/archivo/main-antes-fase6` = `0f23482`; `stash@{0}` y `stash@{1}` (trabajo sin
integrar; `refs/archivo/stash-1` protege el segundo); `refs/backup/main-before-trailer-removal` = `54750c4`. Hay 73 archivos que solo
difieren por finales de línea (CRLF en disco, LF en el índice); no se normalizan ni se incluyen en commits.

## 10. Lecciones

- `conftest.py` sobrescribía `django_db_setup` y los tests usaban la base de datos de `DATABASE_URL` (podía ser
  Neon). Nunca sobrescribir ese fixture; la barrera actual son `addopts` más la guarda de `conftest.py`.
- La variable `DJANGO_SETTINGS_MODULE` tenía prioridad sobre `pytest.ini`; la imagen Docker la define como `prod`.
- `backend/settings/test_postgres.py` lo recogía pytest como archivo de tests: se renombró a `pg_concurrency.py`.
- Se documentó que todas las escrituras del carrito tomaban el bloqueo del `Cart` y era falso para el merge del
  login (A-10): verificar con código antes de afirmar un invariante.
- Las aserciones con rango (`in (200, 400)`) pasaban con mutaciones: exigir resultados exactos y forzar el orden de
  las carreras en vez de usar pausas de tiempo.
- Aserciones sobre objetos en memoria sin `refresh_from_db()` no prueban el estado persistido.
- `ModelAdmin.changeform_view` envuelve todo POST en `transaction.atomic`: nada externo en `save_model`.
- Un reloj desajustado (sin NTP) invalida las firmas de webhook de Stripe por la tolerancia de 300 s: ante un 400 en el
  webhook, comprobar primero `timedatectl` antes de sospechar de la clave. Volvió a pasar el 2026-12-13 (reloj una hora
  adelantado), junto con un `STRIPE_WEBHOOK_SECRET` fijado como variable del contenedor que tapaba el `.env`; desde 8j el
  log dice el motivo del rechazo.
- `docker run -v <ruta inexistente>` crea un directorio vacío en el host con ese nombre (llegó a crear uno en lugar de
  un `.env.local`): comprobar que el archivo existe antes de montarlo.
- El `.env` real no se enmascara si solo contiene valores locales; los secretos de producción viven solo en los paneles
  de Render y Vercel (`CLAUDE.md`).
- Un `NOW` fijo en el pasado rompe pruebas con el reloj real; en PostgreSQL, respetar el `varchar(10)` de los estados.

## 11. Versión anterior de este documento (2026-03)

Era una lista de comprobación genérica con riesgo «LOW» y «FASE 5 SECURITY AUDIT COMPLETADA» (texto completo en
`git show e5aec30:tienda-veterinaria-backend/SECURITY_AUDIT.md`). La auditoría de noviembre de 2026 contradice sus
afirmaciones sobre autenticación y permisos (V3, V6, V7, V10), webhook (V1, V2 y el 200 ante fallos), validación de
entradas (V11), límites de peticiones (V4) y cabeceras de seguridad (V9, V12).
