#!/usr/bin/env python3
"""Vuelve a mandar a ntfy la tarjeta del comprobante en ARS más reciente sin confirmar (LEIDO), con los botones
de ahora. Sirve cuando la tarjeta no llegó, la deslizaste o salió antes de una actualización.

  python ~/bexo-scripts/telefono/reenviar_tarjeta.py
  python ~/bexo-scripts/telefono/reenviar_tarjeta.py 2     (las 2 últimas sin confirmar, hasta 5)

Usa WEBAPP_URL y ORDENES_TOKEN de ~/.subir-ordenes.env (los mismos de subir_ordenes.py).
"""
import json
import os
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from escuchar_ntfy import leer_env  # noqa: E402


def reenviar(cfg=None, abrir=urllib.request.urlopen, cuantas=1):
    cfg = cfg if cfg is not None else leer_env()
    if not cfg.get('WEBAPP_URL') or not cfg.get('ORDENES_TOKEN'):
        return '❌ Falta WEBAPP_URL u ORDENES_TOKEN en ~/.subir-ordenes.env'
    req = urllib.request.Request(cfg['WEBAPP_URL'], headers={'Content-Type': 'application/json'},
                                 data=json.dumps({'reenviarTarjeta': True, 'token': cfg['ORDENES_TOKEN'],
                                                  'cuantas': cuantas}).encode())
    try:
        with abrir(req, timeout=90) as r:
            d = json.loads(r.read().decode())
    except (OSError, ValueError) as e:
        return '❌ No pude hablar con la planilla (%s). Revisá la conexión y probá de nuevo.' % e
    if d.get('error'):
        return '❌ ' + d['error']
    return ('✅ ' if d.get('ok') else '⚠️ ') + d.get('msg', '')


def cuantas_de(args):
    """El número que le pasaste (1 a 5); sin número o si no es un número, 1."""
    try:
        return max(1, min(5, int(args[0])))
    except (IndexError, ValueError):
        return 1


if __name__ == '__main__':
    print(reenviar(cuantas=cuantas_de(sys.argv[1:])))
