"""Validación de códigos de barras EAN-8 y EAN-13 (los que traen los productos del supermercado)."""
from django.core.exceptions import ValidationError


def digito_control_ean(digitos):
    """Dígito de control de un EAN: pesos 3 y 1 alternados desde la derecha, módulo 10."""
    suma = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(digitos)))
    return (10 - suma % 10) % 10


def validar_ean(codigo):
    """Devuelve el código limpio o lanza ValidationError si no es un EAN-8 o EAN-13 válido."""
    codigo = (codigo or '').strip()
    if not (codigo.isascii() and codigo.isdigit()):
        raise ValidationError('El código de barras solo lleva números, sin letras ni espacios.')
    if len(codigo) not in (8, 13):
        raise ValidationError('El código de barras debe tener 8 dígitos (EAN-8) o 13 dígitos (EAN-13).')
    if digito_control_ean(codigo[:-1]) != int(codigo[-1]):
        raise ValidationError('El código de barras no es válido: revisa que esté bien escrito o escanéalo.')
    return codigo
