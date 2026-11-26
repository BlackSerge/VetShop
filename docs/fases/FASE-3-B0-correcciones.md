# Fase 3 — B0: correcciones de la revisión (I1–I4)

Fecha: 2026-11-26. Parte de `d097e11` (B0). Corrige los cuatro hallazgos importantes de la
revisión de B0 y limpia comentarios. No cambia el diseño V8, el esquema de base de datos (sin
migraciones nuevas) ni el contrato de la API. Variables de entorno afectadas: ninguna.
Identificador de versión: sigue siendo `phase3-b0`. B0 no se ha desplegado.

## I1. Espera acotada por la fila de congelación

**Problema.** `begin()`, `complete()` y `unfreeze()` toman la fila con `FOR UPDATE`, y esa espera
no tenía límite. Una escritura larga con la fila en `FOR SHARE` podía bloquear la acción del admin
hasta que Gunicorn matara el worker (30 s). Un ejemplo es la subida de una imagen a Cloudinary, que
ocurre dentro de la transacción protegida. Además, el `timeout` de `complete()` solo limitaba la
espera del cerrojo consultivo.

**Solución** (`operaciones/freeze.py`):
- Las tres transiciones abren la transacción con
  `SELECT set_config('lock_timeout', '<ms>', true)` (equivale a `SET LOCAL`). En PostgreSQL deben
  ejecutarse fuera de otra transacción, para que el límite no afecte a quien llama.
- Plazos:

  | Transición | Espera máxima por la fila |
  |---|---|
  | `begin()` y `unfreeze()` | `ROW_LOCK_TIMEOUT` = 10 s (parámetro `lock_timeout`; en el comando, `--lock-timeout`) |
  | `complete()` | Lo que queda de su `timeout`, con un mínimo de `MIN_ROW_LOCK_WAIT` = 1 s |

  La duración total de `complete()` queda acotada por `timeout + 1 s`: desde el admin, 21 s, por
  debajo de los 30 s de Gunicorn.
- Si el plazo se agota (SQLSTATE `55P03`), se lanza `FreezeLockTimeout`: no se cambia nada y el
  cerrojo exclusivo se libera. El admin lo muestra como mensaje de error y el comando como
  `CommandError`. En ambos casos se puede reintentar.

## I2. Red de seguridad sin `pg_advisory_unlock_all()`

**Problema.** El receptor de `request_finished` ejecutaba `pg_advisory_unlock_all()` en cada
petición, aunque no hubiera usado el cerrojo. Eso suponía un viaje más a Neon por petición, ruido en
el log si la base de datos fallaba y la liberación de cualquier otro cerrojo consultivo de la sesión.

**Solución.**
- Cada vez que B0 obtiene un cerrojo (compartido o exclusivo), lo anota en la conexión de Django
  junto con la sesión de PostgreSQL a la que pertenece. Al liberarlo normalmente, borra la anotación.
- Al terminar la petición, el receptor solo actúa si queda algo anotado. En ese caso libera
  **únicamente** esos cerrojos (`pg_advisory_unlock_shared` / `pg_advisory_unlock` de la clave de B0)
  y deja constancia en el log.
- Si la conexión se cerró, la anotación se descarta: PostgreSQL ya liberó los cerrojos.
- Si la liberación falla, la anotación se conserva para reintentar.
- La liberación del exclusivo en `complete()` también está protegida (antes, un fallo ocultaba el
  resultado). Esto resuelve además el menor M3.

## I3. `ops_freeze repair`

**Problema.** Si faltaba la fila singleton, el sistema quedaba cerrado, como se diseñó, pero no
había forma de recuperarlo sin SQL manual:
- el admin no mostraba ninguna fila;
- `begin`, `off` y `complete` fallaban con `DoesNotExist`;
- `complete()` llegaba a responder «ya estaba congelado».

**Solución.**
- `FreezeService.repair()` y `python manage.py ops_freeze repair [--reason …] [--timeout …]`:
  - Si la fila existe, **no la modifica** y solo informa de su estado.
  - Si falta, toma antes el cerrojo **exclusivo**, igual que `complete()`, y la crea **solo en
    `FROZEN`**, con `drained_at`, el motivo y el actor. Nunca la crea en `OFF`: para reanudar hace
    falta un `ops_freeze off` explícito.
  - Si no obtiene el cerrojo en el plazo (hay llamadas a Stripe en curso), no crea nada y el
    sistema sigue cerrado. El comando termina con error e indica qué sesiones tienen el cerrojo.
  - Dos `repair` simultáneos crean la fila una sola vez: los serializa el cerrojo exclusivo, y una
  `IntegrityError` se trata como «ya existe».
- Con la fila ausente, `begin()`, `complete()` y `unfreeze()` lanzan `FreezeRowMissing`, y el
  comando y el admin remiten a `ops_freeze repair`.
- `ops_freeze status` muestra `row_present`.
- La operación queda registrada en el log (`CRITICAL`) y en la propia fila.

## I4. Identificador de Stripe en `ExternalPaymentCall`

**Problema.**
- Si algo fallaba después de que Stripe respondiera con éxito, el ticket se marcaba
  `indeterminate` y se perdía el `stripe_object_id`.
- Si fallaba el cierre del ticket, la excepción de la base de datos sustituía a la original.

**Solución** (`pedidos/external_calls.py`):

| Situación | Ticket | Excepción |
|---|---|---|
| Stripe responde y el cierre funciona | `succeeded` + id | — |
| Stripe responde y después falla otra cosa | `succeeded` + id + `error_class` del fallo posterior (el PaymentIntent existe) | Se propaga la original |
| Error de Stripe | `rejected_pre_execution` o `indeterminate`, como antes | Se propaga la original |
| No se puede cerrar el ticket (BD no disponible) | Queda `in_flight` (indeterminado, nunca «fallo seguro») | Tras un error de Stripe, la original. Tras un éxito, la de la base de datos (la petición responde con error) |
| Interrupción del proceso (`BaseException`) | Queda `in_flight` | Se propaga |

Cuando el ticket queda `in_flight` por un fallo o una interrupción, el log `pedidos.external_calls`
registra el id del ticket, `kind`, `user_id`, `cart_id`, `db_backend_pid` y el `stripe_object_id`
conocido. Nunca registra el `client_secret`. Ese log es la única constancia para la reconciliación
cuando la base de datos no está disponible: **no hay garantía de persistencia sin base de datos**, y
si el proceso muere sin llegar a escribir el log, solo queda el ticket `in_flight`.

## Limpieza de comentarios

Se aplicó la clasificación de la revisión:
- **Eliminados:** separadores decorativos de `freeze.py`, docstrings evidentes (`assert_writes_allowed`,
  el receptor, `OperationsFrozenError`, el módulo `guards.py`, `OpsStatusView`,
  `pytest_collection_modifyitems`) y la narración «B0:» de `pedidos/services.py`.
- **Acortados:** el docstring del módulo `freeze.py` (sin «(B0, Fase 3)»), el de `external_calls.py`
  (sin el ejemplo de uso), `FreezeGuardedWriteMixin` (solo el orden autenticación → congelación), la
  comprobación previa de `services.py` (2 líneas) y `release.py`. El comentario de
  `migrate_products_from_json.py` quedó reformulado como advertencia.
- **Conservados:** los comentarios sobre invariantes (fallo en cerrado, lectura tras el cerrojo,
  `FOR UPDATE` frente a `FOR SHARE`, `FROZEN` solo con el exclusivo), la configuración de pruebas y la
  barrera de `conftest.py`.

## Verificaciones

Todas en contenedores `python:3.12-slim`, con el código montado en solo lectura, el `.env` real
enmascarado por un archivo vacío y sin credenciales reales.

| Verificación | Resultado |
|---|---|
| Suite completa en SQLite, `DJANGO_SETTINGS_MODULE` sin definir | 188 passed, 18 skipped (los de PostgreSQL). Antes: 167 / 7 |
| Suite completa en SQLite con `DJANGO_SETTINGS_MODULE=backend.settings.prod` | 188 passed, 18 skipped |
| `operaciones/test_freeze.py` (SQLite) | 61 passed: las 40 anteriores y 21 nuevas |
| `operaciones/test_freeze_postgres.py` en PostgreSQL 16, red Docker `--internal` | 18 passed: las 7 anteriores (F10–F15, M9) y 11 nuevas |
| `manage.py check` (test, dev, prod) y `makemigrations --check` | Sin problemas ni cambios |
| `ops_freeze` real sobre PostgreSQL migrado: borrar la fila con `psql` → `status` → `off` / `complete` → `repair` ×2 → `off` | `row_present: false` y estado `FROZEN`; `off` y `complete` fallan remitiendo a `repair`; el primer `repair` la crea en `FROZEN`, el segundo no la modifica; `off` reanuda |

Pruebas nuevas en PostgreSQL:
- **I1:** `begin()` detrás de una escritura larga real de la API abandona a los 0,5 s sin cambios; al
  terminar la escritura, funciona. `unfreeze()` frente a una fila con `FOR SHARE` hace lo mismo.
  `complete()` con un drenaje tardío y la fila bloqueada termina en menos de `timeout + 1 s`, deja el
  estado en `DRAINING` y libera el exclusivo.
- **I2:**
  - En una petición real de pago con la liberación anulada, `request_finished` libera el cerrojo de
    B0 y conserva otros dos cerrojos consultivos de la misma sesión (otra clave y la forma de dos
    enteros). La conexión persistente se reutiliza.
  - Una petición normal ejecuta un único `pg_advisory_unlock_shared` y ningún `unlock_all`; el
    receptor no hace consultas si no hay nada anotado.
  - Si la conexión se cierra, la anotación se descarta sin errores.
- **Transiciones concurrentes:** dos `begin`, dos `complete` (solo uno «drena»), `unfreeze` frente a
  `begin` y `complete` frente a `unfreeze`. El estado final siempre es coherente y no queda ningún
  cerrojo.
- **I3:**
  - Sin la fila, pagos y escrituras responden 503 sin llamar a Stripe, y las transiciones lanzan
    `FreezeRowMissing`.
  - Con una llamada externa en curso, `repair` no crea la fila (tampoco desde el comando); al
    terminar la llamada, la crea en `FROZEN`. No sobrescribe una fila existente, y tres `repair`
    simultáneos la crean una sola vez.
- **Admin de Django y comandos en PostgreSQL:**
  - `save_model` del admin de productos con `FOR SHARE` real: `begin()` espera y la escritura en
    curso se confirma; después, `PermissionDenied` y sin permisos de edición.
  - `migrate_products_from_json`: la congelación espera al producto en curso, el comando se detiene
    en el siguiente y solo se confirma uno.
  - `reupload_to_cloudinary` se rechaza.

Pruebas SQLite nuevas: fila ausente y `repair` (incluido el comando y que nunca sobrescribe en
`OFF`, `DRAINING` ni `FROZEN`), `FreezeLockTimeout` en las tres acciones del admin y del comando,
`--lock-timeout`, y los cuatro casos de I4 de la tabla anterior.

### Mutaciones (código copiado al scratchpad; el repositorio no se modificó)

| Mutación | Resultado |
|---|---|
| Sin `lock_timeout` | Falla la prueba de `begin` de I1. Las de `unfreeze` y `complete` se quedan bloqueadas indefinidamente detrás de la fila (se detuvieron a mano tras 10 min): es el defecto que corrige I1 |
| El receptor vuelve a `pg_advisory_unlock_all()` | Falla la prueba de I2 que conserva los demás cerrojos |
| `repair` sin exigir el cerrojo exclusivo | Falla la prueba de I3 en PostgreSQL |
| `repair` crea la fila en `OFF` | Fallan 2 pruebas SQLite |
| Se pierde el id tras el éxito de Stripe | Falla la prueba de I4 |
| `complete()` vuelve a usar `read_state()` | Fallan 2 pruebas SQLite («ya congelado» sin fila) |

## No realizado y riesgos pendientes

- **No se repitió el ensayo con la imagen Docker real (Gunicorn, `prod`, SSL).** Los cambios no
  afectan al arranque ni a la configuración; se probaron con el cliente de test de Django, que
  dispara `request_finished`. El efecto de matar un worker por el límite de Gunicorn solo se ha
  razonado, no reproducido.
- Las pruebas del admin de Django en PostgreSQL llaman a `save_model` directamente, no mediante el
  formulario HTTP completo. Los permisos y el 403 por HTTP siguen cubiertos en SQLite.
- Los menores de la revisión siguen pendientes: M1 (doble lectura en la comprobación previa),
  M2 (`changed_by` de `complete()` desde el comando), M4, M5, M6, M7 y M8. M3 quedó resuelto con I2.
- Si una ruta futura toma un cerrojo de la clave de B0 sin pasar por `freeze.py`, la red de seguridad
  ya no lo liberará: hay que usar siempre `external_operation_gate()` o `FreezeService`.
- `FreezeService.begin()`, `unfreeze()` y `repair()` rechazan ejecutarse dentro de una transacción en
  PostgreSQL, como ya hacía `complete()`. El admin y el comando no las ejecutan dentro de una.
