from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone


class Proveedor(models.Model):
    nombre = models.CharField(max_length=120)
    # RUT normalizado como 12345678-K. Vacío solo en proveedores creados antes de este campo.
    rut = models.CharField('RUT', max_length=12, unique=True, null=True, blank=True,
                           error_messages={'unique': 'Ya existe un proveedor con ese RUT.'})
    contacto = models.CharField('teléfono o contacto', max_length=120)
    # EmailField valida el formato (usuario@dominio.cl) en el formulario. Opcional para los proveedores ya creados.
    correo = models.EmailField('correo', blank=True)

    class Meta:
        ordering = ['nombre']
        verbose_name_plural = 'proveedores'

    def __str__(self):
        return self.nombre


class Compra(models.Model):
    class TipoDocumento(models.TextChoices):
        FACTURA = 'factura', 'Factura'
        BOLETA = 'boleta', 'Boleta'

    class Estado(models.TextChoices):
        VIGENTE = 'vigente', 'Vigente'
        ANULADA = 'anulada', 'Anulada'

    proveedor = models.ForeignKey(Proveedor, on_delete=models.PROTECT, related_name='compras')
    fecha = models.DateField(default=timezone.localdate)
    # Documento del proveedor. Vacío solo en compras registradas antes de estos campos.
    tipo_documento = models.CharField('tipo de documento', max_length=10, choices=TipoDocumento.choices, blank=True)
    numero_documento = models.CharField('N° de documento', max_length=30, blank=True)
    # Quién la registró (auditoría). Vacío en compras anteriores a este campo.
    registrada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                       related_name='compras_registradas', editable=False)
    estado = models.CharField(max_length=10, choices=Estado.choices, default=Estado.VIGENTE, editable=False)
    # Auditoría de la anulación: quién, cuándo y por qué.
    anulada_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name='compras_anuladas', editable=False)
    anulada_en = models.DateTimeField(null=True, blank=True, editable=False)
    motivo_anulacion = models.CharField(max_length=200, blank=True, editable=False)

    class Meta:
        ordering = ['-fecha', '-pk']

    @property
    def total_unidades(self):
        return sum(d.cantidad for d in self.detalles.all())

    @property
    def total(self):
        """Monto pagado al proveedor. None si alguna línea es anterior al registro del costo."""
        subtotales = [d.subtotal for d in self.detalles.all()]
        return None if None in subtotales else sum(subtotales)

    @property
    def anulada(self):
        return self.estado == self.Estado.ANULADA

    def __str__(self):
        return f'Compra {self.pk} - {self.proveedor}'


class DetalleCompra(models.Model):
    compra = models.ForeignKey(Compra, on_delete=models.CASCADE, related_name='detalles')
    producto = models.ForeignKey('productos.Producto', on_delete=models.PROTECT, related_name='detalles_compra')
    cantidad = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    # Costo por unidad pagado al proveedor. Vacío solo en compras anteriores a este campo.
    costo_unitario = models.PositiveIntegerField('costo unitario', null=True, validators=[MinValueValidator(1)])
    # Opcional: no todos los productos vencen (por ejemplo, destilados).
    fecha_vencimiento = models.DateField('vence el', null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(cantidad__gte=1), name='detallecompra_cantidad_positiva'),
            models.CheckConstraint(condition=models.Q(costo_unitario__isnull=True) | models.Q(costo_unitario__gte=1),
                                   name='detallecompra_costo_positivo'),
        ]
        indexes = [models.Index(fields=['fecha_vencimiento'], name='detallecompra_vence_idx')]

    @property
    def subtotal(self):
        return None if self.costo_unitario is None else self.cantidad * self.costo_unitario

    def __str__(self):
        return f'{self.cantidad} x {self.producto}'
