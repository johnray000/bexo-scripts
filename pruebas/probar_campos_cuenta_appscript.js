// Prueba sin Google (30/12): "Otra cuenta" de la pre-orden en campos (10_AgendaCuentas.gs y 11_PreOrden.gs).
//   node pruebas/probar_campos_cuenta_appscript.js            (desde la raíz del repo)
//   node pruebas/probar_campos_cuenta_appscript.js --pagina   además arma la página y la prueba en Chromium (Playwright)
// Datos inventados.
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
const ver = (nombre, ok, det) => { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (det ? ' · ' + det : '')); };

const props = { P2P_CLAVE: 'clave123', WEBAPP_URL: 'https://script.google.com/macros/s/X/exec' };
const ctx = { console, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
  Utilities: { formatDate: () => '10:36' },
  PropertiesService: { getScriptProperties: () => ({ getProperties: () => props, getProperty: k => props[k] || null,
    setProperty: (k, v) => { props[k] = v; }, deleteProperty: k => { delete props[k]; } }) },
  LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
  CacheService: { getScriptCache: () => ({ get: () => null, put: () => {}, remove: () => {} }) },
  SpreadsheetApp: { flush: () => {} },
  HtmlService: { createHtmlOutput: h => ({ html: h, setTitle() { return this; }, addMetaTag() { return this; }, setXFrameOptionsMode() { return this; } }),
                 XFrameOptionsMode: {} },
  logError_: (a, b) => console.log('logError_', a, b) };
vm.createContext(ctx);
ctx.propsBot_ = () => ctx.PropertiesService.getScriptProperties();
for (const f of ['0_Config', '4_LeerComprobantes', '9_P2P', '10_AgendaCuentas', '11_PreOrden', '21_Ntfy', '24_Reparto'])
  vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);

// ── desarmar lo pegado ──
const d = t => JSON.stringify(ctx.desarmarPegado_(t));
const caso19 = 'Diego\n0134014207142145445\n8826949\n0134 Banesco\nTransfer';   // el del 30/12: le falta un dígito
let f = ctx.desarmarPegado_(caso19);
ver('cuenta con 19 dígitos: igual llena los campos', f.nombre === 'Diego' && f.numero === '0134014207142145445' &&
    f.cedula === 'V8826949' && f.banco === '0134', d(caso19));
let v = ctx.validarCampos_(f, ctx.BANCOS_VE);
ver('…y dice exactamente qué está mal', !v.ok && v.errores.numero === 'La cuenta tiene 19 dígitos, van 20.' && !v.errores.cedula, JSON.stringify(v.errores));
f = ctx.desarmarPegado_('Diego\n01340142071421454450\n8826949\n0134 Banesco\nTransfer');
v = ctx.validarCampos_(f, ctx.BANCOS_VE);
ver('con los 20: todo bien, Transferencia de Banesco, sin aviso', v.ok && v.tipo === 'TRANSF' && v.banco === '0134' && v.nombre === 'Diego' && !v.aviso, JSON.stringify(v));
f = ctx.desarmarPegado_('0414 123 4567\nV-12.000.666');
v = ctx.validarCampos_(f, ctx.BANCOS_VE);
ver('Pago Móvil sin banco: pide el banco y nada más', !v.ok && v.tipo === 'PM' && v.errores.banco === 'Elegí el banco.' &&
    !v.errores.numero && !v.errores.cedula, JSON.stringify(v.errores));
f = ctx.desarmarPegado_('pago movil\n0414-123456\nbanesco\n12000666');
v = ctx.validarCampos_(f, ctx.BANCOS_VE);
ver('teléfono corto: "tiene 10, van 11", banco por nombre', v.errores.numero === 'El teléfono tiene 10 dígitos, van 11 (0414…).' && v.banco === '0134', d('pago movil\n0414-123456\nbanesco\n12000666') + JSON.stringify(v.errores));
ver('teléfono con +58 queda 0414…', ctx.validarCampos_({ numero: '+58 414 1234567', cedula: '12000666', banco: '0102' }, ctx.BANCOS_VE).numero === '04141234567');
ver('teléfono que no es de Venezuela', /0412, 0414/.test(ctx.validarCampos_({ numero: '04191234567', cedula: '12000666', banco: '0102' }, ctx.BANCOS_VE).errores.numero || ''));
ver('cédula larga', ctx.validarCampos_({ numero: '04141234567', cedula: '1200066699', banco: '0102' }, ctx.BANCOS_VE).errores.cedula === 'La cédula tiene 10 dígitos: van de 6 a 9.');
ver('cédula E se respeta', ctx.validarCampos_({ numero: '04141234567', cedula: 'E-81234567', banco: '0102' }, ctx.BANCOS_VE).cedula === 'E81234567');
ver('Transf a otro banco sin nombre: avisa por Mercantil (no frena)', (v = ctx.validarCampos_({ numero: '01340142071421454450', cedula: '8826949' }, ctx.BANCOS_VE)).ok && /Mercantil/.test(v.aviso));
ver('Transf a Mercantil sin nombre: sin aviso', !ctx.validarCampos_({ numero: '01050142071421454450', cedula: '8826949' }, ctx.BANCOS_VE).aviso);
ver('la página no completa dígitos', ctx.validarCampos_({ numero: '0134014207142145445', cedula: '8826949' }, ctx.BANCOS_VE).numero === '0134014207142145445');
let err = '';
try { ctx.cuentaDeCampos_({ numero: '0134014207142145445', cedula: '88' }); } catch (e) { err = e.message; }
ver('al guardar mal: el mensaje dice todo lo que falta', err === 'La cuenta tiene 19 dígitos, van 20. La cédula tiene 2 dígitos: van de 6 a 9.', err);
const c = ctx.cuentaDeCampos_({ nombre: 'diego  perez', numero: '0134-0142-0714-2145-4450', cedula: '8.826.949', reemplaza: 'TR:0134014207142145445' });
ver('cuenta de los campos: limpia y con mayúsculas', c.clave === 'TR:01340142071421454450' && c.cedula === 'V8826949' &&
    c.titular === 'Diego Perez' && c.banco === '0134' && c.deCampos, JSON.stringify(c));
ver('validarCampos_ anda sola (es la misma que corre en la página)', (() => {
  const solo = vm.runInNewContext('(' + ctx.validarCampos_.toString() + ')');
  return solo({ numero: '0134014207142145445' }, { '0134': 'Banesco' }).errores.numero === 'La cuenta tiene 19 dígitos, van 20.';
})());

// ── guardar: lo que ves es lo que queda, y "editar" no deja la vieja ──
const filas = [ctx.ENC_AGENDA.slice()];
const sh = { getLastRow() { return filas.length; },
  getRange(r, cc, nr, nc) { return {
    getValues() { return filas.slice(r - 1, r - 1 + (nr || 1)).map(x => x.slice(cc - 1, cc - 1 + (nc || 1))); },
    setValues(vs) { vs.forEach((x, i) => x.forEach((y, j) => { filas[r - 1 + i][cc - 1 + j] = y; })); },
    setValue(y) { filas[r - 1][cc - 1] = y; } }; },
  appendRow(x) { filas.push(x.slice()); }, deleteRow(r) { filas.splice(r - 1, 1); } };
ctx.hojaAgenda_ = () => sh;
ctx.guardarCuenta_('Bexo Ana', ctx.leerDatosPago_('Luis Rojas\n01340142071421454450\n8000111'), 'mensaje');
ctx.guardarCuenta_('Bexo Ana', ctx.cuentaDeCampos_({ nombre: 'Diego', numero: '01340142071421454450', cedula: '8826949' }), 'mensaje');
const fila = filas.find(x => x[0] === 'TR:01340142071421454450');
ver('editar una guardada: nombre y cédula quedan los de los campos', fila[ctx.AG.TIT] === 'Diego' && fila[ctx.AG.CI] === 'V8826949', JSON.stringify(fila));
ctx.guardarCuenta_('Bexo Ana', ctx.leerDatosPago_('04141234567 0102 12000666'), 'mensaje');
const pm = ctx.cuentaDeCampos_({ numero: '04161234567', cedula: '12000666', banco: '0102', reemplaza: 'PM:04141234567' });
ctx.guardarCuenta_('Bexo Ana', pm, 'mensaje'); ctx.quitarReemplazada_('Bexo Ana', pm);
ver('editar el número: queda la corregida y no la vieja', filas.some(x => x[0] === 'PM:04161234567') && !filas.some(x => x[0] === 'PM:04141234567'),
    filas.slice(1).map(x => x[0]).join());

console.log(bien + ' de ' + n + ' bien');
module.exports = { ctx };
