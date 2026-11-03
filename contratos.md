# Contratos — ms02 Mercados

> Los esquemas de petición y respuesta, los códigos de error (RFC 7807) y los ejemplos están en [`docs/endpoints`](docs/endpoints) (README y `openapi.yaml`). Esta página resume endpoints y eventos.
>
> **Estado (S3-10):** implementados los seis endpoints de lectura —`GET /mercados`, `/mercados/{codigo}`, `/mercados/{codigo}/estado`, `/mercados/{codigo}/calendario`, `/mercados/{codigo}/acciones` y `/acciones/{ticker}`— con sus esquemas de respuesta. Los endpoints `/admin/*` y los eventos (`MercadoAbierto`, `MercadoCerrado`, `HorarioMercadoCambiado`) quedan para sprints posteriores (S5-07, S6-04).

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
| PUT | `/admin/mercados/{codigo}/horario` | JWT · administrador | Modifica apertura y cierre; publica `HorarioMercadoCambiado`. |
| POST | `/admin/mercados/{codigo}/feriados` | JWT · administrador | Registra un feriado u horario especial. |
| POST, DELETE | `/admin/mercados/{codigo}/restricciones` | JWT · administrador | Crea o retira una restricción temporal. |
| POST, DELETE | `/admin/mercados/{codigo}/acciones/{ticker}` | JWT · administrador | Habilita o deshabilita una acción. |

## Eventos publicados (RabbitMQ, con outbox)

| Evento | Canal | Consumidores |
|---|---|---|
| `MercadoAbierto` | `/critico` → `/soporte` | ms04 (libera órdenes encoladas), ms08 |
| `MercadoCerrado` | `/critico` → `/soporte` | ms04, ms08 |
| `HorarioMercadoCambiado` | `/critico` → `/soporte` | ms04 (pasa órdenes a En Revisión), ms08, ms09 |

## Datos compartidos por caché

| Clave | Almacén | Lectores |
|---|---|---|
| `mercado:{codigo}:estado` | db04 | ms04, frontend (vía API) |
