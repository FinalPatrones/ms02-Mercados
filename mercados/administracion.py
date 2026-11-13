"""Administración de horarios, feriados y contingencias (S6-04, AUD-170, escenario 7).

Cada caso de uso cambia db01 y escribe ``HorarioMercadoCambiado`` (E06) en el outbox
en la **misma transacción**; al confirmar, refresca el estado en db04 para que ms04 y
el frontend vean el cambio de inmediato. El publicador lleva el evento a ``/critico``:

- ms04 pasa a En Revisión las órdenes en cola de ese mercado (AUD-171);
- ms08 avisa a quienes siguen la apertura o el cierre;
- ms09 lo registra en la auditoría.

Payload E06 (``docs/arquitectura/contratos-eventos.md``): ``mercadoCodigo``, ``fecha``
(día afectado, hora local), ``tipoHorario``, ``abreAnterior``, ``cierraAnterior``,
``abreNuevo``, ``cierraNuevo`` (``HH:MM`` o null = cerrado todo el día) y ``motivo``.
Se agregan ``diasAfectados`` (cambio regular), ``vigenteDesde``/``vigenteHasta``
(contingencia) y ``actorId``.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.db import transaction

from . import servicios
from .horario import HorarioDia, horario_del_dia
from .models import (
    NOMBRE_DIA_API,
    Accion,
    DiaSemana,
    EventoOutbox,
    Feriado,
    HorarioRegular,
    Mercado,
    Restriccion,
)
from .sobre import HORARIO_MERCADO_CAMBIADO, crear_sobre

# tipoHorario de E06.
REGULAR = 'REGULAR'
FERIADO = 'FERIADO'
ESPECIAL = 'ESPECIAL'
CONTINGENCIA = 'CONTINGENCIA'

# Cuántos días hacia adelante se busca el primer día afectado por un cambio regular.
DIAS_BUSQUEDA = 14

DIA_POR_NOMBRE = {nombre: int(dia) for dia, nombre in NOMBRE_DIA_API.items()}


class ErrorAdministracion(Exception):
    """Dato inválido para la operación; la vista lo responde como 400 o 404."""

    def __init__(self, mensaje: str, *, no_encontrado: bool = False):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.no_encontrado = no_encontrado


@dataclass(frozen=True)
class Franja:
    apertura: dt.time
    cierre: dt.time


@dataclass(frozen=True)
class NuevoFeriado:
    fecha: dt.date
    descripcion: str
    cerrado: bool = True
    apertura: dt.time | None = None
    cierre: dt.time | None = None


@dataclass(frozen=True)
class NuevaRestriccion:
    alcance: str
    tipo: str
    descripcion: str
    desde: dt.datetime
    hasta: dt.datetime
    ticker: str | None = None


def _hhmm(valor: dt.time | None) -> str | None:
    return valor.strftime('%H:%M') if valor is not None else None


def _franja_de(hd: HorarioDia) -> tuple[str | None, str | None]:
    if hd.cerrado or hd.apertura is None or hd.cierre is None:
        return None, None
    return _hhmm(hd.apertura), _hhmm(hd.cierre)


def _iso_utc(valor: dt.datetime) -> str:
    return valor.astimezone(dt.UTC).isoformat().replace('+00:00', 'Z')


def _franjas_del_cambio(antes: HorarioDia, despues: HorarioDia) -> dict:
    """Campos abreAnterior, cierraAnterior, abreNuevo y cierraNuevo de E06."""
    abre_ant, cierra_ant = _franja_de(antes)
    abre_nuevo, cierra_nuevo = _franja_de(despues)
    return {'abreAnterior': abre_ant, 'cierraAnterior': cierra_ant,
            'abreNuevo': abre_nuevo, 'cierraNuevo': cierra_nuevo}


def _horario_actual(mercado: Mercado):
    return servicios.cargar_horario(Mercado.objects.prefetch_related('horarios', 'feriados')
                                    .get(codigo=mercado.codigo))


def hoy_local(mercado: Mercado, ahora: dt.datetime | None = None) -> dt.date:
    ahora = ahora or dt.datetime.now(dt.UTC)
    return ahora.astimezone(ZoneInfo(mercado.zona_horaria)).date()


def _registrar_evento(mercado: Mercado, datos: dict, actor_id: str | None) -> EventoOutbox:
    ahora = dt.datetime.now(dt.UTC)
    event_id = uuid.uuid4()
    payload = crear_sobre(HORARIO_MERCADO_CAMBIADO, ahora, {
        'mercadoCodigo': mercado.codigo,
        **datos,
        'actorId': actor_id,
    }, event_id)
    return EventoOutbox.objects.create(event_id=event_id, tipo=HORARIO_MERCADO_CAMBIADO, payload=payload)


def _mercado_bloqueado(codigo: str) -> Mercado:
    mercado = (Mercado.objects.select_for_update().filter(codigo=codigo.upper()).first())
    if mercado is None:
        raise ErrorAdministracion(f'No existe el mercado con código {codigo}.', no_encontrado=True)
    return mercado


def _al_confirmar(mercado: Mercado) -> None:
    codigo = mercado.codigo

    def refrescar():
        fresco = Mercado.objects.prefetch_related('horarios', 'feriados', 'restricciones').get(codigo=codigo)
        servicios.refrescar_cache(fresco)

    transaction.on_commit(refrescar)


# ----------------------------------------------------------------- horario regular

def cambiar_horario(codigo: str, franjas: dict[int, Franja], motivo: str | None,
                    actor_id: str | None) -> tuple[Mercado, EventoOutbox | None]:
    """Reemplaza el horario regular semanal (los días que no vienen no operan).

    Publica un E06 con el primer día afectado desde hoy; si nada cambia, no publica.
    """
    if not franjas:
        raise ErrorAdministracion('El mercado debe operar al menos un día de la semana.')
    for dia, franja in franjas.items():
        if franja.cierre <= franja.apertura:
            raise ErrorAdministracion(
                f'{NOMBRE_DIA_API[DiaSemana(dia)]}: el cierre debe ser posterior a la apertura.')

    with transaction.atomic():
        mercado = _mercado_bloqueado(codigo)
        antes_mh = servicios.cargar_horario(mercado)
        anteriores = {h.dia_semana: Franja(h.apertura, h.cierre) for h in mercado.horarios.all()}
        cambiados = sorted(d for d in set(anteriores) | set(franjas) if anteriores.get(d) != franjas.get(d))
        if not cambiados:
            return mercado, None

        HorarioRegular.objects.filter(mercado=mercado).exclude(dia_semana__in=list(franjas)).delete()
        for dia, franja in franjas.items():
            HorarioRegular.objects.update_or_create(
                mercado=mercado, dia_semana=dia,
                defaults={'apertura': franja.apertura, 'cierre': franja.cierre},
            )
        mercado.save(update_fields=['actualizado'])

        fecha = _primer_dia_afectado(mercado, cambiados)
        evento = _registrar_evento(mercado, {
            'fecha': fecha.isoformat(),
            'tipoHorario': REGULAR,
            **_franjas_del_cambio(horario_del_dia(antes_mh, fecha),
                                  horario_del_dia(_horario_actual(mercado), fecha)),
            'diasAfectados': [NOMBRE_DIA_API[DiaSemana(d)] for d in cambiados],
            'motivo': motivo,
        }, actor_id)
        _al_confirmar(mercado)
        return mercado, evento


def _primer_dia_afectado(mercado: Mercado, dias: list[int]) -> dt.date:
    fecha = hoy_local(mercado)
    for _ in range(DIAS_BUSQUEDA):
        if fecha.weekday() in dias:
            return fecha
        fecha += dt.timedelta(days=1)
    return hoy_local(mercado)  # pragma: no cover - siempre hay un día de la semana en 14 días


# ----------------------------------------------------------- feriados y especiales

def registrar_feriado(codigo: str, nuevo: NuevoFeriado,
                      actor_id: str | None) -> tuple[Feriado, bool, EventoOutbox]:
    """Crea o reemplaza el feriado u horario especial de una fecha (hoy o futura)."""
    fecha, descripcion, cerrado = nuevo.fecha, nuevo.descripcion, nuevo.cerrado
    apertura, cierre = nuevo.apertura, nuevo.cierre
    if not cerrado:
        if apertura is None or cierre is None:
            raise ErrorAdministracion('Un horario especial necesita apertura y cierre.')
        if cierre <= apertura:
            raise ErrorAdministracion('El cierre debe ser posterior a la apertura.')
    else:
        apertura = cierre = None

    with transaction.atomic():
        mercado = _mercado_bloqueado(codigo)
        if fecha < hoy_local(mercado):
            raise ErrorAdministracion('La fecha ya pasó: solo se registran feriados de hoy en adelante.')
        anterior = horario_del_dia(servicios.cargar_horario(mercado), fecha)
        feriado, creado = Feriado.objects.update_or_create(
            mercado=mercado, fecha=fecha,
            defaults={'descripcion': descripcion, 'cerrado': cerrado, 'apertura': apertura, 'cierre': cierre},
        )
        abre_ant, cierra_ant = _franja_de(anterior)
        evento = _registrar_evento(mercado, {
            'fecha': fecha.isoformat(),
            'tipoHorario': FERIADO if cerrado else ESPECIAL,
            'abreAnterior': abre_ant, 'cierraAnterior': cierra_ant,
            'abreNuevo': _hhmm(apertura), 'cierraNuevo': _hhmm(cierre),
            'motivo': descripcion,
        }, actor_id)
        _al_confirmar(mercado)
        return feriado, creado, evento


def eliminar_feriado(codigo: str, fecha: dt.date, actor_id: str | None) -> EventoOutbox:
    """Quita el feriado u horario especial: ese día vuelve al horario regular."""
    with transaction.atomic():
        mercado = _mercado_bloqueado(codigo)
        feriado = Feriado.objects.filter(mercado=mercado, fecha=fecha).first()
        if feriado is None:
            raise ErrorAdministracion(f'No hay feriado ni horario especial el {fecha.isoformat()}.',
                                      no_encontrado=True)
        anterior = horario_del_dia(servicios.cargar_horario(mercado), fecha)
        feriado.delete()
        evento = _registrar_evento(mercado, {
            'fecha': fecha.isoformat(),
            'tipoHorario': REGULAR,
            **_franjas_del_cambio(anterior, horario_del_dia(_horario_actual(mercado), fecha)),
            'motivo': f'Se retiró "{feriado.descripcion}"',
        }, actor_id)
        _al_confirmar(mercado)
        return evento


# ------------------------------------------------------------------ contingencias

# Una restricción dura como máximo esto (una contingencia, no un cambio de horario).
MAX_DURACION_RESTRICCION = dt.timedelta(days=31)


def crear_restriccion(codigo: str, nueva: NuevaRestriccion,
                      actor_id: str | None) -> tuple[Restriccion, EventoOutbox | None]:
    """Crea una restricción temporal. Una SUSPENSION del mercado completo es una
    contingencia: lo cierra durante [desde, hasta) y publica E06."""
    alcance, ticker, tipo, descripcion = nueva.alcance, nueva.ticker, nueva.tipo, nueva.descripcion
    desde, hasta = nueva.desde, nueva.hasta
    if hasta <= desde:
        raise ErrorAdministracion('"hasta" debe ser posterior a "desde".')
    if hasta <= dt.datetime.now(dt.UTC):
        raise ErrorAdministracion('La restricción ya terminó: "hasta" debe estar en el futuro.')
    if hasta - desde > MAX_DURACION_RESTRICCION:
        raise ErrorAdministracion('Una restricción dura como máximo 31 días; para un cambio permanente '
                                  'modifique el horario regular.')

    with transaction.atomic():
        mercado = _mercado_bloqueado(codigo)
        accion = None
        if alcance == Restriccion.Alcance.ACCION:
            if not ticker:
                raise ErrorAdministracion('Una restricción sobre una acción necesita el ticker.')
            accion = Accion.objects.filter(ticker=ticker.upper(), mercado=mercado).first()
            if accion is None:
                raise ErrorAdministracion(f'{ticker.upper()} no es una acción de {mercado.codigo}.')
        restriccion = Restriccion.objects.create(
            mercado=mercado, alcance=alcance, ticker=accion, tipo=tipo,
            descripcion=descripcion, desde=desde, hasta=hasta,
        )
        evento = None
        if _es_contingencia(restriccion):
            evento = _evento_contingencia(mercado, restriccion, activa=True, actor_id=actor_id)
            _al_confirmar(mercado)
        return restriccion, evento


def eliminar_restriccion(codigo: str, restriccion_id: uuid.UUID, actor_id: str | None) -> EventoOutbox | None:
    """Retira una restricción; si era una suspensión, el mercado vuelve a su horario."""
    with transaction.atomic():
        mercado = _mercado_bloqueado(codigo)
        restriccion = Restriccion.objects.filter(mercado=mercado, id=restriccion_id).first()
        if restriccion is None:
            raise ErrorAdministracion('La restricción no existe.', no_encontrado=True)
        evento = None
        if _es_contingencia(restriccion) and restriccion.hasta > dt.datetime.now(dt.UTC):
            evento = _evento_contingencia(mercado, restriccion, activa=False, actor_id=actor_id)
            _al_confirmar(mercado)
        restriccion.delete()
        return evento


def _es_contingencia(r: Restriccion) -> bool:
    return r.alcance == Restriccion.Alcance.MERCADO and r.tipo == Restriccion.Tipo.SUSPENSION


def _evento_contingencia(mercado: Mercado, r: Restriccion, *, activa: bool,
                        actor_id: str | None) -> EventoOutbox:
    tz = ZoneInfo(mercado.zona_horaria)
    fecha = max(r.desde.astimezone(tz).date(), hoy_local(mercado))
    regular = horario_del_dia(servicios.cargar_horario(mercado), fecha)
    abre, cierra = _franja_de(regular)
    datos = {
        'fecha': fecha.isoformat(),
        'tipoHorario': CONTINGENCIA if activa else REGULAR,
        'vigenteDesde': _iso_utc(r.desde),
        'vigenteHasta': _iso_utc(r.hasta),
        'motivo': r.descripcion if activa else f'Se levantó la suspensión: {r.descripcion}',
    }
    if activa:
        datos.update({'abreAnterior': abre, 'cierraAnterior': cierra, 'abreNuevo': None, 'cierraNuevo': None})
    else:
        datos.update({'abreAnterior': None, 'cierraAnterior': None, 'abreNuevo': abre, 'cierraNuevo': cierra})
    return _registrar_evento(mercado, datos, actor_id)
