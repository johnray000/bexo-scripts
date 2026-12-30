#!/usr/bin/env python3
"""Prueba telefono/grabar_venta.py sin teléfono, con pantallas inventadas: python3 pruebas/probar_grabar_venta.py"""
import itertools
import os
import subprocess
import sys
import tarfile
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(RAIZ, 'telefono'), RAIZ]
import binance_orden as b  # noqa: E402
import grabar_venta as g  # noqa: E402

BIN = 'com.binance.dev'


def xml(*textos, paq=BIN):
    return "<?xml version='1.0'?><hierarchy>%s</hierarchy>" % ''.join(
        '<node text="%s" class="android.widget.TextView" package="%s" clickable="false" bounds="[0,%d][90,%d]"/>'
        % (t, paq, i * 50, i * 50 + 40) for i, t in enumerate(textos))


tmp = tempfile.mkdtemp()
frente, vibro = [BIN], []
b.LOG_DIR, g.FIN = tmp, os.path.join(tmp, 'fin')
b.conectar, b.vibrar, b.al_frente = (lambda: True), vibro.append, (lambda: 'mCurrentFocus=' + frente[0])
b.paquete_binance = lambda: setattr(b, 'PAQ', BIN) or BIN
b.adb = lambda *a, **k: '/sdcard/Pictures/Binance/foto.jpg\n/sdcard/Download/x.pdf\n'
b.adb_bytes = lambda *a, **k: b'\x89PNGfalso'
g.correr = lambda cmd: None
g.time.sleep = lambda s: None
malas = 0


def ver(nombre, ok, detalle=''):
    global malas
    malas += not ok
    print(('BIEN ' if ok else 'MAL  ') + nombre + ('' if ok else ' → %r' % (detalle,)))


def correr(pantallas, final):
    """final: 'boton' (TERMINAR), 'ctrlc'."""
    it = iter(pantallas)

    def volcar(*a):
        p = next(it, None)
        if p is None:
            if final == 'ctrlc':
                raise KeyboardInterrupt
            open(g.FIN, 'w').close()
            return ''
        if isinstance(p, Exception):
            raise p
        return p
    b.volcar = volcar
    tgz, n = g.grabar(1, 0)
    with tarfile.open(tgz) as t:
        nombres = sorted(os.path.basename(x) for x in t.getnames())
        res = t.extractfile([x for x in t.getnames() if x.endswith('resumen.txt')][0]).read().decode()
    os.remove(tgz)
    return n, nombres, res


frente[0] = 'com.whatsapp'
n, nombres, res = correr([xml('Orden creada', '14:59'), xml('Orden creada', '14:58'), xml('Orden creada', '14:57'),
                          xml('Chat secreto', paq='com.whatsapp'), xml('Chat', 'Hola'), xml('Chat', 'Hola', 'Ya pagué')], 'boton')
ver('el reloj no cuenta como pantalla nueva', n == 3, (n, res))
ver('lo de otras apps no se graba', 'secreto' not in res, res)
ver('el paquete trae capturas, xml y resumen', {'001.png', '001.xml', '003.png', 'resumen.txt'} <= set(nombres), nombres)
ver('dice dónde quedó la foto descargada', 'Pictures/Binance/foto.jpg' in res and 'x.pdf' not in res, res)
ver('el botón TERMINAR no queda trabado para la próxima', not os.path.exists(g.FIN))
frente[0] = BIN
n, nombres, res = correr([xml('Chat', 'Hola'), ''], 'ctrlc')
ver('la foto en grande (no se deja leer) igual va, y Ctrl+C arma el paquete', n == 2 and '002.png' in nombres, (n, nombres))
n, nombres, res = correr([subprocess.TimeoutExpired('adb', 8), xml('Orden completada')], 'ctrlc')
ver('un tropiezo de ADB no corta la grabación', n == 1 and 'Orden completada' in res, (n, res))
n, nombres, res = correr([xml('Monto 5000 Bs'), xml('Monto 7000 Bs')], 'ctrlc')
ver('un monto distinto sí es pantalla nueva', n == 2, n)
print('%s' % ('todo bien' if not malas else '%d mal' % malas))
sys.exit(1 if malas else 0)
