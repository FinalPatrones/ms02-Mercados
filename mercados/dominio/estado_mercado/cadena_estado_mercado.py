from __future__ import annotations

import datetime as dt

from .calendario_mercado import CalendarioMercado
from .estado_mercado import EstadoMercado
from .regla_feriado import ReglaFeriado
from .regla_horario_especial import ReglaHorarioEspecial
from .regla_horario_regular import ReglaHorarioRegular
from .regla_restriccion_temporal import ReglaRestriccionTemporal


class CadenaEstadoMercado:
    def __init__(self):
        self.primera = ReglaRestriccionTemporal(
            ReglaFeriado(ReglaHorarioEspecial(ReglaHorarioRegular()))
        )

    def estado(self, mercado: CalendarioMercado, instante: dt.datetime) -> EstadoMercado:
        if instante.tzinfo is None:
            instante = instante.replace(tzinfo=dt.UTC)
        estado = self.primera.resolver(mercado, instante.astimezone(dt.UTC))
        if estado is None:
            raise RuntimeError('La cadena debe terminar con la regla de horario regular.')
        return estado
