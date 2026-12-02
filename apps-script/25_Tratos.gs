// ==========================================
// 25. TRATOS: CADA REMESA CONTADO GUARDA SU GANANCIA EN LA FILA
//
// Cuando un comprobante pasa a CONTADO el trato ya está cerrado: entraron X pesos y le diste al cliente
// X × tasa neta en Bs. Acá se anota en la misma fila de Movimientos, con la hoja Tasas de ese momento:
//   Bs            lo que le diste (pesos × tasa neta) o lo que te mandó (filas en Bs)
//   Tasa neta     la que le diste (Bs por peso)
//   Tasa mercado  Bs por peso a precio de mercado (USDT VES ÷ USDT ARS)
//   USDT ARS      precio del USDT en pesos
//   Ganancia USDT pesos ÷ USDT ARS × (1 − neta ÷ tasa mercado)
// Remesas VES → ARS (Bs a tus cuentas de Venezuela): le pasaste Bs ÷ tasa en pesos y esos Bs pagan remesas a la
// tasa neta, así que ganás Bs ÷ tasa ÷ USDT ARS × (tasa ÷ neta − 1).
//
// Una vez escrita, la fila no cambia aunque la hoja Tasas se mueva: es el registro del trato. Si corregís a mano
// la Tasa neta (o cualquier dato), borrá la Ganancia USDT y se vuelve a calcular con lo que dejaste.
// La Brújula (24_RemesasBrujula.gs) usa estas columnas cuando están.
//
// Corre sola en refrescarTodo (5_Dashboard.gs). La primera vez completa todo el historial.
// Usa de otros archivos: hojaMovimientos_, C, E_CONT (4), colEncabezado_, colOrden_ (11), esCuentaVe_, COL_TASA_VES (13),
// HOJA_TASAS (9).
// ==========================================

var TRATO_COLS = ['Bs', 'Tasa neta', 'Tasa mercado', 'USDT ARS', 'Ganancia USDT'];

/** Completa los tratos CONTADO que todavía no tienen Ganancia USDT. Devuelve cuántas filas escribió. */
function fijarTratos_() {
  var lock = LockService.getScriptLock();
  if (!lock.tryLock(10000)) return 0;   // la próxima vuelta lo hace
  try {
    var tasas = leerTasasTrato_();
    if (!tasas.length) return 0;
    var sh = hojaMovimientos_();
    if (sh.getLastRow() < 2) return 0;
    // Las columnas nuevas van al final: si la hoja no tiene lugar (achicarHojas deja 2 de colchón), se agregan.
    var head = sh.getRange(1, 1, 1, sh.getLastColumn()).getValues()[0].map(function (x) { return String(x).trim(); });
    var faltan = TRATO_COLS.filter(function (n) { return head.indexOf(n) < 0; }).length;
    if (faltan && sh.getMaxColumns() < sh.getLastColumn() + faltan) sh.insertColumnsAfter(sh.getMaxColumns(), sh.getLastColumn() + faltan - sh.getMaxColumns());
    var cols = TRATO_COLS.map(function (n) { return colEncabezado_(sh, n); });
    var colO = colOrden_(sh), colT = colEncabezado_(sh, COL_TASA_VES);
    var ancho = Math.max(sh.getLastColumn(), colO, colT, Math.max.apply(null, cols));
    var datos = sh.getRange(1, 1, sh.getLastRow(), ancho).getValues();
    var ahora = new Date(), n = 0;
    var salida = cols.map(function (c) { return datos.slice(1).map(function (r) { return [r[c - 1]]; }); });
    for (var i = 1; i < datos.length; i++) {
      var t = tratoDeFila_(datos[i], cols, colO, colT, tasas, ahora);
      if (!t) continue;
      t.forEach(function (v, k) { salida[k][i - 1][0] = v; });
      n++;
    }
    if (!n) return 0;
    // Las filas nuevas entran arriba: si entró una mientras calculaba, no se escribe (se hace en la próxima vuelta).
    var ids = sh.getRange(2, C.ID, datos.length - 1, 1).getValues();
    for (var j = 0; j < ids.length; j++) if (String(ids[j][0]) !== String(datos[j + 1][C.ID - 1])) return 0;
    cols.forEach(function (c, k) { sh.getRange(2, c, salida[k].length, 1).setValues(salida[k]); });
    return n;
  } catch (e) {
    logError_('TRATOS', e.message || e);
    return 0;
  } finally {
    lock.releaseLock();
  }
}

/**
 * Los 5 valores del trato para una fila de Movimientos, o null si no corresponde (no es CONTADO, ya tiene ganancia,
 * es plata tuya o no hay tasa de ese momento). Respeta lo que ya esté escrito a mano en cada columna.
 */
function tratoDeFila_(r, cols, colO, colT, tasas, ahora) {
  if (String(r[C.ESTADO - 1]).trim() !== E_CONT) return null;
  var ya = r[cols[4] - 1];
  if (ya !== '' && ya !== null && !isNaN(Number(ya))) return null;
  if (/john ray/i.test(String(r[C.NOMBRE - 1]))) return null;
  var mon = String(r[C.MONEDA - 1]).trim().toUpperCase();
  var ves = mon === 'VES' && esCuentaVe_(r[C.CUENTA - 1]);
  if (mon !== 'ARS' && !ves) return null;
  var monto = Number(r[C.MONTO - 1]) || 0;
  if (!(monto > 0)) return null;
  var f = fechaTrato_(r, colO, ahora);
  var x = f && tasaTratoEn_(tasas, f);
  if (!x) return null;
  var num = function (c) { var v = Number(r[c - 1]); return v > 0 ? v : 0; };
  var neta = num(cols[1]) || x.neta, tasa = num(cols[2]) || (ves && num(colT)) || x.tasa, usdtArs = num(cols[3]) || x.usdtArs;
  if (!(neta > 0 && tasa > 0 && usdtArs > 0)) return null;
  var bs, gan;
  if (ves) {
    bs = monto;
    gan = bs / tasa / usdtArs * (tasa / neta - 1);
  } else {
    bs = num(cols[0]) || Math.round(monto * neta);
    gan = monto / usdtArs * (1 - neta / tasa);
  }
  return [bs, neta, Math.round(tasa * 10000) / 10000, usdtArs, Math.round(gan * 100) / 100];
}

/** Cuándo se cerró el trato: la hora de la orden ("ENVIADA 27/11 19:36") o, si no, el día que llegó el comprobante. */
function fechaTrato_(r, colO, ahora) {
  var conAnio = function (mes, dia, hh, mm) {   // "27/11 19:36" no trae año: el más cercano hacia atrás
    var d = new Date(ahora.getFullYear(), mes, dia, hh || 0, mm || 0);
    if (d - ahora > 7 * 864e5) d.setFullYear(d.getFullYear() - 1);
    return d;
  };
  var m = String(r[colO - 1] || '').match(/(\d{1,2})\/(\d{1,2})\s+(\d{1,2}):(\d{2})/);
  if (m) return conAnio(+m[2] - 1, +m[1], +m[3], +m[4]);
  var rec = r[C.RECIBIDO - 1];
  if (rec instanceof Date) return rec;
  var meses = { ene: 0, feb: 1, mar: 2, abr: 3, may: 4, jun: 5, jul: 6, ago: 7, sep: 8, oct: 9, nov: 10, dic: 11 };
  var t = String(rec || '').toLowerCase().match(/(\d{1,2})\s+([a-z]{3})/);
  return t && meses[t[2]] !== undefined ? conAnio(meses[t[2]], +t[1], 12, 0) : null;
}

/** La hoja Tasas, de la más vieja a la más nueva: { f, neta, tasa, usdtArs }. */
function leerTasasTrato_() {
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(HOJA_TASAS);
  if (!sh || sh.getLastRow() < 2) return [];
  var v = sh.getDataRange().getValues();
  var h = v[0].map(function (x) { return String(x).trim(); });
  var iF = h.indexOf('Fecha'), iN = h.indexOf('Tasa neta'), iT = h.indexOf('Tasa'), iA = h.indexOf('USDT ARS');
  if (iF < 0 || iN < 0 || iT < 0 || iA < 0) return [];
  return v.slice(1).filter(function (r) { return r[iF] instanceof Date; })
    .map(function (r) { return { f: r[iF], neta: Number(r[iN]) || 0, tasa: Number(r[iT]) || 0, usdtArs: Number(r[iA]) || 0 }; })
    .filter(function (x) { return x.neta > 0 && x.neta < 5 && x.tasa > 0 && x.usdtArs > 0; })
    .sort(function (a, b) { return a.f - b.f; });
}

/** La última lectura de Tasas antes de f (la que estaba vigente cuando se cerró el trato). null si no hay ninguna antes. */
function tasaTratoEn_(tasas, f) {
  var x = null;
  for (var i = 0; i < tasas.length && tasas[i].f <= f; i++) x = tasas[i];
  return x;
}

/** Para correr a mano desde el editor: completa los tratos y dice cuántas filas escribió. */
function fijarTratosYa() {
  Logger.log(fijarTratos_() + ' tratos anotados');
}
