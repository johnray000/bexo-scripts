// Prueba sin Google: foto con datos de pago (13_CuentasVes.gs, datosEnFoto_) y la lista de la columna Cuenta.
//   node pruebas/probar_datos_foto_appscript.js   (desde la raíz del repo)
// Caso real 3/12 (datos cambiados): el cliente manda su transferencia en pesos y la foto de un Pago Móvil viejo
// con "A esta por fa". La segunda no es un pago a John: son los datos de destino.
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0, D = Date;
const ver = (nombre, ok, det) => { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (det ? ' · ' + det : '')); };

function cargar() {
  const ENC = ['Estado', 'Recibido', 'Nombre', 'Monto', 'Cuenta', 'Moneda', 'Imagen', 'Institucion', 'Titular_Origen', 'Fecha_Op',
    'Referencia', 'Confianza', 'Telefono', 'Intentos', 'Drive_ID', 'ID', 'Raw_JSON', 'Orden P2P', 'Destino', 'Tasa', 'ARS'];
  const LISTA = ['APJ', 'NJ', 'MJ', 'MR', 'PMJ', 'PMR'];
  let validacion = { lista: LISTA.slice() };
  const hojas = {}, ntfy = [], errores = [];
  const hoja = (nombre, filas) => (hojas[nombre] = {
    filas: filas || [],
    getLastRow() { return this.filas.length; }, getMaxRows() { return 1000; },
    getLastColumn() { return Math.max(1, ...this.filas.map(f => f.length)); },
    appendRow(r) { this.filas.push(r.slice()); },
    hideSheet() {}, insertSheet() {},
    getRange(r, c, nr, nc) {
      const sh = this;
      return {
        getValues() { const out = []; for (let i = 0; i < (nr || 1); i++) { const f = sh.filas[r - 1 + i] || []; const o = []; for (let j = 0; j < (nc || 1); j++) o.push(f[c - 1 + j] ?? ''); out.push(o); } return out; },
        getValue() { return (sh.filas[r - 1] || [])[c - 1] ?? ''; },
        setValue(v) {
          if (nombre === 'Movimientos' && c === 5 && r > 1 && v !== '' && !validacion.lista.includes(v))
            throw new Error('Los datos que ingresaste en la celda E' + r + ' infringen las reglas de validación');
          while (sh.filas.length < r) sh.filas.push([]); sh.filas[r - 1][c - 1] = v; return this; },
        setValues(vs) { vs.forEach((f, i) => { sh.filas[r - 1 + i] = sh.filas[r - 1 + i] || []; f.forEach((v, j) => { sh.filas[r - 1 + i][c - 1 + j] = v; }); }); return this; },
        setFontWeight() { return this; },
        getDataValidation() { return nombre === 'Movimientos' && c === 5 ? {
          getCriteriaType: () => 'VALUE_IN_LIST', getCriteriaValues: () => [validacion.lista.slice(), true],
          copy: () => ({ requireValueInList: (l) => ({ build: () => ({ lista: l }) }) }) } : null; },
        setDataValidation(v) { if (nombre === 'Movimientos' && c === 5) validacion = v; return this; }
      };
    }
  });
  const ctx = {
    console, Logger: { log() {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
    SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: k => hojas[k] || null, insertSheet: k => hoja(k, []) }),
      DataValidationCriteria: { VALUE_IN_LIST: 'VALUE_IN_LIST' } },
    PropertiesService: { getScriptProperties: () => ({ getProperty: () => null, setProperty() {} }) },
    logError_: (a, b) => errores.push(a + ' ' + b),
    avisarNtfy_: (t, m) => ntfy.push({ t, m }), nombreTarjeta_: s => String(s).replace(/^bexo\s+/i, ''),
    leerTasasBrutas_: () => [{ fecha: new D(2026, 0, 1), tasa: 0.6 }], releerDestinoVes_: (sh, f, id, p) => p,
    MAX_LECTURAS_VES: 3
  };
  vm.createContext(ctx);
  ctx.propsBot_ = () => ctx.PropertiesService.getScriptProperties();   // 26_EstadoBot.gs: en las pruebas, el estado va a las mismas Propiedades falsas
  const leer = f => fs.readFileSync('apps-script/' + f, 'utf8');
  vm.runInContext(leer('4_LeerComprobantes.gs').match(/var E_PEND[\s\S]*?var E_NOIM[^\n]*\n/)[0], ctx);
  vm.runInContext('var C = {}; ' + JSON.stringify(ENC) + '.forEach(function (h, i) { C[{"Estado":"ESTADO","Recibido":"RECIBIDO","Nombre":"NOMBRE","Monto":"MONTO","Cuenta":"CUENTA","Moneda":"MONEDA","Imagen":"IMAGEN","Institucion":"INSTITUCION","Titular_Origen":"TITULAR","Fecha_Op":"FECHA_OP","Referencia":"REFERENCIA","Confianza":"CONFIANZA","Telefono":"TELEFONO","Intentos":"INTENTOS","Drive_ID":"DRIVE_ID","ID":"ID","Raw_JSON":"RAW"}[h] || h] = i + 1; });', ctx);
  vm.runInContext("var MAPA_CUENTAS = {'john.ray.astro': 'APJ'}; var HOJA_TASAS = 'Tasas';", ctx);
  vm.runInContext(leer('10_AgendaCuentas.gs'), ctx);
  vm.runInContext(leer('13_CuentasVes.gs'), ctx);
  ctx.hojaMovimientos_ = () => hojas.Movimientos;
  ctx.colEncabezado_ = (sh, nom) => ENC.indexOf(nom) + 1;
  D = vm.runInContext('Date', ctx);   // fechas del mismo "mundo" que el Apps Script (instanceof Date)
  return { ctx, hojas, hoja, ntfy, errores, ENC, validacion: () => validacion };
}

const pesos = (rec) => ['LEIDO', rec, 'Bexo Andres', 50000, 'APJ', 'ARS', 'ver', 'Santander', '', '2026-12-03', '85001068', 0.9, '5491100000001', 1, 'd1', 'MOV-1',
  JSON.stringify({ es_comprobante: true, monto: 50000, moneda: 'ARS' }), '', '', '', ''];
const viejoPm = (rec, fecha, extra) => ['REVISAR', rec, 'Bexo Andres', 2779.08, '', 'VES', 'ver', 'Bancamiga', '', fecha, '92950000000', 0.85, '5491100000001', 1, 'd2', 'MOV-2',
  JSON.stringify(Object.assign({ es_comprobante: true, monto: 2779.08, moneda: 'Bs.', fecha, destino_identificador: '04241112233', destino_tipo: 'TELEFONO',
    destino_cedula: 'V-25000111', banco_destino: 'BANESCO', lectura_ves: true }, extra || {})), '', '', '', ''];

{ // 1. Pago Móvil viejo + transferencia en pesos del mismo cliente: datos a la Agenda, fila DESCARTADO
  const { ctx, hojas, hoja, ntfy, errores, ENC } = cargar();
  const rec = new D(2026, 11, 3, 20, 23);
  hoja('Movimientos', [ENC, viejoPm(new D(2026, 11, 3, 20, 24), '2026-11-27'), pesos(rec)]);
  ctx.completarVes_();
  const f = hojas.Movimientos.filas[1];
  ver('la foto vieja queda DESCARTADO (no suma) y sin cuenta', f[0] === 'DESCARTADO' && !f[4] && !f[19] && !f[20], JSON.stringify(f.slice(0, 6)));
  const ag = ctx.leerAgenda_();
  ver('los datos van a la Agenda del cliente', ag.length === 1 && ag[0].clave === 'PM:04241112233' && ag[0].banco === '0134' &&
      ag[0].cedula === 'V25000111' && ag[0].clientes[0] === 'Bexo Andres', JSON.stringify(ag[0]));
  ver('la pre-orden los ve como recientes', !!ctx.cuentasDelCliente_('Bexo Andres', ag).reciente);
  ver('te avisa por ntfy', ntfy.length === 1 && /datos de pago en foto/.test(ntfy[0].t) && /0134 Banesco · 04241112233/.test(ntfy[0].m), JSON.stringify(ntfy));
  ver('queda anotado en Raw_JSON', /datos_de_pago/.test(f[16]));
  ver('sin errores', !errores.length, errores.join(' | '));
}
{ // 2. el caso que rompió la pre-orden: un Pago Móvil a un tercero, del día, sin pesos cerca → TERCERO sin romper nada
  const { ctx, hojas, hoja, errores, ENC, validacion } = cargar();
  hoja('Movimientos', [ENC, viejoPm(new D(2026, 11, 3, 20, 24), '2026-12-03')]);
  ctx.completarVes_();
  const f = hojas.Movimientos.filas[1];
  ver('sin señales de "datos": queda TERCERO en REVISAR, como antes', f[0] === 'REVISAR' && f[4] === 'TERCERO', JSON.stringify(f.slice(0, 6)));
  ver('TERCERO se sumó a la lista de Cuenta (ya no rompe la corrida)', validacion().lista.includes('TERCERO') && validacion().lista.includes('APJ'));
  ver('sin errores', !errores.length, errores.join(' | '));
  ver('ningún aviso de datos', !ctx.leerAgenda_().length);
}
{ // 3. foto vieja con datos incompletos (sin cédula): no se inventa nada, queda TERCERO
  const { ctx, hojas, hoja, ENC } = cargar();
  hoja('Movimientos', [ENC, viejoPm(new D(2026, 11, 3, 20, 24), '2026-11-27', { destino_cedula: null })]);
  ctx.completarVes_();
  ver('datos incompletos: TERCERO en REVISAR', hojas.Movimientos.filas[1][4] === 'TERCERO' && hojas.Movimientos.filas[1][0] === 'REVISAR');
}
{ // 4. datos ya agendados de antes: el aviso dice que ya está agendada
  const { ctx, hoja, ntfy, ENC } = cargar();
  hoja('Movimientos', [ENC, viejoPm(new D(2026, 11, 3, 20, 24), '2026-11-27')]);
  ctx.guardarCuenta_('Bexo Andres', ctx.leerDatosPago_('04241112233 V25000111 Banesco'), 'uso');
  ctx.completarVes_();
  ver('ya agendada: lo dice el aviso y no duplica', ntfy.length === 1 && /ya agendada/.test(ntfy[0].m) && ctx.leerAgenda_().length === 1, ntfy[0] && ntfy[0].m);
}
console.log(`${bien} de ${n} bien`);
process.exit(bien === n ? 0 : 1);
