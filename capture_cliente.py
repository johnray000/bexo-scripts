#!/usr/bin/env python3
"""El capture del pago le llega al cliente por WhatsApp, solo (29/12, pedido de john).

Lo usan mercantil_pago.py y mercantil_transferencia.py cuando la app muestra el pago EXITOSO (nunca con la pantalla
roja de error): sacan la captura de la pantalla, la guardan en Descargas y la mandan al Apps Script
(doPost {captureCliente}, con ORDENES_TOKEN, como los datos de la cuenta), que la manda por WAHA al teléfono del
cliente del comprobante. La foto nunca pasa por ntfy (es público).

A mano (manda una captura de la pantalla de ahora al cliente de ese comprobante):
  python ~/bexo-scripts/capture_cliente.py MOV-20261229-...
"""
import base64
import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

ENV_PLANILLA = os.path.expanduser('~/.subir-ordenes.env')   # WEBAPP_URL y ORDENES_TOKEN (como subir_ordenes.py)
PNG = b'\x89PNG'


def leer_env(env=ENV_PLANILLA):
    cfg = {}
    with open(env) as f:
        for linea in f:
            if '=' in linea and not linea.startswith('#'):
                k, v = linea.split('=', 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    return cfg


def sacar_captura(nombre, carpeta=None, crudo=None):
    """La pantalla de ahora en PNG. Queda en Descargas/<nombre>_HHMMSS.png. Devuelve (bytes, ruta) o (None, '')."""
    import binance_orden as b
    datos = crudo() if crudo else b.adb_bytes('exec-out', 'screencap', '-p', espera=20)
    if not datos or not datos.startswith(PNG):
        return None, ''
    ruta = os.path.join(carpeta or b.LOG_DIR, '%s_%s.png' % (nombre, time.strftime('%H%M%S')))
    try:
        with open(ruta, 'wb') as f:
            f.write(datos)
    except OSError:
        ruta = ''
    return datos, ruta


def mandar(mov, png, origen, env=ENV_PLANILLA, abrir=None):
    """Le pide al Apps Script que mande la foto al cliente del comprobante mov ("MOV-…" o "MOV-…#2" en un reparto).
    Devuelve (True, 'enviado') o (False, motivo en palabras)."""
    if not mov:
        return False, 'sin comprobante (pago a mano): mandalo vos'
    if not png:
        return False, 'no pude sacar la captura'
    try:
        cfg = leer_env(env)
        cuerpo = json.dumps({'captureCliente': mov, 'origen': origen, 'token': cfg['ORDENES_TOKEN'],
                             'imagen': base64.b64encode(png).decode()}).encode()
        req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
        with (abrir or urllib.request.urlopen)(req, timeout=60) as resp:
            d = json.loads(resp.read().decode())
    except (OSError, ValueError, KeyError) as e:
        return False, 'no llegué a la planilla (%s)' % e
    if d.get('ok'):
        return True, d.get('estado') or 'enviado'
    return False, d.get('error') or 'la planilla no dijo por qué'


def revisar(mov, foto, monto, env=ENV_PLANILLA, abrir=None):
    """La planilla lee la imagen (la misma lectura de los comprobantes): ¿es un comprobante por esos Bs?
    Devuelve (True, '') o (False, motivo en palabras). No manda nada al cliente."""
    try:
        cfg = leer_env(env)
        cuerpo = json.dumps({'captureCliente': mov, 'revisar': True, 'monto': monto, 'token': cfg['ORDENES_TOKEN'],
                             'imagen': base64.b64encode(foto).decode()}).encode()
        req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
        with (abrir or urllib.request.urlopen)(req, timeout=90) as resp:
            d = json.loads(resp.read().decode())
    except (OSError, ValueError, KeyError) as e:
        return False, 'no pude leerlo (%s)' % e
    return (True, '') if d.get('ok') else (False, d.get('error') or 'no pude leerlo')


def candidatos(monto, env=ENV_PLANILLA, abrir=None):
    """De qué cliente puede ser una venta hecha a mano por esos Bs: hasta 3 {id, nombre, bs, hora, fin}. None si no
    pude preguntarle a la planilla."""
    try:
        cfg = leer_env(env)
        cuerpo = json.dumps({'captureCliente': '-', 'candidatos': monto, 'token': cfg['ORDENES_TOKEN']}).encode()
        req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
        with (abrir or urllib.request.urlopen)(req, timeout=60) as resp:
            d = json.loads(resp.read().decode())
    except (OSError, ValueError, KeyError):
        return None
    return d.get('clientes') if d.get('ok') else None


def capture_al_cliente(mov, origen, nombre='capture', crudo=None, abrir=None, env=ENV_PLANILLA):
    """Saca la captura y la manda. Devuelve la línea para el aviso de ntfy (sin datos del cliente)."""
    png, ruta = sacar_captura(nombre, crudo=crudo)
    ok, motivo = mandar(mov, png, origen, env=env, abrir=abrir)
    if ok:
        return '📤 Capture enviado al cliente' + (' (ya se lo había mandado)' if motivo == 'ya enviado' else '')
    donde = ' Está en Descargas/%s.' % os.path.basename(ruta) if ruta else ''
    return '⚠️ No le mandé el capture al cliente: %s.%s' % (motivo, donde)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    import binance_orden as b
    if not b.conectar():
        sys.exit('No hay ADB: tocá RECONECTAR')
    print(capture_al_cliente(sys.argv[1], 'a mano'))
