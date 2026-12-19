from django.test import TestCase
from django.urls import reverse

from usuarios.models import Usuario

from .models import Categoria, Producto

CLAVE = 'Clave-segura-123'


class ProductoTests(TestCase):
    def setUp(self):
        self.admin = Usuario.objects.create_user('admin1', password=CLAVE, rol='admin')
        self.trab = Usuario.objects.create_user('trab1', password=CLAVE, rol='trabajador')
        self.cat = Categoria.objects.create(nombre='Cervezas')
        self.prod = Producto.objects.create(
            categoria=self.cat, codigo_barras='7801234567894', nombre='Cerveza Cristal 470cc',
            precio=1490, stock=48, stock_minimo=12,
        )

    def datos(self, **extra):
        d = {'categoria': self.cat.pk, 'codigo_barras': '7809876543214', 'nombre': 'Cerveza Escudo',
                'precio': 1590, 'stock': 10, 'stock_minimo': 5}
        d.update(extra)
        return d

    def test_trabajador_puede_ver_pero_no_crear(self):
        self.client.login(username='trab1', password=CLAVE)
        self.assertEqual(self.client.get(reverse('productos:lista')).status_code, 200)
        self.assertEqual(self.client.get(reverse('productos:crear')).status_code, 403)

    def test_formulario_producto_ofrece_escaner_con_camara(self):
        self.client.login(username='admin1', password=CLAVE)
        r = self.client.get(reverse('productos:crear'))
        self.assertContains(r, 'html5-qrcode@2.3.8')
        self.assertContains(r, 'EscanerCamara.conectar')
        # El formulario de categoría usa la misma plantilla pero no tiene código de barras.
        self.assertNotContains(self.client.get(reverse('productos:categoria_crear')), 'html5-qrcode')

    def test_admin_crea_producto(self):
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:crear'), self.datos())
        self.assertTrue(Producto.objects.filter(codigo_barras='7809876543214').exists())

    def test_stock_inicial_queda_como_movimiento(self):
        from inventario.models import MovimientoStock
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:crear'), self.datos(stock=10))
        p = Producto.objects.get(codigo_barras='7809876543214')
        self.assertEqual(p.stock, 10)
        m = MovimientoStock.objects.get(producto=p)
        self.assertEqual((m.tipo, m.cantidad, m.motivo), ('entrada', 10, 'Stock inicial'))

    def test_producto_sin_stock_inicial_no_deja_movimiento(self):
        from inventario.models import MovimientoStock
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:crear'), self.datos(stock=0))
        self.assertFalse(MovimientoStock.objects.exists())

    def test_codigo_de_barras_no_se_repite(self):
        self.client.login(username='admin1', password=CLAVE)
        r = self.client.post(reverse('productos:crear'), self.datos(codigo_barras='7801234567894', nombre='Otra'))
        self.assertContains(r, 'Ya existe un producto con ese código')
        self.assertEqual(Producto.objects.count(), 1)

    def test_precio_debe_ser_mayor_a_cero(self):
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:crear'), self.datos(precio=0))
        self.assertEqual(Producto.objects.count(), 1)

    def test_busqueda_por_codigo_y_por_nombre(self):
        self.client.login(username='admin1', password=CLAVE)
        r = self.client.get(reverse('productos:lista'), {'q': '78012345'})
        self.assertContains(r, 'Cerveza Cristal')
        r = self.client.get(reverse('productos:lista'), {'q': 'inexistente'})
        self.assertNotContains(r, 'Cerveza Cristal')

    def test_baja_no_borra_el_producto(self):
        Producto.objects.filter(pk=self.prod.pk).update(stock=0)
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:baja', args=[self.prod.pk]))
        self.prod.refresh_from_db()
        self.assertFalse(self.prod.activo)

    def test_editar_no_cambia_el_stock(self):
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:editar', args=[self.prod.pk]),
        self.datos(codigo_barras='7801234567894', nombre='Cristal 470', stock=1))
        self.prod.refresh_from_db()
        self.assertEqual(self.prod.stock, 48)

    def test_no_se_elimina_categoria_con_productos(self):
        self.client.login(username='admin1', password=CLAVE)
        self.client.post(reverse('productos:categoria_eliminar', args=[self.cat.pk]))
        self.assertTrue(Categoria.objects.filter(pk=self.cat.pk).exists())

class ReglasEnBaseDeDatosTests(TestCase):
    """Las reglas se cumplen aunque los datos no vengan del formulario (admin, scripts, fixtures)."""

    def test_precio_cero_y_cantidades_cero_se_rechazan_en_la_bd(self):
        from django.db import IntegrityError, transaction
        from inventario.models import MovimientoStock
        cat = Categoria.objects.create(nombre='X')
        with self.assertRaises(IntegrityError), transaction.atomic():
            Producto.objects.create(categoria=cat, codigo_barras='0', nombre='Gratis', precio=0)
        p = Producto.objects.create(categoria=cat, codigo_barras='1', nombre='Uno', precio=100)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MovimientoStock.objects.create(producto=p, tipo='entrada', cantidad=0, motivo='x')


class FormatoPesosTests(TestCase):
    def test_formato_chileno(self):
        from productos.templatetags.formato import pesos
        self.assertEqual(pesos(1990), '$1.990')
        self.assertEqual(pesos(1234567), '$1.234.567')
        self.assertEqual(pesos(0), '$0')
        self.assertEqual(pesos('texto'), 'texto')


class FixtureCatalogoTests(TestCase):
    def test_catalogo_se_carga_dos_veces_sin_duplicar(self):
        from django.core.management import call_command
        call_command('loaddata', 'catalogo', verbosity=0)
        call_command('loaddata', 'catalogo', verbosity=0)
        self.assertEqual(Categoria.objects.count(), 5)
        self.assertEqual(Producto.objects.count(), 12)
        self.assertTrue(Categoria.objects.get(nombre='Vinos').es_alcoholica)
        self.assertFalse(Producto.objects.filter(stock__gt=0).exists())  # el stock entra con movimientos

    def test_codigos_de_barras_son_ean13_validos(self):
        import json
        from pathlib import Path
        datos = json.loads((Path(__file__).parent / 'fixtures' / 'catalogo.json').read_text(encoding='utf-8'))
        for d in (x for x in datos if x['model'] == 'productos.producto'):
            c = d['fields']['codigo_barras']
            suma = sum(int(n) * (3 if i % 2 else 1) for i, n in enumerate(c[:12]))
            self.assertEqual((10 - suma % 10) % 10, int(c[12]), c)


class ReglasDeProductoTests(TestCase):
    """Código EAN, nombre y precio; baja con stock; historial de precios; categorías."""

    def setUp(self):
        self.admin = Usuario.objects.create_user('admin2', password=CLAVE, rol='admin')
        self.client.login(username='admin2', password=CLAVE)
        self.cat = Categoria.objects.create(nombre='Cervezas', es_alcoholica=True)
        self.prod = Producto.objects.create(categoria=self.cat, codigo_barras='7801234567894',
                                            nombre='Cerveza Escudo 1L', precio=1500, stock=24)

    def crear(self, **extra):
        d = {'categoria': self.cat.pk, 'codigo_barras': '7809876543214', 'nombre': 'Cerveza Cristal 1L',
             'precio': 1500, 'stock': 0, 'stock_minimo': 0}
        d.update(extra)
        return self.client.post(reverse('productos:crear'), d)

    def test_codigo_debe_ser_ean8_o_ean13_valido(self):
        self.assertContains(self.crear(codigo_barras='abc 12'), 'solo lleva números')
        self.assertContains(self.crear(codigo_barras='12345'), '8 dígitos (EAN-8) o 13 dígitos')
        self.assertContains(self.crear(codigo_barras='7809876543215'), 'no es válido')
        self.assertEqual(Producto.objects.count(), 1)
        self.crear(codigo_barras='78012349')  # EAN-8 válido
        self.assertTrue(Producto.objects.filter(codigo_barras='78012349').exists())

    def test_digito_de_control(self):
        from .codigo_barras import validar_ean
        for codigo in ('7800000000016', '7801234567894', '78012349', ' 7809876543214 '):
            self.assertEqual(validar_ean(codigo), codigo.strip())

    def test_nombre_repetido_se_rechaza_sin_importar_mayusculas_ni_espacios(self):
        r = self.crear(nombre='  cerveza   ESCUDO 1l ')
        self.assertContains(r, 'Ya existe un producto con ese nombre.')
        self.assertEqual(Producto.objects.count(), 1)

    def test_precio_sobre_el_maximo_se_rechaza(self):
        self.assertContains(self.crear(precio=1_500_000), 'Revisa que no tenga ceros de más')
        self.assertEqual(Producto.objects.count(), 1)

    def test_no_se_da_de_baja_un_producto_con_stock(self):
        r = self.client.post(reverse('productos:baja', args=[self.prod.pk]), follow=True)
        self.assertContains(r, 'todavía tiene 24 unidades')
        self.prod.refresh_from_db()
        self.assertTrue(self.prod.activo)

    def test_cambio_de_precio_queda_en_el_historial(self):
        url = reverse('productos:editar', args=[self.prod.pk])
        datos = {'categoria': self.cat.pk, 'codigo_barras': self.prod.codigo_barras, 'nombre': self.prod.nombre,
                 'precio': 1700, 'stock_minimo': 0}
        self.client.post(url, datos)
        self.client.post(url, dict(datos, stock_minimo=3))  # sin cambio de precio: no se registra
        h = self.prod.historial_precios.get()
        self.assertEqual((h.precio_anterior, h.precio_nuevo, h.usuario), (1500, 1700, self.admin))
        self.assertContains(self.client.get(url), 'Historial de precios')

    def test_categoria_repetida_con_otras_mayusculas_se_rechaza(self):
        r = self.client.post(reverse('productos:categoria_crear'), {'nombre': ' cervezas '})
        self.assertContains(r, 'Ya existe una categoría con ese nombre.')
        self.client.post(reverse('productos:categoria_crear'), {'nombre': 'jugos'})
        self.assertTrue(Categoria.objects.filter(nombre='Jugos').exists())

    def test_cambio_de_alcoholica_queda_registrado(self):
        url = reverse('productos:categoria_editar', args=[self.cat.pk])
        self.client.post(url, {'nombre': 'Cervezas'})  # desmarca "es alcohólica"
        self.client.post(url, {'nombre': 'Cervezas Artesanales'})  # sin cambio en alcohólica: no se registra
        c = self.cat.cambios.get()
        self.assertEqual((c.es_alcoholica_antes, c.es_alcoholica_despues, c.usuario), (True, False, self.admin))
        self.assertContains(self.client.get(reverse('productos:categoria_lista')), 'Dejó de ser alcohólica')
