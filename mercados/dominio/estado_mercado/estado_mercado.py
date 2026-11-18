from __future__ import annotations

import datetime as dt
from dataclasses import dataclass


@dataclass(frozen=True)
class EstadoMercado:
    abierto: bool
    proxima_apertura: dt.datetime | None
    proximo_cierre: dt.datetime | None
    motivo: str
