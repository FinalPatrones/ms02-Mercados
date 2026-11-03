"""Django Admin para cargar mercados, horarios, feriados y acciones sin tocar
código (configuración sobre código, RNF-14). Útil para la demo.
"""
from django.contrib import admin

from .models import Accion, Feriado, HorarioRegular, Mercado, Restriccion, Sector


class HorarioRegularInline(admin.TabularInline):
    model = HorarioRegular
    extra = 0


class FeriadoInline(admin.TabularInline):
    model = Feriado
    extra = 0


@admin.register(Mercado)
class MercadoAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre', 'zona_horaria', 'moneda', 'actualizado')
    search_fields = ('codigo', 'nombre')
    inlines = [HorarioRegularInline, FeriadoInline]


@admin.register(Sector)
class SectorAdmin(admin.ModelAdmin):
    list_display = ('codigo', 'nombre')
    search_fields = ('codigo', 'nombre')


@admin.register(Accion)
class AccionAdmin(admin.ModelAdmin):
    list_display = ('ticker', 'nombre_empresa', 'sector', 'mercado', 'habilitada')
    list_filter = ('mercado', 'sector', 'habilitada')
    search_fields = ('ticker', 'nombre_empresa')
    autocomplete_fields = ('sector', 'mercado')


@admin.register(Feriado)
class FeriadoAdmin(admin.ModelAdmin):
    list_display = ('mercado', 'fecha', 'descripcion', 'cerrado', 'apertura', 'cierre')
    list_filter = ('mercado', 'cerrado')


@admin.register(Restriccion)
class RestriccionAdmin(admin.ModelAdmin):
    list_display = ('mercado', 'alcance', 'ticker', 'tipo', 'desde', 'hasta')
    list_filter = ('mercado', 'alcance', 'tipo')
