"""Pruebas del camino con caché de db04 usando un cliente Redis falso.

Verifican que:
  - el estado se escribe en la llave mercado:{codigo}:estado con TTL;
  - una segunda lectura usa el valor cacheado;
  - si Redis falla al leer, el estado se calcula igual (no se rompe nada).
"""
import datetime as dt
import json
from unittest import mock

from django.test import TestCase

from mercados import servicios
from mercados.models import Mercado


class FakeRedis:
    """Mínimo cliente Redis en memoria para las pruebas."""

    def __init__(self):
        self.datos = {}
        self.ttls = {}
        self.fallar_get = False

    def get(self, clave):
        if self.fallar_get:
            raise RuntimeError('redis caído')
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None):
        self.datos[clave] = valor
        self.ttls[clave] = ex


class CacheEstadoTests(TestCase):
    def setUp(self):
        self.mercado = Mercado.objects.get(codigo='NYSE')
        # Reinicia el cliente perezoso del módulo entre pruebas.
        servicios._EstadoRedis.cliente = None
        servicios._EstadoRedis.intentado = False

    def test_primera_lectura_calcula_y_cachea(self):
        fake = FakeRedis()
        with mock.patch.object(servicios, '_redis', return_value=fake):
            estado = servicios.estado_mercado(self.mercado)
        clave = servicios.clave_estado('NYSE')
        self.assertIn(clave, fake.datos)
        # Se guardó con TTL (60 s por defecto).
        self.assertEqual(fake.ttls[clave], 60)
        guardado = json.loads(fake.datos[clave])
        self.assertEqual(guardado['abierto'], estado.abierto)

    def test_segunda_lectura_usa_cache(self):
        fake = FakeRedis()
        clave = servicios.clave_estado('NYSE')
        fake.datos[clave] = json.dumps({
            'abierto': True,
            'proximaApertura': None,
            'proximoCierre': '2026-11-03T21:00:00Z',
            'motivo': 'horario_regular',
        })
        with mock.patch.object(servicios, '_redis', return_value=fake):
            estado = servicios.estado_mercado(self.mercado)
        # Devuelve lo cacheado aunque el cálculo real diría otra cosa.
        self.assertTrue(estado.abierto)
        self.assertEqual(
            estado.proximo_cierre,
            dt.datetime(2026, 11, 3, 21, 0, tzinfo=dt.UTC),
        )

    def test_fallo_de_lectura_calcula_igual(self):
        fake = FakeRedis()
        fake.fallar_get = True
        with mock.patch.object(servicios, '_redis', return_value=fake):
            estado = servicios.estado_mercado(self.mercado)
        # No lanza: devuelve un estado calculado.
        self.assertIn(estado.motivo, {'horario_regular', 'horario_especial', 'feriado'})


class InicializacionRedisTests(TestCase):
    def setUp(self):
        servicios._EstadoRedis.cliente = None
        servicios._EstadoRedis.intentado = False

    def test_sin_url_no_hay_cliente(self):
        with self.settings(REDIS_CACHE_URL=''):
            self.assertIsNone(servicios._redis())

    def test_segunda_llamada_reutiliza(self):
        servicios._EstadoRedis.intentado = True
        servicios._EstadoRedis.cliente = 'centinela'
        self.assertEqual(servicios._redis(), 'centinela')
