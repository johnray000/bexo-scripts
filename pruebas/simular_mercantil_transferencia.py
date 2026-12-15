#!/usr/bin/env python3
"""Simula mercantil_transferencia.py sobre pantallas INVENTADAS (las de Transferencias todavía no están grabadas).

  python3 pruebas/simular_mercantil_transferencia.py

Todo es inventado: cuentas, saldos, cédulas, nombres y los textos de las pantallas de Transferencias. Sirve para
revisar las reglas (cuenta *1238, recarga desde la otra, qué datos pide cada tipo) y que ante la duda se frene.
Cuando llegue la grabación, estas pantallas se cambian por las reales.
"""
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


class Fake:
    def __init__(self, saldos=None, textos_menu=('Cuentas propias', 'Terceros Mercantil', 'Otros bancos'),
                 huella=True, verifica_cambia=None, sin_nombre=False, borrar_nombre_tildes=False):
        self.saldos = dict(saldos or {'*1238': 50000.0, '*4321': 90000.0})
        self.menu, self.huella, self.verifica_cambia, self.sin_nombre = textos_menu, huella, verifica_cambia, sin_nombre
        self.p, self.tipo, self.lista, self.foco, self.avisos, self.hechas = 'cerrada', None, None, None, [], []
        self.toco_aceptar = 0
        self.limpiar()

    def limpiar(self):
        cuentas = list(self.saldos)
        self.f = dict(monto='0,00', origen=cuentas[0], destino=cuentas[-1], cuenta='Ingresa el número de cuenta',
                      cedula='Número de documento', nombre='Nombre y apellido')

    def fila(self, k):
        return 'Cta. Corriente %s - Bs. %s' % (k, mp.fmt(self.saldos[k]))

    def barra(self):
        return [t('Resumen', 114, 2230), t('Transferencias', 341, 2230), t('Recargas', 741, 2230)]

    # --- pantallas ---
    def pantalla(self):
        p = self.p
        if p == 'resumen':
            return [t('Resumen financiero', 300, 300), t('Cuentas', 200, 500)] + self.barra()
        if p == 'cuentas':
            ns = [t('Resumen financiero', 300, 300)] + self.barra()
            for i, (k, v) in enumerate(self.saldos.items()):
                ns += [t('Cuenta Corriente ' + k, 200, 600 + 150 * i), t(mp.fmt(v), 850, 600 + 150 * i)]
            return ns
        if p == 'menu':
            return [t('Transferencias', 540, 200)] + [t(x, 540, 600 + 200 * i) for i, x in enumerate(self.menu)]
        if p == 'form':
            if self.lista:
                return [t(self.fila(k), 540, 1500 + 120 * i) for i, k in enumerate(self.saldos)]
            ns = [t('Ingresa los datos', 540, 200), t('Monto:', 200, 400), t(self.f['monto'], 540, 480, 'EditText'),
                  t('Desde mi cuenta:', 200, 600), t(self.fila(self.f['origen']), 540, 680)]
            if self.tipo == 'propias':
                ns += [t('Hacia mi cuenta:', 200, 800), t(self.fila(self.f['destino']), 540, 880)]
            else:
                ns += [t('Número de cuenta:', 200, 800), t(self.f['cuenta'], 540, 880, 'EditText'),
                       t('Documento de identidad:', 200, 1000), t(self.f['cedula'], 540, 1080, 'EditText')]
                if self.tipo == 'otros' and not self.sin_nombre:
                    ns += [t('Nombre del beneficiario:', 200, 1200), t(self.f['nombre'], 540, 1280, 'EditText')]
            return ns + [t('Continuar', 540, 2000, 'Button')]
        if p == 'verifica':
            f = self.f
            ns = [t('Verifica tu operación', 540, 200), t('Bs. ' + f['monto'], 540, 400),
                  t('Desde: Cta. Corriente ' + f['origen'], 540, 500)]
            if self.tipo == 'propias':
                ns.append(t('Hacia: Cta. Corriente ' + f['destino'], 540, 600))
            else:
                ns += [t('Cuenta: ' + f['cuenta'], 540, 600), t('V-' + '{:,}'.format(int(f['cedula'])).replace(',', '.'), 540, 700)]
                if self.tipo == 'otros':
                    ns.append(t(f['nombre'], 540, 800))
            if self.verifica_cambia:
                ns = [n._replace(t=n.t.replace(*self.verifica_cambia)) for n in ns]
            return ns + [t('Aceptar', 540, 2000, 'Button')]
        if p == 'metodo':
            return [t('Método de seguridad', 540, 300), t('Clave de operaciones', 540, 600),
                    t('Identificación Biométrica', 540, 800)]
        if p == 'huella':
            if self.huella:
                self.acreditar()
                self.p = 'listo'
            return [t('Toca el sensor de huellas digitales', 540, 1800)]
        if p == 'listo':
            return [t('¡Listo!', 540, 300), t('Tu transferencia fue exitosa', 540, 400), t('Nro. de referencia:', 300, 600),
                    t('555444333', 300, 660), t('Finalizar', 540, 2000, 'Button')]
        return []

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
        if p in ('resumen', 'cuentas') and tx == 'Cuentas':
            self.p = 'cuentas'
        elif p in ('resumen', 'cuentas') and tx == 'Transferencias':
            self.p = 'menu'
        elif p == 'menu' and tx in self.menu:
            self.tipo = ('propias', 'mercantil', 'otros')[self.menu.index(tx)]
            self.p = 'form'
            self.limpiar()
        elif p == 'form':
            if self.lista:
                self.f[self.lista] = tx.split()[2]
                self.lista = None
            elif tx.startswith('Cta. Corriente'):
                self.lista = 'origen' if hit.y == 680 else 'destino'
            elif hit.clase == 'EditText':
                self.foco = {480: 'monto', 880: 'cuenta', 1080: 'cedula', 1280: 'nombre'}[hit.y]
            elif tx == 'Continuar':
                self.p = 'verifica'
        elif p == 'verifica' and tx == 'Aceptar':
            self.toco_aceptar += 1
            self.p = 'metodo'
        elif p == 'metodo' and tx == 'Identificación Biométrica':
            self.p = 'huella'
        elif p == 'listo' and tx == 'Finalizar':
            self.p = 'resumen'

    def escribir(self, texto):
        k = self.foco
        if k == 'monto':
            previo = mp.digitos(self.f['monto']).lstrip('0')
            self.f['monto'] = mp.fmt(int(previo + texto) / 100)
        elif k == 'nombre':
            self.f['nombre'] = texto.replace('%s', ' ')
        elif k:
            self.f[k] = texto

    def escribir_lento(self, texto, pausa=0):
        for c in texto:
            self.escribir(c)

    def borrar(self, n=14):
        if self.foco == 'monto':
            self.f['monto'] = '0,00'

    def abrir(self):
        self.p = 'resumen'

    def ancho(self):
        return 1080

    def bajar(self):
        pass

    def atras(self):
        pass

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
extra('la *1238 alcanza: no recarga', mt.planear({'*1238': 20000.0, '*4321': 1.0}, 15000) == (0, None))
extra('no alcanza: recarga lo que falta + 1 %, redondeado a 100, desde la otra',
      mt.planear({'*1238': 2000.0, '*4321': 90000.0}, 10000) == (8100, '*4321'), mt.planear({'*1238': 2000.0, '*4321': 90000.0}, 10000))
extra('con el margen no alcanza pero justo sí: recarga lo justo',
      mt.planear({'*1238': 2000.0, '*4321': 8000.0}, 10000) == (8000, '*4321'))
for nom, args, esperado in (('entre las dos no alcanza', ({'*1238': 2000.0, '*4321': 5000.0}, 10000), 'No alcanza'),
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
caso('terceros Mercantil: cuenta + cédula, desde *1238, hasta la huella', 'ok 555444333',
     revisar=lambda f: f.hechas == [('mercantil', 10000.0, '*1238', CTA_MERC)])
caso('otros bancos: cuenta + cédula + nombre (con tildes)', 'ok 555444333', cuenta=CTA_OTRO, nombre_tit=NOMBRE,
     revisar=lambda f: f.hechas == [('otros', 10000.0, '*1238', CTA_OTRO)])
caso('la *1238 no alcanza: primero recarga desde la otra y después transfiere', 'ok 555444333',
     saldos={'*4321': 90000.0, '*1238': 2000.0},
     revisar=lambda f: f.hechas == [('propias', 8100.0, '*4321', '*1238'), ('mercantil', 10000.0, '*1238', CTA_MERC)])
caso('aunque la app ponga otra cuenta de origen, elige la *1238', 'ok', saldos={'*4321': 90000.0, '*1238': 20000.0},
     revisar=lambda f: f.hechas[-1][2] == '*1238')
caso('entre las dos no alcanza: se frena sin tocar nada', 'No alcanza', saldos={'*1238': 2000.0, '*4321': 3000.0},
     revisar=lambda f: f.toco_aceptar == 0)
caso('a mano --propias: pasa Bs a la *1238', 'ok recarga', propias=True, monto=5000.0, cuenta='', cedula='',
     revisar=lambda f: f.hechas == [('propias', 5000.0, '*4321', '*1238')])
caso('ensayo: llega a Verifica y NO toca Aceptar', 'Ensayo: llegué', ensayo=True, revisar=lambda f: f.toco_aceptar == 0)
caso('ensayo con recarga: ensaya la recarga y no mueve nada', 'Ensayo: llegué', ensayo=True,
     saldos={'*1238': 2000.0, '*4321': 90000.0}, revisar=lambda f: f.toco_aceptar == 0 and not f.hechas)
caso('el menú dice otra cosa (no grabado): se frena', 'no encontré la opción de terceros Mercantil',
     textos_menu=('Mis cuentas', 'A otra persona', 'Otro banco'))
caso('otros bancos y el formulario no pide nombre: se frena', 'No encontré el campo nombre', cuenta=CTA_OTRO,
     nombre_tit=NOMBRE, sin_nombre=True)
caso('Verifica muestra otra cédula: se frena y dice NO toques Aceptar', 'NO toques Aceptar',
     verifica_cambia=('12.345.678', '12.345.679'), revisar=lambda f: f.toco_aceptar == 0)
caso('no ponés la huella: avisa que no vio la transferencia exitosa', 'sin listo', huella=False)
caso('recarga sin tu huella: no hace la transferencia', 'La recarga de la *1238 no terminó bien',
     saldos={'*1238': 2000.0, '*4321': 90000.0}, huella=False, revisar=lambda f: f.toco_aceptar == 1)
f = caso('a ntfy no van la cuenta ni la cédula completas', 'ok')
extra('avisos tapados', not any(CED in a or CTA_MERC in a for a in f.avisos), f.avisos[-1])

print('%d de %d casos bien' % (bien, n))
sys.exit(0 if bien == n else 1)
