from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ...horario import MercadoHorario

@dataclass(frozen=True)
class CalendarioMercado:
    horario: MercadoHorario
    suspensiones: list[tuple[dt.datetime, dt.datetime]]
