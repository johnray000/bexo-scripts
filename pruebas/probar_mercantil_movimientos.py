#!/usr/bin/env python3
"""Prueba sin teléfono mercantil_movimientos.py: leer la lista de movimientos, ~/.mercantil_pagados, el texto del
aviso y el comando "cotejar-mercantil" de escuchar_ntfy.py. Datos inventados.

  python3 pruebas/probar_mercantil_movimientos.py
"""
import os
import sys
import tempfile
from datetime import datetime, timedelta
from types import SimpleNamespace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, 'telefono'))
import binance_orden as b  # noqa: E402
import mercantil_pago as mp  # noqa: E402
import mercantil_movimientos as mm  # noqa: E402

N = b.N
bien = n = 0


def ver(nombre, ok, detalle=''):
    global bien, n
    n += 1
    bien += 1 if ok else 0
    print(('BIEN ' if ok else 'MAL  ') + nombre + (' · ' + str(detalle) if detalle else ''))


def nodo(t, x, y):
    return N(t, x, y, 'TextView', '', False, None)


HOY = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)


def pesos(v):
    return ('-' if v < 0 else '') + mp.fmt(abs(v))


class Falso:
    """Mercantil inventado con la forma de la grabación del 21/12: tarjeta fija arriba y la lista corriéndose abajo
    (y 1150 a 2050, 200 por movimiento). tope: cuánto corre de verdad cada deslizada."""
    b = property(lambda self: self)

    def __init__(self, cuentas, tope=500, saltea=0):
        self.cuentas, self.tope, self.saltea = cuentas, tope, saltea
        self.cta, self.corrido, self.avisos, self.toques = None, 0, [], []

    def adb(self, *a):
        assert a[:3] == ('shell', 'input', 'swipe'), a
        largo = len(self.cuentas[self.cta][1]) * 200
        self.corrido = min(self.corrido + self.tope + self.saltea, max(0, largo - 850))

    def pantalla(self):
        if not self.cta:
            ns = [nodo('Resumen financiero', 464, 192), nodo('Cuentas', 579, 769)]
            for i, (c, (saldo, _)) in enumerate(self.cuentas.items()):
                ns += [nodo('Cuenta Corriente ' + c, 247, 1044 + i * 183), nodo(mp.fmt(saldo), 714, 1044 + i * 183)]
            return ns + [nodo('Cuenta de Ahorro *9999', 247, 1410), nodo('0,01', 714, 1410)]
        ns = [nodo('Detalle de tu cuenta', 540, 192), nodo('Cta. Corriente ' + self.cta, 447, 363),
              nodo('2.582,50', 845, 705), nodo('Total', 862, 940), nodo('2.582,50', 862, 985)]
        for i, (d, desc, v) in enumerate(self.cuentas[self.cta][1]):
            for t, y in ((desc, 1187), ((HOY - timedelta(days=d)).strftime('%d/%m/%Y'), 1240), (pesos(v), 1303)):
                y += i * 200 - self.corrido
                if 1150 < y < 2030:
                    ns.append(nodo(t, 540, y))
        return ns + [nodo('Resumen', 114, 2227), nodo('Transferencias', 341, 2228)]

    def tocar(self, x, y):
        self.toques.append((x, y))
        if not self.cta:
            self.cta, self.corrido = list(self.cuentas)[round((y - 1044) / 183)], 0

    def atras(self):
        assert self.cta, 'Atrás en el Resumen: se saldría de la app'
        self.cta = None

    def avisar(self, *a):
        self.avisos.append(a)

    def esperar(self, s):
        pass

    def guardar(self, nombre):
        return nombre


COM, PM, INT, CCE = ('Comision pago movil interbancario', 'Pago movil interbancario', 'Transferencia de fondos via internet',
                     'Credito inmediato camara de compensacion')
# Con repetidos idénticos el mismo día (dos pagos iguales con su comisión), que no se pueden perder ni duplicar
A = [(0, COM, -39.0), (0, PM, -13000.0), (0, COM, -39.0), (0, PM, -13000.0), (0, COM, -39.0), (0, CCE, 69900.0),
     (0, INT, -96100.0), (1, COM, -51.3), (1, PM, -17100.0), (1, COM, -51.3), (1, PM, -17100.0), (2, CCE, 5000.0),
     (3, CCE, 5000.0), (3, CCE, 5000.0), (6, PM, -200.0), (9, PM, -300.0), (9, PM, -300.0), (9, PM, -300.0), (9, PM, -300.0)]
B = [(0, 'Comision por transferencia de fondos', -284.4), (0, CCE, -94800.0), (0, INT, 96100.0)]
mp.entrar = lambda: mp.T.pantalla()


mm.MARCA = os.path.join(tempfile.mkdtemp(), 'marca.json')


def leer(cuentas, dias=7, **k):
    mp.T = Falso(cuentas, **k)
    return mm.recorrer(dias)


def plano(filas, c):
    return [((HOY - f['f']).days, f['desc'], f['monto']) for f in filas if f['cuenta'] == c]


for tope in (500, 430, 300, 560):
    filas, saldos, desde, avisos, _ = leer({'*1111': (76473.75, A), '*2222': (2582.5, B)}, tope=tope)
    ver('las dos cuentas completas, con repetidos (corre %d)' % tope, plano(filas, '*1111') == A[:15] and plano(filas, '*2222') == B,
        '%d y %d' % (len(plano(filas, '*1111')), len(plano(filas, '*2222'))))
ver('solo toca las dos cuentas', len(mp.T.toques) == 2, mp.T.toques)
ver('saldos', saldos == {'*1111': 76473.75, '*2222': 2582.5}, saldos)
ver('avisa que en la segunda la lista no llega a 7 días', len(avisos) == 1 and '*2222' in avisos[0], avisos)
filas, _, _, avisos, _ = leer({'*1111': (1.0, [])})
ver('cuenta sin movimientos', filas == [] and 'no muestra' in avisos[0], avisos)
try:
    leer({'*1111': (1.0, A)}, saltea=700)
    ver('si se saltea movimientos se frena', False)
except mp.Frenado as e:
    ver('si se saltea movimientos se frena', True, e)
# La marca: la segunda vez lee solo hasta el día del último movimiento anotado de cada cuenta
dia = lambda n: HOY - timedelta(days=n)  # noqa: E731
V = [m for m in A if m[0] >= 2]                                        # la primera lectura fue hace 2 días
filas, _, desde, _, cortadas = leer({'*1111': (1.0, V), '*2222': (1.0, [])}, None)
ver('primera vez: 7 días', plano(filas, '*1111') == [m for m in V if m[0] <= 7] and desde == dia(7) and not cortadas)
mm.guardar_marca(filas)
ver('queda marcado el último de cada cuenta', mm.leer_marca() == {'*1111': dia(2)}, mm.leer_marca())
filas, _, desde, _, _ = leer({'*1111': (1.0, A), '*2222': (1.0, B)}, None)
ver('segunda vez: hasta el día marcado, y 7 días en la cuenta sin marca', plano(filas, '*1111') == [m for m in A if m[0] <= 2]
    and plano(filas, '*2222') == B and desde == dia(7), len(filas))
mm.guardar_marca(filas, ['*1111'])
ver('una lectura cortada no mueve la marca', mm.leer_marca() == {'*1111': dia(2), '*2222': dia(0)}, mm.leer_marca())
mm.guardar_marca([])
ver('sin movimientos nuevos, la marca queda', mm.leer_marca() == {'*1111': dia(2), '*2222': dia(0)})
ver('--dias relee aunque haya marca', len(plano(leer({'*1111': (1.0, A)}, 7)[0], '*1111')) == 15)
mm.guardar_marca([{'cuenta': '*3333', 'f': dia(9)}])
filas, _, desde, _, _ = leer({'*3333': (1.0, A)}, None)
ver('si pasaron más de 7 días, lee y resume desde la marca (sin huecos)', plano(filas, '*3333') == A and desde == dia(9))
with open(mm.MARCA, 'w') as fh:
    fh.write('roto')
ver('marca rota: arranca de nuevo', mm.leer_marca() == {})
ver('montos', mm.monto_de('-1.500,50') == -1500.5 and mm.monto_de('69.900,00') == 69900 and mm.monto_de('21/12/2026') is None)

with tempfile.TemporaryDirectory() as d:
    ruta = os.path.join(d, 'pagados')
    mp.marcar_pagado('MOV-9', '77', ruta, 5000)
    with open(ruta, 'a') as fh:
        fh.write('MOV-1 000123456 18/12 11:30\nMOV-2 - 18/12 12:00\nMOV-3#2 555666 19/12 09:00 1200.50\nMOV-0 1 01/06 10:00\n')
    ver('ya_pagado sigue andando con el monto', mp.ya_pagado('MOV-9', ruta) and not mp.ya_pagado('MOV-8', ruta))
    p = mm.leer_pagados(ruta, datetime(2026, 12, 21, 18, 0))
    q = {x['mov']: x for x in p}
    ver('pagados con y sin monto, sin los viejos', q['MOV-3#2']['monto'] == 1200.5 and q['MOV-1']['monto'] == 0 and 'MOV-2' in q
        and 'MOV-0' not in q and q['MOV-1']['f'] == '18/12/2026 11:30', p)
    p = mm.leer_pagados(ruta, datetime(2027, 1, 3, 10, 0))
    ver('en enero, lo de diciembre es del año pasado', [x for x in p if x['mov'] == 'MOV-1'][0]['f'].startswith('18/12/2026'))
ver('sin archivo de pagados', mm.leer_pagados('/no/existe') == [])

r = {'desde': '16/12', 'nSinExplicar': 0, 'huecos': [],
     'hoy': {'inicio': 4844, 'entro': 62400, 'nVentas': 2, 'ventas': 62400, 'salio': 16135, 'remesas': 16100, 'compras': 0, 'comisiones': 35,
             'fin': 51109, 'sinExplicar': 0}}
t = mm.resumen_txt(r)
ver('aviso de hoy', 'arrancaste con Bs 4.844' in t and 'entró Bs 62.400 (2 ventas' in t and 'te quedan Bs 51.109' in t and '✅' in t, t.replace('\n', ' | '))
r['hoy']['sinExplicar'], r['nSinExplicar'], r['huecos'] = 1, 3, ['*1111']
t = mm.resumen_txt(r)
ver('aviso: sin explicar y huecos', 'Hoy hay 1 sin explicar' in t and 'en la *1111 puede faltar' in t, t.replace('\n', ' | '))
r['hoy'] = None
ver('aviso sin saldos no se rompe', 'puede faltar' in mm.resumen_txt(r))
r['hoy'] = {'inicio': None, 'entro': 0, 'nVentas': 0, 'ventas': 0, 'salio': 0, 'remesas': 0, 'compras': 0, 'comisiones': 0, 'fin': 5, 'sinExplicar': 0}
ver('aviso si no se vio el día entero', 'no pude ver todo' in mm.resumen_txt(r))

# El comando de ntfy
import escuchar_ntfy as e  # noqa: E402
llamadas = []
e.correr_cotejo.__defaults__ = (lambda cmd, **k: llamadas.append(cmd) or SimpleNamespace(returncode=0),)
e.LOG_COTEJO = os.path.join(tempfile.mkdtemp(), 'log')
import time  # noqa: E402
ver('cotejar-mercantil corre el cotejo', e.procesar({'message': 'cotejar-mercantil', 'time': time.time()}) == 'cotejo'
    and llamadas and llamadas[0][-1].endswith('mercantil_movimientos.py'), llamadas)
e.ULTIMO_COTEJO[0] = 0
e.correr_cotejo(lambda cmd, **k: SimpleNamespace(returncode=1))
ver('si falló, se puede reintentar enseguida', e.correr_cotejo() == 'cotejo' and len(llamadas) == 2)
ver('no lo corre dos veces seguidas', e.correr_cotejo() == 'repetido' and len(llamadas) == 2)

print('\n%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
