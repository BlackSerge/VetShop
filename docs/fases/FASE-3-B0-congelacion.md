# Fase 3 — B0: congelación de operaciones (versión preparatoria)

Fecha: 2026-11-24. Diseño aprobado: aclaración V8 de la Fase 3. Identificador de versión: `phase3-b0`
(`backend/release.py`).

B0 es una versión independiente que se despliega **antes** que la implementación principal de la
Fase 3. Su único objetivo es poder **congelar de forma verificable** los pagos y las escrituras de
catálogo durante el despliegue principal. Con la congelación en `OFF` no cambia ningún
comportamiento funcional.

## Qué incluye

| Pieza | Archivo | Función |
|---|---|---|
| `OperationsFreeze` | `operaciones/models.py` | Fila única (`id = 1`, restricción `operations_freeze_singleton`) con el estado `OFF` / `DRAINING` / `FROZEN`, quién y cuándo. La crea la migración `operaciones/0001_initial`. Si falta, el sistema se comporta como congelado |
| Transiciones | `operaciones/freeze.py` (`FreezeService`) | `begin` (OFF → DRAINING), `complete` (DRAINING → FROZEN solo tras obtener el cerrojo exclusivo), `unfreeze` (→ OFF). Idempotentes |
| Cerrojo de llamadas externas | `operaciones/freeze.py` (`external_operation_gate`) | Cerrojo consultivo **de sesión compartido** de PostgreSQL alrededor de `PaymentIntent.create`. El estado se lee después de obtenerlo |
| Tickets | `pedidos/models.py` (`ExternalPaymentCall`), `pedidos/external_calls.py` | Registro confirmado **antes** de la petición HTTP y cerrado después: `succeeded`, `rejected_pre_execution`, `indeterminate`. Si el proceso muere queda `in_flight` |
| Escrituras locales | `operaciones/guards.py` | API de administración (categorías, productos, imágenes), admin de Django (productos, categorías, imágenes en línea) y comandos `migrate_products_from_json` y `reupload_to_cloudinary` |
| Estado | `GET /api/ops/status/` (`operaciones/views.py`) | Solo staff, `Cache-Control: no-store`, fuera del esquema OpenAPI |
| Control | Admin de Django (solo superusuarios) y `python manage.py ops_freeze status\|begin\|complete\|off\|repair` | Activar, completar y retirar la congelación; recrear la fila si falta |
| Red de seguridad | `operaciones/apps.py` | Al terminar la petición se liberan solo los cerrojos de B0 que una ruta de error no liberó (anotados por conexión) |

## Cómo funciona

### Escrituras locales
Cada escritura protegida abre una transacción y lee la fila de congelación con `SELECT … FOR SHARE`
antes de escribir. `begin()` toma la misma fila con `SELECT … FOR UPDATE` y por tanto **espera** a
las escrituras en curso. Resultado: una escritura se confirma antes de `DRAINING`, o lo ve y se
rechaza (503 en la API, 403 en el admin de Django, error en los comandos). Django 6 no ofrece
`FOR SHARE` en el ORM: se usa una consulta SQL parametrizada (en SQLite, lectura simple).

### Llamadas externas a Stripe
1. Antes de llamar a Stripe se toma el cerrojo consultivo **compartido** (clave `734100201`) y
   después se lee el estado. Si no es `OFF`, se suelta y se responde 503 sin llamar a Stripe.
2. Se inserta y confirma el ticket `ExternalPaymentCall` (`in_flight`, con el `pg_backend_pid`).
3. Se hace la llamada HTTP **manteniendo el cerrojo**. El cerrojo es de sesión: sobrevive al commit
   del ticket y cubre toda la llamada.
4. Se cierra el ticket y se suelta el cerrojo en un `finally`.

`complete()` toma el cerrojo **exclusivo**, que PostgreSQL solo concede cuando ninguna sesión tiene
el compartido. Por eso `FROZEN` demuestra que terminó toda llamada iniciada con el estado `OFF`.

**Precisión respecto a la V8.** El invariante comprobado no es que «cada llamada empieza antes del
commit de `DRAINING`», sino lo siguiente: toda llamada a Stripe la hace una petición que leyó `OFF`
teniendo ya el cerrojo compartido; ninguna petición que lea el estado después del commit de
`DRAINING` llama a Stripe; y `FROZEN` solo se alcanza cuando todas esas llamadas han terminado.

Además, `create-payment-intent` hace una **comprobación previa sin bloqueo** al empezar: si el estado
no es `OFF`, responde 503 antes de validar el carrito. Así una petición inocua (sin carrito) sirve
para comprobar la congelación durante el despliegue. La garantía sigue siendo el cerrojo.

### Caídas
- **Muere una petición durante la llamada:** PostgreSQL cierra su sesión y libera el cerrojo, así
  que el drenaje no se queda bloqueado. El ticket queda `in_flight` y `/api/ops/status/` lo muestra
  como huérfano (abierto, sin sesión con el cerrojo). Su resultado es indeterminado.
- **Muere el proceso que activaba la congelación:** el estado queda en `DRAINING`, que ya bloquea
  todo lo nuevo. Se repite «Completar congelación».
- **El drenaje no termina en el plazo:** `complete()` no cambia nada, el estado sigue en `DRAINING` e
  informa de las sesiones que tienen el cerrojo. Desde el admin el plazo es de 20 s, por debajo del
  límite de 30 s de Gunicorn, y la acción se puede repetir. Desde el comando es de 120 s. La espera
  por la fila también está acotada (`lock_timeout`; ver `FASE-3-B0-correcciones.md`).

### Lo que no se congela
El webhook de Stripe (sigue registrando cobros y creando pedidos), la navegación pública, el
carrito, el login, la consulta de pedidos y las reseñas.

## Uso durante el despliegue (Etapa 0 del procedimiento de la V7/V8)

1. Desplegar B0 con la congelación en `OFF` y comprobar en `GET /api/ops/status/` que
   `release = "phase3-b0"` (la Etapa 1 lo cambia a `phase3-stage1`).
2. Admin de Django → «Congelación de operaciones» → acción **1. Iniciar congelación**.
3. Acción **2. Completar congelación**. Si sigue en `DRAINING`, repetirla.
4. Comprobaciones con peticiones inocuas (si no hubiera congelación, no modificarían nada):

   | Petición | Con `FROZEN` | Con `OFF` |
   |---|---|---|
   | `GET /api/ops/status/` (staff) | `freeze.state = FROZEN`, `release` esperado | — |
   | `POST /api/pedidos/create-payment-intent/` con una cuenta de prueba **con el carrito vacío** | 503 | 400 «carrito vacío», sin llamar a Stripe (con B0 solo: 404 sin `cart_id`) |
   | `PATCH /api/productos/admin/items/<slug>/` con `{}` | 503 | 200 sin cambios |
   | `POST /api/pedidos/webhook/` sin firma | 400 (el webhook no está congelado) | 400 |

5. Para reanudar: acción **3. Descongelar**.

## Verificaciones realizadas

Todas en contenedores `python:3.12-slim`, con el código montado en solo lectura, el `.env` real
enmascarado por un archivo vacío y sin credenciales reales.

| Verificación | Resultado |
|---|---|
| Suite completa en SQLite, `DJANGO_SETTINGS_MODULE` sin definir | 167 passed, 7 skipped (los de PostgreSQL) |
| Suite completa en SQLite con `DJANGO_SETTINGS_MODULE=backend.settings.prod` | Igual, `settings: backend.settings.test (from option)` |
| Pruebas de B0 en SQLite (`operaciones/test_freeze.py`) | 40 passed |
| Concurrencia en PostgreSQL 16 aislado, red Docker interna sin internet (`operaciones/test_freeze_postgres.py`) | 7 passed: F10, F11, F12, F13, F14, F15 y M9 |
| Mutación (a): sin cerrojo consultivo | Fallan F10 y M9 |
| Mutación (b): sin `FOR SHARE` | Falla F13 |
| Migraciones en PostgreSQL: aplicar → `operaciones zero` + `pedidos 0001` → aplicar | Correcto; la fila se recrea en `OFF`; la restricción rechaza `id = 2` |
| `manage.py check` (test, dev, prod) y `makemigrations --check` | Sin problemas ni cambios pendientes |
| Imagen Docker real (Gunicorn, `prod`, PostgreSQL con SSL, `CONN_MAX_AGE = 600`) | Arranca; ciclo OFF → DRAINING → FROZEN → OFF con `ops_freeze`; las comprobaciones de la tabla anterior dan los resultados esperados; parada ordenada (código 0); la imagen no contiene `pg_concurrency.py`, `test.py` ni los tests |

### Pruebas de concurrencia (PostgreSQL)
- **F10:** con una llamada a Stripe en curso, `begin()` pasa a `DRAINING`. Una petición nueva recibe
  503 sin llamar a Stripe. `complete()` no llega a `FROZEN` mientras la llamada sigue y lo consigue al
  terminar.
- **F11:** una sesión independiente con el cerrojo se cierra (muerte del proceso). El cerrojo se
  libera, el ticket aparece como huérfano y `complete()` termina.
- **F12:** si el proceso que activaba muere en `DRAINING`, todo sigue bloqueado y la acción se puede
  reanudar.
- **F13:** una escritura de producto en curso hace esperar a `begin()` y se confirma antes. Las
  escrituras posteriores reciben 503.
- **F14:** tras `FROZEN`, ninguna petición llega a Stripe.
- **F15:** con conexiones persistentes no queda ningún cerrojo tras errores ni tras éxitos, la
  conexión se reutiliza y la red de seguridad libera un cerrojo «olvidado».
- **M9:** 10 pagos simultáneos y una activación de la congelación. Cada respuesta es 200 o 503; cada
  200 corresponde a una llamada que terminó antes de `drained_at`; no quedan tickets abiertos; tras
  `FROZEN` no hay llamadas nuevas.

Cómo ejecutarlas (servidor PostgreSQL local y desechable, en una red sin salida a internet):

```bash
VETSHOP_ALLOW_PG_CONCURRENCY_TESTS=1 \
VETSHOP_CONCURRENCY_DB_URL=postgres://<usuario>:<clave>@vetshop-concurrency-pg:5432/vetshop_concurrency \
pytest --ds=backend.settings.pg_concurrency -m postgres
```

`conftest.py` solo admite PostgreSQL con ese módulo de configuración, la variable activada, un host
de la lista local (`vetshop-concurrency-pg`, `localhost`, `127.0.0.1`) y una base de datos cuyo
nombre empiece por `vetshop_concurrency`. En cualquier otro caso sigue exigiendo SQLite en memoria.

## Cambios respecto al diseño aprobado
- **Nombre de la configuración:** `backend.settings.pg_concurrency` en lugar de `test_postgres`. El
  nombre `test_*.py` hacía que pytest lo recogiera como archivo de pruebas.
- **Comprobación previa sin bloqueo** en `create-payment-intent`. Necesaria para que la petición de
  verificación aprobada dé 503 con la congelación activa: sin ella el flujo actual responde 404 al
  validar el carrito antes de llegar al cerrojo.
- **Plazo de `complete()`:** 20 s desde el admin (límite de Gunicorn) y 120 s desde el comando.

## Riesgos residuales
- Los cerrojos consultivos solo existen en PostgreSQL. En SQLite se prueba la lógica, no la
  concurrencia.
- Un PaymentIntent creado antes de congelar puede cobrarse durante la congelación, porque el
  navegador ya tiene su `client_secret`. El webhook lo registra. Los creados por B0 siguen el flujo
  antiguo, sin `PaymentAttempt`, así que antes de la Etapa 1 hay que revisarlos y cancelarlos a mano
  en el panel de Stripe.
- `reupload_to_cloudinary` sube a Cloudinary antes de la escritura protegida: si la congelación
  llega entre ambas, la imagen queda subida pero no enlazada.
- La comprobación de instancias sigue dependiendo del estado del despliegue que informa Render (ver
  la V7 §5). `RENDER_GIT_COMMIT` y `RENDER_INSTANCE_ID` se muestran si existen, pero no se ha
  verificado que Render los proporcione.
- B0 no corrige el IDOR de pagos (V1) ni el resto de la Fase 3: eso es la implementación principal.
