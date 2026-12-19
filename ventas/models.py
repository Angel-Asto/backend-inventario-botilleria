from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Venta(models.Model):
    class MedioPago(models.TextChoices):
        EFECTIVO = 'efectivo', 'Efectivo'
        TARJETA = 'tarjeta', 'Tarjeta'

    class Estado(models.TextChoices):
        COMPLETADA = 'completada', 'Completada'
        ANULADA = 'anulada', 'Anulada'

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ventas')
    fecha = models.DateField(default=timezone.localdate)
    creada_en = models.DateTimeField(default=timezone.now, editable=False)  # hora exacta (cierre de caja, reportes)
    medio_pago = models.CharField(max_length=20, choices=MedioPago.choices)
    total = models.PositiveIntegerField(default=0)
    # Pago en efectivo: cuánto entregó el cliente. Vacío con tarjeta y en ventas anteriores a este campo.
    monto_recibido = models.PositiveIntegerField('monto recibido', null=True, blank=True)
    estado = models.CharField(max_length=20, choices=Estado.choices, default=Estado.COMPLETADA)
    # Auditoría de la anulación: quién, cuándo y por qué.
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='ventas_anuladas', editable=False)
    anulada_en = models.DateTimeField(null=True, blank=True, editable=False)
    motivo_anulacion = models.CharField(max_length=200, blank=True, editable=False)

    class Meta:
        ordering = ['-fecha', '-pk']
        indexes = [  # listados, reportes por período, ventas de cada vendedor y por estado
            models.Index(fields=['fecha'], name='venta_fecha_idx'),
            models.Index(fields=['usuario', 'fecha'], name='venta_usuario_fecha_idx'),
            models.Index(fields=['estado', 'fecha'], name='venta_estado_fecha_idx'),
        ]

    @property
    def vuelto(self):
        return None if self.monto_recibido is None else self.monto_recibido - self.total

    def __str__(self):
        return f'Venta {self.pk}'


class DetalleVenta(models.Model):
    venta = models.ForeignKey(Venta, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey('productos.Producto', on_delete=models.PROTECT, related_name='detalles_venta')
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    precio_unitario = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(cantidad__gte=1), name='detalleventa_cantidad_positiva'),
        ]

    @property
    def subtotal(self):
        return self.cantidad * self.precio_unitario

    def __str__(self):
        return f'{self.cantidad} x {self.producto}'


class CierreCaja(models.Model):
    """Cierre del día: cuánto efectivo debería haber en la caja y cuánto se contó realmente."""
    fecha = models.DateField(unique=True, error_messages={'unique': 'La caja de ese día ya está cerrada.'})
    fondo_inicial = models.PositiveIntegerField('fondo inicial', help_text='Efectivo con que se abrió la caja.')
    ventas_efectivo = models.PositiveIntegerField('ventas en efectivo')
    ventas_tarjeta = models.PositiveIntegerField('ventas con tarjeta')
    cantidad_ventas = models.PositiveIntegerField('cantidad de ventas')
    efectivo_contado = models.PositiveIntegerField('efectivo contado')
    observacion = models.CharField('observación', max_length=200, blank=True)
    cerrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cierres_caja')
    cerrada_en = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ['-fecha']
        verbose_name = 'cierre de caja'
        verbose_name_plural = 'cierres de caja'

    @property
    def efectivo_esperado(self):
        return self.fondo_inicial + self.ventas_efectivo

    @property
    def diferencia(self):
        """Positiva si sobra dinero, negativa si falta."""
        return self.efectivo_contado - self.efectivo_esperado

    def __str__(self):
        return f'Cierre {self.fecha:%d/%m/%Y}'
