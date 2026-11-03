"""Pruebas unitarias de la lógica pura esta_abierto / calcular_estado (S3-10).

Usan instantes fijos en UTC. La parte más delicada es el cambio de horario de
verano (DST): EE. UU. cambia a horario estándar el domingo 1 de noviembre de
2026, así que el lunes 2 de noviembre a las 9:30 ET son las 14:30 UTC (no las
13:30 que serían en horario de verano).
"""
import datetime as dt

from django.test import SimpleTestCase

from mercados.horario import HorarioDia, MercadoHorario, calcular_estado, esta_abierto

UTC = dt.UTC

# Horario regular L-V 9:30-16:00 hora de Nueva York, sin feriados.
HORARIO_NYSE = MercadoHorario(
    zona_horaria='America/New_York',
    regulares={d: (dt.time(9, 30), dt.time(16, 0)) for d in range(0, 5)},
    feriados={},
)

# Mismo horario pero con el 26 de noviembre de 2026 como feriado (cerrado).
HORARIO_CON_FERIADO = MercadoHorario(
    zona_horaria='America/New_York',
    regulares={d: (dt.time(9, 30), dt.time(16, 0)) for d in range(0, 5)},
    feriados={
        dt.date(2026, 11, 26): HorarioDia(
            apertura=None, cierre=None, cerrado=True, motivo='feriado',
        ),
    },
)


def _utc(anio, mes, dia, hora, minuto):
    return dt.datetime(anio, mes, dia, hora, minuto, tzinfo=UTC)


class EstaAbiertoTests(SimpleTestCase):
    """Casos pedidos en S3-10 ("Cómo probarlo")."""

    def test_martes_antes_de_apertura_cerrado(self):
        # Martes 3 nov 2026, 9:29 ET = 14:29 UTC (horario estándar).
        abierto, prox = esta_abierto(HORARIO_NYSE, _utc(2026, 11, 3, 14, 29))
        self.assertFalse(abierto)
        self.assertEqual(prox, _utc(2026, 11, 3, 14, 30))

    def test_martes_en_apertura_abierto(self):
        # Martes 3 nov 2026, 9:30 ET = 14:30 UTC.
        abierto, prox = esta_abierto(HORARIO_NYSE, _utc(2026, 11, 3, 14, 30))
        self.assertTrue(abierto)
        self.assertIsNone(prox)

    def test_martes_en_cierre_cerrado(self):
        # Martes 3 nov 2026, 16:00 ET = 21:00 UTC: a las 16:00 en punto, cerrado.
        abierto, _ = esta_abierto(HORARIO_NYSE, _utc(2026, 11, 3, 21, 0))
        self.assertFalse(abierto)

    def test_sabado_cerrado_proxima_apertura_lunes(self):
        # Sábado 7 nov 2026, mediodía ET. Próxima apertura: lunes 9 nov 9:30 ET.
        abierto, prox = esta_abierto(HORARIO_NYSE, _utc(2026, 11, 7, 17, 0))
        self.assertFalse(abierto)
        self.assertEqual(prox, _utc(2026, 11, 9, 14, 30))

    def test_feriado_cerrado(self):
        # Jueves 26 nov 2026 (Acción de Gracias), 9:30 ET: cerrado por feriado.
        estado = calcular_estado(HORARIO_CON_FERIADO, _utc(2026, 11, 26, 14, 30))
        self.assertFalse(estado.abierto)
        self.assertEqual(estado.motivo, 'feriado')
        # La próxima apertura es el viernes 27 nov a las 9:30 ET.
        self.assertEqual(estado.proxima_apertura, _utc(2026, 11, 27, 14, 30))


class HorarioDeVeranoTests(SimpleTestCase):
    """CA3 y paso 4 de S3-10: el cambio de hora lo maneja zoneinfo."""

    def test_lunes_2_noviembre_2026_apertura_es_1430_utc(self):
        # Horario estándar: 9:30 ET = 14:30 UTC (no 13:30).
        abierto, _ = esta_abierto(HORARIO_NYSE, _utc(2026, 11, 2, 14, 30))
        self.assertTrue(abierto)
        # A las 13:30 UTC (que sería 9:30 en horario de verano) aún está cerrado.
        abierto_antes, prox = esta_abierto(HORARIO_NYSE, _utc(2026, 11, 2, 13, 30))
        self.assertFalse(abierto_antes)
        self.assertEqual(prox, _utc(2026, 11, 2, 14, 30))

    def test_antes_del_cambio_apertura_es_1330_utc(self):
        # Viernes 30 oct 2026, aún en horario de verano: 9:30 ET = 13:30 UTC.
        abierto, _ = esta_abierto(HORARIO_NYSE, _utc(2026, 10, 30, 13, 30))
        self.assertTrue(abierto)


class ProximoCierreTests(SimpleTestCase):
    def test_estado_abierto_reporta_proximo_cierre(self):
        estado = calcular_estado(HORARIO_NYSE, _utc(2026, 11, 3, 15, 0))
        self.assertTrue(estado.abierto)
        self.assertEqual(estado.proximo_cierre, _utc(2026, 11, 3, 21, 0))

    def test_instante_naive_se_asume_utc(self):
        naive = dt.datetime(2026, 11, 3, 14, 30)
        estado = calcular_estado(HORARIO_NYSE, naive)
        self.assertTrue(estado.abierto)
