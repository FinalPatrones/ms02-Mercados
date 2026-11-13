"""Pruebas puras de aplicar_suspensiones (contingencias, S6-04).

Lunes 16-nov-2026: NYSE abre 9:30 ET = 14:30 UTC y cierra 16:00 ET = 21:00 UTC.
"""
import datetime as dt

from django.test import SimpleTestCase

from mercados.horario import HorarioDia, MercadoHorario, aplicar_suspensiones, horario_del_dia

UTC = dt.UTC
NYSE = MercadoHorario(
    zona_horaria='America/New_York',
    regulares={d: (dt.time(9, 30), dt.time(16, 0)) for d in range(0, 5)},
    feriados={dt.date(2026, 11, 26): HorarioDia(None, None, True, 'feriado')},
)


def _utc(dia, hora, minuto=0, mes=11):
    return dt.datetime(2026, mes, dia, hora, minuto, tzinfo=UTC)


class SuspensionesTests(SimpleTestCase):
    def test_sin_suspensiones_es_el_horario(self):
        estado = aplicar_suspensiones(NYSE, _utc(16, 15), [])
        self.assertTrue(estado.abierto)
        self.assertEqual(estado.proximo_cierre, _utc(16, 21))

    def test_suspension_vigente_cierra_y_reabre_al_terminar(self):
        estado = aplicar_suspensiones(NYSE, _utc(16, 15), [(_utc(16, 14, 30), _utc(16, 17))])
        self.assertFalse(estado.abierto)
        self.assertEqual(estado.motivo, 'suspension')
        self.assertEqual(estado.proxima_apertura, _utc(16, 17))
        self.assertIsNone(estado.proximo_cierre)

    def test_suspension_que_termina_con_el_mercado_cerrado_abre_al_dia_siguiente(self):
        estado = aplicar_suspensiones(NYSE, _utc(16, 15), [(_utc(16, 14), _utc(16, 22))])
        self.assertEqual(estado.proxima_apertura, _utc(17, 14, 30))

    def test_suspensiones_encadenadas(self):
        tramos = [(_utc(16, 14), _utc(16, 16)), (_utc(16, 16), _utc(16, 18))]
        estado = aplicar_suspensiones(NYSE, _utc(16, 15), tramos)
        self.assertEqual(estado.proxima_apertura, _utc(16, 18))

    def test_suspension_futura_adelanta_el_cierre(self):
        estado = aplicar_suspensiones(NYSE, _utc(16, 15), [(_utc(16, 19), _utc(16, 23))])
        self.assertTrue(estado.abierto)
        self.assertEqual(estado.proximo_cierre, _utc(16, 19))

    def test_la_proxima_apertura_salta_una_suspension(self):
        # Domingo 15: la apertura del lunes cae dentro de la suspensión 14:00-15:00 UTC.
        estado = aplicar_suspensiones(NYSE, _utc(15, 12), [(_utc(16, 14), _utc(16, 15))])
        self.assertFalse(estado.abierto)
        self.assertEqual(estado.proxima_apertura, _utc(16, 15))

    def test_instante_naive_se_toma_como_utc(self):
        estado = aplicar_suspensiones(NYSE, dt.datetime(2026, 11, 16, 15, 0), [])
        self.assertTrue(estado.abierto)

    def test_horario_del_dia_respeta_el_feriado(self):
        self.assertTrue(horario_del_dia(NYSE, dt.date(2026, 11, 26)).cerrado)
        self.assertEqual(horario_del_dia(NYSE, dt.date(2026, 11, 25)).apertura, dt.time(9, 30))
