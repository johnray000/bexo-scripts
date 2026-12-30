#!/usr/bin/env python3
"""Escucha los comandos de ntfy (tema ~/.bexo-ntfy + '-cmd') y corre lo que llega. Dejalo corriendo en una sesión
de Termux (con termux-wake-lock para que Android no lo duerma):

  python ~/bexo-scripts/telefono/escuchar_ntfy.py

Entiende estos comandos:
- el link de un anuncio de Binance (lo manda el botón "Armar en Binance" de la pre-orden en ntfy, apps-script/21_Ntfy.gs)
  → binance_orden.py arma la orden en la app (nunca la coloca);
- "mercantil <id>" (botones "📲 PM Mercantil" y "🏦 Transf Mercantil" de la tarjeta) → le pide al Apps Script los datos de ese
  comprobante (con WEBAPP_URL y ORDENES_TOKEN de ~/.subir-ordenes.env; por ntfy no viaja ningún dato del cliente) y
  corre mercantil_pago.py (Pago Móvil) o mercantil_transferencia.py (cuenta), que llegan hasta tu huella. Un comprobante ya pagado no se vuelve a pagar;
- "subir-ordenes" (lo manda el botón "Actualizar ahora" de la Brújula P2P) → telefono/subir.sh sube ya las órdenes.
- "cotejar-mercantil" (botón "Leer Mercantil" de la Brújula, o "🔁 Cotejar de nuevo" de su aviso) →
  mercantil_movimientos.py lee los movimientos de Mercantil (con tu huella) y los coteja con remesas y P2P.
  Con dos fechas ("cotejar-mercantil 15/12/2026 17/12/2026", "Otros días") busca además esos días.
- "anuncios-bybit" (lo manda el VPS cada 10 min) → bybit_ordenes.py --anuncios: el estado de tus anuncios de Bybit,
  para que "Qué anuncio mover ahora" no muestre uno que ya apagaste. Sin notificación.
- "sonar" o "sonar venta" (botón "Hacer sonar el teléfono" de la Brújula, o escrito a mano en el tema -cmd desde
  ntfy) → suena la alarma de compra (o la de venta) al máximo, varias veces, para encontrar el teléfono.
Comandos de hace más de MAX_EDAD_S se ignoran: una orden vieja ya no sirve. De a uno: mientras arma una orden, los
que llegan esperan su turno (y si para entonces son viejos, se ignoran).
"""
import fcntl
import json
import os
import queue
import re
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # bexo_ntfy, mercantil_pago
from bexo_ntfy import NTFY_URL, botones_orden, publicar, secuencia, tema  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG = os.path.expanduser('~/binance_orden.log')
MAX_EDAD_S = 120
# 21/12 ("dice armando y nunca abre"): si el teléfono estaba ocupado (otra orden, un pago, el cotejo de Mercantil),
# la orden espera su turno hasta MAX_ESPERA_COLA_S y se avisa enseguida que está esperando. Antes se tiraba como "vieja"
# con un aviso silencioso y la notificación "Armando" quedaba para siempre.
MAX_ESPERA_COLA_S = 300
OCUPADO = ['']   # qué está haciendo el teléfono ahora ('' = nada)
LINK_BINANCE = re.compile(r'^https://c2c\.binance\.com/\S*[?&]code=\d+\S*$')
CMD_MERCANTIL = re.compile(r'^mercantil ([\w.:-]{1,80}(?:#\d{1,2})?)$')   # "#2": pago 2 de un reparto
LOG_MERCANTIL = os.path.expanduser('~/mercantil_pago.log')
ENV = os.path.expanduser('~/.subir-ordenes.env')


CANDADO = os.path.expanduser('~/.escuchar_ntfy.lock')

# 30/12: el capture de las ventas de Binance (capture_binance.py). Los botones de sus avisos mandan "ya", "enviar",
# "otra" o "c1" (el cliente de una venta hecha a mano); "mirar" lo pone vigilar_ventas en la misma cola, así nunca se pisa con una orden o un pago en curso.
CMD_CAPTURE = re.compile(r'^capture-binance ([\w.:-]{1,80}(?:#\d{1,2})?) (mirar|ya|enviar|otra|c[1-3])$')
LOG_CAPTURE = os.path.expanduser('~/capture_binance.log')
CAPTURE_EN_COLA = set()


def correr_capture(mov, que, correr=subprocess.run):
    try:
        with open(LOG_CAPTURE, 'a') as log:
            correr([sys.executable, os.path.join(RAIZ, 'capture_binance.py'), mov, que], stdout=log,
                   stderr=subprocess.STDOUT, timeout=300)
    finally:
        CAPTURE_EN_COLA.discard(mov)


def vigilar_ventas(cola):
    """Mira tus órdenes por la API: si realizaste la que armaste, si ya la pagaron, la liberaste o se canceló; y si
    liberaste una venta hecha a mano."""
    import capture_binance as cb
    from alerta_compras import anuncios_conocidos
    from subir_ordenes import leer_env as env_ordenes
    ultimo_error, seguidos, activa = '', 0, False
    while True:
        try:
            ordenes = cb.ordenes_de_binance(env_ordenes())
            activa = cb.en_curso(ordenes)
            for mov in cb.mirar(ordenes):
                if mov not in CAPTURE_EN_COLA:
                    CAPTURE_EN_COLA.add(mov)
                    cola.put(({'message': 'capture-binance %s mirar' % mov, 'time': time.time()}, time.time()))
            cb.manuales(ordenes, mia=lambda o: anuncios_conocidos().get(str(o.get('advNo'))) == 'MAKER')
            ultimo_error, seguidos = '', 0
        except (Exception, SystemExit) as e:  # noqa: BLE001  (sin internet o Binance caído: la próxima vuelta)
            if str(e) != ultimo_error:
                ultimo_error = str(e)
                print('%s ventas de Binance: %s' % (hora(), ultimo_error[:200]), flush=True)
            seguidos += 1
            if seguidos == 8 and cb.leer_ventas():     # 2 min sin poder mirar, con una venta en curso
                publicar('⚠️ No puedo ver tus órdenes de Binance', 'Hace 2 min que falla. Sigo probando; mientras tanto, '
                         'el capture mandalo vos.', 4, secuencia='ventas-binance')
        time.sleep(cb.CADA_S if activa or cb.leer_ventas() else cb.CADA_SIN_VENTAS_S)


def quedarme_solo(ruta=CANDADO, espera_s=10):
    """20/12: había dos escuchando a la vez: la misma orden se armó dos veces y los dos recorridos se pisaron en la
    pantalla. El que arranca último corta al anterior (que tiene el código viejo) y se queda con el candado.
    Devuelve el archivo abierto: mientras el proceso viva, el candado es suyo."""
    f = open(ruta, 'a+')
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.seek(0)
        viejo = f.read().strip()
        if viejo.isdigit() and int(viejo) != os.getpid():
            print('%s ya había otro escuchando (pid %s): lo corto' % (hora(), viejo), flush=True)
            try:
                os.kill(int(viejo), signal.SIGTERM)
            except OSError:
                pass
        for _ in range(espera_s * 10):
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.1)
        else:
            sys.exit('Hay otro escuchando ntfy y no lo pude cortar: no arranco un segundo.')
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    return f


def hora():
    return time.strftime('%H:%M:%S')


def correr_binance(link):
    print('%s armo la orden: %s' % (hora(), link), flush=True)
    with open(LOG, 'a') as log:
        log.write(time.strftime('--- %d/%m %H:%M (ntfy)\n'))
        log.flush()
        r = subprocess.run([sys.executable, os.path.join(RAIZ, 'binance_orden.py'), link],
                           stdout=log, stderr=subprocess.STDOUT)
    print('%s terminó (código %d); detalle en %s' % (hora(), r.returncode, LOG), flush=True)


def leer_env(ruta=ENV):
    cfg = {}
    try:
        with open(ruta) as f:
            for linea in f:
                if '=' in linea and not linea.startswith('#'):
                    k, v = linea.strip().split('=', 1)
                    cfg[k] = v
    except OSError:
        pass
    return cfg


ESPERAS_RED = (5, 15)   # segundos entre reintentos cuando no hay red


def pedir_datos_pm(mov, cfg=None):
    """Los datos del Pago Móvil del comprobante, del Apps Script (doPost {pagoMovil}). Devuelve el dict o lanza
    ValueError con un motivo que se entiende."""
    cfg = cfg if cfg is not None else leer_env()
    if not cfg.get('WEBAPP_URL') or not cfg.get('ORDENES_TOKEN'):
        raise ValueError('Falta WEBAPP_URL u ORDENES_TOKEN en ~/.subir-ordenes.env')
    cuerpo = json.dumps({'pagoMovil': mov, 'token': cfg['ORDENES_TOKEN']}).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    # Solo lee los datos (no paga nada): si el teléfono se quedó sin red un momento (3/12: "Network is unreachable"
    # al pasar de Wi-Fi a datos), reintenta solo antes de avisarte.
    for i, espera in enumerate(ESPERAS_RED + (None,)):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read().decode())
            break
        except OSError as e:
            if espera is None:
                raise ValueError('No pude hablar con la planilla (%s), ni reintentando %d veces. Revisá la conexión '
                                 'y tocá Mercantil otra vez' % (e, len(ESPERAS_RED)))
            print('%s sin red (%s): reintento en %d s' % (hora(), e, espera), flush=True)
            time.sleep(espera)
        except ValueError as e:
            raise ValueError('No pude hablar con la planilla (%s). Revisá la conexión y tocá Mercantil otra vez' % e)
    if d.get('error') or not d.get('ok'):
        raise ValueError(d.get('error') or 'La planilla no mandó los datos')
    return d


def correr_mercantil(mov, pedir=pedir_datos_pm, correr=subprocess.run):
    import mercantil_pago
    if mercantil_pago.ya_pagado(mov):
        print('%s %s ya está pagado: no lo pago de nuevo' % (hora(), mov), flush=True)
        publicar('Mercantil: ese ya lo pagaste', 'El comprobante %s ya tiene un pago hecho desde acá. '
                 'No armo otro.' % mov, 4, secuencia=secuencia(mov))
        return 'ya pagado'
    try:
        d = pedir(mov)
    except ValueError as e:
        publicar('Mercantil: no pude leer los datos', str(e)[:200], 4, secuencia=secuencia(mov))
        return 'sin datos'
    transf = d.get('tipo') == 'TRANSF'          # 15/12: "🏦 Transf Mercantil" → mercantil_transferencia.py
    print('%s %s de %s Bs (%s)' % (hora(), 'transferencia' if transf else 'pago móvil', d['monto'], mov), flush=True)
    comunes = ['--cedula', str(d['cedula']), '--monto', str(d['monto']), '--mov', mov, '--fin', str(d.get('fin') or ''),
               '--partes', str(d.get('partes') or 0)]
    if transf:
        cmd = [sys.executable, os.path.join(RAIZ, 'mercantil_transferencia.py'), '--cuenta', str(d['cuenta']),
               '--nombre', str(d.get('titular') or '')] + comunes
    else:
        cmd = [sys.executable, os.path.join(RAIZ, 'mercantil_pago.py'), '--telefono', str(d['telefono']),
               '--banco', str(d['banco'])] + comunes
    with open(LOG_MERCANTIL, 'a') as log:
        log.write(time.strftime('--- %d/%m %H:%M (ntfy) ') + mov + '\n')
        log.flush()
        r = correr(cmd, stdout=log, stderr=subprocess.STDOUT)
    print('%s terminó (código %d); detalle en %s' % (hora(), r.returncode, LOG_MERCANTIL), flush=True)
    return 'mercantil'


ULTIMA_SUBIDA = [0]


def correr_subir():
    """Sube ya las órdenes de Binance y Bybit (lo mismo que corre cada 4 h). Como mucho una vez por minuto."""
    if time.time() - ULTIMA_SUBIDA[0] < 60:
        print('%s subir-ordenes: ya subí hace menos de 1 min' % hora(), flush=True)
        return
    ULTIMA_SUBIDA[0] = time.time()
    print('%s subo las órdenes (pedido de la Brújula)' % hora(), flush=True)
    r = subprocess.run(['sh', os.path.join(RAIZ, 'telefono', 'subir.sh')])
    print('%s subida terminada (código %d); detalle en ~/subir.log' % (hora(), r.returncode), flush=True)


ULTIMO_COTEJO = [0]
LOG_COTEJO = os.path.expanduser('~/mercantil_movimientos.log')


CMD_SONAR = re.compile(r'^sonar(?: (compra|venta))?$', re.I)


def correr_sonar(clase, correr=subprocess.run):
    """Suena la alarma para encontrar el teléfono (alerta_compras.py --sonar)."""
    print('%s sueno la alarma de %s para encontrar el teléfono' % (hora(), clase), flush=True)
    correr([sys.executable, os.path.join(RAIZ, 'alerta_compras.py'), '--sonar', clase], check=False)


CMD_COTEJO = re.compile(r'^cotejar-mercantil(?: (\d\d/\d\d/\d{4}) (\d\d/\d\d/\d{4}))?$')


def correr_cotejo(correr=subprocess.run, dias=None):
    """Lee los movimientos de Mercantil y los coteja (mercantil_movimientos.py). Con dias (desde, hasta) busca además
    esos días con la lupa. Un segundo toque mientras corría se ignora; si falló, se puede reintentar enseguida."""
    if not dias and time.time() - ULTIMO_COTEJO[0] < 60:
        print('%s cotejar-mercantil: terminó hace menos de 1 min' % hora(), flush=True)
        return 'repetido'
    print('%s cotejo Mercantil (%s)' % (hora(), 'busco del %s al %s' % dias if dias else 'leo los movimientos'), flush=True)
    with open(LOG_COTEJO, 'a') as log:
        log.write(time.strftime('--- %d/%m %H:%M (ntfy)\n'))
        log.flush()
        extra = ['--desde', dias[0], '--hasta', dias[1]] if dias else []
        r = correr([sys.executable, os.path.join(RAIZ, 'mercantil_movimientos.py')] + extra, stdout=log, stderr=subprocess.STDOUT)
    if r.returncode == 0 and not dias:
        ULTIMO_COTEJO[0] = time.time()
    print('%s cotejo terminado (código %d); detalle en %s' % (hora(), r.returncode, LOG_COTEJO), flush=True)
    return 'cotejo'


ULTIMOS_ANUNCIOS = [0]


def correr_anuncios():
    """Manda el estado de tus anuncios de Bybit (activo/pausado). Como mucho una vez por minuto, sin avisar."""
    if time.time() - ULTIMOS_ANUNCIOS[0] < 60:
        return
    ULTIMOS_ANUNCIOS[0] = time.time()
    with open(os.path.expanduser('~/bybit_anuncios.log'), 'a') as log:
        subprocess.run([sys.executable, os.path.join(RAIZ, 'bybit_ordenes.py'), '--anuncios'], stdout=log, stderr=log, timeout=90)


def recorrido_de(texto):
    """De un comando de orden o pago: (qué es, id de su notificación, botones para rehacerlo). None si no es eso."""
    if LINK_BINANCE.match(texto):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(texto).query)
        seq = (q.get('seq') or [''])[0] or secuencia((q.get('mov') or q.get('code') or [''])[0])
        return 'la orden de Binance', seq, botones_orden(texto)
    m = CMD_MERCANTIL.match(texto)
    if m:
        import mercantil_pago
        return 'el pago de Mercantil', secuencia(m.group(1)), mercantil_pago.botones(m.group(1), reintentar=True)
    return None


def avisar_ocupado(texto):
    """Llegó una orden o un pago mientras el teléfono hacía otra cosa: se avisa ya, en la misma notificación."""
    rec = recorrido_de(texto)
    if rec and OCUPADO[0]:
        publicar('⏳ Esperando: el teléfono está %s' % OCUPADO[0],
                 'Armo %s apenas termine (espero hasta %d min). No toques nada.' % (rec[0], MAX_ESPERA_COLA_S // 60),
                 3, secuencia=rec[1])
        return True
    return False


def procesar(ev, ahora=None, recibido=None):
    """Un mensaje del tema de comandos. Devuelve qué hizo (para las pruebas).
    recibido: cuándo lo leyó el teléfono (si llegó a tiempo y esperó su turno, puede esperar hasta MAX_ESPERA_COLA_S)."""
    texto = (ev.get('message') or '').strip()
    enviado = float(ev.get('time') or 0)
    edad = (ahora or time.time()) - enviado
    m = CMD_CAPTURE.match(texto)
    if m:
        if m.group(2) == 'mirar' or edad <= MAX_ESPERA_COLA_S:
            OCUPADO[0] = 'buscando un capture en Binance'
            try:
                correr_capture(m.group(1), m.group(2))
            finally:
                OCUPADO[0] = ''
        return 'capture'
    if edad > MAX_EDAD_S and texto == 'anuncios-bybit':
        return 'viejo'   # llega uno cada 10 min: si el teléfono estuvo dormido, los viejos se tiran sin avisar
    en_cola = recibido is not None and recibido - enviado <= MAX_EDAD_S
    if edad > (MAX_ESPERA_COLA_S if en_cola else MAX_EDAD_S):
        print('%s ignoro un comando de hace %d s: %s' % (hora(), edad, texto[:60]), flush=True)
        rec = recorrido_de(texto)
        if rec:   # en la misma notificación que decía "Armando", con el botón para rehacerla
            publicar('⚠️ No armé %s' % rec[0], 'Llegó hace %d min y el teléfono %s. Tocá el botón para hacerla ahora.' % (
                round(edad / 60) or 1, 'estuvo ocupado' if en_cola else 'no la recibió a tiempo (¿sin conexión?)'),
                4, acciones=rec[2], secuencia=rec[1])
        else:
            publicar('Comando viejo ignorado', 'Llegó con %d s de atraso.' % edad, 2)
        return 'viejo'
    if LINK_BINANCE.match(texto):
        OCUPADO[0] = 'armando una orden de Binance'
        try:
            correr_binance(texto)
        finally:
            OCUPADO[0] = ''
        return 'binance'
    m = CMD_MERCANTIL.match(texto)
    if m:
        OCUPADO[0] = 'haciendo un pago en Mercantil'
        try:
            correr_mercantil(m.group(1))
        finally:
            OCUPADO[0] = ''
        return 'mercantil'
    if texto == 'anuncios-bybit':          # el VPS cada 10 min (vps/dashboard_p2p.py)
        correr_anuncios()
        return 'anuncios'
    m = CMD_COTEJO.match(texto)            # "Leer Mercantil" o "Otros días" de la Brújula (vps/dashboard_p2p.py)
    if m:
        OCUPADO[0] = 'leyendo los movimientos de Mercantil'
        try:
            correr_cotejo(dias=m.groups() if m.group(1) else None)
        finally:
            OCUPADO[0] = ''
        return 'cotejo'
    if texto == 'subir-ordenes':           # botón "Actualizar ahora" de la Brújula P2P (vps/dashboard_p2p.py)
        correr_subir()
        return 'subir'
    m = CMD_SONAR.match(texto)             # botón "Hacer sonar el teléfono" de la Brújula, o a mano desde ntfy
    if m:
        correr_sonar((m.group(1) or 'compra').lower())
        return 'sonar'
    print('%s no sé qué hacer con: %s' % (hora(), texto[:80]), flush=True)
    publicar('Comando desconocido', texto[:200], 2)
    return 'desconocido'


def escuchar():
    t = tema()
    if not t:
        sys.exit('Falta ~/.bexo-ntfy (el nombre del tema de ntfy).')
    candado = quedarme_solo()  # noqa: F841  (se suelta solo cuando el proceso termina)
    print('%s escuchando %s-cmd (Ctrl+C para parar)' % (hora(), t[:9] + '…'), flush=True)
    publicar('Teléfono listo', 'Escuchando los botones de ntfy.', 2, ('ear',), secuencia='telefono')   # se reemplaza a sí misma
    # 21/12: uno lee ntfy todo el tiempo (y avisa enseguida si el teléfono está ocupado); otro hace los comandos de a uno
    cola = queue.Queue()
    threading.Thread(target=leer_comandos, args=(t, cola), daemon=True).start()
    threading.Thread(target=vigilar_ventas, args=(cola,), daemon=True).start()
    try:
        while True:
            ev, recibido = cola.get()
            try:
                procesar(ev, recibido=recibido)
            except Exception as e:  # noqa: BLE001  (un comando que falla no puede dejar al teléfono sordo)
                print('%s error con un comando: %s' % (hora(), e), flush=True)
    except KeyboardInterrupt:
        print('chau', flush=True)


def leer_comandos(t, cola):
    ultimo, espera = None, 2
    while True:
        url = '%s/%s-cmd/json' % (NTFY_URL, t) + ('?since=%s' % ultimo if ultimo else '')
        try:
            with urllib.request.urlopen(url, timeout=120) as r:   # ntfy manda un "keepalive" cada ~45 s
                espera = 2
                for linea in r:
                    ev = json.loads(linea)
                    if ev.get('event') != 'message':
                        continue
                    ultimo = ev.get('id')
                    avisar_ocupado((ev.get('message') or '').strip())
                    cola.put((ev, time.time()))
        except (OSError, ValueError) as e:
            print('%s se cortó la conexión con ntfy (%s): reintento en %d s' % (hora(), e, espera), flush=True)
            time.sleep(espera)
            espera = min(espera * 2, 60)


if __name__ == '__main__':
    escuchar()
