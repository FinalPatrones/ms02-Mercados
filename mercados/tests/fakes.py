"""Dobles de prueba para db05 y RabbitMQ."""
from mercados.lider import SCRIPT_RENOVAR


class FakeRedisEstado:
    """Redis en memoria con lo que usa el lock; `expirar()` simula el vencimiento del TTL."""

    def __init__(self):
        self.datos = {}
        self.fallar = False

    def _revisar(self):
        if self.fallar:
            raise RuntimeError('redis caído')

    def get(self, clave):
        self._revisar()
        return self.datos.get(clave)

    def set(self, clave, valor, nx=False, px=None, ex=None):  # noqa: ARG002
        self._revisar()
        if nx and clave in self.datos:
            return None
        self.datos[clave] = valor
        return True

    def eval(self, script, _numkeys, clave, token, *_resto):
        self._revisar()
        if self.datos.get(clave) != token:
            return 0
        if script != SCRIPT_RENOVAR:
            del self.datos[clave]
        return 1

    def expirar(self, clave):
        self.datos.pop(clave, None)


