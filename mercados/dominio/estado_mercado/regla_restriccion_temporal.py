from __future__ import annotations

from .estado_mercado import EstadoMercado
from .regla_calendario import ReglaCalendario


class ReglaRestriccionTemporal(ReglaCalendario):
    def evaluar(self, mercado, instante) -> EstadoMercado | None:
        if any(desde <= instante < hasta for desde, hasta in mercado.suspensiones):
            return self._estado(mercado, instante)
        return None
