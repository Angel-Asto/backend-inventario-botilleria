"""RUT chileno: limpieza, dígito verificador (módulo 11) y formato."""
import re

from django.core.exceptions import ValidationError


def digito_verificador(cuerpo):
    """Calcula el dígito verificador de la parte numérica del RUT."""
    suma, factor = 0, 2
    for d in reversed(str(cuerpo)):
        suma += int(d) * factor
        factor = 2 if factor == 7 else factor + 1
    resto = 11 - suma % 11
    return {11: '0', 10: 'K'}.get(resto, str(resto))


def normalizar_rut(valor):
    """Devuelve el RUT como 12345678-K o lanza ValidationError.

    Acepta puntos, guion y k minúscula: '12.345.678-5', '123456785' o '12345678-5'.
    """
    limpio = re.sub(r'[.\-\s]', '', (valor or '')).upper()
    if not re.fullmatch(r'\d{7,8}[\dK]', limpio):
        raise ValidationError('Ingresa un RUT válido, por ejemplo 76.123.456-7.')
    cuerpo, dv = limpio[:-1], limpio[-1]
    if digito_verificador(cuerpo) != dv:
        raise ValidationError('El dígito verificador del RUT no es correcto.')
    return f'{int(cuerpo)}-{dv}'
