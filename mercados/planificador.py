"""Planificador de MercadoAbierto y MercadoCerrado (S5-07).

Cada ciclo (solo en la réplica líder) compara el estado EFECTIVO de cada mercado
—horario, feriados y suspensiones de contingencia— con el último evento anunciado.
Si cambió, escribe el evento en el outbox, y el contenedor ``ms02-publicador`` lo lleva
a /critico. Así:

- una contingencia que cierra el mercado anuncia ``MercadoCerrado`` y, al terminar,
  ``MercadoAbierto``;
- tras una caída del planificador se recupera el estado real sin anunciar aperturas
  de un mercado que ya cerró;
- el ``event_id`` es determinista (tipo + mercado + instante del cambio): aunque dos
  réplicas coincidan en el mismo ciclo, la llave primaria deja una sola fila.
"""
from __future__ import annotations

import datetime as dt
import logging
import uuid

from . import servicios
from .dominio.estado_mercado import CadenaEstadoMercado, CalendarioMercado, RelojSistema
from .horario import transiciones_entre
from .models import EventoOutbox, Mercado
from .sobre import MERCADO_ABIERTO, MERCADO_CERRADO, crear_sobre, iso

logger = logging.getLogger(__name__)

# Fijo para siempre: cambiarlo cambiaría todos los event_id.
NAMESPACE_EVENTOS = uuid.UUID('6f1c1f0e-5d3b-4a39-9d57-2b0f6c7a9e11')
# Hasta dónde se busca hacia atrás el instante exacto del último cambio.
RETROCESO = dt.timedelta(days=8)
UN_MICROSEGUNDO = dt.timedelta(microseconds=1)


def id_evento(tipo: str, mercado_codigo: str, instante: dt.datetime) -> uuid.UUID:
    """Mismo tipo + mercado + instante del cambio => mismo event_id."""
    return uuid.uuid5(NAMESPACE_EVENTOS, f'{tipo}|{mercado_codigo}|{iso(instante)}')


def _instante_del_ultimo_cambio(mh, suspensiones, ahora: dt.datetime) -> dt.datetime:
    """Último instante en que el estado efectivo cambió (apertura, cierre o límite de suspensión)."""
    cadena = CadenaEstadoMercado()
    calendario = CalendarioMercado(mh, suspensiones)
    desde = ahora - RETROCESO
    candidatos = set(transiciones_entre(mh, desde, ahora))
    for inicio, fin in suspensiones:
        candidatos.update(t for t in (inicio, fin) if desde < t <= ahora)
    for instante in sorted(candidatos, reverse=True):
        antes = cadena.estado(calendario, instante - UN_MICROSEGUNDO).abierto
        despues = cadena.estado(calendario, instante).abierto
        if antes != despues:
            return instante
    return ahora


def _ultimo_anunciado_abierto(codigo: str) -> bool:
    """¿El último evento de apertura o cierre de este mercado fue MercadoAbierto?"""
    ultimo = (EventoOutbox.objects
              .filter(tipo__in=(MERCADO_ABIERTO, MERCADO_CERRADO), payload__mercadoCodigo=codigo)
              .order_by('-creado_en').first())
    return ultimo is not None and ultimo.tipo == MERCADO_ABIERTO


def generar_eventos(ahora: dt.datetime) -> int:
    """Anuncia los mercados cuyo estado efectivo cambió. Devuelve cuántos eventos nuevos creó."""
    servicio = servicios.ServicioEstadoMercado()
    nuevos = 0
    for mercado in Mercado.objects.prefetch_related('horarios', 'feriados', 'restricciones'):
        horario = servicios.cargar_horario(mercado)
        suspensiones = servicios.suspensiones(mercado)
        estado = servicio.estado(mercado, ahora)
        if estado.abierto != _ultimo_anunciado_abierto(mercado.codigo):
            instante = _instante_del_ultimo_cambio(horario, suspensiones, ahora)
            en_ese_instante = servicio.estado(mercado, instante)
            tipo = MERCADO_ABIERTO if estado.abierto else MERCADO_CERRADO
            datos = {'mercadoCodigo': mercado.codigo, 'zonaHoraria': mercado.zona_horaria,
                     'motivo': en_ese_instante.motivo}
            clave, valor = (('proximoCierre', en_ese_instante.proximo_cierre) if estado.abierto
                            else ('proximaApertura', en_ese_instante.proxima_apertura))
            datos[clave] = iso(valor) if valor else None
            event_id = id_evento(tipo, mercado.codigo, instante)
            _, creado = EventoOutbox.objects.get_or_create(
                event_id=event_id,
                defaults={'tipo': tipo, 'payload': crear_sobre(tipo, instante, datos, event_id)},
            )
            if creado:
                nuevos += 1
                logger.info('%s %s a las %s', tipo, mercado.codigo, iso(instante))
        servicios.refrescar_cache(mercado)  # db04 al día en cada ciclo
    return nuevos


class Planificador:
    """Un ciclo: solo el líder (lock en db05) genera los eventos."""

    def __init__(self, lock, reloj=None):
        self.lock = lock
        self.reloj = reloj if reloj is not None else RelojSistema()

    def ciclo(self, ahora: dt.datetime | None = None) -> bool:
        """Devuelve True si esta réplica fue líder en este ciclo."""
        if not self.lock.mantener():
            return False
        generar_eventos(ahora or self.reloj.ahora())
        return True
