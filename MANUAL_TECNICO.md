# Manual técnico — ms02: Mercados

## 1. Descripción general

**ms02** es el microservicio del dominio Mercado de **Acciones UD**. Centraliza el catálogo de bolsas y acciones, los calendarios operativos y el cálculo del estado efectivo de cada mercado. Proporciona a la plataforma una referencia común para consultar aperturas, cierres y contingencias.

Sus responsabilidades son:

- Consultar mercados, acciones, sectores asociados, horarios, feriados y restricciones.
- Calcular si un mercado está abierto, su próxima apertura y su próximo cierre considerando zona horaria y horario de verano.
- Administrar horarios semanales, feriados, horarios especiales y restricciones temporales.
- Generar eventos de apertura, cierre y cambios de calendario para los componentes de órdenes, notificaciones y auditoría.
- Mantener una caché compartida de estado y coordinar varias réplicas del planificador mediante elección de líder.

Los precios, volúmenes y capitalización corresponden a ms03. ms02 almacena propiedades del catálogo y configuración operativa; no ejecuta órdenes ni consulta cotizaciones externas.

## 2. Tecnologías y arquitectura interna

### 2.1. Stack tecnológico

Versiones declaradas en [requirements.txt](requirements.txt):

| Tecnología | Versión / uso |
|---|---|
| Python | Imagen y CI con 3.13; Ruff configura objetivo sintáctico 3.12 |
| Django | 6.1.2; ORM, migraciones, administración y aplicación web |
| Django REST Framework | 3.18.3; API, serializers y paginación |
| Gunicorn | 26.2.0; servidor WSGI de producción |
| PostgreSQL, psycopg | Persistencia de producción; psycopg 3.3.6 |
| SQLite | Persistencia local cuando no se define `DATABASE_URL` |
| dj-database-url | 3.1.2; configuración de conexión por URL |
| Redis | Cliente 8.1.0; caché y coordinación del líder |
| Pika | 1.3.2; publicación AMQP con confirmaciones |
| `zoneinfo`, dataclasses, UUID | Calendarios IANA, objetos de valor e identidad de eventos |
| Ruff, Pylint, coverage | Calidad estática y cobertura; umbral del 80 % |

### 2.2. Estructura y patrones

| Ruta | Responsabilidad |
|---|---|
| [config/settings.py](config/settings.py) | Aplicaciones, middleware, bases, Redis, RabbitMQ y logs |
| [config/urls.py](config/urls.py) | Salud, API y Django Admin |
| [mercados/models.py](mercados/models.py) | Modelos del catálogo y outbox |
| [mercados/views.py](mercados/views.py), [mercados/serializers.py](mercados/serializers.py) | Lecturas HTTP y representación de recursos |
| [mercados/vistas_admin.py](mercados/vistas_admin.py) | Identidad administrativa, validación y respuestas |
| [mercados/administracion.py](mercados/administracion.py) | Cambios transaccionales de calendario y restricciones |
| [mercados/servicios.py](mercados/servicios.py) | Carga de calendario, evaluación y caché |
| [mercados/horario.py](mercados/horario.py) | Cálculos puros de horarios y suspensiones |
| [mercados/dominio/estado_mercado](mercados/dominio/estado_mercado) | Cadena de reglas y abstracción del reloj |
| [mercados/lider.py](mercados/lider.py), [mercados/planificador.py](mercados/planificador.py) | Exclusión mutua y generación de transiciones |
| [mercados/publicador.py](mercados/publicador.py), [mercados/sobre.py](mercados/sobre.py) | Entrega AMQP y contrato común de eventos |
| [mercados/management/commands](mercados/management/commands) | Procesos `planificador` y `publicar_outbox` |
| [mercados/migrations](mercados/migrations), [mercados/tests](mercados/tests) | Esquema, datos iniciales y pruebas |
| [docs/endpoints](docs/endpoints), [postman](postman) | Especificación OpenAPI estática y colección de integración |
| [Makefile](Makefile), [pyproject.toml](pyproject.toml), [.github/workflows](.github/workflows) | Calidad y despliegue |

El diseño separa transporte HTTP, servicios de aplicación, persistencia y lógica de calendario. El patrón **Chain of Responsibility** evalúa restricciones temporales, feriados, horario especial y horario regular en ese orden. Los objetos inmutables de calendario y la abstracción del reloj permiten probar instantes sin depender de la hora real.

El **outbox transaccional** registra los cambios junto con sus eventos en la misma base. Un proceso separado publica los mensajes. El **líder con arrendamiento Redis** coordina las réplicas del planificador. La caché sigue un esquema de lectura, cálculo ante ausencia y escritura con TTL.

```mermaid
flowchart LR
    C[Cliente] --> G[inf01: validación JWT]
    G --> A[API Django / DRF]
    A --> S[Servicios y reglas de calendario]
    S --> DB[(db01: bd_mercados)]
    S --> RC[(db04: caché de estado)]
    P[Planificadores] --> RS[(db05: lock de líder)]
    P --> S
    P --> DB
    DB --> O[Publicador outbox]
    O --> Q[inf02: RabbitMQ /critico]
    Q --> M[ms04]
    Q --> SH[Shovel hacia /soporte]
    SH --> N[ms08 y ms09]
```

## 3. Configuración e instalación

### 3.1. Prerrequisitos y puertos

Para reproducir el entorno de la imagen y de CI, utilizar Python 3.13, pip y un entorno virtual. La API puede ejecutarse localmente con SQLite y sin Redis. La operación con varios procesos o réplicas utiliza una base PostgreSQL compartida. El planificador requiere Redis de estado; el publicador requiere RabbitMQ y sus recursos de mensajería.

| Proceso o dependencia | Puerto / referencia |
|---|---|
| API local y contenedor web | `8000` |
| Comprobación del despliegue CD | `127.0.0.1:8102/salud` en el host |
| PostgreSQL | Puerto definido por `DATABASE_URL`, normalmente `5432` |
| Redis db04 y db05 | Puerto definido por sus URL, normalmente `6379` |
| RabbitMQ AMQP | `5672` por defecto |
| Planificador y publicador | Procesos de consola, sin puerto HTTP propio |

### 3.2. Variables de entorno

| Variable | Predeterminado | Función |
|---|---|---|
| `DJANGO_SECRET_KEY` | Clave aleatoria por proceso | Firma de mecanismos Django; usar valor estable en despliegue |
| `DJANGO_DEBUG` | `1` | Debug activo únicamente cuando el valor es `1`; usar `0` en producción |
| `DJANGO_ALLOWED_HOSTS` | `localhost,127.0.0.1` | Hosts admitidos, separados por comas |
| `DATABASE_URL` | SQLite local | Conexión PostgreSQL o alternativa soportada por dj-database-url |
| `REDIS_CACHE_URL` | Vacío | Caché opcional db04 |
| `MS02_ESTADO_TTL_SEGUNDOS` | `60` | Vigencia del estado cacheado |
| `REDIS_STATE_URL` | Vacío | Redis db05; obligatorio para iniciar el planificador |
| `MS02_LOCK_TTL_SEGUNDOS` | `30` | Duración del lock del líder |
| `MS02_PLANIFICADOR_INTERVALO` | `10` | Intervalo de ciclos en segundos; no debe superar la mitad del TTL |
| `RABBITMQ_URL_CRITICO` | Construida con las variables AMQP | Conexión al vhost `/critico`, codificado `/%2Fcritico` en la URL |
| `RABBITMQ_USER` | `ms02` | Usuario para construir la URL AMQP |
| `RABBITMQ_PASSWORD` | Vacío | Contraseña para construir la URL AMQP |
| `RABBITMQ_HOST`, `RABBITMQ_PORT` | `localhost`, `5672` | Host y puerto si no se define la URL completa |
| `RABBITMQ_EXCHANGE` | `acciones.eventos` | Exchange de publicación |
| `MS02_OUTBOX_LOTE` | `100` | Máximo de filas por lote |
| `MS02_OUTBOX_INTERVALO` | `1` | Espera en segundos cuando no hay eventos por publicar |
| `MS02_PAGE_SIZE` | `50` | Tamaño de página de acciones |
| `LOG_LEVEL` | `INFO` | Nivel del logger raíz |

Las URL y claves sensibles deben inyectarse desde el entorno o un archivo seguro excluido del control de versiones. Las conexiones Django tienen `conn_max_age=600`. El servicio utiliza UTC con `USE_TZ=True`; cada bolsa mantiene su zona IANA para interpretar sus horas locales.

### 3.3. Ejecución local

Comandos PowerShell desde la raíz del repositorio:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --require-hashes --only-binary :all: -r requirements-dev.lock
python manage.py migrate
python manage.py runserver 127.0.0.1:8000
```

Sin `DATABASE_URL`, las migraciones crean el esquema en la base SQLite local y cargan el catálogo inicial. Para usar PostgreSQL, definir la URL segura antes de migrar. Las siguientes asignaciones reutilizan valores ya suministrados en la sesión, sin incluir secretos literales:

```powershell
$env:DATABASE_URL = $env:MS02_LOCAL_DATABASE_URL
$env:DJANGO_SECRET_KEY = $env:MS02_LOCAL_DJANGO_SECRET
$env:REDIS_CACHE_URL = 'redis://localhost:6379/0'
$env:REDIS_STATE_URL = 'redis://localhost:6379/1'
$env:RABBITMQ_URL_CRITICO = $env:MS02_LOCAL_AMQP_URL
python manage.py migrate
```

Ejecutar cada proceso en una terminal con el mismo entorno y base compartida:

```powershell
# Terminal web
python manage.py runserver 127.0.0.1:8000

# Terminal del planificador; otra terminal puede ejecutar una segunda réplica
python manage.py planificador

# Terminal del publicador
python manage.py publicar_outbox
```

Para acceder a Django Admin con autenticación local de Django:

```powershell
python manage.py createsuperuser
```

La gestión transaccional de calendarios con eventos se realiza por la API administrativa. Django Admin ofrece edición directa de modelos; sus clases no invocan los casos de uso que escriben `HorarioMercadoCambiado` ni refrescan la caché al confirmar.

### 3.4. Docker

El [Dockerfile](Dockerfile) utiliza `python:3.13-slim`, instala las dependencias de ejecución y opera con el usuario UID 1001. El [entrypoint](docker-entrypoint.sh) ejecuta `migrate --noinput` antes del comando recibido. El comando predeterminado inicia Gunicorn sobre `0.0.0.0:8000` con dos workers.

```powershell
docker build -t acciones-ud/ms02:local .
docker run -d --name ms02 -p 127.0.0.1:8000:8000 --env-file <archivo-env-seguro> acciones-ud/ms02:local
docker run -d --name ms02-publicador --env-file <archivo-env-seguro> acciones-ud/ms02:local python manage.py publicar_outbox
docker run -d --name ms02-planificador-1 --env-file <archivo-env-seguro> acciones-ud/ms02:local python manage.py planificador
docker run -d --name ms02-planificador-2 --env-file <archivo-env-seguro> acciones-ud/ms02:local python manage.py planificador
```

El archivo de entorno debe configurar PostgreSQL compartido y dependencias accesibles desde los contenedores. En una red Docker común se usan nombres DNS de servicio; con Docker Desktop puede usarse `host.docker.internal` para acceder al host. `localhost` dentro de un contenedor identifica ese contenedor. Los comandos anteriores requieren que la conectividad correspondiente esté preparada. El Compose de operación se administra desde inf04.

## 4. Funcionamiento y persistencia

### 4.1. Catálogo y calendario efectivo

La migración de datos carga NYSE y NASDAQ, cinco sectores y treinta acciones. Configura ambas bolsas de lunes a viernes, de 09:30 a 16:00 en `America/New_York`, y registros concretos de calendario de 2026: cierre por Acción de Gracias, cierre temprano del día siguiente y Navidad. Los feriados son registros explícitos por fecha y mercado, sin recurrencia anual automática.

El estado se obtiene así:

1. Interpretar el instante en UTC y convertirlo a la zona IANA del mercado.
2. Aplicar una suspensión vigente del mercado completo si existe.
3. Resolver feriado cerrado u horario especial de la fecha local.
4. En ausencia de excepción, usar la franja del día de semana; sin franja, el mercado está cerrado.
5. Evaluar apertura con intervalo **[apertura, cierre)**: en el instante exacto de cierre ya está cerrado.
6. Si está cerrado, buscar la próxima apertura hasta 400 días y saltar suspensiones encadenadas; si está abierto, calcular el cierre, adelantándolo si comienza una suspensión.

Las suspensiones se interpretan como **[desde, hasta)**. Solo `alcance=mercado` y `tipo=suspension` cierran el mercado completo. Las restricciones sobre acciones y los demás tipos se conservan y se exponen como metadatos de restricción.

Los campos temporales de respuesta se serializan en ISO 8601 UTC con `Z`. El texto `proximoEvento` es descriptivo y utiliza las horas representativas del primer día configurado y sufijo `ET`; para decisiones operativas se utilizan `abierto`, `proximaApertura` y `proximoCierre`.

### 4.2. Administración

- El horario semanal se reemplaza mediante franjas por día o mediante una franja común con `diasOperacion`. Los días omitidos quedan sin operación. Se exige al menos un día, sin duplicados y con cierre posterior a apertura.
- Un feriado u horario especial se crea o reemplaza por fecha. La fecha de alta no puede ser anterior al día local del mercado. Un horario especial exige apertura y cierre válidos; un feriado cerrado limpia ambas horas.
- Las restricciones exigen fin posterior al inicio, fin futuro y duración máxima de 31 días. Para alcance de acción, el ticker debe pertenecer al mercado.
- Los cambios bloquean la fila del mercado con `select_for_update` y escriben el evento aplicable en la misma transacción. Tras confirmar, se recalcula la caché de estado.
- Repetir un PUT con el mismo horario no escribe evento y responde `eventoId: null`. El registro o reemplazo de un feriado sí genera su evento. Una restricción genera evento de calendario cuando representa una contingencia de suspensión del mercado.

### 4.3. Planificador y publicación

Cada réplica intenta adquirir `lock:scheduler-mercados` mediante `SET NX PX`. Renovación y liberación utilizan scripts Lua que comprueban el token propietario. El TTL predeterminado es 30 segundos y el ciclo de renovación es de 10 segundos; al perder Redis, la réplica deja de asumir liderazgo.

El líder calcula el estado efectivo sin usar la caché de lectura y lo compara con el último evento de apertura/cierre guardado en outbox. Si difiere, registra la transición y actualiza la caché. El identificador UUIDv5 depende de tipo, mercado e instante del cambio; la clave primaria evita duplicar una fila con esa identidad. Para reconstruir el último cambio examina hasta ocho días anteriores. Tras una interrupción, compara el estado efectivo actual, sin reproducir todas las transiciones intermedias. Si no existe evento previo, el estado anunciado inicial se considera cerrado.

```mermaid
sequenceDiagram
    participant P as Planificador líder
    participant D as PostgreSQL
    participant O as Publicador
    participant R as RabbitMQ
    P->>D: Leer calendario y último estado anunciado
    P->>P: Evaluar reglas y detectar transición
    P->>D: Crear evento outbox con UUID determinista
    O->>D: Bloquear lote pendiente con SKIP LOCKED
    O->>R: Mensaje persistente, mandatory, eventId
    R-->>O: Publisher confirm
    O->>D: Guardar publicado_en
```

El publicador usa `select_for_update(skip_locked=True)`, procesa por orden de creación y solo marca filas después de la confirmación AMQP. La garantía de entrega es **al menos una vez**: una caída entre confirmación y confirmación de la transacción puede reenviar el mismo `eventId`. Los consumidores deben deduplicar.

### 4.4. Modelo de almacenamiento

| Tabla / almacén | Contenido y restricciones |
|---|---|
| `mercado` | Código primario, nombre, país alfa-2, zona IANA, moneda y actualización |
| `horario_regular` | Mercado, día 0–6, apertura y cierre locales; único por mercado/día |
| `feriado` | Fecha, descripción, cierre total u horario especial; único por mercado/fecha |
| `sector` | Código y nombre del sector |
| `accion` | Ticker primario, empresa, sector, mercado y bandera `habilitada` |
| `restriccion` | UUID, alcance, ticker opcional, tipo, descripción y ventana temporal |
| `outbox` | `event_id`, tipo, payload JSON, creación y publicación; índice parcial de pendientes |
| db04 Redis | `mercado:{codigo}:estado`; JSON con estado, próximos instantes y motivo |
| db05 Redis | `lock:scheduler-mercados`; token de propiedad con expiración |

Las tablas de aplicación se crean mediante las migraciones Django, además de las tablas estándar de autenticación, sesiones y administración. La eliminación de un mercado propaga a horarios, feriados, acciones y restricciones; el sector de una acción está protegido frente a eliminación referenciada.

La caché de db04 es prescindible: si falla o su contenido no puede interpretarse, el estado se calcula desde los datos persistidos. Solo las consultas del instante actual usan caché; los cálculos de un instante explícito la omiten. La vigencia predeterminada es de 60 segundos; el planificador y las modificaciones administrativas también la refrescan.

## 5. Comunicación e integraciones

### 5.1. Endpoints implementados

Las rutas directas no llevan prefijo `/api`; inf01 lo agrega externamente. Se declaran sin barra final, salvo Django Admin.

| Método | Ruta | Respuesta / uso |
|---|---|---|
| GET | `/salud` | `{"servicio":"ms02","estado":"ok"}` |
| GET | `/mercados` | Lista de mercados y estado actual |
| GET | `/mercados/{codigo}` | Catálogo, horario representativo y restricciones vigentes |
| GET | `/mercados/{codigo}/estado` | Estado efectivo, motivo y próxima apertura/cierre |
| GET | `/mercados/{codigo}/calendario` | Feriados y horarios especiales registrados |
| GET | `/mercados/{codigo}/acciones` | Acciones del mercado, paginadas mediante `?page=2` |
| GET | `/acciones/{ticker}` | Empresa, sector, mercado, moneda y habilitación |
| GET | `/admin/mercados/{codigo}` | Horarios por día, feriados desde hoy, restricciones actuales/futuras y estado |
| PUT | `/admin/mercados/{codigo}/horario` | Reemplazo semanal; respuesta con `eventoId` |
| POST | `/admin/mercados/{codigo}/feriados` | Alta `201` o reemplazo `200` |
| DELETE | `/admin/mercados/{codigo}/feriados/{fecha}` | Retiro por fecha ISO; `204` |
| POST | `/admin/mercados/{codigo}/restricciones` | Alta de restricción temporal |
| DELETE | `/admin/mercados/{codigo}/restricciones/{id}` | Retiro por UUID; `204` |
| DELETE | `/admin/mercados/{codigo}/restricciones?id={uuid}` | Forma alternativa de retiro |
| Navegador | `/admin/` | Administración estándar con cuentas Django |

Los códigos de mercado y ticker se normalizan a mayúsculas en las consultas. La lista de acciones incluye la bandera y estado de habilitación; la consulta no filtra automáticamente las deshabilitadas. La paginación devuelve `count`, `next`, `previous` y `results`.

Ejemplo de lectura local:

```powershell
curl.exe http://localhost:8000/mercados/NYSE/estado
curl.exe 'http://localhost:8000/mercados/NASDAQ/acciones?page=1'
```

Ejemplo de cuerpo para reemplazar el horario semanal por la API administrativa:

```json
{
  "apertura": "09:30",
  "cierre": "16:00",
  "diasOperacion": ["LUNES", "MARTES", "MIERCOLES", "JUEVES", "VIERNES"],
  "motivo": "Configuración del calendario operativo"
}
```

El contrato de referencia se conserva en [contratos.md](contratos.md) y [openapi.yaml](docs/endpoints/openapi.yaml). Las rutas y comportamientos de este manual se contrastan con [mercados/urls.py](mercados/urls.py), las vistas y los servicios.

### 5.2. Eventos e integración

ms02 publica eventos; no implementa consumidores AMQP ni un inbox. El sobre plano JSON incluye `eventId`, `tipo`, `version: 1`, `productor: ms02` y `ocurridoEn`.

| Evento | Datos específicos principales | Uso por otros componentes |
|---|---|---|
| `MercadoAbierto` | `mercadoCodigo`, `zonaHoraria`, `motivo`, `proximoCierre` | ms04 libera órdenes encoladas; ms08 notifica |
| `MercadoCerrado` | `mercadoCodigo`, `zonaHoraria`, `motivo`, `proximaApertura` | ms04 y ms08 actualizan su operación |
| `HorarioMercadoCambiado` | Mercado, fecha, `tipoHorario`, horas anteriores/nuevas, motivo y `actorId`; según cambio, días afectados o ventana de vigencia | ms04 revisa órdenes en cola; ms08 notifica; ms09 audita |

Los valores de `tipoHorario` son `REGULAR`, `FERIADO`, `ESPECIAL` y `CONTINGENCIA`. Las horas de este evento usan `HH:MM`; `null` representa cierre de la franja correspondiente.

Se publica al exchange `acciones.eventos` del vhost `/critico`, con routing key igual al tipo, `message_id` igual al `eventId`, JSON UTF-8 y entrega persistente. La infraestructura configura permisos y bindings; el Shovel distribuye eventos hacia `/soporte` para componentes de soporte. `mandatory=True` permite detectar mensajes sin enrutamiento.

La API depende del gateway inf01 para identidad pública. No hay llamadas HTTP de negocio salientes a ms01, ms03, ms04, ms08 o ms09 en los módulos analizados: las integraciones se resuelven por lecturas de API/caché y publicación de eventos.

## 6. Seguridad y tolerancia a fallos

### 6.1. Identidad, permisos y validaciones

La API DRF configura autenticación y permisos predeterminados vacíos. **El JWT se valida en inf01**, que consulta a ms01 y reenvía identidad confiable. Las lecturas directas al servicio no requieren token en Django. La API administrativa exige `X-Usuario-Id` no vacío y el rol `ADMINISTRADOR` en `X-Usuario-Roles`, separados por comas; incorpora la identidad como actor del evento.

Esta arquitectura requiere que el puerto directo quede restringido a la red backend y que el gateway establezca las cabeceras de identidad. ms02 no verifica criptográficamente esas cabeceras. Django Admin utiliza su propio sistema de usuarios, sesiones y middleware CSRF, independiente del acceso JWT de la plataforma.

La configuración incluye middleware de seguridad y protección contra clickjacking, y validadores estándar de contraseñas Django. Para producción se establece `DJANGO_DEBUG=0`, hosts explícitos y una clave Django persistente. Una clave aleatoria por proceso invalida firmas y sesiones al reiniciar y no permite compartirlas de forma estable entre réplicas.

Los serializers verifican tipos, enumeraciones y límites de longitud. Los servicios administrativos validan coherencia de horas, fechas, pertenencia de acciones y duración de restricciones; el ORM y las restricciones únicas protegen integridad relacional. Los cambios transaccionales de calendario se serializan bloqueando su mercado.

### 6.2. Errores y recuperación

| Situación | Comportamiento |
|---|---|
| Identidad administrativa ausente | `401` con problema de identidad |
| Rol administrativo insuficiente | `403` |
| Recurso inexistente | `404` |
| Horario, fecha o restricción inválidos | `400`; errores de serializer incluyen `errores` por campo |
| Fallo de db04 o JSON de caché inválido | Registro de advertencia y cálculo sin caché |
| db05 no configurado | El comando planificador no inicia |
| Fallo al adquirir o renovar lock | La réplica no genera eventos como líder en ese ciclo |
| Error durante un ciclo | Se registra la excepción y el bucle continúa |
| RabbitMQ o base no disponibles durante publicación | Eventos conservados; reconexión tras cinco segundos |
| SIGTERM en procesos auxiliares | Cierre controlado; el líder intenta liberar su lock |

Las respuestas de negocio construidas por las utilidades del servicio usan RFC 7807, `application/problem+json`, con `type`, `title`, `status`, `detail` e `instance`. Las excepciones generales siguen el tratamiento de Django/DRF; no existe un manejador global propio que convierta todos los errores al mismo formato.

El publicador habilita confirmaciones, heartbeat de 60 segundos y timeout de conexión bloqueada de 30 segundos. Los eventos confirmados antes de un fallo parcial del lote se marcan en su transacción; los demás continúan pendientes. La deduplicación por identidad evita filas repetidas de una misma transición, pero no sustituye la idempotencia de los consumidores ni convierte la entrega AMQP en exactamente una vez.

## 7. Pruebas, operación y mantenimiento

### 7.1. Comandos de calidad y pruebas

Con el entorno virtual activo:

```powershell
python -m compileall -q config mercados
python -m ruff check .
python -m pylint config mercados --ignore=tests,migrations
python -m coverage run manage.py test
python -m coverage report
```

[Makefile](Makefile) agrupa los controles en `make lint`, `make pruebas` y `make calidad`. La cobertura considera el código de la aplicación y excluye migraciones, pruebas y el lanzador. `coverage report` exige al menos 80 %. Las pruebas incluyen calendario, horario de verano, suspensiones, API, administración, caché, liderazgo, planificador, servicios y publicación.

La integración HTTP utiliza la colección [Postman](postman/ms02-mercados.postman_collection.json):

```powershell
npx -y newman run postman/ms02-mercados.postman_collection.json -e postman/local.postman_environment.json --env-var baseUrl=http://localhost:8000
```

También puede ejecutarse `make integracion MS02_URL=http://localhost:8000`. Contra inf01, utilizar la base pública `/api` y configurar un token válido en el entorno de pruebas, sin incorporarlo al repositorio.

El workflow [calidad.yml](.github/workflows/calidad.yml) ejecuta calidad en PR hacia `main`, usa Python 3.13 e instala [requirements-dev.lock](requirements-dev.lock) con hashes y solo wheels. [cd.yml](.github/workflows/cd.yml) construye la imagen y recrea web, publicador y dos planificadores con el Compose externo; después verifica salud hasta cuarenta veces con intervalo de tres segundos.

### 7.2. Monitoreo y registros

`GET /salud` responde un JSON fijo y no comprueba PostgreSQL, Redis, RabbitMQ ni los procesos auxiliares. Debe acompañarse de supervisión del publicador, liderazgo, profundidad de colas y antigüedad del outbox.

Los logs se envían a consola con fecha, nivel, logger y mensaje; el nivel raíz se controla mediante `LOG_LEVEL`. Se registran cambios de liderazgo, transiciones, publicaciones confirmadas, fallos de caché y reconexiones.

```powershell
curl.exe -f http://localhost:8000/salud
docker logs --tail 100 ms02
docker logs --tail 100 ms02-publicador
docker logs --tail 100 ms02-planificador-1
docker logs --tail 100 ms02-planificador-2
```

Consulta operativa, con acceso autorizado a la base:

```sql
SELECT tipo, count(*) AS pendientes, min(creado_en) AS mas_antiguo
FROM outbox
WHERE publicado_en IS NULL
GROUP BY tipo;
```

### 7.3. Solución de problemas

| Síntoma | Comprobación y acción |
|---|---|
| Host rechazado por Django | Revisar `DJANGO_ALLOWED_HOSTS` y el Host recibido del proxy |
| API administrativa devuelve 401/403 | Verificar JWT en gateway y cabeceras confiables de usuario/roles |
| Estado difiere de lo esperado | Comprobar zona IANA, día local, horario semanal, feriados y suspensiones; revisar TTL de caché |
| Calendario de una fecha no coincide | Revisar el registro explícito del mercado; un feriado no se replica automáticamente a otro mercado ni a otro año |
| Planificador no inicia | Comprobar `REDIS_STATE_URL` y relación entre intervalo y TTL |
| No aparecen eventos de transición | Revisar proceso líder, último estado en outbox, reloj y calendario efectivo |
| Outbox aumenta | Revisar publicador, credenciales AMQP, vhost, exchange, bindings y confirmaciones |
| Mensaje no enrutable | Comprobar routing key y bindings; `mandatory` impide marcarlo como publicado sin ruta |
| Evento recibido más de una vez | Deduplicar por `eventId` en el consumidor |
| Cambio directo en Django Admin no notifica | Utilizar la API administrativa para cambios que deban emitir evento y refrescar caché |
| `/salud` está OK pero no hay notificaciones | Revisar por separado publicador, planificadores y dependencias; la salud web no realiza esas verificaciones |
| Sesión de Django Admin se pierde entre réplicas | Configurar la misma clave Django persistente y base compartida |

### 7.4. Mantenimiento

Respaldar PostgreSQL y conservar la configuración segura del despliegue. El historial del outbox participa en la comparación del estado anunciado del planificador; su retención debe planificarse sin eliminar indiscriminadamente las últimas transiciones de cada mercado. db04 puede reconstruirse; la expiración del lock de db05 permite retomar liderazgo.

Mantener actualizados los feriados y horarios especiales por bolsa y año mediante la API administrativa. Incorporar cambios de esquema con nuevas migraciones y validar los cálculos afectados con instantes fijos, incluidos límites de apertura, cierre y horario de verano. Al actualizar dependencias, mantener coherencia entre archivos de requisitos, lock, imagen y CI. En una restauración, verificar catálogo, calendario efectivo, outbox pendiente y liderazgo antes de reanudar el procesamiento completo.

**Alcance de verificación documental:** manual elaborado mediante lectura del código, migraciones, configuración, contratos y workflows. Los comandos se documentan para operación; no se ejecutaron instalaciones, migraciones ni pruebas durante su elaboración.
