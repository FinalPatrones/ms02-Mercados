"""Pruebas de la API con el cliente de DRF: listado, detalle, 404, paginación.

Usan los datos cargados por la migración 0002 (NYSE, NASDAQ y 30 acciones).
"""
from django.test import TestCase
from rest_framework.test import APIClient


class SaludTests(TestCase):
    def test_salud_responde_ok(self):
        respuesta = self.client.get('/salud')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json(), {'servicio': 'ms02', 'estado': 'ok'})


class MercadosAPITests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def test_listar_mercados(self):
        respuesta = self.api.get('/mercados')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        codigos = {m['codigo'] for m in datos}
        self.assertEqual(codigos, {'NYSE', 'NASDAQ'})
        nyse = next(m for m in datos if m['codigo'] == 'NYSE')
        self.assertEqual(nyse['zonaHoraria'], 'America/New_York')
        self.assertEqual(nyse['moneda'], 'USD')
        self.assertEqual(nyse['apertura'], '09:30:00')
        self.assertEqual(nyse['cierre'], '16:00:00')
        self.assertIn(nyse['estado'], {'abierto', 'cerrado'})

    def test_detalle_mercado(self):
        respuesta = self.api.get('/mercados/NYSE')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos['codigo'], 'NYSE')
        self.assertEqual(
            datos['diasOperacion'],
            ['LUNES', 'MARTES', 'MIERCOLES', 'JUEVES', 'VIERNES'],
        )
        self.assertEqual(datos['horarioRegular']['apertura'], '09:30:00')
        self.assertIn('restriccionesVigentes', datos)

    def test_detalle_mercado_acepta_minusculas(self):
        respuesta = self.api.get('/mercados/nyse')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['codigo'], 'NYSE')

    def test_detalle_mercado_inexistente_404(self):
        respuesta = self.api.get('/mercados/XYZ')
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta['Content-Type'], 'application/problem+json')
        cuerpo = respuesta.json()
        self.assertEqual(cuerpo['status'], 404)
        self.assertEqual(cuerpo['instance'], '/mercados/XYZ')

    def test_estado_mercado(self):
        respuesta = self.api.get('/mercados/NYSE/estado')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos['codigo'], 'NYSE')
        self.assertIn('abierto', datos)
        self.assertIn(datos['motivo'], {'horario_regular', 'horario_especial', 'feriado', 'restriccion'})

    def test_estado_mercado_inexistente_404(self):
        respuesta = self.api.get('/mercados/XYZ/estado')
        self.assertEqual(respuesta.status_code, 404)

    def test_calendario_mercado(self):
        respuesta = self.api.get('/mercados/NYSE/calendario')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        # Acción de Gracias y Navidad son feriados (cerrados).
        fechas_feriado = {f['fecha'] for f in datos['feriados']}
        self.assertIn('2026-11-26', fechas_feriado)
        self.assertIn('2026-12-25', fechas_feriado)
        # El cierre temprano es un horario especial.
        fechas_especial = {h['fecha'] for h in datos['horariosEspeciales']}
        self.assertIn('2026-11-27', fechas_especial)

    def test_acciones_del_mercado_paginadas(self):
        respuesta = self.api.get('/mercados/NASDAQ/acciones')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        # Paginación DRF: count, next, previous, results.
        self.assertIn('count', datos)
        self.assertIn('results', datos)
        tickers = {a['ticker'] for a in datos['results']}
        self.assertIn('AAPL', tickers)
        aapl = next(a for a in datos['results'] if a['ticker'] == 'AAPL')
        self.assertEqual(aapl['empresa'], 'Apple Inc.')
        self.assertEqual(aapl['sector'], 'TECNOLOGIA')
        self.assertEqual(aapl['codigoMercado'], 'NASDAQ')

    def test_acciones_mercado_inexistente_404(self):
        respuesta = self.api.get('/mercados/XYZ/acciones')
        self.assertEqual(respuesta.status_code, 404)


class AccionesAPITests(TestCase):
    def setUp(self):
        self.api = APIClient()

    def test_detalle_accion(self):
        respuesta = self.api.get('/acciones/AAPL')
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos['ticker'], 'AAPL')
        self.assertEqual(datos['empresa'], 'Apple Inc.')
        self.assertEqual(datos['sector'], 'TECNOLOGIA')
        self.assertEqual(datos['moneda'], 'USD')
        self.assertEqual(datos['estado'], 'habilitada')
        self.assertTrue(datos['habilitada'])
        # No debe exponer precio ni volumen (eso es de ms03).
        self.assertNotIn('precio', datos)
        self.assertNotIn('volumen', datos)

    def test_detalle_accion_acepta_minusculas(self):
        respuesta = self.api.get('/acciones/aapl')
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.json()['ticker'], 'AAPL')

    def test_detalle_accion_inexistente_404(self):
        respuesta = self.api.get('/acciones/NOEXISTE')
        self.assertEqual(respuesta.status_code, 404)
        self.assertEqual(respuesta['Content-Type'], 'application/problem+json')
