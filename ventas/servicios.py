from django.db import transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from inventario.models import MovimientoStock
from inventario.servicios import registrar_movimiento
from productos.models import Producto

from .models import CierreCaja, DetalleVenta, Venta


MAX_CANTIDAD_POR_PRODUCTO = 999
MAX_MONTO_RECIBIDO = 10_000_000  # evita aceptar un monto absurdo por un error de digitación


class VentaInvalida(ValueError):
    """La venta no cumple una regla de negocio; el mensaje se muestra al cajero."""


def caja_cerrada(fecha=None):
    return CierreCaja.objects.filter(fecha=fecha or timezone.localdate()).exists()


def registrar_venta(usuario, items, medio_pago, mayor_edad=False, monto_recibido=None):
    """Registra una venta completa o nada (HU-13 a HU-15, HU-17).

    items: diccionario {codigo_barras: cantidad} con cantidades enteras positivas.
    monto_recibido: en efectivo, lo que entregó el cliente; debe alcanzar para el total (se calcula el vuelto).
    Usa siempre el precio guardado en la base de datos, nunca uno enviado por el navegador.
    """
    if caja_cerrada():
        raise VentaInvalida('La caja de hoy ya está cerrada: no se pueden registrar más ventas hoy.')
    if not items:
        raise VentaInvalida('Escanea al menos un producto.')
    if any(n > MAX_CANTIDAD_POR_PRODUCTO for n in items.values()):
        raise VentaInvalida(f'La cantidad máxima por producto es {MAX_CANTIDAD_POR_PRODUCTO}.')
    productos = {p.codigo_barras: p for p in
                 Producto.objects.select_related('categoria').filter(codigo_barras__in=items, activo=True)}
    if len(productos) != len(items):
        raise VentaInvalida('Hay productos que no existen o fueron dados de baja.')
    if medio_pago not in Venta.MedioPago.values:
        raise VentaInvalida('Elige el medio de pago.')
    if any(p.categoria.es_alcoholica for p in productos.values()) and not mayor_edad:
        raise VentaInvalida('Confirma que el cliente es mayor de 18 años para vender alcohol.')
    if medio_pago != Venta.MedioPago.EFECTIVO:
        monto_recibido = None  # con tarjeta no hay vuelto
    elif monto_recibido is not None:
        total_estimado = sum(n * productos[c].precio for c, n in items.items())
        if monto_recibido > MAX_MONTO_RECIBIDO:
            raise VentaInvalida('El monto recibido parece un error de digitación. Revísalo.')
        if monto_recibido < total_estimado:
            raise VentaInvalida(f'El monto recibido no alcanza: faltan ${total_estimado - monto_recibido:,}.'
                                .replace(',', '.'))

    try:
        with transaction.atomic():
            venta = Venta.objects.create(usuario=usuario, medio_pago=medio_pago, monto_recibido=monto_recibido)
            total = 0
            for codigo, n in items.items():
                p = productos[codigo]
                DetalleVenta.objects.create(venta=venta, producto=p, cantidad=n, precio_unitario=p.precio)
                registrar_movimiento(p, MovimientoStock.Tipo.SALIDA, n, f'Venta {venta.pk}', usuario, venta=venta)
                total += n * p.precio
            venta.total = total
            venta.save(update_fields=['total'])
    except ValueError as e:  # stock insuficiente: la transacción se revierte y nada queda a medias
        raise VentaInvalida(str(e)) from e
    return venta


def anular_venta(venta_id, usuario, motivo):
    """Anula la venta y devuelve el stock (HU-16). Devuelve False si ya estaba anulada.

    Solo se anulan ventas del día y antes del cierre de caja: así no cambian los reportes de días ya cerrados.
    Deja registro de quién la anuló, cuándo y por qué.
    """
    motivo = (motivo or '').strip()[:200]
    if not motivo:
        raise VentaInvalida('Indica el motivo de la anulación.')
    with transaction.atomic():
        venta = Venta.objects.select_for_update().get(pk=venta_id)
        if venta.estado == Venta.Estado.ANULADA:
            return False
        if venta.fecha != timezone.localdate():
            raise VentaInvalida('Solo se pueden anular ventas del día. Para una venta anterior, '
                                'corrige el stock con un ajuste.')
        if caja_cerrada(venta.fecha):
            raise VentaInvalida('La caja de hoy ya está cerrada: no se pueden anular ventas.')
        for d in venta.detalles.select_related('producto'):
            registrar_movimiento(d.producto, MovimientoStock.Tipo.ENTRADA, d.cantidad, f'Anulación venta {venta.pk}',
                                 usuario, venta=venta)
        venta.estado = Venta.Estado.ANULADA
        venta.anulada_por, venta.anulada_en, venta.motivo_anulacion = usuario, timezone.now(), motivo
        venta.save(update_fields=['estado', 'anulada_por', 'anulada_en', 'motivo_anulacion'])
    return True


def resumen_del_dia(fecha):
    """Totales de las ventas completadas del día, separados por medio de pago."""
    r = Venta.objects.filter(fecha=fecha, estado=Venta.Estado.COMPLETADA).aggregate(
        efectivo=Sum('total', filter=Q(medio_pago=Venta.MedioPago.EFECTIVO)),
        tarjeta=Sum('total', filter=Q(medio_pago=Venta.MedioPago.TARJETA)),
        cantidad=Count('id'))
    return {'efectivo': r['efectivo'] or 0, 'tarjeta': r['tarjeta'] or 0, 'cantidad': r['cantidad']}


def cerrar_caja(usuario, fondo_inicial, efectivo_contado, observacion=''):
    """Cierra la caja de hoy guardando lo esperado y lo contado. Después no se venden ni anulan ventas de hoy."""
    hoy = timezone.localdate()
    with transaction.atomic():
        if CierreCaja.objects.select_for_update().filter(fecha=hoy).exists():
            raise VentaInvalida('La caja de hoy ya está cerrada.')
        r = resumen_del_dia(hoy)
        return CierreCaja.objects.create(
            fecha=hoy, fondo_inicial=fondo_inicial, ventas_efectivo=r['efectivo'], ventas_tarjeta=r['tarjeta'],
            cantidad_ventas=r['cantidad'], efectivo_contado=efectivo_contado, observacion=observacion,
            cerrada_por=usuario)
