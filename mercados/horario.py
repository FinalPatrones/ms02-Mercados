"""Lógica pura de "¿está abierto?" y cálculo de la próxima apertura/cierre.

Es el corazón de ms02 (S3-10, HU-16 CA1/CA3). Se mantiene como funciones puras,
sin tocar la base de datos ni Redis, para que sean triviales de probar con
instantes fijos.

Reglas (en este orden):
  1. Convertir el instante UTC a la zona horaria del mercado con zoneinfo.
  2. Revisar si la fecha local es feriado (cerrado) u horario especial.
  3. Si no, usar el horario regular del día de la semana.
Nunca se usa la hora del servidor ni un desfase fijo tipo "UTC-5": zoneinfo
maneja solo el horario de verano (DST).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from zoneinfo import ZoneInfo

# Cuántos días hacia adelante se busca la próxima apertura antes de rendirse
# (cubre feriados largos; 400 cubre más de un año de festivos consecutivos).
MAX_DIAS_BUSQUEDA = 400


@dataclass(frozen=True)
class HorarioDia:
    """Horario de un día concreto: apertura y cierre en hora local, o cerrado."""

    apertura: dt.time | None
    cierre: dt.time | None
    cerrado: bool
    motivo: str  # 'horario_regular', 'horario_especial' o 'feriado'


@dataclass(frozen=True)
class MercadoHorario:
    """Vista inmutable del horario de un mercado, lista para el cálculo puro.

    - zona_horaria: nombre IANA, p. ej. 'America/New_York'.
    - regulares: {dia_semana(0-6) -> (apertura, cierre)} en hora local.
    - feriados: {fecha(date) -> HorarioDia} (feriado o horario especial).
    """

    zona_horaria: str
    regulares: dict[int, tuple[dt.time, dt.time]]
    feriados: dict[dt.date, HorarioDia]


@dataclass(frozen=True)
class Estado:
    """Resultado del cálculo del estado de un mercado en un instante dado."""

    abierto: bool
    proxima_apertura: dt.datetime | None  # en UTC
    proximo_cierre: dt.datetime | None  # en UTC, solo si está abierto
    motivo: str  # 'horario_regular', 'horario_especial', 'feriado'


def _horario_del_dia(mh: MercadoHorario, fecha_local: dt.date) -> HorarioDia:
    """Resuelve el horario de una fecha local: feriado > especial > regular."""
    especial = mh.feriados.get(fecha_local)
    if especial is not None:
        return especial

    regular = mh.regulares.get(fecha_local.weekday())
    if regular is None:
        # No hay horario regular ese día de la semana: cerrado.
        return HorarioDia(apertura=None, cierre=None, cerrado=True, motivo='horario_regular')
    apertura, cierre = regular
    return HorarioDia(apertura=apertura, cierre=cierre, cerrado=False, motivo='horario_regular')


def _combinar(fecha_local: dt.date, hora_local: dt.time, tz: ZoneInfo) -> dt.datetime:
    """Combina fecha + hora local en un datetime aware y lo pasa a UTC."""
    local = dt.datetime.combine(fecha_local, hora_local, tzinfo=tz)
    return local.astimezone(dt.UTC)


def _proxima_apertura(mh: MercadoHorario, tz: ZoneInfo, instante_utc: dt.datetime) -> dt.datetime | None:
    """Primera apertura (en UTC) estrictamente futura o en curso desde el instante.

    Recorre día por día en la zona local: para cada día con horario, si su
    apertura (en UTC) es > instante, esa es la próxima apertura.
    """
    local_actual = instante_utc.astimezone(tz)
    fecha = local_actual.date()
    for _ in range(MAX_DIAS_BUSQUEDA):
        hd = _horario_del_dia(mh, fecha)
        if not hd.cerrado and hd.apertura is not None:
            apertura_utc = _combinar(fecha, hd.apertura, tz)
            if apertura_utc > instante_utc:
                return apertura_utc
        fecha = fecha + dt.timedelta(days=1)
    return None


def esta_abierto(mh: MercadoHorario, instante_utc: dt.datetime) -> tuple[bool, dt.datetime | None]:
    """Devuelve (abierto, proxima_apertura_utc) para un instante dado.

    Es la firma pedida en S3-10. Para el estado completo (con próximo cierre y
    motivo) usar calcular_estado, que envuelve a esta función.
    """
    estado = calcular_estado(mh, instante_utc)
    return estado.abierto, estado.proxima_apertura


def calcular_estado(mh: MercadoHorario, instante_utc: dt.datetime) -> Estado:
    """Calcula el estado completo del mercado en instante_utc.

    instante_utc debe ser aware; si llega naive se asume UTC.
    """
    if instante_utc.tzinfo is None:
        instante_utc = instante_utc.replace(tzinfo=dt.UTC)
    else:
        instante_utc = instante_utc.astimezone(dt.UTC)

    tz = ZoneInfo(mh.zona_horaria)
    local = instante_utc.astimezone(tz)
    hd = _horario_del_dia(mh, local.date())

    abierto = False
    proximo_cierre: dt.datetime | None = None
    if not hd.cerrado and hd.apertura is not None and hd.cierre is not None:
        apertura_utc = _combinar(local.date(), hd.apertura, tz)
        cierre_utc = _combinar(local.date(), hd.cierre, tz)
        # Abierto en [apertura, cierre): a las 16:00:00 en punto ya está cerrado.
        if apertura_utc <= instante_utc < cierre_utc:
            abierto = True
            proximo_cierre = cierre_utc

    proxima_apertura = None if abierto else _proxima_apertura(mh, tz, instante_utc)

    return Estado(
        abierto=abierto,
        proxima_apertura=proxima_apertura,
        proximo_cierre=proximo_cierre,
        motivo=hd.motivo,
    )


def horario_del_dia(mh: MercadoHorario, fecha_local: dt.date) -> HorarioDia:
    """Horario efectivo de una fecha local (feriado > especial > regular)."""
    return _horario_del_dia(mh, fecha_local)


# Una contingencia encadenada no puede durar más de esto (evita ciclos con datos raros).
MAX_SUSPENSIONES_ENCADENADAS = 50


def _fin_de_suspension(suspensiones, instante_utc: dt.datetime) -> dt.datetime | None:
    """Fin de la suspensión vigente en el instante, siguiendo las que se encadenan."""
    fin = None
    momento = instante_utc
    for _ in range(MAX_SUSPENSIONES_ENCADENADAS):
        vigentes = [hasta for desde, hasta in suspensiones if desde <= momento < hasta]
        if not vigentes:
            break
        fin = max(vigentes)
        momento = fin
    return fin


def aplicar_suspensiones(
    mh: MercadoHorario,
    instante_utc: dt.datetime,
    suspensiones: list[tuple[dt.datetime, dt.datetime]],
) -> Estado:
    """Estado del mercado teniendo en cuenta las suspensiones de contingencia (S6-04).

    Una suspensión [desde, hasta) del mercado completo lo deja cerrado aunque el
    horario diga abierto. La próxima apertura salta las suspensiones; si una empieza
    antes del cierre, el próximo cierre es su inicio.
    """
    if instante_utc.tzinfo is None:
        instante_utc = instante_utc.replace(tzinfo=dt.UTC)
    fin = _fin_de_suspension(suspensiones, instante_utc)
    if fin is not None:
        proxima = _saltar_suspensiones(mh, _operable_desde(mh, fin), suspensiones)
        return Estado(abierto=False, proxima_apertura=proxima, proximo_cierre=None, motivo='suspension')

    estado = calcular_estado(mh, instante_utc)
    if estado.abierto:
        inicios = [desde for desde, _ in suspensiones if instante_utc < desde < estado.proximo_cierre]
        if inicios:
            return Estado(abierto=True, proxima_apertura=None, proximo_cierre=min(inicios),
                          motivo=estado.motivo)
        return estado
    return Estado(
        abierto=False,
        proxima_apertura=_saltar_suspensiones(mh, estado.proxima_apertura, suspensiones),
        proximo_cierre=None,
        motivo=estado.motivo,
    )


def _saltar_suspensiones(mh: MercadoHorario, apertura: dt.datetime | None,
                         suspensiones) -> dt.datetime | None:
    """Mueve una apertura que cae dentro de una suspensión al primer momento operable."""
    for _ in range(MAX_SUSPENSIONES_ENCADENADAS):
        if apertura is None:
            return None
        fin = _fin_de_suspension(suspensiones, apertura)
        if fin is None:
            return apertura
        apertura = _operable_desde(mh, fin)
    return apertura


def _operable_desde(mh: MercadoHorario, instante_utc: dt.datetime) -> dt.datetime | None:
    """El mismo instante si el horario está abierto; si no, la próxima apertura."""
    estado = calcular_estado(mh, instante_utc)
    return instante_utc if estado.abierto else estado.proxima_apertura


def transiciones_entre(
    mh: MercadoHorario, desde_utc: dt.datetime, hasta_utc: dt.datetime,
) -> list[dt.datetime]:
    """Instantes de apertura y cierre del horario en el intervalo (desde, hasta], en orden.

    Respeta feriados (no hay transiciones), cierres tempranos y el horario de verano,
    porque cada instante se arma con la fecha y hora LOCAL del mercado y zoneinfo. No
    mira las suspensiones: eso lo hace el planificador con aplicar_suspensiones.
    """
    desde_utc = desde_utc.astimezone(dt.UTC)
    hasta_utc = hasta_utc.astimezone(dt.UTC)
    tz = ZoneInfo(mh.zona_horaria)
    fecha = desde_utc.astimezone(tz).date() - dt.timedelta(days=1)
    ultima = hasta_utc.astimezone(tz).date() + dt.timedelta(days=1)
    instantes: list[dt.datetime] = []
    while fecha <= ultima:
        hd = _horario_del_dia(mh, fecha)
        if not hd.cerrado and hd.apertura is not None and hd.cierre is not None:
            for hora in (hd.apertura, hd.cierre):
                instante = _combinar(fecha, hora, tz)
                if desde_utc < instante <= hasta_utc:
                    instantes.append(instante)
        fecha += dt.timedelta(days=1)
    return sorted(instantes)
