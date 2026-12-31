#!/usr/bin/env python3
"""Pago móvil (Tpago) desde Mercantil Móvil Personas, por ADB, hasta tu huella (lo único que hacés vos).

  python ~/bexo-scripts/mercantil_pago.py --telefono 04141234567 --cedula 12345678 --banco 0102 --monto 5000

Normalmente no se corre a mano: lo dispara el botón "📲 Mercantil" de la tarjeta del comprobante en ntfy
(telefono/escuchar_ntfy.py le pasa los datos, más --mov y --fin para los botones del final).

Qué hace (pantallas grabadas el 27/11, grabaciones mercantil y mercantil2):
  1. Abre Mercantil, toca "Identificación biométrica" y espera tu huella (no la reemplaza).
  2. Abre "Cuentas" en el Resumen financiero y lee el saldo de cada Cuenta Corriente.
  3. Elige la cuenta con más saldo (sin las de CUENTAS_BLOQUEADAS); si ninguna alcanza, se frena y avisa.
  4. Tpago → Enviar Tpago: monto, teléfono, cédula, banco destino y la cuenta elegida. Cada campo se relee:
     si no quedó como debe, se frena.
  5. Toca el botón para seguir y revisa "Verifica tu operación" (monto, teléfono, cédula, banco, cuenta).
  6. Si todo coincide toca Aceptar y elige "Identificación Biométrica" (28/11, pedido de john): la plata sale
     recién con TU huella. Espera el "¡Listo!" y avisa la referencia.
Si algo no coincide con lo grabado, se frena y guarda la pantalla en Descargas (mercantil_*.xml/.png).
"""
import argparse
import os
import re
import sys
import time
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

PAQUETE = 'com.mercantilbanco.mercantilmovil'
# 24/12 (john): la *0698 está bloqueada (tiene saldo pero no se puede mover). No se usa para nada: ni Tpago, ni
# transferencias, ni para recargar la *1238. Para volver a usarla: CUENTAS_BLOQUEADAS = ()
CUENTAS_BLOQUEADAS = ('*0698',)
ESPERA_HUELLA_S = 120
ESPERA_PASO_S = 45      # 01/12: entre pantallas Mercantil a veces tarda (ruedita) y avanza a los segundos
ESPERA_ABRIR_S = 40     # si en este tiempo no aparece el login, se cierra y se abre de nuevo
REINICIOS_APP = 2       # veces que se cierra y abre Mercantil cuando no carga o no deja entrar
# Carteles de error de la app (01/12: "Se ha producido un error iniciando sesión. Intenta nuevamente." + Aceptar).
# Se cierran con su botón; nunca se toca Aceptar sin uno de estos textos en pantalla.
ERRORES = ('se ha producido un error', 'ha ocurrido un error', 'intenta nuevamente', 'intente nuevamente',
           'no pudimos', 'no se pudo', 'tiempo de espera', 'sin conexion', 'ha expirado', 'no disponible',
           'no podemos procesar', 'intenta mas tarde',   # 15/12, al abrir "A otros bancos nacionales"
           # 29/12 (capturas de john): la pantalla roja final "Algo ha salido mal... Intenta realizar esta operación
           # más tarde" (muestra igual monto y beneficiario: NO es un pago) y el cartel "La cuenta a debitar no es
           # válida" sobre "Método de seguridad"
           'algo ha salido mal', 'realizar esta operacion mas tarde', 'cuenta a debitar no es valida')
BOTONES_ERROR = ('Aceptar', 'Ok', 'Cerrar', 'Entendido', 'Reintentar', 'Intentar nuevamente')
ESPERA_LISTO_S = 240
PAUSA = 0.8
PAGADOS = os.path.expanduser('~/.mercantil_pagados')   # ids de comprobantes ya pagados (uno por línea)


class Frenado(Exception):
    pass


# ---------- lo que toca el teléfono (la simulación reemplaza esto) ----------
class Telefono:
    def __init__(self):
        import binance_orden as b
        self.b = b
        b.PAQ = None                      # la huella la dibuja el sistema, no la app

    def capture(self, mov, nombre='mercantil_capture'):
        """29/12: la captura del pago exitoso al cliente por WhatsApp (capture_cliente.py). Devuelve la línea del aviso."""
        import capture_cliente
        return capture_cliente.capture_al_cliente(mov, 'mercantil', nombre)

    def pantalla(self):
        return self.b.leer_nodos(self.b.volcar(15, 2))

    def tocar(self, x, y):
        self.b.adb('shell', 'input', 'tap', str(x), str(y))

    def ancho(self):
        return self.b.tamano_pantalla()[0]

    def escribir(self, texto):
        self.b.adb('shell', 'input', 'text', texto)

    def escribir_lento(self, texto, pausa=0.4):
        """De a un dígito: el campo del monto reformatea con cada tecla y si llegan juntas se come alguna
        (28/11: "600000" quedó 600,00)."""
        for c in re.findall(r'%s|.', texto):     # "%s" es un espacio para adb: va junto
            self.b.adb('shell', 'input', 'text', c)
            time.sleep(pausa)

    def borrar(self, n=14):
        self.b.adb('shell', 'input', 'keyevent', *(['67'] * n))

    def bajar(self):
        # 28/11: deslizar en la mitad de abajo cayó sobre el teclado y abrió su configuración. Se desliza arriba,
        # y siempre con el teclado cerrado.
        self.ocultar_teclado()
        self.b.adb('shell', 'input', 'swipe', '540', '1300', '540', '500', '400')
        time.sleep(0.6)

    def atras(self):
        self.b.adb('shell', 'input', 'keyevent', '4')

    def ocultar_teclado(self):
        # Con el teclado abierto, Atrás solo lo cierra (ESC no lo cerraba en Gboard, 28/11)
        if 'mInputShown=true' in self.b.adb('shell', 'dumpsys', 'input_method'):
            self.b.adb('shell', 'input', 'keyevent', '4')
            time.sleep(0.4)

    def abrir(self):
        """Siempre desde cero: se cierra del todo y se abre (01/12: colgada o a medio camino de un intento anterior,
        no cargaba hasta cerrarla completa)."""
        if not self.b.conectar():
            raise Frenado('No hay ADB: reconectá (notificación RECONECTAR)')
        self.b.adb('shell', 'cmd', 'statusbar', 'collapse')
        self.b.adb('shell', 'am', 'force-stop', PAQUETE)
        time.sleep(1)
        self.b.adb('shell', 'monkey', '-p', PAQUETE, '-c', 'android.intent.category.LAUNCHER', '1')

    def guardar(self, nombre):
        base = 'mercantil_%s_%s' % (nombre, time.strftime('%H%M%S'))
        self.b.adb('shell', 'screencap', '-p', '/sdcard/Download/%s.png' % base)
        with open(os.path.join(self.b.LOG_DIR, base + '.xml'), 'w') as f:
            f.write(self.b.volcar(15, 1))
        return base

    def avisar(self, titulo, texto, prioridad=3, acciones=()):
        # 21/12: con ntfy, solo ntfy y todo el recorrido en UNA notificación (bexo_ntfy.SECUENCIA, la pone pagar /
        # transferir con el id del comprobante). Sin ntfy, la de Termux.
        import bexo_ntfy
        if not bexo_ntfy.publicar(titulo, texto, prioridad, acciones=acciones):
            self.b.avisar(titulo, texto, prioridad, ntfy=False)

    def esperar(self, s):
        time.sleep(s)


T = None   # el teléfono en uso


# ---------- lo que va a ntfy (servidor público: nada completo del cliente) ----------
def tapar(texto):
    """Los números largos (teléfono, cédula) quedan en sus últimos 4: "04164702961" → "…2961"."""
    return re.sub(r'\d{7,}', lambda m: '…' + m.group(0)[-4:], str(texto))


def botones(mov='', fin='', reintentar=False, faltan=()):
    """🔁 Reintentar (manda "mercantil <id>" otra vez al tema de comandos) y ✅ FIN (pasa el comprobante a CONTADO).
    faltan: en un reparto, los pagos que quedan: "▶ Pago N" arranca el siguiente (23/12: la tarjeta muestra hasta 2)."""
    import bexo_ntfy
    t, b = bexo_ntfy.tema(), []
    if faltan and mov and t:
        sig = '%s#%d' % (mov.split('#')[0], faltan[0])
        b.append({'action': 'http', 'label': '▶ Pago %d' % faltan[0], 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, t),
                  'method': 'POST', 'body': 'mercantil ' + sig, 'clear': True})
    if reintentar and mov and t:
        b.append({'action': 'http', 'label': '🔁 Reintentar', 'url': '%s/%s-cmd' % (bexo_ntfy.NTFY_URL, t),
                  'method': 'POST', 'body': 'mercantil ' + mov, 'clear': True})
    if fin.startswith('https://'):
        b.append({'action': 'http', 'label': '✅ FIN', 'url': fin, 'method': 'GET', 'clear': True})
    return b


def ya_pagado(mov, archivo=None):
    try:
        with open(archivo or PAGADOS) as f:
            return bool(mov) and mov in (l.split()[0] for l in f if l.strip())
    except OSError:
        return False


def marcar_pagado(mov, ref, archivo=None, monto=0):
    if mov:
        with open(archivo or PAGADOS, 'a') as f:
            # el monto (21/12) lo usa el cotejo: la lista de movimientos de la app no muestra la referencia
            f.write('%s %s %s%s\n' % (mov, ref or '-', time.strftime('%d/%m %H:%M'), ' %.2f' % monto if monto else ''))


# ---------- ayudas ----------
def compacto(t):
    t = unicodedata.normalize('NFD', (t or '').lower())
    return re.sub(r'\s+', ' ', ''.join(c for c in t if unicodedata.category(c) != 'Mn')).strip()


def bs(texto):
    """'Bs. 5.000,00' / '12.345,67' → 5000.0 (None si no hay número)."""
    m = re.search(r'(\d{1,3}(?:\.\d{3})*|\d+),(\d{2})', texto or '')
    return float(m.group(1).replace('.', '') + '.' + m.group(2)) if m else None


def digitos(t):
    return re.sub(r'\D', '', t or '')


def hay(ns, *textos):
    c = [compacto(x) for x in textos]
    return any(compacto(n.t) in c for n in ns)


def nodo(ns, texto, empieza=False):
    c = compacto(texto)
    for n in ns:
        if compacto(n.t) == c or (empieza and compacto(n.t).startswith(c)):
            return n
    return None


def frenar(motivo, nombre='fallo'):
    base = T.guardar(nombre)
    raise Frenado('%s. Pantalla en Descargas/%s' % (motivo, base))


def error_en(ns):
    """El texto del cartel de error de la app, o ''."""
    for n in ns:
        if any(e in compacto(n.t) for e in ERRORES):
            return n.t.strip()
    return ''


def cerrar_error(ns):
    """Si hay un cartel de error, toca su botón (Aceptar, Ok…) y devuelve el texto; si no, ''."""
    texto = error_en(ns)
    if not texto:
        return ''
    b = [n for n in ns if compacto(n.t) in [compacto(x) for x in BOTONES_ERROR]]
    if b:
        T.tocar(b[-1].x, b[-1].y)
    else:
        T.atras()
    T.esperar(1)
    return texto


def esperar_pantalla(cond, segundos, cada=1.5, errores=None):
    """Espera hasta que cond(pantalla) se cumpla. Con errores=[] cierra los carteles de error que aparezcan, los
    anota en la lista y devuelve None enseguida (para que el paso se reintente)."""
    fin = time.time() + segundos
    while True:
        ns = T.pantalla()
        if cond(ns):
            return ns
        if errores is not None:
            e = cerrar_error(ns)
            if e:
                errores.append(e)
                return None
        if time.time() > fin:
            return None
        T.esperar(cada)


def paso(tocar, cond, nombre, motivo, antes=None, intentos=3):
    """Toca y espera la pantalla siguiente hasta ESPERA_PASO_S. Si sale un cartel de error, lo cierra y vuelve a
    tocar; si se acaba el tiempo y sigue en la pantalla de antes (el toque no entró), vuelve a tocar."""
    errores = []
    for i in range(intentos):
        if i == 0 or antes is None or antes(T.pantalla()):
            tocar(T.pantalla())
        ns = esperar_pantalla(cond, ESPERA_PASO_S, errores=errores)
        if ns:
            return ns
    frenar(motivo + (' (Mercantil dijo: "%s")' % errores[-1] if errores else ''), nombre)


# ---------- pasos ----------
def entrar():
    """Login con la huella. Grabación: '¡Hola, …! | Clave de Internet | Identificación biométrica | Ingresar'.
    01/12: a veces no carga o dice "Se ha producido un error iniciando sesión": se cierra el cartel y se vuelve a
    pedir la huella; si vuelve a fallar o no carga, se cierra Mercantil y se abre de nuevo (hasta REINICIOS_APP)."""
    errores, cargo = [], False
    for vez in range(REINICIOS_APP + 1):
        if vez:
            T.avisar('Mercantil', 'La app no %s: la cierro y la abro de nuevo (%d de %d). Poné tu huella otra vez.'
                     % ('dejó entrar' if errores else 'cargó', vez, REINICIOS_APP))
        T.abrir()
        if not vez:
            T.avisar('Mercantil', 'Poné tu huella en Mercantil. Después no toques la pantalla.')
        ns = login_o_resumen(errores)
        cargo = cargo or ns is not None
        if ns is not None and hay(ns, 'Resumen financiero'):
            return ns
        if ns is None:
            continue                       # no cargó o mostró error: se reinicia
        r = huella(errores)
        if r:
            return r
        if r is False:                     # sin errores: no llegó tu huella
            frenar('No llegué al Resumen financiero en %d s (¿huella?). Cuando quieras, tocá Reintentar'
                   % ESPERA_HUELLA_S, 'huella')
    if errores:
        frenar('Mercantil no deja entrar: "%s". La cerré y abrí %d veces. Si en la app tampoco entra, puede ser '
               'Mercantil o la conexión: cuando ande, tocá Reintentar' % (errores[-1], REINICIOS_APP), 'login')
    if not cargo:
        frenar('Mercantil no cargó: la cerré y abrí %d veces. Si en la app tampoco carga, puede ser Mercantil o la '
               'conexión: cuando ande, tocá Reintentar' % REINICIOS_APP, 'abrir')
    frenar('No llegué al Resumen financiero (¿huella?). Cuando quieras, tocá Reintentar', 'huella')


def login_o_resumen(errores):
    """Espera que cargue la pantalla del login (o el Resumen). None si no carga o muestra un error."""
    return esperar_pantalla(lambda v: hay(v, 'Resumen financiero') or nodo(v, 'Identificación biométrica') is not None,
                            ESPERA_ABRIR_S, errores=errores)


def huella(errores):
    """Toca el ícono de la huella y espera el Resumen. Un error de login se cierra y se pide la huella una vez más;
    con el segundo, None (y entrar() reinicia la app)."""
    ultimo, propios = 0, 0
    fin = time.time() + ESPERA_HUELLA_S
    while time.time() < fin:
        ns = T.pantalla()
        if hay(ns, 'Resumen financiero'):
            return ns
        e = cerrar_error(ns)
        if e:
            errores.append(e)
            propios += 1
            if propios >= 2:
                return None
            ultimo = 0
            continue
        bio = nodo(ns, 'Identificación biométrica')
        if bio and not hay(ns, 'Toca el sensor de huellas digitales') and time.time() - ultimo > 20:
            # 28/11: el texto no se toca; el botón es el ícono de la huella a su derecha, en la misma fila
            # (grabación: [896,986][1026,1116] en una pantalla de 1080 → x = 89 % del ancho)
            T.tocar(int(T.ancho() * 0.89), bio.y)
            ultimo = time.time()
        T.esperar(2)
    return None if errores else False


def leer_saldos(ns):
    """Abre 'Cuentas' y lee 'Cuenta Corriente *1111 | 6.000,00' (misma fila). {'*1111': 6000.0, ...}"""
    if not any(n.t.startswith('Cuenta Corriente *') for n in ns):
        if not nodo(ns, 'Cuentas'):
            frenar('No encontré "Cuentas" en el Resumen financiero', 'resumen')

        def toca_cuentas(v):
            c = nodo(v, 'Cuentas')
            if c:
                T.tocar(c.x, c.y)
        ns = paso(toca_cuentas, lambda v: any(n.t.startswith('Cuenta Corriente *') for n in v), 'resumen',
                  'Toqué "Cuentas" y no aparecieron las cuentas', antes=lambda v: nodo(v, 'Cuentas') is not None)
    saldos = {}
    for n in ns:
        m = re.match(r'Cuenta Corriente (\*\d{4})$', n.t.strip())
        if m:
            fila = [o for o in ns if abs(o.y - n.y) < 40 and o.x > n.x and bs(o.t) is not None]
            if fila:
                saldos[m.group(1)] = bs(fila[0].t)
    if not saldos:
        frenar('No pude leer el saldo de las cuentas', 'resumen')
    return saldos, ns


def usables(saldos):
    """Los saldos sin las cuentas bloqueadas (CUENTAS_BLOQUEADAS)."""
    return {k: v for k, v in saldos.items() if k not in CUENTAS_BLOQUEADAS}


def nota_bloqueadas(saldos):
    b = [k for k in saldos if k in CUENTAS_BLOQUEADAS]
    return ' (la %s está bloqueada: no la uso)' % ', '.join(b) if b else ''


def elegir_cuenta(saldos, monto):
    sirven = usables(saldos)
    if not sirven:
        raise Frenado('No hay ninguna cuenta para pagar%s' % nota_bloqueadas(saldos))
    mejor = max(sirven, key=lambda k: sirven[k])
    if sirven[mejor] < monto:
        raise Frenado('Ninguna cuenta alcanza para Bs %s (%s)%s' % (fmt(monto), ', '.join(
            '%s Bs %s' % (k, fmt(v)) for k, v in sirven.items()), nota_bloqueadas(saldos)))
    return mejor


def fmt(v):
    e, d = ('%.2f' % v).split('.')
    return '{:,}'.format(int(e)).replace(',', '.') + ',' + d


def abrir_formulario(ns):
    # La pestaña Tpago es un ícono sin texto a la derecha de "Recargas" (grabación: Resumen x=114, Transferencias
    # x=341, Recargas x=741, ícono Tpago x=969, 50 px más arriba que los rótulos). Después se comprueba el menú.
    res, tra, rec = nodo(ns, 'Resumen'), nodo(ns, 'Transferencias'), nodo(ns, 'Recargas')
    if not (res and tra and rec):
        frenar('No encontré la barra de abajo (Resumen, Transferencias, Recargas)', 'resumen')
    x, y = rec.x + (tra.x - res.x), rec.y - 50
    menu = lambda v: hay(v, 'Enviar Tpago') and hay(v, 'Tpago compartido')
    paso(lambda v: T.tocar(x, y), menu, 'tpago', 'No abrió el menú de Tpago', antes=lambda v: hay(v, 'Recargas'))

    def toca_enviar(v):
        e = nodo(v, 'Enviar Tpago')
        if e:
            T.tocar(e.x, e.y)
    # 01/12: después de tocar "Enviar Tpago" quedó la ruedita y el formulario apareció a los segundos
    return paso(toca_enviar, lambda v: hay(v, 'Ingresa los datos'), 'tpago', 'No abrió "Enviar Tpago"', antes=menu)


def campo(ns, debajo_de):
    """El EditText que está debajo del rótulo (Teléfono celular:, Documento de identidad:)."""
    r = nodo(ns, debajo_de)
    if not r:
        return None
    cand = [n for n in ns if n.clase == 'EditText' and 0 < n.y - r.y < 220]
    return min(cand, key=lambda n: n.y - r.y) if cand else None


def campo_monto(ns):
    rot = nodo(ns, 'Enviar Bs.')
    m = [n for n in ns if n.clase == 'EditText' and rot and 0 < n.y - rot.y < 220]
    return m[0] if m else None


def poner_monto(ns, monto):
    """El campo 'Enviar Bs.' es tipo caja registradora: los dos últimos dígitos son los céntimos (28/11: escribir
    "6000" no dio 6.000,00, y la tecla de borrar no limpió). Se escribe UNA vez en céntimos ("600000") sobre el
    campo en 0,00; si no se puede dejar en 0,00 o queda otro número, se frena. Con plata no se reintenta."""
    m = campo_monto(ns)
    if not m:
        frenar('No encontré el campo del monto', 'formulario')
    T.tocar(m.x, m.y)
    if bs(m.t) != 0:
        T.borrar(20)
        T.esperar(PAUSA)
        m = campo_monto(T.pantalla())
        if not m or bs(m.t) != 0:
            frenar('El monto no queda en 0,00 ("%s"): no escribo encima' % (m.t if m else '?'), 'monto')
    T.escribir_lento('%d' % round(monto * 100))
    T.esperar(PAUSA)
    ns = T.pantalla()
    m = campo_monto(ns)
    if not m or bs(m.t) is None or abs(bs(m.t) - monto) >= 0.01:
        frenar('El monto quedó "%s" y no Bs %s. Revisalo a mano' % (m.t if m else '?', fmt(monto)), 'monto')
    T.ocultar_teclado()
    return ns


def poner_texto(ns, rotulo, valor, que):
    T.ocultar_teclado()
    c = campo(ns, rotulo)
    if not c:
        T.bajar()
        ns = T.pantalla()
        c = campo(ns, rotulo)
    if not c:
        frenar('No encontré el campo %s' % que, 'formulario')
    T.tocar(c.x, c.y)
    if digitos(c.t):                        # solo si ya tenía algo (vacío muestra "Ingresa un número…")
        T.borrar(16)
    T.escribir(valor)
    T.esperar(PAUSA)
    ns = T.pantalla()
    c = campo(ns, rotulo)
    if c and digitos(c.t) != digitos(valor):
        # 18/12: "04241357232" quedó "0441357232" (se comió un 2). Antes de pagar no hay riesgo: se borra y se
        # escribe de a un dígito
        T.tocar(c.x, c.y)
        T.borrar(len(c.t) + 4)
        T.escribir_lento(valor, 0.25)
        T.esperar(PAUSA)
        ns = T.pantalla()
        c = campo(ns, rotulo)
    if not c or digitos(c.t) != digitos(valor):
        frenar('El campo %s quedó %s y tenía que ser %s' % (que, cuantos_digitos(c.t if c else '?'), cuantos_digitos(valor)),
               que.replace(' ', '_'))
    T.ocultar_teclado()
    return ns


def cuantos_digitos(texto):
    """Para el aviso de ntfy (público): "…7232 (10 dígitos)". Así se ve la diferencia aunque terminen igual."""
    d = digitos(texto)
    return '"%s"' % texto if not d else '%s (%d dígitos)' % (tapar(d) if len(d) >= 7 else d, len(d))


def elegir_de_lista(ns, rotulo, empieza, que):
    """Toca el valor debajo del rótulo (Banco destino:, Desde mi cuenta:), busca en la lista una fila que empiece con
    `empieza` y la toca. Después relee el valor. Si la lista no tiene la fila (o no se abrió), se frena."""
    for _ in range(2):
        r = nodo(ns, rotulo)
        if r:
            break
        T.bajar()
        ns = T.pantalla()
    if not r:
        frenar('No encontré "%s"' % rotulo, 'formulario')
    valor = [n for n in ns if 0 < n.y - r.y < 250 and n.clase != 'EditText' and n.t]
    if valor and compacto(valor[0].t).startswith(compacto(empieza)):
        return ns                                            # ya estaba
    if not valor:
        frenar('No encontré el valor de "%s"' % rotulo, 'formulario')
    T.tocar(valor[0].x, valor[0].y)
    T.esperar(PAUSA)
    lista = T.pantalla()
    fila = [n for n in lista if compacto(n.t).startswith(compacto(empieza)) and abs(n.y - valor[0].y) > 30]
    if not fila and nodo(lista, 'Buscar...'):
        b = nodo(lista, 'Buscar...')
        T.tocar(b.x, b.y)
        T.escribir(empieza.split()[0])
        T.esperar(PAUSA)
        lista = T.pantalla()
        fila = [n for n in lista if compacto(n.t).startswith(compacto(empieza)) and n.clase != 'EditText']
    if not fila:
        frenar('En la lista de %s no está "%s"' % (que, empieza), que)
    T.tocar(fila[0].x, fila[0].y)
    T.esperar(PAUSA)
    ns = T.pantalla()
    r = nodo(ns, rotulo)
    valor = [n for n in ns if r and 0 < n.y - r.y < 250 and n.clase != 'EditText' and n.t]
    if not valor or not compacto(valor[0].t).startswith(compacto(empieza)):
        frenar('Elegí %s y no quedó "%s"' % (que, empieza), que)
    return ns


BOTONES_SEGUIR = ('Continuar', 'Siguiente', 'Enviar', 'Aceptar')


def seguir(ns):
    """El botón al final del formulario (no está en las grabaciones: se busca por texto, bajando)."""
    for _ in range(3):
        if hay(ns, 'Verifica tu operación'):   # seguro: en Verifica nunca se toca un botón (Aceptar es tuyo)
            return ns
        b = [n for n in ns if n.clase == 'Button' and compacto(n.t) in [compacto(x) for x in BOTONES_SEGUIR]]
        if b:
            T.tocar(b[0].x, b[0].y)
            v = esperar_pantalla(lambda x: hay(x, 'Verifica tu operación'), ESPERA_PASO_S)
            if v:
                return v
            frenar('Toqué "%s" y no apareció "Verifica tu operación"' % b[0].t, 'seguir')
        T.bajar()
        ns = T.pantalla()
    frenar('No encontré el botón para seguir al final del formulario', 'boton')


def revisar(ns, monto, telefono, cedula, banco, cuenta):
    """'¿Enviar | Bs. 5.000,00 | a 0414-1234567? | Cuenta a debitar: | Cta. Corriente - *2222 | … V-12.345.678 | 0102 - …'"""
    txt = ' | '.join(n.t for n in ns)
    fallas = []
    if not any(bs(n.t) is not None and abs(bs(n.t) - monto) < 0.01 and 'Bs' in n.t for n in ns):
        fallas.append('monto')
    if digitos(telefono) not in digitos(txt):
        fallas.append('teléfono')
    if not any(digitos(n.t).lstrip('0') == digitos(cedula).lstrip('0') for n in ns):
        fallas.append('cédula')
    if not any(n.t.strip().startswith(banco + ' -') for n in ns):
        fallas.append('banco')
    if cuenta not in txt:
        fallas.append('cuenta')
    return fallas


HUELLA_SISTEMA = ('Toca el sensor de huellas digitales', 'Coloca el dedo en el sensor')


def aceptar_y_pedir_huella(monto, telefono, cedula, banco, cuenta):
    """28/11 (pedido de john): el recorrido toca Aceptar y elige "Identificación Biométrica"; la huella es tuya.
    Antes de Aceptar relee "Verifica tu operación" y vuelve a revisar todo. Nunca elige otro método."""
    ns = T.pantalla()
    if not hay(ns, 'Verifica tu operación'):
        frenar('Ya no estoy en "Verifica tu operación": no toco Aceptar', 'verifica')
    fallas = revisar(ns, monto, telefono, cedula, banco, cuenta)
    if fallas:
        frenar('En "Verifica tu operación" no coincide: %s. NO toques Aceptar' % ', '.join(fallas), 'verifica')
    ok = [n for n in ns if n.clase == 'Button' and compacto(n.t) == 'aceptar']
    if not ok:
        frenar('No encontré el botón Aceptar', 'verifica')
    T.tocar(ok[0].x, ok[0].y)
    ns = esperar_pantalla(lambda v: hay(v, 'Método de seguridad') or any(h in n.t for n in v for h in HUELLA_SISTEMA)
                          or any('Tu Tpago fue exitoso' in n.t for n in v), ESPERA_PASO_S)
    if not ns:
        frenar('Toqué Aceptar y no apareció "Método de seguridad" ni la huella', 'metodo')
    if hay(ns, 'Método de seguridad'):
        bio = nodo(ns, 'Identificación Biométrica')
        if not bio:
            frenar('En "Método de seguridad" no está "Identificación Biométrica": elegí vos', 'metodo')
        T.tocar(bio.x, bio.y)


def esperar_listo():
    """La referencia del "¡Listo!", None si no apareció, o ('error', texto) si Mercantil mostró un error."""
    ns = esperar_pantalla(lambda v: any('Tu Tpago fue exitoso' in n.t for n in v) or error_en(v), ESPERA_LISTO_S, 3)
    if not ns:
        return None
    if not any('Tu Tpago fue exitoso' in n.t for n in ns):
        base = T.guardar('error_pago')     # la pantalla roja queda en Descargas antes de cerrarla
        return ('error', cerrar_error(ns), base)
    ref = [n for n in ns if compacto(n.t) == compacto('Nro. de referencia:')]
    if ref:
        abajo = [n for n in ns if 0 < n.y - ref[0].y < 80 and digitos(n.t)]
        return abajo[0].t if abajo else ''
    return ''


def capture_si_salio(mov, exitoso):
    """29/12 (john): con el pago exitoso en pantalla, la captura va al cliente por WhatsApp. Antes espera un segundo
    (la animación) y vuelve a mirar: solo si sigue diciendo exitoso y no hay ningún texto de error. Devuelve la línea
    para el aviso ('' si este teléfono no sabe mandar, como en la simulación). Nunca frena el recorrido."""
    mandar = getattr(T, 'capture', None)
    if not mandar:
        return ''
    T.esperar(1)
    ns = T.pantalla()
    if not exitoso(ns) or error_en(ns):
        return '⚠️ No le mandé el capture al cliente: la pantalla ya no decía exitoso. Mandalo vos.'
    try:
        return mandar(mov)
    except Exception as e:  # noqa: BLE001
        return '⚠️ No le mandé el capture al cliente: %s. Mandalo vos.' % e


def faltan_partes(mov, partes, archivo=None):
    """Reparto (mov "MOV-…#2", partes = 2): los números de pago que todavía no están pagados desde acá."""
    if not partes or '#' not in mov:
        return []
    base = mov.split('#')[0]
    return [k for k in range(1, int(partes) + 1) if not ya_pagado('%s#%d' % (base, k), archivo)]


def pagar(telefono, cedula, banco, monto, tel=None, mov='', fin='', partes=0):
    global T
    T = tel or Telefono()
    import bexo_ntfy
    bexo_ntfy.SECUENCIA = bexo_ntfy.secuencia(mov)
    # 18/12: la cédula va sin ceros adelante ("V01234567" es 1234567)
    telefono, cedula, banco = digitos(telefono), digitos(cedula).lstrip('0'), digitos(banco)[:4]
    if len(telefono) != 11 or not telefono.startswith('04') or not cedula or len(banco) != 4 or monto <= 0:
        raise Frenado('Datos inválidos: teléfono %s, cédula %s, banco %s, monto %s' % (telefono, cedula, banco, monto))
    ns = entrar()
    saldos, ns = leer_saldos(ns)
    cuenta = elegir_cuenta(saldos, monto)
    ns = abrir_formulario(ns)
    ns = poner_monto(ns, monto)
    ns = poner_texto(ns, 'Teléfono celular:', telefono, 'teléfono')
    ns = poner_texto(ns, 'Documento de identidad:', cedula, 'cédula')
    ns = elegir_de_lista(ns, 'Banco destino:', banco + ' -', 'banco')
    ns = elegir_de_lista(ns, 'Desde mi cuenta:', 'Cta. Corriente ' + cuenta, 'cuenta')
    ns = seguir(ns)
    fallas = revisar(ns, monto, telefono, cedula, banco, cuenta)
    if fallas:
        frenar('En "Verifica tu operación" no coincide: %s. NO toques Aceptar' % ', '.join(fallas), 'verifica')
    aceptar_y_pedir_huella(monto, telefono, cedula, banco, cuenta)
    T.avisar('Mercantil: revisado ✅ · poné tu huella para enviar',
             'Bs %s a %s (%s) desde %s' % (fmt(monto), tapar(telefono), banco, cuenta), 5)
    ref = esperar_listo()
    if isinstance(ref, tuple):
        # después de tu huella: no se reintenta solo (puede haber salido)
        # al cliente no le llega nada: la captura roja queda en Descargas
        T.avisar('Mercantil mostró un error ⚠️', '"%s". Revisá en la app (Consultar Tpago) si salió; si salió, tocá FIN'
                 ' y mandale el capture vos.%s' % (tapar(ref[1]), ' Pantalla en Descargas/%s.png' % ref[2]
                                                   if len(ref) > 2 and ref[2] else ''), 4, botones(mov, fin))
        return 'error después de la huella'
    if ref is None:
        # sin Reintentar: puede que el pago haya salido igual
        T.avisar('Mercantil: no vi el "¡Listo!"', 'Pasaron %d s. Revisá en la app si salió; si salió, tocá FIN.'
                 % ESPERA_LISTO_S, 4, botones(mov, fin))
        return 'sin listo'
    marcar_pagado(mov, ref, monto=monto)   # antes que el capture: si la planilla tarda, que no se pueda pagar dos veces
    capture = capture_si_salio(mov, exitoso=lambda v: any('Tu Tpago fue exitoso' in n.t for n in v))
    faltan = faltan_partes(mov, partes)
    cual = ' (pago %s de %s)' % (mov.split('#')[1], partes) if partes and '#' in mov else ''
    # en un reparto, FIN recién cuando están todos: si no, pasaría a CONTADO con un pago pendiente
    T.avisar('Mercantil: pago hecho ✅' + cual,
             'Bs %s a %s · ref %s · desde %s%s%s' % (fmt(monto), tapar(telefono), ref, cuenta,
                                                     '\n' + capture if capture else '',
                                                     '\nFalta el pago %s: tocá ▶ Pago %d.' % (', '.join(map(str, faltan)), faltan[0])
                                                     if faltan else ''),
             4, botones(mov, '' if faltan else fin, faltan=faltan))
    return 'ok ' + ref


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--telefono', required=True)
    p.add_argument('--cedula', required=True)
    p.add_argument('--banco', required=True, help='código de 4 dígitos, p. ej. 0102')
    p.add_argument('--monto', required=True, type=float, help='en Bs, p. ej. 5000')
    p.add_argument('--mov', default='', help='id del comprobante (lo pone escuchar_ntfy.py)')
    p.add_argument('--fin', default='', help='link del botón FIN (lo pone escuchar_ntfy.py)')
    p.add_argument('--partes', default=0, type=int, help='cuántos pagos tiene el reparto (lo pone escuchar_ntfy.py)')
    a = p.parse_args()
    if ya_pagado(a.mov):
        sys.exit('El comprobante %s ya está pagado (%s): no lo pago de nuevo.' % (a.mov, PAGADOS))
    try:
        print(pagar(a.telefono, a.cedula, a.banco, a.monto, mov=a.mov, fin=a.fin, partes=a.partes))
    except Frenado as e:
        print('Frenado:', e)
        try:
            # se frenó antes de tu huella: la plata no salió y se puede reintentar
            T.avisar('Mercantil: me frené ⚠️', tapar(e), 4, botones(a.mov, a.fin, reintentar=True))
        except Exception:  # noqa: BLE001
            pass
        sys.exit(1)


if __name__ == '__main__':
    main()
