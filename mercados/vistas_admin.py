"""API de administración de mercados (S6-04, AUD-170). Solo rol ADMINISTRADOR.

inf01 (Nginx) valida el JWT con auth_request y reenvía ``X-Usuario-Id`` y
``X-Usuario-Roles``; aquí solo se comprueba el rol. Rutas (inf01 antepone /api):

- ``GET    /admin/mercados/{codigo}``                       vista completa para editar
- ``PUT    /admin/mercados/{codigo}/horario``               horario regular semanal
- ``POST   /admin/mercados/{codigo}/feriados``              feriado u horario especial
- ``DELETE /admin/mercados/{codigo}/feriados/{fecha}``      quitarlo
- ``POST   /admin/mercados/{codigo}/restricciones``         restricción o contingencia
- ``DELETE /admin/mercados/{codigo}/restricciones/{id}``    retirarla

Errores en ``application/problem+json`` (RFC 7807); los de validación llevan ``errores``.
"""
from __future__ import annotations

import datetime as dt
import uuid

from rest_framework import serializers
from rest_framework.response import Response
from rest_framework.views import APIView

from . import administracion as adm
from .models import NOMBRE_DIA_API, DiaSemana, Mercado, Restriccion
from .problem import problema, problema_no_encontrado
from .serializers import EventoCalendarioSerializer, RestriccionSerializer
from .servicios import estado_mercado

ROL_ADMINISTRADOR = 'ADMINISTRADOR'
NOMBRES_DIA = list(NOMBRE_DIA_API.values())


def _hora(valor: dt.time | None) -> str | None:
    return valor.strftime('%H:%M') if valor is not None else None


def _iso(valor: dt.datetime | None) -> str | None:
    return valor.astimezone(dt.UTC).isoformat().replace('+00:00', 'Z') if valor else None


# ------------------------------------------------------------------ entrada

class FranjaEntrada(serializers.Serializer):  # pylint: disable=abstract-method
    dia = serializers.ChoiceField(choices=NOMBRES_DIA)
    apertura = serializers.TimeField()
    cierre = serializers.TimeField()


class HorarioEntrada(serializers.Serializer):  # pylint: disable=abstract-method
    """Dos formas: ``horarios`` por día, o la del contrato (``apertura``, ``cierre`` y
    ``diasOperacion``, el mismo horario para esos días)."""

    horarios = FranjaEntrada(many=True, allow_empty=False, required=False)
    apertura = serializers.TimeField(required=False)
    cierre = serializers.TimeField(required=False)
    diasOperacion = serializers.ListField(child=serializers.ChoiceField(choices=NOMBRES_DIA),
                                         required=False, allow_empty=False)
    motivo = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate(self, attrs):
        if 'horarios' not in attrs:
            faltan = [c for c in ('apertura', 'cierre', 'diasOperacion') if c not in attrs]
            if faltan:
                raise serializers.ValidationError(
                    {c: ['Envíe "horarios" o apertura, cierre y diasOperacion.'] for c in faltan})
            attrs['horarios'] = self.validate_horarios([
                {'dia': d, 'apertura': attrs['apertura'], 'cierre': attrs['cierre']}
                for d in attrs['diasOperacion']])
        return attrs

    def validate_horarios(self, valor):
        dias = [f['dia'] for f in valor]
        if len(dias) != len(set(dias)):
            raise serializers.ValidationError('Cada día va una sola vez.')
        for f in valor:
            if f['cierre'] <= f['apertura']:
                raise serializers.ValidationError(f"{f['dia']}: el cierre debe ser posterior a la apertura.")
        return valor


class FeriadoEntrada(serializers.Serializer):  # pylint: disable=abstract-method
    """``descripcion`` y ``cerrado``; también acepta ``nombre`` y ``tipo`` del contrato."""

    fecha = serializers.DateField()
    descripcion = serializers.CharField(max_length=160, required=False)
    nombre = serializers.CharField(max_length=160, required=False)
    tipo = serializers.ChoiceField(choices=['feriado', 'horario_especial'], required=False)
    cerrado = serializers.BooleanField(required=False)
    apertura = serializers.TimeField(required=False, allow_null=True)
    cierre = serializers.TimeField(required=False, allow_null=True)

    def validate(self, attrs):
        attrs['descripcion'] = attrs.get('descripcion') or attrs.get('nombre')
        if not attrs['descripcion']:
            raise serializers.ValidationError({'descripcion': ['Este campo es requerido.']})
        if 'cerrado' not in attrs:
            attrs['cerrado'] = attrs.get('tipo', 'feriado') == 'feriado'
        return attrs


class RestriccionEntrada(serializers.Serializer):  # pylint: disable=abstract-method
    alcance = serializers.ChoiceField(choices=Restriccion.Alcance.choices,
                                      default=Restriccion.Alcance.MERCADO)
    ticker = serializers.CharField(max_length=10, required=False, allow_null=True, allow_blank=True)
    tipo = serializers.ChoiceField(choices=Restriccion.Tipo.choices)
    descripcion = serializers.CharField(max_length=200)
    desde = serializers.DateTimeField()
    hasta = serializers.DateTimeField()


# ----------------------------------------------------------------- respuestas

def vista_admin(mercado: Mercado) -> dict:
    """Todo lo que la pantalla de administración necesita de un mercado."""
    hoy = adm.hoy_local(mercado)
    ahora = dt.datetime.now(dt.UTC)
    estado = estado_mercado(mercado)
    horarios = sorted(mercado.horarios.all(), key=lambda h: h.dia_semana)
    feriados = [f for f in mercado.feriados.all() if f.fecha >= hoy]
    restricciones = [r for r in mercado.restricciones.all() if r.hasta > ahora]
    return {
        'codigo': mercado.codigo,
        'nombre': mercado.nombre,
        'zonaHoraria': mercado.zona_horaria,
        'horarios': [
            {'dia': NOMBRE_DIA_API[DiaSemana(h.dia_semana)], 'apertura': _hora(h.apertura),
             'cierre': _hora(h.cierre)}
            for h in horarios
        ],
        'feriados': EventoCalendarioSerializer(feriados, many=True).data,
        'restricciones': RestriccionSerializer(restricciones, many=True).data,
        'estado': {
            'abierto': estado.abierto,
            'motivo': estado.motivo,
            'proximaApertura': _iso(estado.proxima_apertura),
            'proximoCierre': _iso(estado.proximo_cierre),
        },
        'actualizado': _iso(mercado.actualizado),
    }


def _problema_validacion(request, errores) -> Response:
    respuesta = problema(request, status=400, tipo='datos-invalidos', titulo='Datos inválidos',
                         detalle='Revise los campos marcados.')
    respuesta.data['errores'] = errores
    return respuesta


def _problema_admin(request, exc: adm.ErrorAdministracion) -> Response:
    if exc.no_encontrado:
        return problema_no_encontrado(request, exc.mensaje)
    return problema(request, status=400, tipo='datos-invalidos', titulo='Datos inválidos',
                    detalle=exc.mensaje)


def _mercado_completo(codigo: str) -> Mercado | None:
    return (Mercado.objects.prefetch_related('horarios', 'feriados', 'restricciones')
            .filter(codigo=codigo.upper()).first())


# --------------------------------------------------------------------- vistas

class _SinAcceso(Exception):
    def __init__(self, estado: int, tipo: str, titulo: str, detalle: str):
        super().__init__(detalle)
        self.estado, self.tipo, self.titulo, self.detalle = estado, tipo, titulo, detalle


class VistaAdministrador(APIView):
    """Exige X-Usuario-Id (401) y el rol ADMINISTRADOR en X-Usuario-Roles (403)."""

    actor_id: str | None = None

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        usuario = request.headers.get('X-Usuario-Id', '').strip()
        roles = {r.strip().upper() for r in request.headers.get('X-Usuario-Roles', '').split(',')
                 if r.strip()}
        if not usuario:
            raise _SinAcceso(401, 'sin-identidad', 'Sin identidad',
                             'La petición debe pasar por /api con un JWT válido.')
        if ROL_ADMINISTRADOR not in roles:
            raise _SinAcceso(403, 'sin-permiso', 'Sin permiso',
                             'Solo un administrador puede cambiar horarios, feriados o restricciones.')
        self.actor_id = usuario

    def handle_exception(self, exc):
        if isinstance(exc, _SinAcceso):
            return problema(self.request, status=exc.estado, tipo=exc.tipo, titulo=exc.titulo,
                            detalle=exc.detalle)
        return super().handle_exception(exc)


class MercadoAdminVista(VistaAdministrador):
    def get(self, request, codigo):
        mercado = _mercado_completo(codigo)
        if mercado is None:
            return problema_no_encontrado(request, f'No existe el mercado con código {codigo}.')
        return Response(vista_admin(mercado))


class HorarioAdminVista(VistaAdministrador):
    def put(self, request, codigo):
        entrada = HorarioEntrada(data=request.data)
        if not entrada.is_valid():
            return _problema_validacion(request, entrada.errors)
        franjas = {adm.DIA_POR_NOMBRE[f['dia']]: adm.Franja(f['apertura'], f['cierre'])
                   for f in entrada.validated_data['horarios']}
        motivo = entrada.validated_data.get('motivo') or None
        try:
            mercado, evento = adm.cambiar_horario(codigo, franjas, motivo, self.actor_id)
        except adm.ErrorAdministracion as exc:
            return _problema_admin(request, exc)
        cuerpo = vista_admin(_mercado_completo(mercado.codigo))
        cuerpo['eventoId'] = str(evento.event_id) if evento else None
        return Response(cuerpo)


class FeriadosAdminVista(VistaAdministrador):
    def post(self, request, codigo):
        entrada = FeriadoEntrada(data=request.data)
        if not entrada.is_valid():
            return _problema_validacion(request, entrada.errors)
        d = entrada.validated_data
        try:
            feriado, creado, evento = adm.registrar_feriado(codigo, adm.NuevoFeriado(
                fecha=d['fecha'], descripcion=d['descripcion'], cerrado=d['cerrado'],
                apertura=d.get('apertura'), cierre=d.get('cierre')), self.actor_id)
        except adm.ErrorAdministracion as exc:
            return _problema_admin(request, exc)
        cuerpo = dict(EventoCalendarioSerializer(feriado).data)
        cuerpo['eventoId'] = str(evento.event_id)
        return Response(cuerpo, status=201 if creado else 200)


class FeriadoAdminVista(VistaAdministrador):
    def delete(self, request, codigo, fecha):
        try:
            dia = dt.date.fromisoformat(fecha)
        except ValueError:
            return _problema_validacion(request, {'fecha': ['Use el formato AAAA-MM-DD.']})
        try:
            adm.eliminar_feriado(codigo, dia, self.actor_id)
        except adm.ErrorAdministracion as exc:
            return _problema_admin(request, exc)
        return Response(status=204)


class RestriccionesAdminVista(VistaAdministrador):
    def post(self, request, codigo):
        entrada = RestriccionEntrada(data=request.data)
        if not entrada.is_valid():
            return _problema_validacion(request, entrada.errors)
        d = entrada.validated_data
        try:
            restriccion, evento = adm.crear_restriccion(codigo, adm.NuevaRestriccion(
                alcance=d['alcance'], ticker=d.get('ticker') or None, tipo=d['tipo'],
                descripcion=d['descripcion'], desde=d['desde'], hasta=d['hasta']), self.actor_id)
        except adm.ErrorAdministracion as exc:
            return _problema_admin(request, exc)
        cuerpo = dict(RestriccionSerializer(restriccion).data)
        cuerpo['eventoId'] = str(evento.event_id) if evento else None
        return Response(cuerpo, status=201)


    def delete(self, request, codigo):
        """Forma del contrato: ``DELETE /restricciones?id=...``."""
        return _retirar(request, codigo, request.query_params.get('id', ''), self.actor_id)


class RestriccionAdminVista(VistaAdministrador):
    def delete(self, request, codigo, restriccion_id):
        return _retirar(request, codigo, restriccion_id, self.actor_id)


def _retirar(request, codigo: str, restriccion_id: str, actor_id: str | None) -> Response:
    try:
        rid = uuid.UUID(restriccion_id)
    except ValueError:
        return problema_no_encontrado(request, 'La restricción no existe.')
    try:
        adm.eliminar_restriccion(codigo, rid, actor_id)
    except adm.ErrorAdministracion as exc:
        return _problema_admin(request, exc)
    return Response(status=204)
