#!/usr/bin/env python3
"""Graba una venta de Binance (la orden, el chat, la foto del trader, liberar, completada) y deja UN paquete para mandar.

  python ~/bexo-scripts/telefono/grabar_venta.py          # hasta 25 min
  python ~/bexo-scripts/telefono/grabar_venta.py 40       # hasta 40 min

Correlo cuando la orden ya está creada. Solo mira: no toca nada. Guarda únicamente pantallas de Binance (si pasás a
WhatsApp o a otra app, eso no se graba). Termina con el botón TERMINAR de la notificación, con Ctrl+C, o solo al
cumplirse el tiempo; siempre arma Descargas/grabacion_venta_HHMMSS.tgz con las capturas, los xml y un resumen.txt.
Vibra largo al empezar, cortito con cada pantalla nueva y dos veces al terminar.
El paquete tiene datos de cuentas: va solo por el chat, nunca al repo (limpiar_telefono.py lo borra en el grupo 1).
"""
import os
import re
import subprocess
import sys
import tarfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import binance_orden as b  # noqa: E402

FIN = os.path.expanduser('~/.grabar_venta_fin')     # lo crea el botón TERMINAR
AVISO = 'grabar-venta'
MAX_PANTALLAS = 120
CADA_SIN_LEER_S = 6     # la foto en grande o una animación no se dejan leer: igual se guarda la captura, cada tanto


def distinta(ns):
    """La firma sin relojes ni cuentas regresivas: si no, el contador de la orden sería una pantalla nueva por segundo."""
    t = '|'.join(n.t for n in ns if n.t)
    t = re.sub(r'\d{1,2}\s*:\s*\d{2}(\s*:\s*\d{2})?', '#', t)
    t = re.sub(r'\d+\s*(minutos?|min|segundos?|seg|s|m)\b', '#', t, flags=re.I)
    t = re.sub(r'(?<=\|)\d{1,2}(?=\|)', '#', '|' + t + '|')
    return t + '%d' % len(ns)


def notificar(titulo, texto, boton=False):
    cmd = ['termux-notification', '--id', AVISO, '--title', titulo, '--content', texto, '--alert-once']
    if boton:
        cmd += ['--ongoing', '--priority', 'high', '--button1', 'TERMINAR', '--button1-action', 'touch ' + FIN]
    correr(cmd)


def correr(cmd):
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def fotos_nuevas(desde):
    """Nombres (no el contenido) de las imágenes que aparecieron: dice dónde deja Binance la foto que se descarga."""
    minutos = int((time.time() - desde) / 60) + 1
    try:
        salida = b.adb('shell', 'find /sdcard/Pictures /sdcard/DCIM /sdcard/Download -type f -mmin -%d 2>/dev/null'
                       % minutos)
    except (OSError, subprocess.SubprocessError):
        return []
    return [x for x in salida.splitlines() if re.search(r'\.(png|jpe?g|webp)$', x, re.I) and '/grabacion_venta_' not in x]


def empaquetar(carpeta, nombre, resumen, fotos):
    with open(os.path.join(carpeta, 'resumen.txt'), 'w') as f:
        f.write('\n'.join(resumen) + '\n\nImágenes nuevas en el teléfono:\n' + '\n'.join(fotos or ['(ninguna)']) + '\n')
    tgz = os.path.join(b.LOG_DIR, nombre + '.tgz')
    with tarfile.open(tgz, 'w:gz') as t:
        t.add(carpeta, arcname=nombre)
    return tgz


def grabar(minutos=25, espera_inicio=3):
    if not b.conectar():
        raise SystemExit('❌ No hay ADB. Tocá RECONECTAR en la notificación y corré esto de nuevo.')
    b.paquete_binance()
    nombre = 'grabacion_venta_' + time.strftime('%H%M%S')
    carpeta = os.path.join(b.LOG_DIR, nombre)
    os.makedirs(carpeta, exist_ok=True)
    if os.path.exists(FIN):
        os.remove(FIN)
    correr(['termux-wake-lock'])     # no se suelta al final: lo usa también el que escucha ntfy
    print('Grabando. Pasá a Binance y hacé la venta normal. Para cortar: TERMINAR en la notificación.', flush=True)
    notificar('🔴 Grabando la venta', 'Hacé la venta normal en Binance. Al final tocá TERMINAR.', boton=True)
    time.sleep(espera_inicio)
    b.vibrar(400)
    inicio, vistas, ultima, sin_leer, n, resumen = time.time(), set(), None, 0, 0, []
    try:
        while time.time() - inicio < minutos * 60 and n < MAX_PANTALLAS and not os.path.exists(FIN):
            try:
                xml = b.volcar(8, 1)
                ns = b.leer_nodos(xml)
                if ns:
                    clave = distinta(ns)
                    nueva = clave != ultima and clave not in vistas
                    ultima = clave
                else:       # sin nada legible: si lo que está al frente es Binance (la foto en grande), va la captura
                    nueva = time.time() - sin_leer > CADA_SIN_LEER_S and b.PAQ in b.al_frente()
                    clave = None
                if nueva:
                    png = b.adb_bytes('exec-out', 'screencap', '-p', espera=20)
                    if clave:
                        vistas.add(clave)
                    else:
                        sin_leer = time.time()
                    n += 1
                    with open(os.path.join(carpeta, '%03d.png' % n), 'wb') as f:
                        f.write(png)
                    if xml:
                        with open(os.path.join(carpeta, '%03d.xml' % n), 'w') as f:
                            f.write(xml)
                    resumen.append('%03d  %s  %s' % (n, time.strftime('%H:%M:%S'), b.que_veo(ns) or '(no se deja leer)'))
                    b.vibrar(60)
                    print('  pantalla %d' % n, flush=True)
            except (OSError, ValueError, SyntaxError, subprocess.SubprocessError) as e:   # un tropiezo no corta la grabación
                print('  (sigo: %s)' % str(e)[:80], flush=True)
            time.sleep(0.4)
    except KeyboardInterrupt:
        print('\nCorto acá y armo el paquete…', flush=True)
    tgz = empaquetar(carpeta, nombre, resumen, fotos_nuevas(inicio))
    if os.path.exists(FIN):
        os.remove(FIN)
    b.vibrar(300)
    time.sleep(0.6)
    b.vibrar(300)
    mb = os.path.getsize(tgz) / 1e6
    print('✅ Listo: %d pantallas. Mandale a Claude este archivo de Descargas: %s.tgz (%.1f MB)' % (n, nombre, mb))
    notificar('✅ Grabación lista (%d pantallas)' % n, 'Mandale a Claude Descargas/%s.tgz' % nombre)
    return tgz, n


if __name__ == '__main__':
    a = sys.argv[1:]
    if a and not a[0].isdigit():
        print(__doc__)
        sys.exit(2)
    try:
        grabar(int(a[0]) if a else 25)
    except b.Frenado as e:
        sys.exit('❌ %s' % e)
