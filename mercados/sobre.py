"""Sobre de los eventos que publica ms02 (contrato común, plano como ms04, ms05 y ms09).

    {"eventId": "uuid", "tipo": "HorarioMercadoCambiado", "version": 1, "productor": "ms02",
     "ocurridoEn": "2026-11-13T15:00:00.000000Z", "mercadoCodigo": "NYSE", ...}
"""

import json
import uuid
from datetime import UTC, datetime

PRODUCTOR = 'ms02'
VERSION = 1
CAMPOS_SOBRE = ('eventId', 'tipo', 'version', 'ocurridoEn', 'productor')

HORARIO_MERCADO_CAMBIADO = 'HorarioMercadoCambiado'
MERCADO_ABIERTO = 'MercadoAbierto'
MERCADO_CERRADO = 'MercadoCerrado'


def iso(momento: datetime) -> str:
    """ISO 8601 en UTC con ``Z`` (``Instant.parse`` de ms04 lo lee sin ambigüedad)."""
    return momento.astimezone(UTC).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def crear_sobre(tipo: str, ocurrido_en: datetime, datos: dict, event_id: uuid.UUID | None = None) -> dict:
    sobre = {
        'eventId': str(event_id or uuid.uuid4()),
        'tipo': tipo,
        'version': VERSION,
        'ocurridoEn': iso(ocurrido_en),
        'productor': PRODUCTOR,
    }
    # Los datos no pisan el sobre. Las horas nulas sí viajan: en E06 null = cerrado.
    sobre.update({k: v for k, v in datos.items() if k not in CAMPOS_SOBRE})
    return sobre


def serializar(sobre: dict) -> bytes:
    return json.dumps(sobre, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
