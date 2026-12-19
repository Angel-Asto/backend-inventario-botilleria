from django import forms

from usuarios.forms import EstiloBootstrapMixin

MAX_EFECTIVO = 100_000_000


class CierreCajaForm(EstiloBootstrapMixin, forms.Form):
    fondo_inicial = forms.IntegerField(label='Fondo inicial', min_value=0, max_value=MAX_EFECTIVO,
                                       help_text='Efectivo con que se abrió la caja hoy (sencillo para dar vuelto).')
    efectivo_contado = forms.IntegerField(label='Efectivo contado', min_value=0, max_value=MAX_EFECTIVO,
                                          help_text='Lo que hay realmente en la caja al contar los billetes y monedas.')
    observacion = forms.CharField(label='Observación', max_length=200, required=False,
                                  help_text='Obligatoria si el efectivo contado no cuadra con el esperado.')

    def __init__(self, *args, ventas_efectivo=0, **kwargs):
        self.ventas_efectivo = ventas_efectivo
        super().__init__(*args, **kwargs)

    def clean_observacion(self):
        return self.cleaned_data['observacion'].strip()

    def clean(self):
        datos = super().clean()
        fondo, contado = datos.get('fondo_inicial'), datos.get('efectivo_contado')
        if fondo is not None and contado is not None and contado != fondo + self.ventas_efectivo \
                and not datos.get('observacion'):
            self.add_error('observacion', 'El efectivo no cuadra: explica la diferencia antes de cerrar.')
        return datos
