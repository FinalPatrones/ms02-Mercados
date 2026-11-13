"""Planificador de ms02 (S5-07): anuncia MercadoAbierto y MercadoCerrado.

Se puede levantar en varias réplicas (``python manage.py planificador``): solo la que
tiene el lock ``lock:scheduler-mercados`` en db05 genera los eventos. Si el líder cae,
el lock vence y otra réplica lo toma. Los eventos se escriben en el outbox; los publica
``ms02-publicador`` (``publicar_outbox``).
"""

import logging
import signal
import time

import redis
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from ...lider import LockLider
from ...planificador import Planificador

log = logging.getLogger(__name__)


def _detener(_signum, _frame):
    raise KeyboardInterrupt  # el finally libera el lock


class Command(BaseCommand):
    help = 'Planificador con líder único: anuncia MercadoAbierto y MercadoCerrado.'

    def handle(self, *args, **_opciones):
        if not settings.REDIS_STATE_URL:
            raise CommandError('REDIS_STATE_URL (db05) es obligatorio: sin lock podría anunciar doble.')
        ttl = settings.MS02_LOCK_TTL_SEGUNDOS
        intervalo = settings.MS02_PLANIFICADOR_INTERVALO
        if intervalo * 2 > ttl:
            raise CommandError(
                'MS02_PLANIFICADOR_INTERVALO debe ser como máximo la mitad de MS02_LOCK_TTL_SEGUNDOS.')

        cliente = redis.from_url(settings.REDIS_STATE_URL, socket_timeout=2, socket_connect_timeout=2)
        lock = LockLider(cliente, ttl)
        planificador = Planificador(lock)
        signal.signal(signal.SIGTERM, _detener)

        log.info('Planificador activo (réplica %s)', lock.token[:8])
        era_lider = False
        try:
            while True:
                try:
                    es_lider = planificador.ciclo()
                except Exception:  # un ciclo fallido no debe tumbar la réplica
                    log.exception('Ciclo del planificador falló')
                    es_lider = lock.es_lider
                if es_lider != era_lider:
                    log.info('Esta réplica %s', 'ES líder' if es_lider else 'dejó de ser líder')
                    era_lider = es_lider
                time.sleep(intervalo)
        except KeyboardInterrupt:
            log.info('Deteniendo el planificador')
        finally:
            lock.liberar()
