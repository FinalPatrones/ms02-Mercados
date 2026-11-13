"""Lock de líder en db05 (S5-07)."""
from django.test import SimpleTestCase

from mercados.lider import CLAVE_LOCK, LockLider
from mercados.tests.fakes import FakeRedisEstado


class LockLiderTests(SimpleTestCase):
    def setUp(self):
        self.redis = FakeRedisEstado()
        self.a = LockLider(self.redis)
        self.b = LockLider(self.redis)

    def test_solo_una_replica_es_lider(self):
        self.assertTrue(self.a.mantener())
        self.assertFalse(self.b.mantener())

    def test_el_lider_renueva_y_conserva_el_lock(self):
        self.a.mantener()
        self.assertTrue(self.a.mantener())
        self.assertFalse(self.b.mantener())

    def test_si_el_lider_cae_otra_replica_toma_el_lock(self):
        self.a.mantener()
        self.redis.expirar(CLAVE_LOCK)  # venció el TTL: el líder no renovó
        self.assertTrue(self.b.mantener())
        self.assertFalse(self.a.mantener())  # el anterior se entera y no vuelve a publicar

    def test_liberar_deja_el_lock_libre_solo_si_es_suyo(self):
        self.a.mantener()
        self.b.liberar()  # no es líder: no toca nada
        self.assertFalse(self.b.mantener())
        self.a.liberar()
        self.assertTrue(self.b.mantener())

    def test_sin_db05_nadie_es_lider(self):
        self.redis.fallar = True
        self.assertFalse(self.a.mantener())
        self.redis.fallar = False
        self.a.mantener()
        self.redis.fallar = True
        self.assertFalse(self.a.mantener())  # renovar falla: deja de ser líder
