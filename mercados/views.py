"""Vistas de la API de ms02 (Django REST Framework).

Las rutas se exponen en la raíz del servicio (/mercados, /acciones). inf01
(Nginx) mapea /api/mercados -> /mercados y /api/acciones -> /acciones, y valida
el JWT con auth_request a ms01 antes de llegar aquí.

Errores 404 en formato RFC 7807 (application/problem+json), como pide el
contrato.
"""
from __future__ import annotations

import datetime as dt

from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import Accion, Mercado
from .problem import problema_no_encontrado
from .serializers import (
    AccionSerializer,
    EstadoMercadoSerializer,
    EventoCalendarioSerializer,
    MercadoDetalleSerializer,
    MercadoSerializer,
)


class MercadoViewSet(viewsets.ViewSet):
    """Catálogo y estado de los mercados."""

    lookup_field = 'codigo'

    def _mercado_o_404(self, request, codigo: str) -> Mercado | None:
        return (
            Mercado.objects
            .prefetch_related('horarios', 'feriados', 'restricciones')
            .filter(codigo=codigo.upper())
            .first()
        )

    def list(self, request):
        mercados = Mercado.objects.prefetch_related('horarios', 'feriados').all()
        datos = MercadoSerializer(mercados, many=True).data
        return Response(datos)

    def retrieve(self, request, codigo=None):
        mercado = self._mercado_o_404(request, codigo)
        if mercado is None:
            return problema_no_encontrado(request, f'No existe el mercado con código {codigo}.')
        return Response(MercadoDetalleSerializer(mercado).data)

    @action(detail=True, methods=['get'])
    def estado(self, request, codigo=None):
        mercado = self._mercado_o_404(request, codigo)
        if mercado is None:
            return problema_no_encontrado(request, f'No existe el mercado con código {codigo}.')
        return Response(EstadoMercadoSerializer(mercado).data)

    @action(detail=True, methods=['get'])
    def calendario(self, request, codigo=None):
        mercado = self._mercado_o_404(request, codigo)
        if mercado is None:
            return problema_no_encontrado(request, f'No existe el mercado con código {codigo}.')
        feriados = [f for f in mercado.feriados.all() if f.cerrado]
        especiales = [f for f in mercado.feriados.all() if not f.cerrado]
        return Response({
            'codigo': mercado.codigo,
            'zonaHoraria': mercado.zona_horaria,
            'feriados': EventoCalendarioSerializer(feriados, many=True).data,
            'horariosEspeciales': EventoCalendarioSerializer(especiales, many=True).data,
            'actualizado': _iso(dt.datetime.now(dt.UTC)),
        })

    @action(detail=True, methods=['get'])
    def acciones(self, request, codigo=None):
        mercado = self._mercado_o_404(request, codigo)
        if mercado is None:
            return problema_no_encontrado(request, f'No existe el mercado con código {codigo}.')
        consulta = mercado.acciones.select_related('sector', 'mercado').all()
        return _respuesta_paginada(self, request, consulta)


class AccionViewSet(viewsets.ViewSet):
    """Propiedades estáticas de las acciones."""

    lookup_field = 'ticker'
    lookup_value_regex = '[^/]+'

    def retrieve(self, request, ticker=None):
        accion = (
            Accion.objects
            .select_related('sector', 'mercado')
            .filter(ticker=ticker.upper())
            .first()
        )
        if accion is None:
            return problema_no_encontrado(request, f'No existe la acción con ticker {ticker}.')
        return Response(AccionSerializer(accion).data)


def _respuesta_paginada(vista, request, consulta):
    """Pagina una consulta con la paginación por defecto de DRF."""
    from rest_framework.pagination import PageNumberPagination

    paginador = PageNumberPagination()
    pagina = paginador.paginate_queryset(consulta, request, view=vista)
    datos = AccionSerializer(pagina, many=True).data
    return paginador.get_paginated_response(datos)


def _iso(valor: dt.datetime) -> str:
    return valor.astimezone(dt.UTC).isoformat().replace('+00:00', 'Z')
