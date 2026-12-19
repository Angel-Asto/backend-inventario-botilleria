from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class CategoriaManager(models.Manager):
    def get_by_natural_key(self, nombre):
        return self.get(nombre=nombre)


class ProductoManager(models.Manager):
    def get_by_natural_key(self, codigo_barras):
        return self.get(codigo_barras=codigo_barras)


class Categoria(models.Model):
    nombre = models.CharField(
        max_length=60, unique=True,
        error_messages={'unique': 'Ya existe una categoría con ese nombre.'},
    )
    es_alcoholica = models.BooleanField(default=False, help_text='Pide confirmar mayoría de edad al vender.')

    objects = CategoriaManager()  # clave natural: fixtures y respaldos usan el nombre, no el id

    class Meta:
        ordering = ['nombre']

    def natural_key(self):
        return (self.nombre,)

    def __str__(self):
        return self.nombre


class Producto(models.Model):
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name='productos')
    codigo_barras = models.CharField(
        max_length=30, unique=True,
        error_messages={'unique': 'Ya existe un producto con ese código de barras.'},
    )
    nombre = models.CharField(max_length=120)
    precio = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    stock = models.PositiveIntegerField(default=0)
    stock_minimo = models.PositiveIntegerField(default=0)
    activo = models.BooleanField(default=True)  # False = dado de baja, no se borra

    objects = ProductoManager()  # clave natural: el código de barras

    # Alerta cuando el stock llega al mínimo (no solo cuando baja de él). Con mínimo 0, alerta al quedar en 0.
    FILTRO_STOCK_BAJO = models.Q(stock__lte=models.F('stock_minimo'))

    class Meta:
        ordering = ['nombre']
        constraints = [
            models.CheckConstraint(condition=models.Q(precio__gte=1), name='producto_precio_positivo'),
        ]

    @property
    def stock_bajo(self):
        return self.stock <= self.stock_minimo

    def natural_key(self):
        return (self.codigo_barras,)
    natural_key.dependencies = ['productos.categoria']

    def __str__(self):
        return self.nombre


class HistorialPrecio(models.Model):
    """Cada cambio de precio: cuánto era, cuánto quedó, quién lo cambió y cuándo."""
    producto = models.ForeignKey(Producto, on_delete=models.CASCADE, related_name='historial_precios')
    precio_anterior = models.PositiveIntegerField()
    precio_nuevo = models.PositiveIntegerField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cambios_de_precio')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-pk']
        verbose_name = 'cambio de precio'
        verbose_name_plural = 'historial de precios'

    def __str__(self):
        return f'{self.producto}: {self.precio_anterior} -> {self.precio_nuevo}'


class CambioCategoria(models.Model):
    """Registro de los cambios en "es alcohólica": de eso depende que la caja pida la mayoría de edad."""
    categoria = models.ForeignKey(Categoria, on_delete=models.CASCADE, related_name='cambios')
    es_alcoholica_antes = models.BooleanField()
    es_alcoholica_despues = models.BooleanField()
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='cambios_de_categoria')
    fecha = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-fecha', '-pk']
        verbose_name = 'cambio de categoría'
        verbose_name_plural = 'cambios de categorías'

    def __str__(self):
        return f'{self.categoria}: alcohólica {self.es_alcoholica_antes} -> {self.es_alcoholica_despues}'
