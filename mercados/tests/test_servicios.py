"""Pruebas del servicio de estado: carga desde BD y fallback sin Redis.

Si db04 no está configurado (REDIS_CACHE_URL vacío), el estado se calcula igual:
db04 es volátil y su pérdida no debe romper nada (S3-10, paso 6; RNF-12).
"""
import datetime as dt

from django.test import TestCase, override_settings

from mercados.models import Mercado
from mercados.servicios import cargar_horario, clave_estado, estado_mercado

UTC = dt.UTC


class CargarHorarioTests(TestCase):
    def test_carga_horario_regular_desde_bd(self):
        mercado = Mercado.objects.get(codigo='NYSE')
        mh = cargar_horario(mercado)
        self.assertEqual(mh.zona_horaria, 'America/New_York')
        # L-V (0..4) con 9:30-16:00.
        self.assertEqual(set(mh.regulares.keys()), {0, 1, 2, 3, 4})
        self.assertEqual(mh.regulares[0], (dt.time(9, 30), dt.time(16, 0)))
        # Feriados 2026 cargados.
        self.assertIn(dt.date(2026, 11, 26), mh.feriados)
        self.assertTrue(mh.feriados[dt.date(2026, 11, 26)].cerrado)


@override_settings(REDIS_CACHE_URL='')
class EstadoSinRedisTests(TestCase):
    def test_estado_se_calcula_sin_redis(self):
        mercado = Mercado.objects.get(codigo='NYSE')
        # Instante fijo: martes 3 nov 2026, 9:30 ET = 14:30 UTC -> abierto.
        estado = estado_mercado(mercado, dt.datetime(2026, 11, 3, 14, 30, tzinfo=UTC))
        self.assertTrue(estado.abierto)

    def test_estado_feriado_cerrado(self):
        mercado = Mercado.objects.get(codigo='NYSE')
        # Jueves 26 nov 2026 (Acción de Gracias), 9:30 ET.
        estado = estado_mercado(mercado, dt.datetime(2026, 11, 26, 14, 30, tzinfo=UTC))
        self.assertFalse(estado.abierto)
        self.assertEqual(estado.motivo, 'feriado')


class ClaveEstadoTests(TestCase):
    def test_clave_sigue_el_contrato(self):
        self.assertEqual(clave_estado('NYSE'), 'mercado:NYSE:estado')
