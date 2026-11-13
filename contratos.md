# Contratos — ms02 Mercados

> Los esquemas de petición y respuesta, los códigos de error (RFC 7807) y los ejemplos están en [`docs/endpoints`](docs/endpoints) (README y `openapi.yaml`). Esta página resume endpoints y eventos.
>
> **Estado:** implementados los seis endpoints de lectura (S3-10) y, desde el 13 nov (S6-04, AUD-170), la administración de horario, feriados y restricciones con `HorarioMercadoCambiado` por outbox. Desde S5-07 el planificador con líder único anuncia `MercadoAbierto` y `MercadoCerrado` (también por outbox). Pendiente: habilitar o deshabilitar acciones.

**Convenciones de rutas**

- Las rutas públicas se exponen como `/api/<ruta>` a través de inf01 (Nginx) y requieren el JWT emitido por ms01.
- `/interno/*` solo existe en la red `backend`; nunca se publica en inf01.

## Endpoints REST

| Método | Ruta | Acceso | Descripción |
|---|---|---|---|
| GET | `/mercados` | JWT | Lista de mercados con su estado actual. |
| GET | `/mercados/{codigo}` | JWT | Detalle: zona horaria, horario y restricciones vigentes. |
| GET | `/mercados/{codigo}/estado` | JWT | Abierto o cerrado, y próxima apertura. |
| GET | `/mercados/{codigo}/calendario` | JWT | Feriados y horarios especiales. |
| GET | `/mercados/{codigo}/acciones` | JWT | Acciones habilitadas en el mercado. |
| GET | `/acciones/{ticker}` | JWT | Propiedades estáticas de una acción (ticker, empresa, sector). |
| GET | `/admin/mercados/{codigo}` | JWT · administrador | Vista para administrar: horario por día, feriados futuros, restricciones y estado. |
| PUT | `/admin/mercados/{codigo}/horario` | JWT · administrador | Reemplaza el horario semanal; publica `HorarioMercadoCambiado`. |
| POST | `/admin/mercados/{codigo}/feriados` | JWT · administrador | Registra un feriado u horario especial; publica `HorarioMercadoCambiado`. |
| DELETE | `/admin/mercados/{codigo}/feriados/{fecha}` | JWT · administrador | Quita el feriado; publica `HorarioMercadoCambiado`. |
| POST, DELETE | `/admin/mercados/{codigo}/restricciones` (DELETE con `?id=` o `/{id}`) | JWT · administrador | Crea o retira una restricción temporal; una suspensión del mercado (contingencia) publica `HorarioMercadoCambiado`. |
| POST, DELETE | `/admin/mercados/{codigo}/acciones/{ticker}` | JWT · administrador | Habilita o deshabilita una acción. |

## Eventos publicados (RabbitMQ, con outbox)

| Evento | Canal | Consumidores |
|---|---|---|
| `MercadoAbierto` | `/critico` → `/soporte` | ms04 (libera órdenes encoladas), ms08 |
| `MercadoCerrado` | `/critico` → `/soporte` | ms04, ms08 |
| `HorarioMercadoCambiado` | `/critico` → `/soporte` | ms04 (pasa órdenes a En Revisión), ms08, ms09 · **publicado desde el 13 nov** (outbox + `ms02-publicador`). Cuerpo E06: `mercadoCodigo`, `fecha`, `tipoHorario`, `abreAnterior`, `cierraAnterior`, `abreNuevo`, `cierraNuevo` (`HH:MM` o null), `motivo` (+ `diasAfectados`, `vigenteDesde`, `vigenteHasta`, `actorId`) |

## Datos compartidos por caché

| Clave | Almacén | Lectores |
|---|---|---|
| `mercado:{codigo}:estado` | db04 | ms04, frontend (vía API) |
