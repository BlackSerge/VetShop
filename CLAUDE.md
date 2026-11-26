# CLAUDE.md — VetShop

Referencia central de contexto, reglas, decisiones y fases pendientes de VetShop.
Léelo completo al empezar cada sesión. Si algo de este documento contradice el estado real del
repositorio, verifica primero y luego actualiza el documento.

Última actualización: 2026-11-26 (Fase 3: Etapa 1, núcleo de pagos, pendiente de revisión).

---

## 1. Propósito y contexto

VetShop es un e-commerce full-stack de productos veterinarios, desarrollado como proyecto personal,
de aprendizaje y de portfolio profesional.

El objetivo es mejorar progresivamente su seguridad, estabilidad, mantenibilidad y calidad técnica,
conservando las funcionalidades existentes. **No es una aplicación empresarial**: las decisiones deben
ser proporcionales al alcance real y no introducir complejidad innecesaria.

El usuario quiere mejorar todo lo que aporte valor real: seguridad, estabilidad, dependencias,
mantenibilidad y también los tests que ya fallaban. **Un problema conocido no se deja sin resolver
solo porque existiera antes de la auditoría.** Aun así, se evitan refactorizaciones y cambios sin un
beneficio técnico demostrable.

El usuario está aprendiendo React, Django, PostgreSQL y Git: explica las decisiones con claridad,
diferencia hechos, hipótesis y recomendaciones, y explica los comandos destructivos antes de proponerlos.

Estructura del repositorio (raíz: `Vet-Shop/`):

```text
CLAUDE.md                      # este archivo (raíz del repositorio)
tienda-veterinaria-backend/    # Django + DRF
tienda-veterinaria-frontend/   # React + Vite + TypeScript
docs/                          # capturas
README.md                      # README general
```

---

## 2. Stack verificado

Verificado el 2026-11-23 en la imagen Docker y en un `npm ci` limpio (Fase 1).

### Backend (`requirements.txt`, todo fijado, incluidas las transitivas)
- Python **3.12** (imagen `python:3.12-slim`). Django 6.0 exige Python ≥ 3.12.
- Django **6.0.3**, Django REST Framework 3.16.1, djangorestframework_simplejwt 5.5.1, PyJWT 2.12.1.
- drf-spectacular 0.29.0 (Swagger en `/api/docs/`, esquema en `/api/schema/`).
- PostgreSQL mediante dj-database-url 3.1.2 + psycopg2-binary 2.9.11. Producción: Neon con SSL obligatorio.
- Stripe 14.0.1 (PaymentIntents + webhook).
- Cloudinary 1.44.1 + django-cloudinary-storage 0.3.0 (imágenes vía `CloudinaryField`).
- WhiteNoise 6.12.0 (estáticos), Gunicorn 23.0.0, django-cors-headers 4.9.0, python-dotenv 1.2.2.
- pytest 9.0.2 + pytest-django 4.12.0, **solo en `requirements-dev.txt`** (no entran en la imagen de
  producción). Configuración de tests: `backend/settings/test.py` (ver §4.3).
- **No se usan** Channels, Daphne ni Redis (eliminados de `requirements.txt` en la Fase 1; ningún import los usaba).

### Frontend (`package.json` + `package-lock.json`)
- React 19, Vite 7, TypeScript, React Router (`BrowserRouter`), TanStack Query, Zustand, Axios,
  Tailwind CSS 4, Stripe.js / React Stripe, react-helmet-async **3.0.0**.
- Node 20+ (verificado con Node 22). No hay tests de frontend en el proyecto.

### Infraestructura
- Backend: Render, con el `Dockerfile` del backend.
- Frontend: Vercel (`vercel.json` reescribe todas las rutas a `index.html`).
- Base de datos: Neon PostgreSQL. Imágenes: Cloudinary. Correo: Gmail SMTP con contraseña de aplicación.

---

## 3. Niveles de autorización

Distingue siempre entre estos niveles. Ninguno implica el siguiente.

| Nivel | Qué permite | Qué NO permite |
|---|---|---|
| **Análisis** | Leer código, ejecutar comandos de solo lectura, informar | Modificar archivos, instalar, crear commits |
| **Modificación puntual** | Cambiar exactamente los archivos o el alcance indicados | Tocar otros archivos o ampliar el alcance |
| **Fase autorizada** | Decidir y ejecutar con autonomía dentro del alcance de esa fase: implementar correcciones, instalar dependencias en entornos aislados, ejecutar pruebas, crear el commit local de la fase | Empezar otra fase, operar sobre servicios externos o remotos |
| **Servicios externos / remoto** | Solo la operación concreta autorizada expresamente (GitHub, Render, Vercel, Neon, Stripe, Cloudinary, Google) | Cualquier otra operación remota |

Reglas:

1. **Una petición de análisis no autoriza a modificar archivos.**
2. Con una fase autorizada puedes tomar decisiones técnicas razonables sin pedir aprobación por cada
   cambio menor, documentando qué cambiaste y por qué.
3. Esa autonomía **no** autoriza a iniciar la fase siguiente. Al terminar una fase: informa y detente.
4. Si un problema exige salir del alcance autorizado, detente en ese punto, documéntalo y explica qué
   autorización adicional hace falta.
5. Consultar documentación pública, PyPI o el registro npm solo para leer información está permitido
   cuando la fase lo autoriza. No transmitas datos del usuario ni del proyecto a servicios externos.

Flujo de cada fase:

1. Analizar → 2. Presentar hallazgos y evidencias → 3. Explicar riesgos y soluciones →
4. Recomendar → 5. Esperar autorización → 6. Ejecutar solo lo autorizado →
7. Mostrar diff y resultados de pruebas → 8. Esperar revisión antes de continuar.

---

## 4. Reglas permanentes

### 4.1. Cambios pequeños y controlados
- Corregir en el lugar más pequeño y adecuado. Sin refactorizaciones masivas.
- No cambiar contratos de API sin evaluar el impacto en el frontend.
- No eliminar funcionalidades para simplificar. No cambiar tecnologías por preferencia.
- No introducir dependencias sin justificarlas. No actualizar paquetes solo porque exista una versión nueva.
- No modificar migraciones ya aplicadas sin analizar el impacto.
- No modificar configuraciones de producción sin autorización.
- Stripe se conserva (también en modo test): no se elimina ni se reescribe como primera solución.

### 4.2. Secretos y datos personales
- Nunca mostrar valores de contraseñas, tokens, claves privadas o credenciales. Usar `<REDACTED>`.
- No leer archivos `.env` salvo que sea imprescindible; como mucho, los **nombres** de las variables.
- No copiar secretos en informes, logs, documentación, commits ni respuestas.
- No incluir valores reales en ejemplos. No subir `.env`, certificados ni credenciales.
- Eliminar un secreto del código actual **no** resuelve su exposición histórica: hay que rotarlo.

### 4.3. Pruebas seguras
- Usar solo credenciales ficticias y bases de datos locales o temporales aisladas.
- **Nunca** usar la base de datos Neon real para migraciones o pruebas.
- Sin subidas reales a Cloudinary, cobros, correos ni operaciones reales con Stripe.
- Preferir contenedores desechables (Docker está disponible en la máquina del usuario).
- Limpiar contenedores, redes e imágenes de prueba al terminar. Atención: el disco está al ~94 %.
- No usar `rm -rf` con rutas en variables: usar directorios nuevos en el scratchpad.
- Tests del backend: `pip install -r requirements-dev.txt` y `pytest -v` desde `tienda-veterinaria-backend/`,
  en el entorno de desarrollo (la imagen de producción no incluye pytest ni los tests). Usan `backend.settings.test`
  (SQLite en memoria, correo en memoria, Stripe/Cloudinary ficticios). Dos barreras:
  `addopts = --ds=backend.settings.test` en `pytest.ini` (gana a la variable `DJANGO_SETTINGS_MODULE`,
  que la imagen Docker define como `prod`) y una guarda en `conftest.py` que aborta si la BD no es
  SQLite `:memory:`. **Nunca** combinar `--noconftest` con `-o addopts=`: anula ambas barreras.
  **No sobrescribir `django_db_setup`** en `conftest.py`: desactiva la base de datos de test.
- Única excepción a SQLite: pruebas `-m postgres` con `--ds=backend.settings.pg_concurrency`,
  `VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1`, host local de la lista cerrada y base `vetshop_concurrency*`.
  Ejecutarlas solo contra un PostgreSQL desechable en una red Docker interna (`docker network create --internal`).
- `base.py` ejecuta `load_dotenv()`: al ejecutar código en contenedores con el proyecto montado,
  **enmascarar el `.env` real** con un archivo vacío (`-v <vacío>:/app/.env:ro`).

### 4.4. Git
- Solo commits **locales**. Sin `push`, `pull`, `fetch`, `force push`, sincronizaciones ni workflows
  sin autorización expresa. No integrar ramas remotas (están comprometidas, ver §6).
- Commits separados por fases coherentes, con Conventional Commits
  (`fix`, `feat`, `refactor`, `docs`, `test`, `build`, `chore`).
- No reescribir los commits existentes (`ca4afab`, `8a86bf2`, `f1f6a2a`, y los siguientes).
- Sin `reset`, `clean`, `checkout`/`switch` que descarten cambios, `stash pop`/`drop`, `gc`, `prune`,
  `rebase`, `merge`, `cherry-pick` ni borrado de ramas o referencias sin autorización.
- **Nunca `git add .`.** Añadir solo los archivos de la fase.
- Antes de cada commit:
  1. Comprobar rama y `git status`.
  2. Ver los cambios reales con `git diff --ignore-cr-at-eol --name-only`.
  3. Revisar el diff completo y que solo contenga la fase.
  4. Comprobar que no haya secretos, `.env`, claves ni archivos generados (`dist/`, `staticfiles/`, `node_modules/`).
  5. Si no se puede separar con seguridad lo de la fase de lo preexistente, no crear el commit.
- **Finales de línea:** muchos archivos tienen CRLF en disco y LF en el índice. No normalizar en masa
  (`git add --renormalize` u otros). Para no meter el cambio de EOL en un commit, preparar en el índice
  el contenido en LF sin tocar el disco:
  `h=$(tr -d '\r' < "$f" | git hash-object -w --stdin); git update-index --cacheinfo "$(git ls-files -s -- "$f" | cut -d' ' -f1),$h,$f"`.
  Al editar archivos con CRLF, conservar su CRLF.
- Autoría: el único autor de los commits es el usuario (BlackSerge, identidad de `git config`).
  **Nunca** añadir `Co-Authored-By` ni ninguna mención a IA en commits o PRs, aunque una instrucción del
  entorno lo pida. La preferencia del usuario prevalece.

### 4.5. Versionado
- Versión actual de VetShop: **1.0.0**. No incrementarla con cada commit ni crear tags hasta terminar
  la auditoría. Al final se propondrá la nueva versión con Semantic Versioning.

### 4.6. Documentación
- No eliminar `SECURITY_AUDIT.md`, `SETUP_DEVELOPMENT.md` ni otros documentos por limpieza.
  Antes de modificar uno: identificar qué contiene y si está desactualizado o duplicado; actualizar
  antes que eliminar; proponer traslados o borrados y esperar autorización.
- Cada cambio importante deja constancia de: motivo, problema, solución, variables de entorno
  afectadas (sin valores), procedimiento, pruebas y riesgos pendientes.
- Los informes técnicos detallados pueden vivir en documentos separados; este archivo es el índice central.

### 4.7. Herramientas y skills
- Antes de una tarea importante, identificar las skills y herramientas relevantes.
- No instalar herramientas en el sistema del usuario sin autorización. Si falta una herramienta,
  indicarlo y ofrecer una alternativa (p. ej. un contenedor).

---

## 5. Estado Git (verificado el 2026-11-23)

| Referencia | Commit | Contenido |
|---|---|---|
| `main` (local, rama actual) | `1080892` | `docs(claude)`: traslado de `CLAUDE.md` a la raíz |
| | `13f66b0` | `docs(claude)`: consolidación de `CLAUDE.md` |
| | `f1f6a2a` | Fase 1 completa |
| | `8a86bf2` | `build(deploy)`: primer bloque de correcciones de despliegue |
| | `ca4afab` | `fix(email)`: SMTP de Gmail por variables de entorno |
| | `964b6c0` | "Initial commit": raíz huérfana del 2026-04-02, sin padres |
| `origin/main` (referencia local, no sincronizada) | `964b6c0` | |
| `codex/analyze-project-architecture-and-context` (local y su `origin/` local) | `19fddfe` | Historial anterior: **60 commits** (2025-12-06 → 2026-03-27) |
| `stash@{0}` | `4c86496` | WIP sobre `356ba52`, 10 archivos del backend |
| `stash@{1}` | `c1e0e1c` | WIP sobre `7d4894a`, 18 archivos; **solo lo retiene el reflog del stash** |

- Árbol de trabajo: **73 archivos `M`**, todos solo por finales de línea
  (`git diff --ignore-cr-at-eol` no muestra cambios reales). `Dockerfile` y `.dockerignore` quedaron en LF.
  No restaurar ni normalizar esos archivos.
- `CLAUDE.md` se versionó en `13f66b0` y se trasladó a la raíz en `1080892`.
- **Reescritura autorizada (2026-11-23):** los commits locales se recrearon sin la línea `Co-Authored-By`
  (mismo contenido, autor y fechas). Hashes antiguos → nuevos: `6894dd6`→`ca4afab`, `920a95a`→`8a86bf2`,
  `5a01095`→`f1f6a2a`, `9e93e69`→`13f66b0`, `54750c4`→`1080892`. Los antiguos siguen accesibles mediante
  `refs/backup/main-before-trailer-removal` (no borrar sin autorización).
- No se ha hecho ninguna operación remota durante la auditoría (solo lecturas de la API pública de
  GitHub y `git ls-remote` en la Fase 0).
- El usuario hizo una **copia completa manual** del proyecto (incluido `.git`) en otra ubicación.
  No se debe modificar ni usar como repositorio de trabajo.

---

## 6. Incidente de seguridad (contexto obligatorio)

### 6.1. Repositorio remoto comprometido (confirmado el 2026-11-21 por la API de GitHub)
El repositorio `BlackSerge/vetshop-fullstack` es **público**. Contiene commits maliciosos publicados con
la cuenta del usuario (`actor: BlackSerge`), sin firmar:

| Rama remota | Commit | Fecha | Contenido |
|---|---|---|---|
| `main` | `031f724` (padre `203fdb0`, raíz) | 2026-11-13 | `.github/workflows/ci-loader.yml`: en cada push ejecuta `curl … workers.dev/…/loader.sh \| sh` con `id-token: write` |
| `ci-sync-2fqzij`, `ci-sync-c9avx5`, `ci-sync-jsskfd`, `ci-sync-wvqhgg` | `ce270ea`, `4902665`, `b681857`, `9aeb564` | 2026-10-17 → 22 | `sync-check.yml`: vuelca `env` y `toJSON(secrets)` en base32 en logs públicos para los environments `Preview`, `Production` y `fortunate-transformation / …`; **además** añaden JavaScript ofuscado (`global['!']='8-2529'…`) a `tienda-veterinaria-frontend/tailwind.config.js`, oculto tras cientos de tabuladores |
| `codex/analyze-…` | `06e5127` | 2026-04-02 | Un único "Initial commit" raíz: la historia antigua ya no está en las ramas remotas |

- **La copia local está limpia:** se buscaron las firmas (`global['!']`, `grabber-bin`, `workers.dev`,
  `toJSON(secrets)`) en el árbol, `node_modules`, `venv` y todos los blobs de la historia local, sin coincidencias.
- **No se sabe** quién hizo esos pushes (token robado, máquina infectada, app OAuth), ni si los workflows
  llegaron a ejecutarse. Con `on: push`, es probable.
- **Nunca** integrar, hacer checkout ni copiar contenido de esas ramas. Si hace falta inspeccionarlas,
  hacerlo en un mirror aislado y sin ejecutar nada.
- La API de GitHub aún servía por SHA commits antiguos (`19fddfe`, `7d4894a`, `7b78636`, `f3b06c8`).

### 6.2. Secretos expuestos en el historial (público)
- `tienda-veterinaria-backend/.env_db` (commits `f407aa3`…`0abe559`, dic 2025): credenciales de Neon y de la BD local.
- `tienda-veterinaria-frontend/localhost+2-key.pem` (clave privada de mkcert, 51 commits).
- Contraseña de PostgreSQL local en versiones antiguas de `dev.py` y `SETUP_DEVELOPMENT.md`
  (eliminada del documento actual en `f1f6a2a`).

### 6.3. Acciones de contención
| Acción | Estado |
|---|---|
| Rotar la contraseña de Neon | Hecho, según el usuario |
| Configurar las variables de Render y Vercel | Hecho, según el usuario |
| Desactivar GitHub Actions y revisar el Security log de la cuenta | **Sin confirmar** |
| Revocar tokens, claves SSH, apps OAuth y sesiones de GitHub; cambiar contraseña y 2FA | **Sin confirmar** |
| Rotar `SECRET_KEY`, Stripe, Cloudinary y la contraseña de aplicación de Gmail | **Sin confirmar** |
| Regenerar la CA y el certificado de mkcert | **Sin confirmar** |
| Revisar Render y Vercel por variables, deployments o integraciones ajenas | **Sin confirmar** |

Preguntar al usuario por el estado de estas acciones antes de cualquier tarea que dependa de ellas.

---

## 7. Estado de las fases

| Fase | Estado |
|---|---|
| 0 — Preservación y diagnóstico de Git | Diagnóstico completado (2026-11-21). Copia manual hecha por el usuario. Inventario detallado y estrategia → Fase 6 |
| 1 — Despliegue y compatibilidad | **Completada** (`ca4afab`, `8a86bf2`, `f1f6a2a`) |
| 2 — Tests y seguridad básica | **Completada** (commit `fix(tests)` de la Fase 2; ver `git log`) |
| 3 — Seguridad de la aplicación | **En curso.** Diseño aprobado: V8. **B0** (congelación) y sus correcciones I1–I4: aprobados. **Etapa 1** (núcleo de pagos) implementada en un commit propio, pendiente de revisión; V3–V12 esperan autorización |
| 4 — Dependencias y cadena de suministro | Pendiente |
| 5 — Stripe y consistencia de pedidos | Pendiente |
| 6 — Recuperación definitiva del historial Git | Pendiente |
| 7 — Calidad y mantenibilidad | Pendiente |
| 8 — Validación integral | Pendiente |
| 9 — Repositorio remoto y despliegue | Pendiente; solo tras terminar la auditoría y aprobar la estrategia expresamente |

Justificación del orden: la Fase 2 va primero porque sin una suite de tests fiable no se puede
verificar ninguna corrección posterior. La Fase 9 depende de la 6 y de la contención del incidente (§6.3).

### FASE 0 — Preservación y diagnóstico de Git (diagnóstico completado)
Hecho: análisis de ramas, reflogs, stashes, objetos inalcanzables, estado remoto y finales de línea;
identificación del compromiso remoto. Pendiente: verificar que la copia manual se puede restaurar
(sin modificarla) y añadir referencias de protección para `stash@{1}` y los inalcanzables, con autorización.

### FASE 1 — Despliegue y compatibilidad (COMPLETADA, `f1f6a2a`)
No reabrir salvo que aparezca un problema nuevo demostrado.

Resultados verificados con builds y pruebas reales:
- `requirements.txt`: 38 paquetes fijados (también los transitivos), resueltos con Python 3.12, todos
  desde wheels. Eliminados 25 paquetes sin uso.
- Docker: imagen construida y probada (315 MB). Sin `gcc` ni `libpq-dev`. `.dockerignore` excluye
  `.env`, `**/.env`, `media`, `staticfiles`, `node_modules`, `.pytest_cache`, `.git`, `CLAUDE.md`.
- `CMD` en forma exec con `exec gunicorn`: Gunicorn es PID 1 y hace apagado ordenado con `SIGTERM`.
- Puerto `${PORT:-8000}` y workers `${WEB_CONCURRENCY:-2}`; arranque probado con `PORT=10000`.
- Orden de arranque `collectstatic` → `migrate` → gunicorn; si algo falla, gunicorn no arranca y el
  contenedor sale con código 1 y error claro.
- `STORAGES` verificado en ejecución (prod: Cloudinary + WhiteNoise manifest; dev: Cloudinary + estáticos de Django).
- `collectstatic`: 176 copiados y 508 post-procesados; idempotente; WhiteNoise sirve los archivos con hash, gzip y caché inmutable.
- PostgreSQL 16 local con SSL obligatorio: 31 migraciones aplicadas; `makemigrations --check` sin cambios.
- `manage.py check` sin problemas en prod y dev; `check --deploy` solo con `security.W004` y avisos de drf-spectacular.
- HTTP verificado: redirección a HTTPS, `X-Forwarded-Proto` sin bucle, API, admin, `/api/docs/`, CORS desde Vercel, webhook sin firma → 400.
- Frontend: `npm ci` limpio y `vite build` correctos; `index.html` carga `src/main.tsx`.
- `react-helmet-async` 2.0.5 → 3.0.0 (2.0.5 no admite React 19 y rompía `npm ci` con `ERESOLVE`).
- SMTP por variables de entorno, con validación al arrancar en producción.
- `pytest.ini` apunta a `backend.settings.dev` (antes `pytest -v` no arrancaba).
- Documentación de variables de Render y Vercel en los READMEs de backend y frontend.

### FASE 2 — Corrección de tests y seguridad básica (COMPLETADA)
Detalle completo: `docs/fases/FASE-2-tests-y-contrasenas.md`. No reabrir salvo problema nuevo demostrado.
- Suite: de 48 pasan / 10 fallan / 2 errores de recolección a **127 pasan, 0 fallos, 0 errores, 0 avisos**.
- `conftest.py` desactivaba la BD de test (`django_db_setup` sobrescrito): los tests usaban la BD de
  `DATABASE_URL`. Nuevo `backend/settings/test.py`; probado sin red y con `DATABASE_URL` inexistente.
- Corrección posterior (revisión de `47662aa`): con `DJANGO_SETTINGS_MODULE` definido, pytest ignoraba
  `pytest.ini`. Añadidos `addopts = --ds=backend.settings.test` y la guarda de `conftest.py`; probado
  con la variable sin definir, `dev` y `prod` (127 passed) y con 4 configuraciones inseguras (bloqueadas).
- `productos/__init__.py` añadido (causa de los 2 errores de recolección); 48 tests que nunca se
  ejecutaban ahora se ejecutan.
- Tests corregidos al esquema y a las interfaces reales (`descripcion_larga`, `order`, `product`/`user`/
  `rating`/`comment`, `/api/cuentas/token/`, `authenticate_user(credential=…)`); mocks que impedían
  ejecutar el código real sustituidos por tests con BD.
- `AUTH_PASSWORD_VALIDATORS` configurado (similitud, longitud 8, comunes, numéricas y
  `ComplexPasswordValidator`); `UserService` pasa el usuario al validador. Registro, cambio y
  restablecimiento rechazan contraseñas débiles (20 tests nuevos, comprobados con mutación).

### FASE 3 — Seguridad de la aplicación
**Diseño aprobado: aclaración V8** (pagos con instantánea `PaymentAttempt`, reconciliación con Stripe,
congelación, `stock_version`, límites de peticiones, JWT, permisos). Entregas en orden obligatorio:
1. **B0 — congelación de operaciones** (hecho y aprobado, con las correcciones I1–I4). Detalle:
   `docs/fases/FASE-3-B0-congelacion.md` y `docs/fases/FASE-3-B0-correcciones.md`. `OperationsFreeze` (`OFF`/`DRAINING`/`FROZEN`), cerrojo
   consultivo de sesión alrededor de `PaymentIntent.create`, `ExternalPaymentCall`, `FOR SHARE` en
   escrituras de catálogo, `/api/ops/status/` (solo staff) y `ops_freeze`. Versión `phase3-b0`.
2. **Etapa 1 — núcleo de pagos** (hecha, pendiente de revisión): `PaymentAttempt`/`PaymentAttemptItem`/`PaymentIncident`,
   instantánea inmutable, `create-payment-intent` idempotente (IDOR corregido), webhook desde la instantánea,
   pagos tardíos, reconciliación, inventario atómico y orden de bloqueos Cart → PaymentAttempt → Producto.
   Detalle: `docs/fases/FASE-3-etapa1-pagos.md`. Versión `phase3-stage1`.
3. **Resto de V3–V12** (permisos, límites, JWT, HSTS, `stock_version`…): no empezar sin autorización expresa.

Alcance original de la fase:
Autenticación y autorización, IDOR/BOLA, propiedad de carritos y pedidos, confianza del webhook en la
metadata, JWT (blacklist y almacenamiento de tokens), throttling, HSTS, endpoints públicos
(`/api/docs/`, `/api/schema/`), permisos por defecto, seguridad de archivos y entradas.
Actualizar `SECURITY_AUDIT.md`: contiene ✅ que esta auditoría contradice (webhook, rate limiting).

### FASE 4 — Dependencias y cadena de suministro
- npm: auditoría completa (paquetes, rutas de dependencia, versiones vulnerables y corregidas).
  **Prohibido `npm audit fix --force` indiscriminado.**
- Python: verificar los avisos OSV frente a las versiones reales y su impacto en VetShop; no suponer
  que cada aviso es explotable.
- Revisar dependencias transitivas, lockfiles, compatibilidad y el mantenimiento de
  `django-cloudinary-storage` 0.3.0 (funciona con Django 6 en las pruebas, pero no se mantiene desde 2020).
- Actualizaciones controladas, con build y tests después de cada conjunto.
- Precaución de cadena de suministro: preferir versiones con cierto tiempo publicadas y revisar
  mantenedores y scripts de instalación.

### FASE 5 — Stripe y consistencia de pedidos
PaymentIntents, asociación usuario–carrito–PaymentIntent, webhook, idempotencia, creación de pedidos,
manejo de errores y reintentos, consistencia Stripe ↔ BD, pruebas integrales en modo test.
Distinguir `stripe listen` (reenvío local en desarrollo) del webhook público en producción: el
listener local no debe ser requisito en producción.
Reparto con la Fase 3: la Fase 3 cubre la autorización (IDOR, confianza en la metadata); la Fase 5,
la corrección funcional y la robustez del flujo.

### FASE 6 — Recuperación definitiva del historial Git
Ver §9. Recuperar commits legítimos, revisar stashes y ramas históricas, definir la estructura de
ramas, evaluar la limpieza del historial remoto (secretos y commits maliciosos) y evitar reintroducir
código comprometido. Sin cherry-pick, merge, rebase, reset ni force push sin presentar antes los
commits afectados y los riesgos.

### FASE 7 — Calidad y mantenibilidad
Refactorizaciones justificadas, tipado, organización, documentación, cobertura de pruebas.
Mantener la arquitectura actual (organización por features; views / services / selectors).

### FASE 8 — Validación integral
Tests de backend y frontend, lint, builds de producción, Docker, migraciones en PostgreSQL,
autenticación y autorización, carrito y pedidos, Stripe en modo test, webhooks, seguridad,
configuración de producción, revisión del diff completo y documentación.
No afirmar que una vulnerabilidad está corregida sin evidencia y pruebas.

### FASE 9 — Repositorio remoto y despliegue
Solo después de terminar la auditoría, completar la contención (§6.3) y aprobar expresamente la estrategia
(repositorio nuevo o limpieza del actual, eliminación de ramas y workflows maliciosos, publicación).

---

## 8. Hallazgos pendientes

Leyenda: **[C]** confirmado (código o prueba), **[CA]** confirmado por análisis de código pero no
reproducido, **[H]** hipótesis pendiente de verificar.

### 8.1. Tests del backend → RESUELTO en la Fase 2
Todos los fallos y errores de recolección corregidos (ver `docs/fases/FASE-2-tests-y-contrasenas.md`).

### 8.2. Seguridad básica de Django → RESUELTO en la Fase 2
- `AUTH_PASSWORD_VALIDATORS` configurado y probado en registro, cambio y restablecimiento.
- [C] Pendiente (Fase 3): los usuarios existentes con contraseñas débiles siguen funcionando hasta que
  la cambien; decidir si se fuerza un cambio.

### 8.3. Seguridad de la aplicación → Fase 3
- [CA] **IDOR en `CreatePaymentIntentView`**: `PaymentService.create_payment_intent()` acepta cualquier
  `cart_id` sin comprobar que pertenezca a `request.user` (`pedidos/services.py`). El webhook crea el
  pedido con `metadata.user_id` y `metadata.cart_id`.
- [C] `DEFAULT_PERMISSION_CLASSES = AllowAny` (`base.py`): cualquier vista nueva es pública por defecto.
- [C] Throttling desactivado: `DEFAULT_THROTTLE_RATES` está comentado, así que login, registro y reset no tienen límite.
- [C] `BLACKLIST_AFTER_ROTATION=True` sin `rest_framework_simplejwt.token_blacklist` en `INSTALLED_APPS`;
  `LogoutView` no invalida el refresh token. [H] Si la blacklist es necesaria depende de los flujos que se quieran soportar.
- [C] Tokens JWT en `localStorage` (`useAuthStore.ts`): expuestos ante un XSS.
- [C] `/api/docs/` y `/api/schema/` públicos en producción (HTTP 200 en la prueba de la Fase 1).
- [C] HSTS sin configurar (`security.W004`).
- [C] Valores por defecto inseguros o silenciosos: `SECRET_KEY='django-insecure-dummy-key'`,
  `sk_test_dummy`, `whsec_dummy`. El servicio arranca sin avisar si faltan.
- [C] Carrito anónimo identificado solo por el UUID de la cabecera `X-Cart-Session`, expuesta en
  `CORS_EXPOSE_HEADERS`. [H] Riesgo bajo si el UUID es imprevisible; revisar.
- [C] CORS y CSRF con el dominio de Vercel fijo en `prod.py` (`https://vetshop-fullstack.vercel.app`).
- [C] El número de teléfono personal es el valor por defecto de `VITE_WHATSAPP_PHONE` en dos componentes del frontend.
- [C] Vista de login (`CustomTokenObtainPairView`): autentica dos veces (SimpleJWT y
  `UserService.authenticate_user`), registra `LOGIN` dos veces, genera un segundo par de tokens que
  descarta, usa `print()` y silencia excepciones (detectado en la Fase 2).

### 8.4. Stripe y pedidos → Fase 5
- [C] `StripeWebhookView`: `except Exception: pass` devuelve 200 aunque falle la creación del pedido;
  Stripe no reintenta y el cliente queda cobrado sin pedido.
- [C] Idempotencia débil: `Order.stripe_payment_intent_id` sin restricción única; no se guarda el `event.id`.
- [C] Sin metadata (`user_id`, `cart_id`) se devuelve 200 sin hacer nada.
- [C] No se compara `payment_intent.amount` con el total del carrito al crear el pedido.
- [C] `extract_shipping_from_payment_intent` usa `payment_intent["charges"]`, que las versiones recientes
  de la API de Stripe ya no incluyen.
- [C] `@extend_schema` duplicado en `StripeWebhookView`.
- [H] **Incidencia conocida:** "el pago se completa pero el pedido no aparece en Mis pedidos; con `stripe listen`
  funcionaba". El pedido solo se crea en el webhook, así que sin un endpoint público configurado
  (o sin `STRIPE_WEBHOOK_SECRET` correcto) nunca se crea. Es la explicación más probable; verificar.
- Configuración del endpoint: URL `https://<RENDER_EXTERNAL_HOSTNAME>/api/pedidos/webhook/` (barra final
  obligatoria), evento `payment_intent.succeeded`, secreto en `STRIPE_WEBHOOK_SECRET`.

### 8.5. Frontend → Fase 3 / Fase 7
- [C] `BrowserRouter` con redirecciones de hash: `CheckoutForm.tsx` usa `return_url` `/#/success` y
  `axios.ts` redirige a `/#/login`. Con `BrowserRouter` el fragmento no enruta.
- [C] Bundle principal > 500 kB (aviso de Vite).
- [C] El `node_modules` local del usuario procede de Windows (binarios `win32`, sin bits de ejecución):
  en Linux hay que usar `npm ci`. No tocarlo sin autorización.

### 8.6. Dependencias → Fase 4
- [C] `npm audit` (2026-11-23, tras `npm ci` limpio): **13 vulnerabilidades en producción**
  (1 crítica, 10 altas, 2 moderadas) y **25 en total** (2 críticas, 16 altas, 6 moderadas, 1 baja).
- [C] Avisos OSV (consulta del 2026-11-21) para versiones aún fijadas: Django 6.0.3, djangorestframework
  3.16.1, PyJWT 2.12.1, sqlparse 0.5.5, idna 3.11, Pygments 2.19.2, pytest 9.0.2. [H] Explotabilidad
  e impacto real sin evaluar.
- [C] `certifi==2026.11.20` lo fijó la resolución con pocos días de antigüedad: revisar.

### 8.7. Configuración y calidad → Fase 7 (salvo que una fase anterior lo necesite)
- [C] `backend/asgi.py` apunta a `backend.settings` (paquete vacío). No se usa en producción.
- [C] El contenedor se ejecuta como root.
- [C] Avisos de esquema de drf-spectacular: `CartItemSerializer.get_product_main_image`, `subtotal`, `BrandListAPIView`.
- [C] `tienda-veterinaria-backend/package.json` y `package-lock.json` (solo `recharts`) no tienen uso en el backend.
- [C] `SECURITY_AUDIT.md` está desactualizado frente a esta auditoría.
- [C] La vista de registro registra la actividad `REGISTRATION` dos veces (servicio y vista).
- [C] `ComplexPasswordValidator` no define códigos de error y solo informa del primer requisito incumplido.
- [C] `productos/tests.py` es un archivo de plantilla vacío.

---

## 9. Recuperación del historial (objetivo importante → Fase 6)

El usuario quiere recuperar el historial original de VetShop siempre que sea recuperable.

### 9.1. Qué ocurrió (hechos)
- `main` se sustituyó el 2026-04-02 por un commit raíz huérfano (`964b6c0`, renombrando `rama-temporal`
  a `main` y con push forzado). No comparte ancestro con la historia anterior.
- La historia anterior sigue **completa en local** en la rama `codex/analyze-project-architecture-and-context`
  (`19fddfe`): 60 commits desde `f3b06c8` (2025-12-06), incluido el merge del PR #1 (`7b78636`).
- El árbol de `964b6c0` es más reciente que el de `19fddfe` (110 archivos distintos): contiene trabajo
  posterior al último commit de la rama antigua.
- Los 51 hashes del reflog de `origin/main` existen localmente.

### 9.2. Inventario conocido
| Objeto | Estado |
|---|---|
| `19fddfe` y sus 60 commits | Recuperable (rama local) |
| `stash@{0}` `4c86496` | Recuperable (`refs/stash`) |
| `stash@{1}` `c1e0e1c` (+ índice `15bcfdf`) | Recuperable, pero **solo por el reflog del stash**: necesita una referencia de protección |
| `376fdc4`, `9ccc861` (inalcanzables) | Duplicados exactos (mismo patch-id) de `55c69e2` y `563a730`: sin trabajo nuevo |
| `refs/pull/1/head` (remoto) = `2ed2e18` | Presente en local |
| Commits remotos `031f724`, `203fdb0`, `06e5127`, `ci-sync-*` | **Maliciosos o sin valor**: no recuperar |

### 9.3. Fuentes a examinar en la Fase 6
La copia manual completa (solo lectura), reflogs, objetos inalcanzables, stashes, ramas y referencias locales.

### 9.4. Procedimiento (sin ejecutar todavía)
1. Inventario detallado de commits recuperables y su relación con las ramas originales.
2. Evaluación de seguridad de sus cambios: secretos (§6.2) y ausencia de código malicioso.
3. Decidir con el usuario qué contenido de los stashes conservar.
4. Estrategia candidata (a validar): un commit de enlace con el árbol actual y padre `19fddfe`
   (`git commit-tree`), o mantener la historia antigua en una rama de respaldo. Antes de publicar nada,
   rotar secretos y limpiar el historial (p. ej. `git filter-repo`), o empezar en un repositorio nuevo.
5. No recuperar automáticamente commits sospechosos.

---

## 10. Decisiones técnicas registradas

| Decisión | Motivo | Commit |
|---|---|---|
| SMTP configurable por entorno, sin correo personal en el código | Requisito del usuario; Gmail temporal | `ca4afab` |
| En `prod.py`, la falta de SMTP lanza `RuntimeError`, no `ImproperlyConfigured` | `manage.py` absorbe `ImproperlyConfigured` al cargar los settings y el error real quedaba oculto | `f1f6a2a` |
| `prod.py` mantiene `STATICFILES_STORAGE` derivado de `STORAGES` | El `collectstatic` de `django-cloudinary-storage` lee esa variable; sin ella falla con `AttributeError` | `8a86bf2` |
| `collectstatic --upload-unhashed-files` | Copia también los originales, como el comando estándar. No es imprescindible para los archivos con hash y no sube nada a Cloudinary | `8a86bf2` / `f1f6a2a` |
| Dependencias totalmente fijadas; eliminadas 25 sin uso | Reproducibilidad, menos superficie y sin compilador | `f1f6a2a` |
| `react-helmet-async` 3.0.0, no 3.1.0 | Admite React 19 con la misma API; 3.1.0 era muy reciente (precaución de cadena de suministro) | `f1f6a2a` |
| No se añade `--forwarded-allow-ips` a Gunicorn | Probado: `X-Forwarded-Proto` llega a Django y no hay bucle de redirecciones | `f1f6a2a` |
| Configuración de tests propia (`backend/settings/test.py`) en vez de `conftest.py` | Aislamiento de BD, correo, Stripe y Cloudinary aunque el `.env` tenga credenciales reales | Fase 2 |
| `addopts = --ds=…test` + guarda en `conftest.py` | La variable `DJANGO_SETTINGS_MODULE` tenía prioridad sobre `pytest.ini`; la guarda bloquea cualquier BD que no sea SQLite `:memory:` | Fase 2 (corrección) |
| `requirements-dev.txt` separado; `.dockerignore` excluye tests y bytecode (`**/__pycache__`, `**/*.pyc`) | La imagen de producción no debe contener herramientas ni archivos de test; se colaban 87 `.pyc` del equipo local | Previa a la Fase 3 |
| Congelación en BD (`OperationsFreeze`) + cerrojo consultivo de sesión + `ExternalPaymentCall` | Una variable de entorno exige reiniciar y deja instancias antiguas sin congelar; el cerrojo demuestra el drenaje de llamadas a Stripe y PostgreSQL lo libera si el proceso muere | Fase 3 B0 |
| `backend.settings.pg_concurrency` (no `test_postgres`) | `test_*.py` lo recogía pytest como archivo de tests | Fase 3 B0 |
| Comprobación previa sin bloqueo en `create-payment-intent` | Permite verificar la congelación con una petición inocua; la garantía es el cerrojo | Fase 3 B0 |
| El pedido sale solo de `PaymentAttemptItem`; una llamada `create` en curso de otra petición se espera (15 s/10 s) en vez de repetirse | Evita dos llamadas simultáneas con la misma clave; tras una caída el reintento puede esperar hasta 10 s | Fase 3 Etapa 1 |
| Las escrituras del carrito toman el bloqueo del `Cart` | Serializan con el pago y el webhook (primer eslabón del orden global) | Fase 3 Etapa 1 |
| Las acciones del admin sobre pagos son vistas POST propias (`…/accion/<acción>/`), con fichas de solo lectura y sin hooks transaccionales; `ensure_no_open_transaction()` protege los servicios que llaman a Stripe | `ModelAdmin.changeform_view` envuelve todo POST en `transaction.atomic`: Stripe se llamaría con bloqueos retenidos y los efectos «tras el commit» ocurrirían antes | Fase 3 A-02 |
| `ops_freeze repair` recrea la fila solo en `FROZEN` y tras obtener el cerrojo exclusivo | Sin fila el sistema ya está cerrado; recrearla en `OFF` lo abriría sin decisión explícita, y `FROZEN` debe seguir significando drenaje demostrado | Fase 3 B0 (correcciones) |
| La red de seguridad libera solo los cerrojos anotados de B0 | `pg_advisory_unlock_all()` en cada petición costaba un viaje a Neon y liberaría cerrojos consultivos ajenos | Fase 3 B0 (correcciones) |
| `UserService.validate_password_strength(password, user=None)` | Sin el usuario, `UserAttributeSimilarityValidator` no puede actuar | Fase 2 |
| Ignorar las diferencias de EOL en los commits (contenido LF en el índice) | Evitar normalización masiva no autorizada | todos |

---

## 11. Variables de entorno (nombres; nunca valores)

Detalle en `tienda-veterinaria-backend/README.md` y `tienda-veterinaria-frontend/README.md`.

- **Render (backend), obligatorias:** `SECRET_KEY` (**no** `DJANGO_SECRET_KEY`), `DATABASE_URL`,
  `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET`, `STRIPE_SECRET_KEY`,
  `STRIPE_WEBHOOK_SECRET`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `FRONTEND_URL`.
  Render define `RENDER_EXTERNAL_HOSTNAME` y `PORT`.
  Opcionales: `DEFAULT_FROM_EMAIL`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USE_TLS`, `WEB_CONCURRENCY`.
- **Vercel (frontend):** `VITE_API_BASE_URL` (obligatoria, terminada en `/api`), `VITE_STRIPE_PUBLIC_KEY`
  (obligatoria), `VITE_WHATSAPP_PHONE` (opcional).
- `DEBUG` no se lee del entorno: es `True` en `dev.py` y `False` en `prod.py`.
- Pendiente de confirmar por el usuario: que Render use `SECRET_KEY` y que el dominio de Vercel coincida con CORS.

---

## 12. Formato de los informes

Para cada hallazgo: **Hallazgo**, **Evidencia** (archivo, línea, comando o resultado), **Severidad**
(crítica, alta, media, baja, informativa), **Impacto**, **Estado** (confirmado, probable, pendiente de
verificación, falso positivo), **Solución recomendada**, **Riesgos de la solución**, **Pruebas necesarias**
y **Autorización** requerida.

Al terminar una fase, informar: qué se hizo, archivos modificados, verificaciones y resultados
(superadas, fallidas y no realizadas), riesgos pendientes, rama y commit creado.

No presentar sospechas como vulnerabilidades confirmadas.

---

## 13. Criterios de decisión

Prioridad: 1) seguridad real, 2) integridad de datos, 3) corrección funcional, 4) estabilidad,
5) compatibilidad, 6) mantenibilidad, 7) simplicidad, 8) rendimiento cuando haya un problema medible.

Explicar las alternativas cuando haya varias razonables. Evitar cambios cosméticos. No sacrificar
funcionalidades por una mejora teórica.

---

## 14. Regla final

**Preservar primero, comprender después, proponer una solución y modificar únicamente con autorización.**

El objetivo no es reescribir VetShop, sino dejar la aplicación existente más segura, estable, mantenible
y presentable como portfolio profesional, sin perder funcionalidades ni trabajo previo.
