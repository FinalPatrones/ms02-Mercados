# ms02 — Mercados

Microservicio de **Acciones UD**, plataforma web de day trading del proyecto final de *Diseño Arquitectural de Software y Patrones* (Universidad Distrital).

| Campo | Valor |
|---|---|
| ID | ms02 |
| Dominio | Mercado |
| Lenguaje / framework | Python · Django |
| Almacenamiento | db01 PostgreSQL (`bd_mercados`) · db04 redis-cache · db05 redis-state |
| Contratos | [contratos.md](contratos.md) · [docs/endpoints](docs/endpoints) (OpenAPI) |
| Estado | Catálogo y estado implementados (S3-10): 6 endpoints de lectura, datos iniciales y lógica "¿está abierto?" |

## Qué hace

Es la **fuente única de verdad de la información estática de los mercados**: qué mercados y acciones están habilitados, sus zonas horarias, horarios, feriados y restricciones, y si un mercado está abierto en un momento dado.

- Catálogo de mercados (NYSE, NASDAQ, LSE, TSE, ASX, según el alcance definido) con su zona horaria.
- Catálogo de acciones habilitadas por mercado: ticker, nombre de la empresa y sector.
- Horario regular, feriados y horarios especiales; restricciones temporales sobre un mercado o una acción.
- Responde "¿está abierto?" y calcula la próxima apertura (necesario para encolar órdenes fuera de horario).
- Planificador con **líder único** que publica `MercadoAbierto` y `MercadoCerrado` exactamente una vez.
- Módulo de administración para modificar horarios y publicar `HorarioMercadoCambiado`.

## Para qué lo hace

Las órdenes solo se pueden ejecutar con el mercado abierto, y las órdenes fuera de horario deben liberarse en el momento exacto de la apertura. Si cada servicio llevara su propio calendario, habría desacuerdos sobre cuándo abre un mercado y las órdenes encoladas podrían liberarse dos veces o ninguna. ms02 centraliza ese conocimiento y lo anuncia por eventos. Además permite que un administrador cambie horarios **sin desplegar código**.

## Cómo lo hace

**Stack previsto**

- Django con **Django Admin** para el módulo de configuración de mercados (CRUD administrativo casi sin código).
- `zoneinfo` (biblioteca estándar) para zonas horarias y cambios de horario de verano.
- Cliente de RabbitMQ (por ejemplo `pika`/`kombu`) para publicar en inf02, vhost `/critico`.

**Líder único:** varias réplicas pueden estar corriendo, pero solo la que obtiene el lock `lock:scheduler-mercados` en db05 dispara los eventos de apertura y cierre. Así `MercadoAbierto` se anuncia una sola vez y ms04 no libera dos veces las órdenes encoladas.

**Caché de estado:** el estado abierto/cerrado de cada mercado se guarda en db04 (`mercado:{codigo}:estado`) para lecturas rápidas de ms04 y del frontend.

**Publicación de eventos:** outbox transaccional en `bd_mercados`.

**Datos**

| Almacén | Contenido |
|---|---|
| db01 · `bd_mercados` | mercados, acciones, horarios, feriados, restricciones, outbox |
| db04 | `mercado:{codigo}:estado` |
| db05 | `lock:scheduler-mercados` (elección de líder) |

**Eventos**

- Publica: `MercadoAbierto`, `MercadoCerrado`, `HorarioMercadoCambiado`.

**Principios de diseño**

| Principio | Qué facilita |
|---|---|
| Fuente única de verdad | Los horarios viven en un solo lugar; nadie duplica calendarios. |
| Configuración sobre código | Cambiar un horario o feriado no requiere desplegar. |
| Exclusión mutua (líder único) | La apertura se anuncia una sola vez aunque haya varias réplicas. |
| Separación por tasa de cambio | Lo estático (ms02) está separado de lo que cambia cada segundo (ms03). |

## Implementado en este sprint (S3-10 · HU-16)

Catálogo de mercados y acciones y respuesta a "¿está abierto?":

- **Modelos (3FN):** `Mercado`, `HorarioRegular`, `Feriado`, `Sector`, `Accion` y `Restriccion`.
- **Datos iniciales** (migración `0002_datos_iniciales`): NYSE y NASDAQ (L-V 9:30–16:00 ET), 5 sectores (`TECNOLOGIA`, `SALUD`, `FINANCIERO`, `ENERGIA`, `CONSUMO`), 30 acciones conocidas disponibles en Alpaca y los feriados restantes de 2026 de la NYSE (Acción de Gracias, cierre temprano el 27 de noviembre y Navidad).
- **Lógica "¿está abierto?"** en funciones puras (`mercados/horario.py`): `esta_abierto(mercado, instante_utc) -> (abierto, proxima_apertura)` y `calcular_estado`. Usa `zoneinfo`, así que el horario de verano se maneja solo; nunca usa la hora del servidor ni un desfase fijo.
- **API DRF** con los cinco endpoints del sprint, más `/mercados/{codigo}/calendario`, con paginación en las listas de acciones. Las respuestas siguen los esquemas de [docs/endpoints](docs/endpoints).
- **Caché del estado** en db04 (`mercado:{codigo}:estado`, TTL 60 s). Si Redis no responde, el estado se calcula igual (db04 es volátil).
- **Django Admin** para cargar mercados, horarios, feriados y acciones sin tocar código.

## Planificador (S5-07)

`python manage.py planificador` se levanta en **2 réplicas**. Solo la que tiene el lock `lock:scheduler-mercados` (db05, TTL 30 s, renovado cada 10 s) trabaja; si cae, otra lo toma en menos de 30 s. Cada ciclo compara el estado efectivo de cada mercado (horario, feriados, cierres tempranos, horario de verano y suspensiones) con el último evento anunciado y, si cambió, escribe `MercadoAbierto` o `MercadoCerrado` en el outbox con un `event_id` determinista (tipo + mercado + instante). Los publica `ms02-publicador`, así que **ambos contenedores son necesarios**. Una suspensión anuncia `MercadoCerrado` y, al terminar, `MercadoAbierto`. Sin `REDIS_STATE_URL` el comando no arranca.

Variables: `REDIS_STATE_URL` (obligatoria), `MS02_LOCK_TTL_SEGUNDOS` (30), `MS02_PLANIFICADOR_INTERVALO` (10, máximo la mitad del TTL).

## Administración de horarios, feriados y contingencias (S6-04 · AUD-170 · escenario 7)

El administrador cambia el horario sin desplegar, y el cambio se refleja de inmediato:

| Método | Ruta (inf01: `/api/...`) | Qué hace |
|---|---|---|
| GET | `/admin/mercados/{codigo}` | Horario por día, feriados de hoy en adelante, restricciones vigentes o futuras y estado. |
| PUT | `/admin/mercados/{codigo}/horario` | Reemplaza el horario semanal: `horarios` por día, o `apertura`, `cierre` y `diasOperacion`. |
| POST | `/admin/mercados/{codigo}/feriados` | Feriado (`cerrado: true`) u horario especial (`apertura`, `cierre`). Si la fecha ya tenía uno, lo reemplaza. |
| DELETE | `/admin/mercados/{codigo}/feriados/{fecha}` | Ese día vuelve al horario regular. |
| POST | `/admin/mercados/{codigo}/restricciones` | Restricción de mercado o de acción. Una `suspension` del mercado completo es una **contingencia**: lo cierra durante `[desde, hasta)`. |
| DELETE | `/admin/mercados/{codigo}/restricciones/{id}` (o `?id=`) | La retira; si era una suspensión, el mercado vuelve a su horario. |

- **Solo administrador:** se exige `X-Usuario-Id` (si falta, 401) y el rol `ADMINISTRADOR` en `X-Usuario-Roles` (si no lo tiene, 403). Los dos los reenvía inf01. Los errores van en `application/problem+json`; los de validación llevan `errores` por campo.
- **Validaciones:** el cierre debe ser posterior a la apertura; no se aceptan días repetidos ni feriados en fechas pasadas; un horario especial necesita sus horas; una restricción va de 1 segundo a 31 días y la acción debe ser de ese mercado.
- **Evento E06 `HorarioMercadoCambiado`:** se escribe en la tabla `outbox` en la **misma transacción** que el cambio. El contenedor `ms02-publicador` (`python manage.py publicar_outbox`) lo lleva a `/critico` (`acciones.eventos`) con publisher confirms.
  - **Payload:** el del contrato, `mercadoCodigo`, `fecha`, `tipoHorario` (REGULAR, FERIADO, ESPECIAL o CONTINGENCIA), `abreAnterior`/`cierraAnterior`/`abreNuevo`/`cierraNuevo` (`HH:MM`, o null = cerrado) y `motivo`. Se agregan `diasAfectados`, `vigenteDesde`/`vigenteHasta` y `actorId`.
  - **Quién lo consume:** ms04 pasa a En Revisión las órdenes en cola (AUD-171); ms08 avisa a los suscritos a la apertura o el cierre; ms09 lo audita.
  - **Sin cambios no hay evento:** un PUT con el mismo horario responde `eventoId: null`.
- **Caché:** al confirmar, se recalcula `mercado:{codigo}:estado` en db04 y no se espera el TTL.
- **Estado con contingencias:** `aplicar_suspensiones` (función pura) cierra el mercado durante la suspensión, salta las suspensiones al calcular la próxima apertura y adelanta el próximo cierre si una empieza antes. `motivo: suspension`.
- **Configuración:**
  - `RABBITMQ_URL_CRITICO` llega en `ms02.datos.env` (inf05 ya da a ms02 permiso de publicar en `/critico`);
  - `MS02_OUTBOX_LOTE` (100) y `MS02_OUTBOX_INTERVALO` (1 s).

## Pendientes

- Habilitar o deshabilitar acciones (`POST|DELETE /admin/mercados/{codigo}/acciones/{ticker}`): están en el contrato y aún no se implementan.
- OpenAPI generada desde el código (drf-spectacular en `/docs/`, regla §10). Hoy `docs/endpoints/openapi.yaml` se mantiene a mano.

- **PV-01:** alcance de bolsas. Alpaca solo cubre EE. UU.; LSE, TSE y ASX dependen del acta de constitución. El modelo ya permite agregarlas sin cambiar el código (basta cargar datos).

## Ejecución local

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (en Linux/Mac: source .venv/bin/activate)
pip install -r requirements-dev.txt
python manage.py migrate         # crea el esquema y carga los datos iniciales
python manage.py runserver       # levanta el servicio en http://localhost:8000
```

Requiere Python 3.12 o superior. En local usa SQLite; en la VPS, `DATABASE_URL` (db01 PostgreSQL) llega en `ms02.datos.env` desde inf05.

## Calidad y pruebas

```bash
make calidad       # compileall + Ruff + Pylint + pruebas con cobertura >= 80 %
make lint          # solo compilación y linters
make pruebas       # pruebas con cobertura
make integracion   # colección Postman contra un ms02 levantado (MS02_URL)
```

`make calidad` corre también en `.github/workflows/calidad.yml` en cada PR hacia `main`. La colección Postman está en [`postman/`](postman/). Contra la VPS: `make integracion MS02_URL=http://51.161.102.40/api` con un token válido en el entorno.

## Referencias

- Catálogo de arquitectura, sección 3.1.
- [contratos.md](contratos.md)

## Licencia

Software propietario. © 2026 Daniel Mateo Ballesteros Molina, Carlos Alberto Barriga Gamez, Laura Culma y Alejandro Nuñez. Todos los derechos reservados.

No se permite usar, copiar, modificar, distribuir ni desplegar este código sin autorización escrita de los titulares. El docente y los evaluadores de la Universidad Distrital pueden consultarlo y ejecutarlo para revisarlo y calificarlo. Las dependencias de terceros conservan sus propias licencias. Las condiciones completas están en [`LICENSE`](LICENSE).
