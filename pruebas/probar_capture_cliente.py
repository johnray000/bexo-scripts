#!/usr/bin/env python3
"""Prueba sin teléfono el capture al cliente (capture_cliente.py y capture_si_salio de mercantil_pago.py).

  python3 pruebas/probar_capture_cliente.py
"""
import io
import json
import os
import sys
import tempfile
from collections import namedtuple

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
import capture_cliente as cc  # noqa: E402
import mercantil_pago as mp  # noqa: E402
import mercantil_transferencia as mt  # noqa: E402

N = namedtuple('N', 't x y clase')
PNG = b'\x89PNG\r\n\x1a\nfalso'
bien = total = 0


def ver(nombre, ok, detalle=''):
    global bien, total
    total += 1
    bien += bool(ok)
    print(('BIEN ' if ok else 'MAL  ') + nombre + ('' if ok else ' → %r' % (detalle,)))


tmp = tempfile.mkdtemp()
env = os.path.join(tmp, 'env')
with open(env, 'w') as f:
    f.write('WEBAPP_URL=https://script.google.com/x/exec\nORDENES_TOKEN="tok"\n')
pedidos = []


def abrir_con(respuesta):
    def abrir(req, timeout=0):
        pedidos.append(json.loads(req.data.decode()))
        return io.BytesIO(json.dumps(respuesta).encode())
    return abrir


import binance_orden as b  # noqa: E402
b.LOG_DIR = tmp
linea = cc.capture_al_cliente('MOV-1', 'mercantil', crudo=lambda: PNG, abrir=abrir_con({'ok': True, 'estado': 'enviado'}), env=env)
ver('manda la captura con el token y el comprobante', linea.startswith('📤') and pedidos[-1]['captureCliente'] == 'MOV-1'
    and pedidos[-1]['token'] == 'tok' and pedidos[-1]['imagen'], (linea, pedidos[-1:]))
ver('la captura queda en Descargas', any(x.startswith('capture_') and x.endswith('.png') for x in os.listdir(tmp)))
linea = cc.capture_al_cliente('MOV-1', 'mercantil', crudo=lambda: PNG, abrir=abrir_con({'error': 'WAHA no deja mandar fotos en esta versión (422)'}), env=env)
ver('si WAHA no la acepta, lo dice y dónde está la foto', 'no deja mandar fotos' in linea and 'Descargas/capture_' in linea, linea)
n = len(pedidos)
linea = cc.capture_al_cliente('MOV-1', 'mercantil', crudo=lambda: b'', abrir=abrir_con({'ok': True}), env=env)
ver('pantalla vacía: no manda nada', 'no pude sacar la captura' in linea and len(pedidos) == n, linea)
linea = cc.capture_al_cliente('', 'mercantil', crudo=lambda: PNG, abrir=abrir_con({'ok': True}), env=env)
ver('pago a mano sin comprobante: no manda', 'sin comprobante' in linea and len(pedidos) == n, linea)
linea = cc.capture_al_cliente('MOV-1', 'mercantil', crudo=lambda: PNG, abrir=abrir_con({'ok': True}), env=os.path.join(tmp, 'no'))
ver('sin el archivo de la planilla: lo dice', 'no llegué a la planilla' in linea, linea)


def lenta(*respuestas):
    cola = list(respuestas)

    def abrir(req, timeout=0):
        pedidos.append(json.loads(req.data.decode()))
        r = cola.pop(0)
        if r is None:
            raise TimeoutError('The read operation timed out')
        return io.BytesIO(json.dumps(r).encode())
    return abrir


def manda(*r):
    pedidos.clear()
    x = cc.capture_al_cliente('MOV-1', 'mercantil', crudo=lambda: PNG, abrir=lenta(*r), env=env, esperar=lambda s: None)
    return x, sum('imagen' in p for p in pedidos)


linea, k = manda(None, None, {'ok': True, 'estado': 'enviando'}, {'ok': True, 'estado': 'enviado'})
ver('planilla lenta: pregunta y confirma, sin mandarla dos veces', linea.startswith('📤') and k == 1, (linea, k))
linea, k = manda(None, {'ok': True, 'estado': 'nada'}, {'ok': True, 'estado': 'enviado'})
ver('si no había salido, la manda', linea.startswith('📤') and k == 2, (linea, k))
linea, k = manda(None, None, None, None, None)
ver('si nunca contesta, no dice que no se mandó', linea.startswith('❓ No sé') and k == 1, (linea, k))


class Fake:
    def __init__(self, pantallas, manda=True):
        self.p, self.mandados, self.manda = list(pantallas), [], manda

    def pantalla(self):
        return self.p.pop(0) if len(self.p) > 1 else self.p[0]

    def esperar(self, s):
        pass

    def capture(self, mov):
        self.mandados.append(mov)
        return '📤 Capture enviado al cliente'


EXITO = [N('¡Listo!', 0, 0, 'TextView'), N('Tu Tpago fue exitoso', 0, 0, 'TextView')]
ROJO = [N('Algo ha salido mal...', 0, 0, 'TextView'), N('Intenta realizar esta operación más tarde.', 0, 0, 'TextView'),
        N('Monto (undefined):', 0, 0, 'TextView'), N('5.700,00', 0, 0, 'TextView')]
CARTEL = [N('Método de seguridad', 0, 0, 'TextView'),
          N('La cuenta a debitar no es válida. Verifique e intente nuevamente.', 0, 0, 'TextView')]
es_tpago = lambda v: any('Tu Tpago fue exitoso' in n.t for n in v)  # noqa: E731

mp.T = Fake([EXITO])
r = mp.capture_si_salio('MOV-1', es_tpago)
ver('Tpago exitoso: manda el capture', r.startswith('📤') and mp.T.mandados == ['MOV-1'], r)
mp.T = Fake([ROJO])
r = mp.capture_si_salio('MOV-1', es_tpago)
ver('pantalla roja: no manda', mp.T.mandados == [] and 'No le mandé' in r, r)
mp.T = Fake([EXITO + [N('Algo ha salido mal...', 0, 0, 'TextView')]])
r = mp.capture_si_salio('MOV-1', es_tpago)
ver('exitoso pero con un texto de error: no manda', mp.T.mandados == [], r)
ver('la pantalla roja cuenta como error', bool(mp.error_en(ROJO)))
ver('"La cuenta a debitar no es válida" cuenta como error', bool(mp.error_en(CARTEL)))
ver('la pantalla de éxito no cuenta como error', not mp.error_en(EXITO))
TRANSF = [N('¡Listo!', 0, 0, 'TextView'), N('Tu transferencia fue exitosa', 0, 0, 'TextView')]
mp.T = Fake([TRANSF])
r = mp.capture_si_salio('MOV-2#1', mt.exito)
ver('transferencia exitosa: manda (con el número de pago del reparto)', mp.T.mandados == ['MOV-2#1'], r)


class SinCapture(Fake):
    capture = None


mp.T = SinCapture([EXITO])
ver('la simulación (sin capture) sigue como antes', mp.capture_si_salio('MOV-1', es_tpago) == '')

print('%d/%d bien' % (bien, total))
sys.exit(0 if bien == total else 1)
