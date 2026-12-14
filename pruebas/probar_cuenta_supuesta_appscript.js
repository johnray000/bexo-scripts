// Prueba sin Google: comprobante a nombre de John sin CBU ni alias (4_LeerComprobantes.gs, cuentaSupuesta_).
//   node pruebas/probar_cuenta_supuesta_appscript.js   (desde la raíz del repo)
// Caso 9/12 (datos cambiados): Cuenta DNI, titular_destino "John Ray Angulo Perdomo", destino_identificador null.
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
const ver = (nombre, ok, det) => { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (det ? ' · ' + det : '')); };

function cargar(intake) {
  const ctx = { console, logError_: () => {},
    SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: k => k === 'Intake' && intake ? {
      getLastRow: () => intake.length,
      getRange: (r, c, nr) => ({ getValues: () => intake.slice(r - 1, r - 1 + nr) }) } : null }) } };
  vm.createContext(ctx);
  ctx.propsBot_ = () => ctx.PropertiesService.getScriptProperties();   // 26_EstadoBot.gs: en las pruebas, el estado va a las mismas Propiedades falsas
  const src = fs.readFileSync('apps-script/4_LeerComprobantes.gs', 'utf8');
  vm.runInContext(src.match(/var E_PEND[\s\S]*?var E_NOIM[^\n]*\n/)[0], ctx);
  vm.runInContext("var C = {ESTADO:1, RECIBIDO:2, NOMBRE:3, MONTO:4, CUENTA:5, TELEFONO:6};", ctx);
  vm.runInContext(src.match(/var MAPA_CUENTAS = \{[\s\S]*?\n\};/)[0], ctx);
  vm.runInContext(src.match(/var SUPUESTA_ALIAS_HORAS[\s\S]*?\nfunction normAlias_[\s\S]*?\n}\n/)[0], ctx);
  vm.runInContext(src.match(/function inferirCuenta_[\s\S]*?\n}\n/)[0], ctx);
  return { ctx, D: vm.runInContext('Date', ctx) };
}
const TEL = '5491100000009';
{
  const { ctx, D } = cargar(null);
  const hace = d => new D(Date.now() - d * 86400e3);
  const data = [['Estado'], ['PENDIENTE', new D(), 'Bexo X', 73000, '', TEL],
    ['CONTADO', hace(5), 'Otro', 1000, 'NJ', '5491100000001'],
    ['CONTADO', hace(33), 'Bexo X', 73000, 'CDJ', TEL], ['CONTADO', hace(60), 'Bexo X', 73000, 'APJ', TEL]];
  ver('a tu nombre: "John Ray Angulo Perdomo", "John Ray,angulo,perdomo"', ctx.esTitularJohn_('John Ray Angulo Perdomo') && ctx.esTitularJohn_('John Ray,angulo,perdomo') && !ctx.esTitularJohn_('Juan Carlos Mora'));
  const s = ctx.cuentaSupuesta_(data, 1);
  ver('sin alias en el chat: la de su último envío contado', s && s.cuenta === 'CDJ' && /último envío/.test(s.por), JSON.stringify(s));
  ver('cliente sin historial: no supone nada', ctx.cuentaSupuesta_([['E'], ['PENDIENTE', new D(), 'Nuevo', 1, '', '5491100000077']], 1) === null);
  const viejo = [['E'], ['PENDIENTE', new D(), 'X', 1, '', TEL], ['CONTADO', hace(200), 'X', 1, 'CDJ', TEL]];
  ver('envío de hace más de 120 días no cuenta', ctx.cuentaSupuesta_(viejo, 0 + 1) === null);
}
{ // el alias que le pasaste en el chat (hoja Intake) gana
  const intake = [];
  const c2 = cargar(intake), D = c2.D;
  intake.push(['Fecha', 'Teléfono', 'Nombre', 'Quién', 'Texto'],
    [new D(Date.now() - 3600e3), TEL, 'X', 'vos', 'John.ray.astro', false, '', '', 'alias'],
    [new D(Date.now() - 1800e3), TEL, 'X', 'cliente', 'John.ray.naranja?', false, '', '', '']);
  const data = [['E'], ['PENDIENTE', new D(), 'X', 1, '', TEL], ['CONTADO', new D(), 'X', 1, 'CDJ', TEL]];
  const s = c2.ctx.cuentaSupuesta_(data, 1);
  ver('el alias que le pasaste hoy gana sobre el historial (y no el que escribió el cliente)', s && s.cuenta === 'APJ' && /alias/.test(s.por), JSON.stringify(s));
  intake[1][0] = new D(Date.now() - 20 * 3600e3);
  const s2 = c2.ctx.cuentaSupuesta_(data, 1);
  ver('alias de hace más de 12 h no cuenta: vuelve al historial', s2 && s2.cuenta === 'CDJ', JSON.stringify(s2));
}
console.log(`${bien} de ${n} bien`);
process.exit(bien === n ? 0 : 1);
