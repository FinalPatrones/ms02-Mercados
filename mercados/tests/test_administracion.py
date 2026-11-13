"""Pruebas de la API de administración (S6-04, AUD-170): permisos, validación,
cambios en db01, evento HorarioMercadoCambiado en el outbox y refresco de db04.

Las fechas son relativas a hoy en Nueva York: la API no acepta feriados pasados.
"""
import datetime as dt
import json
import uuid
from unittest import mock
from zoneinfo import ZoneInfo

from django.test import TestCase
from rest_framework.test import APIClient

from mercados import administracion as adm
from mercados import servicios
from mercados.models import EventoOutbox, Feriado, HorarioRegular, Mercado, Restriccion

ADMIN = str(uuid.uuid4())
NY = ZoneInfo('America/New_York')


def hoy_ny() -> dt.date:
    return dt.datetime.now(dt.UTC).astimezone(NY).date()


def proximo(dia_semana: int, desde: dt.date | None = None) -> dt.date:
    """Próxima fecha (desde mañana) con ese día de la semana (lunes = 0)."""
    fecha = (desde or hoy_ny()) + dt.timedelta(days=1)
    while fecha.weekday() != dia_semana:
        fecha += dt.timedelta(days=1)
    return fecha


class FakeRedis:
    def __init__(self):
        self.datos = {}

    def get(self, clave):
        return self.datos.get(clave)

    def set(self, clave, valor, ex=None):
        self.datos[clave] = valor


class BaseAdmin(TestCase):
    def setUp(self):
        self.api = APIClient()
        self.api.credentials(HTTP_X_USUARIO_ID=ADMIN, HTTP_X_USUARIO_ROLES='INVERSIONISTA,administrador')

    def eventos(self):
        return list(EventoOutbox.objects.order_by('creado_en'))

    def ultimo_evento(self) -> dict:
        return self.eventos()[-1].payload


class PermisosTests(BaseAdmin):
    def test_sin_usuario_401_y_sin_rol_403(self):
        anonimo = APIClient()
        r = anonimo.get('/admin/mercados/NYSE')
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r['Content-Type'], 'application/problem+json')
        inversionista = APIClient()
        inversionista.credentials(HTTP_X_USUARIO_ID=str(uuid.uuid4()), HTTP_X_USUARIO_ROLES='INVERSIONISTA')
        for metodo, ruta in [('get', '/admin/mercados/NYSE'), ('put', '/admin/mercados/NYSE/horario'),
                             ('post', '/admin/mercados/NYSE/feriados'),
                             ('post', '/admin/mercados/NYSE/restricciones')]:
            r = getattr(inversionista, metodo)(ruta, {}, format='json')
            self.assertEqual(r.status_code, 403, ruta)
            self.assertEqual(r.json()['title'], 'Sin permiso')
        self.assertEqual(EventoOutbox.objects.count(), 0)

    def test_vista_completa_del_mercado(self):
        r = self.api.get('/admin/mercados/nyse')
        self.assertEqual(r.status_code, 200)
        datos = r.json()
        self.assertEqual(datos['codigo'], 'NYSE')
        self.assertEqual(len(datos['horarios']), 5)
        self.assertEqual(datos['horarios'][0], {'dia': 'LUNES', 'apertura': '09:30', 'cierre': '16:00'})
        self.assertIn('abierto', datos['estado'])
        self.assertTrue(all(f['fecha'] >= hoy_ny().isoformat() for f in datos['feriados']))
        self.assertEqual(self.api.get('/admin/mercados/XYZ').status_code, 404)


class HorarioTests(BaseAdmin):
    def horario(self, viernes_cierre='16:00', motivo='Cierre temprano'):
        dias = ['LUNES', 'MARTES', 'MIERCOLES', 'JUEVES']
        horarios = [{'dia': d, 'apertura': '09:30', 'cierre': '16:00'} for d in dias]
        horarios.append({'dia': 'VIERNES', 'apertura': '09:30', 'cierre': viernes_cierre})
        return {'horarios': horarios, 'motivo': motivo}

    def test_cambiar_el_cierre_del_viernes_publica_el_evento(self):
        fake = FakeRedis()
        with mock.patch.object(servicios, '_redis', return_value=fake), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.api.put('/admin/mercados/NYSE/horario', self.horario('13:00'), format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()['horarios'][4]['cierre'], '13:00')
        self.assertIsNotNone(r.json()['eventoId'])
        viernes = HorarioRegular.objects.get(mercado_id='NYSE', dia_semana=4)
        self.assertEqual(viernes.cierre, dt.time(13, 0))

        evento = self.ultimo_evento()
        self.assertEqual(evento['tipo'], 'HorarioMercadoCambiado')
        self.assertEqual(evento['productor'], 'ms02')
        self.assertEqual(evento['mercadoCodigo'], 'NYSE')
        self.assertEqual(evento['tipoHorario'], 'REGULAR')
        self.assertEqual(evento['diasAfectados'], ['VIERNES'])
        self.assertEqual(dt.date.fromisoformat(evento['fecha']).weekday(), 4)
        self.assertEqual((evento['abreAnterior'], evento['cierraAnterior']), ('09:30', '16:00'))
        self.assertEqual((evento['abreNuevo'], evento['cierraNuevo']), ('09:30', '13:00'))
        self.assertEqual(evento['motivo'], 'Cierre temprano')
        self.assertEqual(evento['actorId'], ADMIN)
        # db04 quedó con el estado recalculado.
        self.assertIn(servicios.clave_estado('NYSE'), fake.datos)

    def test_forma_del_contrato_apertura_cierre_y_dias(self):
        r = self.api.put('/admin/mercados/NYSE/horario', {
            'apertura': '10:00', 'cierre': '15:00', 'diasOperacion': ['LUNES', 'MIERCOLES']}, format='json')
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual([h['dia'] for h in r.json()['horarios']], ['LUNES', 'MIERCOLES'])
        self.assertEqual(r.json()['horarios'][0]['apertura'], '10:00')
        r = self.api.put('/admin/mercados/NYSE/horario', {'apertura': '10:00'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('diasOperacion', r.json()['errores'])

    def test_sin_cambios_no_publica(self):
        r = self.api.put('/admin/mercados/NYSE/horario', self.horario(), format='json')
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.json()['eventoId'])
        self.assertEqual(EventoOutbox.objects.count(), 0)

    def test_dia_que_deja_de_operar(self):
        horario = self.horario()
        horario['horarios'] = horario['horarios'][:4]
        r = self.api.put('/admin/mercados/NASDAQ/horario', horario, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertFalse(HorarioRegular.objects.filter(mercado_id='NASDAQ', dia_semana=4).exists())
        evento = self.ultimo_evento()
        self.assertEqual((evento['abreNuevo'], evento['cierraNuevo']), (None, None))

    def test_validaciones(self):
        casos = [
            {'horarios': []},
            {'horarios': [{'dia': 'LUNES', 'apertura': '16:00', 'cierre': '09:30'}]},
            {'horarios': [{'dia': 'LUNES', 'apertura': '09:30', 'cierre': '16:00'}] * 2},
            {'horarios': [{'dia': 'FERIADO', 'apertura': '09:30', 'cierre': '16:00'}]},
            {},
        ]
        for cuerpo in casos:
            r = self.api.put('/admin/mercados/NYSE/horario', cuerpo, format='json')
            self.assertEqual(r.status_code, 400, cuerpo)
            self.assertIn('errores', r.json())
        r = self.api.put('/admin/mercados/XYZ/horario', self.horario(), format='json')
        self.assertEqual(r.status_code, 404)

    def test_servicio_valida_aunque_lo_llamen_sin_la_api(self):
        with self.assertRaises(adm.ErrorAdministracion):
            adm.cambiar_horario('NYSE', {}, None, None)
        with self.assertRaises(adm.ErrorAdministracion):
            adm.cambiar_horario('NYSE', {0: adm.Franja(dt.time(10), dt.time(9))}, None, None)


class FeriadosTests(BaseAdmin):
    def test_registrar_feriado_y_quitarlo(self):
        martes = proximo(1)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.api.post('/admin/mercados/NYSE/feriados',
                              {'fecha': martes.isoformat(), 'descripcion': 'Contingencia eléctrica'},
                              format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['tipo'], 'feriado')
        evento = self.ultimo_evento()
        self.assertEqual(evento['tipoHorario'], 'FERIADO')
        self.assertEqual(evento['fecha'], martes.isoformat())
        self.assertEqual((evento['abreAnterior'], evento['cierraAnterior']), ('09:30', '16:00'))
        self.assertEqual((evento['abreNuevo'], evento['cierraNuevo']), (None, None))
        estado = servicios.estado_mercado(Mercado.objects.get(codigo='NYSE'),
                                          dt.datetime.combine(martes, dt.time(11), tzinfo=NY))
        self.assertFalse(estado.abierto)

        # Volver a registrar la misma fecha la reemplaza (200) como horario especial.
        r = self.api.post('/admin/mercados/NYSE/feriados', {
            'fecha': martes.isoformat(), 'descripcion': 'Media jornada', 'cerrado': False,
            'apertura': '09:30', 'cierre': '13:00'}, format='json')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.ultimo_evento()['tipoHorario'], 'ESPECIAL')
        self.assertEqual(Feriado.objects.filter(mercado_id='NYSE', fecha=martes).count(), 1)

        r = self.api.delete(f'/admin/mercados/NYSE/feriados/{martes.isoformat()}')
        self.assertEqual(r.status_code, 204)
        evento = self.ultimo_evento()
        self.assertEqual(evento['tipoHorario'], 'REGULAR')
        self.assertEqual((evento['abreAnterior'], evento['cierraAnterior']), ('09:30', '13:00'))
        self.assertEqual((evento['abreNuevo'], evento['cierraNuevo']), ('09:30', '16:00'))
        self.assertEqual(len(self.eventos()), 3)

    def test_forma_del_contrato_nombre_y_tipo(self):
        fecha = proximo(2)
        r = self.api.post('/admin/mercados/NYSE/feriados', {
            'fecha': fecha.isoformat(), 'nombre': 'Media jornada', 'tipo': 'horario_especial',
            'apertura': '09:30', 'cierre': '12:00'}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['tipo'], 'horario_especial')
        self.assertEqual(r.json()['nombre'], 'Media jornada')
        r = self.api.post('/admin/mercados/NYSE/feriados', {'fecha': fecha.isoformat()}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('descripcion', r.json()['errores'])

    def test_validaciones_de_feriado(self):
        manana = (hoy_ny() + dt.timedelta(days=1)).isoformat()
        ayer = (hoy_ny() - dt.timedelta(days=1)).isoformat()
        casos = [
            {'fecha': ayer, 'descripcion': 'Pasado'},
            {'fecha': manana, 'descripcion': 'Especial sin horas', 'cerrado': False},
            {'fecha': manana, 'descripcion': 'Al revés', 'cerrado': False,
             'apertura': '13:00', 'cierre': '09:30'},
        ]
        for cuerpo in casos:
            r = self.api.post('/admin/mercados/NYSE/feriados', cuerpo, format='json')
            self.assertEqual(r.status_code, 400, cuerpo)
        r = self.api.post('/admin/mercados/NYSE/feriados', {'fecha': 'mañana'}, format='json')
        self.assertEqual(r.status_code, 400)
        self.assertIn('fecha', r.json()['errores'])
        self.assertEqual(self.api.delete('/admin/mercados/NYSE/feriados/no-es-fecha').status_code, 400)
        self.assertEqual(self.api.delete(f'/admin/mercados/NYSE/feriados/{manana}').status_code, 404)
        self.assertEqual(EventoOutbox.objects.count(), 0)


class RestriccionesTests(BaseAdmin):
    def suspension(self, horas_desde=-1, horas_hasta=2, **extra):
        ahora = dt.datetime.now(dt.UTC)
        cuerpo = {'alcance': 'mercado', 'tipo': 'suspension', 'descripcion': 'Falla del proveedor',
                  'desde': (ahora + dt.timedelta(hours=horas_desde)).isoformat(),
                  'hasta': (ahora + dt.timedelta(hours=horas_hasta)).isoformat()}
        cuerpo.update(extra)
        return cuerpo

    def test_suspension_cierra_el_mercado_y_publica_contingencia(self):
        fake = FakeRedis()
        with mock.patch.object(servicios, '_redis', return_value=fake), \
                self.captureOnCommitCallbacks(execute=True):
            r = self.api.post('/admin/mercados/NYSE/restricciones', self.suspension(), format='json')
        self.assertEqual(r.status_code, 201, r.content)
        rid = r.json()['id']
        self.assertTrue(r.json()['activa'])
        evento = self.ultimo_evento()
        self.assertEqual(evento['tipoHorario'], 'CONTINGENCIA')
        self.assertEqual((evento['abreNuevo'], evento['cierraNuevo']), (None, None))
        self.assertIn('vigenteHasta', evento)
        cache = json.loads(fake.datos[servicios.clave_estado('NYSE')])
        self.assertFalse(cache['abierto'])
        self.assertEqual(cache['motivo'], 'suspension')

        r = self.api.get('/admin/mercados/NYSE')
        self.assertEqual(r.json()['estado']['motivo'], 'suspension')
        self.assertEqual(len(r.json()['restricciones']), 1)

        r = self.api.delete(f'/admin/mercados/NYSE/restricciones?id={rid}')
        self.assertEqual(r.status_code, 204)
        self.assertEqual(self.ultimo_evento()['tipoHorario'], 'REGULAR')
        self.assertFalse(Restriccion.objects.exists())

    def test_restriccion_de_accion_no_publica_horario(self):
        r = self.api.post('/admin/mercados/NASDAQ/restricciones', {
            'alcance': 'accion', 'ticker': 'aapl', 'tipo': 'limite_operacion', 'descripcion': 'Volatilidad',
            'desde': dt.datetime.now(dt.UTC).isoformat(),
            'hasta': (dt.datetime.now(dt.UTC) + dt.timedelta(hours=3)).isoformat()}, format='json')
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()['ticker'], 'AAPL')
        self.assertIsNone(r.json()['eventoId'])
        self.assertEqual(EventoOutbox.objects.count(), 0)
        r = self.api.delete(f"/admin/mercados/NASDAQ/restricciones/{r.json()['id']}")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(EventoOutbox.objects.count(), 0)

    def test_validaciones_de_restriccion(self):
        casos = [
            self.suspension(horas_desde=2, horas_hasta=1),
            self.suspension(horas_desde=-5, horas_hasta=-1),
            self.suspension(horas_desde=0, horas_hasta=24 * 40),
            self.suspension(alcance='accion'),
            self.suspension(alcance='accion', ticker='AAPL'),  # AAPL es de NASDAQ, no de NYSE
            {'tipo': 'suspension'},
        ]
        for cuerpo in casos:
            r = self.api.post('/admin/mercados/NYSE/restricciones', cuerpo, format='json')
            self.assertEqual(r.status_code, 400, cuerpo)
        self.assertEqual(self.api.delete('/admin/mercados/NYSE/restricciones/no-uuid').status_code, 404)
        otra = uuid.uuid4()
        self.assertEqual(self.api.delete(f'/admin/mercados/NYSE/restricciones/{otra}').status_code, 404)
        self.assertEqual(EventoOutbox.objects.count(), 0)


class CacheTests(TestCase):
    def test_refrescar_sin_redis_o_con_redis_caido_no_falla(self):
        mercado = Mercado.objects.get(codigo='NYSE')
        with mock.patch.object(servicios, '_redis', return_value=None):
            servicios.refrescar_cache(mercado)
        roto = mock.Mock()
        roto.set.side_effect = RuntimeError('db04 caído')
        with mock.patch.object(servicios, '_redis', return_value=roto):
            servicios.refrescar_cache(mercado)
        roto.set.assert_called_once()
