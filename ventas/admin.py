from django.contrib import admin

from inventario.admin import SoloLecturaAdmin, SoloLecturaInline

from .models import CierreCaja, DetalleVenta, Venta


class DetalleVentaInline(SoloLecturaInline):
    model = DetalleVenta


@admin.register(Venta)
class VentaAdmin(SoloLecturaAdmin):  # las ventas y anulaciones se hacen en la caja para mover el stock
    list_display = ('pk', 'fecha', 'usuario', 'medio_pago', 'total', 'monto_recibido', 'estado')
    list_filter = ('estado', 'medio_pago')
    inlines = [DetalleVentaInline]


@admin.register(CierreCaja)
class CierreCajaAdmin(SoloLecturaAdmin):  # los cierres se hacen desde la aplicación
    list_display = ('fecha', 'fondo_inicial', 'ventas_efectivo', 'efectivo_contado', 'cerrada_por')
