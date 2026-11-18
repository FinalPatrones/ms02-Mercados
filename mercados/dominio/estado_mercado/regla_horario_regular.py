from __future__ import annotations

from .estado_mercado import EstadoMercado
from .regla_calendario import ReglaCalendario


class ReglaHorarioRegular(ReglaCalendario):
    def evaluar(self, mercado, instante) -> EstadoMercado:
        return self._estado(mercado, instante)
