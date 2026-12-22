#!/usr/bin/env python3
"""Graba de corrido (sin cortes) el video para una apelación P2P mostrando los movimientos de Mercado Pago.

  python ~/bexo-scripts/telefono/video_mercadopago.py --fecha 18/12/2026 --monto 1000 --cuenta TU_NUMERO

Qué queda en el video, en orden (es lo que piden en las apelaciones):
  1. Google "fecha y hora actual".
  2. Play Store en la página de Mercado Pago y el botón Abrir.
  3. El inicio de sesión: si pide la huella, la ponés vos.
  4. Tus datos y tu N° de cuenta: botón Ingresar, debajo del saldo. Después vuelve al inicio.
  5. Movimientos: baja despacio desde hoy hasta la fecha de la orden, abre el detalle de cada entrada de ese día con
     ese monto (para que se lea quién la mandó), vuelve y sigue hasta el día anterior.

Solo mira: "Ingresar" se toca únicamente para ver los datos de la cuenta, y nada que mueva plata.
Deja Descargas/mercadopago_apelacion.mp4 y, si hay ffmpeg, mercadopago_apelacion_liviano.mp4.
Si algo falla, guarda la pantalla en Descargas/video_mp_fallo.xml.
"""
import argparse
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import video_prex as v  # noqa: E402  (agrega la raíz y facturacion/ al path)
import mercadopago as mp  # noqa: E402
from okx_ordenes import adb, bloqueado, cerrar_cortina, conectar, tamano_pantalla, textos, tocar  # noqa: E402

NOMBRE = 'mercadopago_apelacion'
INGRESAR = re.compile(r'^Ingresar\b', re.I)
MAX_DETALLES = 3


def fallar(motivo):
    mp.guardar_pantalla('video_mp_fallo')
    raise SystemExit(motivo + '. Mandame Descargas/video_mp_fallo.xml')


def saldo(lista):
    return next(((x, y) for t, x, y, _ in lista if t.startswith('Saldo,') and y > 0), None)


def esperar_inicio(segundos):
    """Espera el inicio de Mercado Pago. Mira que la pantalla sea de esa app: Play Store también tiene "Cerrar"."""
    fin = time.time() + segundos
    while time.time() < fin:
        lista, xml = textos()
        if 'package="%s"' % mp.PAQUETE in xml and not mp.cerrar_publicidad(lista) and saldo(lista):
            return lista
        time.sleep(2)
    return None


def boton_ingresar(lista, alto):
    """El "Ingresar" más cercano por debajo del saldo (una publicidad puede tener otro, más lejos)."""
    s = saldo(lista)
    debajo = [(y, x) for t, x, y, _ in lista if s and INGRESAR.match(t) and s[1] < y < s[1] + alto * 0.3]
    return min(debajo)[::-1] if debajo else None


def mostrar_cuenta(cuenta, alto):
    def se_ve(lista):
        return cuenta in re.sub(r'\D', '', ''.join(t for t, _, _, _ in lista))
    boton = boton_ingresar(textos()[0], alto)
    if boton:
        adb('shell', 'input', 'tap', str(boton[0]), str(boton[1]))
    if not boton or not mp.esperar(se_ve, 20, cada=1):
        mp.guardar_pantalla('video_mp_cuenta')            # para ajustar dónde tocar
        mp.vibrar(600)
        print('No llegué al N° de cuenta: abrilo vos y quedate quieto (te espero 40 s)…', flush=True)
        if not mp.esperar(se_ve, 40, cada=1):
            fallar('No vi el N° de cuenta, y sin eso el video no sirve')
    print('Se ve el N° de cuenta', flush=True)
    v.ver(6)
    for _ in range(4):
        adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
        if esperar_inicio(8):
            return
    fallar('No pude volver al inicio de Mercado Pago')


def deslizar(alto, abajo=True):
    y1, y2 = (0.75, 0.4) if abajo else (0.4, 0.75)
    adb('shell', 'input', 'swipe', '540', str(int(alto * y1)), '540', str(int(alto * y2)), '800')
    v.ver(2)


def mostrar_movimientos(fecha, monto, alto, detalle):
    """Baja despacio hasta pasar `fecha`, abriendo las entradas de ese día por ese monto. Devuelve cuántas abrió."""
    vistas, abiertas = set(), 0
    for _ in range(80):
        filas = mp.leer_lista(textos()[0])
        en_pantalla = [i for i, f in enumerate(filas) if alto * 0.2 <= f['y'] <= alto * 0.85]
        iguales, pendiente = {}, None
        for i, f in enumerate(filas):
            k = (f['hora'], f['nombre'])
            if f['fecha'] == fecha and abs(f['monto'] - monto) < 0.01:
                iguales[k] = iguales.get(k, 0) + 1
                if pendiente is None and k + (iguales[k],) not in vistas:
                    pendiente = (i, k + (iguales[k],))
        if detalle and pendiente and pendiente[0] in en_pantalla and abiertas < MAX_DETALLES:
            f = filas[pendiente[0]]
            vistas.add(pendiente[1])
            v.ver(3)                                      # la fila en la lista, antes de abrirla
            adb('shell', 'input', 'tap', str(f['x']), str(f['y']))
            if mp.esperar(lambda l: bool(l) and not mp.en_lista(l), 10, cada=1):
                abiertas += 1
                print('Detalle abierto: %s' % f['nombre'], flush=True)
                v.ver(8)
                adb('shell', 'input', 'keyevent', 'KEYCODE_BACK')
                if not mp.esperar(mp.en_lista, 15, cada=1):
                    fallar('No volví a la lista de movimientos')
                v.ver(2)
            else:
                print('El detalle de %s no abrió: queda la fila en la lista' % f['nombre'], flush=True)
            continue
        if any(filas[i]['fecha'] < fecha for i in en_pantalla):
            v.ver(4)                                      # ya se ve el día anterior: está todo el día de la orden
            return abiertas
        # Al volver de un detalle la lista puede quedar más abajo que lo que falta mostrar.
        subir = detalle and pendiente and en_pantalla and pendiente[0] < en_pantalla[0] and abiertas < MAX_DETALLES
        deslizar(alto, abajo=not subir)
    fallar('Bajé mucho y no pasé el %s' % fecha.strftime('%d/%m/%Y'))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--fecha', required=True, help='dd/mm/aaaa de la orden')
    ap.add_argument('--monto', type=float, required=True, help='monto de la orden (para abrir esas filas)')
    ap.add_argument('--cuenta', required=True, help='tu N° de cuenta de Mercado Pago (para saber cuándo se ve)')
    ap.add_argument('--sin-detalle', action='store_true', help='no abrir el detalle de las filas')
    a = ap.parse_args()
    fecha = datetime.strptime(a.fecha, '%d/%m/%Y').date()
    if not conectar():
        raise SystemExit('Sin ADB: tocá RECONECTAR en la notificación y probá de nuevo')
    if bloqueado():
        raise SystemExit('Teléfono bloqueado: desbloquealo y volvé a probar')
    ancho, alto = tamano_pantalla()
    adb('shell', 'am', 'force-stop', mp.PAQUETE)          # que arranque de cero, en el inicio
    cerrar_cortina()
    print('Grabando. No toques nada, salvo la huella si la pide.', flush=True)
    proc = v.grabar(ancho, alto, '/sdcard/Download/%s.mp4' % NOMBRE)
    completo = False
    try:
        adb('shell', 'am', 'start', '-a', 'android.intent.action.VIEW',
            '-d', 'https://www.google.com/search?q=fecha+y+hora+actual')
        v.ver(7)
        adb('shell', 'am', 'start', '-a', 'android.intent.action.VIEW', '-d', 'market://details?id=' + mp.PAQUETE)
        v.ver(4)
        if not tocar('Abrir', intentos=8):
            fallar('No vi el botón Abrir en Play Store')
        mp.vibrar()
        if not esperar_inicio(120):
            fallar('Mercado Pago no llegó al inicio (¿huella?)')
        v.ver(2)
        mostrar_cuenta(re.sub(r'\D', '', a.cuenta), alto)
        mp.ir_a_la_lista()
        v.ver(3)
        n = mostrar_movimientos(fecha, a.monto, alto, not a.sin_detalle)
        print('Entradas de ese monto abiertas: %d' % n, flush=True)
        completo = proc.poll() is None                    # si Android la cortó antes, el final no quedó
        if not completo:
            print('⚠️ Android cortó la grabación antes del final (tope de 3 minutos)', flush=True)
    finally:
        v.cortar(proc)
        mp.vibrar(300)
        time.sleep(0.6)
        mp.vibrar(300)
        if not completo:
            print('⚠️ El video quedó INCOMPLETO: no lo mandes.', flush=True)
    v.achicar(os.path.join(mp.DESCARGAS, NOMBRE + '.mp4'), os.path.join(mp.DESCARGAS, NOMBRE + '_liviano.mp4'))
    if completo:
        mp.avisar('Video Mercado Pago ✅', 'Listo en Descargas: %s.mp4' % NOMBRE)


if __name__ == '__main__':
    main()
