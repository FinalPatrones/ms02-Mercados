"""Rutas de la API de ms02.

Se montan en la raíz del servicio. inf01 (Nginx) antepone /api:
  /api/mercados            -> /mercados
  /api/mercados/{codigo}   -> /mercados/{codigo}
  /api/acciones/{ticker}   -> /acciones/{ticker}
"""
from django.urls import path

from .views import AccionViewSet, MercadoViewSet

mercados_lista = MercadoViewSet.as_view({'get': 'list'})
mercado_detalle = MercadoViewSet.as_view({'get': 'retrieve'})
mercado_estado = MercadoViewSet.as_view({'get': 'estado'})
mercado_calendario = MercadoViewSet.as_view({'get': 'calendario'})
mercado_acciones = MercadoViewSet.as_view({'get': 'acciones'})
accion_detalle = AccionViewSet.as_view({'get': 'retrieve'})

urlpatterns = [
    path('mercados', mercados_lista),
    path('mercados/<str:codigo>', mercado_detalle),
    path('mercados/<str:codigo>/estado', mercado_estado),
    path('mercados/<str:codigo>/calendario', mercado_calendario),
    path('mercados/<str:codigo>/acciones', mercado_acciones),
    path('acciones/<str:ticker>', accion_detalle),
]
