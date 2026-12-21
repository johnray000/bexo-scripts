#!/usr/bin/env python3
"""Lee los movimientos de Mercantil Móvil Personas por ADB y los coteja con tus remesas y tus órdenes P2P en VES.

Solo LEE: no toca Tpago, Transferencias ni nada que mueva plata. Lo único que hacés vos es poner la huella.

  python ~/bexo-scripts/mercantil_movimientos.py              # lee lo nuevo, manda a la planilla y avisa
  python ~/bexo-scripts/mercantil_movimientos.py --dias 15    # relee 15 días (no duplica)
  python ~/bexo-scripts/mercantil_movimientos.py --probar     # lee y muestra, sin mandar nada

Normalmente no se corre a mano: lo lanza el botón "Cotejar Mercantil" de la Brújula (o "🔁 Cotejar de nuevo" de su
aviso en ntfy), que manda "cotejar-mercantil" al tema de comandos que escucha telefono/escuchar_ntfy.py.

Qué hace:
  1. Entra a Mercantil con tu huella (entrar() de mercantil_pago.py) y lee el saldo de cada Cuenta Corriente.
  2. Abre cada cuenta ("Detalle de tu cuenta", grabación del 21/12) y va bajando por sus movimientos: descripción,
     fecha y monto (+ entra, − sale), hasta donde llegó la última vez. La lista no trae hora ni referencia (están en el
     detalle de cada uno, que no se abre: serían varios segundos por movimiento).
  3. Sube las órdenes de Binance y Bybit y manda todo a la planilla (doPost {movsMercantil}, 27_CotejoMercantil.gs) junto con ~/.mercantil_pagados (los
     pagos hechos desde el teléfono: comprobante, día y monto). La planilla explica cada movimiento y devuelve el resumen.
     Lee las dos cuentas: lo que pasa de una a la otra (recargar la de las transferencias) se empareja y no cuenta
     como entrada ni salida.
  4. Avisa en ntfy, en una sola notificación: con cuánto arrancaste hoy, qué entró, qué salió y cuánto te queda.
Hasta dónde lee: la primera vez, 7 días. Después, hasta el día del último movimiento anotado de cada cuenta, que queda
marcado en ~/.mercantil_ultimo.json. Ese día se relee entero porque el banco puede sumarle movimientos; la planilla no
duplica. La marca avanza recién cuando la planilla confirmó que los guardó.
El resumen es siempre de los últimos 7 días (o desde lo más viejo que se leyó recién), con lo ya anotado.
Siempre deja una copia en Descargas/mercantil_movimientos.csv (tiene tus montos: no va al repo).
"""
import argparse
import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mercantil_pago as mp  # noqa: E402

RAIZ = os.path.dirname(os.path.abspath(__file__))
DESCARGAS = os.path.expanduser('~/storage/downloads')
CSV = os.path.join(DESCARGAS, 'mercantil_movimientos.csv')
ENV = os.path.expanduser('~/.subir-ordenes.env')
MARCA = os.path.expanduser('~/.mercantil_ultimo.json')
DIAS = 7                    # la primera lectura y el período del resumen
MAX_PANTALLAS = 150         # por cuenta: si después de bajar tanto no llegó a la fecha, corta y avisa
FECHA = re.compile(r'^(\d{2})/(\d{2})/(\d{4})$')
MONTO = re.compile(r'^(-)?\s*(\d{1,3}(?:\.\d{3})*,\d{2})$')
# La tarjeta de arriba queda fija y se mueve solo la lista (y de 1150 a 2050 en 1080x2400; cada movimiento mide 200).
# Se desliza despacio y corto, para que siempre queden movimientos ya leídos con los que enganchar.
DESLIZAR = (1900, 1400, 1200)   # desde y, hasta y, ms
SALTO = DESLIZAR[0] - DESLIZAR[1]


# ---------- leer la pantalla (sin teléfono: se prueba con pruebas/probar_mercantil_movimientos.py) ----------
def fecha_de(t):
    m = FECHA.match((t or '').strip())
    try:
        return datetime(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None
    except ValueError:
        return None


def monto_de(t):
    """'-1.500,00' → -1500.0; None si no es un monto."""
    m = MONTO.match((t or '').strip())
    if not m:
        return None
    v = float(m.group(2).replace('.', '').replace(',', '.'))
    return -v if m.group(1) else v


def leer_lista(ns):
    """Movimientos enteros de la pantalla, de arriba abajo: [{f, monto, desc, y}]. Cada uno son tres renglones seguidos:
    descripción, fecha y monto. Los cortados por el borde se saltean: aparecen enteros en otra pantalla."""
    ns = sorted((n for n in ns if n.t), key=lambda n: n.y)
    filas = []
    for d, f, m in zip(ns, ns[1:], ns[2:]):
        fecha, monto = fecha_de(f.t), monto_de(m.t)
        if fecha is None or monto is None or fecha_de(d.t) is not None or monto_de(d.t) is not None:
            continue
        if f.y - d.y > 90 or m.y - f.y > 90:
            continue
        filas.append({'f': fecha, 'monto': monto, 'desc': d.t.strip(), 'y': m.y})
    return filas


def igual(a, b):
    return (a['f'], a['monto'], a['desc']) == (b['f'], b['monto'], b['desc'])


def enganchar(todas, nuevas):
    """Suma a todas (lo leído, con la y que tenía en la última pantalla) lo nuevo de la pantalla siguiente. Hay
    movimientos idénticos el mismo día (dos comisiones iguales): no se comparan por contenido solo, también tiene que
    coincidir cuánto se corrió la lista. Devuelve cuánto se corrió, o None si no engancha (se saltearía alguno)."""
    if not todas:
        todas.extend(nuevas)
        return SALTO
    opciones = []
    for p in range(len(todas)):
        pares = list(zip(todas[p:], nuevas))
        if not all(igual(a, b) for a, b in pares):
            continue
        corridas = [a['y'] - b['y'] for a, b in pares]
        if max(corridas) - min(corridas) <= 40 and -40 <= corridas[0] <= SALTO + 250:
            opciones.append((abs(corridas[0] - SALTO), p, corridas[0]))
    if not opciones:
        return None
    # La pantalla quedó igual (final de la lista): no se movió, aunque los repetidos también calcen corridos.
    _, p, corrida = next((o for o in opciones if abs(o[2]) <= 5), None) or min(opciones)
    for f in todas:
        f['y'] -= corrida
    for i, f in enumerate(nuevas):
        if p + i < len(todas):
            todas[p + i]['y'] = f['y']
        else:
            todas.append(f)
    return corrida


def leer_pagados(ruta=mp.PAGADOS, ahora=None):
    """~/.mercantil_pagados → [{mov, ref, f, monto}] de los últimos 60 días. Cada línea: "MOV ref dd/mm HH:MM [monto]"
    (el monto se guarda desde el 21/12; en los anteriores va 0 y la planilla lo calcula con el comprobante)."""
    ahora, salida = ahora or datetime.now(), []
    try:
        with open(ruta) as fh:
            for linea in fh:
                m = re.match(r'(\S+) (.*?) (\d\d/\d\d) (\d\d:\d\d)(?: ([\d.]+))?\s*$', linea)
                if not m:
                    continue
                f = datetime.strptime('%s/%d %s' % (m.group(3), ahora.year, m.group(4)), '%d/%m/%Y %H:%M') \
                    if m.group(3) != '29/02' else None
                if f and f > ahora + timedelta(days=1):
                    f = f.replace(year=f.year - 1)
                if f and ahora - f < timedelta(days=60):
                    salida.append({'mov': m.group(1), 'ref': m.group(2), 'f': f.strftime('%d/%m/%Y %H:%M'),
                                   'monto': float(m.group(5) or 0)})
    except OSError:
        pass
    return salida


def resumen_txt(r):
    """El aviso de ntfy: las cuentas de HOY, que es lo que se controla de memoria (21/12, john: "no entiendo bien la
    notificación"). La semana y el detalle, en la Brújula. ntfy.sh es público: sin nombres de clientes."""
    def bs(v):
        return '{:,.0f}'.format(v or 0).replace(',', '.')
    h, lineas = r.get('hoy') or {}, []
    if h:
        lineas = ['Hoy arrancaste con Bs %s' % bs(h['inicio']),
                  '+ entró Bs %s (%d venta%s P2P: %s)' % (bs(h['entro']), h['nVentas'], '' if h['nVentas'] == 1 else 's', bs(h['ventas'])),
                  '− salió Bs %s (remesas %s, compras P2P %s, comisiones %s)' % (bs(h['salio']), bs(h['remesas']), bs(h['compras']),
                                                                              bs(h['comisiones'])),
                  '= te quedan Bs %s' % bs(h['ahora'])]
        n = h['sinExplicar']
        lineas.append('Hoy hay %d sin explicar: miralo%s en la Brújula.' % (n, '' if n == 1 else 's') if n else 'Todo lo de hoy está explicado ✅')
    n = (r.get('nSinExplicar') or 0) - h.get('sinExplicar', 0)
    if n > 0:
        lineas.append('De días anteriores (desde el %s): %d sin explicar, en la Brújula.' % (r.get('desde', '?'), n))
    for c in r.get('huecos') or []:
        lineas.append('Ojo: en la %s puede faltar algo entre la vez anterior y esta (la app muestra solo los últimos ~30).' % c)
    return '\n'.join(lineas)


# ---------- hasta dónde llegó la última vez ----------
def leer_marca(ruta=None):
    """{'*1111': fecha del último movimiento anotado}. Vacío si es la primera vez o el archivo está roto."""
    try:
        with open(ruta or MARCA) as fh:
            return {c: datetime.strptime(f, '%d/%m/%Y') for c, f in json.load(fh).items()}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def guardar_marca(filas, cortadas=(), ruta=None):
    """Después de que la planilla guardó. Una cuenta sin movimientos nuevos conserva su marca; una lectura cortada no
    la mueve (quedaría un hueco sin leer)."""
    marca = leer_marca(ruta)
    for f in filas:
        if f['cuenta'] not in cortadas:
            marca[f['cuenta']] = max(f['f'], marca.get(f['cuenta'], f['f']))
    tmp = (ruta or MARCA) + '.tmp'
    with open(tmp, 'w') as fh:
        json.dump({c: f.strftime('%d/%m/%Y') for c, f in marca.items()}, fh)
    os.replace(tmp, ruta or MARCA)


# ---------- el recorrido en el teléfono ----------
def en_detalle(ns, cuenta):
    return mp.hay(ns, 'Detalle de tu cuenta') and mp.nodo(ns, 'Cta. Corriente ' + cuenta) is not None


def abrir_cuenta(ns, cuenta):
    """Toca 'Cuenta Corriente *1111' en el Resumen y espera 'Detalle de tu cuenta' con esa cuenta y su lista."""
    def toca(v):
        c = mp.nodo(v, 'Cuenta Corriente ' + cuenta)
        if c:
            mp.T.tocar(c.x, c.y)
    ns = mp.paso(toca, lambda v: en_detalle(v, cuenta), 'movs', 'Toqué la cuenta %s y no se abrió su detalle' % cuenta,
                 antes=lambda v: mp.nodo(v, 'Cuenta Corriente ' + cuenta) is not None)
    return mp.esperar_pantalla(lambda v: en_detalle(v, cuenta) and leer_lista(v), 15) or ns


def deslizar():
    desde, hasta, ms = DESLIZAR
    mp.T.b.adb('shell', 'input', 'swipe', '540', str(desde), '540', str(hasta), str(ms))


def leer_cuenta(ns, cuenta, desde):
    """Baja por la lista hasta pasar la fecha. Devuelve (movimientos desde esa fecha, estado): 'ok', 'fin' (se terminó
    la lista antes de llegar a la fecha) o 'corte' (demasiadas pantallas)."""
    todas, quieta, estado = [], 0, 'corte'
    for _ in range(MAX_PANTALLAS):
        if not en_detalle(ns, cuenta):
            mp.frenar('Se salió del detalle de la cuenta %s' % cuenta, 'movs')
        nuevas = leer_lista(ns)
        primera = not todas
        corrida = enganchar(todas, nuevas) if nuevas else 0
        if corrida is None:
            # puede ser una pantalla a medio cargar: se mira una vez más antes de frenar
            mp.T.esperar(2)
            corrida = enganchar(todas, leer_lista(mp.T.pantalla()))
            if corrida is None:
                mp.frenar('Bajando por la cuenta %s se me pudo saltear algún movimiento: prefiero no darte un número '
                          'equivocado' % cuenta, 'movs')
        if todas and todas[-1]['f'] < desde:
            estado = 'ok'
            break
        quieta = quieta + 1 if not primera and abs(corrida) < 20 or not nuevas else 0
        if quieta >= 3:                     # tres veces sin moverse: es el final de la lista
            estado = 'fin'
            break
        deslizar()
        mp.T.esperar(1)
        ns = mp.T.pantalla()
    filas = [dict(f, cuenta=cuenta) for f in todas if f['f'] >= desde]
    return filas, estado


def volver_al_resumen():
    mp.T.atras()                            # una sola vez: desde el Resumen, Atrás sale de la app
    ns = mp.esperar_pantalla(lambda v: mp.hay(v, 'Resumen financiero'), 20)
    if not ns:
        mp.frenar('No pude volver al Resumen financiero', 'volver')
    return ns


def recorrer(dias=None):
    """(movimientos, saldos, desde cuándo es el resumen, avisos, cuentas cortadas). Sin dias: hasta la marca."""
    hoy = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    marca = {} if dias else leer_marca()
    inicio = hoy - timedelta(days=dias or DIAS)
    ns = mp.entrar()
    mp.T.avisar('Mercantil: leyendo movimientos', 'Ya entré. No toques la pantalla: leo tus cuentas. Puede tardar varios minutos.', 2)
    saldos, ns = mp.leer_saldos(ns)
    todas, avisos, cortadas = [], [], []
    desdes = {c: marca.get(c, inicio) for c in saldos}
    for i, c in enumerate(saldos):
        if i:
            _, ns = mp.leer_saldos(volver_al_resumen())
        filas, estado = leer_cuenta(abrir_cuenta(ns, c), c, desdes[c])
        todas += filas
        if estado == 'fin' and (c not in marca or not filas or filas[-1]['f'] > marca[c]):
            avisos.append('En la %s la app %s.' % (c, 'muestra movimientos recién desde el ' + filas[-1]['f'].strftime('%d/%m')
                                                  if filas else 'no muestra movimientos en esos días'))
        elif estado == 'corte':
            cortadas.append(c)
            avisos.append('La %s tiene demasiados movimientos: leí hasta el %s.' % (c, filas[-1]['f'].strftime('%d/%m')))
    return todas, saldos, min([hoy - timedelta(days=DIAS)] + list(desdes.values())), avisos, cortadas


def guardar_csv(filas):
    try:
        with open(CSV, 'w', newline='') as fh:
            w = csv.writer(fh)
            w.writerow(['fecha', 'cuenta', 'monto', 'descripcion'])
            for f in filas:
                w.writerow([f['f'].strftime('%d/%m/%Y'), f['cuenta'], '%.2f' % f['monto'], f['desc']])
    except OSError:
        pass


def leer_env(ruta=ENV):
    cfg = {}
    try:
        with open(ruta) as fh:
            for linea in fh:
                if '=' in linea and not linea.startswith('#'):
                    k, v = linea.strip().split('=', 1)
                    cfg[k] = v
    except OSError:
        pass
    return cfg


def mandar(filas, saldos, pagados, desde):
    cfg = leer_env()
    if not cfg.get('WEBAPP_URL') or not cfg.get('ORDENES_TOKEN'):
        raise mp.Frenado('Falta WEBAPP_URL u ORDENES_TOKEN en ~/.subir-ordenes.env')
    movs = [{'f': f['f'].strftime('%d/%m/%Y'), 'monto': f['monto'], 'desc': f['desc'], 'cuenta': f['cuenta']} for f in filas]
    cuerpo = json.dumps({'movsMercantil': movs, 'pagados': pagados, 'saldos': saldos, 'desde': desde.strftime('%d/%m/%Y'),
                         'token': cfg['ORDENES_TOKEN']}).encode()
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=cuerpo, headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read().decode('utf-8', 'replace'))
    if res.get('error') or not res.get('ok'):
        raise mp.Frenado('La planilla no pudo cotejar: %s' % (res.get('error') or 'sin respuesta'))
    return res


def subir_ordenes():
    """Antes de cotejar, las órdenes de Binance y Bybit al día: si no, una venta recién hecha sale "sin explicar"
    (21/12: una de Bybit seguía "En curso" en la planilla). Si falla, se coteja igual con lo que haya."""
    scripts = ['subir_ordenes.py'] + (['bybit_ordenes.py'] if leer_env().get('BYBIT_KEY') else [])
    for s in scripts:
        try:
            subprocess.run([sys.executable, os.path.join(RAIZ, s)], timeout=180, check=False)
        except (OSError, subprocess.TimeoutExpired) as e:
            print('No pude subir las órdenes (%s): %s' % (s, e), flush=True)


def boton_de_nuevo():
    import bexo_ntfy
    t = bexo_ntfy.tema()
    if not t:
        return []
    return [{'action': 'http', 'label': '🔁 Cotejar de nuevo', 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, t),
             'method': 'POST', 'body': 'cotejar-mercantil', 'clear': True}]


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--dias', type=int, help='relee estos días (sin esto: hasta el último movimiento anotado)')
    p.add_argument('--probar', action='store_true', help='lee y muestra, sin mandar nada')
    a = p.parse_args()
    import bexo_ntfy
    bexo_ntfy.SECUENCIA = 'cotejo-mercantil'      # siempre la misma notificación
    mp.T = mp.Telefono()
    try:
        filas, saldos, desde, avisos, cortadas = recorrer(a.dias)
        guardar_csv(filas)
        for f in filas:
            print('%s %s %12.2f %s' % (f['f'].strftime('%d/%m'), f['cuenta'], f['monto'], f['desc'][:45]))
        if a.probar:
            texto = '\n'.join(['Leí %d movimientos, no mandé nada. Copia en %s' % (len(filas), CSV)] + avisos)
            mp.T.avisar('Mercantil: prueba de lectura lista', texto, 3)
            print(texto)
            return
        subir_ordenes()
        r = mandar(filas, saldos, leer_pagados(), desde)
        guardar_marca(filas, cortadas)
        texto = '\n'.join([resumen_txt(r)] + avisos)
        mp.T.avisar('Mercantil: cotejo listo ' + ('✅' if not (r.get('hoy') or {}).get('sinExplicar') else '🔎'), texto, 4, boton_de_nuevo())
        print(texto)
    except Exception as e:  # noqa: BLE001  (sin red, ADB cortado…: que el aviso no quede en "leyendo")
        print('Frenado:', repr(e))
        mp.T.avisar('Mercantil: no pude cotejar ⚠️', str(e)[:300], 4, boton_de_nuevo())
        sys.exit(1)


if __name__ == '__main__':
    main()
