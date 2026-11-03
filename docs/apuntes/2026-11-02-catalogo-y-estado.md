# 02-nov-2026 · Catálogo de mercados y estado "¿está abierto?" (S3-10)

Rama: `feat/ms02/mercados/catalogo-y-estado` (desde `main`).

- **Por qué:** ms02 es la fuente única de verdad de la información estática del mercado (HU-16, RF-50). Antes el repo solo tenía el esqueleto de Django y el CI. Este trabajo implementa el catálogo (bolsas y acciones), el horario y la respuesta a "¿está abierto?" con la próxima apertura. Los precios siguen siendo de ms03 (separación por tasa de cambio).

- **Modelos (3FN):** `Mercado` (codigo, nombre, pais, zona_horaria, moneda), `HorarioRegular` (por día de semana, en hora local del mercado), `Feriado` (feriado o cierre temprano), `Sector` y `Accion` (ticker, empresa, sector, mercado, habilitada). Se incluyó `Restriccion` porque el contrato de `GET /mercados/{codigo}` expone `restriccionesVigentes`; su administración fina queda para después.

- **Lógica de horario (`mercados/horario.py`):** funciones puras, sin BD ni Redis, fáciles de probar.
  - `esta_abierto(mh, instante_utc) -> (abierto, proxima_apertura)` y `calcular_estado` (añade próximo cierre y motivo).
  - Orden de resolución: feriado/horario especial → día de la semana → horario regular.
  - Se usa `zoneinfo` (`America/New_York`): el horario de verano se maneja solo. Nunca se usa la hora del servidor ni un desfase fijo tipo "UTC−5".
  - Abierto en `[apertura, cierre)`: a las 16:00:00 en punto ya está cerrado.

- **Datos iniciales** (migración de datos `0002`, reversible, idempotente con `update_or_create`): NYSE y NASDAQ L-V 9:30–16:00 ET; sectores `TECNOLOGIA`, `SALUD`, `FINANCIERO`, `ENERGIA`, `CONSUMO` (los mismos que los intereses del usuario, S3-04); 30 acciones conocidas disponibles en Alpaca; feriados 2026 restantes de la NYSE (Acción de Gracias 26-nov cerrado, cierre temprano 27-nov a las 13:00, Navidad 25-dic cerrado). Al desplegar, el entrypoint corre `migrate`, así que la VPS queda con los datos cargados.

- **API (DRF):** los cinco endpoints del sprint más `/mercados/{codigo}/calendario`. Las listas de acciones van paginadas (`PageNumberPagination`, 50 por página). Las fechas-hora salen en ISO 8601 UTC con `Z`; las horas locales en `HH:MM:SS`. Los 404 van en `application/problem+json` (RFC 7807). Las rutas se montan en la raíz (`/mercados`, `/acciones`) porque inf01 antepone `/api` y lo reescribe.

- **Caché (db04):** el estado "ahora" se guarda en `mercado:{codigo}:estado` con TTL de 60 s. El cliente Redis es perezoso y opcional: si `REDIS_CACHE_URL` está vacío o Redis falla, el estado se calcula igual (db04 es volátil, su pérdida no rompe nada).

- **Cambio de hora (CA3):** EE. UU. pasó a horario estándar el domingo 1-nov-2026. Hay una prueba para el lunes 2-nov a las 9:30 ET, que en UTC son las 14:30 (no las 13:30). También se prueba un instante antes del cambio (30-oct), donde 9:30 ET son las 13:30 UTC.

- **Verificación:**
  - 31 pruebas (unitarias de `esta_abierto` con instantes fijos, servicio con/sin caché, y API con el cliente de DRF: listado, detalle, 404 y paginación). Cobertura 95 %.
  - `make calidad` en verde: compileall, Ruff y Pylint 10/10.
  - Colección Postman (`postman/ms02-mercados.postman_collection.json`) verde con Newman: 9 peticiones, 11 aserciones, 0 fallos.

- **Pendiente:** scheduler con líder único que publica `MercadoAbierto`/`MercadoCerrado` (S5-07) y administración de horarios con `HorarioMercadoCambiado` (S6-04).
