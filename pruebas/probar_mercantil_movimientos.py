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


MES = ('ene', 'feb', 'mar', 'abr', 'may', 'jun', 'jul', 'ago', 'sep', 'oct', 'nov', 'dic')


class Falso:
    """Mercantil inventado con la forma de las grabaciones del 21/12: tarjeta fija arriba y la lista corriéndose abajo
    (200 por movimiento, muestra los últimos 30 y un cartel al final), el detalle de cada movimiento en una hoja, y la
    búsqueda de la lupa (tipo, dos calendarios, resultados sin signo). tope: cuánto corre de verdad cada deslizada."""
    b = property(lambda self: self)

    def __init__(self, cuentas, tope=500, saltea=0, vuelve_arriba=False, vacio='lista', roto=()):
        self.cuentas, self.tope, self.saltea, self.vuelve_arriba, self.vacio, self.roto = cuentas, tope, saltea, vuelve_arriba, vacio, roto
        self.cta, self.corrido, self.avisos, self.toques, self.abiertos, self.busquedas = None, 0, [], [], [], []
        self.limpiar()

    def limpiar(self):
        self.hoja, self.form, self.busq, self.corrido = None, None, None, 0

    def filas(self):
        """[(i, días, desc, monto)] de lo que muestra la lista ahora."""
        t = [(i,) + tuple(f) for i, f in enumerate(self.cuentas[self.cta][1])]
        if not self.busq:
            return t[:30]
        tipo, desde, hasta = self.busq
        return [(i, d, desc, abs(v)) for i, d, desc, v in t if desde <= HOY - timedelta(days=d) <= hasta and (v > 0) == (tipo == 'Ingresos')]

    def adb(self, *a):
        assert a[:3] == ('shell', 'input', 'swipe') and not self.form and self.hoja is None, a
        largo = len(self.filas()) * 200 + (0 if self.busq else 575)
        if int(a[4]) > int(a[6]):
            corre = round((int(a[4]) - int(a[6])) * self.tope / 500) + self.saltea
            self.corrido = min(self.corrido + corre, max(0, largo - (770 if self.busq else 880)))
        else:
            self.corrido = max(0, self.corrido - 600)

    def pantalla(self):
        if not self.cta:
            ns = [nodo('Resumen financiero', 464, 192), nodo('Cuentas', 579, 769)]
            for i, (c, (saldo, _)) in enumerate(self.cuentas.items()):
                ns += [nodo('Cuenta Corriente ' + c, 247, 1044 + i * 183), nodo(mp.fmt(saldo), 714, 1044 + i * 183)]
            return ns + [nodo('Cuenta de Ahorro *9999', 247, 1410), nodo('0,01', 714, 1410)]
        f, antes = self.form, []
        if f and f['cal']:
            dia = f['marca']
            ns = [nodo(str(dia.year), 286, 639), nodo('Lun, %d de %s' % (dia.day, MES[dia.month - 1]), 502, 713)]
            ns += [nodo(str(d), 300, 1000 + d * 10) for d in range(1, 29 + (f['mes'].month != 2) * 2)]
            return ns + [nodo('Mes anterior', 274, 893), nodo('CANCELAR', 537, 1730), nodo('ACEPTAR', 763, 1730)]
        if f:
            antes = [nodo('Tipo de transacción:', 543, 1728), nodo(f['tipo'] or 'Selecciona el tipo', 543, 1837), nodo('Fecha a consultar:', 543, 1968),
                     nodo(f['rango'] or 'DD/MM/AAAA - DD/MM/AAAA', 543, 2059), nodo('Buscar', 543, 2202)]
            if f['tipos']:
                antes += [nodo('Ingresos', 551, 2078), nodo('Subtítulo', 540, 2152), nodo('Egresos', 551, 2217)]
        if self.hoja is not None:
            d, desc, v = self.cuentas[self.cta][1][self.hoja]
            antes = [nodo('Nro. de Referencia:', 287, 1608), nodo('%015d' % self.hoja, 287, 1657), nodo('Fecha y hora:', 540, 1708),
                     nodo((HOY - timedelta(days=d)).strftime('%d/%m/%Y') + ' a las 5:30 PM', 540, 1760), nodo('Descripción:', 540, 1811),
                     nodo('Operacion de credito inmediato - transf. reci  - de la cce ordenada por v1234567 ana maria prueba cuenta '
                          '01020000000000000000 de banco inventado, s.a. banco un por concepto de: pago', 540, 1924),
                     nodo('Bs. ' + mp.fmt(abs(v)), 540, 2048), nodo('Compartir', 567, 2221)]
        ns = antes + [nodo('Detalle de tu cuenta', 540, 192), nodo('Cta. Corriente ' + self.cta, 447, 363),
                      nodo('2.582,50', 845, 705), nodo('Total', 862, 940), nodo('2.582,50', 862, 985)]
        if self.busq:
            ns += [nodo('Búsqueda por:', 234, 1181), nodo('%s | %s' % (self.busq[0], ' - '.join(x.strftime('%d/%m/%Y') for x in self.busq[1:])), 704, 1181)]
            if not self.filas() and self.vacio == 'cartel':
                ns.append(nodo('No se encontraron movimientos', 540, 1500))
        base, borde = (121, 1269) if self.busq else (0, 1150)
        for i, (_, d, desc, v) in enumerate(self.filas()):
            for t, y in ((desc, 1187), ((HOY - timedelta(days=d)).strftime('%d/%m/%Y'), 1240), (pesos(v), 1303)):
                y += i * 200 - self.corrido + base
                if borde < y < 2030:
                    ns.append(nodo(t, 540, y))
        y = 1150 + len(self.filas()) * 200 - self.corrido + 300
        if not self.busq and y < 2030:
            ns.append(nodo('Puede consultar en detalle de cuenta hasta un máximo de 30 movimientos.\nPara ver un rango más amplio, utiliza la búsqueda avanzada.', 540, y))
        return ns + [nodo('Resumen', 114, 2227), nodo('Transferencias', 341, 2228)]

    def tocar(self, x, y):
        self.toques.append((x, y))
        assert y < 2060 or self.form, 'tocó la barra de abajo (Transferencias, Tpago)'
        f = self.form
        if not self.cta:
            self.cta = list(self.cuentas)[round((y - 1044) / 183)]
            self.limpiar()
        elif self.hoja is not None:
            assert (x, y) == (1020, 1477), 'con el detalle abierto, solo la X'
            self.hoja = None
            if self.vuelve_arriba:
                self.corrido = 0
        elif f and f['cal']:
            if y == 893:
                f['mes'] = (f['mes'].replace(day=1) - timedelta(days=1)).replace(day=1)
            elif y == 1730:
                assert x == 763
                f['fechas'].append(f['marca'])
                if len(f['fechas']) == 2:
                    f['rango'], f['cal'] = ' - '.join(d.strftime('%d/%m/%Y') for d in f['fechas']), False
                f['marca'] = f['mes'] = HOY
            elif f['mes'].replace(day=(y - 1000) // 10) <= HOY:
                f['marca'] = f['mes'].replace(day=(y - 1000) // 10)
        elif f and f['tipos']:
            f['tipo'], f['tipos'] = {2078: 'Ingresos', 2217: 'Egresos'}[y], False
        elif f and y == 1837:
            f['tipos'] = True
        elif f and y == 2059:
            f.update(cal=True, fechas=[], marca=HOY, mes=HOY)
        elif f and y == 2202:
            assert f['tipo'] and f['fechas'][0] == f['fechas'][1]
            self.busquedas.append((self.cta, f['tipo'], (HOY - f['fechas'][0]).days))
            self.form = None
            if (HOY - f['fechas'][0]).days not in self.roto:
                self.busq, self.corrido = (f['tipo'],) + tuple(f['fechas']), 0
        elif (x, y) == (326, 760):
            if self.busq:
                self.busq, self.corrido = None, 0
            else:
                self.form = {'tipo': '', 'rango': '', 'cal': False, 'tipos': False}
        else:
            base = 121 if self.busq else 0
            i = (y - 1148 - base + self.corrido) // 200
            self.hoja = self.filas()[i][0]
            self.abiertos.append(self.hoja)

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


mm.MARCA, mm.TOPE, mm.DETALLES = (os.path.join(tempfile.mkdtemp(), x) for x in ('marca.json', 'tope.json', 'detalles.json'))
mp.ESPERA_PASO_S = 0.05                    # el teléfono inventado responde en el acto
esperar_de_verdad = mp.esperar_pantalla
mp.esperar_pantalla = lambda cond, seg, cada=0, errores=None: esperar_de_verdad(cond, min(seg, 0.05), 0, errores)


def leer(cuentas, dias=7, rango=None, **k):
    mp.T = Falso(cuentas, **k)
    return mm.recorrer(dias, rango)


def plano(filas, c):
    return [((HOY - f['f']).days, f['desc'], f['monto']) for f in filas if f['cuenta'] == c]


for tope in (500, 430, 300, 560):
    filas, saldos, desde, avisos, _, _ = leer({'*1111': (76473.75, A), '*2222': (2582.5, B)}, tope=tope)
    ver('las dos cuentas completas, con repetidos (corre %d)' % tope, plano(filas, '*1111') == A[:15] and plano(filas, '*2222') == B,
        '%d y %d' % (len(plano(filas, '*1111')), len(plano(filas, '*2222'))))
ver('con menos de 30 movimientos no busca con la lupa', not mp.T.busquedas and avisos == [], avisos)
ver('saldos', saldos == {'*1111': 76473.75, '*2222': 2582.5}, saldos)
filas, _, _, avisos, _, _ = leer({'*1111': (1.0, [])})
ver('cuenta sin movimientos', filas == [] and avisos == [], avisos)
try:
    leer({'*1111': (1.0, A)}, saltea=700)
    ver('si se saltea movimientos se frena', False)
except mp.Frenado as e:
    ver('si se saltea movimientos se frena', True, e)
# La marca: la segunda vez lee solo hasta el día del último movimiento anotado de cada cuenta
dia = lambda n: HOY - timedelta(days=n)  # noqa: E731
V = [m for m in A if m[0] >= 2]                                        # la primera lectura fue hace 2 días
filas, _, desde, _, cortadas, _ = leer({'*1111': (1.0, V), '*2222': (1.0, [])}, None)
ver('primera vez: 7 días', plano(filas, '*1111') == [m for m in V if m[0] <= 7] and desde == dia(7) and not cortadas)
mm.guardar_marca(filas)
ver('queda marcado el último de cada cuenta', mm.leer_marca() == {'*1111': dia(2)}, mm.leer_marca())
filas, _, desde, _, _, _ = leer({'*1111': (1.0, A), '*2222': (1.0, B)}, None)
ver('segunda vez: hasta el día marcado, y 7 días en la cuenta sin marca', plano(filas, '*1111') == [m for m in A if m[0] <= 2]
    and plano(filas, '*2222') == B and desde == dia(7), len(filas))
mm.guardar_marca(filas, ['*1111'])
ver('una lectura cortada no mueve la marca', mm.leer_marca() == {'*1111': dia(2), '*2222': dia(0)}, mm.leer_marca())
mm.guardar_marca([])
ver('sin movimientos nuevos, la marca queda', mm.leer_marca() == {'*1111': dia(2), '*2222': dia(0)})
ver('--dias relee aunque haya marca', len(plano(leer({'*1111': (1.0, A)}, 7)[0], '*1111')) == 15)
mm.guardar_marca([{'cuenta': '*3333', 'f': dia(9)}])
filas, _, desde, _, _, _ = leer({'*3333': (1.0, A)}, None)
ver('si pasaron más de 7 días, lee y resume desde la marca (sin huecos)', plano(filas, '*3333') == A and desde == dia(9))
with open(mm.MARCA, 'w') as fh:
    fh.write('roto')
ver('marca rota: arranca de nuevo', mm.leer_marca() == {})
ver('montos', mm.monto_de('-1.500,50') == -1500.5 and mm.monto_de('69.900,00') == 69900 and mm.monto_de('21/12/2026') is None)

# El detalle de cada entrada
def borrar():
    for x in (mm.MARCA, mm.TOPE, mm.DETALLES):
        if os.path.exists(x):
            os.remove(x)


entradas = [i for i, m in enumerate(A) if m[2] > 0 and m[0] <= 7]
for vuelve in (False, True):
    borrar()
    filas = leer({'*1111': (1.0, A)}, vuelve_arriba=vuelve)[0]
    con = [i for i, f in enumerate(filas) if f.get('ref')]
    ver('abre el detalle de cada entrada y ninguna salida' + (' (si al cerrar vuelve arriba)' if vuelve else ''), con == entradas and
        [int(filas[i]['ref']) for i in con] == entradas and sorted(mp.T.abiertos) == entradas, mp.T.abiertos)
f = filas[entradas[0]]
ver('quién, desde qué cuenta y hora de Uruguay', (f['ordenante'], f['cedula'], f['cuentaOrigen'], f['banco'], f['horaReal'][11:]) ==
    ('Ana Maria Prueba', 'V1234567', '01020000000000000000', 'Banco inventado', '18:30'), f)
filas = leer({'*1111': (1.0, A)})[0]
ver('la segunda vez no los vuelve a abrir', mp.T.abiertos == [] and [i for i, f in enumerate(filas) if f.get('ref')] == entradas, mp.T.abiertos)
filas = leer({'*1111': (1.0, [(0, CCE, 777.0)] + A)})[0]
ver('después abre solo la nueva', mp.T.abiertos == [0] and filas[0]['ref'].endswith('0'))
ver('nunca toca una transferencia entre tus cuentas', mm.leer_detalle([nodo('Detalle de tu cuenta', 1, 1)]) is None and not
    [f for f in leer({'*2222': (1.0, B)})[0] if f.get('ref')] and mp.T.abiertos == [])

# La lupa: más de 30 movimientos
L = [(d, desc, v) for d in range(5) for k in range(8) for desc, v in ((COM, -39.0), (PM, -13000.0 - 100 * (k % 3)), (CCE, 1000.0 * (d + 1) + k // 2))]
for caso in ({}, {'tope': 430}, {'vuelve_arriba': True}):
    borrar()
    mm.guardar_marca([{'cuenta': '*1111', 'f': dia(3)}])
    filas, _, _, avisos, _, lupa = leer({'*1111': (1.0, L), '*2222': (2.0, B)}, None, **caso)
    esperado = [m for m in L if m[0] <= 3]
    ver('más de 30: busca por día lo que falta, sin perder ni repetir %s' % caso, sorted(plano(filas, '*1111')) == sorted(esperado)
        and plano(filas, '*1111')[:30] == L[:30] and plano(filas, '*2222') == B and avisos == [], (len(filas), avisos))
ver('entradas y salidas por separado, de a un día', mp.T.busquedas == [('*1111', t, d) for d in (1, 2, 3) for t in ('Ingresos', 'Egresos')], mp.T.busquedas)
ver('cada entrada buscada trae su detalle, sin repetir referencia', len({f['ref'] for f in filas if f.get('ref')}) == 32,
    len({f['ref'] for f in filas if f.get('ref')}))
ver('días completos', lupa['completos'] == [{'cuenta': '*1111', 'de': dia(3), 'a': dia(1)}] and not lupa['faltan'], lupa['completos'])
mm.guardar_marca(filas)
mm.guardar_tope(lupa['topes'])
L2 = [(0, PM, -5.0), (0, CCE, 6.0)] + L
filas, _, _, _, _, lupa = leer({'*1111': (1.0, L2)}, None)
ver('si engancha con la vez anterior, no busca nada', mp.T.busquedas == [] and plano(filas, '*1111') == [m for m in L2[:30] if m[0] == 0], len(filas))
for vacio in ('lista', 'cartel'):
    filas, _, _, avisos, _, lupa = leer({'*1111': (1.0, L2)}, None, rango=(dia(6), dia(4)), vacio=vacio)
    ver('revisar otros días, con días sin movimientos (%s)' % vacio, [d for _, t, d in mp.T.busquedas if t == 'Egresos'] == [4, 5, 6] and
        sorted(plano(filas, '*1111')) == sorted(m for m in L2 if m[0] in (0, 4)) and 'Revisé' in avisos[0], avisos)
filas, _, _, avisos, _, lupa = leer({'*1111': (1.0, L2)}, None, rango=(dia(6), dia(4)), roto=(5,))
ver('si un día no se pudo buscar, sigue con los otros y lo dice', [x['f'] for x in lupa['faltan']] == [dia(5)] and
    [(x['de'], x['a']) for x in lupa['completos']] == [(dia(4), dia(4)), (dia(6), dia(6))] and dia(5).strftime('%d/%m') in avisos[0], avisos)
filas, _, _, avisos, _, lupa = leer({'*1111': (1.0, L2)}, None, rango=(dia(40), dia(38)))
ver('busca en meses anteriores', [d for _, t, d in mp.T.busquedas if t == 'Ingresos'] == [38, 39, 40] and not lupa['faltan'], avisos)
borrar()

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
e.correr_cotejo.__defaults__ = (lambda cmd, **k: llamadas.append(cmd) or SimpleNamespace(returncode=0), None)
e.LOG_COTEJO = os.path.join(tempfile.mkdtemp(), 'log')
import time  # noqa: E402
ver('cotejar-mercantil corre el cotejo', e.procesar({'message': 'cotejar-mercantil', 'time': time.time()}) == 'cotejo'
    and llamadas and llamadas[0][-1].endswith('mercantil_movimientos.py'), llamadas)
e.ULTIMO_COTEJO[0] = 0
e.correr_cotejo(lambda cmd, **k: SimpleNamespace(returncode=1))
ver('si falló, se puede reintentar enseguida', e.correr_cotejo() == 'cotejo' and len(llamadas) == 2)
ver('no lo corre dos veces seguidas', e.correr_cotejo() == 'repetido' and len(llamadas) == 2)

e.ULTIMO_COTEJO[0] = time.time()
ver('revisar otros días le pasa las fechas', e.procesar({'message': 'cotejar-mercantil 15/12/2026 17/12/2026', 'time': time.time()}) == 'cotejo'
    and llamadas[-1][-4:] == ['--desde', '15/12/2026', '--hasta', '17/12/2026'], llamadas[-1][-4:])

print('\n%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
