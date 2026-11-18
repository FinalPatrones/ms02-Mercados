from __future__ import annotations

import datetime as dt
from abc import ABC, abstractmethod


class Reloj(ABC):
    @abstractmethod
    def ahora(self) -> dt.datetime:
        """Devuelve el instante actual con zona horaria."""


class RelojSistema(Reloj):
    def ahora(self) -> dt.datetime:
        return dt.datetime.now(dt.UTC)
