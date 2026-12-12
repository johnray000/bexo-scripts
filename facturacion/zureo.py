#!/usr/bin/env python3
"""Zureo Lite (web) desde el VPS: primer paso para emitir solo las facturas que propone la hoja Facturar UY.

Emite las facturas que propone la hoja Facturar UY, guarda cada PDF en Drive y las anota en la hoja.
Sin --confirmar solo muestra qué haría. Ver docs/FACTURACION.md.

  python3 zureo.py --emitir                 # muestra la propuesta de la hoja
  python3 zureo.py --emitir --confirmar     # la emite (frena antes de generar si algo no coincide)
  python3 zureo.py --sincronizar 2026-12    # anota en la hoja lo emitido en Zureo (Delivery Hero incluida)

  python3 zureo.py --explorar          # guarda todo en ~/zureo_explorar
  python3 zureo.py --emitidos 2026-11   # lista lo emitido en Zureo en noviembre (para comparar con la hoja)
  python3 zureo.py --explorar --tunel  # igual, saliendo por el túnel del teléfono (si Zureo no deja entrar desde el VPS)

Lee ZUREO_URL (la dirección donde entrás a Zureo Lite), ZUREO_EMPRESA (código de empresa), ZUREO_USUARIO y
ZUREO_CLAVE de /etc/subir-ordenes.env
(o ~/.subir-ordenes.env). Lo instala y lo corre vps/zureo_instalar.sh.

El recorrido completo (próximo paso, ver docs/FACTURACION.md): leer la propuesta de Facturar UY, cargar cada
e-ticket hasta la pantalla de confirmación y avisar. El último toque es tuyo.
"""
import argparse
import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from subir_ordenes import leer_env  # noqa: E402
from midinero import NAVEGADOR, limpio, proxy_telefono, resumen, tapar, visibles  # noqa: E402

PERFIL = os.path.expanduser('~/.zureo_perfil')
EXPLORAR = os.path.expanduser('~/zureo_explorar')
# Secciones que se abren para mirar (menú o enlaces con estos textos).
SECCIONES = re.compile(r'venta|factur|ticket|comprobante|informe|nuevo|nueva|emitir', re.I)
# Lo que nunca se toca: cualquier botón que pueda emitir, guardar o mandar algo.
PROHIBIDO = re.compile(r'emitir|confirmar|guardar|grabar|enviar|aceptar|firmar|finalizar|cobrar|imprimir|eliminar|borrar|anular|renovar|tienda',
                       re.I)


def guardar(page, n, nombre):
    base = os.path.join(EXPLORAR, '%02d_%s' % (n, nombre))
    page.screenshot(path=base + '.png', full_page=True)
    html = re.sub(r'(type="password"[^>]*value=")[^"]*', r'\1***', page.content())
    with open(base + '.html', 'w') as fh:
        fh.write(html)
    texto = re.sub(r'\s+', ' ', page.inner_text('body') or '').strip()
    print('\n[%02d %s]\n  %s\n  texto: %s' % (n, nombre, resumen(page), texto[:400]), flush=True)


# Carteles que aparecen al entrar: solo se cierran botones de cartel (dentro de una ventanita) con estos textos.
CERRAR_CARTEL = re.compile(r'^(aceptar|cerrar|entendido|ok|continuar|no, gracias|ahora no|recordar m[aá]s tarde|×|x)$', re.I)
# Este se toca aunque no esté dentro de un cartel reconocido (es el aviso de renovar el certificado digital).
MAS_TARDE = re.compile(r'^recordar m[aá]s tarde$', re.I)
CARTELES = '[role=dialog], [role=alertdialog], .modal.show, .modal.in, .swal2-popup, .ui-dialog, .mat-dialog-container'


def _texto(e):
    return re.sub(r'\s+', ' ', (e.inner_text() or e.get_attribute('aria-label') or '')).strip()


def ocultar_carteles(page):
    """Saca de la pantalla (solo en este navegador) los carteles que quedaron. No le avisa nada a Zureo."""
    return page.evaluate("""() => {
        const c = document.querySelectorAll('.modal, .modal-backdrop, [uib-modal-window], [uib-modal-backdrop]');
        c.forEach(e => e.remove());
        document.body.classList.remove('modal-open');
        document.body.style.overflow = '';
        return c.length;
    }""")


def cerrar_carteles(page):
    """Cierra los carteles de aviso (por ejemplo el del certificado, con "Recordar más tarde").

    Toca solo botones de cierre del cartel de más arriba, con un clic directo (sin depender de que nada lo tape).
    Si después de 3 intentos sigue habiendo carteles, los saca de la pantalla de este navegador para poder mirar
    lo que hay abajo. Nunca toca "Renovar" ni nada que mande datos.
    """
    for _ in range(3):
        carteles = visibles(page, CARTELES)
        if not carteles:
            return
        arriba = carteles[-1]
        botones = [b for b in arriba.query_selector_all('button, a, [role=button], .close') if b.is_visible()]
        cierre = [b for b in botones if CERRAR_CARTEL.match(_texto(b)) or 'close' in (b.get_attribute('class') or '')]
        if not cierre:
            print('  Hay un cartel sin botón de cierre conocido: %s | botones: %s'
                  % (re.sub(r'\s+', ' ', arriba.inner_text() or '')[:120],
                     ', '.join(_texto(b) for b in botones if _texto(b)) or '-'), flush=True)
            break
        try:
            cierre[0].evaluate('e => e.click()')
            print('  Toco "%s" en un cartel' % (_texto(cierre[0]) or 'x'), flush=True)
        except Exception as e:
            print('  No pude tocar el botón del cartel: %s' % str(e)[:100], flush=True)
            break
        time.sleep(2)
    n = ocultar_carteles(page)
    if n:
        print('  Saqué de la pantalla %d cartel(es) que no se cerraban (en Zureo no cambia nada)' % n, flush=True)


def escribir(page, selector, valor):
    campos = visibles(page, selector)
    if campos:
        campos[0].fill(valor)
    return bool(campos)


def login(page, cfg):
    """Escribe código de empresa, usuario y contraseña (campos dominio, username y password de Zureo Lite)."""
    claves = []
    for _ in range(10):
        if '#/login' not in page.url:   # la sesión quedó guardada: ya está adentro
            return
        claves = visibles(page, 'input[type=password]')
        if claves:
            break
        time.sleep(2)
    if not claves:
        return
    escribir(page, 'input[name=dominio]', cfg['ZUREO_EMPRESA'])
    if not escribir(page, 'input[name=username]', cfg['ZUREO_USUARIO']):
        otros = [e for e in visibles(page, 'input') if (e.get_attribute('type') or 'text') in ('email', 'text')
                 and e.get_attribute('name') != 'dominio']
        if otros:
            otros[0].fill(cfg['ZUREO_USUARIO'])
    claves[0].fill(cfg['ZUREO_CLAVE'])
    boton = [b for b in visibles(page, 'button, input[type=submit]')
             if re.search(r'ingres|entrar|iniciar|login|acceder', (b.inner_text() or b.get_attribute('value') or ''), re.I)]
    if boton:
        boton[0].click()
    else:
        claves[0].press('Enter')
    try:
        page.wait_for_load_state('networkidle', timeout=20000)
    except Exception:
        pass
    time.sleep(3)


def enlaces_de_secciones(page):
    """Textos de menú y enlaces que llevan a ventas o facturas, sin repetir y sin nada prohibido."""
    vistos, salida = set(), []
    for e in visibles(page, 'a, [role=menuitem], [role=link], nav li, .menu li'):
        texto = re.sub(r'\s+', ' ', (e.inner_text() or '')).strip()
        if not texto or len(texto) > 40 or texto.lower() in vistos:
            continue
        if SECCIONES.search(texto) and not PROHIBIDO.search(texto):
            vistos.add(texto.lower())
            salida.append(texto)
    return salida


PRIORIDAD = ['cfeemitidos', 'diarioventas', 'resumenmensualventas', 'facturador', 'gestorcfe']
CONSULTAR = re.compile(r'^(consultar|buscar|filtrar|ver|aplicar)$', re.I)


def consultar_mes(page):
    """En un informe: pone desde el 1 del mes pasado hasta hoy y toca Consultar (solo muestra datos)."""
    import datetime
    hoy = datetime.date.today()
    desde = (hoy.replace(day=1) - datetime.timedelta(days=1)).replace(day=1)
    fechas = visibles(page, 'input[type=date]')
    if len(fechas) >= 2:
        fechas[0].fill(desde.isoformat())
        fechas[1].fill(hoy.isoformat())
        print('  Fechas: %s a %s' % (desde.strftime('%d/%m/%Y'), hoy.strftime('%d/%m/%Y')), flush=True)
    for b in visibles(page, 'button, a, [role=button], input[type=submit]'):
        if CONSULTAR.match(_texto(b) or (b.get_attribute('value') or '')):
            b.evaluate('e => e.click()')
            print('  Toco "%s"' % (_texto(b) or b.get_attribute('value')), flush=True)
            try:
                page.wait_for_load_state('networkidle', timeout=20000)
            except Exception:
                pass
            time.sleep(4)
            break
    else:
        print('  (no encontré botón para consultar)', flush=True)


def mostrar_datos(nuevas):
    """Qué datos trajo la web en esa pantalla: dirección, cantidad de filas, campos y un ejemplo."""
    for r in nuevas:
        d = r['datos']
        filas = d if isinstance(d, list) else next((v for v in d.values() if isinstance(v, list)), None) \
            if isinstance(d, dict) else None
        if not filas:
            continue
        ejemplo = filas[0]
        campos = ', '.join(list(ejemplo.keys())[:30]) if isinstance(ejemplo, dict) else type(ejemplo).__name__
        print('  datos: %s %s → %d filas\n    campos: %s\n    ejemplo: %s'
              % (r['metodo'], limpio(r['url'].split('?')[0]), len(filas), campos,
                 json.dumps(ejemplo, ensure_ascii=False)[:500]), flush=True)


def ir(page, url):
    """Abre una dirección sin esperar a que la página quede del todo quieta (Zureo sigue pidiendo datos de fondo)."""
    page.goto(url, wait_until='domcontentloaded', timeout=45000)
    try:
        page.wait_for_load_state('networkidle', timeout=15000)
    except Exception:
        pass
    time.sleep(2)


def una_sola_vez():
    """Si ya hay otra exploración corriendo (comparten el perfil del navegador), no arranca otra."""
    import fcntl
    candado = open(os.path.expanduser('~/.zureo.lock'), 'w')
    try:
        fcntl.flock(candado, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        raise SystemExit('Ya hay una exploración de Zureo corriendo. Esperá a que termine o frenala con: pkill -f zureo.py')
    return candado


def explorar(tunel):
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    for k in ('ZUREO_URL', 'ZUREO_EMPRESA', 'ZUREO_USUARIO', 'ZUREO_CLAVE'):
        if not cfg.get(k):
            raise SystemExit('Falta %s en el .env (lo pide vps/zureo_instalar.sh)' % k)
    shutil.rmtree(EXPLORAR, ignore_errors=True)
    os.makedirs(EXPLORAR)
    respuestas = []

    def al_responder(r):
        if 'json' in (r.headers.get('content-type') or '') and r.request.resource_type in ('xhr', 'fetch'):
            try:
                cuerpo = r.request.post_data
                try:
                    cuerpo = tapar(json.loads(cuerpo)) if cuerpo else None
                except ValueError:
                    pass
                respuestas.append({'url': r.url, 'estado': r.status, 'metodo': r.request.method, 'envio': cuerpo,
                                   'datos': tapar(r.json())})
            except Exception:
                pass

    with sync_playwright() as p:
        extra = {'proxy': proxy_telefono()} if tunel else {}
        nav = p.chromium.launch_persistent_context(PERFIL, headless=True, locale='es-UY',
                                                   timezone_id='America/Montevideo',
                                                   viewport={'width': 1280, 'height': 900},
                                                   user_agent=NAVEGADOR, **extra)
        page = nav.pages[0] if nav.pages else nav.new_page()
        page.on('response', al_responder)
        page.on('framenavigated', lambda f: f == f.page.main_frame and print('  → %s' % limpio(f.url), flush=True))
        ir(page, cfg['ZUREO_URL'])
        time.sleep(3)
        guardar(page, 1, 'entrada')
        login(page, cfg)
        time.sleep(3)
        guardar(page, 2, 'despues_login')
        if visibles(page, 'input[type=password]'):
            texto = re.sub(r'\s+', ' ', page.inner_text('body') or '')
            error = re.search(r'(usuario[^.]*incorrect[^.]*|c[oó]digo de empresa[^.]*)', texto, re.I)
            nav.close()
            raise SystemExit('\nNo pude entrar a Zureo%s. Revisá ZUREO_EMPRESA, ZUREO_USUARIO y ZUREO_CLAVE en '
                             '~/.subir-ordenes.env (o borrá esas líneas y corré de nuevo el instalador).'
                             % (': "%s"' % error.group(1).strip() if error else ''))
        cerrar_carteles(page)
        guardar(page, 3, 'inicio')
        enlaces = page.eval_on_selector_all('a[href]', """els => els.map(e =>
            [(e.innerText || e.getAttribute('title') || '').replace(/\\s+/g, ' ').trim(), e.getAttribute('href')])""")
        rutas, vistas = [], set()
        for texto, href in enlaces:
            if not href or '#/' not in href or href in vistas:
                continue
            vistas.add(href)
            rutas.append((texto, href))
        print('\nMenú de Zureo (texto → dirección):')
        for texto, href in rutas:
            print('  %s → %s' % (texto or '-', href))
        base = page.url.split('#')[0]
        # Primero lo que sirve para comparar con la hoja y para emitir; después el resto.
        mirar = []
        for clave in PRIORIDAD:
            mirar += [(t, h) for t, h in rutas if clave in h.lower() and (t, h) not in mirar]
        print('\nVoy a mirar: %s' % (', '.join(t or h for t, h in mirar) or 'nada'))
        n = 4
        for texto, href in mirar:
            try:
                antes = len(respuestas)
                ir(page, href if href.startswith('http') else base + href[href.index('#'):])
                time.sleep(3)
                cerrar_carteles(page)
                if '/informes/' in href:
                    consultar_mes(page)
                guardar(page, n, re.sub(r'\W+', '_', (texto or href).lower())[:30])
                mostrar_datos(respuestas[antes:])
                n += 1
            except Exception as e:
                print('  No pude abrir "%s": %s' % (texto or href, str(e)[:120]))
        nav.close()

    with open(os.path.join(EXPLORAR, 'datos_web.json'), 'w') as fh:
        json.dump(respuestas, fh, ensure_ascii=False, indent=1)
    print('\nRespuestas de datos de la web: %d (en datos_web.json)' % len(respuestas))
    print('Todo en %s. Copiá desde [01 entrada] hasta acá y pasáselo a Claude.' % EXPLORAR)


FILA = re.compile(r'(\d{2}/\d{2}/\d{4})(?: \d{2}:\d{2})?\s+(e[TF][^\n$]*?[A-Z]+-\d+)\s+(.*?)\s+\$\s*([\d.]+,\d{2})'
                  r'(?:\s+\$\s*[\d.]+,\d{2}){0,3}', re.S)


def leer_ventas(page, desde, hasta):
    """Listado de ventas de Zureo entre dos fechas: [(fecha, comprobante, contacto, importe total)]. Solo lee."""
    ir(page, page.url.split('#')[0] + '#/informes/informes/diarioventas')
    cerrar_carteles(page)
    for _ in range(10):   # espera el formulario del informe
        fechas = visibles(page, 'input[type=date]')
        if len(fechas) >= 2:
            break
        time.sleep(1.5)
    print('  Campos de fecha encontrados: %d' % len(fechas), flush=True)
    if len(fechas) >= 2:
        fechas[0].fill(desde.isoformat())
        fechas[1].fill(hasta.isoformat())
        time.sleep(1)
    for b in visibles(page, 'button, a, [role=button], input[type=submit]'):
        if CONSULTAR.match(_texto(b) or (b.get_attribute('value') or '')):
            b.evaluate('e => e.click()')
            print('  Toco "Consultar" (%s a %s)' % (desde.strftime('%d/%m/%Y'), hasta.strftime('%d/%m/%Y')), flush=True)
            break
    else:
        print('  No encontré el botón Consultar', flush=True)
    for _ in range(15):   # espera hasta 30 s a que aparezcan comprobantes en la grilla
        time.sleep(2)
        if re.search(r'e[TF]\S* \S+ [A-Z]+-\d+', page.inner_text('body') or ''):
            break
    filas = []
    for tr in page.query_selector_all('tr.dx-data-row, tbody tr'):   # la grilla, celda por celda
        celdas = [re.sub(r'\s+', ' ', td.inner_text() or '').strip() for td in tr.query_selector_all('td')]
        celdas = [c for c in celdas if c]
        if len(celdas) >= 4 and re.match(r'\d{2}/\d{2}/\d{4}', celdas[0]) and re.search(r'[A-Z]+-\d+', celdas[1]):
            filas.append((celdas[0][:10], celdas[1], celdas[2], celdas[-1]))
    texto = page.inner_text('body') or ''
    if not filas:   # si la grilla no tiene esa forma, se lee del texto de la página
        filas = [(f, c.strip(), n.strip(), '$ ' + t) for f, c, n, t in FILA.findall(texto)]
    if not filas:   # para ver qué pasó sin la captura
        i = texto.find('LISTADO DE VENTAS')
        print('  Lo que muestra la pantalla:\n  %s' % re.sub(r'\s+', ' ', texto[i if i >= 0 else 0:])[:900], flush=True)
        print('  Campos de fecha: %s' % [(e.get_attribute('name'), e.input_value()) for e in visibles(page, 'input')][:8])
    return filas


def emitidos(mes, tunel):
    """Muestra los comprobantes emitidos en Zureo en un mes (AAAA-MM), para comparar con la hoja. No emite nada."""
    import datetime
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    anio, m = (int(x) for x in mes.split('-'))
    desde = datetime.date(anio, m, 1)
    hasta = (desde.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
    os.makedirs(EXPLORAR, exist_ok=True)
    with sync_playwright() as p:
        extra = {'proxy': proxy_telefono()} if tunel else {}
        nav = p.chromium.launch_persistent_context(PERFIL, headless=True, locale='es-UY',
                                                   timezone_id='America/Montevideo',
                                                   viewport={'width': 1280, 'height': 900},
                                                   user_agent=NAVEGADOR, **extra)
        page = nav.pages[0] if nav.pages else nav.new_page()
        ir(page, cfg['ZUREO_URL'])
        login(page, cfg)
        time.sleep(3)
        if visibles(page, 'input[type=password]'):
            nav.close()
            raise SystemExit('No pude entrar a Zureo: revisá ZUREO_EMPRESA, ZUREO_USUARIO y ZUREO_CLAVE.')
        cerrar_carteles(page)
        filas = leer_ventas(page, desde, hasta)
        page.screenshot(path=os.path.join(EXPLORAR, 'ventas_%s.png' % mes), full_page=True)
        nav.close()
    print('\nComprobantes en Zureo del %s al %s: %d' % (desde.strftime('%d/%m/%Y'), hasta.strftime('%d/%m/%Y'), len(filas)))
    for f, c, n, t in filas:
        print('  %s  %-16s  %-34s  %s' % (f, c, n[:34], t))
    if not filas:
        print('  (no encontré filas: mirá %s/ventas_%s.png)' % (EXPLORAR, mes))


# ------------------------------------------------------------------ emitir (probado a mano el 12/12/2026)
FACTURADOR = '#/facturacion/facturador/'
ARTICULO = '001'          # (001) Gestión y Encargos a Domicilio
FACTURAS_DIR = os.path.expanduser('~/facturas_zureo')
SIN_IMPRIMIR = "window.print = function () { console.log('[zureo.py] impresión salteada'); };"


class Frenar(Exception):
    """Algo no coincide: se frena antes de generar y no se sigue con las demás."""


def webapp(cfg, cuerpo):
    """Habla con el Apps Script (18_FacturasZureo.gs) usando WEBAPP_URL y ORDENES_TOKEN del .env."""
    import urllib.request
    cuerpo = dict(cuerpo, token=cfg['ORDENES_TOKEN'])
    req = urllib.request.Request(cfg['WEBAPP_URL'], data=json.dumps(cuerpo).encode(),
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        res = json.loads(r.read().decode('utf-8', 'replace'))
    if res.get('error'):
        raise SystemExit('La planilla respondió: %s' % res['error'])
    return res


def abrir_zureo(p, cfg, tunel):
    """Navegador con la sesión guardada, sin cuadro de impresión, adentro de Zureo y sin carteles."""
    extra = {'proxy': proxy_telefono()} if tunel else {}
    nav = p.chromium.launch_persistent_context(PERFIL, headless=True, locale='es-UY',
                                               timezone_id='America/Montevideo',
                                               viewport={'width': 1440, 'height': 900},
                                               user_agent=NAVEGADOR, **extra)
    nav.add_init_script(SIN_IMPRIMIR)   # Zureo abre la impresión al generar: acá no hace falta
    page = nav.pages[0] if nav.pages else nav.new_page()
    ir(page, cfg['ZUREO_URL'])
    login(page, cfg)
    time.sleep(3)
    if visibles(page, 'input[type=password]'):
        nav.close()
        raise SystemExit('No pude entrar a Zureo: revisá ZUREO_EMPRESA, ZUREO_USUARIO y ZUREO_CLAVE.')
    cerrar_carteles(page)
    return nav, page


def _js(page, codigo, arg=None):
    return page.evaluate(codigo, arg)


def _boton(page, texto, en_cartel=False, espera=1.5):
    """Toca un botón por su texto exacto con un clic directo (Zureo a veces tapa los botones con fondos)."""
    ok = _js(page, """([t, cartel]) => {
        const zona = cartel ? [...document.querySelectorAll('.modal')].filter(m => getComputedStyle(m).display !== 'none')
                            : [document];
        for (const z of zona.reverse()) {
            const b = [...z.querySelectorAll('button, a')].find(x => x.innerText.trim().toLowerCase() === t.toLowerCase());
            if (b) { b.click(); return true; }
        }
        return false;
    }""", [texto, en_cartel])
    time.sleep(espera)
    return ok


def _total(page):
    m = re.search(r'Generar comprobante\s*\$\s*([\d.,]+)', page.inner_text('body') or '')
    return float(m.group(1).replace('.', '').replace(',', '.')) if m else None


def _valor(page, nombre):
    return page.eval_on_selector('input[name="%s"]' % nombre, 'e => e.value')


def separar_nombre(nombre):
    """'Fany Marisol Rodriguez Pineiro' → ('Fany Marisol', 'Rodriguez Pineiro'); 'Franco Lanzavecchia' → (Franco, …)."""
    partes = nombre.split()
    if len(partes) <= 1:
        return nombre, ''
    corte = 1 if len(partes) <= 3 else len(partes) // 2
    return ' '.join(partes[:corte]), ' '.join(partes[corte:])


def _plano(t):
    """Minúsculas y sin tildes, para comparar nombres ('Nicolás' = 'nicolas')."""
    import unicodedata
    return ''.join(c for c in unicodedata.normalize('NFD', t.lower().strip()) if unicodedata.category(c) != 'Mn')


def contacto_existente(page, nombre):
    """Busca el contacto en Zureo. Devuelve cómo está guardado ('benjamin gil', 'Lanzavecchia, Franco') o None."""
    nom, ape = separar_nombre(nombre)
    candidatos = {_plano(nombre), _plano('%s, %s' % (ape, nom)).strip(', ')}
    for buscar in filter(None, [ape, nombre]):
        lista = _js(page, """async f => {
            const $http = angular.element(document.body).injector().get('$http');
            const r = await $http.get('/api/zureo/utiles/get_contactos_basic?f=' + encodeURIComponent(f) + '&vP=true');
            return (Array.isArray(r.data) ? r.data : []).map(c => c.GuardarComo || '');
        }""", buscar)
        for g in lista:
            if _plano(g) in candidatos:
                return g
    return None


def cargar_contacto(page, nombre):
    if nombre.lower().startswith('consumidor final'):
        return
    existente = contacto_existente(page, nombre)
    if existente:
        page.fill('input[name="comprobante-contacto"]', existente)
        time.sleep(3)
        page.keyboard.press('Enter')
        time.sleep(3)
        print('    contacto: %s (ya estaba)' % existente)
    else:
        _js(page, """() => { const i = document.querySelector('input[name="comprobante-contacto"]');
                             i.closest('.input-group, div').parentElement.querySelector('button').click(); }""")
        time.sleep(2.5)
        nom, ape = separar_nombre(nombre)
        campos = page.locator('.modal input[placeholder="Ingresar..."]')
        campos.nth(2).fill(nom)    # Cédula, RUT, Nombres, Apellidos: en ese orden
        campos.nth(3).fill(ape)
        if not _boton(page, 'Grabar', en_cartel=True, espera=2.5):
            raise Frenar('no encontré el botón Grabar del contacto nuevo')
        _boton(page, 'Si', en_cartel=True, espera=3) or _boton(page, 'Sí', en_cartel=True, espera=3)
        print('    contacto: %s, %s (nuevo)' % (ape, nom))
    _boton(page, 'CONSERVAR', en_cartel=True, espera=2)   # "¿conservar los precios ya cargados?"


def emitir_una(page, base, f, fecha):
    """Carga una factura en el Facturador, revisa que todo coincida y la genera. Devuelve (comprobante, html)."""
    ir(page, base + FACTURADOR)
    cerrar_carteles(page)
    page.fill('input[name="comprobante-fecha"]', fecha)
    art = page.locator('input[placeholder="Buscar artículo o servicio existente"]')
    art.fill(ARTICULO)
    time.sleep(2.5)
    page.keyboard.press('Enter')
    time.sleep(3)
    page.fill('input[name="renglon-unitario"]', str(int(f['monto'])))
    page.keyboard.press('Tab')   # el precio se toma al salir del campo
    time.sleep(1.5)
    if not _boton(page, 'Agregar', espera=2):
        raise Frenar('no encontré el botón Agregar')
    cargar_contacto(page, f['nombre'])
    contacto, dia, total = _valor(page, 'comprobante-contacto'), _valor(page, 'comprobante-fecha'), _total(page)
    nom, ape = separar_nombre(f['nombre'])
    con_nombre = not f['nombre'].lower().startswith('consumidor final')
    if dia != fecha or total != float(f['monto']) or (con_nombre and _plano((ape or nom).split()[0]) not in _plano(contacto or '')):
        raise Frenar('no coincide antes de generar: contacto "%s", fecha %s, total %s (esperaba %s, %s, %s)'
                     % (contacto, dia, total, f['nombre'], fecha, f['monto']))
    if not _boton(page, 'Generar comprobante', espera=2.5) and not _js(page, """() => {
            const b = [...document.querySelectorAll('button')].find(x => /Generar comprobante/.test(x.innerText));
            if (b) { b.click(); return true } return false }"""):
        raise Frenar('no encontré Generar comprobante')
    time.sleep(2)
    with page.expect_response(lambda r: 'getPrint' in r.url, timeout=90000) as resp:
        if not (_boton(page, 'Si', en_cartel=True, espera=0) or _boton(page, 'Sí', en_cartel=True, espera=0)):
            raise Frenar('no apareció la confirmación "¿Desea generar el comprobante?"')
    html = desenvolver(resp.value.text())
    titulo = re.search(r'<title>[^<]*?([A-Z]+-\d+)\s*</title>', html)
    time.sleep(3)
    return (titulo.group(1) if titulo else '?'), html


def desenvolver(texto):
    """getPrint a veces viene como JSON ({"text": "<html…"} o "<html…"): devuelve el HTML."""
    t = texto.strip()
    if t.startswith('{'):
        return json.loads(t).get('text', t)
    if t.startswith('"'):
        return json.loads(t)
    return t


def html_a_pdf(nav, html):
    hoja = nav.new_page()
    try:
        hoja.set_content(html, wait_until='load')
        time.sleep(1)
        return hoja.pdf(format='A4', print_background=True,
                        margin={'top': '10mm', 'bottom': '10mm', 'left': '10mm', 'right': '10mm'})
    finally:
        hoja.close()


def datos_del_comprobante(html):
    """Del HTML de Zureo: fecha (AAAA-MM-DD), cliente y total."""
    texto = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', html.replace('\\"', '"')))
    fecha = re.search(r'Fecha:\s*(\d{2})/(\d{2})/(\d{4})', texto)
    cliente = re.search(r'Cliente:\s*([^<]+?)\s*<', html.replace('\\"', '"')) or re.search(r'Cliente:\s*(.+?)\s+Fecha:', texto)
    total = re.search(r'Total:\s*\$\s*([\d.,]+)', texto)
    return ('%s-%s-%s' % (fecha.group(3), fecha.group(2), fecha.group(1)) if fecha else None,
            cliente.group(1).strip() if cliente else '',
            float(total.group(1).replace('.', '').replace(',', '.')) if total else None)


def guardar_y_anotar(cfg, nav, comprobante, nombre, monto, fecha, mes, html):
    """PDF en ~/facturas_zureo/AAAA, en Drive (FACTURACION AAAA) y anotada en FACTURAS EMITIDAS."""
    import base64
    pdf = html_a_pdf(nav, html)
    archivo = '%s %s.pdf' % (comprobante, re.sub(r'[^\w .-]', '', nombre).strip())
    carpeta = os.path.join(FACTURAS_DIR, fecha[:4])
    os.makedirs(carpeta, exist_ok=True)
    with open(os.path.join(carpeta, archivo), 'wb') as fh:
        fh.write(pdf)
    res = webapp(cfg, {'facturaZureo': 'anotar', 'facturas': [{
        'fecha': fecha, 'monto': monto, 'nombre': nombre, 'mes': mes, 'comprobante': comprobante,
        'archivo': archivo, 'pdf': base64.b64encode(pdf).decode()}]})
    url = (res.get('archivos') or [{}])[0].get('url', '')
    print('    %s guardada en Drive%s y %s en la hoja' % (archivo, (' (%s)' % url) if url else '',
                                                       'anotada' if res.get('anotadas') else 'ya estaba'))


def emitir(confirmar, fecha, tunel):
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    prop = webapp(cfg, {'facturaZureo': 'propuesta'})
    mes, facturas = prop['mes'], prop['facturas']
    fecha = fecha or (mes + '-16')
    print('Propuesta de la hoja para %s (%s):' % (mes, prop.get('resumen', '')))
    for f in facturas:
        print('  %-36s %10s' % (f['nombre'], '{:,.0f}'.format(f['monto']).replace(',', '.')))
    if not facturas:
        print('  Nada para facturar: el mes ya está facturado.')
        return
    print('Total: %s · fecha de las facturas: %s' % ('{:,.0f}'.format(sum(f['monto'] for f in facturas)).replace(',', '.'), fecha))
    if not confirmar:
        print('\nNo emití nada. Si está bien, corré lo mismo con --confirmar.')
        return
    hechas = []
    with sync_playwright() as p:
        nav, page = abrir_zureo(p, cfg, tunel)
        base = page.url.split('#')[0]
        for f in facturas:
            print('\n  Emitiendo %s por %s…' % (f['nombre'], f['monto']))
            try:
                comprobante, html = emitir_una(page, base, f, fecha)
            except Frenar as e:
                page.screenshot(path=os.path.join(FACTURAS_DIR, 'frenado.png'), full_page=True)
                print('\n  FRENÉ antes de generar la de %s: %s\n  (captura en %s/frenado.png). Las anteriores quedaron hechas.'
                      % (f['nombre'], e, FACTURAS_DIR))
                break
            print('    generada: %s' % comprobante)
            guardar_y_anotar(cfg, nav, comprobante, f['nombre'], f['monto'], fecha, mes, html)
            hechas.append(comprobante)
        nav.close()
    print('\nListo: %d de %d facturas emitidas (%s).' % (len(hechas), len(facturas), ', '.join(hechas)))


def pdf_de(ids, mes, tunel):
    """Vuelve a bajar comprobantes ya emitidos (por número interno de Zureo, ej. 136-141), los guarda en Drive
    y los anota en la hoja si faltan. mes = mes que cubren (AAAA-MM); por defecto, el de la fecha."""
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    with sync_playwright() as p:
        nav, page = abrir_zureo(p, cfg, tunel)
        for i in ids:
            texto = _js(page, """async i => {
                const $http = angular.element(document.body).injector().get('$http');
                const r = await $http.get('/api/zureo/utiles/getPrint?t=0&i=' + i, {transformResponse: x => x});
                return r.data; }""", i)
            html = desenvolver(texto or '')
            titulo = re.search(r'<title>[^<]*?([A-Z]+-\d+)\s*</title>', html)
            fecha, cliente, total = datos_del_comprobante(html)
            if not (titulo and fecha and total):
                print('  %s: no lo pude leer' % i)
                continue
            nombre = cliente
            if ',' in cliente:   # "Lanzavecchia, Franco" → "Franco Lanzavecchia"
                ape, nom = [x.strip() for x in cliente.split(',', 1)]
                nombre = '%s %s' % (nom, ape)
            print('  %s %s %s %s' % (titulo.group(1), fecha, nombre, total))
            guardar_y_anotar(cfg, nav, titulo.group(1), nombre.title() if nombre.islower() else nombre,
                             total, fecha, mes or fecha[:7], html)
        nav.close()


def sincronizar(mes, tunel):
    """Lee lo emitido en Zureo ese mes y anota en la hoja lo que falte. La de Delivery Hero (la hacés vos desde el
    email) se anota como del mes anterior, igual que siempre."""
    import datetime
    from playwright.sync_api import sync_playwright
    cfg = leer_env()
    anio, m = (int(x) for x in mes.split('-'))
    desde = datetime.date(anio, m, 1)
    hasta = (desde.replace(day=28) + datetime.timedelta(days=4)).replace(day=1) - datetime.timedelta(days=1)
    with sync_playwright() as p:
        nav, page = abrir_zureo(p, cfg, tunel)
        filas = leer_ventas(page, desde, hasta)
        nav.close()
    facturas = []
    for fecha, comp, contacto, total in filas:
        d, mm, a = fecha.split('/')
        monto = float(total.replace('$', '').replace('.', '').replace(',', '.').strip())
        numero = re.search(r'[A-Z]+-\d+', comp).group(0)
        if re.search(r'delivery hero', contacto, re.I):
            anterior = datetime.date(int(a), int(mm), 1) - datetime.timedelta(days=1)
            nombre, cubre = 'Delivery Hero', anterior.strftime('%Y-%m')
        else:
            nombre, cubre = contacto, '%s-%s' % (a, mm)
            if ',' in nombre:
                ape, nom = [x.strip() for x in nombre.split(',', 1)]
                nombre = '%s %s' % (nom, ape)
        facturas.append({'fecha': '%s-%s-%s' % (a, mm, d), 'monto': monto, 'nombre': nombre, 'mes': cubre,
                         'comprobante': numero})
    print('Zureo %s: %d comprobantes' % (mes, len(facturas)))
    for f in facturas:
        print('  %s %s %-34s %s (mes %s)' % (f['fecha'], f['comprobante'], f['nombre'][:34], f['monto'], f['mes']))
    if facturas:
        res = webapp(cfg, {'facturaZureo': 'anotar', 'facturas': facturas})
        print('Hoja: anotadas %s · ya estaban %s' % (', '.join(res['anotadas']) or 'ninguna',
                                                      len(res['salteadas'])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--explorar', action='store_true', help='entra y guarda las pantallas (no emite nada)')
    ap.add_argument('--emitidos', metavar='AAAA-MM', help='muestra lo emitido en Zureo ese mes (no emite nada)')
    ap.add_argument('--emitir', action='store_true', help='muestra la propuesta de la hoja (con --confirmar, la emite)')
    ap.add_argument('--confirmar', action='store_true', help='con --emitir: emite de verdad')
    ap.add_argument('--fecha', help='con --emitir: fecha de las facturas AAAA-MM-DD (por defecto el 16 del mes)')
    ap.add_argument('--pdf', metavar='136-141', help='baja comprobantes ya emitidos, los guarda en Drive y los anota')
    ap.add_argument('--mes', metavar='AAAA-MM', help='con --pdf: mes que cubren')
    ap.add_argument('--sincronizar', metavar='AAAA-MM', help='anota en la hoja lo emitido en Zureo ese mes (Delivery Hero incluida)')
    ap.add_argument('--tunel', action='store_true', help='salir por el túnel del teléfono')
    a = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)   # que cada línea llegue al log en el momento
    candado = una_sola_vez()  # noqa: F841 (se mantiene abierto mientras corre)
    if a.emitir:
        emitir(a.confirmar, a.fecha, a.tunel)
    elif a.pdf:
        ini, _, fin = a.pdf.partition('-')
        pdf_de(list(range(int(ini), int(fin or ini) + 1)), a.mes, a.tunel)
    elif a.sincronizar:
        sincronizar(a.sincronizar, a.tunel)
    elif a.emitidos:
        emitidos(a.emitidos, a.tunel)
    elif a.explorar:
        explorar(a.tunel)
    else:
        ap.error('usá --emitir, --sincronizar AAAA-MM, --pdf, --emitidos AAAA-MM o --explorar')


if __name__ == '__main__':
    main()
