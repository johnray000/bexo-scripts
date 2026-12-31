#!/usr/bin/env python3
"""La bandeja central por webhook: WAHA le manda cada mensaje a la función `bandeja` de Supabase, una sola vez y al
llegar. No hace falta leer los chats cada tanto, ni levantar contenedores (lo que colgó el VPS el 30/12).

  python3 webhook_bandeja.py           muestra los webhooks de la sesión (no cambia nada)
  python3 webhook_bandeja.py aplicar   agrega el webhook de la bandeja (el de la planilla no se toca)
  python3 webhook_bandeja.py volver    saca solo el webhook de la bandeja

Desde el teléfono, sin copiar nada al VPS:
  ssh <vps> python3 - aplicar < ~/bexo-scripts/vps/webhook_bandeja.py

Lee BANDEJA_URL y BANDEJA_TOKEN de ~/bandeja/bandeja.env, y la clave de WAHA de ~/waha.env.
Pocos reintentos (3, cada 10 s): si Supabase no contesta, WAHA no se queda acumulando envíos. Lo que se pierda se
recupera con bandeja/recuperar_whatsapp.py. WAHA reinicia la sesión unos segundos al guardar: hacerlo en un rato
tranquilo. Python 3.8, sin librerías extra.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

WAHA = os.environ.get('WAHA', 'http://localhost:8080')
SESION = 'default'
ENV_BANDEJA = os.path.expanduser('~/bandeja/bandeja.env')
REINTENTOS = {'policy': 'constant', 'delaySeconds': 10, 'attempts': 3}


def leer_env(ruta, clave):
    try:
        for linea in open(os.path.expanduser(ruta)):
            if linea.strip().startswith(clave + '='):
                return linea.split('=', 1)[1].strip().strip('"\'')
    except OSError:
        pass
    return os.environ.get(clave, '')


def api(metodo, ruta, cuerpo=None, espera=20):
    datos = json.dumps(cuerpo).encode() if cuerpo is not None else None
    req = urllib.request.Request(WAHA + ruta, data=datos, method=metodo,
                                 headers={'X-Api-Key': leer_env('~/waha.env', 'API_KEY'),
                                          'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=espera) as r:
            t = r.read().decode('utf-8', 'replace')
            return r.status, (json.loads(t) if t.strip().startswith(('{', '[')) else t)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def es_bandeja(h, url):
    return bool(url) and (h.get('url') or '').rstrip('/') == url.rstrip('/')


def webhook_bandeja(url, token):
    return {'url': url, 'events': ['message.any'], 'retries': dict(REINTENTOS),
            'customHeaders': [{'name': 'x-bandeja-token', 'value': token}]}


def hooks_nuevos(hooks, accion, url, token):
    """Los webhooks después de aplicar/volver. Los demás (la planilla) quedan exactamente iguales."""
    otros = [h for h in hooks if not es_bandeja(h, url)]
    return otros + [webhook_bandeja(url, token)] if accion == 'aplicar' else otros


def main(args):
    accion = args[0] if args else 'ver'
    if accion not in ('ver', 'aplicar', 'volver'):
        sys.exit(__doc__)
    url, token = leer_env(ENV_BANDEJA, 'BANDEJA_URL'), leer_env(ENV_BANDEJA, 'BANDEJA_TOKEN')
    if accion == 'aplicar' and not (url and token):
        sys.exit('❌ Falta BANDEJA_URL o BANDEJA_TOKEN en %s. No cambio nada.' % ENV_BANDEJA)
    c, ses = api('GET', '/api/sessions/%s' % SESION)
    if c != 200 or not isinstance(ses, dict):
        sys.exit('❌ No pude leer la sesión de WAHA (código %s): %s' % (c, str(ses)[:200]))
    config = ses.get('config') or {}
    hooks = config.get('webhooks') or []
    if not any('script.google' in (h.get('url') or '') for h in hooks):
        sys.exit('❌ No encuentro el webhook de la planilla en la sesión. Por las dudas no cambio nada.')
    for h in hooks:
        quien = 'bandeja' if es_bandeja(h, url) else 'planilla' if 'script.google' in (h.get('url') or '') else 'otro'
        print('%-8s %s…  eventos: %s' % (quien, (h.get('url') or '')[:50], ', '.join(h.get('events') or [])))
    if accion == 'ver':
        return
    nuevos = hooks_nuevos(hooks, accion, url, token)
    if json.dumps(nuevos, sort_keys=True) == json.dumps(hooks, sort_keys=True):
        print('Ya estaba así: no cambio nada.')
        return
    config['webhooks'] = nuevos
    c, r = api('PUT', '/api/sessions/%s' % SESION, {'name': SESION, 'config': config}, espera=60)
    if c not in (200, 201):
        sys.exit('❌ WAHA no aceptó el cambio (código %s): %s' % (c, str(r)[:300]))
    print('▶ Guardado. Esperando que la sesión vuelva…')
    for _ in range(30):
        time.sleep(2)
        c, ses = api('GET', '/api/sessions/%s' % SESION)
        if isinstance(ses, dict) and ses.get('status') == 'WORKING':
            n = len((ses.get('config') or {}).get('webhooks') or [])
            print('✅ Sesión WORKING, %d webhook(s). Bandeja: %s' % (n, 'prendida' if accion == 'aplicar' else 'apagada'))
            return
    sys.exit('⚠️ La sesión no volvió a WORKING en 60 s: revisá con vps/diagnostico.py')


if __name__ == '__main__':
    main(sys.argv[1:])
