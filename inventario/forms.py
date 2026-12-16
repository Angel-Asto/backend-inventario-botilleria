from django import forms

from productos.models import Producto
from usuarios.forms import EstiloBootstrapMixin

from .models import MovimientoStock


class AjusteStockForm(EstiloBootstrapMixin, forms.Form):
    """Ajuste manual: roturas, vencidos, robos o diferencias del conteo físico."""

    producto = forms.ModelChoiceField(queryset=Producto.objects.filter(activo=True).order_by('nombre'))
    tipo_ajuste = forms.ChoiceField(label='Tipo de ajuste', choices=[('', 'Selecciona…')] + MovimientoStock.TipoAjuste.choices)
    tipo = forms.ChoiceField(label='Efecto en el stock', choices=[
        (MovimientoStock.Tipo.SALIDA, 'Salida (resta del stock)'),
        (MovimientoStock.Tipo.ENTRADA, 'Entrada (suma al stock, solo conteo físico)'),
    ])
    cantidad = forms.IntegerField(min_value=1, max_value=9999)
    detalle = forms.CharField(required=False, max_length=150,
                              help_text='Opcional. Ej.: "Se cayó una caja en bodega".')

    def clean_detalle(self):
        return self.cleaned_data['detalle'].strip()

    def clean(self):
        datos = super().clean()
        if datos.get('tipo_ajuste') in MovimientoStock.AJUSTES_DE_SALIDA and datos.get('tipo') == MovimientoStock.Tipo.ENTRADA:
            self.add_error('tipo', 'Una rotura, un vencido o un robo solo restan stock. Para sumar usa "Conteo físico".')
        return datos

    def motivo(self):
        """Texto que queda en el historial, por ejemplo "Ajuste: Rotura - Se cayó una caja"."""
        d = self.cleaned_data
        texto = f"Ajuste: {MovimientoStock.TipoAjuste(d['tipo_ajuste']).label}"
        return f"{texto} - {d['detalle']}" if d['detalle'] else texto
