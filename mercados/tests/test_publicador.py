"""Pruebas del outbox de ms02: sobre, publicador y comando (S6-04)."""
import datetime as dt
import json
import uuid
from io import StringIO
from unittest import mock

import pika.exceptions
from django.core.management import call_command
from django.test import TestCase, override_settings

from mercados import publicador
from mercados.models import EventoOutbox
from mercados.sobre import crear_sobre, iso, serializar


class CanalFalso:
    """Como un canal de pika con confirm_delivery: lanza si el broker no confirma."""

    def __init__(self, fallar_en: int | None = None):
        self.publicados = []
        self.fallar_en = fallar_en

    def confirm_delivery(self):
        return None

    def basic_publish(self, exchange, routing_key, body, properties, mandatory):
        if self.fallar_en is not None and len(self.publicados) == self.fallar_en:
            raise RuntimeError('nack')
        self.publicados.append({'exchange': exchange, 'routing_key': routing_key, 'body': json.loads(body),
                                'properties': properties, 'mandatory': mandatory})


def evento(n=0) -> EventoOutbox:
    event_id = uuid.uuid4()
    sobre = crear_sobre('HorarioMercadoCambiado', dt.datetime(2026, 11, 13, 15, n, tzinfo=dt.UTC),
                        {'mercadoCodigo': 'NYSE', 'abreNuevo': None, 'tipo': 'no pisa el sobre'}, event_id)
    return EventoOutbox.objects.create(event_id=event_id, tipo='HorarioMercadoCambiado', payload=sobre)


class SobreTests(TestCase):
    def test_sobre_plano_con_los_nulos(self):
        sobre = evento().payload
        self.assertEqual(sobre['tipo'], 'HorarioMercadoCambiado')
        self.assertEqual(sobre['productor'], 'ms02')
        self.assertEqual(sobre['version'], 1)
        self.assertEqual(sobre['ocurridoEn'], '2026-11-13T15:00:00.000000Z')
        self.assertIn('abreNuevo', sobre)
        self.assertIsNone(sobre['abreNuevo'])
        self.assertEqual(json.loads(serializar(sobre))['mercadoCodigo'], 'NYSE')
        self.assertTrue(iso(dt.datetime(2026, 1, 1, tzinfo=dt.UTC)).endswith('Z'))


@override_settings(RABBITMQ_EXCHANGE='acciones.eventos')
class PublicadorTests(TestCase):
    def test_publica_y_marca(self):
        e = evento()
        canal = CanalFalso()
        self.assertEqual(publicador.publicar_pendientes(canal, 100), 1)
        [m] = canal.publicados
        self.assertEqual(m['exchange'], 'acciones.eventos')
        self.assertEqual(m['routing_key'], 'HorarioMercadoCambiado')
        self.assertTrue(m['mandatory'])
        self.assertEqual(m['properties'].message_id, str(e.event_id))
        self.assertEqual(m['properties'].delivery_mode, 2)
        self.assertIsNotNone(EventoOutbox.objects.get().publicado_en)
        self.assertEqual(publicador.publicar_pendientes(CanalFalso(), 100), 0)

    def test_si_el_broker_falla_lo_demas_espera(self):
        evento(0)
        segundo = evento(1)
        with self.assertRaises(RuntimeError):
            publicador.publicar_pendientes(CanalFalso(fallar_en=1), 100)
        pendientes = EventoOutbox.objects.filter(publicado_en__isnull=True)
        self.assertEqual([p.event_id for p in pendientes], [segundo.event_id])

    @override_settings(RABBITMQ_URL_CRITICO='amqp://u:c@rabbit:5672/%2Fcritico')
    def test_conectar_usa_la_url_de_critico(self):
        with mock.patch.object(publicador.pika, 'BlockingConnection') as conexion:
            publicador.conectar()
        parametros = conexion.call_args.args[0]
        self.assertEqual(parametros.virtual_host, '/critico')
        self.assertEqual(parametros.heartbeat, 60)


@override_settings(OUTBOX_LOTE=10, OUTBOX_INTERVALO_SEGUNDOS=0)
class ComandoTests(TestCase):
    def test_reintenta_si_rabbit_cae_y_se_detiene_limpio(self):
        conexion = mock.Mock(is_open=True)
        conexion.channel.return_value = CanalFalso()
        conexion.sleep.side_effect = KeyboardInterrupt
        intentos = [pika.exceptions.AMQPConnectionError('caído'), conexion]

        def conectar():
            siguiente = intentos.pop(0)
            if isinstance(siguiente, Exception):
                raise siguiente
            return siguiente

        evento()
        with mock.patch('mercados.management.commands.publicar_outbox.conectar', side_effect=conectar), \
                mock.patch('mercados.management.commands.publicar_outbox.time.sleep') as dormir, \
                mock.patch('mercados.management.commands.publicar_outbox.signal.signal'):
            call_command('publicar_outbox', stdout=StringIO())
        dormir.assert_called_once()
        conexion.close.assert_called_once()
        self.assertFalse(EventoOutbox.objects.filter(publicado_en__isnull=True).exists())

    def test_cierra_la_conexion_si_falla_a_mitad(self):
        conexion = mock.Mock(is_open=True)
        conexion.channel.return_value.confirm_delivery.side_effect = pika.exceptions.AMQPChannelError('x')
        conexion.close.side_effect = pika.exceptions.AMQPError('ya cerrada')
        llamadas = {'n': 0}

        def conectar():
            llamadas['n'] += 1
            if llamadas['n'] > 1:
                raise KeyboardInterrupt
            return conexion

        with mock.patch('mercados.management.commands.publicar_outbox.conectar', side_effect=conectar), \
                mock.patch('mercados.management.commands.publicar_outbox.time.sleep'), \
                mock.patch('mercados.management.commands.publicar_outbox.signal.signal'):
            call_command('publicar_outbox', stdout=StringIO())
        conexion.close.assert_called_once()
