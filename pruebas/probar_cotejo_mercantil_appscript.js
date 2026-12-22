// Prueba sin Google el cruce de los movimientos de Mercantil con remesas y P2P (27_CotejoMercantil.gs), con datos
// inventados.   node pruebas/probar_cotejo_mercantil_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
function ver(nombre, ok, detalle) { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (detalle ? ' · ' + detalle : '')); }

const ctx = { console, SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: () => null }) }, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
  Utilities: { formatDate: (f) => String(f.getDate()).padStart(2, '0') + '/' + String(f.getMonth() + 1).padStart(2, '0') + ' ' +
                                   String(f.getHours()).padStart(2, '0') + ':' + String(f.getMinutes()).padStart(2, '0') },
  logError_: (a, b) => console.log('logError_', a, b) };
vm.createContext(ctx);
for (const f of ['20_DashboardP2P', '24_RemesasBrujula', '21_Ntfy', '27_CotejoMercantil'])
  vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
const F = vm.runInContext('Date', ctx);
const d = (dia, h, m) => new F(2026, 11, dia, h, m || 0);
const mov = (f, monto, desc, ref, conHora) => ({ f, monto, desc: desc || '', ref: ref || '', cuenta: '*1111', conHora: conHora !== false });

const ordenes = [
  { ex: 'Binance', f: d(18, 10), tipo: 'Venta', cripto: 'USDT', cant: 100, mon: 'VES', monto: 52000, estado: 'Completada', contra: 'Pedro' },
  { ex: 'Binance', f: d(18, 15), tipo: 'Compra', cripto: 'USDT', cant: 50, mon: 'VES', monto: 25500, estado: 'Completada', contra: 'Ana' },
  { ex: 'Binance', f: d(19, 9), tipo: 'Venta', cripto: 'USDT', cant: 20, mon: 'VES', monto: 10400, estado: 'Cancelada' },
  { ex: 'Binance', f: d(19, 11), tipo: 'Venta', cripto: 'USDT', cant: 30, mon: 'ARS', monto: 52000, estado: 'Completada' }
];
const tasas = [{ f: d(1, 0), neta: 0.5 }, { f: d(19, 0), neta: 0.6 }];
const clientes = [
  { id: 'MOV-1', f: d(18, 11), ars: 20000, nombre: 'Carla', fila: 5 },     // pagada desde el teléfono, ref 000123456
  { id: 'MOV-2', f: d(19, 12), ars: 10000, nombre: 'Luis', fila: 6 },      // a mano: 10000 × 0,6 = 6000 Bs (6100 da +1,7%)
  { id: 'MOV-3', f: d(19, 13), ars: 30000, nombre: 'Rita', fila: 7 }       // pagada por venta P2P: no pasa por Mercantil
];
const pagados = [{ mov: 'MOV-1', ref: '000123456' }];
const movs = [
  mov(d(18, 10, 20), 52000, 'Transferencia recibida'),                  // venta P2P
  mov(d(18, 11, 30), -10000, 'Pago móvil', '123456'),                   // remesa Carla (ref recortada)
  mov(d(18, 15, 10), -25500, 'Pago móvil'),                             // compra P2P
  mov(d(19, 12), -6100, 'Pago móvil', '', false),                       // remesa Luis por monto (sin hora)
  mov(d(19, 14), -35, 'Comisión pago móvil'),
  mov(d(19, 16), -15000, 'Pago móvil'),                                 // nadie: sin explicar
  mov(d(20, 9), 10400, 'Transferencia recibida')                        // la venta de 10400 está cancelada: sin explicar
];

const r = ctx.cotejarMercantil_(movs, pagados, { '*1111': 80000 }, { ordenes, tasas, clientes, sinEscribir: true });
const que = movs.map(m => m.que);
ver('venta P2P', que[0] === 'Venta P2P', movs[0].detalle);
ver('remesa por referencia del teléfono (recortada)', que[1] === 'Remesa' && /Carla/.test(movs[1].detalle), movs[1].detalle);
ver('compra P2P', que[2] === 'Compra P2P', movs[2].detalle);
ver('remesa probable por monto, sin hora', que[3] === 'Remesa (probable)' && /Luis/.test(movs[3].detalle), movs[3].detalle);
ver('comisión', que[4] === 'Comisión');
ver('salida sin explicar', que[5] === 'Sin explicar');
ver('una orden cancelada no explica nada', que[6] === 'Sin explicar');
ver('entró', r.entro === 62400, r.entro);
ver('salió', r.salio === 56635, r.salio);
ver('remesas', r.salidas.remesas === 10000 && r.salidas.remesasProbables === 6100, JSON.stringify(r.salidas));
ver('compras', r.salidas.comprasP2P === 25500);
ver('sin explicar', r.nSinExplicar === 2 && r.salidas.sinExplicar === 15000 && r.sinExplicar[0].monto === 10400, JSON.stringify(r.sinExplicar));
ver('entradas', r.entradas.ventasP2P === 52000 && r.entradas.otras === 10400, JSON.stringify(r.entradas));
ver('período', r.desde === '18/12' || r.desde.indexOf('18/12') === 0, r.desde + ' a ' + r.hasta);

// Una orden no se usa dos veces
const dos = [mov(d(18, 10, 5), 52000, 'Transf'), mov(d(18, 10, 40), 52000, 'Transf')];
ctx.cotejarMercantil_(dos, [], {}, { ordenes, tasas, clientes, sinEscribir: true });
ver('la misma orden no explica dos movimientos', dos[0].que === 'Venta P2P' && dos[1].que === 'Sin explicar', dos.map(m => m.que).join(', '));

// Dos cuentas: la recarga de la *1238 desde la *4321 no es plata que entró ni que salió
const mc = (f, monto, cuenta, desc, ref, conHora) => Object.assign(mov(f, monto, desc, ref, conHora), { cuenta });
const dc = [
  mc(d(20, 10, 0), -300000, '*4321', 'Transferencia a cuenta propia'),
  mc(d(20, 10, 1), 300000, '*1238', 'Transferencia recibida'),
  mc(d(20, 10, 5), -280000, '*1238', 'Transferencia a terceros'),          // remesa por transferencia (Rita)
  mc(d(20, 11, 0), -500, '*4321', 'Pago móvil'),
  mc(d(20, 15, 0), 500, '*1238', 'Pago móvil recibido'),                   // mismo monto pero 4 h después: no es propia
  mc(d(21, 12), -7000, '*4321', 'Traspaso', '', false),                    // sin hora, mismo día
  mc(d(21, 12), 7000, '*1238', 'Traspaso', '', false)
];
const cli2 = [{ id: 'MOV-9', f: d(20, 9), ars: 466667, nombre: 'Rita', fila: 9 }];
const r2 = ctx.cotejarMercantil_(dc, [], {}, { ordenes: [], tasas, clientes: cli2, sinEscribir: true });
ver('recarga entre tus cuentas, las dos puntas', dc[0].que === 'Entre tus cuentas' && dc[1].que === 'Entre tus cuentas' &&
    dc[0].detalle === 'pasó a *1238' && dc[1].detalle === 'vino de *4321', dc.map(m => m.que).join(', '));
ver('la transferencia que sigue es la remesa', dc[2].que === 'Remesa (probable)' && /Rita/.test(dc[2].detalle), dc[2].detalle);
ver('mismo monto 4 h después no se empareja', dc[3].que !== 'Entre tus cuentas' && dc[4].que !== 'Entre tus cuentas');
ver('sin hora: mismo día se empareja', dc[5].que === 'Entre tus cuentas' && dc[6].que === 'Entre tus cuentas');
ver('lo de entre tus cuentas no suma en entró ni salió', r2.entro === 500 && r2.salio === 280500 && r2.salidas.propias === 307000,
    r2.entro + ' / ' + r2.salio + ' / ' + r2.salidas.propias);
ver('por cuenta', r2.cuentas['*1238'].propiasEntro === 307000 && r2.cuentas['*1238'].salio === 280000 &&
    r2.cuentas['*4321'].propiasSalio === 307000 && r2.cuentas['*4321'].salio === 500, JSON.stringify(r2.cuentas));

// Como llega de verdad: sin hora ni referencia. Pagos desde el teléfono por monto y día
const COM = 'Comision pago movil interbancario', PM = 'Pago movil interbancario', INT = 'Transferencia de fondos via internet', CCE = 'Credito inmediato camara de compensacion';
const sh = (dia, monto, desc, cuenta) => mc(d(dia, 12), monto, cuenta || '*4321', desc, '', false);
const real = [sh(21, -17100, PM), sh(21, -51.3, COM), sh(21, -10050, PM), sh(21, 69900, CCE), sh(21, -20615, PM),
              sh(21, -96100, INT), sh(21, 96100, INT, '*1238'), sh(21, -69900, CCE, '*1238')];
const cli3 = [{ id: 'MOV-20', f: d(21, 9), ars: 28500, nombre: 'Eva', fila: 20 }, { id: 'MOV-21', f: d(21, 9), ars: 16700, nombre: 'Tito', fila: 21 },
              { id: 'MOV-22', f: d(21, 9), ars: 116000, nombre: 'Sol', fila: 22 }];
const ord3 = [{ ex: 'Binance', f: d(19, 18), tipo: 'Venta', cripto: 'USDT', cant: 100, mon: 'VES', monto: 69900, estado: 'Completada' },
              { ex: 'Binance', f: d(21, 10), tipo: 'Compra', cripto: 'USDT', cant: 30, mon: 'VES', monto: 20615.4, estado: 'Completada' }];
const pag3 = [{ mov: 'MOV-20', ref: '1', f: '21/12/2026 09:30', monto: 17100 }, { mov: 'MOV-21', ref: '2', f: '21/12/2026 09:40', monto: 0 }];
const r3 = ctx.cotejarMercantil_(real, pag3, { '*4321': 1000, '*1238': 500 }, { ordenes: ord3, tasas, clientes: cli3, sinEscribir: true });
const q3 = real.map(m => m.que);
ver('pago del teléfono por monto guardado', q3[0] === 'Remesa' && /Eva/.test(real[0].detalle), real[0].detalle);
ver('pago viejo del teléfono: monto calculado', q3[2] === 'Remesa' && /Tito/.test(real[2].detalle), real[2].detalle);
ver('venta del sábado anotada el lunes', q3[3] === 'Venta P2P', q3[3]);
ver('compra P2P sin hora', q3[4] === 'Compra P2P', q3[4]);
ver('recarga sin hora', q3[5] === 'Entre tus cuentas' && q3[6] === 'Entre tus cuentas');
ver('a otro banco nunca es entre tus cuentas (mismo monto que una entrada)', q3[7] === 'Remesa (probable)' && /Sol/.test(real[7].detalle), real[7].detalle);
const num = (l, ini) => l.map((m, i) => Object.assign({ fila: ini + i, leido: 1 }, m));
const c39 = () => sh(21, -39, COM), otro = sh(21, -500, PM);
let nv = ctx.cotejoNuevos_([c39(), c39(), c39(), otro], num([c39(), c39(), otro], 2));
ver('repetidos: si la app muestra uno más, falta 1', nv.nuevos.length === 1 && !nv.tramos.length);
// La app muestra los últimos ~30: entró uno igual y se cayó uno igual de abajo. Contando parecería que no hay nada nuevo
nv = ctx.cotejoNuevos_([c39(), otro, c39(), c39()], num([otro, c39(), c39(), c39()], 2));
ver('uno igual nuevo aunque se caiga otro igual de la lista', nv.nuevos.length === 1);
nv = ctx.cotejoNuevos_([sh(21, -1, PM), sh(21, -2, PM)], num([otro], 2));
ver('nada en común con lo anotado: avisa que puede faltar', nv.nuevos.length === 2 && nv.tramos[0].cuenta === '*4321');

// "Hoy" un lunes: el banco fecha el 21 todo lo del fin de semana. Mismo orden que la app (lo más nuevo arriba)
const TER = 'Pago a terceros via internet';
const lunes = num([sh(21, 3000, CCE), sh(21, -9000, INT), sh(21, 10000, CCE), sh(21, -30, COM), sh(21, -10000, PM), sh(21, 700, INT), sh(21, 8000, CCE)], 2)
  .concat(num([sh(21, -27, COM, '*1238'), sh(21, -8550, CCE, '*1238'), sh(21, 9000, INT, '*1238'), sh(21, -700, INT, '*1238'), sh(21, -5700, TER, '*1238'),
               sh(17, 10500, 'Devolucion credito inmediato', '*1238'), sh(17, -8, 'Uso del canal sms', '*1238'), sh(17, 11000, INT, '*1238')], 9));
const o4 = (f, tipo, monto, estado) => ({ ex: 'Bybit', f, tipo, cripto: 'USDT', cant: 9, mon: 'VES', monto, estado: estado || 'Completada' });
const r4 = ctx.cotejarMercantil_(lunes, [{ mov: 'A', f: '21/12/2026 13:00', monto: 8550 }, { mov: 'B', f: '20/12/2026 13:00', monto: 5700 }], { '*4321': 4000, '*1238': 1000 },
  { ordenes: [o4(d(21, 18), 'Venta', 3000, 'En curso'), o4(d(21, 11), 'Venta', 10000), o4(d(20, 16), 'Compra', 10000), o4(d(19, 15), 'Venta', 8000)],
    tasas, clientes: [], sinEscribir: true, ahora: d(21, 20) });
const h = r4.hoy;
ver('hoy: entró, salió y comisión solo de hoy', h.entro === 13000 && h.nVentas === 2 && h.remesas === 8550 && h.compras === 0 && h.comisiones === 27, JSON.stringify(h).slice(0, 170));
ver('hoy: arrancó con saldo − lo de hoy (los pases entre cuentas se anulan)', h.fin === 5000 && h.inicio === 5000 - 13000 + 8550 + 27, h.inicio);
const dd = r4.dias;
ver('por día: ayer y anteayer por su día real, no el del banco', dd[0].dia === '20/12' && dd[0].remesas === 5700 && dd[0].compras === 10000 && dd[0].comisiones === 30 &&
    dd[1].dia === '19/12' && dd[1].entro === 8000, JSON.stringify(dd.map(x => [x.dia, x.entro, x.remesas, x.compras, x.fin, x.completo])));
ver('la lista del día: la comisión en su pago y el saldo después de cada uno', h.lista.length === 3 && h.lista.some(x => x.com === -27 && x.monto === -8550) &&
    h.lista[0].quedo === 5000 && Math.round(h.lista[2].quedo - h.lista[2].monto - (h.lista[2].com || 0)) === h.inicio, JSON.stringify(h.lista));
ver('cada día anterior trae su lista', dd[0].lista.length === 2 && dd[1].lista.length === 1 && dd[1].lista[0].quedo === undefined, JSON.stringify(dd[0].lista));
const r4b = ctx.cotejarMercantil_(lunes.map(m => ({ f: m.f, conHora: false, monto: m.monto, desc: m.desc, ref: '', cuenta: m.cuenta, fila: m.fila, leido: 1 })), [], { '*4321': 4000, '*1238': 1000 },
  { ordenes: [], tasas, clientes: [], cruzadas: [], sinEscribir: true, ahora: d(21, 20), enteras: { '*4321': +d(21, 0) } });
ver('buscado entero el lunes, el fin de semana queda completo', r4b.dias.concat(r4b.hoy).filter(x => x.dia >= '19/12').every(x => x.completo));
const ves = [sh(21, 11000, CCE), sh(21, 11000, CCE)];
const r4c = ctx.cotejarMercantil_(ves, [], { '*4321': 1 }, { ordenes: [], tasas, clientes: [], cruzadas: [{ f: d(20, 9), ars: 11000, nombre: 'Bexo Mia', fila: 3 }], sinEscribir: true, ahora: d(21, 20) });
ver('cliente VES > ARS explica una sola entrada', ves.filter(m => m.que === 'Cliente VES > ARS').length === 1 && r4c.nSinExplicar === 1 && r4c.entradas.clientes === 11000, ves.map(m => m.detalle).join(' | '));
ver('cada día termina con lo que empieza el siguiente', h.inicio === dd[0].fin && dd[0].fin === 577 && dd[0].inicio === 577 + 5700 + 10000 + 30);
ver('un día que no se vio entero no tiene saldo', dd[0].completo && !dd[1].completo && dd[1].fin === null);
const r5 = ctx.cotejarMercantil_(lunes.map(m => ({ f: m.f, conHora: false, monto: m.monto, desc: m.desc, ref: '', cuenta: m.cuenta, fila: m.fila, leido: 1 })), [], { '*4321': 4000, '*1238': 1000 },
  { ordenes: [], tasas, clientes: [], sinEscribir: true, ahora: d(21, 20), tramos: [{ cuenta: '*4321', de: +d(18, 12), a: +d(21, 12) }] });
ver('con un hueco hoy, no inventa con cuánto arrancó', r5.hoy.inicio === null && r5.hoy.fin === 5000);
ver('una venta "En curso" con la plata adentro está explicada', lunes[0].que === 'Venta P2P');
ver('devolución, sms y pase sin la otra punta no quedan sin explicar', r4.nSinExplicar === 0 && r4.entradas.devoluciones === 10500, lunes.map(m => m.que).join(', '));

// Un movimiento como llega del teléfono
const m = ctx.cotejoMov_({ f: '19/12/2026 08:05', monto: '-1500.5', desc: 'x', ref: '99', cuenta: '*2222' });
ver('lee la fecha con hora', m.f.getDate() === 19 && m.f.getHours() === 8 && m.conHora && m.monto === -1500.5);
const s = ctx.cotejoMov_({ f: '19/12/2026', monto: 10 });
ver('sin hora queda al mediodía y marcado', s.f.getHours() === 12 && !s.conHora);

// De punta a punta con una hoja falsa: dos envíos iguales no duplican, y quedan escritos "Qué es" y "Detalle"
ctx.HOJA_ORDENES_P2P = 'Ordenes_P2P';
let hoja = null; const estado = {};
const crear = () => { const v = []; return { v, getLastRow: () => v.length, setFrozenRows: () => {},
  getRange: (r, c, n, k) => typeof r === 'string' ? { setNumberFormat: () => {} } : {
    getValues: () => Array.from({ length: n }, (_, i) => Array.from({ length: k }, (_, j) => v[r - 1 + i][c - 1 + j])), getValue: () => (v[r - 1] || [])[c - 1],
    setValue: x => { v[r - 1][c - 1] = x; },
    setValues: x => { x.forEach((f, i) => { v[r - 1 + i] = v[r - 1 + i] || []; f.forEach((y, j) => { v[r - 1 + i][c - 1 + j] = y; }); }); return { setFontWeight: () => {} }; } } }; };
ctx.SpreadsheetApp = { getActiveSpreadsheet: () => ({ getSheetByName: x => x === 'Movs Mercantil' ? hoja : null, insertSheet: () => (hoja = crear()) }) };
ctx.ContentService = { MimeType: {}, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) };
ctx.LockService = { getScriptLock: () => ({ waitLock: () => {}, releaseLock: () => {} }) };
ctx.propsBot_ = () => ({ getProperty: k => k === 'ORDENES_TOKEN' ? 't' : estado[k], setProperty: (k, v) => { estado[k] = v; } });
const envio = { token: 't', desde: '19/12/2026', saldos: { '*1238': 100 }, pagados: [], movsMercantil: [
  { f: '21/12/2026', monto: -39, desc: COM, cuenta: '*1238' }, { f: '21/12/2026', monto: -39, desc: COM, cuenta: '*1238' },
  { f: '20/12/2026', monto: 500, desc: CCE, cuenta: '*1238' }] };
const e1 = ctx.recibirMovsMercantil_(envio), e2 = ctx.recibirMovsMercantil_(envio);
ver('dos envíos iguales no duplican', e1.nuevos === 3 && e2.nuevos === 0 && hoja.v.length === 4 && e2.movimientos === 3, JSON.stringify(e1).slice(0, 160));
ver('escribe Qué es en su fila', hoja.v[1][5] === 'Comisión' && hoja.v[3][5] === 'Sin explicar');
ver('la Brújula lee el último cotejo', ctx.cotejoMercantilGuardado_().salidas.comisiones === 78);
ver('sin token no entra', ctx.recibirMovsMercantil_({ movsMercantil: [] }).error === 'no autorizado');

// El detalle de las entradas llega después: completa las filas ya anotadas, sin duplicar
const det = (ref, quien) => ({ ref, horaReal: '20/12/2026 18:30', ordenante: quien, cedula: 'V1', banco: 'Banco', cuentaOrigen: '01020000000000000000', detalleBanco: 'x' });
const cce = { f: '20/12/2026', monto: 500, desc: CCE, cuenta: '*1238' };
const env = (movs, extra) => ctx.recibirMovsMercantil_(Object.assign({}, envio, { movsMercantil: movs }, extra));
hoja.v[0] = hoja.v[0].slice(0, 8);
const col = k => hoja.v[0].indexOf(k), limpio = x => String(x).replace(/^'/, '');
let e = env([Object.assign({}, cce, det('77', 'Ana'))]);
ver('completa el detalle de una fila de antes, y el encabezado', e.nuevos === 0 && hoja.v.length === 4 && limpio(hoja.v[3][col('Ordenante')]) === 'Ana' &&
    limpio(hoja.v[3][4]) === '77' && hoja.v[3][col('Hora real')].getHours() === 18, JSON.stringify(hoja.v[3]));
e = env([Object.assign({}, cce, det('88', 'Eva')), Object.assign({}, cce, det('77', 'Ana'))]);
ver('dos iguales el mismo día: cada uno con el suyo', e.nuevos === 1 && limpio(hoja.v[4][col('Ordenante')]) === 'Eva' && limpio(hoja.v[3][col('Ordenante')]) === 'Ana');
e = env([Object.assign({}, cce, det('88', 'Eva')), Object.assign({}, cce, det('77', 'Ana'))]);
ver('mandado de nuevo no cambia nada', e.nuevos === 0 && hoja.v.length === 5 && !e.tramos.length);

// Lo buscado con la lupa: días viejos, sin inventar huecos en lo que se buscó y marcando lo que no se vio
const viejo = d => ({ f: d + '/12/2026', monto: -7, desc: PM, cuenta: '*1238' });
e = env([cce, viejo(18), viejo(17)], { completos: [{ cuenta: '*1238', de: '17/12/2026', a: '20/12/2026' }] });
ver('agrega los días buscados', e.nuevos === 2 && !e.tramos.length && !e.huecos.length, JSON.stringify(e.tramos));
ver('el día más viejo, buscado entero, queda completo', e.dias.every(x => x.completo) && e.dias.length >= 3, JSON.stringify(e.dias.map(x => [x.dia, x.completo])));
e = env([viejo(10)], { completos: [{ cuenta: '*1238', de: '09/12/2026', a: '10/12/2026' }] });
ver('días viejos sueltos: queda marcado el hueco del medio', e.nuevos === 1 && e.tramos.length === 1 && new Date(e.tramos[0].a).getDate() === 17, JSON.stringify(e.tramos));
e = env([cce], { completos: [{ cuenta: '*1238', de: '10/12/2026', a: '17/12/2026' }] });
ver('al buscar el hueco, se va', e.nuevos === 0 && !e.tramos.length, JSON.stringify(e.tramos));
e = env([cce], { faltan: [{ cuenta: '*1238', f: '19/12/2026' }] });
ver('un día que no se pudo ver queda incompleto', e.tramos.length === 1 && !e.huecos.length);

// La hora del detalle elige entre dos órdenes iguales; el banco fecha el lunes lo del domingo
const dosOrd = [9, 15].map(h => ({ ex: 'Bybit', f: d(20, h), tipo: 'Venta', cripto: 'USDT', cant: 1, mon: 'VES', monto: 900, estado: 'Completada', contra: 'a las ' + h }));
const tarde = Object.assign(sh(21, 900, CCE), { horaReal: d(21, 15, 4) });
ctx.cotejarMercantil_([tarde], [], {}, { ordenes: dosOrd, tasas, clientes: [], sinEscribir: true });
ver('con la hora real encuentra la orden justa y corrige el día', /a las 15/.test(tarde.detalle) && tarde.horaNueva.getDate() === 20 && tarde.horaNueva.getHours() === 15, tarde.detalle);

console.log('\n' + bien + ' de ' + n + ' bien');
process.exit(bien === n ? 0 : 1);
