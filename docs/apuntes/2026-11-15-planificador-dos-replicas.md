# Planificador con dos réplicas: despliegue y prueba real (15-nov-2026)

**Tarea:** AUD-162 (S5-07) · Código del planificador: FinalPatrones/ms02-Mercados#4 (fusionado el 13-nov).

## Qué faltaba para cumplir el criterio en producción

1. **inf04:** no existía el contenedor. Se agregan `ms02-planificador-1` y `ms02-planificador-2` (`python manage.py planificador`, misma imagen, sin el entrypoint de migraciones, `mem_limit: 128m`, `stop_grace_period: 15s`, mismos `ms02.env` y `ms02.datos.env`). Rama de inf04 `feat/inf04/mercados/ms02-planificador`.
2. **inf05:** sin cambios. `inf02_consumidores.critico.ms04` ya enlaza `MercadoAbierto` y `MercadoCerrado`, y `redis_state_clientes` ya incluye ms02 (`REDIS_STATE_URL` en `ms02.datos.env`).
3. **CD de ms02:** recrea también los dos planificadores (si no, se quedan con la imagen anterior). Esta rama.

## Prueba real (local)

Imagen de ms02 construida desde `main`; PostgreSQL 16, Redis 7 y RabbitMQ 3.13 reales en una red Docker; `/critico` con `acciones.eventos` (topic) y la cola `ms04.eventos` enlazada a los dos eventos, como en inf05. Publicador del outbox y dos planificadores con `MS02_PLANIFICADOR_INTERVALO=2` y `MS02_LOCK_TTL_SEGUNDOS=6`. Para forzar transiciones se le puso a NYSE un horario de domingo: abre a +30 s y cierra a +150 s.

| Caso | Resultado |
|---|---|
| Arranque | La réplica 1 toma `lock:scheduler-mercados`; la 2 espera. El lock se renueva (PTTL ≈ 5,6 s). Sin transiciones, no sale ningún evento. |
| Apertura | Solo la réplica 1 escribe `MercadoAbierto` NYSE (14:57:20 UTC); el publicador lo publica. |
| Caída del líder (`docker kill`, SIGKILL, sin liberar el lock) | La réplica 2 toma el lock **6,2 s** después (vence el TTL). |
| Cierre | Solo la réplica 2 escribe `MercadoCerrado` NYSE (14:59:20 UTC). |
| Cola `ms04.eventos` | **2 mensajes**, uno por evento, con `eventId` determinista y `proximoCierre` / `proximaApertura`. |
| Réplica revivida | No crea eventos duplicados (el estado coincide con el último anunciado). |
| Apagado ordenado (`docker stop`, SIGTERM) | Libera el lock al instante; la otra réplica lo toma **1,3 s** después. |

Con los valores de producción (intervalo 10 s, TTL 30 s) el relevo tras una caída tarda hasta ~30 s.
