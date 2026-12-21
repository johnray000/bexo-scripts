// ==========================================
// 26_EstadoBot.gs — Dónde guarda el bot lo que va recordando
// ==========================================
// Propiedades del script = SOLO claves y configuración (unas 30, fijas). Lo que el bot va recordando (hasta dónde
// subió cada exchange y cada cuenta UY, el último estado de WhatsApp, la memoria del intake de cada chat, la cuenta
// elegida en una pre-orden, etc.) va en la hoja oculta Estado_Bot: una fila por cosa (Clave | Valor | Actualizado).
//
// El código usa propsBot_() igual que antes usaba PropertiesService.getScriptProperties(): getProperty, setProperty
// y deleteProperty. Según la clave, va a la hoja (ESTADO_PREFIJOS) o a Propiedades (todo lo demás).
// La primera vez que se crea la hoja, se pasan solas a la hoja las que estaban en Propiedades.

var ESTADO_HOJA = 'Estado_Bot';
var ESTADO_PREFIJOS = ['IK_', 'CTA_ELEGIDA_', 'REPARTO_', 'ORDENES_ULTIMA_', 'MOVS_UY_ULTIMA_', 'ESTADO_ULTIM',
                       'ESTADO_SIN_WA_CANT', 'TRADERS_HASTA', 'INTAKE_ULTIMA_BCV', 'BYBIT_ANUNCIOS', 'P2P_ULTIMA',
                       'P2P_DESCARTADOS', 'P2P_MEMORIA', 'LECTURA_AGENDADA', 'COTEJO_MERCANTIL'];

function esClaveDeEstado_(k) {
  k = String(k || '');
  return ESTADO_PREFIJOS.some(function (p) { return k.indexOf(p) === 0; });
}

/** Igual que PropertiesService.getScriptProperties(), pero el estado va a la hoja Estado_Bot. */
function propsBot_() {
  var props = PropertiesService.getScriptProperties();
  return {
    getProperty: function (k) { return esClaveDeEstado_(k) ? leerEstado_(k) : props.getProperty(k); },
    setProperty: function (k, v) { if (esClaveDeEstado_(k)) guardarEstado_(k, v); else props.setProperty(k, v); return this; },
    deleteProperty: function (k) { if (esClaveDeEstado_(k)) borrarEstado_(k); else props.deleteProperty(k); return this; }
  };
}

/** La hoja (oculta). Si no existe la crea y le pasa el estado que había en Propiedades. */
function hojaEstado_() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sh = ss.getSheetByName(ESTADO_HOJA);
  if (sh) return sh;
  return conLockEstado_(function () {
    var ya = ss.getSheetByName(ESTADO_HOJA);   // otra ejecución la pudo crear mientras esperábamos
    if (ya) return ya;
    var nueva = ss.insertSheet(ESTADO_HOJA);
    nueva.getRange('A1:C1').setValues([['Clave', 'Valor', 'Actualizado']]).setFontWeight('bold');
    nueva.getRange('A:B').setNumberFormat('@');   // texto: que "10/12/2026" no se vuelva fecha
    nueva.setFrozenRows(1);
    nueva.hideSheet();
    pasarEstadoAHoja_(nueva);
    return nueva;
  });
}

/** Mueve a la hoja las claves de estado que estaban en Propiedades (y las borra de ahí). */
function pasarEstadoAHoja_(sh) {
  var props = PropertiesService.getScriptProperties(), todas = props.getProperties(), filas = [], ahora = new Date();
  Object.keys(todas).forEach(function (k) {
    if (esClaveDeEstado_(k)) filas.push([k, String(todas[k]), ahora]);
  });
  if (!filas.length) return 0;
  sh.getRange(2, 1, filas.length, 3).setValues(filas);
  filas.forEach(function (f) { props.deleteProperty(f[0]); });
  return filas.length;
}

function filasEstado_(sh) {
  var n = sh.getLastRow() - 1;
  return n > 0 ? sh.getRange(2, 1, n, 2).getDisplayValues() : [];
}

function leerEstado_(k) {
  var filas = filasEstado_(hojaEstado_());
  for (var i = filas.length - 1; i >= 0; i--) if (filas[i][0] === k) return filas[i][1] === '' ? null : filas[i][1];
  // Quedó en Propiedades (la escribió una versión vieja del código): se pasa a la hoja ahora
  var props = PropertiesService.getScriptProperties(), v = props.getProperty(k);
  if (v === null) return null;
  guardarEstado_(k, v);
  props.deleteProperty(k);
  return v;
}

function guardarEstado_(k, v) {
  var sh = hojaEstado_();
  conLockEstado_(function () {
    var filas = filasEstado_(sh), iguales = [];
    for (var i = 0; i < filas.length; i++) if (filas[i][0] === k) iguales.push(i + 2);
    var fila = iguales.length ? iguales.pop() : sh.getLastRow() + 1;   // se escribe en la última
    sh.getRange(fila, 1, 1, 3).setValues([[k, String(v), new Date()]]);
    for (var j = iguales.length - 1; j >= 0; j--) sh.deleteRow(iguales[j]);   // repetidas viejas: afuera
  });
}

function borrarEstado_(k) {
  var sh = hojaEstado_();
  conLockEstado_(function () {
    var filas = filasEstado_(sh);
    for (var i = filas.length - 1; i >= 0; i--) if (filas[i][0] === k) sh.deleteRow(i + 2);
  });
}

/** Todas las claves de estado que empiezan con prefijo: [{ clave, valor }]. */
function estadosQueEmpiezan_(prefijo) {
  return filasEstado_(hojaEstado_()).filter(function (f) { return f[0].indexOf(prefijo) === 0; })
    .map(function (f) { return { clave: f[0], valor: f[1] }; });
}

/** Si esta ejecución ya tiene el lock (lo tomó quien llama), no lo toma ni lo suelta de nuevo. */
function conLockEstado_(fn) {
  var lock = LockService.getScriptLock();
  if (lock.hasLock()) return fn();
  if (!lock.tryLock(20000)) throw new Error('Estado_Bot ocupado');
  // flush antes de soltar: si no, la próxima ejecución puede leer la hoja sin lo que se acaba de escribir y
  // agregar la misma clave dos veces (pasó el 11/12 con un IK_ que quedó en 3 filas)
  try { return fn(); } finally { try { SpreadsheetApp.flush(); } catch (e) {} lock.releaseLock(); }
}

/** Para correr a mano desde el editor: crea la hoja (si falta), pasa lo que quede en Propiedades y dice cuántas hay. */
function pasarEstadoAHoja() {
  var sh = hojaEstado_();
  var movidas = conLockEstado_(function () {
    var props = PropertiesService.getScriptProperties(), todas = props.getProperties(), n = 0;
    Object.keys(todas).forEach(function (k) {
      if (!esClaveDeEstado_(k)) return;
      if (leerEstado_(k) === null) guardarEstado_(k, todas[k]);
      props.deleteProperty(k);
      n++;
    });
    return n;
  });
  var quedan = Object.keys(PropertiesService.getScriptProperties().getProperties()).length;
  Logger.log('✅ Pasé ' + movidas + ' a la hoja ' + ESTADO_HOJA + '. En Propiedades quedan ' + quedan + ' (solo claves y configuración).');
}
