#!/usr/bin/env python3
"""Transferencias desde Mercantil Móvil Personas, por ADB, hasta tu huella (igual que mercantil_pago.py con Tpago).

  python ~/bexo-scripts/mercantil_transferencia.py --cuenta 0105XXXXXXXXXXXXXXXX --cedula NNNNNNNN --monto NNNN
  python ~/bexo-scripts/mercantil_transferencia.py --cuenta 0102XXXXXXXXXXXXXXXX --cedula NNNNNNNN --nombre "Ana Pérez" --monto NNNN
  python ~/bexo-scripts/mercantil_transferencia.py --propias --monto NNNN      (pasa Bs de la otra cuenta a la *1238)
  … y --ensayo en cualquiera: llega a "Verifica tu operación", revisa y se frena SIN tocar Aceptar
    (si la *1238 no alcanza, el ensayo es el de la recarga).
Normalmente lo dispara el botón "🏦 Transf Mercantil" de la tarjeta (telefono/escuchar_ntfy.py le pasa los datos).

Reglas (john, 15/12):
  - Para transferir solo sirve la cuenta que termina en 1238 (para Tpago cualquiera de las dos).
  - Si la *1238 no alcanza, primero pasa lo que falta desde la otra cuenta ("entre cuentas propias", con tu huella)
    y después hace la transferencia. Las de mercantil_pago.CUENTAS_BLOQUEADAS no se usan (24/12: la *0698).
  - Tres tipos: entre cuentas propias, terceros Mercantil (cuenta 0105…: cuenta + cédula) y otros bancos
    (cualquier otra cuenta: cuenta + cédula + nombre). El tipo sale solo del número de cuenta.

Qué hace: abre Mercantil (tu huella para entrar), lee los saldos en "Cuentas", decide si hace falta recargar la
*1238, va a Transferencias → el tipo, llena el formulario releyendo cada campo, revisa "Verifica tu operación",
toca Aceptar e "Identificación Biométrica" y la plata sale recién con TU huella.

Pantallas grabadas el 15/12 (grabaciones mercantil_transf y mercantil_transf2):
  - el menú: "A mis cuentas Mercantil | A otras cuentas Mercantil | A otros bancos nacionales";
  - A mis cuentas: Transferir Bs. / Desde mi cuenta o tarjeta prepagada / A mi cuenta / Transferir → Verifica →
    Aceptar → ¡Listo! (entre cuentas propias no pidió huella);
  - terceros y otros bancos: "Selecciona el beneficiario" (la lista guardada y el botón "Agregar") → Nro. de cuenta,
    Documento de identidad (y Nombre del beneficiario en otros bancos) → Continuar → Transferir Bs. / A: / Desde mi
    cuenta / Transferir → Verifica ("a V… *1234?" en terceros, "a Nombre *1234 - Banco …?" en otros bancos).
No grabado: lo que sale después de Aceptar en terceros y otros bancos (se espera lo mismo que en Tpago: "Método de
seguridad" → Identificación Biométrica → tu huella). Ante cualquier duda se frena y guarda la pantalla en Descargas
(mercantil_*.xml/.png). La primera vez conviene con --ensayo.
"""
import argparse
import math
import re
import sys
import unicodedata

import mercantil_pago as mp
from mercantil_pago import Frenado, compacto, digitos, fmt, hay, nodo, tapar

CUENTA_TRANSFERIR = '*1238'      # la única que deja transferir (john, 15/12)
MERCANTIL = '0105'
MARGEN_RECARGA = 0.03            # la recarga lleva 3 % de más (john, 15/12) y se redondea a 100 Bs
PAGADOS = mp.PAGADOS             # el mismo archivo: un comprobante pagado no se paga de nuevo, por Tpago ni acá

# Palabras para reconocer cada cosa en pantalla (sin tildes ni mayúsculas). Primero lo grabado el 15/12; lo demás
# son alternativas por si "A otros bancos nacionales" (no grabado) usa otros rótulos.
OPCIONES = {    # el menú: "A mis cuentas Mercantil | A otras cuentas Mercantil | A otros bancos nacionales"
    'propias': (('a mis cuentas mercantil',),),
    'mercantil': (('a otras cuentas mercantil',),),
    'otros': (('a otros bancos',),),
}
ROTULOS = {
    'monto': ('transferir bs', 'monto', 'enviar bs', 'importe'),
    'cuenta': ('nro. de cuenta', 'numero de cuenta'),
    'cedula': ('documento de identidad',),
    'nombre': ('nombre del beneficiario',),
    'origen': ('desde mi cuenta',),
    'destino_propia': ('a mi cuenta', 'hacia mi cuenta'),
}
BOTONES_A_VERIFICA = ('transferir', 'continuar', 'siguiente')   # grabado: "Transferir" en A mis cuentas
EXITO = ('exitosa', 'exitoso', 'fue exitos', '¡listo!', 'listo!')


# ---------- lo que se decide sin tocar el teléfono ----------
def tipo_de(cuenta):
    """'mercantil' si la cuenta es de Mercantil (0105…), 'otros' si no."""
    return 'mercantil' if digitos(cuenta).startswith(MERCANTIL) else 'otros'


def validar(cuenta, cedula, nombre, monto):
    """Los datos que pide cada tipo. Devuelve (tipo, cuenta, cedula, nombre) limpios o se frena."""
    # 18/12: "V01234567" es la cédula 1234567: el 0 de adelante no va (Mercantil la tomaba como otra)
    cuenta, cedula, nombre = digitos(cuenta), digitos(cedula).lstrip('0'), re.sub(r'\s+', ' ', nombre or '').strip()
    if len(cuenta) != 20 or not cuenta.startswith('01'):
        raise Frenado('La cuenta tiene que tener 20 dígitos y empezar con 01 (llegó %s)' % tapar(cuenta or 'vacía'))
    if not 6 <= len(cedula) <= 9:
        raise Frenado('La cédula no parece una cédula (%s)' % tapar(cedula or 'vacía'))
    if not monto or monto <= 0:
        raise Frenado('Monto inválido: %s' % monto)
    tipo = tipo_de(cuenta)
    if tipo == 'otros' and len(nombre) < 3:
        raise Frenado('Para otros bancos hace falta el nombre del titular')
    return tipo, cuenta, cedula, (nombre if tipo == 'otros' else '')


def redondear_recarga(falta):
    return int(math.ceil(falta * (1 + MARGEN_RECARGA) / 100.0) * 100)


def planear(saldos, monto):
    """Con los saldos leídos ({'*1238': 5000.0, '*4321': 90000.0}): (recarga, desde). recarga = 0 si la *1238 alcanza.
    Se frena si no está la *1238 o si entre las dos no alcanza."""
    if CUENTA_TRANSFERIR not in saldos:
        raise Frenado('No vi la cuenta %s entre tus cuentas (%s)' % (CUENTA_TRANSFERIR, ', '.join(saldos)))
    tiene = saldos[CUENTA_TRANSFERIR]
    if tiene >= monto:
        return 0, None
    otras = {k: v for k, v in mp.usables(saldos).items() if k != CUENTA_TRANSFERIR}
    if not otras:
        raise Frenado('La %s tiene Bs %s y hacen falta Bs %s, y no hay otra cuenta para recargarla%s'
                      % (CUENTA_TRANSFERIR, fmt(tiene), fmt(monto), mp.nota_bloqueadas(saldos)))
    desde = max(otras, key=lambda k: otras[k])
    recarga = redondear_recarga(monto - tiene)
    if otras[desde] < recarga:
        recarga = monto - tiene                      # sin el margen, si justo alcanza
    if otras[desde] < recarga:
        raise Frenado('No alcanza: hacen falta Bs %s y tenés %s' % (fmt(monto), ', '.join(
            '%s Bs %s' % (k, fmt(v)) for k, v in saldos.items())))
    return recarga, desde


# ---------- pantallas (no grabadas: se busca por palabras y ante la duda se frena) ----------
def contiene(n, palabras):
    t = compacto(n.t)
    return bool(t) and all(p in t for p in palabras)


def opcion(ns, tipo):
    for palabras in OPCIONES[tipo]:
        c = [n for n in ns if n.clase != 'EditText' and contiene(n, palabras)]
        if c:
            return c[0]
    return None


def ir_a_transferencias(ns, tipo):
    """Barra de abajo → "Transferencias" → la opción del tipo (grabado 15/12). El de la barra es el de más abajo
    (en el menú también es el título)."""
    tras = [n for n in ns if compacto(n.t) == 'transferencias']
    tra = max(tras, key=lambda n: n.y) if tras else None
    if not tra:
        mp.frenar('No encontré "Transferencias" en la barra de abajo', 'transf_barra')
    T = mp.T

    def toca_tipo(v):
        o = opcion(v, tipo)
        if o:
            T.tocar(o.x, o.y)

    mp.paso(lambda v: T.tocar(tra.x, tra.y), lambda v: opcion(v, tipo) is not None, 'transf_menu',
            'Toqué "Transferencias" y no encontré la opción de %s' % NOMBRE_TIPO[tipo],
            antes=lambda v: nodo(v, 'Transferencias') is not None and opcion(v, tipo) is None)
    con_campos = lambda v: any(n.clase == 'EditText' for n in v)
    return mp.paso(toca_tipo, con_campos, 'transf_form', 'Toqué "%s" y no apareció el formulario' % NOMBRE_TIPO[tipo],
                   antes=lambda v: opcion(v, tipo) is not None and not con_campos(v))


NOMBRE_TIPO = {'propias': 'entre cuentas propias', 'mercantil': 'terceros Mercantil', 'otros': 'otros bancos'}


def rotulo(ns, que):
    """El rótulo de un campo (texto que no es EditText). Prueba las palabras en orden: la primera que aparece."""
    for p in ROTULOS[que]:
        c = [n for n in ns if n.clase != 'EditText' and compacto(n.t).rstrip(':').startswith(p)]
        if c:
            return c[0]
    return None


def campo_de(ns, que):
    """El EditText del campo: el que está debajo de su rótulo, o el que muestra la pista ("Ingresa el monto…")."""
    r = rotulo(ns, que)
    if r:
        c = [n for n in ns if n.clase == 'EditText' and 0 <= n.y - r.y < 220]
        if c:
            return min(c, key=lambda n: n.y - r.y)
    for p in ROTULOS[que]:
        c = [n for n in ns if n.clase == 'EditText' and p in compacto(n.t)]
        if c:
            return c[0]
    return None


def buscar_campo(ns, que):
    c = campo_de(ns, que)
    if not c:
        mp.T.bajar()
        ns = mp.T.pantalla()
        c = campo_de(ns, que)
    return c, ns


def para_adb(texto):
    """`adb shell input text` no escribe tildes ni ñ, y el espacio va como %s."""
    t = unicodedata.normalize('NFD', texto)
    return ''.join(c for c in t if unicodedata.category(c) != 'Mn' and ord(c) < 128).replace(' ', '%s')


def nombre_alcanza(leido, valor):
    """El nombre del campo sirve si tiene las dos primeras palabras del titular (o todas, si tiene una)."""
    quiero = compacto(valor).split()[:2]
    return bool(quiero) and all(w in compacto(leido).split() for w in quiero)


def escribir_campo(ns, que, valor, nombre_campo, comparar=digitos, alcanza=None):
    T = mp.T
    bien = lambda leido: comparar(leido) == comparar(valor) or bool(alcanza and alcanza(leido, valor))
    T.ocultar_teclado()
    c, ns = buscar_campo(ns, que)
    if not c:
        mp.frenar('No encontré el campo %s' % nombre_campo, 'transf_' + que)
    T.tocar(c.x, c.y)
    if comparar(c.t) and not bien(c.t):
        T.borrar(max(24, len(c.t) + 4))
    if not bien(c.t):
        T.escribir(para_adb(valor))
    T.esperar(mp.PAUSA)
    ns = T.pantalla()
    c = campo_de(ns, que)
    if c and not bien(c.t):
        # 18/12: si se comió un carácter, se borra y se escribe de a uno (todavía no se pagó nada)
        T.tocar(c.x, c.y)
        T.borrar(max(24, len(c.t) + 4))
        T.escribir_lento(para_adb(valor), 0.25)
        T.esperar(mp.PAUSA)
        ns = T.pantalla()
        c = campo_de(ns, que)
    if not c or not bien(c.t):
        if comparar is digitos:
            mp.frenar('El campo %s quedó %s y tenía que ser %s' % (nombre_campo, mp.cuantos_digitos(c.t if c else '?'),
                                                                   mp.cuantos_digitos(valor)), 'transf_' + que)
        mp.frenar('El campo %s quedó "%s" y no %s' % (nombre_campo, tapar(c.t) if c else '?', tapar(valor)),
                  'transf_' + que)
    T.ocultar_teclado()
    return ns


def poner_monto(ns, monto):
    """Si el campo arranca en 0,00 es tipo caja registradora (como en Tpago): se escribe en céntimos, de a un dígito.
    Si no, se escribe el número entero. Se relee y, si no quedó igual, se frena (con plata no se reintenta)."""
    T = mp.T
    T.ocultar_teclado()
    c, ns = buscar_campo(ns, 'monto')
    if not c:
        mp.frenar('No encontré el campo del monto', 'transf_monto')
    T.tocar(c.x, c.y)
    caja = mp.bs(c.t) is not None
    if caja and mp.bs(c.t) != 0:
        T.borrar(20)
        T.esperar(mp.PAUSA)
        c = campo_de(T.pantalla(), 'monto')
        if not c or mp.bs(c.t) != 0:
            mp.frenar('El monto no queda en 0,00 ("%s"): no escribo encima' % (c.t if c else '?'), 'transf_monto')
    elif not caja and digitos(c.t):
        mp.frenar('El campo del monto ya tenía "%s": no escribo encima' % c.t, 'transf_monto')
    T.escribir_lento('%d' % round(monto * 100) if caja else '%d' % monto if monto == int(monto) else fmt(monto))
    T.esperar(mp.PAUSA)
    ns = T.pantalla()
    c = campo_de(ns, 'monto')
    leido = mp.bs(c.t) if c else None
    if leido is None and c and digitos(c.t):
        leido = float(digitos(c.t))
    if leido is None or abs(leido - monto) >= 0.01:
        mp.frenar('El monto quedó "%s" y no Bs %s. Revisalo a mano' % (c.t if c else '?', fmt(monto)), 'transf_monto')
    T.ocultar_teclado()
    return ns


def elegir_cuenta_propia(ns, que, cuenta, nombre_campo):
    """Toca el valor debajo del rótulo (cuenta de origen o destino), busca en la lista la fila con '*1238' y la toca."""
    T = mp.T
    r = rotulo(ns, que)
    if not r:
        T.bajar()
        ns = T.pantalla()
        r = rotulo(ns, que)
    if not r:
        mp.frenar('No encontré "%s"' % nombre_campo, 'transf_' + que)
    valor = sorted([n for n in ns if 0 < n.y - r.y < 250 and n.clase != 'EditText' and n.t], key=lambda n: n.y)
    if valor and cuenta in valor[0].t:
        return ns
    if not valor:
        mp.frenar('No encontré el valor de "%s"' % nombre_campo, 'transf_' + que)
    T.tocar(valor[0].x, valor[0].y)
    T.esperar(mp.PAUSA)
    lista = T.pantalla()
    fila = [n for n in lista if cuenta in n.t and abs(n.y - valor[0].y) > 30]
    if not fila:
        mp.frenar('En la lista de %s no está %s' % (nombre_campo, cuenta), 'transf_' + que)
    T.tocar(fila[0].x, fila[0].y)
    T.esperar(mp.PAUSA)
    ns = T.pantalla()
    r = rotulo(ns, que)
    valor = sorted([n for n in ns if r and 0 < n.y - r.y < 250 and n.clase != 'EditText' and n.t], key=lambda n: n.y)
    if not valor or cuenta not in valor[0].t:
        mp.frenar('Elegí %s en %s y no quedó' % (cuenta, nombre_campo), 'transf_' + que)
    return ns


def revisar(ns, monto, origen, cuenta='', cedula='', nombre='', destino=''):
    """'Verifica tu operación' (grabado): "¿Transferir | Bs. 1.000,00 | a V12345678 *1234?" (terceros) o
    "a Ana Pérez *5678 - Banco De Venezuela …?" (otros bancos), "Cuenta a debitar: | Cta. Corriente *1238".
    La cuenta del cliente aparece solo con sus últimos 4. Devuelve lo que no coincide."""
    txt = ' | '.join(n.t for n in ns)
    fallas = []
    if not any(mp.bs(n.t) is not None and abs(mp.bs(n.t) - monto) < 0.01 for n in ns):
        fallas.append('monto')
    if origen not in txt:
        fallas.append('cuenta de origen')
    if destino and destino not in txt:
        fallas.append('cuenta destino')
    if cuenta and '*' + cuenta[-4:] not in txt:
        fallas.append('cuenta')
    a_quien = ' '.join(n.t for n in ns if compacto(n.t).startswith('a ') and n.t.rstrip().endswith('?'))
    if cedula and not nombre and not re.search(r'(?<!\d)0*%s(?!\d)' % cedula, re.sub(r'[.\-]', '', a_quien or txt)):
        fallas.append('cédula')
    # otros bancos: el nombre que muestra puede ser el guardado o el del banco; alcanza con una palabra del nombre
    if nombre and not any(p in compacto(a_quien or txt) for p in compacto(nombre).split() if len(p) >= 3):
        fallas.append('nombre')
    return fallas


def aceptar_y_pedir_huella():
    """Igual que en Tpago: Aceptar → "Identificación Biométrica" (nunca otro método). La huella es tuya."""
    T = mp.T
    ns = T.pantalla()
    ok = [n for n in ns if n.clase == 'Button' and compacto(n.t) == 'aceptar']
    if not ok:
        mp.frenar('No encontré el botón Aceptar', 'transf_verifica')
    T.tocar(ok[0].x, ok[0].y)
    ns = mp.esperar_pantalla(lambda v: hay(v, 'Método de seguridad') or exito(v) or
                             any(h in n.t for n in v for h in mp.HUELLA_SISTEMA), mp.ESPERA_PASO_S)
    if not ns:
        mp.frenar('Toqué Aceptar y no apareció "Método de seguridad" ni la huella', 'transf_metodo')
    if exito(ns):
        return 'listo'       # 15/12: entre cuentas propias Aceptar pasó directo al ¡Listo!, sin huella
    if hay(ns, 'Método de seguridad'):
        bio = nodo(ns, 'Identificación Biométrica')
        if not bio:
            mp.frenar('En "Método de seguridad" no está "Identificación Biométrica": elegí vos', 'transf_metodo')
        T.tocar(bio.x, bio.y)
    return 'huella'


def exito(ns):
    return any(any(e in compacto(n.t) for e in EXITO) for n in ns)


def esperar_listo():
    """La referencia, '' si salió sin referencia visible, None si no vio el éxito, ('error', texto) si hubo error."""
    ns = mp.esperar_pantalla(lambda v: exito(v) or mp.error_en(v), mp.ESPERA_LISTO_S, 3)
    if not ns:
        return None
    if not exito(ns) or mp.error_en(ns):
        base = mp.T.guardar('error_transferencia')   # la pantalla de error queda en Descargas antes de cerrarla
        return ('error', mp.cerrar_error(ns) or 'error', base)
    for n in ns:
        if 'referencia' in compacto(n.t):
            if len(digitos(n.t)) >= 4:
                return digitos(n.t)
            abajo = sorted([o for o in ns if 0 < o.y - n.y < 80 and len(digitos(o.t)) >= 4], key=lambda o: o.y)
            mismo = [o for o in ns if abs(o.y - n.y) < 30 and o.x > n.x and len(digitos(o.t)) >= 4]
            if mismo or abajo:
                return digitos((mismo or abajo)[0].t)
    return ''


def volver_al_resumen():
    """Después de la recarga: botón de cierre del comprobante, o Atrás, hasta ver la barra con "Transferencias".
    Si no vuelve, abre Mercantil de nuevo (y pide la huella otra vez)."""
    T = mp.T
    for _ in range(5):
        ns = T.pantalla()
        if nodo(ns, 'Transferencias') and nodo(ns, 'Resumen'):
            if hay(ns, 'Resumen financiero'):
                return ns
            res = nodo(ns, 'Resumen')
            T.tocar(res.x, res.y)
            v = mp.esperar_pantalla(lambda x: hay(x, 'Resumen financiero'), mp.ESPERA_PASO_S)
            if v:
                return v
        b = [n for n in ns if compacto(n.t) in ('finalizar', 'listo', 'ir al inicio', 'volver al inicio', 'cerrar',
                                                 'salir', 'volver')]
        if b:
            T.tocar(b[0].x, b[0].y)
        else:
            T.atras()
        T.esperar(1.5)
    T.avisar('Mercantil', 'Recarga hecha. Abro Mercantil de nuevo para la transferencia: poné tu huella otra vez.')
    return mp.entrar()


def boton(ns, textos):
    b = [n for n in ns if n.clase == 'Button' and compacto(n.t) in textos]
    return b[0] if b else None


def nuevo_beneficiario(ns):
    """Terceros y otros bancos abren en "Selecciona el beneficiario" (la lista guardada): el botón "Agregar" lleva al
    formulario con la cuenta y la cédula. No se elige uno guardado: la cuenta se escribe siempre."""
    if campo_de(ns, 'cuenta'):
        return ns
    T = mp.T
    if not boton(ns, ('agregar',)):
        mp.frenar('En "Selecciona el beneficiario" no encontré "Agregar"', 'transf_beneficiario')

    def toca(v):
        b = boton(v, ('agregar',))
        if b:
            T.tocar(b.x, b.y)
    return mp.paso(toca, lambda v: campo_de(v, 'cuenta') is not None, 'transf_beneficiario',
                   'Toqué "Agregar" y no apareció dónde escribir la cuenta',
                   antes=lambda v: boton(v, ('agregar',)) is not None and campo_de(v, 'cuenta') is None)


def continuar_a_monto(ns):
    """Terceros y otros bancos (grabado): la hoja del beneficiario termina en "Continuar"; la siguiente trae
    "Transferir Bs." y "Desde mi cuenta"."""
    T = mp.T
    T.ocultar_teclado()
    ns = T.pantalla()
    if not boton(ns, ('continuar',)):
        T.bajar()
        ns = T.pantalla()
    if not boton(ns, ('continuar',)):
        mp.frenar('No encontré "Continuar" después de la cuenta y la cédula', 'transf_beneficiario')

    def toca(v):
        b = boton(v, ('continuar',))
        if b:
            T.tocar(b.x, b.y)
    return mp.paso(toca, lambda v: campo_de(v, 'monto') is not None, 'transf_hoja2',
                   'Toqué "Continuar" y no apareció dónde poner el monto',
                   antes=lambda v: boton(v, ('continuar',)) is not None and campo_de(v, 'monto') is None)


def a_verifica(ns):
    """El botón del final ("Transferir" en A mis cuentas) hasta "Verifica tu operación"."""
    T = mp.T
    T.ocultar_teclado()
    if not boton(ns, BOTONES_A_VERIFICA):
        T.bajar()
        ns = T.pantalla()
    b = boton(ns, BOTONES_A_VERIFICA)
    if not b:
        mp.frenar('No encontré el botón para seguir (Transferir) al final del formulario', 'transf_boton')
    return mp.paso(lambda v: T.tocar(b.x, b.y), lambda v: hay(v, 'Verifica tu operación'), 'transf_seguir',
                   'Toqué "%s" y no apareció "Verifica tu operación"' % b.t,
                   antes=lambda v: boton(v, BOTONES_A_VERIFICA) is not None and not hay(v, 'Verifica tu operación'))


def una_transferencia(ns, tipo, monto, origen, cuenta='', cedula='', nombre='', destino='', ensayo=False):
    """Desde el Resumen: arma la transferencia hasta Verifica y (si no es ensayo) toca Aceptar (y elige
    Identificación Biométrica si la pide). Devuelve 'listo' si ya salió (propias) o 'huella' si espera tu huella."""
    ns = ir_a_transferencias(ns, tipo)
    if tipo != 'propias':
        ns = nuevo_beneficiario(ns)
        ns = escribir_campo(ns, 'cuenta', cuenta, 'número de cuenta')
        ns = escribir_campo(ns, 'cedula', cedula, 'cédula')
        if tipo == 'otros':
            # el nombre no tiene que ser exacto (18/12: el teclado se comió el "De" del final): alcanza con que
            # estén sus dos primeras palabras. Cuenta y cédula sí, exactas.
            ns = escribir_campo(ns, 'nombre', nombre, 'nombre', comparar=compacto, alcanza=nombre_alcanza)
        if campo_de(ns, 'monto') is None:
            ns = continuar_a_monto(ns)
    ns = poner_monto(ns, monto)
    ns = elegir_cuenta_propia(ns, 'origen', origen, 'la cuenta de origen')
    if tipo == 'propias':
        ns = elegir_cuenta_propia(ns, 'destino_propia', destino, 'la cuenta destino')
    ns = a_verifica(ns)
    fallas = revisar(ns, monto, origen, cuenta, cedula, nombre, destino)
    if fallas:
        mp.frenar('En "Verifica tu operación" no coincide: %s. NO toques Aceptar' % ', '.join(fallas), 'transf_verifica')
    if ensayo:
        base = mp.T.guardar('ensayo_' + tipo)
        raise Frenado('Ensayo: llegué a "Verifica tu operación" (%s) y todo coincide. No toqué Aceptar: '
                      'cancelalo vos. Pantalla en Descargas/%s' % (NOMBRE_TIPO[tipo], base))
    return aceptar_y_pedir_huella()


def recargar(ns, recarga, desde, ensayo=False):
    """Pasa Bs de la otra cuenta a la *1238 y espera el éxito. Devuelve la pantalla del Resumen para seguir."""
    T = mp.T
    T.avisar('Mercantil: primero recargo la %s' % CUENTA_TRANSFERIR,
             'Paso Bs %s desde %s (no alcanzaba para la transferencia).' % (fmt(recarga), desde), 3)
    if una_transferencia(ns, 'propias', recarga, desde, destino=CUENTA_TRANSFERIR, ensayo=ensayo) == 'huella':
        T.avisar('Mercantil: recarga revisada ✅ · poné tu huella',
                 'Bs %s de %s a %s. Después sigo con la transferencia.' % (fmt(recarga), desde, CUENTA_TRANSFERIR), 5)
    ref = esperar_listo()
    if ref is None or isinstance(ref, tuple):
        raise Frenado('La recarga de la %s no terminó bien (%s). Revisá en la app si salió; la transferencia no la '
                      'hice' % (CUENTA_TRANSFERIR, tapar(ref[1]) if ref else 'no vi el éxito'))
    return volver_al_resumen()


def transferir(cuenta='', cedula='', nombre='', monto=0, tel=None, mov='', fin='', propias=False, ensayo=False, partes=0):
    T = mp.T = tel or mp.Telefono()
    import bexo_ntfy
    bexo_ntfy.SECUENCIA = bexo_ntfy.secuencia(mov)   # 21/12: todo el recorrido en una sola notificación
    if propias:
        if not monto or monto <= 0:
            raise Frenado('Monto inválido: %s' % monto)
        tipo = 'propias'
    else:
        tipo, cuenta, cedula, nombre = validar(cuenta, cedula, nombre, monto)
    ns = mp.entrar()
    saldos, ns = mp.leer_saldos(ns)
    if propias:                                  # a mano: pasar Bs de la otra cuenta a la *1238
        otras = {k: v for k, v in mp.usables(saldos).items() if k != CUENTA_TRANSFERIR}
        if CUENTA_TRANSFERIR not in saldos or not otras:
            raise Frenado('Para pasar entre tus cuentas necesito ver la %s y otra (vi: %s)%s'
                          % (CUENTA_TRANSFERIR, ', '.join(saldos), mp.nota_bloqueadas(saldos)))
        desde = max(otras, key=lambda k: otras[k])
        if otras[desde] < monto:
            raise Frenado('La %s tiene Bs %s: no alcanza para Bs %s' % (desde, fmt(otras[desde]), fmt(monto)))
        ns = recargar(ns, monto, desde, ensayo)
        T.avisar('Mercantil: pasé Bs %s a la %s ✅' % (fmt(monto), CUENTA_TRANSFERIR), 'Desde %s.' % desde, 3)
        return 'ok recarga'
    recarga, desde = planear(saldos, monto)
    if recarga:
        ns = recargar(ns, recarga, desde, ensayo)
        saldos, ns = mp.leer_saldos(ns)
        if saldos.get(CUENTA_TRANSFERIR, 0) < monto:
            raise Frenado('Después de la recarga la %s tiene Bs %s y hacen falta Bs %s'
                          % (CUENTA_TRANSFERIR, fmt(saldos.get(CUENTA_TRANSFERIR, 0)), fmt(monto)))
    a_quien = '%s …%s (%s)' % (NOMBRE_TIPO[tipo], cuenta[-4:], tapar(cedula))
    if una_transferencia(ns, tipo, monto, CUENTA_TRANSFERIR, cuenta, cedula, nombre, ensayo=ensayo) == 'huella':
        T.avisar('Mercantil: transferencia revisada ✅ · poné tu huella', 'Bs %s a %s desde %s'
                 % (fmt(monto), a_quien, CUENTA_TRANSFERIR), 5)
    ref = esperar_listo()
    if isinstance(ref, tuple):
        T.avisar('Mercantil mostró un error ⚠️', '"%s". Revisá en la app si salió; si salió, tocá FIN y mandale el '
                 'capture vos.%s' % (tapar(ref[1]), ' Pantalla en Descargas/%s.png' % ref[2] if len(ref) > 2 and ref[2]
                                     else ''), 4, mp.botones(mov, fin))
        return 'error después de la huella'
    if ref is None:
        T.avisar('Mercantil: no vi la transferencia exitosa', 'Pasaron %d s. Revisá en la app si salió; si salió, '
                 'tocá FIN.' % mp.ESPERA_LISTO_S, 4, mp.botones(mov, fin))
        return 'sin listo'
    mp.marcar_pagado(mov, ref, monto=monto)   # antes que el capture: si la planilla tarda, que no se pueda pagar dos veces
    capture = mp.capture_si_salio(mov, exitoso=exito)
    faltan = mp.faltan_partes(mov, partes)
    cual = ' (pago %s de %s)' % (mov.split('#')[1], partes) if partes and '#' in mov else ''
    # en un reparto, FIN recién cuando están todos (igual que en mercantil_pago.py)
    T.avisar('Mercantil: transferencia hecha ✅' + cual, 'Bs %s a %s · ref %s%s%s' % (
        fmt(monto), a_quien, ref or '?', '\n' + capture if capture else '', '\nFalta el pago %s: tocá ▶ Pago %d.' % (', '.join(map(str, faltan)), faltan[0])
        if faltan else ''), 4, mp.botones(mov, '' if faltan else fin, faltan=faltan))
    return 'ok ' + ref


def main():
    p = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    p.add_argument('--cuenta', default='', help='20 dígitos; 0105… = terceros Mercantil, otra = otros bancos')
    p.add_argument('--cedula', default='')
    p.add_argument('--nombre', default='', help='solo para otros bancos')
    p.add_argument('--monto', required=True, type=float, help='en Bs')
    p.add_argument('--propias', action='store_true', help='pasar --monto de la otra cuenta a la *1238')
    p.add_argument('--ensayo', action='store_true', help='llegar a Verifica y frenarse sin tocar Aceptar')
    p.add_argument('--mov', default='')
    p.add_argument('--fin', default='')
    p.add_argument('--partes', default=0, type=int)
    a = p.parse_args()
    if mp.ya_pagado(a.mov):
        sys.exit('El comprobante %s ya está pagado (%s): no lo pago de nuevo.' % (a.mov, PAGADOS))
    try:
        print(transferir(a.cuenta, a.cedula, a.nombre, a.monto, mov=a.mov, fin=a.fin, propias=a.propias,
                         ensayo=a.ensayo, partes=a.partes))
    except Frenado as e:
        print('Frenado:', e)
        try:
            titulo = 'Mercantil: ensayo listo 🧪' if str(e).startswith('Ensayo') else 'Mercantil: me frené ⚠️'
            # se frenó antes de tu huella: la transferencia no salió y se puede reintentar
            mp.T.avisar(titulo, tapar(e), 4, mp.botones(a.mov, a.fin, reintentar=not str(e).startswith('Ensayo')))
        except Exception:  # noqa: BLE001
            pass
        sys.exit(1)


if __name__ == '__main__':
    main()
