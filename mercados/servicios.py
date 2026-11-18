"""Servicios de dominio de ms02: arma el horario desde la BD, calcula el estado
y lo cachea en db04 (redis-cache).

Separa la carga de datos (BD) y la caché (Redis) de la lógica pura de
mercados/horario.py, que no sabe nada de Django ni de Redis.
"""
from __future__ import annotations

import datetime as dt
import json
import logging

from django.conf import settings

from .dominio.estado_mercado import (
    CadenaEstadoMercado,
    CalendarioMercado,
    RelojSistema,
)
from .horario import Estado, HorarioDia, MercadoHorario
from .models import Mercado, Restriccion

logger = logging.getLogger(__name__)

class _EstadoRedis:
    """Guarda el cliente Redis perezoso del módulo (evita globals sueltas)."""

    cliente = None
    intentado = False


def _redis():
    """Devuelve un cliente Redis o None. Nunca lanza: db04 es opcional."""
    if _EstadoRedis.intentado:
        return _EstadoRedis.cliente
    _EstadoRedis.intentado = True
    url = getattr(settings, 'REDIS_CACHE_URL', '')
    if not url:
        return None
    try:
        import redis  # import local: la dependencia solo se necesita con URL.

        _EstadoRedis.cliente = redis.from_url(url, socket_timeout=1, socket_connect_timeout=1)
    except Exception as exc:  # pragma: no cover - depende del entorno.
        logger.warning('No se pudo inicializar Redis (db04): %s', exc)
        _EstadoRedis.cliente = None
    return _EstadoRedis.cliente


def clave_estado(codigo: str) -> str:
    """Llave de caché del estado de un mercado (contrato db04)."""
    return f'mercado:{codigo}:estado'


def cargar_horario(mercado: Mercado) -> MercadoHorario:
    """Construye el MercadoHorario (vista pura) de un mercado desde la BD."""
    regulares: dict[int, tuple[dt.time, dt.time]] = {}
    for h in mercado.horarios.all():
        regulares[h.dia_semana] = (h.apertura, h.cierre)

    feriados: dict[dt.date, HorarioDia] = {}
    for f in mercado.feriados.all():
        feriados[f.fecha] = HorarioDia(
            apertura=f.apertura,
            cierre=f.cierre,
            cerrado=f.cerrado,
            motivo='feriado' if f.cerrado else 'horario_especial',
        )

    return MercadoHorario(
        zona_horaria=mercado.zona_horaria,
        regulares=regulares,
        feriados=feriados,
    )


def suspensiones(mercado: Mercado) -> list[tuple[dt.datetime, dt.datetime]]:
    """Ventanas [desde, hasta) de las contingencias que cierran el mercado completo."""
    return [
        (r.desde, r.hasta) for r in mercado.restricciones.all()
        if r.alcance == Restriccion.Alcance.MERCADO and r.tipo == Restriccion.Tipo.SUSPENSION
    ]


def calcular(mercado: Mercado, instante_utc: dt.datetime) -> Estado:
    """Estado sin caché: horario, feriados y suspensiones de contingencia."""
    return ServicioEstadoMercado().calcular(mercado, instante_utc)


def _serializar(estado: Estado) -> dict:
    return {
        'abierto': estado.abierto,
        'proximaApertura': _iso(estado.proxima_apertura),
        'proximoCierre': _iso(estado.proximo_cierre),
        'motivo': estado.motivo,
    }


def _iso(valor: dt.datetime | None) -> str | None:
    if valor is None:
        return None
    # ISO 8601 con zona: 2026-10-27T13:30:00Z (no +00:00).
    return valor.astimezone(dt.UTC).isoformat().replace('+00:00', 'Z')


def _estado_mercado(mercado: Mercado, instante_utc: dt.datetime | None, servicio) -> Estado:
    """Estado de un mercado. Usa la caché de db04 si responde; si no, calcula.

    La caché solo se usa para "ahora" (instante_utc=None). Para instantes
    arbitrarios (p. ej. pruebas o consultas puntuales) siempre se calcula.
    """
    if instante_utc is not None:
        return servicio.calcular(mercado, instante_utc)

    ahora = servicio.reloj.ahora()
    cliente = _redis()
    clave = clave_estado(mercado.codigo)

    if cliente is not None:
        try:
            crudo = cliente.get(clave)
            if crudo is not None:
                datos = json.loads(crudo)
                return Estado(
                    abierto=datos['abierto'],
                    proxima_apertura=_parse(datos.get('proximaApertura')),
                    proximo_cierre=_parse(datos.get('proximoCierre')),
                    motivo=datos.get('motivo', 'horario_regular'),
                )
        except Exception as exc:  # Redis caído o dato corrupto: calcular igual.
            logger.warning('Lectura de estado en db04 falló (%s): se calcula', exc)

    estado = servicio.calcular(mercado, ahora)

    if cliente is not None:
        try:
            ttl = getattr(settings, 'MS02_ESTADO_TTL_SEGUNDOS', 60)
            cliente.set(clave, json.dumps(_serializar(estado)), ex=ttl)
        except Exception as exc:  # No poder cachear no debe romper la respuesta.
            logger.warning('Escritura de estado en db04 falló (%s)', exc)

    return estado


def _parse(valor: str | None) -> dt.datetime | None:
    if not valor:
        return None
    return dt.datetime.fromisoformat(valor.replace('Z', '+00:00'))


def refrescar_cache(mercado: Mercado) -> None:
    """Tras un cambio de administración: recalcula el estado y lo reescribe en db04.

    Así ms04 y el frontend ven el horario nuevo de inmediato, sin esperar el TTL.
    Si db04 no responde se borra la llave (o queda la vieja hasta el TTL): nunca falla.
    """
    cliente = _redis()
    if cliente is None:
        return
    clave = clave_estado(mercado.codigo)
    try:
        estado = calcular(mercado, dt.datetime.now(dt.UTC))
        ttl = getattr(settings, 'MS02_ESTADO_TTL_SEGUNDOS', 60)
        cliente.set(clave, json.dumps(_serializar(estado)), ex=ttl)
    except Exception as exc:
        logger.warning('No se pudo refrescar %s en db04 (%s)', clave, exc)


class ServicioEstadoMercado:
    """Carga el calendario y evalúa la cadena conservando la caché existente."""

    def __init__(self, cadena=None, reloj=None):
        self.cadena = cadena if cadena is not None else CadenaEstadoMercado()
        self.reloj = reloj if reloj is not None else RelojSistema()

    def calcular(self, mercado: Mercado, instante: dt.datetime) -> Estado:
        calendario = CalendarioMercado(cargar_horario(mercado), suspensiones(mercado))
        return self.cadena.estado(calendario, instante)

    def estado(self, mercado: Mercado, instante: dt.datetime | None = None) -> Estado:
        return _estado_mercado(mercado, instante, self)


def estado_mercado(mercado: Mercado, instante_utc: dt.datetime | None = None) -> Estado:
    """Entrada compatible para los consumidores actuales del estado y su caché."""
    return ServicioEstadoMercado().estado(mercado, instante_utc)
