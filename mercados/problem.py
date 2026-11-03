"""Respuestas de error en formato RFC 7807 (application/problem+json).

El contrato de ms02 (docs/endpoints) usa este formato para los errores.
"""
from __future__ import annotations

from rest_framework.response import Response

BASE_ERRORES = 'https://accionesud.example/errores'


def problema(request, *, status: int, tipo: str, titulo: str, detalle: str) -> Response:
    cuerpo = {
        'type': f'{BASE_ERRORES}/{tipo}',
        'title': titulo,
        'status': status,
        'detail': detalle,
        'instance': request.path,
    }
    return Response(cuerpo, status=status, content_type='application/problem+json')


def problema_no_encontrado(request, detalle: str) -> Response:
    return problema(
        request,
        status=404,
        tipo='no-encontrado',
        titulo='No encontrado',
        detalle=detalle,
    )
