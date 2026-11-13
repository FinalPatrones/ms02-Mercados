"""Modelos del catálogo de mercados (ms02), normalizados en 3FN.

La información aquí es estática (lo que casi no cambia): bolsas, horarios,
feriados, sectores y acciones habilitadas. Los precios, el volumen y la
capitalización NO viven aquí: son de ms03 (separación por tasa de cambio).

Los horarios se guardan en HORA LOCAL del mercado (TimeField) y se interpretan
con la zona horaria del mercado al consultar. Guardarlos en UTC los
descuadraría con el cambio de horario de verano.
"""
import uuid

from django.db import models


class DiaSemana(models.IntegerChoices):
    """Día de la semana con la convención de Python (Monday=0 .. Sunday=6)."""

    LUNES = 0, 'Lunes'
    MARTES = 1, 'Martes'
    MIERCOLES = 2, 'Miércoles'
    JUEVES = 3, 'Jueves'
    VIERNES = 4, 'Viernes'
    SABADO = 5, 'Sábado'
    DOMINGO = 6, 'Domingo'


# Nombre en mayúsculas que exponen los contratos (docs/endpoints) por día.
NOMBRE_DIA_API = {
    DiaSemana.LUNES: 'LUNES',
    DiaSemana.MARTES: 'MARTES',
    DiaSemana.MIERCOLES: 'MIERCOLES',
    DiaSemana.JUEVES: 'JUEVES',
    DiaSemana.VIERNES: 'VIERNES',
    DiaSemana.SABADO: 'SABADO',
    DiaSemana.DOMINGO: 'DOMINGO',
}


class Mercado(models.Model):
    """Una bolsa (NYSE, NASDAQ, …) con su zona horaria y su moneda."""

    codigo = models.CharField(
        max_length=10,
        primary_key=True,
        help_text='Código de la bolsa, p. ej. NYSE o NASDAQ.',
    )
    nombre = models.CharField(max_length=120)
    pais = models.CharField(
        max_length=2,
        default='US',
        help_text='País en ISO 3166-1 alfa-2.',
    )
    zona_horaria = models.CharField(
        max_length=64,
        default='America/New_York',
        help_text='Zona horaria IANA, p. ej. America/New_York.',
    )
    moneda = models.CharField(max_length=3, default='USD', help_text='ISO 4217.')
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mercado'
        ordering = ['codigo']
        verbose_name = 'mercado'
        verbose_name_plural = 'mercados'

    def __str__(self):
        return f'{self.codigo} — {self.nombre}'


class HorarioRegular(models.Model):
    """Horario regular de apertura y cierre de un mercado para un día de semana.

    Las horas están en hora local del mercado (se interpretan con
    mercado.zona_horaria al calcular el estado).
    """

    mercado = models.ForeignKey(
        Mercado,
        on_delete=models.CASCADE,
        related_name='horarios',
    )
    dia_semana = models.IntegerField(choices=DiaSemana.choices)
    apertura = models.TimeField(help_text='Hora local de apertura (HH:MM:SS).')
    cierre = models.TimeField(help_text='Hora local de cierre (HH:MM:SS).')

    class Meta:
        db_table = 'horario_regular'
        ordering = ['mercado', 'dia_semana']
        constraints = [
            models.UniqueConstraint(
                fields=['mercado', 'dia_semana'],
                name='horario_unico_por_dia',
            ),
        ]
        verbose_name = 'horario regular'
        verbose_name_plural = 'horarios regulares'

    def __str__(self):
        return f'{self.mercado_id} {self.get_dia_semana_display()} {self.apertura}-{self.cierre}'


class Feriado(models.Model):
    """Feriado u horario especial de un mercado en una fecha concreta.

    - Si cerrado=True, el mercado no opera ese día (feriado).
    - Si cerrado=False con apertura/cierre, es un horario especial
      (p. ej. cierre temprano el día después de Acción de Gracias).
    """

    mercado = models.ForeignKey(
        Mercado,
        on_delete=models.CASCADE,
        related_name='feriados',
    )
    fecha = models.DateField()
    descripcion = models.CharField(max_length=160)
    cerrado = models.BooleanField(
        default=True,
        help_text='True: el mercado no opera. False: horario especial.',
    )
    apertura = models.TimeField(
        null=True,
        blank=True,
        help_text='Apertura especial (hora local). Solo si cerrado=False.',
    )
    cierre = models.TimeField(
        null=True,
        blank=True,
        help_text='Cierre especial (hora local). Solo si cerrado=False.',
    )
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'feriado'
        ordering = ['mercado', 'fecha']
        constraints = [
            models.UniqueConstraint(
                fields=['mercado', 'fecha'],
                name='feriado_unico_por_fecha',
            ),
        ]
        verbose_name = 'feriado u horario especial'
        verbose_name_plural = 'feriados y horarios especiales'

    @property
    def tipo(self):
        return 'feriado' if self.cerrado else 'horario_especial'

    def __str__(self):
        return f'{self.mercado_id} {self.fecha} {self.descripcion}'


class Sector(models.Model):
    """Sector económico de una acción.

    Los códigos deben coincidir con los intereses del usuario (S3-04):
    TECNOLOGIA, SALUD, FINANCIERO, ENERGIA, CONSUMO, …
    """

    codigo = models.CharField(max_length=30, primary_key=True)
    nombre = models.CharField(max_length=80)

    class Meta:
        db_table = 'sector'
        ordering = ['codigo']
        verbose_name = 'sector'
        verbose_name_plural = 'sectores'

    def __str__(self):
        return f'{self.codigo} — {self.nombre}'


class Accion(models.Model):
    """Acción operable: propiedades estáticas (ticker, empresa, sector, mercado).

    El precio, el volumen y la capitalización son de ms03, no se guardan aquí.
    """

    ticker = models.CharField(max_length=10, primary_key=True)
    nombre_empresa = models.CharField(max_length=160)
    sector = models.ForeignKey(
        Sector,
        on_delete=models.PROTECT,
        related_name='acciones',
    )
    mercado = models.ForeignKey(
        Mercado,
        on_delete=models.CASCADE,
        related_name='acciones',
    )
    habilitada = models.BooleanField(default=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'accion'
        ordering = ['ticker']
        verbose_name = 'acción'
        verbose_name_plural = 'acciones'

    def __str__(self):
        return f'{self.ticker} — {self.nombre_empresa}'


class Restriccion(models.Model):
    """Restricción temporal sobre un mercado completo o una acción.

    No es parte del alcance central de S3-10 (que es catálogo + estado), pero el
    contrato de GET /mercados/{codigo} expone restriccionesVigentes, así que el
    modelo existe y se serializa; la administración fina es de sprints
    posteriores.
    """

    class Alcance(models.TextChoices):
        MERCADO = 'mercado', 'Mercado'
        ACCION = 'accion', 'Acción'

    class Tipo(models.TextChoices):
        SUSPENSION = 'suspension', 'Suspensión'
        LIMITE_OPERACION = 'limite_operacion', 'Límite de operación'
        HORARIO_RESTRINGIDO = 'horario_restringido', 'Horario restringido'
        OTRO = 'otro', 'Otro'

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mercado = models.ForeignKey(
        Mercado,
        on_delete=models.CASCADE,
        related_name='restricciones',
    )
    alcance = models.CharField(max_length=10, choices=Alcance.choices)
    ticker = models.ForeignKey(
        Accion,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='restricciones',
        help_text='Obligatorio cuando alcance = accion.',
    )
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    descripcion = models.CharField(max_length=200)
    desde = models.DateTimeField()
    hasta = models.DateTimeField()
    creada = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'restriccion'
        ordering = ['-creada']
        verbose_name = 'restricción'
        verbose_name_plural = 'restricciones'

    def __str__(self):
        return f'{self.mercado_id} {self.alcance} {self.tipo} {self.desde}'


class EventoOutbox(models.Model):
    """Eventos pendientes de publicar en inf02 /critico (outbox transaccional, S6-04).

    Se escriben en la misma transacción que el cambio de horario, feriado o
    restricción; el comando ``publicar_outbox`` (contenedor ``ms02-publicador``)
    los lleva a ``acciones.eventos`` con publisher confirms.
    """

    event_id = models.UUIDField(primary_key=True)
    tipo = models.CharField(max_length=100)
    payload = models.JSONField()
    creado_en = models.DateTimeField(auto_now_add=True)
    publicado_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'outbox'
        indexes = [
            models.Index(
                fields=['creado_en'],
                name='outbox_pendientes_idx',
                condition=models.Q(publicado_en__isnull=True),
            ),
        ]

    def __str__(self):
        return f'{self.tipo}:{self.event_id}'
