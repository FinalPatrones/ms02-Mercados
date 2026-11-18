from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod
from zoneinfo import ZoneInfo

from .calendario_mercado import CalendarioMercado
from .estado_mercado import EstadoMercado


class ReglaCalendario(ABC):
    def __init__(self, siguiente: ReglaCalendario | None = None):
        self.siguiente = siguiente

    @abstractmethod
    def evaluar(self, mercado: CalendarioMercado, instante: dt.datetime) -> EstadoMercado | None:
        """Resuelve la regla o devuelve None para continuar la cadena."""

    def resolver(self, mercado: CalendarioMercado, instante: dt.datetime) -> EstadoMercado | None:
        estado = self.evaluar(mercado, instante)
        if estado is None and self.siguiente is not None:
            return self.siguiente.resolver(mercado, instante)
        return estado

    def _estado(self, mercado, instante):
        # Se reutiliza el cálculo puro, incluidos los límites de futuras suspensiones.
        from ...horario import aplicar_suspensiones

        return aplicar_suspensiones(mercado.horario, instante, mercado.suspensiones)

    def _especial(self, mercado, instante):
        fecha = instante.astimezone(ZoneInfo(mercado.horario.zona_horaria)).date()
        return mercado.horario.feriados.get(fecha)
