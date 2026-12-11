// 27_Pagadores.gs — Quién te paga: de qué nombre y a qué cuenta tuya te paga cada contraparte, y la cuenta acumulada.
//
// Por ahora solo Bybit. Cada 4 h el teléfono (bybit_ordenes.py) manda las órdenes con dos datos más:
//   nombreReal — el nombre de la contraparte según Bybit (KYC)
//   cuentaPago — la cuenta de pago elegida en la orden (en tus ventas: la tuya donde te pagaron)
// recibirOrdenesBybit_ (16_Bybit.gs) llama a anotarPagadores_ y después a armarQuienMePaga.
//
// Hoja Pagadores_P2P: una fila por orden. "Pagó desde" sale de cruzar la venta con el depósito de Movs UY
// (mismo monto, hasta 36 h después de la orden): es el nombre que muestra tu banco. Si ese nombre no se parece
// al de Bybit, "¿Tercero?" dice "sí" (le pagó otra persona). Movs UY se lee lun-mié-vie, así que esto llega después.
// Hoja "Quién me paga": una fila por contraparte con lo acumulado (se rehace entera cada vez; no escribir en ella).
//
// A mano: armarQuienMePaga (27_Pagadores.gs) rehace el cruce con Movs UY y la hoja "Quién me paga".

var HOJA_PAGADORES = 'Pagadores_P2P';
var ENC_PAGADORES = ['Exchange', 'Orden', 'Fecha', 'Tipo', 'Contraparte', 'Nombre real', 'Cuenta de pago',
                     'Monto', 'Moneda', 'Pagó desde', 'Entró en', '¿Tercero?', 'Ref mov'];
var PG_ = {};
ENC_PAGADORES.forEach(function (h, i) { PG_[h] = i; });
var HOJA_QUIEN_ME_PAGA = 'Quién me paga';
var PAGO_VENTANA_ANTES_MS = 1 * 3600 * 1000;    // el depósito puede figurar un poco antes (relojes distintos)
var PAGO_VENTANA_DESPUES_MS = 36 * 3600 * 1000;

function hojaPagadores_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(HOJA_PAGADORES);
  if (!sh) {
    sh = ss.insertSheet(HOJA_PAGADORES);
    sh.getRange(1, 1, 1, ENC_PAGADORES.length).setValues([ENC_PAGADORES]).setFontWeight('bold');
    sh.setFrozenRows(1);
  }
  return sh;
}

function leerPagadores_(sh) {
  if (sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, sh.getLastRow() - 1, ENC_PAGADORES.length).getValues();
}

function escribirPagadores_(sh, filas) {
  var n = ENC_PAGADORES.length;
  filas.sort(function (a, b) { return new Date(b[PG_['Fecha']]) - new Date(a[PG_['Fecha']]); });
  if (sh.getLastRow() > 1) sh.getRange(2, 1, sh.getLastRow() - 1, n).clearContent();
  if (!filas.length) return;
  sh.getRange(2, PG_['Orden'] + 1, filas.length, 1).setNumberFormat('@');
  sh.getRange(2, PG_['Ref mov'] + 1, filas.length, 1).setNumberFormat('@');
  sh.getRange(2, 1, filas.length, n).setValues(filas);
  sh.getRange(2, PG_['Fecha'] + 1, filas.length, 1).setNumberFormat('dd/MM/yyyy HH:mm');
}

/** Lo llama recibirOrdenesBybit_ con las órdenes que mandó el teléfono. Solo las que traen nombreReal. */
function anotarPagadores_(lista, ex) {
  ex = ex || 'Bybit';
  var conDato = (lista || []).filter(function (o) { return o.numero && (o.nombreReal || o.cuentaPago); });
  if (!conDato.length) return 0;
  var sh = hojaPagadores_();
  var filas = leerPagadores_(sh);
  var porNum = {};
  filas.forEach(function (f) { if (f[0] === ex) porNum[String(f[PG_['Orden']])] = f; });
  var nuevas = 0;
  conDato.forEach(function (o) {
    var num = String(o.numero);
    var f = porNum[num];
    if (!f) {
      f = ENC_PAGADORES.map(function () { return ''; });
      f[0] = ex; f[PG_['Orden']] = num; f[PG_['Fecha']] = new Date(Number(o.hora));
      f[PG_['Tipo']] = o.tipo === 'BUY' ? 'Compra' : 'Venta';
      f[PG_['Contraparte']] = o.contraparte || '';
      f[PG_['Monto']] = Number(o.total) || 0; f[PG_['Moneda']] = o.fiat || '';
      filas.push(f);
      porNum[num] = f;
      nuevas++;
    }
    if (o.nombreReal) f[PG_['Nombre real']] = o.nombreReal;
    if (o.cuentaPago) f[PG_['Cuenta de pago']] = o.cuentaPago;
  });
  escribirPagadores_(sh, filas);
  return nuevas;
}

// Palabras de los bancos que no son nombre de nadie ("TRASPASO DE 4731176ILINK", "Transferencia recibida").
var NO_NOMBRE_PAGO = ['traspaso', 'transferencia', 'transf', 'recibida', 'recibido', 'deposito', 'ilink', 'red',
                      'pagos', 'pago', 'desde', 'cuenta', 'credito', 'abitab', 'redpagos', 'otros', 'bancos'];

/** Palabras de un nombre, sin tildes, números ni palabras de banco. */
function palabrasNombre_(t) {
  return normTxt_(t).replace(/[0-9]+/g, ' ').split(' ').filter(function (w) {
    return w.length > 2 && NO_NOMBRE_PAGO.indexOf(w) === -1;
  });
}

/** 'sí' si el nombre del banco no se parece al de Bybit, 'no' si se parece, '' si no se puede saber. */
function esTercero_(nombreBanco, nombreReal) {
  var a = palabrasNombre_(nombreBanco), b = palabrasNombre_(nombreReal);
  if (a.length < 2 || !b.length) return '';
  var comunes = a.filter(function (w) { return b.indexOf(w) !== -1; }).length;
  return comunes >= Math.min(2, b.length) ? 'no' : 'sí';
}

/** Depósitos de Movs UY (Registro BEXO) con su referencia, para cruzarlos con las ventas. */
function movsParaPagadores_() {
  if (!CONFIG.REGISTRO_BEXO_ID) return [];
  var sh = SpreadsheetApp.openById(CONFIG.REGISTRO_BEXO_ID).getSheetByName(HOJA_MOVS_UY);
  if (!sh || sh.getLastRow() < 2) return [];
  return sh.getRange(2, 1, sh.getLastRow() - 1, 6).getValues().map(function (r) {
    var f = r[0] instanceof Date ? new Date(r[0]) : null;
    var h = String(r[4] || '').match(/^(\d{1,2}):(\d{2})/);
    if (f && h) f.setHours(+h[1], +h[2], 0, 0);
    return { f: f, conHora: !!h, monto: Number(r[1]) || 0, nombre: String(r[2] || ''), cta: String(r[3] || ''),
             ref: String(r[3] || '') + '|' + String(r[5] || '') };
  }).filter(function (m) { return m.f && m.monto > 0 && m.ref.slice(-1) !== '|'; });
}

/**
 * Ejecutar a mano (o lo llama la subida de Bybit): cruza las ventas en UYU sin "Pagó desde" con Movs UY y rehace
 * la hoja "Quién me paga".
 */
function armarQuienMePaga() {
  var sh = hojaPagadores_();
  var filas = leerPagadores_(sh);
  var cruzadas = 0;
  var faltan = filas.filter(function (f) {
    return f[PG_['Tipo']] === 'Venta' && f[PG_['Moneda']] === 'UYU' && !f[PG_['Ref mov']];
  });
  if (faltan.length) {
    var movs = movsParaPagadores_();
    var usados = {};
    filas.forEach(function (f) { if (f[PG_['Ref mov']]) usados[f[PG_['Ref mov']]] = true; });
    // De la más vieja a la más nueva, para que cada depósito vaya a la primera venta que lo puede explicar.
    faltan.sort(function (a, b) { return new Date(a[PG_['Fecha']]) - new Date(b[PG_['Fecha']]); });
    faltan.forEach(function (f) {
      var t = new Date(f[PG_['Fecha']]).getTime();
      var monto = Number(f[PG_['Monto']]);
      var mejor = null, puntos = -1;
      movs.forEach(function (m) {
        if (usados[m.ref] || Math.abs(m.monto - monto) > 1) return;
        // Sin hora (solo fecha): vale todo ese día.
        var desde = m.conHora ? m.f.getTime() : m.f.getTime() + 24 * 3600 * 1000 - 1;
        var hasta = m.f.getTime();
        if (desde < t - PAGO_VENTANA_ANTES_MS || hasta > t + PAGO_VENTANA_DESPUES_MS) return;
        // Prefiere el que tiene el mismo nombre que Bybit; después el más cercano en el tiempo.
        var p = (esTercero_(m.nombre, f[PG_['Nombre real']]) === 'no' ? 1e12 : 0) - Math.abs(hasta - t);
        if (p > puntos || mejor === null) { mejor = m; puntos = p; }
      });
      if (!mejor) return;
      usados[mejor.ref] = true;
      f[PG_['Pagó desde']] = mejor.nombre;
      f[PG_['Entró en']] = mejor.cta;
      f[PG_['Ref mov']] = mejor.ref;
      f[PG_['¿Tercero?']] = esTercero_(mejor.nombre, f[PG_['Nombre real']]);
      cruzadas++;
    });
    if (cruzadas) escribirPagadores_(sh, filas);
  }
  var resumen = resumenQuienMePaga_(filas);
  Logger.log('Quién me paga: %s ventas cruzadas con Movs UY ahora; %s contrapartes', cruzadas, resumen);
  return { cruzadas: cruzadas, contrapartes: resumen };
}

/** Hoja "Quién me paga": una fila por contraparte de tus ventas completadas o en apelación. */
function resumenQuienMePaga_(filas) {
  var por = {};
  filas.forEach(function (f) {
    if (f[PG_['Tipo']] !== 'Venta') return;
    var clave = f[0] + '|' + (f[PG_['Contraparte']] || f[PG_['Nombre real']]);
    var c = por[clave] = por[clave] || { ex: f[0], quien: f[PG_['Contraparte']], nombres: {}, desde: {}, en: {},
                                          n: 0, uyu: 0, otras: {}, terceros: 0, primera: null, ultima: null };
    var fecha = new Date(f[PG_['Fecha']]);
    c.n++;
    if (f[PG_['Nombre real']]) c.nombres[f[PG_['Nombre real']]] = true;
    var contar = function (obj, k) { if (k) obj[k] = (obj[k] || 0) + 1; };
    contar(c.desde, f[PG_['Pagó desde']]);
    contar(c.en, f[PG_['Entró en']] || f[PG_['Cuenta de pago']]);
    if (f[PG_['Moneda']] === 'UYU') c.uyu += Number(f[PG_['Monto']]) || 0;
    else if (f[PG_['Moneda']]) c.otras[f[PG_['Moneda']]] = (c.otras[f[PG_['Moneda']]] || 0) + (Number(f[PG_['Monto']]) || 0);
    if (f[PG_['¿Tercero?']] === 'sí') c.terceros++;
    if (!c.primera || fecha < c.primera) c.primera = fecha;
    if (!c.ultima || fecha > c.ultima) c.ultima = fecha;
  });
  var lista = function (obj) {
    return Object.keys(obj).sort(function (a, b) { return obj[b] - obj[a]; })
      .map(function (k) { return obj[k] > 1 ? k + ' (' + obj[k] + ')' : k; }).join(' · ');
  };
  var enc = ['Exchange', 'Contraparte', 'Nombre real', 'Ventas', 'Total UYU', 'Otras monedas', 'Pagó desde',
             'Entró en', 'Pagos de terceros', 'Primera', 'Última'];
  var salida = Object.keys(por).map(function (k) {
    var c = por[k];
    return [c.ex, c.quien, Object.keys(c.nombres).join(' / '), c.n, Math.round(c.uyu),
            Object.keys(c.otras).map(function (m) { return m + ' ' + Math.round(c.otras[m]); }).join(' · '),
            lista(c.desde), lista(c.en), c.terceros, c.primera, c.ultima];
  }).sort(function (a, b) { return b[10] - a[10]; });
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(HOJA_QUIEN_ME_PAGA) || ss.insertSheet(HOJA_QUIEN_ME_PAGA);
  sh.clear();
  sh.getRange(1, 1, 1, enc.length).setValues([enc]).setFontWeight('bold');
  sh.setFrozenRows(1);
  if (salida.length) {
    sh.getRange(2, 1, salida.length, enc.length).setValues(salida);
    sh.getRange(2, 5, salida.length, 1).setNumberFormat('#,##0');
    sh.getRange(2, 10, salida.length, 2).setNumberFormat('dd/MM/yyyy');
  }
  return salida.length;
}
