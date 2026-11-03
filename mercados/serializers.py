"""Serializers DRF que producen exactamente los esquemas de docs/endpoints.

Las fechas-hora van en ISO 8601 UTC con sufijo Z (p. ej. 2026-10-27T13:30:00Z);
las horas locales en HH:MM:SS; las fechas en YYYY-MM-DD.
"""
from __future__ import annotations

import datetime as dt

from rest_framework import serializers

from .models import NOMBRE_DIA_API, Accion, DiaSemana, Feriado, Mercado, Restriccion
from .servicios import estado_mercado


def _iso(valor: dt.datetime | None) -> str | None:
    if valor is None:
        return None
    return valor.astimezone(dt.UTC).isoformat().replace('+00:00', 'Z')


def _hora(valor: dt.time | None) -> str | None:
    return valor.isoformat() if valor is not None else None


def _dias_operacion(mercado: Mercado) -> list[str]:
    dias = sorted(h.dia_semana for h in mercado.horarios.all())
    return [NOMBRE_DIA_API[DiaSemana(d)] for d in dias]


def _apertura_cierre_tipicos(mercado: Mercado) -> tuple[dt.time | None, dt.time | None]:
    """Apertura/cierre representativos del mercado (del primer día con horario)."""
    horarios = sorted(mercado.horarios.all(), key=lambda h: h.dia_semana)
    if not horarios:
        return None, None
    return horarios[0].apertura, horarios[0].cierre


class MercadoSerializer(serializers.Serializer):  # pylint: disable=abstract-method
    """Esquema Mercado: catálogo con estado actual."""

    def to_representation(self, instance: Mercado) -> dict:
        mercado = instance
        estado = estado_mercado(mercado)
        apertura, cierre = _apertura_cierre_tipicos(mercado)
        return {
            'codigo': mercado.codigo,
            'nombre': mercado.nombre,
            'pais': mercado.pais,
            'zonaHoraria': mercado.zona_horaria,
            'moneda': mercado.moneda,
            'estado': 'abierto' if estado.abierto else 'cerrado',
            'apertura': _hora(apertura),
            'cierre': _hora(cierre),
            'proximaApertura': _iso(estado.proxima_apertura),
            'proximoCierre': _iso(estado.proximo_cierre),
        }


class RestriccionSerializer(serializers.ModelSerializer):
    codigoMercado = serializers.CharField(source='mercado_id')
    ticker = serializers.CharField(source='ticker_id', allow_null=True)
    activa = serializers.SerializerMethodField()
    desde = serializers.SerializerMethodField()
    hasta = serializers.SerializerMethodField()
    creada = serializers.SerializerMethodField()

    class Meta:
        model = Restriccion
        fields = [
            'id', 'codigoMercado', 'alcance', 'ticker', 'tipo',
            'descripcion', 'desde', 'hasta', 'activa', 'creada',
        ]

    def get_activa(self, obj: Restriccion) -> bool:
        ahora = dt.datetime.now(dt.UTC)
        return obj.desde <= ahora < obj.hasta

    def get_desde(self, obj: Restriccion):
        return _iso(obj.desde)

    def get_hasta(self, obj: Restriccion):
        return _iso(obj.hasta)

    def get_creada(self, obj: Restriccion):
        return _iso(obj.creada)


class MercadoDetalleSerializer(serializers.Serializer):  # pylint: disable=abstract-method
    """Esquema MercadoDetalle: Mercado + horario regular y restricciones."""

    def to_representation(self, instance: Mercado) -> dict:
        mercado = instance
        base = MercadoSerializer().to_representation(mercado)
        dias = _dias_operacion(mercado)
        apertura, cierre = _apertura_cierre_tipicos(mercado)
        ahora = dt.datetime.now(dt.UTC)
        vigentes = [
            r for r in mercado.restricciones.all()
            if r.desde <= ahora < r.hasta
        ]
        base.update({
            'diasOperacion': dias,
            'horarioRegular': {
                'apertura': _hora(apertura),
                'cierre': _hora(cierre),
                'zonaHoraria': mercado.zona_horaria,
                'diasOperacion': dias,
            },
            'restriccionesVigentes': RestriccionSerializer(vigentes, many=True).data,
            'actualizado': _iso(mercado.actualizado),
        })
        return base


class EstadoMercadoSerializer(serializers.Serializer):  # pylint: disable=abstract-method
    """Esquema EstadoMercado: abierto/cerrado, próxima apertura/cierre y motivo."""

    def to_representation(self, instance: Mercado) -> dict:
        mercado = instance
        estado = estado_mercado(mercado)
        if estado.abierto:
            proximo_evento = f'Cierre {_texto_hora(mercado, cierre=True)} ET'
        else:
            proximo_evento = f'Apertura {_texto_hora(mercado, cierre=False)} ET'
        return {
            'codigo': mercado.codigo,
            'estado': 'abierto' if estado.abierto else 'cerrado',
            'abierto': estado.abierto,
            'proximaApertura': _iso(estado.proxima_apertura),
            'proximoCierre': _iso(estado.proximo_cierre),
            'proximoEvento': proximo_evento,
            'motivo': estado.motivo,
            'actualizado': _iso(dt.datetime.now(dt.UTC)),
        }


def _texto_hora(mercado: Mercado, cierre: bool) -> str:
    apertura, cierre_t = _apertura_cierre_tipicos(mercado)
    hora = cierre_t if cierre else apertura
    if hora is None:
        return '—'
    return hora.strftime('%H:%M')


class EventoCalendarioSerializer(serializers.ModelSerializer):
    codigoMercado = serializers.CharField(source='mercado_id')
    nombre = serializers.CharField(source='descripcion')
    tipo = serializers.CharField()
    apertura = serializers.SerializerMethodField()
    cierre = serializers.SerializerMethodField()
    actualizado = serializers.SerializerMethodField()

    class Meta:
        model = Feriado
        fields = [
            'id', 'codigoMercado', 'fecha', 'nombre', 'tipo',
            'cerrado', 'apertura', 'cierre', 'actualizado',
        ]

    def get_apertura(self, obj: Feriado):
        return _hora(obj.apertura)

    def get_cierre(self, obj: Feriado):
        return _hora(obj.cierre)

    def get_actualizado(self, obj: Feriado):
        return _iso(obj.actualizado)


class AccionSerializer(serializers.ModelSerializer):
    empresa = serializers.CharField(source='nombre_empresa')
    sector = serializers.CharField(source='sector_id')
    codigoMercado = serializers.CharField(source='mercado_id')
    moneda = serializers.SerializerMethodField()
    estado = serializers.SerializerMethodField()
    actualizado = serializers.SerializerMethodField()

    class Meta:
        model = Accion
        fields = [
            'ticker', 'empresa', 'sector', 'codigoMercado',
            'moneda', 'estado', 'habilitada', 'actualizado',
        ]

    def get_moneda(self, obj: Accion) -> str:
        return obj.mercado.moneda

    def get_estado(self, obj: Accion) -> str:
        return 'habilitada' if obj.habilitada else 'deshabilitada'

    def get_actualizado(self, obj: Accion):
        return _iso(obj.actualizado)
