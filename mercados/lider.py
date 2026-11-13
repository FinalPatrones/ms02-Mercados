"""Elección de líder del planificador con un lock en db05 (redis-state).

Solo la réplica que tiene el lock `lock:scheduler-mercados` genera y publica
MercadoAbierto/MercadoCerrado. El lock:
  - se toma con SET NX PX (atómico: solo una réplica lo obtiene);
  - EXPIRA solo (PX): si el líder cae, otra réplica lo toma al vencer el plazo;
  - se RENUEVA mientras el líder vive, y solo si el valor sigue siendo su token
    (script Lua: comparar y renovar en un solo paso, sin carreras);
  - se LIBERA al apagarse, solo si sigue siendo suyo.
Si db05 no responde, nadie es líder: es más seguro no publicar que publicar doble.
"""
from __future__ import annotations

import logging
import uuid

logger = logging.getLogger(__name__)

CLAVE_LOCK = 'lock:scheduler-mercados'

# Atómicos en Redis: actúan solo si el lock sigue siendo de este token.
SCRIPT_RENOVAR = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('pexpire', KEYS[1], ARGV[2]) else return 0 end"
)
SCRIPT_LIBERAR = (
    "if redis.call('get', KEYS[1]) == ARGV[1] then "
    "return redis.call('del', KEYS[1]) else return 0 end"
)


class LockLider:
    """Lock de líder con expiración y renovación sobre un cliente Redis (db05)."""

    def __init__(self, cliente, ttl_segundos: int = 30, clave: str = CLAVE_LOCK):
        self.cliente = cliente
        self.ttl_ms = int(ttl_segundos * 1000)
        self.clave = clave
        self.token = uuid.uuid4().hex  # identifica a esta réplica
        self.es_lider = False

    def adquirir(self) -> bool:
        """Intenta tomar el lock (solo si nadie lo tiene)."""
        try:
            self.es_lider = bool(self.cliente.set(self.clave, self.token, nx=True, px=self.ttl_ms))
        except Exception as exc:  # db05 caído: no se lidera.
            logger.warning('No se pudo adquirir el lock en db05: %s', exc)
            self.es_lider = False
        return self.es_lider

    def renovar(self) -> bool:
        """Extiende el plazo si el lock sigue siendo nuestro; si no, pierde el liderazgo."""
        try:
            self.es_lider = bool(self.cliente.eval(SCRIPT_RENOVAR, 1, self.clave, self.token, self.ttl_ms))
        except Exception as exc:
            logger.warning('No se pudo renovar el lock en db05: %s', exc)
            self.es_lider = False
        return self.es_lider

    def mantener(self) -> bool:
        """Un paso del ciclo: renueva si es líder; si no, intenta tomar el lock."""
        if self.es_lider:
            if not self.renovar():
                logger.warning('Liderazgo perdido')
            return self.es_lider
        return self.adquirir()

    def liberar(self) -> None:
        """Suelta el lock al apagar, para que otra réplica no espere al vencimiento."""
        if not self.es_lider:
            return
        try:
            self.cliente.eval(SCRIPT_LIBERAR, 1, self.clave, self.token)
        except Exception as exc:
            logger.warning('No se pudo liberar el lock en db05: %s', exc)
        self.es_lider = False
