#!/bin/sh
# Entrypoint de ms02. Aplica las migraciones (esquema de bd_mercados en db01 y
# los datos iniciales: NYSE, NASDAQ, sectores, acciones y feriados 2026) y luego
# ejecuta el comando recibido (gunicorn). Así el despliegue en la VPS queda con
# los datos cargados (DoD de S3-10).
set -e

echo "ms02: aplicando migraciones…"
python manage.py migrate --noinput

exec "$@"
