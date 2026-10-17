# Contratos — ms02 Mercados

> **Estado: borrador.** Solo se enuncian los endpoints y eventos que debe tener el servicio. Los esquemas de petición y respuesta, los códigos de error y el versionado se definirán durante el desarrollo.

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
