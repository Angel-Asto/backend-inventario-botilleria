from django import forms

from usuarios.forms import EstiloBootstrapMixin

from .codigo_barras import validar_ean
from .models import Categoria, Producto

PRECIO_MAXIMO = 1_000_000  # ningún producto de la botillería cuesta más; atrapa un cero de más al digitar


def _sin_espacios_extra(texto):
    return ' '.join(texto.split())


class CategoriaForm(EstiloBootstrapMixin, forms.ModelForm):
    class Meta:
        model = Categoria
        fields = ('nombre', 'es_alcoholica')
        labels = {'es_alcoholica': 'Es alcohólica'}
        help_texts = {'es_alcoholica': 'Pide confirmar la mayoría de edad al vender. Cada cambio queda registrado.'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['es_alcoholica'].widget.attrs['class'] = 'form-check-input'

    def clean_nombre(self):
        """"Cervezas" y "cervezas" son la misma categoría."""
        nombre = _sin_espacios_extra(self.cleaned_data['nombre'])
        nombre = nombre[:1].upper() + nombre[1:]
        if Categoria.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe una categoría con ese nombre.')
        return nombre


class ProductoForm(EstiloBootstrapMixin, forms.ModelForm):
    class Meta:
        model = Producto
        fields = ('categoria', 'codigo_barras', 'nombre', 'precio', 'stock', 'stock_minimo')
        labels = {
            'codigo_barras': 'Código de barras',
            'stock_minimo': 'Stock mínimo (alerta)',
        }
        help_texts = {'codigo_barras': 'EAN-13 (13 dígitos) o EAN-8 (8 dígitos).'}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['precio'].widget.attrs['max'] = PRECIO_MAXIMO
        self.fields['codigo_barras'].widget.attrs.update({'inputmode': 'numeric', 'maxlength': 13})
        if self.instance.pk:
            # Al editar, el stock solo cambia con compras y ventas.
            self.fields['stock'].disabled = True
            self.fields['stock'].help_text = 'El stock cambia con las compras y las ventas.'

    def clean_codigo_barras(self):
        return validar_ean(self.cleaned_data['codigo_barras'])

    def clean_nombre(self):
        nombre = _sin_espacios_extra(self.cleaned_data['nombre'])
        if Producto.objects.filter(nombre__iexact=nombre).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError('Ya existe un producto con ese nombre.')
        return nombre

    def clean_precio(self):
        precio = self.cleaned_data['precio']
        if precio is not None and precio > PRECIO_MAXIMO:
            raise forms.ValidationError(
                'El precio supera el máximo de $1.000.000. Revisa que no tenga ceros de más.')
        return precio
