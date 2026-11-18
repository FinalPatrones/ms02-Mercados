from __future__ import annotations

from .estado_mercado import EstadoMercado
from .regla_calendario import ReglaCalendario


class ReglaHorarioEspecial(ReglaCalendario):
    def evaluar(self, mercado, instante) -> EstadoMercado | None:
        especial = self._especial(mercado, instante)
        if especial is not None and not especial.cerrado:
            return self._estado(mercado, instante)
        return None
