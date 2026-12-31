#!/usr/bin/env python3
"""Pasa a la bandeja (Supabase) los mensajes de WhatsApp desde una fecha, de a poco, para no cargar a WAHA.

  python3 recuperar_whatsapp.py "2026-12-30 20:45"     desde esa hora (Argentina) hasta ahora
  python3 recuperar_whatsapp.py "2026-12-30 20:45" ver  solo cuenta qué chats y mensajes pasaría (no manda nada)

Desde el teléfono, sin copiar nada al VPS (un python3 de ~15 MB, sin docker):
  ssh <vps> python3 - "2026-12-30 20:45" < ~/bexo-scripts/vps/bandeja/recuperar_whatsapp.py

Frenos: no arranca con menos de 250 MB disponibles; pide los chats de a 20 (los más recientes primero) y frena en el
primero más viejo que la fecha; 1 s de pausa entre chat y chat; corta si WAHA tarda más de 20 s. Los repetidos no se
guardan dos veces (la función hace upsert por id). Lee ~/waha.env y ~/bandeja/bandeja.env. Python 3.8, sin librerías.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

WAHA = os.environ.get('WAHA', 'http://localhost:8080')
SESION = 'default'
TZ = timezone(timedelta(hours=-3))
PAGINA, PAUSA_S, MINIMO_MB = 20, 1.0, 250


def leer_env(ruta, clave):
    try:
        for linea in open(os.path.expanduser(ruta)):
            if linea.strip().startswith(clave + '='):
                return linea.split('=', 1)[1].strip().strip('"\'')
    except OSError:
        pass
    return os.environ.get(clave, '')


def memoria_mb():
    for linea in open('/proc/meminfo'):
        if linea.startswith('MemAvailable'):
            return int(linea.split()[1]) // 1024
    return 0


def waha(ruta):
    req = urllib.request.Request(WAHA + ruta, headers={'X-Api-Key': leer_env('~/waha.env', 'API_KEY'),
                                                        'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def enviar(filas):
    req = urllib.request.Request(leer_env('~/bandeja/bandeja.env', 'BANDEJA_URL'), data=json.dumps(filas).encode(),
                                 headers={'Content-Type': 'application/json',
                                          'x-bandeja-token': leer_env('~/bandeja/bandeja.env', 'BANDEJA_TOKEN')})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r).get('guardados', 0)


def chats_desde(desde):
    """Los chats con actividad desde `desde`, pidiendo de a PAGINA. Para en el primero más viejo."""
    offset = 0
    while True:
        lote = waha('/api/%s/chats?limit=%d&offset=%d&sortBy=conversationTimestamp&sortOrder=desc'
                    % (SESION, PAGINA, offset)) or []
        for c in lote:
            ts = c.get('conversationTimestamp') or c.get('timestamp') or 0
            if ts and ts < desde:
                return
            yield c
        if len(lote) < PAGINA:
            return
        offset += PAGINA
        time.sleep(PAUSA_S)


def main(args):
    if not args:
        sys.exit(__doc__)
    desde = int(datetime.strptime(args[0], '%Y-%m-%d %H:%M').replace(tzinfo=TZ).timestamp())
    solo_ver = len(args) > 1 and args[1] == 'ver'
    if memoria_mb() < MINIMO_MB:
        sys.exit('❌ Al VPS le quedan %d MB: no arranco (mínimo %d). Probá más tarde.' % (memoria_mb(), MINIMO_MB))
    chats = mensajes = guardados = 0
    for c in chats_desde(desde):
        if memoria_mb() < MINIMO_MB - 50:
            print('⚠️ La memoria bajó a %d MB: freno acá. Lo que falta, en otra corrida.' % memoria_mb())
            break
        cid = c['id'].get('_serialized') if isinstance(c.get('id'), dict) else c.get('id')
        if not cid or cid == 'status@broadcast':
            continue
        time.sleep(PAUSA_S)
        msgs = waha('/api/%s/chats/%s/messages?limit=100&downloadMedia=false&filter.timestamp.gte=%d'
                    % (SESION, urllib.parse.quote(cid), desde)) or []
        filas = [dict(m, _chat=cid, _nombre=c.get('name')) for m in msgs]
        chats += 1
        mensajes += len(filas)
        if filas and not solo_ver:
            guardados += enviar(filas)
        print('%s · %d' % (c.get('name') or cid.split('@')[0], len(filas)))
    print('%s: %d chats, %d mensajes%s' % ('Vería' if solo_ver else 'Listo', chats, mensajes,
                                           '' if solo_ver else ', %d guardados' % guardados))


if __name__ == '__main__':
    main(sys.argv[1:])
