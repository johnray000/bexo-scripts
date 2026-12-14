/**
 * 18_FacturasZureo.gs — Lo que necesita facturacion/zureo.py (en el VPS) para facturar solo en Zureo Lite.
 *
 * Llega por doPost: {facturaZureo: '<acción>', token, ...}. Mismo token que las órdenes (ORDENES_TOKEN).
 *
 *   'propuesta' → devuelve el mes (G1) y la propuesta de la hoja "Facturar UY" (columnas F:H).
 *   'anotar'    → {facturas: [{fecha:'AAAA-MM-DD', monto, nombre, mes:'AAAA-MM', comprobante:'A-113',
 *                  pdf: '<base64>' (opcional), archivo: 'A-113 Nombre.pdf'}]}
 *                 Anota cada una en FACTURAS EMITIDAS (A:D, y el número en E) sin duplicar, y si trae PDF
 *                 lo guarda en Drive, en la carpeta "FACTURACION <año>" (la crea si no existe, sin duplicar archivos).
 *
 * No duplica: una factura ya anotada (mismo número de comprobante, o mismo nombre + monto + mes) se saltea.
 */
var HOJA_FACTURAR_UY = 'Facturar UY';

function recibirFacturaZureo_(data) {
  var salida = function (obj) {
    return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
  };
  var token = propsBot_().getProperty('ORDENES_TOKEN');
  if (!token || data.token !== token) return salida({ error: 'no autorizado' });
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(30000);
    if (data.facturaZureo === 'propuesta') return salida(propuestaFacturarUY_());
    if (data.facturaZureo === 'anotar') return salida(anotarFacturasZureo_(data.facturas || []));
    return salida({ error: 'acción desconocida: ' + data.facturaZureo });
  } catch (e) {
    logError_('recibirFacturaZureo_', e.message || e);
    return salida({ error: String(e.message || e) });
  } finally {
    lock.releaseLock();
  }
}

function hojaFacturarUY_() {
  var sh = SpreadsheetApp.openById(CONFIG.REGISTRO_BEXO_ID).getSheetByName(HOJA_FACTURAR_UY);
  if (!sh) throw new Error('No existe la hoja ' + HOJA_FACTURAR_UY);
  return sh;
}

function mesTexto_(d) {
  return Utilities.formatDate(d, zonaFacturarUY_(), 'yyyy-MM');
}

// La zona de la planilla, no la del script: si no, la medianoche del 16/11 queda como 15/11 a las 21.
function zonaFacturarUY_() {
  return SpreadsheetApp.openById(CONFIG.REGISTRO_BEXO_ID).getSpreadsheetTimeZone();
}

function fechaFacturarUY_(aaaammdd) {
  return Utilities.parseDate(aaaammdd, zonaFacturarUY_(), 'yyyy-MM-dd');
}

// Nombre sin tildes, mayúsculas ni espacios de más: "Nicolás Cabrera" y "nicolas  cabrera" son el mismo.
function nombrePlano_(s) {
  return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '')
    .toLowerCase().replace(/\s+/g, ' ').trim();
}

function propuestaFacturarUY_() {
  var sh = hojaFacturarUY_();
  SpreadsheetApp.flush();
  var mes = sh.getRange('G1').getValue();
  var filas = sh.getRange('F3:H40').getValues();
  var salida = [];
  for (var i = 0; i < filas.length; i++) {
    var nombre = String(filas[i][0] || '').trim();
    if (!nombre) break;
    if (nombre.indexOf('Mes ya facturado') >= 0) break;
    var monto = Number(filas[i][1]);
    if (!(monto > 0)) continue;
    salida.push({ nombre: nombre, monto: monto, pago: Number(filas[i][2]) || null });
  }
  return { ok: true, mes: mes instanceof Date ? mesTexto_(mes) : String(mes), facturas: salida,
           resumen: String(sh.getRange('H1').getValue()) };
}

function anotarFacturasZureo_(facturas) {
  var sh = hojaFacturarUY_();
  var datos = sh.getRange('A3:E300').getValues();
  var ultima = 0, ya = {};
  for (var i = 0; i < datos.length; i++) {
    var f = datos[i];
    if (f[1] !== '' || f[2] !== '') ultima = i + 1;
    var mes = f[3] instanceof Date ? mesTexto_(f[3]) : '';
    ya[(nombrePlano_(f[2]) + '|' + Number(f[1]) + '|' + mes)] = true;
    if (f[4]) ya['#' + String(f[4]).trim()] = true;
  }
  if (!sh.getRange('E2').getValue()) sh.getRange('E2').setValue('comprobante');
  var anotadas = [], salteadas = [], archivos = [];
  facturas.forEach(function (fa) {
    var clave = nombrePlano_(fa.nombre) + '|' + Number(fa.monto) + '|' + fa.mes;
    if (fa.pdf) archivos.push(guardarPdfFactura_(fa));
    if ((fa.comprobante && ya['#' + fa.comprobante]) || ya[clave]) { salteadas.push(fa.comprobante || fa.nombre); return; }
    var fila = 3 + ultima;
    sh.getRange(fila, 1, 1, 5).setValues([[fechaFacturarUY_(fa.fecha), Number(fa.monto), fa.nombre,
                                            fechaFacturarUY_(fa.mes + '-01'), fa.comprobante || '']]);
    sh.getRange(fila, 4).setNumberFormat('mmm yyyy');
    ultima++;
    ya[clave] = true;
    if (fa.comprobante) ya['#' + fa.comprobante] = true;
    anotadas.push(fa.comprobante || fa.nombre);
  });
  return { ok: true, anotadas: anotadas, salteadas: salteadas, archivos: archivos };
}

function guardarPdfFactura_(fa) {
  var anio = (fa.fecha || '').slice(0, 4) || String(new Date().getFullYear());
  var nombreCarpeta = 'FACTURACION ' + anio;
  var it = DriveApp.getFoldersByName(nombreCarpeta);
  var carpeta = it.hasNext() ? it.next() : DriveApp.createFolder(nombreCarpeta);
  var archivo = fa.archivo || ((fa.comprobante || 'factura') + '.pdf');
  var existe = carpeta.getFilesByName(archivo);
  if (existe.hasNext()) return { archivo: archivo, url: existe.next().getUrl(), ya_estaba: true };
  var blob = Utilities.newBlob(Utilities.base64Decode(fa.pdf), 'application/pdf', archivo);
  var f = carpeta.createFile(blob);
  return { archivo: archivo, url: f.getUrl() };
}
