# Backlog — ms02 Mercados

Tareas propias de este repositorio. Las globales y de interoperabilidad están en `ProyectoFinal/backlog.md`.

Estados: `[ ]` pendiente · `[~]` en curso · `[x]` hecho (con fecha).

## Hecho

- [x] 02-nov · Catálogo de mercados y acciones, estado "¿está abierto?" con `zoneinfo` y caché en db04 (S3-10). Apunte `2026-11-02-catalogo-y-estado.md`.
- [x] 13-nov · Administración de horario regular, feriados, horarios especiales y contingencias (S6-04, AUD-170), con `HorarioMercadoCambiado` por outbox, `ms02-publicador` y refresco de db04. Rama `feat/ms02/horarios/administracion-y-aviso`. Apunte `2026-11-13-administracion-horarios.md`.

## Pendiente

- [x] 13-nov · El CD recrea `ms02` y `ms02-publicador` (inf04 #15 agrega el contenedor). Rama `ci/ms02/despliegue/recrear-publicador`.
- [ ] Habilitar o deshabilitar acciones (`/admin/mercados/{codigo}/acciones/{ticker}`).
- [ ] inf04: servicio `ms02-planificador` (`python manage.py planificador`, 2 réplicas, con `REDIS_STATE_URL` de db05) y bindings `MercadoAbierto`/`MercadoCerrado` hacia `ms04.eventos`.
- [ ] Prueba real con 2 réplicas y db05 (matar al líder y ver el relevo); las pruebas automáticas usan un Redis simulado (S5-07).
- [ ] OpenAPI generada desde el código con drf-spectacular en `/docs/` (regla §10) y su ruta `/ms02/docs/` en inf04.
