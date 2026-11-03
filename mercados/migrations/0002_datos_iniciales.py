"""Datos iniciales del catálogo (S3-10): mercados, horarios, sectores,
acciones conocidas y feriados restantes de 2026 de la NYSE.

Migración de datos para que el despliegue en la VPS quede con los datos
cargados (DoD). Es reversible: la bajada borra lo que insertó.

Horarios: NYSE y NASDAQ, de lunes a viernes de 9:30 a 16:00 hora del Este
(America/New_York). Las horas se guardan en hora local del mercado.

Feriados 2026 de la NYSE que quedan (fuente: nyse.com):
  - Jue 26 nov 2026: Día de Acción de Gracias (cerrado).
  - Vie 27 nov 2026: cierre temprano a la 13:00 ET (horario especial).
  - Vie 25 dic 2026: Navidad (cerrado).
"""
import datetime as dt

from django.db import migrations

ZONA = 'America/New_York'
APERTURA = dt.time(9, 30)
CIERRE = dt.time(16, 0)
CIERRE_TEMPRANO = dt.time(13, 0)
DIAS_HABILES = [0, 1, 2, 3, 4]  # lunes a viernes (Monday=0)

MERCADOS = [
    ('NYSE', 'New York Stock Exchange'),
    ('NASDAQ', 'Nasdaq Stock Market'),
]

SECTORES = [
    ('TECNOLOGIA', 'Tecnología'),
    ('SALUD', 'Salud'),
    ('FINANCIERO', 'Financiero'),
    ('ENERGIA', 'Energía'),
    ('CONSUMO', 'Consumo'),
]

# (ticker, empresa, sector, mercado). Acciones muy conocidas y disponibles en
# Alpaca (US). 30 acciones, 6 por sector.
ACCIONES = [
    # Tecnología
    ('AAPL', 'Apple Inc.', 'TECNOLOGIA', 'NASDAQ'),
    ('MSFT', 'Microsoft Corporation', 'TECNOLOGIA', 'NASDAQ'),
    ('NVDA', 'NVIDIA Corporation', 'TECNOLOGIA', 'NASDAQ'),
    ('GOOGL', 'Alphabet Inc.', 'TECNOLOGIA', 'NASDAQ'),
    ('META', 'Meta Platforms Inc.', 'TECNOLOGIA', 'NASDAQ'),
    ('IBM', 'International Business Machines', 'TECNOLOGIA', 'NYSE'),
    # Salud
    ('JNJ', 'Johnson & Johnson', 'SALUD', 'NYSE'),
    ('PFE', 'Pfizer Inc.', 'SALUD', 'NYSE'),
    ('MRK', 'Merck & Co. Inc.', 'SALUD', 'NYSE'),
    ('ABBV', 'AbbVie Inc.', 'SALUD', 'NYSE'),
    ('UNH', 'UnitedHealth Group Inc.', 'SALUD', 'NYSE'),
    ('AMGN', 'Amgen Inc.', 'SALUD', 'NASDAQ'),
    # Financiero
    ('JPM', 'JPMorgan Chase & Co.', 'FINANCIERO', 'NYSE'),
    ('BAC', 'Bank of America Corporation', 'FINANCIERO', 'NYSE'),
    ('WFC', 'Wells Fargo & Company', 'FINANCIERO', 'NYSE'),
    ('GS', 'The Goldman Sachs Group Inc.', 'FINANCIERO', 'NYSE'),
    ('MS', 'Morgan Stanley', 'FINANCIERO', 'NYSE'),
    ('V', 'Visa Inc.', 'FINANCIERO', 'NYSE'),
    # Energía
    ('XOM', 'Exxon Mobil Corporation', 'ENERGIA', 'NYSE'),
    ('CVX', 'Chevron Corporation', 'ENERGIA', 'NYSE'),
    ('COP', 'ConocoPhillips', 'ENERGIA', 'NYSE'),
    ('SLB', 'Schlumberger Limited', 'ENERGIA', 'NYSE'),
    ('EOG', 'EOG Resources Inc.', 'ENERGIA', 'NYSE'),
    ('OXY', 'Occidental Petroleum Corporation', 'ENERGIA', 'NYSE'),
    # Consumo
    ('AMZN', 'Amazon.com Inc.', 'CONSUMO', 'NASDAQ'),
    ('TSLA', 'Tesla Inc.', 'CONSUMO', 'NASDAQ'),
    ('KO', 'The Coca-Cola Company', 'CONSUMO', 'NYSE'),
    ('PG', 'The Procter & Gamble Company', 'CONSUMO', 'NYSE'),
    ('WMT', 'Walmart Inc.', 'CONSUMO', 'NYSE'),
    ('MCD', "McDonald's Corporation", 'CONSUMO', 'NYSE'),
]

# (mercado, fecha, descripcion, cerrado, apertura, cierre)
FERIADOS = [
    ('NYSE', dt.date(2026, 11, 26), 'Día de Acción de Gracias', True, None, None),
    ('NYSE', dt.date(2026, 11, 27), 'Cierre temprano (día después de Acción de Gracias)',
     False, APERTURA, CIERRE_TEMPRANO),
    ('NYSE', dt.date(2026, 12, 25), 'Navidad', True, None, None),
    # NASDAQ comparte el calendario de EE. UU.
    ('NASDAQ', dt.date(2026, 11, 26), 'Día de Acción de Gracias', True, None, None),
    ('NASDAQ', dt.date(2026, 11, 27), 'Cierre temprano (día después de Acción de Gracias)',
     False, APERTURA, CIERRE_TEMPRANO),
    ('NASDAQ', dt.date(2026, 12, 25), 'Navidad', True, None, None),
]


def cargar(apps, schema_editor):
    Mercado = apps.get_model('mercados', 'Mercado')
    HorarioRegular = apps.get_model('mercados', 'HorarioRegular')
    Sector = apps.get_model('mercados', 'Sector')
    Accion = apps.get_model('mercados', 'Accion')
    Feriado = apps.get_model('mercados', 'Feriado')

    for codigo, nombre in MERCADOS:
        mercado, _ = Mercado.objects.update_or_create(
            codigo=codigo,
            defaults={'nombre': nombre, 'pais': 'US', 'zona_horaria': ZONA, 'moneda': 'USD'},
        )
        for dia in DIAS_HABILES:
            HorarioRegular.objects.update_or_create(
                mercado=mercado,
                dia_semana=dia,
                defaults={'apertura': APERTURA, 'cierre': CIERRE},
            )

    for codigo, nombre in SECTORES:
        Sector.objects.update_or_create(codigo=codigo, defaults={'nombre': nombre})

    for ticker, empresa, sector, mercado in ACCIONES:
        Accion.objects.update_or_create(
            ticker=ticker,
            defaults={
                'nombre_empresa': empresa,
                'sector_id': sector,
                'mercado_id': mercado,
                'habilitada': True,
            },
        )

    for mercado, fecha, descripcion, cerrado, apertura, cierre in FERIADOS:
        Feriado.objects.update_or_create(
            mercado_id=mercado,
            fecha=fecha,
            defaults={
                'descripcion': descripcion,
                'cerrado': cerrado,
                'apertura': apertura,
                'cierre': cierre,
            },
        )


def descargar(apps, schema_editor):
    Mercado = apps.get_model('mercados', 'Mercado')
    Sector = apps.get_model('mercados', 'Sector')
    # Borra acciones, horarios, feriados (por cascada) y sectores insertados.
    Mercado.objects.filter(codigo__in=[c for c, _ in MERCADOS]).delete()
    Sector.objects.filter(codigo__in=[c for c, _ in SECTORES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('mercados', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(cargar, descargar),
    ]
