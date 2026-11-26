# Fase 3 — Etapa 1: núcleo de pagos (diseño V8)

Fecha: 2026-11-26. Parte de `40ecb71`. Identificador de versión: `phase3-stage1` (`backend/release.py`).
Resuelve V1 (IDOR en `create-payment-intent`), V2 (importe pagado frente al pedido), la idempotencia de
los PaymentIntents, los pagos tardíos y múltiples, y el descuento atómico de inventario. **No** incluye el
resto de V3–V12 (permisos, límites de peticiones, JWT, HSTS, `stock_version`, etc.), los reembolsos
(Fase 5) ni cambios de frontend. Variables de entorno afectadas: ninguna.

## Resumen del flujo

1. `POST /api/pedidos/create-payment-intent/` toma **siempre** el carrito de `request.user`. Un `cart_id`
   ajeno, inexistente o malformado responde 404 sin llamar a Stripe. Importes, precios y productos del
   cuerpo se ignoran.
2. Con el bloqueo del `Cart` se decide qué hacer con los intentos existentes (reutilizar, cancelar,
   reconciliar, bloquear o crear) y, si procede, se persiste una **instantánea** (`PaymentAttempt` +
   `PaymentAttemptItem`) con los precios recalculados en el servidor.
3. Fuera de cualquier transacción se llama a `PaymentIntent.create` con la clave de idempotencia
   `vetshop-attempt-<public_id>`, a través de `external_operation_gate` y `ExternalPaymentCall` (B0). El
   `client_secret` solo se devuelve después de guardar el id del PaymentIntent.
4. El webhook `payment_intent.succeeded` localiza el intento, valida importe, divisa y metadatos, y crea
   el pedido **solo desde la instantánea**. Responde 500 mientras no quede un estado final registrado.

## Modelos (`pedidos/models.py`, migración `0003_payment_attempts`)

- **`PaymentAttempt`**: `public_id` (UUID, clave de idempotencia), usuario, carrito (`SET_NULL`),
  `stripe_payment_intent_id` (único, nulo), `amount_cents`, `currency`, `total`, `items_signature`
  (SHA-256), `status`, `may_fulfill`, `failure_reason`, `cancel_requested_reason`,
  `superseded_by_order`, `cancel_on_discovery`, `order` (OneToOne, `SET_NULL`), `reconciling_since`,
  contadores `stripe_calls_started / _rejected_pre_execution / _indeterminate / _succeeded` con
  `stripe_first_call_at` y `stripe_last_call_at`, el cobro (`paid_amount_cents`, `paid_currency`,
  `paid_at`) y la resolución (`resolution_status`, `resolution_kind`, `resolution_note`,
  `uncertainty_acknowledged`, `resolved_by`, `resolved_at`).
- **`PaymentAttemptItem`**: `product` (`SET_NULL`), `product_id_snapshot` (sin clave foránea),
  `product_name`, `sku`, `regular_price`, `unit_price`, `quantity`, `line_total`.
- **`PaymentIncident`**: anomalías para revisión (`kind`, `attempt`, `stripe_payment_intent_id`, importe,
  `details` sin secretos, `status`, resolución).
- **`ExternalPaymentCall.attempt`** (FK nula): vincula el ticket de B0 con el intento.
- `Order` y `OrderItem` no cambian. `Order.PENDING` no se reutiliza.

Restricciones en la base de datos (verificadas en PostgreSQL y SQLite):

| Restricción | Garantiza |
|---|---|
| Única condicional `paymentattempt_one_fulfillable_per_user` | Como mucho un intento con `may_fulfill` y estado `CREATING`/`PENDING`/`RECONCILING`/`CANCELLING` por usuario |
| Comprobación `paymentattempt_may_fulfill_matches_status` | `may_fulfill` es verdadero exactamente en esos cuatro estados |
| `paymentattempt_amount_positive`, `paymentattempt_status_valid` | Importe positivo y estado válido |
| Única `stripe_payment_intent_id`, OneToOne `order` | Un PaymentIntent y un pedido como máximo por intento |
| `paymentattemptitem_unique_product`, `..._quantity_positive` | Una línea por producto y cantidad positiva |
| Única `paymentincident_unique_pi_kind` | Un webhook repetido no duplica la incidencia |
| Única `paymentincident_one_open_group_per_user` | Una incidencia `multiple_attempts_paid` abierta por usuario |

## Estados y transiciones

| Estado | `may_fulfill` | ¿Bloquea nuevos pagos? | Notas |
|---|---|---|---|
| `CREATING` | sí | sí | Instantánea persistida; el PaymentIntent puede no existir todavía |
| `PENDING` | sí | sí | Tiene id y `client_secret` entregable |
| `RECONCILING` | sí | sí | Respuesta de `create` indeterminada con la ventana vencida o un 500 guardado |
| `CANCELLING` | sí | sí | Cancelación solicitada; todavía puede generar el único pedido |
| `CANCELLING_SUPERSEDED` | no | sí | Otro intento ya generó el pedido; si se cobra, nunca crea pedido |
| `ABANDONED` | no | no | Decisión administrativa excepcional; un cobro tardío vuelve a bloquear |
| `COMPLETED` / `CANCELLED` / `FAILED` | no | no | Terminales |
| `PAID_UNFULFILLED` | no | sí, mientras la resolución esté abierta | Cobrado sin pedido |

- `CANCELLED` solo con `status == "canceled"` confirmado por Stripe.
- `FAILED` solo si `stripe_calls_started == stripe_calls_rejected_pre_execution` (Stripe nunca fue
  llamado o rechazó todo sin ejecutar). Una llamada iniciada sin desenlace registrado (proceso muerto)
  cuenta como indeterminada.
- Un usuario también queda bloqueado por incidencias abiertas: `paid_after_*`, `duplicate_payment_intent`,
  `candidate_paid`, `multiple_attempts_paid`, `cancel_unconfirmed`, `unexpected_pi_status`.

Decisión al pedir un pago (`_plan`, con Cart → intentos bloqueados):

| Situación | Acción |
|---|---|
| Cobro sin resolver o incidencia de cobro abierta | 409, sin Stripe |
| `CREATING` | Retomar ese intento con **su** instantánea (aunque el carrito haya cambiado) |
| `PENDING` con la misma firma | `retrieve` y devolver el mismo `client_secret` |
| `PENDING` con otra firma | `CANCELLING` (`content_changed`) → cancelar en Stripe → solo si confirma `canceled` se crea el nuevo |
| `RECONCILING` / `CANCELLING` / `CANCELLING_SUPERSEDED` | Intentar avanzar; si sigue sin certeza, 409 |
| Nada bloquea | Validar carrito y crear el intento |

## Instantánea y firma

Precios con `Producto.get_precio_actual` (propiedad, no método), cuantizados a 2 decimales con
`Decimal`; `amount_cents` sin coma flotante; USD; importe mínimo 50 centavos (si no, 400 sin Stripe). Se
actualiza `CartItem.price` cuando está obsoleto. La firma es el SHA-256 de un JSON canónico:
líneas ordenadas por `product_id_snapshot` con `[id, cantidad, precio con 2 decimales]`, más divisa e
importe. El webhook la recalcula desde las líneas persistidas y rechaza la manipulación
(`signature_mismatch`).

## Idempotencia y llamadas a Stripe

- Clave `vetshop-attempt-<public_id>`; los parámetros salen solo de la instantánea.
- Timeout de 8 s, `max_network_retries=0`; **una** llamada `create` por petición del usuario.
- `stripe_calls_started`, `stripe_first_call_at` y `stripe_last_call_at` se confirman **en la misma
  transacción que inserta el ticket** y antes de la petición HTTP. El cerrojo consultivo de B0 se
  mantiene hasta guardar el id del PaymentIntent.
- Pasadas 23 h desde `stripe_first_call_at` no se vuelve a llamar a `create`: el intento pasa a
  `RECONCILING`.
- Un 500 de Stripe queda guardado con la clave: a la segunda observación (`started >= 2`) pasa a
  `RECONCILING`.
- **Otra petición con una llamada en curso** (ticket abierto de menos de 15 s): se espera hasta 10 s a su
  resultado y se reutiliza; si no llega, 409 reintentable. Tras la muerte de un proceso, el reintento
  inmediato espera por lo mismo.
- Errores (nunca se devuelve el texto de Stripe): `InvalidRequestError` → 502 (`FAILED` si hay certeza);
  `AuthenticationError`/`PermissionError` → 503 (`FAILED` si hay certeza); `RateLimitError`,
  `APIConnectionError`, `APIError` → 503; `IdempotencyError` → 409; otra excepción → 500 genérico.

## Webhook (`pedidos/fulfillment.py`)

Solo `payment_intent.succeeded`, con firma verificada. Se identifica el intento por PaymentIntent y, si no
existe, por `metadata.payment_attempt`. Con el bloqueo Cart → intentos:

1. Idempotente: el mismo PaymentIntent ya registrado no cambia nada.
2. Otro PaymentIntent para un intento que ya tiene id → `duplicate_payment_intent`.
3. Metadatos (`payment_attempt` y `user_id`) distintos → sin pedido (`metadata_mismatch`).
4. Candidatos de una reconciliación ambigua → `candidate_paid` y `PAID_UNFULFILLED`, sin adoptar id.
5. El cobro (`amount_received`, divisa, fecha) se registra **siempre**.
6. `may_fulfill = no`: `ABANDONED` → `paid_after_abandon` (o `paid_after_superseded`), `CANCELLING_SUPERSEDED`
   → `paid_after_superseded`, `CANCELLED` → `paid_after_cancel`, `FAILED` → `paid_after_failed`. Todos
   `PAID_UNFULFILLED` con incidencia, **sin pedido, stock ni carrito**.
7. Importe, divisa o firma distintos → `PAID_UNFULFILLED` (`amount_mismatch`, `currency_mismatch`,
   `signature_mismatch`). `amount_received` ausente cuenta como importe distinto.
8. Si puede generar pedido: descuento de stock + pedido desde las líneas de la instantánea; el carrito
   solo pierde lo pagado; los hermanos que aún podrían cobrarse pasan a `CANCELLING_SUPERSEDED` (con id)
   o se marcan `cancel_on_discovery` (`ABANDONED` sin id). Tras confirmar se cancelan en Stripe. El correo
   de confirmación va por la Outbox (ver «Notificaciones por correo»).
9. Dos o más intentos cobrados y alguno sin resolver → incidencia `multiple_attempts_paid`.

Respuesta: 400 por firma inválida, 200 por tipos no procesados o estado final registrado, **500** si falla
el procesamiento (Stripe reintenta). El webhook no se congela (B0).

## Inventario y orden de bloqueos

- `ProductService.decrease_stock` / `increase_stock`: `UPDATE` condicional con `F()` (`stock >= qty`);
  el stock nunca queda negativo ni se pierde un descuento simultáneo.
- `decrease_stock_ordered` / `increase_stock_ordered` exigen líneas por id ascendente y sin repetir
  (`ValueError` en otro caso). Falta de stock o producto borrado → se deshace el descuento parcial
  (savepoint) y el intento queda `PAID_UNFULFILLED` (`insufficient_stock` / `product_deleted`).
- `OrderService.cancel_order` devuelve el stock con líneas ordenadas.
- **Orden global: `Cart` → `PaymentAttempt` (id ascendente) → `Producto` (id ascendente).** Todas las
  escrituras del carrito (`añadir`, `actualizar`, `eliminar`, `vaciar`, `fusionar`, `update_prices` y la
  fusión del carrito anónimo al iniciar sesión o registrarse, `usuarios.views._merge_anonymous_cart`, que
  es atómica y bloquea ambos carritos con `carrito.services.lock_carts`)
  toman ahora el bloqueo del `Cart` (dos carritos por id ascendente). Las transiciones de pago usan
  `SET LOCAL lock_timeout = 5 s`; un tiempo agotado o un interbloqueo (40P01) deshace la transacción y
  responde 409 reintentable (webhook: 500).

## Notificaciones por correo: Outbox transaccional (A-01, migración `0004_order_notification`)

**Problema que resuelve.** El correo de confirmación se enviaba con `fail_silently=True` y un
`except: pass` desde el webhook: un fallo SMTP lo perdía para siempre, y cada reentrega del webhook
reenviaba el correo (3 entregas → 3 correos).

**Arquitectura** (`pedidos/notifications.py`, modelo `OrderNotification`):

- `fulfillment._fulfill` crea el evento (`enqueue_order_confirmation`) **en la misma transacción que el
  pedido** (dentro del mismo `transaction.atomic()` que `_create_order`). Si se revierte el pedido, el evento
  tampoco existe. Es el único punto de creación de pedidos y el único que envía correos de pedido.
- Unicidad en la base de datos: `UniqueConstraint(order, kind)`. Un webhook repetido no crea otro evento.
- El envío SMTP ocurre siempre **fuera** de esa transacción (y de cualquier otra), tras reclamar el evento.
  Un fallo de correo no revierte el pedido pagado.
- Campos: `status`, `attempts`, `created_at`, `last_attempt_at`, `next_attempt_at`, `sent_at`, `last_error`
  (sin credenciales ni direcciones de correo), `lease_token` y `lease_expires_at`. Restricciones de la base de
  datos: estado válido, `SENDING` ⇔ lease informado, `SENT` ⇔ `sent_at` informado.

**Estados y transiciones**

```
PENDING --reclamar (next_attempt_at vencido)--> SENDING --SMTP acepta--> SENT
SENDING --fallo y attempts < 10--> PENDING (next_attempt_at = ahora + backoff)
SENDING --fallo y attempts >= 10--> FAILED
SENDING --lease vencido (el proceso murió)--> se reclama de nuevo (attempts + 1)
SENDING --lease vencido con attempts >= 10--> FAILED
FAILED --`--requeue-failed`--> PENDING (attempts = 0)
```

- **Reclamación atómica:** `SELECT … FOR UPDATE SKIP LOCKED` en una transacción corta que pasa el evento a
  `SENDING` con un `lease_token` nuevo y `lease_expires_at = ahora + 2 min`. Dos procesos no reclaman el mismo
  evento en operación ordinaria. Cada reclamación cuenta como un intento, también la de un proceso que murió.
- **Resultado protegido por el lease:** `SENT` o el fallo solo se guardan si el `lease_token` sigue siendo el
  del reclamante. Un proceso cuyo lease venció y fue reclamado por otro no pisa su estado.
- **Se marca `SENT` solo después** de que `send_mail` devuelva 1 (el servidor SMTP aceptó el mensaje), nunca
  por haberse ejecutado un hook.
- **Backoff:** tras el intento *n* esperar `min(60 s · 2^(n−1), 6 h)` (1, 2, 4… minutos). Diez intentos
  (unas 8,5 h en total) y el evento pasa a `FAILED`. Sin jitter.
- Conexión SMTP con `timeout` de 20 s (antes no había ninguno), inferior al lease.

**Semántica at-least-once (no exactly-once).** Si SMTP acepta el correo y el proceso muere antes de guardar
`SENT`, el lease vence y el evento se reenvía: **puede llegar un correo duplicado**. Es la contrapartida de no
perder para siempre un correo que quizá nunca salió. El sistema **no** garantiza un único correo.

**Cómo se procesa**

1. *Inmediato:* tras confirmar el pedido (y también cuando se reentrega su webhook), `_after_commit` llama a
   `notifications.dispatch_for_order`, que usa **la misma reclamación atómica**. Si el evento ya está `SENT`,
   `SENDING` con lease vigente o esperando su backoff, no hace nada. Nunca lanza una excepción.
2. *Reintentos:* el comando de gestión (un lote por ejecución, repetible y seguro con varios procesos a la vez):

   ```bash
   python manage.py process_order_notifications [--limit 20] [--requeue-failed]
   ```

   Recupera leases vencidos, reclama los eventos vencidos y los envía; un fallo individual no impide procesar
   los demás. Imprime `Outbox: reclamadas=… enviadas=… reintentos=… fallidas=… lease_perdido=…`.

**Scheduler: no existe en el repositorio.** No hay `render.yaml`, cron, Celery, Redis ni ningún worker; el
`CMD` del contenedor solo ejecuta `collectstatic`, `migrate` y Gunicorn. **El comando necesita una ejecución
periódica externa** (por ejemplo, un Cron Job de Render cada pocos minutos, o ejecutarlo a mano) para que los
reintentos ocurran después de que acabe la petición web. Esa ejecución **no está configurada**. Sin ella solo
se reintenta un envío fallido cuando Stripe reentrega el webhook de ese pedido, y los eventos en `SENDING` por
la muerte de un proceso (lease vencido) no se recuperan.

**Fuera de alcance:** el correo de restablecimiento de contraseña (`usuarios`), otros tipos de notificación,
un panel de administración del Outbox, métricas o alertas sobre `FAILED`, y cualquier scheduler o worker.
Los pedidos anteriores a esta migración no tienen evento y no se reenvían.

**Pruebas.** SQLite: atomicidad y reversión, unicidad, repetición del webhook, fallo SMTP sin efecto sobre el
pedido, backoff y tope, lote limitado, aislamiento de fallos, leases, muerte del proceso antes y después de
SMTP (duplicado documentado), restricciones de coherencia, comando y que no quede otra ruta de envío
(análisis AST). PostgreSQL (`SKIP LOCKED`, `pause_at`/`Worker`): un trabajador concurrente no espera ni
reclama filas ajenas, 40 eventos reclamados exactamente una vez por 4 procesos, recuperación de lease, webhook
repetido durante el envío sin reenvío, dos webhooks simultáneos con un correo, envío fuera de toda transacción
(ruta del webhook y del comando) y dos instancias del comando a la vez.

## Incidencias, reconciliación y administración

- **Reconciliación** (`payment_recovery.reconcile_attempt`): `PaymentIntent.list` en la ventana
  `[primera llamada − 5 min, última + 60 min]`, hasta 10 páginas. Solo la prueba positiva (un candidato
  coherente) cambia el estado; importe distinto, varios candidatos o búsqueda incompleta abren incidencia y
  el intento sigue `RECONCILING`. Se dispara cuando el usuario pide pagar de nuevo o desde el admin.
- **Admin de Django** (solo superusuarios; `PaymentAttempt`, `PaymentIncident`): registrar la resolución
  de un cobro (`REFUNDED`, `FULFILLED_MANUALLY`, `OTHER`, con nota obligatoria), **declarar abandonado**,
  reintentar cancelación, reconciliar y resolver incidencias. Registran decisiones: **no** ejecutan
  reembolsos ni crean pedidos.

### Acciones del admin como vistas propias (A-02)

Django envuelve todo POST del formulario de cambio en `transaction.atomic()`. Ejecutar ahí una acción que llama
a Stripe (`cancel`, `retrieve`, `list`) mantendría los bloqueos de `Cart` e intentos durante la llamada externa
y enviaría el correo y la cancelación de hermanos antes del commit. Por eso:

- Las fichas de `PaymentAttempt` y `PaymentIncident` son de **solo lectura**: `has_change_permission`,
  `has_add_permission` y `has_delete_permission` devuelven siempre `False` (un POST al formulario estándar da
  403) y **no se sobrescribe ningún hook transaccional** (`save_model`, `save_related`, `delete_model`…).
- Cada acción es un **POST a su propia vista**, `…/<id>/accion/<acción>/`, registrada con
  `admin_site.admin_view` (autenticación de staff y CSRF). Esa vista **no abre ninguna transacción**
  (`ATOMIC_REQUESTS` no está activo): las abren los servicios de `pedidos.resolution`, que bloquean Cart →
  intento y **revalidan el estado actual**. La vista solo comprueba permisos, lee los campos del formulario
  en una lista blanca y delega en un servicio; no contiene reglas de negocio ni escribe modelos.
- `ensure_no_open_transaction()` (`pedidos/payment_locks.py`, mismo ajuste `VETSHOP_ALLOW_GATE_IN_ATOMIC` que el
  cerrojo de B0) protege `advance_cancellation`, `reconcile_attempt`, `discover_and_cancel` y
  `process_payment_succeeded`: lanzan `RuntimeError` si se llaman con una transacción abierta.
- `retry_cancellation` valida en el servicio que el intento esté en `CANCELLING` o `CANCELLING_SUPERSEDED`.

| Acción | URL (`POST`) | Servicio | Campos del formulario |
|---|---|---|---|
| Registrar resolución del cobro | `paymentattempt/<id>/accion/resolve/` | `resolve_paid_attempt` | `resolution_kind`, `note` |
| Declarar abandonado | `paymentattempt/<id>/accion/abandon/` | `declare_abandoned` | `note`, `confirm_uncertainty` |
| Reintentar cancelación | `paymentattempt/<id>/accion/retry_cancel/` | `retry_cancellation` | — |
| Reconciliar con Stripe | `paymentattempt/<id>/accion/reconcile/` | `reconcile` | — |
| Resolver incidencia | `paymentincident/<id>/accion/resolve/` | `resolve_incident_manually` | `note` |

| Quién | Ficha (GET) | Acciones (POST) |
|---|---|---|
| Anónimo, usuario sin `is_staff`, superusuario inactivo | redirige al login | redirige al login |
| Staff sin superusuario | 403 | 403 |
| Superusuario | 200 | permitido; los servicios lo vuelven a exigir |

`GET`, `PUT`, `PATCH` y `DELETE` sobre una acción dan 405 y no modifican nada. Las acciones siguen disponibles
con las operaciones congeladas (B0 no congela la resolución de cobros). Los formularios que se dibujan en la
ficha dependen del estado (`available_actions`) solo como pista de interfaz: el servidor no confía en ello.

**No existe** la acción «elegir el candidato legítimo» ni «ninguno es legítimo»: el diseño V7 solo prevé registrar
decisiones y no está implementada. Una reconciliación con varios candidatos abre una incidencia y no adopta
ninguno. Reconciliar un intento cuyo PaymentIntent resulta `succeeded` procesa el cobro con el servicio de
cumplimiento habitual (pedido y stock una sola vez), como prevé el diseño; las demás acciones no crean pedidos ni
tocan el inventario.

- **Abandonar** exige: superusuario, intento `RECONCILING` más de 24 h, nota, casilla de incertidumbre,
  sin PaymentIntent conocido ni llamada correcta (si no, el `client_secret` pudo entregarse) y sin
  candidatos sin resolver. Registra `ADMIN_OVERRIDE`, `failure_reason = admin_declared_abandoned` y una
  incidencia `admin_override_abandon` ya resuelta. Es una decisión con incertidumbre residual, no una
  prueba técnica.

## Contrato con el frontend

Sin cambios de petición ni de respuesta correcta (`{ "clientSecret": … }`); el frontend ya envía su propio
`cart_id`. Cambian los códigos de error, que ahora responden `{"error", "code"}`: 400 carrito vacío o importe
mínimo, 404 carrito ajeno, 409 stock, producto no disponible, pago bloqueado o en curso, 502/503 Stripe,
503 congelación. Antes todos los errores de Stripe eran 403. El frontend los trata de forma genérica.
`create-payment-intent` sin carrito propio ya no responde 404 sino 400.

## Cambios en pruebas existentes (sin debilitar aserciones)

- `operaciones/test_freeze.py` y `test_freeze_postgres.py`: errores de Stripe 403 → 502/503 (tabla V3);
  la petición inocua de despliegue pasa de «sin `cart_id` → 404» a «cuenta con carrito vacío → 400»; el
  webhook congelado usa un intento real y ahora comprueba también el stock; migración esperada y
  `release`.
- `pedidos/test_services.py` y `tests/integration_tests.py`: `create_order_from_payment` (pedido desde el
  carrito) ya no existe; los mismos escenarios (pedido, total, stock, VIP, carrito vacío, duplicados) pasan
  por la instantánea. Un PaymentIntent repetido ya no lanza `DuplicateOrderError`: es idempotente.

## Pruebas

- **SQLite** (`pedidos/test_payment_attempts.py`, `test_fulfillment.py`, `test_resolution.py`): IDOR,
  instantánea, idempotencia, tabla de errores, recuperación, reconciliación, webhook, pagos tardíos,
  hermanos, inventario, interrupciones (`crash_points`) y administración. Stripe falso con estado
  (`pedidos/test_support.py`).
- **PostgreSQL** (`pedidos/test_payments_postgres.py`, `--ds=backend.settings.pg_concurrency -m postgres`):
  dos pagos simultáneos, bloqueos del carrito, dos webhooks, A abandonado y B activo en ambos órdenes,
  webhook frente a cancelación, últimas existencias, webhook frente a carrito y a un pago nuevo, líneas en
  orden opuesto y `cancel_order` sin interbloqueos, `lock_timeout`, muerte del proceso con el cerrojo de B0,
  restricciones.
- **Carreras deterministas** (`pedidos/test_support.py`): `pause_at(monkeypatch, punto)` detiene al primer hilo
  que pasa por un `crash_point`; `pause_after(monkeypatch, módulo, función)` lo detiene justo después de que
  la función devuelva (p. ej. tras tomar un bloqueo); `Worker` ejecuta una operación en su propio hilo. En
  PostgreSQL, `wait_for_lock_waiters()` consulta `pg_stat_activity` y vuelve solo cuando otra sesión está
  bloqueada esperando: así el orden entre las dos operaciones se fuerza sin pausas de tiempo y el estado final
  se afirma de forma exacta. El orden de bloqueos (Cart → PaymentAttempt → Producto) se comprueba también en
  el SQL emitido.
- Mutaciones (copias desechables): cada garantía clave falla si se elimina (propiedad del carrito, precio
  del servidor, ventana de 23 h, clave de idempotencia, contador antes de la llamada, importe, `may_fulfill`,
  hermanos, resta del carrito, stock condicional, 500 del webhook, `FOR UPDATE` del carrito, orden de
  bloqueos, espera de llamada en curso, `lock_timeout`).

## Limitaciones y riesgos conocidos

- No hay tareas en segundo plano: `CANCELLING` y `RECONCILING` avanzan con una nueva petición del usuario o
  una acción del admin. El comando periódico queda para la Fase 5. El correo de pedido sí tiene un comando
  (`process_order_notifications`), pero sin ejecución periódica configurada.
- El listado de Stripe no tiene consistencia documentada: solo cuentan las pruebas positivas.
- Un `ABANDONED` sin id no se puede cancelar; se cancela o se registra su cobro si su PaymentIntent
  aparece (webhook o acción «Reconciliar»).
- Un segundo cobro no puede impedirse del todo, solo detectarse y resolverse a mano (sin reembolsos
  automáticos).
- Solo se procesa `payment_intent.succeeded`; `payment_intent.canceled` no se usa.
- La acción de elegir el candidato legítimo entre varios no existe: solo se registran decisiones.
- Tras la muerte de un proceso en mitad de `create`, el reintento inmediato espera hasta 10 s y puede
  responder 409; pasados 15 s se retoma con la misma clave.
- Un PaymentIntent del flujo antiguo (B0) llegará como `unknown_payment_intent`: cancelarlos a mano en
  Stripe antes del despliegue.
- Si el carrito del navegador guarda un id obsoleto (carrito anónimo ya fusionado) el backend responde 404.
- No implementado en esta etapa: `stock_version`, `CheckConstraint(stock >= 0)`, V3–V12.
- Las pruebas de concurrencia solo se ejecutan con PostgreSQL local desechable; no se probó contra Neon,
  Stripe real ni el contenedor de producción.
