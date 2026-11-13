"""Planificador de MercadoAbierto/MercadoCerrado con líder único (S5-07).

NYSE, lunes 16-nov-2026: abre 14:30 UTC (9:30 ET) y cierra 21:00 UTC (16:00 ET).
"""
import datetime as dt

from django.test import SimpleTestCase, TestCase, override_settings

from mercados.horario import transiciones_entre
from mercados.lider import CLAVE_LOCK, LockLider
from mercados.models import EventoOutbox, Mercado, Restriccion
from mercados.planificador import Planificador, generar_eventos, id_evento
from mercados.servicios import cargar_horario
from mercados.tests.fakes import FakeRedisEstado

UTC = dt.UTC


def utc(dia, hora, minuto=0, mes=11):
    return dt.datetime(2026, mes, dia, hora, minuto, tzinfo=UTC)


def eventos():
    return [(e.tipo, e.payload['ocurridoEn']) for e in EventoOutbox.objects.order_by('creado_en')
            if e.tipo in ('MercadoAbierto', 'MercadoCerrado') and e.payload['mercadoCodigo'] == 'NYSE']


@override_settings(REDIS_CACHE_URL='')
class GenerarEventosTests(TestCase):
    def test_abre_y_cierra_con_el_instante_exacto(self):
        generar_eventos(utc(16, 14, 31))
        generar_eventos(utc(16, 21, 2))
        self.assertEqual(eventos(), [('MercadoAbierto', '2026-11-16T14:30:00.000000Z'),
                                     ('MercadoCerrado', '2026-11-16T21:00:00.000000Z')])

    def test_el_sobre_es_el_contrato(self):
        generar_eventos(utc(16, 14, 31))
        sobre = EventoOutbox.objects.get(tipo='MercadoAbierto', payload__mercadoCodigo='NYSE').payload
        self.assertEqual(sobre['productor'], 'ms02')
        self.assertEqual(sobre['zonaHoraria'], 'America/New_York')
        self.assertEqual(sobre['proximoCierre'], '2026-11-16T21:00:00.000000Z')

    def test_es_idempotente(self):
        for minuto in (31, 32, 40):
            generar_eventos(utc(16, 14, minuto))
        self.assertEqual(len(eventos()), 1)

    def test_el_event_id_es_determinista(self):
        self.assertEqual(id_evento('MercadoAbierto', 'NYSE', utc(16, 14, 30)),
                         id_evento('MercadoAbierto', 'NYSE', utc(16, 14, 30)))
        self.assertNotEqual(id_evento('MercadoAbierto', 'NYSE', utc(16, 14, 30)),
                            id_evento('MercadoCerrado', 'NYSE', utc(16, 14, 30)))

    def test_primer_arranque_con_mercado_cerrado_no_anuncia_nada(self):
        generar_eventos(utc(16, 12))
        self.assertEqual(eventos(), [])

    def test_feriado_no_anuncia(self):
        generar_eventos(utc(25, 22))   # cerró el miércoles
        generar_eventos(utc(26, 15))   # Acción de Gracias
        generar_eventos(utc(26, 22))
        self.assertEqual(eventos(), [])

    def test_cierre_temprano_usa_la_hora_real(self):
        mercado = Mercado.objects.get(codigo='NYSE')
        cierre = cargar_horario(mercado).feriados[dt.date(2026, 11, 27)].cierre
        self.assertEqual(cierre, dt.time(13, 0))
        generar_eventos(utc(27, 15))
        generar_eventos(utc(27, 19))
        self.assertEqual(eventos()[-1], ('MercadoCerrado', '2026-11-27T18:00:00.000000Z'))

    def test_suspension_cierra_y_reabre(self):
        Restriccion.objects.create(
            mercado=Mercado.objects.get(codigo='NYSE'), alcance='mercado', tipo='suspension',
            descripcion='contingencia', desde=utc(16, 15), hasta=utc(16, 17))
        generar_eventos(utc(16, 14, 40))
        generar_eventos(utc(16, 15, 5))
        generar_eventos(utc(16, 17, 5))
        self.assertEqual(eventos(), [('MercadoAbierto', '2026-11-16T14:30:00.000000Z'),
                                     ('MercadoCerrado', '2026-11-16T15:00:00.000000Z'),
                                     ('MercadoAbierto', '2026-11-16T17:00:00.000000Z')])

    def test_recuperacion_tras_caida_no_anuncia_aperturas_vencidas(self):
        generar_eventos(utc(13, 15))              # viernes abierto
        generar_eventos(utc(13, 22))              # cierre
        # El planificador estuvo caído todo el lunes hasta después del cierre.
        generar_eventos(utc(16, 22))
        self.assertEqual([t for t, _ in eventos()], ['MercadoAbierto', 'MercadoCerrado'])

    def test_recuperacion_tras_caida_anuncia_el_estado_real(self):
        generar_eventos(utc(13, 22))
        generar_eventos(utc(16, 15))              # cayó antes de la apertura y volvió con el mercado abierto
        self.assertEqual(eventos()[-1], ('MercadoAbierto', '2026-11-16T14:30:00.000000Z'))


@override_settings(REDIS_CACHE_URL='')
class PlanificadorLiderTests(TestCase):
    def setUp(self):
        self.redis = FakeRedisEstado()
        self.a = Planificador(LockLider(self.redis))
        self.b = Planificador(LockLider(self.redis))

    def test_solo_el_lider_genera_eventos(self):
        self.assertTrue(self.a.ciclo(utc(16, 14, 31)))
        self.assertFalse(self.b.ciclo(utc(16, 14, 31)))
        self.assertEqual(len(eventos()), 1)

    def test_si_el_lider_cae_la_otra_replica_continua(self):
        self.a.ciclo(utc(16, 14, 31))
        self.redis.expirar(CLAVE_LOCK)
        self.assertTrue(self.b.ciclo(utc(16, 21, 2)))
        self.assertFalse(self.a.ciclo(utc(16, 21, 3)))
        self.assertEqual([t for t, _ in eventos()], ['MercadoAbierto', 'MercadoCerrado'])

    def test_sin_db05_nadie_publica(self):
        self.redis.fallar = True
        self.assertFalse(self.a.ciclo(utc(16, 14, 31)))
        self.assertEqual(eventos(), [])


class TransicionesTests(SimpleTestCase):
    def setUp(self):
        self.nyse = cargar_horario_nyse()

    def test_horario_de_verano_mueve_los_instantes_en_utc(self):
        antes = transiciones_entre(self.nyse, utc(6, 0, mes=3), utc(7, 0, mes=3))
        despues = transiciones_entre(self.nyse, utc(9, 0, mes=3), utc(10, 0, mes=3))
        self.assertEqual(antes, [utc(6, 14, 30, mes=3), utc(6, 21, 0, mes=3)])    # EST
        self.assertEqual(despues, [utc(9, 13, 30, mes=3), utc(9, 20, 0, mes=3)])  # EDT

    def test_intervalo_semiabierto(self):
        self.assertEqual(transiciones_entre(self.nyse, utc(16, 14, 30), utc(16, 21)), [utc(16, 21)])


def cargar_horario_nyse():
    from mercados.horario import MercadoHorario
    return MercadoHorario(zona_horaria='America/New_York',
                          regulares={d: (dt.time(9, 30), dt.time(16, 0)) for d in range(5)}, feriados={})
