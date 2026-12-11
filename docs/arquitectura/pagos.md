# Arquitectura del flujo de pagos

Diseño del núcleo de pagos de VetShop (`tienda-veterinaria-backend/pedidos/` y `operaciones/`). El estado de las
tareas y los hallazgos están en [../AUDITORIA.md](../AUDITORIA.md).

## 1. Flujo

1. `POST /api/pedidos/create-payment-intent/` usa **siempre** el carrito de `request.user`. Un `cart_id` ajeno,
   inexistente o malformado responde 404 sin llamar a Stripe. Importes, precios y productos del cuerpo se ignoran.
2. Con el bloqueo del `Cart` se decide qué hacer con los intentos existentes (reutilizar, cancelar, reconciliar,
   bloquear o crear) y, si procede, se persiste una **instantánea** (`PaymentAttempt` + `PaymentAttemptItem`) con
   los precios recalculados en el servidor.
3. Fuera de cualquier transacción se llama a `PaymentIntent.create` con la clave de idempotencia
   `vetshop-attempt-<public_id>`, a través de la puerta de congelación y un ticket `ExternalPaymentCall`. El
   `client_secret` solo se devuelve después de guardar el id del PaymentIntent.
4. El webhook `payment_intent.succeeded` localiza el intento, valida importe, divisa, metadatos y firma de la
   instantánea, y crea el pedido **solo desde la instantánea**. Responde 500 mientras no quede un estado final
   registrado, para que Stripe reintente.

## 2. Modelos

- **`PaymentAttempt`:** `public_id` (clave de idempotencia), usuario, carrito (`SET_NULL`),
  `stripe_payment_intent_id` (único), importe, divisa, `items_signature`, `status`, `may_fulfill`,
  `failure_reason`, contadores de llamadas a Stripe (`stripe_calls_started`, `_rejected_pre_execution`,
  `_indeterminate`, `_succeeded`) con `stripe_first_call_at` / `stripe_last_call_at`, el cobro y la resolución.
- **`PaymentAttemptItem`:** líneas de la instantánea (`product_id_snapshot` sin clave foránea, nombre, SKU,
  precios, cantidad).
- **`PaymentIncident`:** anomalías para revisión (tipo, intento, PaymentIntent, importe, detalles sin secretos).
- **`ExternalPaymentCall`:** ticket de cada llamada a Stripe, confirmado antes de la petición HTTP.
- **`OrderNotification`:** evento del Outbox de correos.

Restricciones en la base de datos: los campos de resolución son coherentes (`RESOLVED` exige `resolved_at` y tipo; si no, deben estar vacíos); como mucho un intento con `may_fulfill` en `CREATING`/`PENDING`/`RECONCILING`/
`CANCELLING` por usuario; `may_fulfill` es verdadero exactamente en esos estados; un PaymentIntent y un pedido como
máximo por intento; una línea por producto; una incidencia por (PaymentIntent, tipo).

## 3. Estados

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

`CANCELLED` solo con `canceled` confirmado por Stripe. `FAILED` solo si Stripe nunca fue llamado o rechazó todo sin
ejecutar (`stripe_calls_started == stripe_calls_rejected_pre_execution`); una llamada sin desenlace registrado
cuenta como indeterminada.

Decisión al pedir un pago (`payment_attempts._plan`, con Cart → intentos bloqueados):

| Situación | Acción |
|---|---|
| Cobro sin resolver o incidencia de cobro abierta | 409, sin Stripe |
| `CREATING` sin llamadas a Stripe | Firma igual al carrito actual → retomarlo. Si no, `FAILED` (`superseded_before_call`) y crear uno nuevo, o devolver el error del carrito si ya no es viable |
| `CREATING` con llamadas | Retomarlo con su clave y parámetros; el secreto no se entrega sin volver a decidir |
| `PENDING` con la misma firma | `retrieve` y devolver el mismo `client_secret` |
| `PENDING` con otra firma | `CANCELLING` (`content_changed`) → cancelar en Stripe → solo si confirma `canceled` se crea el nuevo |
| `PENDING` con el carrito vacío, sin stock o con un producto no disponible | `CANCELLING` (`cart_not_viable`) → cancelar en Stripe → devolver el error del carrito (400/409). Si ya estaba cobrado, se procesa el cobro y 409 `PAYMENT_ALREADY_COMPLETED` |
| `RECONCILING` / `CANCELLING` / `CANCELLING_SUPERSEDED` | Intentar avanzar; si sigue sin certeza, 409 |
| Nada bloquea | Validar el carrito y crear el intento |

## 4. Instantánea e idempotencia

- Precios con `Producto.get_precio_actual`, cuantizados a 2 decimales con `Decimal`; USD; importe mínimo 50
  centavos. La firma es el SHA-256 de un JSON canónico (líneas por producto con cantidad y precio, divisa e
  importe); el webhook la recalcula y rechaza la manipulación.
- `stripe_calls_started` y las marcas de tiempo se confirman en la misma transacción que inserta el ticket y
  **antes** de la petición HTTP: con 0 Stripe no recibió nada y descartar el intento no puede producir un cobro.
- Timeout de 8 s y `max_network_retries=0`: una llamada `create` por petición. Pasadas 23 h desde la primera
  llamada no se vuelve a llamar a `create` y el intento pasa a `RECONCILING`.
- Una llamada en curso de otra petición (ticket de menos de 15 s) se espera hasta 10 s y se reutiliza; si no llega,
  409 reintentable.
- Errores (nunca se devuelve el texto de Stripe): `InvalidRequestError` → 502; autenticación o permisos → 503;
  límite de tasa, conexión o `APIError` → 503; `IdempotencyError` → 409.

## 5. Webhook (`fulfillment.py`)

Solo `payment_intent.succeeded`, con firma verificada. Con el bloqueo Cart → intentos:

1. Idempotente: el mismo PaymentIntent ya registrado no cambia nada.
2. Otro PaymentIntent para un intento que ya tiene id → incidencia `duplicate_payment_intent`.
3. Metadatos distintos → sin pedido (`metadata_mismatch`). Candidatos de una reconciliación ambigua →
   `candidate_paid` y `PAID_UNFULFILLED`.
4. El cobro se registra **siempre**. Si `may_fulfill` es falso (`ABANDONED`, `CANCELLING_SUPERSEDED`, `CANCELLED`,
   `FAILED`) o importe, divisa o firma no coinciden, el intento queda `PAID_UNFULFILLED` con incidencia, **sin
   pedido, stock ni carrito**.
5. Si puede generar pedido: descuento de stock y pedido desde las líneas de la instantánea; el carrito solo pierde
   lo pagado; los hermanos que aún podrían cobrarse pasan a `CANCELLING_SUPERSEDED` o `cancel_on_discovery` y se
   cancelan en Stripe tras confirmar. El correo va por el Outbox.
6. Dos o más intentos cobrados con alguno sin resolver → incidencia `multiple_attempts_paid`.

## 6. Inventario y bloqueos

- **Administración:** el stock solo cambia con un `UPDATE` condicional (`ProductService.change_stock`: `stock = expected_stock` o 409); el panel envía el stock con el que cargó el formulario. Guardar el resto de campos (API y admin de Django) nunca escribe la columna `stock`, así que una venta concurrente no se pierde.

- `decrease_stock` / `increase_stock` son `UPDATE` condicionales con `F()` (`stock >= cantidad`); las variantes
  `*_ordered` exigen líneas por id ascendente y, si falta stock, deshacen el descuento parcial (el intento queda
  `PAID_UNFULFILLED`).
- **Orden global de bloqueos: `Cart` → `PaymentAttempt` (id ascendente) → `Producto` (id ascendente).** Todas las
  escrituras del carrito (incluida la fusión al iniciar sesión, que bloquea ambos carritos con
  `carrito.services.lock_carts`) toman el bloqueo del `Cart`. Las transiciones de pago usan
  `SET LOCAL lock_timeout = 5 s`; un tiempo agotado o un interbloqueo responde 409 reintentable (webhook: 500).

## 7. Correo: Outbox transaccional

`fulfillment._fulfill` crea el evento `OrderNotification` en la misma transacción que el pedido; el envío SMTP
ocurre siempre fuera de cualquier transacción, tras reclamar el evento con `SELECT … FOR UPDATE SKIP LOCKED` y un
lease de 2 min. Backoff exponencial hasta 10 intentos (`FAILED`). Semántica **al menos una vez**: si el proceso
muere tras aceptar SMTP, el correo puede duplicarse. Los reintentos los procesa
`python manage.py process_order_notifications [--limit N] [--requeue-failed]` y también `run_maintenance`, el
comando periódico que además avanza las cancelaciones y reconciliaciones pendientes (ver el README del backend). En
producción lo dispara cada hora GitHub Actions a través de `POST /api/ops/maintenance/`, protegido por su propio token.

## 8. Administración de pagos

`PaymentAttempt` y `PaymentIncident` son de solo lectura en el admin de Django (solo superusuarios). Cada acción es
un `POST` a su propia vista (`…/<id>/accion/<acción>/`, con `admin_site.admin_view`: staff y CSRF) que no abre
transacción y delega en `pedidos/resolution.py`, que bloquea y revalida el estado. Razón: `ModelAdmin` envuelve todo
POST en `transaction.atomic`, y una llamada a Stripe desde ahí mantendría bloqueos de `Cart` e intentos durante la
red. `ensure_no_open_transaction()` protege los servicios que llaman a Stripe.

| Acción | Servicio |
|---|---|
| Reembolsar en Stripe un cobro sin pedido (reembolso total, nota y casilla de confirmación) | `refund_paid_attempt` |
| Registrar la resolución de un cobro (`REFUNDED`, `FULFILLED_MANUALLY`, `OTHER`, con nota) | `resolve_paid_attempt` |
| Declarar abandonado (más de 24 h en `RECONCILING`, nota y casilla de incertidumbre) | `declare_abandoned` |
| Reintentar la cancelación | `retry_cancellation` |
| Reconciliar con Stripe | `reconcile` |
| Resolver una incidencia | `resolve_incident_manually` |

Registran decisiones y no crean pedidos. La única que actúa en Stripe es el reembolso: valida el intento con su
bloqueo, cierra la transacción, llama a `Refund.create` con la clave fija `vetshop-refund-<public_id>` (un reintento
devuelve el mismo reembolso y Stripe no reembolsa más de lo cobrado) y solo registra `REFUNDED`, con el id del
reembolso en la nota, si Stripe lo confirma (`succeeded` o `pending`). Una respuesta incierta no registra nada y se
puede reintentar; si el cobro ya estaba reembolsado fuera, se registra ese reembolso. Si otro administrador registra
otra resolución mientras tanto, esa decisión se conserva y el error muestra el id del reembolso hecho. No existe la
acción de elegir el candidato legítimo entre varios.

## 9. Congelación de operaciones

Permite desplegar sin pagos ni escrituras de catálogo en vuelo, y comprobarlo.

- **`OperationsFreeze`:** fila única (`OFF` / `DRAINING` / `FROZEN`); si falta, el sistema se comporta como
  congelado. Transiciones en `operaciones/freeze.py`: `begin`, `complete` (solo tras obtener el cerrojo
  exclusivo), `unfreeze`; todas con `lock_timeout`. `python manage.py ops_freeze status|begin|complete|off|repair`
  (`repair` recrea la fila siempre en `FROZEN`) y acciones en el admin de Django.
- **Escrituras locales** (API de administración, admin de Django y comandos de importación): leen la fila con
  `SELECT … FOR SHARE` dentro de su transacción; `begin()` la toma con `FOR UPDATE` y espera a las escrituras en
  curso. Resultado: 503 en la API, 403 en el admin, error en los comandos.
- **Llamadas a Stripe:** `PaymentIntent.create` corre bajo un cerrojo consultivo de sesión **compartido** de
  PostgreSQL y un ticket `ExternalPaymentCall`; `complete()` toma el cerrojo **exclusivo**, que solo se concede
  cuando ninguna sesión tiene el compartido. Por eso `FROZEN` demuestra que terminó toda llamada iniciada con `OFF`.
  Si un proceso muere, PostgreSQL libera el cerrojo y el ticket queda `in_flight` (huérfano, resultado
  indeterminado). Solo `create` pasa por esta puerta: `cancel`, `retrieve`, `list` y el webhook no se congelan.
- `GET /api/ops/status/` (solo staff): estado, tickets abiertos, cerrojos y migraciones. Al terminar cada petición,
  una red de seguridad libera solo los cerrojos de la congelación que una ruta de error no liberó.
- `create-payment-intent` hace además una comprobación previa sin bloqueo para que una petición inocua verifique la
  congelación; la garantía real es el cerrojo.

Procedimiento de despliegue: desplegar con la congelación en `OFF` y comprobar `release` en `/api/ops/status/` →
`begin` → `complete` (repetir si sigue en `DRAINING`) → comprobar con peticiones inocuas (`create-payment-intent`
con un carrito vacío da 503; un `PATCH {}` de producto da 503; el webhook sin firma da 400) → desplegar → `off`.

Límites: los cerrojos consultivos solo existen en PostgreSQL (SQLite prueba la lógica, no la concurrencia); un
PaymentIntent creado antes de congelar puede cobrarse durante la congelación y el webhook lo registra;
`reupload_to_cloudinary` sube la imagen antes de la escritura protegida; no se ha verificado que Render proporcione
`RENDER_GIT_COMMIT` / `RENDER_INSTANCE_ID`.

## 10. Contrato con el frontend

Sin cambios de petición ni de respuesta correcta (`{ "clientSecret": … }`). Los errores responden
`{"error", "code"}`: 400 carrito vacío o importe mínimo, 404 carrito ajeno, 409 stock, producto no disponible, pago
bloqueado o en curso, 502/503 Stripe, 503 congelación.

## 11. Limitaciones conocidas

- No hay tareas en segundo plano: `CANCELLING` y `RECONCILING` avanzan con una nueva petición del usuario o una
  acción del admin.
- El listado de Stripe no tiene consistencia documentada: solo cuentan las pruebas positivas.
- Un `ABANDONED` sin id no se puede cancelar hasta descubrir su PaymentIntent (webhook o acción «Reconciliar»).
  Con un único candidato coherente se adopta el id y pasa a `CANCELLING_SUPERSEDED` (cancelación con confirmación o
  cobro registrado sin otro pedido); con varios candidatos, importe distinto o búsqueda incompleta no cambia nada y
  abre una incidencia que no bloquea al usuario.
- Un segundo cobro no puede impedirse del todo, solo detectarse y resolverse a mano.
- Solo se procesa `payment_intent.succeeded`.
- Tras la muerte de un proceso en mitad de `create`, el reintento inmediato espera hasta 10 s y puede responder 409.
- Un PaymentIntent del flujo anterior llegará como `unknown_payment_intent`: cancelarlos a mano en Stripe antes de
  desplegar.
- Las pruebas de concurrencia solo se ejecutan con PostgreSQL local desechable; no se probó contra Neon, Stripe real
  ni el contenedor de producción.
