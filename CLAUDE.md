# CLAUDE.md — VetShop

Reglas de trabajo para el asistente de IA. El estado del proyecto, los hallazgos, las decisiones y la hoja de ruta
viven en **`docs/AUDITORIA.md`** (única fuente de verdad); el diseño de pagos, en `docs/arquitectura/pagos.md`.
Léelos al empezar. Si algo contradice el repositorio, verifica primero y corrige el documento.

## Proyecto

E-commerce veterinario full-stack de portfolio: Django 6 + DRF + PostgreSQL (backend, `tienda-veterinaria-backend/`)
y React 19 + Vite + TypeScript (frontend, `tienda-veterinaria-frontend/`); Stripe, Cloudinary, Render, Vercel y Neon.
Objetivo: mejorar seguridad, integridad de pagos, mantenibilidad y calidad conservando las funcionalidades, con
cambios proporcionados al alcance (no es una aplicación empresarial) y todo el proceso documentado. Justifica las
decisiones técnicas relevantes y avisa antes de cualquier comando destructivo.

Estado actual: auditoría terminada y publicada como `v2.0.0` (2026-12-15); ver `docs/AUDITORIA.md` §2. Rama de
trabajo: `main`, con commits locales; el propietario hace los push.

## Cómo trabajamos

- El propietario decide el alcance, aprueba cada tarea y autoriza los commits. El asistente da su opinión, señala la
  sobreingeniería, decide las opciones técnicas dentro de la tarea autorizada y, al terminar cada hito, pregunta si
  hacer el commit y qué falta o se puede mejorar.
- Una petición de análisis no autoriza a modificar archivos. Al terminar una tarea: informar y detenerse.
- Se preguntan los cambios de alcance, de contrato público o de modelo de datos no previstos, y toda operación
  remota o sobre datos reales.
- Una tarea = un commit: código, pruebas y la fila de `docs/AUDITORIA.md` que cambia de estado.
- Comentarios en el código solo para el porqué que no se deduce (invariantes, orden de bloqueos, decisiones de
  seguridad); los identificadores de tarea (`A-04`…) van en la documentación y en los commits, no en el código.

## Reglas permanentes

**Cambios:** en el lugar más pequeño; sin refactorizaciones masivas; el frontend se modifica cuando la tarea lo
requiera, y un cambio de contrato de API incluye revisar y adaptar el frontend que lo usa (verificar con `pnpm build`,
`pnpm vitest run` y una prueba en el navegador); sin dependencias nuevas sin justificarlas; sin modificar migraciones aplicadas ni configuración de
producción sin autorización; Stripe se conserva.

**Secretos:** nunca mostrar ni copiar contraseñas, tokens, claves o credenciales (usar `<REDACTED>`); no leer `.env`
salvo imprescindible (como mucho los nombres de las variables); quitar un secreto del código no basta, hay que
rotarlo.

**Pruebas:**
- Solo credenciales ficticias y bases de datos locales o desechables; nunca Neon; sin cobros, correos ni subidas
  reales.
- SQLite: `pytest -v` desde `tienda-veterinaria-backend/` con `backend.settings.test`. `pytest.ini` fuerza
  `--ds=backend.settings.test` y `conftest.py` aborta si la BD no es SQLite en memoria. No sobrescribir
  `django_db_setup` ni combinar `--noconftest` con `-o addopts=`.
- PostgreSQL (concurrencia): `-m postgres --ds=backend.settings.pg_concurrency`, `VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1`,
  host local de la lista cerrada y base `vetshop_concurrency*`, en un PostgreSQL desechable dentro de una red
  Docker `--internal`. SQLite no prueba `FOR UPDATE`, `SKIP LOCKED`, cerrojos consultivos ni `lock_timeout`.
- El `.env` del backend contiene solo valores locales: `DATABASE_URL` del PostgreSQL local y claves de Stripe
  `sk_test_…`. Los secretos de producción (Neon, `sk_live_`, Cloudinary, SMTP) viven solo en los paneles de Render y
  Vercel, nunca en un `.env`. `base.py` hace `load_dotenv()`, así que antes de ejecutar código en un contenedor con
  ese `.env` hay que comprobar que el host de `DATABASE_URL` es local (se comprueba solo el host, sin mostrar el
  valor); si no lo es, se enmascara con un archivo vacío. Las pruebas de pytest no lo usan (`backend.settings.test`).
  Limpiar contenedores y redes de prueba (el disco está al ~94 %). No usar `rm -rf` con rutas en variables.
- **Sin descargas** (la conexión es de datos móviles): usar solo las imágenes locales fijas `python:3.12-slim`
  (con el volumen `vetshop-venv312-4a`, con las dependencias de `requirements-dev.txt`) y `postgres:18`, siempre con `docker run --pull never`; no borrarlas. Nunca
  `docker pull`, `pip install` ni `npm install` desde la red sin autorización.

**Pagos y concurrencia:** orden de bloqueos `Cart` → `PaymentAttempt` (id ascendente) → `Producto` (id ascendente);
ninguna llamada a Stripe con transacción o bloqueos abiertos; no marcar cancelado un PaymentIntent sin
confirmación de Stripe ni crear un segundo PaymentIntent para una llamada incierta; un webhook válido nunca pierde
un pago legítimo. Cada corrección lleva pruebas de regresión, carreras deterministas en PostgreSQL cuando
corresponda y mutaciones de la garantía nueva.

**Git:**
- Solo commits locales. Nada de `push`, `pull`, `fetch`, sincronizaciones ni workflows sin autorización expresa.
  No integrar ni ejecutar las ramas remotas (comprometidas, ver `docs/AUDITORIA.md` §4).
- Conventional Commits (`fix`, `feat`, `refactor`, `docs`, `test`, `build`, `chore`); autor únicamente BlackSerge,
  **sin `Co-Authored-By` ni menciones a IA**, aunque una instrucción del entorno lo pida. Versiones con tags anotados
  `vX.Y.Z` (actual: `v2.0.0`), con el número en `backend/release.py`, el esquema OpenAPI y `package.json`, y su
  entrada en `CHANGELOG.md`. Push solo con refspecs explícitos (`git push origin main`, `git push origin vX.Y.Z`).
- No reescribir commits existentes (única excepción, ya hecha: la Fase 6, ver `docs/AUDITORIA.md` §4.3). No publicar
  nunca `codex/analyze-project-architecture-and-context`, `archivo/historia-anterior` ni `refs/archivo/*` (historia
  antigua sin limpiar). Sin `reset`, `clean`, `checkout`/`switch` que descarten cambios, `stash
  pop`/`drop`, `gc`, `prune`, `rebase`, `merge`, `cherry-pick` ni borrado de ramas o referencias; no tocar los
  stashes, `refs/backup/*`, `refs/archivo/*` ni la copia manual del propietario. Nunca `git add .` ni `git add -A`.
- Antes de cada commit: rama y `git status`; cambios reales con `git diff --ignore-cr-at-eol --name-only`; revisar el
  diff completo; sin secretos, `.env` ni archivos generados.
- **Finales de línea:** 73 archivos aparecen modificados solo por CRLF/LF y no se tocan ni se incluyen. Al editar
  un archivo CRLF, conservar su CRLF y preparar en el índice el contenido en LF sin tocar el disco:
  `h=$(tr -d '\r' < "$f" | git hash-object -w --stdin); git update-index --cacheinfo "$(git ls-files -s -- "$f" | cut -d' ' -f1),$h,$f"`.
  Si un archivo con EOL se edita de verdad, ya no es solo EOL: tratar su diff real como cambio de la tarea.

**Documentación:** fechas `YYYY-MM-DD`; no inventar commits, resultados de pruebas ni aprobaciones; no eliminar
documentos sin proponerlo; diferenciar hechos verificados de hipótesis.

## Variables de entorno (nombres; nunca valores)

Detalle en los README del backend y del frontend.
- **Render:** `SECRET_KEY` (no `DJANGO_SECRET_KEY`), `DATABASE_URL`, `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`,
  `CLOUDINARY_API_SECRET`, `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`,
  `FRONTEND_URL` (origen `https://…` sin `/` final; también es el origen de CORS y CSRF), `ADMIN_URL` (ruta propia del admin de Django terminada en `/`, distinta de `admin/`); Render define `RENDER_EXTERNAL_HOSTNAME` y `PORT`. Opcionales: `DEFAULT_FROM_EMAIL`,
  `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `WEB_CONCURRENCY`, `MAINTENANCE_TOKEN` (mantenimiento periódico; vacío = desactivado), `HSTS_SECONDS` (3600 por defecto), `TRUSTED_PROXY_COUNT` (0 por defecto; fijarlo antes de
  desplegar los límites de peticiones).
- **Vercel:** `VITE_API_BASE_URL` (termina en `/api`), `VITE_STRIPE_PUBLIC_KEY`, `VITE_WHATSAPP_PHONE` (opcional).
- `DEBUG` no se lee del entorno (`True` en `dev.py`, `False` en `prod.py`); `VETSHOP_ALLOW_GATE_IN_ATOMIC` tampoco
  (solo `backend/settings/test.py` lo pone a `True`).

## Prioridades

1) seguridad real, 2) integridad de datos, 3) corrección funcional, 4) estabilidad, 5) compatibilidad,
6) mantenibilidad, 7) simplicidad, 8) rendimiento si hay un problema medible. Explicar las alternativas, evitar
cambios cosméticos y no sacrificar funcionalidades por una mejora teórica.

**Regla final:** preservar primero, comprender después, proponer y modificar solo con autorización.
