# 2026-11-13 · Administración de horarios, feriados y contingencias (S6-04, AUD-170)

Rama: `feat/ms02/horarios/administracion-y-aviso`. Referencias: HU-17, RF-14, CU-05, escenario 7.

## Qué se hizo

- **API `/admin/mercados/{codigo}`** (solo ADMINISTRADOR): vista completa, `PUT /horario`, `POST /feriados`, `DELETE /feriados/{fecha}`, `POST /restricciones` y `DELETE /restricciones[/{id} | ?id=]`.
- **Casos de uso** en `mercados/administracion.py`: cada uno cambia db01 y escribe `HorarioMercadoCambiado` en el outbox **en la misma transacción**, y con `transaction.on_commit` refresca `mercado:{codigo}:estado` en db04.
- **Outbox y publicador**, igual que ms09:
  - tabla `outbox` (migración `0003`) y `mercados/sobre.py` (sobre plano);
  - `mercados/publicador.py` (publisher confirms, `mandatory`, `message_id` = `eventId`);
  - comando `publicar_outbox`, para el contenedor `ms02-publicador`.
- **Contingencias:** `aplicar_suspensiones` en `horario.py` (puro). Una `suspension` del mercado completo lo cierra en `[desde, hasta)`, la próxima apertura salta las suspensiones (también las encadenadas) y una suspensión futura adelanta el próximo cierre.

## Decisiones

- **Contrato E06:** el payload sigue `docs/arquitectura/contratos-eventos.md`, que es lo que ya lee ms08:
  - `tipoHorario` (no `tipo`, que choca con el sobre), con los valores REGULAR, FERIADO, ESPECIAL o CONTINGENCIA;
  - horas en `HH:MM`, y null = cerrado todo el día;
  - se agregan `diasAfectados`, `vigenteDesde`/`vigenteHasta` y `actorId`, que ms09 usa para auditar.
- **El horario semanal se reemplaza completo:** los días que no vienen no operan. La fecha del evento es el primer día afectado desde hoy. Si nada cambia, no hay evento.
- **Las dos formas del contrato:** la API acepta `horarios` por día (lo que usa el frontend) y también la forma corta del borrador (`apertura`, `cierre`, `diasOperacion`); igual con `nombre`/`tipo` en feriados y `?id=` al retirar una restricción.
- **Validaciones:**
  - cierre posterior a la apertura;
  - sin días repetidos;
  - sin feriados en fechas pasadas, en la hora local del mercado;
  - un horario especial lleva sus horas;
  - una restricción dura como máximo 31 días (para algo permanente se cambia el horario) y la acción debe ser de ese mercado.
- **Lo que queda fuera:** habilitar o deshabilitar acciones sigue en el contrato como pendiente.

## Verificación

- **`make calidad`:** compileall, Ruff sin hallazgos y Pylint 10/10; **60 pruebas** en verde y cobertura de **98 %**. Las mismas 60 pasan también contra **PostgreSQL 18** (`DATABASE_URL`).
- **Pruebas nuevas:**
  - suspensiones (puras);
  - permisos 401/403;
  - horario, con el evento y su payload exacto, sin cambios, un día que deja de operar, validaciones y la forma del contrato;
  - feriados, especiales, reemplazo y quitar;
  - contingencia, que cierra el estado y se refleja en db04;
  - restricción de acción sin evento;
  - publicador y comando, con reconexión y cierre limpio.
- **Postman** contra ms02 sobre PostgreSQL: **19 peticiones y 21 aserciones, 0 fallos** (10 peticiones de administración nuevas).
- **RabbitMQ real** (`rabbitmq:4`, vhost `/critico`, `acciones.eventos` con `ms04.eventos` enlazada a `HorarioMercadoCambiado`): `publicar_outbox` entregó los 6 eventos de la corrida de Postman y dejó 0 pendientes. El mensaje lleva `message_id` = `eventId`, `delivery_mode` 2 y el payload E06 completo.
