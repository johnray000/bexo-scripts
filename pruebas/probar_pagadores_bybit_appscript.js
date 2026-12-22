// Prueba sin Google "Quién te paga en Bybit" (28_PagadoresBybit.gs), con datos inventados.
//   node pruebas/probar_pagadores_bybit_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
function ver(nombre, ok, detalle) { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (detalle ? ' · ' + detalle : '')); }

const ctx = { console, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
  Utilities: { formatDate: (f, z, fmt) => { const p = x => String(x).padStart(2, '0');
    const dm = p(f.getDate()) + '/' + p(f.getMonth() + 1); return fmt === 'dd/MM' ? dm : dm + ' ' + p(f.getHours()) + ':' + p(f.getMinutes()); } },
  logError_: (a, b) => console.log('logError_', a, b) };
vm.createContext(ctx);
for (const f of ['20_DashboardP2P', '24_RemesasBrujula', '21_Ntfy', '27_CotejoMercantil', '28_PagadoresBybit'])
  vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
const F = vm.runInContext('Date', ctx);
const d = (dia, h, m) => new F(2026, 11, dia, h, m || 0);
const venta = (orden, f, monto, contra, estado) => ({ ex: 'Bybit', f, tipo: 'Venta', mon: 'VES', monto, contra, estado: estado || 'Completada', orden });

const ordenes = [
  // Comprador A: 5 ventas el 21/12, dos de más de 50 mil (como el caso real del 21/12)
  venta('1', d(21, 9), 48600, 'CompradorA'), venta('2', d(21, 10), 38000, 'CompradorA'), venta('3', d(21, 11), 69968, 'CompradorA'),
  venta('4', d(21, 12), 69900, 'CompradorA'), venta('5', d(21, 13), 36200, 'CompradorA'),
  // Comprador B: tranquilo, pero le pagó otra persona
  venta('6', d(20, 15), 20000, 'CompradorB'),
  // Comprador C: más de 50 mil hace dos semanas
  venta('7', d(5, 15), 60000, 'CompradorC'), venta('8', d(19, 15), 10000, 'CompradorC'),
  // Comprador D y E: el mismo nombre con dos cuentas de Bybit
  venta('9', d(18, 10), 15000, 'CompradorD'), venta('10', d(18, 11), 15000, 'CompradorE'),
  // Lo que no cuenta: cancelada, compra, otra moneda, otro exchange, muy vieja
  venta('11', d(21, 14), 90000, 'CompradorF', 'Cancelada'),
  { ex: 'Bybit', f: d(21, 9), tipo: 'Compra', mon: 'VES', monto: 90000, contra: 'X', estado: 'Completada', orden: '12' },
  { ex: 'Bybit', f: d(21, 9), tipo: 'Venta', mon: 'ARS', monto: 90000, contra: 'X', estado: 'Completada', orden: '13' },
  { ex: 'Binance', f: d(21, 9), tipo: 'Venta', mon: 'VES', monto: 90000, contra: 'X', estado: 'Completada', orden: '14' },
  venta('15', new F(2026, 8, 1, 10), 90000, 'Vieja')
];
const p = (orden, uid, nombre, extra) => Object.assign({ Orden: "'" + orden, ID: "'" + uid, 'Nombre Bybit': nombre, Perfil: 'mask' + uid }, extra || {});
const pagadores = [
  p('1', 'a', 'JUAN CARLOS PÉREZ GÓMEZ'), p('2', 'a', 'JUAN CARLOS PÉREZ GÓMEZ'), p('3', 'a', 'JUAN CARLOS PÉREZ GÓMEZ'),
  p('4', 'a', 'JUAN CARLOS PÉREZ GÓMEZ'), p('5', 'a', 'JUAN CARLOS PÉREZ GÓMEZ'),
  p('6', 'b', 'MARIA LOPEZ', { Negativos: 0, 'Días cuenta': 400 }),
  p('7', 'c', 'ANA RUIZ'), p('8', 'c', 'ANA RUIZ'),
  p('9', 'd', 'LUIS TORRES DIAZ', { 'Días cuenta': 12 }), p('10', 'e', 'Luis Díaz Torres')
];
const mv = (f, monto, desc, extra) => Object.assign({ Fecha: f, Cuenta: '*1111', 'Monto Bs': monto, 'Descripción': desc }, extra || {});
const movs = [
  mv(d(21, 9, 5), 48600, 'Credito inmediato camara de compensacion', { Ordenante: 'PEREZ G JUAN C', 'Cédula': 'V-12.345.678', 'Cuenta origen': '0102...1111' }),
  mv(d(21, 11, 5), 69968, 'Pago movil interbancario', { Ordenante: 'PEREZ GOMEZ JUAN', 'Cédula': '12345678', 'Cuenta origen': '04141234567' }),
  mv(d(20, 15, 10), 20000, 'Credito inmediato camara de compensacion', { Ordenante: 'PEDRO MARTINEZ', 'Cuenta origen': '0105...2222' }),
  mv(d(18, 10, 5), 15000, 'Pago movil interbancario'),
  mv(d(17, 10, 5), -500, 'Pago movil interbancario'),
  // Venta del sábado 19/12 15:00 de C: el banco la fecha el lunes 21/12 con la hora real
  mv(d(21, 15, 20), 10000, 'Credito inmediato camara de compensacion', { 'Hora real': '21/12/2026 15:20', Ordenante: 'ANA RUIZ' }),
  // Entrada sin ordenante: no es rara
  mv(d(20, 15, 5), 99, 'Credito inmediato camara de compensacion')
];
const ahora = d(21, 20);
const r = ctx.pagadoresBybit_({ ordenes, pagadores, movs, ahora });
const por = {};
r.compradores.forEach(c => { por[c.apodo] = c; });
console.log(JSON.stringify(r.resumen));

ver('solo ventas de Bybit en Bs, no canceladas ni viejas', r.resumen.ordenes === 10 && !por.CompradorF && !por.Vieja && !por.X, JSON.stringify(Object.keys(por)));
ver('A en rojo por pasar los 50 mil esta semana', por.CompradorA.color === 'rojo' && /2 órdenes de más de 50\.000/.test(por.CompradorA.motivos[0]), por.CompradorA.motivos.join(' | '));
ver('A: total y mayor', por.CompradorA.total === 262668 && por.CompradorA.mayor === 69968 && por.CompradorA.masLimite === 2);
ver('A: el banco abrevia el nombre y no lo toma como otra persona', !por.CompradorA.motivos.some(m => /otra persona/.test(m)));
ver('A: misma cédula desde dos cuentas → no es otra persona', !por.CompradorA.motivos.some(m => /personas distintas/.test(m)), por.CompradorA.motivos.join(' | '));
ver('A: la orden de 48.600 llegó por transferencia', por.CompradorA.lista.find(o => o.monto === 48600).llego.canal === 'Transferencia');
ver('A: la de 38.000 no está en Mercantil', por.CompradorA.lista.find(o => o.monto === 38000).llego === null);
ver('A: perfil con link', /profile\/maska\//.test(por.CompradorA.perfil), por.CompradorA.perfil);
ver('B en rojo: le pagó otra persona', por.CompradorB.color === 'rojo' && /otra persona: PEDRO MARTINEZ/.test(por.CompradorB.motivos.join()), por.CompradorB.motivos.join(' | '));
ver('B: la orden marcada como de tercero', por.CompradorB.lista[0].tercero === true);
ver('C en amarillo: más de 50 mil, pero no esta semana', por.CompradorC.color === 'amarillo' && /la última el 05\/12/.test(por.CompradorC.motivos[0]), por.CompradorC.motivos.join(' | '));
ver('D y E: mismo nombre con otra cuenta (en otro orden y con tildes)', /también como CompradorE/.test(por.CompradorD.motivos.join()) && /también como CompradorD/.test(por.CompradorE.motivos.join()));
ver('D: cuenta nueva', /12 días/.test(por.CompradorD.motivos.join()));
ver('rojos primero', r.compradores[0].color === 'rojo' && r.compradores[r.compradores.length - 1].color !== 'rojo');
ver('resumen', r.resumen.rojos === 4 && r.resumen.amarillos === 1 && r.resumen.masLimite === 3, JSON.stringify(r.resumen));
ver('Mercantil leído desde', r.mercantilDesde === '17/12' && r.conOrdenante && r.conNombre, r.mercantilDesde);

ver('C: el banco la fechó 2 días después con la hora real y se cruza igual', por.CompradorC.lista[0].llego && por.CompradorC.lista[0].llego.ordenante === 'ANA RUIZ' && por.CompradorC.color === 'amarillo', JSON.stringify(por.CompradorC.lista[0].llego));
ver('misma hora pero 5 días después: no', ctx.pagadoresEnVentana_({ f: d(21, 15), conHora: true }, d(16, 15)) === false);
ver('2 días después a otra hora: no', ctx.pagadoresEnVentana_({ f: d(21, 9), conHora: true }, d(19, 15)) === false);
// Dos cédulas distintas pagando a un mismo comprador
const r3 = ctx.pagadoresBybit_({ ordenes: [venta('20', d(21, 9), 1000, 'Z'), venta('21', d(21, 10), 2000, 'Z')],
  pagadores: [p('20', 'z', 'ZOE MAR'), p('21', 'z', 'ZOE MAR')],
  movs: [mv(d(21, 9, 1), 1000, 'x', { Ordenante: 'ZOE MAR', 'Cédula': '111' }), mv(d(21, 10, 1), 2000, 'x', { Ordenante: 'ZOE MAR', 'Cédula': '222' })], ahora });
ver('dos cédulas distintas → amarillo', r3.compradores[0].color === 'amarillo' && /2 personas distintas/.test(r3.compradores[0].motivos.join()), r3.compradores[0].motivos.join());

// Sin nombres (todavía no corrió el teléfono nuevo): agrupa por apodo y no se rompe
const r2 = ctx.pagadoresBybit_({ ordenes, pagadores: [], movs: [], ahora });
ver('sin nombres ni Mercantil: agrupa por apodo', r2.compradores.length === 5 && !r2.conNombre && r2.mercantilDesde === '');
ver('sin ventas: null', ctx.pagadoresBybit_({ ordenes: [], pagadores: [], movs: [], ahora }) === null);

// Comparar nombres
ver('misma persona abreviada', ctx.pagadoresMismaPersona_('PEREZ G JUAN C', 'Juan Carlos Pérez Gómez') === true);
ver('otra persona', ctx.pagadoresMismaPersona_('PEDRO MARTINEZ', 'Juan Carlos Pérez Gómez') === false);
ver('sin nombre: no se sabe', ctx.pagadoresMismaPersona_('', 'Juan') === null);

console.log('\n' + bien + ' de ' + n + ' bien');
process.exit(bien === n ? 0 : 1);
