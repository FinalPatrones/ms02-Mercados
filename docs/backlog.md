# Backlog — ms02 Mercados

Tareas propias de este repositorio. Las globales y de interoperabilidad están en `ProyectoFinal/backlog.md`.

Estados: `[ ]` pendiente · `[~]` en curso · `[x]` hecho (con fecha).

## Hecho

- [x] 02-nov · Catálogo de mercados y acciones, estado "¿está abierto?" con `zoneinfo` y caché en db04 (S3-10). Apunte `2026-11-02-catalogo-y-estado.md`.
- [x] 13-nov · Administración de horario regular, feriados, horarios especiales y contingencias (S6-04, AUD-170), con `HorarioMercadoCambiado` por outbox, `ms02-publicador` y refresco de db04. Rama `feat/ms02/horarios/administracion-y-aviso`. Apunte `2026-11-13-administracion-horarios.md`.

- [x] 15-nov · **Planificador en producción (S5-07, AUD-162):** inf04 agrega `ms02-planificador-1` y `-2` (rama `feat/inf04/mercados/ms02-planificador`); el CD de ms02 los recrea (rama `ci/ms02/despliegue/recrear-planificador`). Los bindings `MercadoAbierto`/`MercadoCerrado` → `ms04.eventos` ya estaban en inf05 `main` y ms02 ya recibe `REDIS_STATE_URL`. Prueba real con 2 réplicas, PostgreSQL, Redis y RabbitMQ: cada evento sale una vez, relevo en 6,2 s al matar al líder, 1,3 s con apagado ordenado. Apunte `2026-11-15-planificador-dos-replicas.md`.

## Pendiente

- [x] 13-nov · El CD recrea `ms02` y `ms02-publicador` (inf04 #15 agrega el contenedor). Rama `ci/ms02/despliegue/recrear-publicador`.
- [ ] Habilitar o deshabilitar acciones (`/admin/mercados/{codigo}/acciones/{ticker}`).
- [ ] OpenAPI generada desde el código con drf-spectacular en `/docs/` (regla §10) y su ruta `/ms02/docs/` en inf04.
