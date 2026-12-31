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
import http.client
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


def pedir(datos, env, abrir, espera):
    cfg = leer_env(env)
    cuerpo = json.dumps(dict(datos, token=cfg['ORDENES_TOKEN'])).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    with (abrir or urllib.request.urlopen)(req, timeout=espera) as resp:
        return json.loads(resp.read().decode())


def mandar(mov, png, origen, env=ENV_PLANILLA, abrir=None, denuevo=False, monto=0, desde=0):
    """Le pide al Apps Script que mande la foto al cliente del comprobante mov ("MOV-…" o "MOV-…#2" en un reparto).
    (True, 'enviado') · (False, motivo): seguro que no salió · (None, 'enviando' | 'duda' | motivo): no se sabe, puede
    estar saliendo. (True, 'a mano') y (None, 'quiza'): con monto y desde, si ya se lo mandó john. Con None no hay que decir que no se mandó ni mandarla otra vez sin preguntar antes estado()."""
    if not mov:
        return False, 'sin comprobante (pago a mano): mandalo vos'
    if not png:
        return False, 'no pude sacar la captura'
    datos = {'captureCliente': mov, 'origen': origen, 'imagen': base64.b64encode(png).decode()}
    if monto and desde:
        datos.update(monto=monto, desde=int(desde))
    if denuevo:
        datos['denuevo'] = True
    try:
        d = pedir(datos, env, abrir, 60)
    except (FileNotFoundError, KeyError) as e:
        return False, 'no llegué a la planilla (%s)' % e
    except (OSError, ValueError, http.client.HTTPException) as e:
        return None, 'la planilla no contestó (%s)' % e
    if d.get('ok'):
        return True, d.get('estado') or 'enviado'
    if d.get('estado'):
        return None, d['estado']
    return False, d.get('error') or 'la planilla no dijo por qué'


def estado(mov, env=ENV_PLANILLA, abrir=None, monto=0, desde=0, espera=40):
    """¿Qué pasó con ese envío? 'enviado', 'a mano' (se lo mandó john), 'quiza' (una foto suya que no se pudo leer), 'enviando', 'duda', 'nada' o None (la planilla no contesta)."""
    try:
        datos = {'captureCliente': mov, 'consultar': True}
        if monto and desde:
            datos.update(monto=monto, desde=int(desde))
        e = pedir(datos, env, abrir, espera).get('estado')
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return None
    return 'enviado' if e == 'ya enviado' else e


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
    except (OSError, ValueError, KeyError, http.client.HTTPException) as e:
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
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        return None
    return d.get('clientes') if d.get('ok') else None


def capture_al_cliente(mov, origen, nombre='capture', crudo=None, abrir=None, env=ENV_PLANILLA, esperar=time.sleep):
    """Saca la captura y la manda. Devuelve la línea para el aviso de ntfy (sin datos del cliente)."""
    png, ruta = sacar_captura(nombre, crudo=crudo)
    ok, motivo = mandar(mov, png, origen, env=env, abrir=abrir)
    for _ in range(4):
        if ok is not None or motivo == 'duda':
            break
        esperar(10)                                # la planilla está lenta: pregunta antes de volver a mandar
        motivo = estado(mov, env=env, abrir=abrir) or motivo
        if motivo == 'enviado':
            ok = True
        elif motivo == 'nada':
            ok, motivo = mandar(mov, png, origen, env=env, abrir=abrir)
    if ok:
        return '📤 Capture enviado al cliente' + (' (ya se lo había mandado)' if motivo == 'ya enviado' else '')
    donde = ' Está en Descargas/%s.' % os.path.basename(ruta) if ruta else ''
    if ok is None:
        return '❓ No sé si al cliente le llegó el capture: la planilla no me confirmó. Fijate en su chat.' + donde
    return '⚠️ No le mandé el capture al cliente: %s.%s' % (motivo, donde)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    import binance_orden as b
    if not b.conectar():
        sys.exit('No hay ADB: tocá RECONECTAR')
    print(capture_al_cliente(sys.argv[1], 'a mano'))
