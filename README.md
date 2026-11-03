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
- Planificador con APScheduler o Celery beat.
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

Fuera de este sprint: el scheduler con líder único que publica `MercadoAbierto`/`MercadoCerrado` (S5-07) y la administración de horarios (S6-04).

## Pendientes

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
