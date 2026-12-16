from django.db import transaction
from django.utils import timezone

from inventario.models import MovimientoStock
from inventario.servicios import registrar_movimiento

from .models import Compra


class CompraInvalida(ValueError):
    """La operación no cumple una regla de negocio; el mensaje se muestra al administrador."""


def registrar_compra(compra, formset, usuario):
    """Guarda la compra con sus líneas y suma cada cantidad al stock, todo o nada."""
    with transaction.atomic():
        compra.registrada_por = usuario
        compra.save()
        formset.instance = compra
        for d in formset.save():
            registrar_movimiento(d.producto, MovimientoStock.Tipo.ENTRADA, d.cantidad, f'Compra {compra.pk}',
                                 usuario, compra=compra)
    return compra


def anular_compra(compra_id, usuario, motivo):
    """Anula la compra y resta del stock lo que había sumado. Devuelve False si ya estaba anulada.

    Si parte de lo comprado ya se vendió y no alcanza el stock, no anula nada: hay que corregir con un ajuste.
    """
    motivo = (motivo or '').strip()[:200]
    if not motivo:
        raise CompraInvalida('Indica el motivo de la anulación.')
    try:
        with transaction.atomic():
            compra = Compra.objects.select_for_update().get(pk=compra_id)
            if compra.anulada:
                return False
            for d in compra.detalles.select_related('producto'):
                registrar_movimiento(d.producto, MovimientoStock.Tipo.SALIDA, d.cantidad,
                                     f'Anulación compra {compra.pk}', usuario, compra=compra)
            compra.estado = Compra.Estado.ANULADA
            compra.anulada_por, compra.anulada_en, compra.motivo_anulacion = usuario, timezone.now(), motivo
            compra.save(update_fields=['estado', 'anulada_por', 'anulada_en', 'motivo_anulacion'])
    except ValueError as e:  # stock insuficiente: la transacción se revierte completa
        raise CompraInvalida(f'No se puede anular: {e} Parte de esta compra ya se vendió.') from e
    return True
