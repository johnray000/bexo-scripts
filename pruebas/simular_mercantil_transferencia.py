#!/usr/bin/env python3
"""Simula mercantil_transferencia.py con los textos de las pantallas grabadas el 15/12 (grabación mercantil_transf).

  python3 pruebas/simular_mercantil_transferencia.py

Grabado (textos y posiciones copiados, sin datos reales; grabaciones mercantil_transf y mercantil_transf2): el menú,
"A mis cuentas" (formulario, Verifica, ¡Listo! sin huella), "Selecciona el beneficiario" con "Agregar", la hoja del
beneficiario (con nombre en otros bancos), la hoja del monto, el Verifica de terceros y de otros bancos, y el cartel
"En este momento no podemos procesar tu operación". INVENTADO: lo que sale después de Aceptar en terceros y otros
bancos (se simula como Tpago: Método de seguridad → huella → ¡Listo!). Cuentas, saldos, cédulas y nombres son
inventados.
"""
import re
import os
import sys
import tempfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
import binance_orden as b  # noqa: E402
import mercantil_pago as mp  # noqa: E402
import mercantil_transferencia as mt  # noqa: E402

N = b.N
CTA_MERC, CTA_OTRO = '01050000111122223333', '01020000444455556666'   # inventadas
CED, NOMBRE = '12345678', 'Ana María Pérez'                           # inventados


def t(texto, x, y, clase='TextView'):
    return N(texto, x, y, clase, '', True, None)


MENU = ('A mis cuentas Mercantil', 'A otras cuentas Mercantil', 'A otros bancos nacionales​')   # grabado
CARTEL = 'En este momento no podemos procesar tu operación, por favor intenta más tarde.'           # grabado


VACIOS_DE = {'cuenta': 'Número de cuenta o Tarjeta Efectivo', 'cedula': 'Número de documento', 'nombre': 'Nombre y apellido'}
VACIOS = set(VACIOS_DE.values())

class Fake:
    def __init__(self, saldos=None, textos_menu=MENU, huella=True, verifica_cambia=None, sin_nombre=False,
                 otros_no_abre=0, sin_hoja2=False, sin_agregar=False, nombre_banco='', come=0, come_lento=False,
                 corta_nombre=False):
        self.saldos = dict(saldos or {'*1238': 50000.0, '*0698': 90000.0})
        self.menu, self.huella, self.verifica_cambia, self.sin_nombre = textos_menu, huella, verifica_cambia, sin_nombre
        self.otros_no_abre, self.sin_hoja2 = otros_no_abre, sin_hoja2
        self.sin_agregar, self.nombre_banco = sin_agregar, nombre_banco
        self.corta_nombre, self.cedulas = corta_nombre, []
        self.p, self.tipo, self.lista, self.foco, self.avisos, self.hechas = 'cerrada', None, None, None, [], []
        self.toco_aceptar, self.cartel = 0, None
        self.come, self.come_lento = come, come_lento
        self.limpiar()

    def limpiar(self):
        cuentas = list(self.saldos)
        self.f = dict(monto='0,00', origen=cuentas[0], destino=cuentas[0], cuenta='Número de cuenta o Tarjeta Efectivo',
                      cedula='Número de documento', nombre='Nombre y apellido')

    def fila(self, k):
        return 'Cta. Corriente %s - Bs. %s' % (k, mp.fmt(self.saldos[k]))

    def barra(self):
        return [t('Resumen', 114, 2228), t('Transferencias', 341, 2229), t('Recargas', 741, 2229)]

    # --- pantallas ---
    def pantalla(self):
        p = self.p
        if self.cartel:
            return [t(self.cartel, 540, 849), t('Aceptar', 540, 1006, 'Button')] + self.pantalla_sin_cartel()
        return self.pantalla_sin_cartel()

    def pantalla_sin_cartel(self):
        p = self.p
        if p == 'resumen':
            return [t('Resumen financiero', 300, 300), t('Cuentas', 200, 500)] + self.barra()
        if p == 'cuentas':
            ns = [t('Resumen financiero', 300, 300)] + self.barra()
            for i, (k, v) in enumerate(self.saldos.items()):
                ns += [t('Cuenta Corriente ' + k, 200, 600 + 150 * i), t(mp.fmt(v), 850, 600 + 150 * i)]
            return ns
        if p == 'menu':
            return ([t(x, 467, 737 + 225 * i) for i, x in enumerate(self.menu)] +
                    [t('Límites diarios', 540, 1352, 'Button'), t('Transferencias', 540, 193)] + self.barra())
        lista_benef = [t('Selecciona el beneficiario', 540, 441), t('Transferencias', 540, 193),
                       t('Buscar...', 494, 670, 'EditText'), t('Fulano Inventado *2730', 512, 823),
                       t('Mengana Inventada *0953', 512, 989)]
        if p == 'lista_benef':                       # grabado: la lista guardada y "Agregar"
            return lista_benef + ([] if self.sin_agregar else [t('Agregar', 780, 1872, 'Button')]) + self.barra()
        if p == 'benef':                             # grabado (con la lista escondida que trae el volcado)
            ns = lista_benef + [t('Nro. de cuenta' + ('' if self.tipo == 'otros' else ' o Tarjeta Efectivo'), 543, 695),
                                t(self.f['cuenta'], 543, 810, 'EditText'),
                                t('Documento de identidad', 543, 989), t('V', 102, 1090),
                                t(self.f['cedula'], 597, 1090, 'EditText')]
            if self.tipo == 'otros' and not self.sin_nombre:
                ns += [t('Nombre del beneficiario', 543, 1268), t(self.f['nombre'], 543, 1383, 'EditText')]
            return ns + [t('Guardar beneficiario', 215, 1561), t('Continuar', 543, 1764, 'Button')] + self.barra()
        if p == 'form':
            if self.lista:
                return [t(self.fila(k), 540, 1500 + 120 * i) for i, k in enumerate(self.saldos)]
            ns = [t({'propias': 'A mis cuentas', 'mercantil': 'A otras cuentas Mercantil',
                     'otros': 'A otros bancos nacionales'}[self.tipo], 540, 441), t('Transferencias', 540, 193),
                  t('Transferir Bs.', 543, 695), t(self.f['monto'], 435, 792, 'EditText'),
                  t('Saldo restante (Bs.):1,00', 435, 881), t('Calcular', 942, 872)]
            if self.tipo == 'propias':
                ns += [t('Desde mi cuenta o tarjeta prepagada:', 543, 1084), t(self.fila(self.f['origen']), 516, 1200),
                       t('A mi cuenta:', 543, 1394), t(self.fila(self.f['destino']), 516, 1510)]
            else:
                ns += [t('A:', 543, 1049), t(self.a_quien(), 543, 1123),
                       t('Desde mi cuenta:', 543, 1084 + 116), t(self.fila(self.f['origen']), 516, 1200 + 116),
                       t('Concepto (opcional)', 543, 1516), t('Ingresa...', 543, 1622, 'EditText')]
            return ns + [t('Transferir', 543, 1837, 'Button')] + self.barra()
        if p == 'verifica':
            f = self.f
            ns = [t('Verifica tu operación', 540, 441), t('¿Transferir', 543, 626), t('Bs. ' + f['monto'], 543, 702)]
            if self.tipo == 'propias':                                  # grabado
                ns += [t('a mi Cta. Corriente %s?' % f['destino'], 543, 778),
                       t('Desde mi cuenta o tarjeta prepagada:', 538, 869), t('Cta. Corriente ' + f['origen'], 538, 925)]
            else:                                                       # grabado
                ns += [t('a %s?' % self.a_quien(), 543, 778), t('Cuenta a debitar:', 538, 869),
                       t('Cta. Corriente ' + f['origen'], 538, 925), t('Concepto:', 538, 1093),
                       t('Transferencia a terceros Mercantil' if self.tipo == 'mercantil' else 'Transferencia a otro Banco',
                         538, 1159)]
            if self.verifica_cambia:
                ns = [n._replace(t=n.t.replace(*self.verifica_cambia)) for n in ns]
            return ns + [t('Cancelar', 289, 1197, 'Button'), t('Aceptar', 797, 1197, 'Button')] + self.barra()
        if p == 'metodo':                                               # como en Tpago
            return [t('Método de seguridad', 540, 300), t('Clave de operaciones', 540, 600),
                    t('Identificación Biométrica', 540, 800)]
        if p == 'huella':
            if self.huella:
                self.acreditar()
                self.p = 'listo'
            return [t('Toca el sensor de huellas digitales', 540, 1800)]
        if p == 'listo':                                                # grabado
            return [t('Transferencias', 464, 192), t('¡Listo!', 540, 633), t('Tu transferencia fue exitosa', 540, 694),
                    t('Monto (Bs.):', 540, 765), t(self.f['monto'], 540, 817), t('Nro. de referencia:', 540, 868),
                    t('0062000555444', 540, 920)] + self.barra()
        return []

    def a_quien(self):
        """Como lo muestra Mercantil: "V12345678 *3333" (terceros) o "Ana María Pérez *6666 - Banco …" (otros)."""
        f = self.f
        if self.tipo == 'mercantil':
            return 'V%s *%s' % (f['cedula'], f['cuenta'][-4:])
        return '%s *%s - Banco De Venezuela S.a.c.a. Banco Universal' % (self.nombre_banco or f['nombre'], f['cuenta'][-4:])

    def acreditar(self):
        monto = mp.bs(self.f['monto'])
        self.saldos[self.f['origen']] -= monto
        if self.tipo == 'propias':
            self.saldos[self.f['destino']] += monto
        self.hechas.append((self.tipo, monto, self.f['origen'], self.f['destino'] if self.tipo == 'propias' else self.f['cuenta']))

    # --- toques ---
    def tocar(self, x, y):
        ns = self.pantalla()
        hit = min(ns, key=lambda n: abs(n.x - x) + abs(n.y - y)) if ns else None
        tx = hit.t if hit else ''
        p = self.p
        if self.cartel:
            if tx == 'Aceptar':
                self.cartel = None
            return
        if tx == 'Transferencias' and hit.y > 2000:
            self.p, self.lista = 'menu', None
        elif p == 'resumen' and tx == 'Cuentas':
            self.p = 'cuentas'
        elif tx == 'Resumen' and hit.y > 2000:
            self.p = 'resumen'
        elif p == 'menu' and tx in self.menu:
            self.tipo = ('propias', 'mercantil', 'otros')[self.menu.index(tx)]
            if self.tipo == 'otros' and self.otros_no_abre:
                self.otros_no_abre -= 1
                self.cartel = CARTEL
                return
            self.limpiar()
            self.p = 'form' if self.tipo == 'propias' else 'lista_benef'
        elif p == 'lista_benef' and tx == 'Agregar':
            self.p = 'benef'
        elif p == 'benef':
            if hit.clase == 'EditText':
                self.foco = {810: 'cuenta', 1090: 'cedula', 1383: 'nombre', 670: 'buscar'}[hit.y]
            elif tx == 'Continuar' and not self.sin_hoja2:
                self.p = 'form'
        elif p == 'form':
            if self.lista:
                self.f[self.lista] = tx.split()[2]
                self.lista = None
            elif tx.startswith('Cta. Corriente'):
                self.lista = 'origen' if hit.y in (1200, 1316) else 'destino'
            elif hit.clase == 'EditText' and hit.y == 792:
                self.foco = 'monto'
            elif tx == 'Transferir' and hit.clase == 'Button':
                self.p = 'verifica'
        elif p == 'verifica' and tx == 'Aceptar':
            self.toco_aceptar += 1
            if self.tipo == 'propias':                                  # grabado: sin huella
                self.acreditar()
                self.p = 'listo'
            else:
                self.p = 'metodo'
        elif p == 'metodo' and tx == 'Identificación Biométrica':
            self.p = 'huella'

    def escribir(self, texto):
        k = self.foco
        if k == 'monto':
            previo = mp.digitos(self.f['monto']).lstrip('0')
            self.f['monto'] = mp.fmt(int(previo + texto) / 100)
        elif k in ('cuenta', 'cedula', 'nombre'):
            if len(texto) > 2 and self.come:
                self.come -= 1
                texto = texto[:2] + texto[3:]
            texto = texto.replace('%s', ' ')
            self.f[k] = texto if self.f[k] in VACIOS else self.f[k] + texto
            if k == 'nombre' and self.corta_nombre and self.f[k].endswith(' De'):   # 18/12: el teclado se come el "De"
                self.f[k] = self.f[k][:-3]
            if k == 'cedula':
                self.cedulas.append(self.f[k])

    def escribir_lento(self, texto, pausa=0):
        for i, c in enumerate(re.findall(r'%s|.', texto)):
            if not (self.come_lento and self.foco != 'monto' and i == 2):
                self.escribir(c)

    def borrar(self, n=14):
        if self.foco == 'monto':
            self.f['monto'] = '0,00'
        elif self.foco in VACIOS_DE:
            self.f[self.foco] = VACIOS_DE[self.foco]

    def abrir(self):
        self.p = 'resumen'

    def ancho(self):
        return 1080

    def bajar(self):
        pass

    def atras(self):
        self.cartel = None

    def ocultar_teclado(self):
        self.foco = None

    def guardar(self, nombre):
        return 'mercantil_' + nombre

    def avisar(self, titulo, texto, prioridad=3, acciones=()):
        self.avisos.append(titulo + ' · ' + texto)

    def esperar(self, s):
        pass


mp.ESPERA_HUELLA_S = mp.ESPERA_LISTO_S = mp.ESPERA_PASO_S = mp.ESPERA_ABRIR_S = 2
mp.PAGADOS = tempfile.mktemp()
BLOQUEADAS = mp.CUENTAS_BLOQUEADAS
mp.CUENTAS_BLOQUEADAS = ()   # los casos de recarga prueban el mecanismo con las dos cuentas; abajo, con la *0698 bloqueada
bien = n = 0


def caso(nombre, esperado, cuenta=CTA_MERC, cedula=CED, nombre_tit='', monto=10000.0, propias=False, ensayo=False,
         revisar=None, **kw):
    global bien, n
    n += 1
    f = Fake(**kw)
    try:
        r = mt.transferir(cuenta, cedula, nombre_tit, monto, tel=f, propias=propias, ensayo=ensayo)
    except mp.Frenado as e:
        r = 'frenado: ' + str(e)
    ok = esperado in r and (revisar(f) if revisar else True)
    bien += bool(ok)
    print('%s %s → %s' % ('BIEN' if ok else 'MAL ', nombre, r[:150]))
    if not ok:
        print('    hechas:', f.hechas, '\n    avisos:', f.avisos[-3:])
    return f


def extra(nombre, ok, detalle=''):
    global bien, n
    n += 1
    bien += bool(ok)
    print('%s %s%s' % ('BIEN' if ok else 'MAL ', nombre, ' · ' + str(detalle) if detalle else ''))


# --- reglas, sin teléfono ---
extra('0105… es terceros Mercantil; otra cuenta, otros bancos', mt.tipo_de(CTA_MERC) == 'mercantil' and mt.tipo_de(CTA_OTRO) == 'otros')
extra('la *1238 alcanza: no recarga', mt.planear({'*1238': 20000.0, '*0698': 1.0}, 15000) == (0, None))
extra('no alcanza: recarga lo que falta + 3 %, redondeado a 100, desde la otra',
      mt.planear({'*1238': 2000.0, '*0698': 90000.0}, 10000) == (8300, '*0698'), mt.planear({'*1238': 2000.0, '*0698': 90000.0}, 10000))
extra('con el margen no alcanza pero justo sí: recarga lo justo',
      mt.planear({'*1238': 2000.0, '*0698': 8000.0}, 10000) == (8000, '*0698'))
for nom, args, esperado in (('entre las dos no alcanza', ({'*1238': 2000.0, '*0698': 5000.0}, 10000), 'No alcanza'),
                            ('no está la *1238', ({'*9999': 50000.0}, 100), 'No vi la cuenta *1238')):
    try:
        mt.planear(*args)
        r = 'no se frenó'
    except mp.Frenado as e:
        r = str(e)
    extra(nom, esperado in r, r)
for nom, args, esperado in (('cuenta corta', ('0105123', CED, '', 100), '20 dígitos'),
                            ('otros bancos sin nombre', (CTA_OTRO, CED, '', 100), 'hace falta el nombre'),
                            ('sin cédula', (CTA_MERC, '', '', 100), 'cédula')):
    try:
        mt.validar(*args)
        r = 'no se frenó'
    except mp.Frenado as e:
        r = str(e)
    extra(nom, esperado in r, r)
extra('Mercantil: el nombre no se usa aunque venga', mt.validar(CTA_MERC, 'V-12.345.678', 'X Y', 5)[3] == '')
extra('para adb: sin tildes y con %s', mt.para_adb('Ana María Núñez') == 'Ana%sMaria%sNunez', mt.para_adb('Ana María Núñez'))

# --- recorridos (pantallas inventadas) ---
caso('terceros Mercantil: cuenta + cédula, desde *1238, hasta la huella', 'ok 0062000555444',
     revisar=lambda f: f.hechas == [('mercantil', 10000.0, '*1238', CTA_MERC)])
caso('otros bancos: cuenta + cédula + nombre (con tildes)', 'ok 0062000555444', cuenta=CTA_OTRO, nombre_tit=NOMBRE,
     revisar=lambda f: f.hechas == [('otros', 10000.0, '*1238', CTA_OTRO)])
caso('la *1238 no alcanza: primero recarga desde la otra y después transfiere', 'ok 0062000555444',
     saldos={'*0698': 90000.0, '*1238': 2000.0},
     revisar=lambda f: f.hechas == [('propias', 8300.0, '*0698', '*1238'), ('mercantil', 10000.0, '*1238', CTA_MERC)])
caso('aunque la app ponga otra cuenta de origen, elige la *1238', 'ok', saldos={'*0698': 90000.0, '*1238': 20000.0},
     revisar=lambda f: f.hechas[-1][2] == '*1238')
caso('entre las dos no alcanza: se frena sin tocar nada', 'No alcanza', saldos={'*1238': 2000.0, '*0698': 3000.0},
     revisar=lambda f: f.toco_aceptar == 0)
caso('a mano --propias: pasa Bs a la *1238', 'ok recarga', propias=True, monto=5000.0, cuenta='', cedula='',
     revisar=lambda f: f.hechas == [('propias', 5000.0, '*0698', '*1238')])
caso('ensayo: llega a Verifica y NO toca Aceptar', 'Ensayo: llegué', ensayo=True, revisar=lambda f: f.toco_aceptar == 0)
caso('ensayo con recarga: ensaya la recarga y no mueve nada', 'Ensayo: llegué', ensayo=True,
     saldos={'*1238': 2000.0, '*0698': 90000.0}, revisar=lambda f: f.toco_aceptar == 0 and not f.hechas)
caso('el menú dice otra cosa: se frena', 'no encontré la opción de terceros Mercantil',
     textos_menu=('Mis cuentas', 'A otra persona', 'Otro banco'))
caso('15/12: otros bancos da "no podemos procesar" una vez: cierra el cartel, vuelve a tocar y sigue', 'ok',
     cuenta=CTA_OTRO, nombre_tit=NOMBRE, otros_no_abre=1)
caso('otros bancos no abre nunca: se frena con lo que dijo Mercantil', 'Mercantil dijo: "En este momento no podemos',
     cuenta=CTA_OTRO, nombre_tit=NOMBRE, otros_no_abre=99, revisar=lambda f: f.toco_aceptar == 0)
caso('terceros: Continuar no lleva al monto (hoja 2 no grabada): se frena', 'no apareció dónde poner el monto',
     sin_hoja2=True)
f = caso('recarga entre propias: Aceptar sale sin huella y no pide "poné tu huella" para la recarga', 'ok',
         saldos={'*1238': 2000.0, '*0698': 90000.0})
extra('avisos de la recarga', not any('recarga revisada' in a for a in f.avisos), [a[:50] for a in f.avisos])
caso('otros bancos y el formulario no pide nombre: se frena', 'No encontré el campo nombre', cuenta=CTA_OTRO,
     nombre_tit=NOMBRE, sin_nombre=True)
caso('terceros: sin "Agregar" en la lista de beneficiarios: se frena', 'no encontré "Agregar"', sin_agregar=True)
caso('otros bancos: Verifica muestra el nombre guardado en el banco (otro nombre de pila): sigue', 'ok',
     cuenta=CTA_OTRO, nombre_tit=NOMBRE, nombre_banco='Anita Perez')
caso('otros bancos: Verifica muestra otra persona: se frena', 'no coincide: nombre', cuenta=CTA_OTRO,
     nombre_tit=NOMBRE, nombre_banco='Pedro Gomez', revisar=lambda f: f.toco_aceptar == 0)
caso('Verifica muestra otra cédula: se frena y dice NO toques Aceptar', 'NO toques Aceptar',
     verifica_cambia=('V12345678', 'V12345679'), revisar=lambda f: f.toco_aceptar == 0)
caso('no ponés la huella: avisa que no vio la transferencia exitosa', 'sin listo', huella=False)
caso('recarga hecha pero sin tu huella en la transferencia: avisa sin listo', 'sin listo',
     saldos={'*1238': 2000.0, '*0698': 90000.0}, huella=False, revisar=lambda f: len(f.hechas) == 1)
caso('18/12: el campo se come un dígito: lo borra, lo escribe de a uno y sigue', 'ok 0062000555444', come=1)
caso('se come también la segunda vez: se frena antes de pagar y dice cuántos dígitos', 'dígitos) y tenía que ser', come=99, come_lento=True,
     revisar=lambda f: f.toco_aceptar == 0 and not f.hechas)
caso('18/12: la cédula llega "V01234567": se escribe 1234567 (sin el 0) y sigue', 'ok 0062000555444',
     cedula='V01234567', revisar=lambda f: f.cedulas and f.cedulas[-1] == '1234567')
extra('validar saca los ceros de adelante de la cédula', mt.validar(CTA_MERC, 'V-01.234.567', '', 5)[2] == '1234567')
caso('18/12: otros bancos y el teclado se come la última palabra del nombre: sigue igual', 'ok 0062000555444',
     cuenta=CTA_OTRO, nombre_tit='Ana Maria Perez De', corta_nombre=True)
extra('el nombre alcanza con las dos primeras palabras', mt.nombre_alcanza('Ana Maria Perez', 'Ana María Pérez De')
      and not mt.nombre_alcanza('Ana Perez', 'Ana María Pérez'))
f = caso('a ntfy no van la cuenta ni la cédula completas', 'ok')
extra('avisos tapados', not any(CED in a or CTA_MERC in a for a in f.avisos), f.avisos[-1])

# --- 24/12: la *0698 bloqueada (tiene saldo pero no se puede mover): todo desde la *1238, sin recargas ---
mp.CUENTAS_BLOQUEADAS = BLOQUEADAS
extra('la *0698 está bloqueada en mercantil_pago', '*0698' in mp.CUENTAS_BLOQUEADAS)
extra('la *1238 alcanza: igual que siempre', mt.planear({'*1238': 20000.0, '*0698': 90000.0}, 15000) == (0, None))
try:
    mt.planear({'*1238': 2000.0, '*0698': 90000.0}, 10000)
    r = 'no se frenó'
except mp.Frenado as e:
    r = str(e)
extra('la *1238 no alcanza: se frena, no recarga desde la bloqueada', 'no hay otra cuenta' in r and 'bloqueada' in r, r)
caso('transferencia con la *1238 corta: se frena sin tocar nada', 'bloqueada', saldos={'*1238': 2000.0, '*0698': 90000.0},
     revisar=lambda f: not f.hechas and f.toco_aceptar == 0)
caso('transferencia con la *1238 que alcanza: sale de la *1238', 'ok 0062000555444', saldos={'*1238': 20000.0, '*0698': 90000.0},
     revisar=lambda f: f.hechas == [('mercantil', 10000.0, '*1238', CTA_MERC)])
caso('a mano "--propias": no pasa nada desde la bloqueada', 'bloqueada', propias=True, saldos={'*1238': 2000.0, '*0698': 90000.0},
     revisar=lambda f: not f.hechas)
extra('Tpago: elige la *1238 aunque la *0698 tenga más', mp.elegir_cuenta({'*1238': 20000.0, '*0698': 90000.0}, 5000) == '*1238')
try:
    mp.elegir_cuenta({'*1238': 2000.0, '*0698': 90000.0}, 5000)
    r = 'no se frenó'
except mp.Frenado as e:
    r = str(e)
extra('Tpago: si la *1238 no alcanza, se frena y dice que la *0698 está bloqueada', 'Ninguna cuenta alcanza' in r and 'bloqueada' in r, r)

print('%d de %d casos bien' % (bien, n))
sys.exit(0 if bien == n else 1)
