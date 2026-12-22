#!/usr/bin/env python3
"""Graba de corrido (sin cortes) el video para una apelación P2P mostrando los movimientos de Prex.

  python ~/bexo-scripts/telefono/video_prex.py --fecha 18/12/2026 --monto 1000 --cuenta TU_NUMERO
  python ~/bexo-scripts/telefono/video_prex.py --fecha 18/12/2026 --monto 1000 --cuenta TU_NUMERO --sin-detalle   # no abre la fila

Qué queda en el video, en orden (es lo que piden en las apelaciones):
  1. Google "fecha y hora actual".
  2. Play Store en la página de Prex y el botón Abrir.
  3. El inicio de sesión: la huella la ponés vos (nunca escribe la clave).
  4. Tu N° de cuenta: toca el perfil (ahí está). Si no llega, vibra: tocá vos el perfil y quedate quieto.
     Cuando lo lee, espera unos segundos y vuelve al inicio.
  5. Movimientos: baja despacio desde hoy hasta la fecha de la orden, abre el detalle de la fila de ese día con
     ese monto (para que se lea el titular), vuelve y muestra también el día anterior.

Solo mira y toca para navegar: no toca Transferir, Cargar ni nada que mueva plata.
Deja el video en Descargas/prex_apelacion.mp4 (720 de ancho, liviano). Si hay ffmpeg, además deja
Descargas/prex_apelacion_liviano.mp4 todavía más chico. Algunos Android cortan la grabación a los 3 minutos.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import time

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
sys.path.insert(0, os.path.join(RAIZ, 'facturacion'))
import prex as p  # noqa: E402
from okx_ordenes import adb, bloqueado, cerrar_cortina, conectar, tamano_pantalla, textos, tocar  # noqa: E402

PERFIL = re.compile(r'perfil|profile|avatar|mi cuenta', re.I)
VIDEO_TEL = '/sdcard/Download/prex_apelacion.mp4'
VIDEO = os.path.join(p.DESCARGAS, 'prex_apelacion.mp4')
LIVIANO = os.path.join(p.DESCARGAS, 'prex_apelacion_liviano.mp4')


def ver(segundos):
    """Pausa para que en el video se pueda leer la pantalla."""
    time.sleep(segundos)


def grabar(ancho, alto, destino=VIDEO_TEL):
    adb('shell', 'rm', '-f', destino)
    tam = ['--size', '720x%d' % (int(alto * 720 / ancho) // 16 * 16)]
    # Sin límite de tiempo si este Android lo acepta (0); si no, el máximo de siempre: 3 minutos.
    # Y si no acepta el tamaño, tamaño original.
    for limite, medida in (('0', tam), ('180', tam), ('0', []), ('180', [])):
        proc = subprocess.Popen(['adb', 'shell', 'screenrecord', '--bit-rate', '1200000', '--time-limit', limite]
                                + medida + [destino])
        time.sleep(2)
        if proc.poll() is None:
            return proc
    raise SystemExit('No pude empezar a grabar la pantalla')


def cortar(proc):
    adb('shell', 'pkill', '-INT', 'screenrecord')
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    time.sleep(2)                          # que Android termine de escribir el archivo


def achicar(video, liviano):
    """Dice cuánto pesa el video y, si hay ffmpeg, deja otro más chico."""
    if not os.path.exists(video):
        return
    print('Video: Descargas/%s (%.1f MB)' % (os.path.basename(video), os.path.getsize(video) / 1e6), flush=True)
    if shutil.which('ffmpeg'):
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-i', video, '-r', '24', '-c:v', 'libx264',
                        '-crf', '30', '-preset', 'veryfast', '-an', liviano], check=False)
        if os.path.exists(liviano):
            print('Más liviano: Descargas/%s (%.1f MB)' % (os.path.basename(liviano), os.path.getsize(liviano) / 1e6))


def mostrar_cuenta(cuenta, ancho, alto):
    """El N° de cuenta está en el perfil: toca el perfil, espera a que se lea y vuelve al inicio."""
    def se_ve(lista):
        return any(cuenta in re.sub(r'\D', '', t) for t, _, _, _ in lista)
    lista = textos()[0]
    if not se_ve(lista):
        perfil = [(x, y) for t, x, y, rid in lista if PERFIL.search(t) or PERFIL.search(rid)]
        x, y = perfil[0] if perfil else (int(ancho * 0.1), int(alto * 0.07))   # el ícono de arriba a la izquierda
        print('Toco el perfil en %d,%d' % (x, y), flush=True)
        adb('shell', 'input', 'tap', str(x), str(y))
    if not p.esperar(se_ve, 12, cada=1):
        p.vibrar(600)
        print('No llegué al N° de cuenta: tocá vos tu perfil y quedate quieto (te espero 60 s)…', flush=True)
        if not p.esperar(se_ve, 60, cada=1):
            print('No vi el N° de cuenta: sigo igual', flush=True)
            p.guardar_pantalla('video_prex_perfil')   # para ajustar dónde tocar
    else:
        print('Se ve el N° de cuenta', flush=True)
    ver(6)
    for _ in range(5):                     # volver al inicio de Prex (sin salir de la app)
        if any(t == 'Movimientos' for t, _, _, _ in textos()[0]):
            return
        adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        time.sleep(1.5)


def prex_al_frente(segundos=60):
    fin = time.time() + segundos
    while time.time() < fin:
        for linea in adb('shell', 'dumpsys', 'window').splitlines():
            if 'mCurrentFocus' in linea and p.PAQUETE in linea:
                return True
        time.sleep(1)
    return False


def bajar_hasta(fecha, monto, alto, abrir):
    objetivo = None
    for _ in range(40):
        filas = p.leer_lista(textos()[0])
        candidatas = [f for f in filas if f['fecha'] == fecha and abs(f['monto'] - monto) < 0.01]
        candidatas.sort(key=lambda f: 'mar' not in f['desc'].lower())   # primero la de "María"
        objetivo = candidatas[0] if candidatas else None
        if objetivo and alto * 0.3 <= objetivo['y'] <= alto * 0.8:
            break
        vista = [f for f in filas if alto * 0.3 <= f['y'] <= alto * 0.85]
        if vista and p.datetime.strptime(vista[-1]['fecha'], '%d/%m/%Y') < p.datetime.strptime(fecha, '%d/%m/%Y'):
            break                          # ya pasé la fecha y no hay fila con ese monto
        p.deslizar(True, alto)
        ver(1)
    ver(4)
    if abrir and objetivo and objetivo['y'] > 0:
        adb('shell', 'input', 'tap', str(objetivo['x']), str(objetivo['y']))
        if p.esperar(p.hay('Fecha y hora'), 15, cada=1):
            print('Detalle abierto: %s' % objetivo['desc'], flush=True)
            ver(7)
        adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        p.esperar(p.hay('Tus movimientos'), 15, cada=1)
        ver(2)
    elif abrir:
        print('No encontré una fila del %s por %s' % (fecha, monto), flush=True)
    p.deslizar(True, alto)                 # el día anterior también, para que se vea que no hay nada más
    ver(4)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fecha', required=True, help='dd/mm/aaaa de la orden')
    ap.add_argument('--monto', type=float, required=True, help='monto de la orden (para abrir esa fila)')
    ap.add_argument('--cuenta', required=True, help='tu N° de cuenta de Prex (para saber cuándo se ve)')
    ap.add_argument('--sin-detalle', action='store_true', help='no abrir el detalle de la fila')
    a = ap.parse_args()
    if not conectar():
        raise SystemExit('Sin ADB: tocá RECONECTAR en la notificación y probá de nuevo')
    if bloqueado():
        raise SystemExit('Teléfono bloqueado: desbloquealo y volvé a probar')
    ancho, alto = tamano_pantalla()
    cerrar_cortina()
    print('Grabando. No toques nada salvo la huella (y el N° de cuenta si te lo pide).', flush=True)
    proc = grabar(ancho, alto)
    try:
        adb('shell', 'am', 'start', '-a', 'android.intent.action.VIEW',
            '-d', 'https://www.google.com/search?q=fecha+y+hora+actual')
        ver(7)
        adb('shell', 'am', 'start', '-a', 'android.intent.action.VIEW', '-d', 'market://details?id=' + p.PAQUETE)
        ver(4)
        if not tocar('Abrir', intentos=8):
            print('No vi el botón Abrir de Play Store: abro Prex directo', flush=True)
            adb('shell', 'monkey', '-p', p.PAQUETE, '-c', 'android.intent.category.LAUNCHER', '1')
        if not prex_al_frente():               # Prex tarda en abrir
            raise SystemExit('Prex no abrió')
        time.sleep(1.5)
        cerrar_cortina()
        p.vibrar()
        print('Poné tu huella', flush=True)
        if not p.esperar_huella():             # toca el botón de la huella igual que prex.py
            p.guardar_pantalla('video_prex_fallo')
            raise SystemExit('Prex no llegó al inicio (¿huella?). Mandame Descargas/video_prex_fallo.xml')
        ver(2)
        mostrar_cuenta(re.sub(r'\D', '', a.cuenta), ancho, alto)
        if not tocar('Movimientos') or not p.esperar(p.hay('Tus movimientos'), 30):
            raise SystemExit('No pude entrar a Movimientos')
        ver(3)
        bajar_hasta(a.fecha, a.monto, alto, not a.sin_detalle)
    finally:
        cortar(proc)
        p.vibrar(300)
        time.sleep(0.6)
        p.vibrar(300)
    achicar(VIDEO, LIVIANO)
    p.avisar('Video Prex ✅', 'Listo en Descargas: prex_apelacion.mp4')


if __name__ == '__main__':
    main()
