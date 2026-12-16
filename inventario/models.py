from django.conf import settings
from django.db import models


class MovimientoStock(models.Model):
    class Tipo(models.TextChoices):
        ENTRADA = 'entrada', 'Entrada'
        SALIDA = 'salida', 'Salida'

    class TipoAjuste(models.TextChoices):
        ROTURA = 'rotura', 'Rotura'
        VENCIDO = 'vencido', 'Vencido'
        ROBO = 'robo', 'Robo'
        CONTEO = 'conteo', 'Conteo físico'

    # Ajustes que solo pueden restar stock (una rotura nunca suma unidades).
    AJUSTES_DE_SALIDA = (TipoAjuste.ROTURA, TipoAjuste.VENCIDO, TipoAjuste.ROBO)

    producto = models.ForeignKey('productos.Producto', on_delete=models.PROTECT, related_name='movimientos')
    fecha = models.DateTimeField(auto_now_add=True)
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    cantidad = models.PositiveIntegerField()
    motivo = models.CharField(max_length=200)
    # Quién hizo el cambio (auditoría). Vacío en movimientos anteriores a este campo.
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name='movimientos_stock')
    # Origen del movimiento: como mucho uno de los tres queda lleno (o ninguno, por ejemplo el stock inicial).
    venta = models.ForeignKey('ventas.Venta', on_delete=models.PROTECT, null=True, blank=True,
                              related_name='movimientos')
    compra = models.ForeignKey('compras.Compra', on_delete=models.PROTECT, null=True, blank=True,
                               related_name='movimientos')
    tipo_ajuste = models.CharField('tipo de ajuste', max_length=10, choices=TipoAjuste.choices, blank=True)

    class Meta:
        ordering = ['-fecha', '-pk']
        indexes = [  # historial ordenado por fecha y kardex de cada producto
            models.Index(fields=['-fecha'], name='movimiento_fecha_idx'),
            models.Index(fields=['producto', '-fecha'], name='movimiento_producto_fecha_idx'),
            models.Index(fields=['tipo_ajuste', '-fecha'], name='movimiento_ajuste_fecha_idx'),
        ]
        constraints = [
            models.CheckConstraint(condition=models.Q(cantidad__gte=1), name='movimiento_cantidad_positiva'),
            models.CheckConstraint(
                condition=(models.Q(venta__isnull=True) | models.Q(compra__isnull=True))
                & (models.Q(tipo_ajuste='') | (models.Q(venta__isnull=True) & models.Q(compra__isnull=True))),
                name='movimiento_un_solo_origen'),
        ]

    def __str__(self):
        return f'{self.get_tipo_display()} {self.cantidad} - {self.producto}'
