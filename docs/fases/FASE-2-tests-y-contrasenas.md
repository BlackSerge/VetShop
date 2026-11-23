# Fase 2 — Corrección de tests y validación de contraseñas

Fecha: 2026-11-23. Ámbito: `tienda-veterinaria-backend/`.

## Resultado

| | Antes | Después |
|---|---|---|
| Tests ejecutados | 58 (2 archivos no se podían recoger) | 127 |
| Pasan | 48 | **127** |
| Fallan | 10 | 0 |
| Errores de recolección | 2 | 0 |
| Avisos | 1 (`InsecureKeyLengthWarning`) | 0 |

Los 48 tests que "pasaban" antes lo hacían contra la base de datos configurada en `DATABASE_URL`,
no contra una base de datos de test (ver problema 1). Además, los 48 tests de
`productos/test_services.py` (32) y `tests/integration_tests.py` (16) no se ejecutaban nunca.
Total actual: 58 + 48 + 21 nuevos (20 de validación de contraseñas y 1 de login por username) = 127.

Comando: `pytest -v` desde `tienda-veterinaria-backend/`.

## Problemas, causas y soluciones

### 1. `conftest.py` desactivaba la base de datos de test (crítico)
- **Síntoma:** `KeyError: 'ATOMIC_REQUESTS'` en `test_registration_api` y `test_product_list_api`;
  con SQLite, `no such table` en 39 tests.
- **Causa:** `conftest.py` sobrescribía el fixture `django_db_setup` de pytest-django con una función
  que solo reemplazaba `settings.DATABASES["default"]` por un diccionario incompleto. Al sobrescribir
  ese fixture, **pytest-django deja de crear la base de datos de test**: los tests se ejecutaban
  directamente contra la base de datos de `DATABASE_URL`, sin migraciones ni aislamiento. Si
  `DATABASE_URL` apuntaba a Neon (la opción recomendada en `SETUP_DEVELOPMENT.md`), `pytest` habría
  escrito y borrado datos reales. El diccionario incompleto provocaba el `KeyError`.
- **Solución:** nuevo módulo `backend/settings/test.py` (SQLite en memoria, correo en memoria,
  Stripe y Cloudinary con credenciales ficticias, almacenamiento en memoria, clave JWT de test);
  `pytest.ini` apunta a él; `conftest.py` ya no sobrescribe `django_db_setup` ni llama a `django.setup()`.
- **Verificación:** la suite completa pasa con `DATABASE_URL` apuntando a un PostgreSQL inexistente y
  **sin red** (`docker run --network none`). Esta verificación inicial no cubría el caso en que la
  variable de entorno `DJANGO_SETTINGS_MODULE` está definida: ver «Corrección posterior».

### 2. Errores de recolección (`productos/` sin `__init__.py`)
- **Síntomas:** `productos/test_services.py`: `ImportError: attempted relative import with no known
  parent package`; `tests/integration_tests.py`: `'tests' is not a package`.
- **Causa:** `productos/` era el único app sin `__init__.py` (nunca existió en el historial). pytest
  importaba `productos/tests.py` como módulo de primer nivel `tests`, que chocaba con el paquete `tests/`.
- **Solución:** añadir `productos/__init__.py` vacío, igual que el resto de apps. Django ya cargaba la
  app como *namespace package*; `check` y `makemigrations --check` siguen sin cambios.

### 3. Tests escritos contra un esquema inexistente
Al poder recogerse, aparecieron errores en tests que nunca se habían ejecutado. Las migraciones
(`0001_initial`) demuestran que los modelos nunca tuvieron esos nombres; el error estaba en los tests.
- `Producto(descripcion=…)` → el modelo tiene `descripcion_corta` / `descripcion_larga`.
- `ImagenProducto(orden=…)` → el campo es `order`.
- `Review(producto, usuario, calificacion, comentario)` → `product`, `user`, `rating`, `comment`.
- `POST /api/cuentas/login/` (404) → la ruta real es `/api/cuentas/token/`.
- **Solución:** corregir los nombres; las aserciones no cambian.

### 4. `test_anonymous_to_authenticated_cart_merge` incoherente
- **Causa:** usaba `session_key="test_session_123"` (el campo es `UUIDField`), "simulaba" el merge
  reasignando el carrito a mano y después esperaba los items en otro carrito.
- **Solución:** probar el servicio real `CartService.merge_anonymous_cart_to_user` (el que usan login y
  registro) con un UUID real y comprobar que las cantidades se suman y el carrito anónimo desaparece.

### 5. `authenticate_user()` con la interfaz antigua (6 llamadas)
- **Causa:** el servicio acepta `credential` (email **o** username; la vista de login envía el
  username). Los tests usaban `email=`. La implementación es la correcta.
- **Solución:** usar `credential=` en los tests; nuevo test de login por username.

### 6. Mocks que impedían ejecutar el código real
- `test_register_user_success` y `test_authenticate_user_success` sustituían el usuario por un `Mock`;
  el servicio registra la actividad en BD y fallaba con `Mock object has no attribute '_state'`.
- **Solución:** convertirlos en tests con BD real (usuario, hash de la contraseña, tokens JWT y
  registro de actividad), sin mocks.

### 7. Falta de `AUTH_PASSWORD_VALIDATORS` (seguridad)
- **Síntoma:** `DID NOT RAISE InvalidPasswordError` para `"123"` y `"password123"`.
- **Causa:** la configuración no definía validadores, así que `validate_password()` (usado por los
  serializers y por `UserService`) aceptaba cualquier contraseña. El proyecto tenía un
  `ComplexPasswordValidator` en `usuarios/validators.py` que nunca se activó.
- **Solución (`backend/settings/base.py`):** `UserAttributeSimilarityValidator`,
  `MinimumLengthValidator` (8), `CommonPasswordValidator`, `NumericPasswordValidator` y
  `usuarios.validators.ComplexPasswordValidator` (al menos un número y una mayúscula).
- **Similitud con los datos del usuario:** `UserService.validate_password_strength()` recibe ahora el
  usuario (en el registro, uno sin guardar con username, email y nombre; en el cambio y el
  restablecimiento, el usuario real). Antes no se pasaba y ese validador no podía actuar.
- **Efecto en los flujos:** registro, cambio y restablecimiento rechazan contraseñas débiles con
  HTTP 400. El frontend muestra el primer error del campo (`utils/errorHandler.ts`), sin cambios.
  Las contraseñas existentes no se revalidan: el login no cambia.

### 8. JWT firmados con una clave corta en los tests
- **Causa:** `base.py` calcula `SIMPLE_JWT["SIGNING_KEY"]` con el `SECRET_KEY` del entorno al
  importarse, antes de que `test.py` lo sobrescriba.
- **Solución:** `test.py` recalcula `SIMPLE_JWT` con la clave de test.

## Tests nuevos (`usuarios/test/test_password_validation.py`, 20)
- Configuración: los cinco validadores están activos.
- Rechazo por longitud, contraseña común, solo números, sin mayúscula, sin número y parecida al
  usuario; aceptación de contraseñas fuertes.
- `UserService`: registro, cambio y restablecimiento rechazan contraseñas débiles sin crear usuarios
  ni cambiar la contraseña anterior.
- HTTP: registro (400/201), cambio (400/200) y solicitud + confirmación de restablecimiento (400/200);
  el correo de restablecimiento va al backend en memoria.
- **Comprobación de que los tests no son vacíos:** con `AUTH_PASSWORD_VALIDATORS = []` fallan 19 de 23
  (los 4 restantes comprueban que se aceptan contraseñas fuertes).

## Archivos modificados
| Archivo | Cambio |
|---|---|
| `backend/settings/test.py` | Nuevo: configuración aislada para tests |
| `pytest.ini` | `DJANGO_SETTINGS_MODULE = backend.settings.test` (y `addopts`, ver «Corrección posterior») |
| `conftest.py` | Sin override de `django_db_setup` ni `django.setup()` (y guarda, ver «Corrección posterior») |
| `productos/__init__.py` | Nuevo (vacío) |
| `backend/settings/base.py` | `AUTH_PASSWORD_VALIDATORS` |
| `usuarios/services.py` | `validate_password_strength(password, user=None)` y su uso en registro, cambio y restablecimiento |
| `usuarios/test_services.py` | `credential=`, tests de registro y login sin mocks, login por username |
| `usuarios/test/test_password_validation.py` | Nuevo: 20 tests |
| `productos/test_services.py` | `orden` → `order` |
| `tests/integration_tests.py` | Nombres de campos y URL de login; test de merge de carrito con el servicio real |
| `README.md` del backend | Sección de pruebas |

## Verificaciones
Todas en contenedores `python:3.12-slim` con el código montado en solo lectura y el `.env` real
**enmascarado** por un archivo vacío (base.py ejecuta `load_dotenv()`).
- `pytest -v`: **127 passed**, 0 failed, 0 errores, 0 avisos.
- Misma suite sin red y con `DATABASE_URL` inexistente: 127 passed.
- `manage.py check` con `test` y `dev`: sin problemas. `prod` carga los 5 validadores.
- `makemigrations --check`: sin cambios.

## Pendiente para otras fases
- Vista de login (`CustomTokenObtainPairView`): autentica dos veces (SimpleJWT y
  `UserService.authenticate_user`), registra `LOGIN` dos veces, genera un segundo par de tokens que
  descarta, usa `print()` y silencia excepciones. → Fase 3.
- Vista de registro: registra la actividad `REGISTRATION` dos veces (servicio y vista). → Fase 7.
- `ComplexPasswordValidator` no define códigos de error (`code`) y solo informa del primer requisito
  incumplido. → Fase 7.
- `productos/tests.py` es un archivo vacío de plantilla. → Fase 7.
- Usuarios existentes con contraseñas débiles: siguen funcionando hasta que cambien la contraseña. Decidir
  si se fuerza un cambio. → Fase 3.

## Corrección posterior: aislamiento frente a `DJANGO_SETTINGS_MODULE`

Continuación de la Fase 2, tras la revisión del commit `47662aa`.

### Problema
pytest-django da prioridad a `--ds`, luego a la variable de entorno `DJANGO_SETTINGS_MODULE` y por
último a `pytest.ini`. Con la variable definida (la imagen Docker tiene
`ENV DJANGO_SETTINGS_MODULE=backend.settings.prod` e incluye pytest), los tests ignoraban
`backend.settings.test` e intentaban conectar a `DATABASE_URL` (Neon en producción). Comprobado:
con `dev` y `prod` aparecía `psycopg2.OperationalError` contra el host configurado.

### Barreras
1. **`pytest.ini`: `addopts = --ds=backend.settings.test`.** La opción de línea de comandos tiene la
   máxima prioridad, así que gana a la variable de entorno.
2. **Guarda en `conftest.py` (`pytest_configure`).** Se ejecuta después de que pytest-django configure
   Django y antes de la recolección y de cualquier fixture de base de datos. Lee `settings.DATABASES`
   (sin conectar) y lanza `pytest.UsageError` (código de salida 4) si alguna base de datos no usa
   `django.db.backends.sqlite3`, si su `NAME` no es `:memory:` o si `TEST.NAME` apunta a un archivo.

### Verificaciones (sin red, `DATABASE_URL` hacia un PostgreSQL inexistente)
| Caso | Resultado |
|---|---|
| `DJANGO_SETTINGS_MODULE` sin definir | `settings: backend.settings.test (from option)`, 127 passed |
| `DJANGO_SETTINGS_MODULE=backend.settings.dev` | `backend.settings.test (from option)`, 127 passed |
| `DJANGO_SETTINGS_MODULE=backend.settings.prod` | `backend.settings.test (from option)`, 127 passed |
| `--ds=backend.settings.dev` + PostgreSQL | Bloqueado (salida 4): `ENGINE='django.db.backends.postgresql'` |
| `--ds=backend.settings.dev` + SQLite en archivo | Bloqueado (salida 4): `NAME='/tmp/dev-file.sqlite3'` |
| `-o addopts=` + `DJANGO_SETTINGS_MODULE=prod` | Bloqueado (salida 4) |
| SQLite `:memory:` con `TEST.NAME` en archivo | Bloqueado (salida 4) |
| `-p no:django` | Error de uso: pytest no arranca |
| `--noconftest` solo | Sigue usando `backend.settings.test`; fallan 5 tests por faltar sus fixtures, sin acceso externo |
| `--noconftest -o addopts=` + `DJANGO_SETTINGS_MODULE=prod` | **No bloqueado** (limitación): intenta conectar a `DATABASE_URL` |

En los casos bloqueados no aparece ninguna línea de recolección ni intento de conexión: la guarda
actúa antes. `pytest -v`: 127 passed, 0 failed, 0 errores. `manage.py check` (test y dev) sin
problemas; `makemigrations --check` sin cambios.

### Limitación que permanece
Desactivar a la vez el conftest y los `addopts` con `DJANGO_SETTINGS_MODULE` apuntando a `dev` o
`prod` elimina ambas barreras. Requiere una acción deliberada; no debe hacerse. No hay forma de
impedirlo desde la propia configuración de pytest, porque el usuario controla sus opciones.
