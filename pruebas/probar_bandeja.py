#!/usr/bin/env python3
"""Prueba sin VPS el webhook de la bandeja (vps/webhook_bandeja.py) y la recuperación paginada
(vps/bandeja/recuperar_whatsapp.py), contra un WAHA y una Supabase falsos en localhost.

  python3 pruebas/probar_bandeja.py
"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'vps'))
sys.path.insert(0, os.path.join(RAIZ, 'vps', 'bandeja'))
import webhook_bandeja as wb  # noqa: E402
import recuperar_whatsapp as rw  # noqa: E402

fallas = 0


def ver(nombre, ok):
    global fallas
    print(('✅ ' if ok else '❌ ') + nombre)
    fallas += 0 if ok else 1


# ---- webhook: la planilla nunca se toca ----
PLANILLA = {'url': 'https://script.google.com/macros/s/x/exec', 'events': ['message.any', 'message.reaction']}
URL = 'https://p.supabase.co/functions/v1/bandeja'
con = wb.hooks_nuevos([PLANILLA], 'aplicar', URL, 'tok')
ver('aplicar agrega la bandeja y deja la planilla igual', con[0] == PLANILLA and len(con) == 2 and con[1]['url'] == URL)
ver('la bandeja manda el token en un encabezado', con[1]['customHeaders'] == [{'name': 'x-bandeja-token', 'value': 'tok'}])
ver('pocos reintentos (no acumula si Supabase no contesta)', con[1]['retries']['attempts'] <= 3)
ver('aplicar dos veces no la duplica', wb.hooks_nuevos(con, 'aplicar', URL, 'tok') == con)
ver('volver deja solo la planilla', wb.hooks_nuevos(con, 'volver', URL, 'tok') == [PLANILLA])

# ---- recuperación: pagina, frena en el chat viejo, manda con _chat y _nombre ----
DESDE = 1798674300   # 2026-12-30 20:45 ART
CHATS = [{'id': {'_serialized': 'c%d@c.us' % i}, 'name': 'Chat %d' % i, 'conversationTimestamp': DESDE + 1000 - i * 10}
         for i in range(25)] + [{'id': 'viejo@c.us', 'name': 'Viejo', 'conversationTimestamp': DESDE - 50}]
pedidos, recibido = [], []


class Falso(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        pedidos.append(u.path)
        if u.path.endswith('/chats'):
            o, n = int(q['offset'][0]), int(q['limit'][0])
            return self.responder(CHATS[o:o + n])
        self.responder([{'id': 'm-' + u.path.split('/')[4], 'body': 'hola', 'timestamp': DESDE + 5}])

    def do_POST(self):
        filas = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        recibido.extend(filas)
        self.responder({'guardados': len(filas)})


srv = HTTPServer(('127.0.0.1', 0), Falso)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = 'http://127.0.0.1:%d' % srv.server_port
rw.WAHA, rw.PAUSA_S, rw.memoria_mb = base, 0, lambda: 500
rw.leer_env = lambda ruta, clave: base + '/bandeja' if clave == 'BANDEJA_URL' else 'x'
rw.main(['2026-12-30 20:45'])
listas = [p for p in pedidos if p.endswith('/chats')]
ver('pide los chats de a 20 (2 páginas para 25 recientes)', len(listas) == 2)
ver('no pide mensajes del chat viejo', not any('viejo' in p for p in pedidos))
ver('manda un mensaje por cada chat reciente', len(recibido) == 25)
ver('cada mensaje lleva su chat y su nombre', recibido[0]['_chat'] == 'c0@c.us' and recibido[0]['_nombre'] == 'Chat 0')

rw.memoria_mb = lambda: 100
try:
    rw.main(['2026-12-30 20:45'])
    ver('con poca memoria no arranca', False)
except SystemExit as e:
    ver('con poca memoria no arranca', 'no arranco' in str(e))
srv.shutdown()
sys.exit(1 if fallas else 0)
