#!/usr/bin/env python3
"""Prueba sin teléfono mercantil_movimientos.py: leer la lista de movimientos, ~/.mercantil_pagados, el texto del
aviso y el comando "cotejar-mercantil" de escuchar_ntfy.py. Datos inventados.

  python3 pruebas/probar_mercantil_movimientos.py
"""
import os
import sys
import tempfile
from types import SimpleNamespace

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, 'telefono'))
import binance_orden as b  # noqa: E402
import mercantil_movimientos as mm  # noqa: E402

N = b.N
bien = n = 0


def ver(nombre, ok, detalle=''):
    global bien, n
    n += 1
    bien += 1 if ok else 0
    print(('BIEN ' if ok else 'MAL  ') + nombre + (' · ' + str(detalle) if detalle else ''))


def nodo(t, x, y):
    return N(t, x, y, 'android.widget.TextView', '', False, None)


# Lista con encabezado de fecha y filas: descripción a la izquierda, monto a la derecha, referencia abajo
ns = [nodo('Movimientos', 540, 200),
      nodo('19/12/2026', 120, 300),
      nodo('Pago móvil enviado', 300, 380), nodo('-10.000,00', 900, 380), nodo('Ref: 000123456', 300, 420),
      nodo('Transferencia recibida', 300, 520), nodo('52.000,00', 900, 520), nodo('Ref. 778899', 300, 560),
      nodo('18/12/2026', 120, 660),
      nodo('Comisión pago móvil', 300, 740), nodo('Bs. 35,00', 900, 740)]
filas = mm.leer_lista(ns)
ver('lee 3 movimientos', len(filas) == 3, [(f['f'].day, f['monto'], f['ref']) for f in filas])
ver('salida con signo', filas[0]['monto'] == -10000 and filas[0]['ref'] == '000123456' and filas[0]['f'].day == 19)
ver('entrada', filas[1]['monto'] == 52000 and filas[1]['ref'] == '778899' and 'recibida' in filas[1]['desc'])
ver('comisión sin signo cuenta como salida', filas[2]['monto'] == -35 and filas[2]['f'].day == 18, filas[2])
ver('sin hora queda marcado', not filas[0]['conHora'])

# Fecha con hora en la misma fila
ns2 = [nodo('20/12/2026 14:35', 200, 300), nodo('Pago móvil', 200, 340), nodo('-1.500,50', 900, 320)]
f = mm.leer_lista(ns2)
ver('fecha con hora en la fila', len(f) == 1 and f[0]['conHora'] and f[0]['f'].hour == 14 and f[0]['monto'] == -1500.5, f)
ver('montos', mm.monto_de('+ Bs 1.000,00') == 1000 and mm.monto_de('Bs. -2,50') == -2.5 and mm.monto_de('hola') is None)

with tempfile.NamedTemporaryFile('w', delete=False) as fh:
    fh.write('MOV-1 000123456 18/12 11:30\nMOV-2 - 18/12 12:00\nMOV-3#2 555666 19/12 09:00\n')
p = mm.leer_pagados(fh.name)
ver('pagados con referencia', p == [{'mov': 'MOV-1', 'ref': '000123456'}, {'mov': 'MOV-3#2', 'ref': '555666'}], p)
ver('sin archivo de pagados', mm.leer_pagados('/no/existe') == [])

r = {'desde': '18/12', 'hasta': '20/12', 'movimientos': 7, 'entro': 62400, 'salio': 56635,
     'entradas': {'ventasP2P': 52000, 'otras': 10400},
     'salidas': {'remesas': 10000, 'remesasProbables': 6100, 'comprasP2P': 25500, 'comisiones': 35, 'propias': 0, 'sinExplicar': 15000},
     'nSinExplicar': 2}
t = mm.resumen_txt(r)
ver('aviso: entró y salió', 'Entró Bs 62.400' in t and 'Salió Bs 56.635' in t, t.replace('\n', ' | '))
ver('aviso: remesas juntas y cuántas por monto', 'remesas 16.100 (6.100 por monto' in t)
ver('aviso: sin explicar', 'Sin explicar: 2 (salidas Bs 15.000)' in t)
r['nSinExplicar'] = 0
ver('aviso: todo explicado', 'Todo explicado' in mm.resumen_txt(r))

# El comando de ntfy
import escuchar_ntfy as e  # noqa: E402
llamadas = []
e.correr_cotejo.__defaults__ = (lambda cmd, **k: llamadas.append(cmd) or SimpleNamespace(returncode=0),)
e.LOG_COTEJO = os.path.join(tempfile.mkdtemp(), 'log')
import time  # noqa: E402
ver('cotejar-mercantil corre el cotejo', e.procesar({'message': 'cotejar-mercantil', 'time': time.time()}) == 'cotejo'
    and llamadas and llamadas[0][-1].endswith('mercantil_movimientos.py'), llamadas)
ver('no lo corre dos veces seguidas', e.correr_cotejo() == 'repetido' and len(llamadas) == 1)

print('\n%d de %d bien' % (bien, n))
sys.exit(0 if bien == n else 1)
