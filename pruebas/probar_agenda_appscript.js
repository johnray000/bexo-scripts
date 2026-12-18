// Prueba sin Google: cómo lee la Agenda los datos de pago que mandan (10_AgendaCuentas.gs) y el botón "eliminar".
//   node pruebas/probar_agenda_appscript.js   (desde la raíz del repo)
// Datos inventados. Casos del 15/12: cuentas con teléfono y correo, titulares que eran frases, el RIF de Mercantil.
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
const ver = (nombre, ok, det) => { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (det ? ' · ' + det : '')); };
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('apps-script/10_AgendaCuentas.gs', 'utf8'), ctx);
const leer = m => { const p = ctx.leerDatosPago_(m); return p ? [p.tipo, p.numero, p.cedula, p.titular].join(' | ') : 'nada'; };

const casos = [
  ['cuenta con teléfono y correo (lo que manda la gente)', '01020000111122223333\nLucia Mendez\nV-21000333\n0414-1234567\nlucia@correo.com',
   'TRANSF | 01020000111122223333 | V21000333 | Lucia Mendez'],
  ['el teléfono antes que la cédula no se toma como cédula', 'Ana Perez\n0414-1234567\n0102 0000 1111 2222 3333\n21.000.333',
   'TRANSF | 01020000111122223333 | V21000333 | Ana Perez'],
  ['"Titular:" y la cuenta con espacios', 'Banco de Venezuela\n0102 0000 1111 2222 3333\nC.I. 21.000.333\nTitular: Lucia Mendez',
   'TRANSF | 01020000111122223333 | V21000333 | Lucia Mendez'],
  ['el RIF de Mercantil (J-00002961) no es la cédula', '0105 0000 4444 5555 6666\nJ-00002961-0\nV-9.000.444\nPedro Rojas',
   'TRANSF | 01050000444455556666 | V9000444 | Pedro Rojas'],
  ['"Cuenta de ahorro" no es un titular', 'Cuenta de ahorro\n01050000777788889999\n6000555\nBanco Mercantil',
   'TRANSF | 01050000777788889999 | V6000555 | '],
  ['"A esa cta por favor" no es un titular', 'A esa cta por favor\n04141110000 banesco 12000666', 'PM | 04141110000 | V12000666 | '],
  ['"Que van a comprar unas medicinas" no es un titular', '0191 04241110000 22000777\nQue van a comprar unas medicinas',
   'PM | 04241110000 | V22000777 | '],
  ['Pago Móvil de siempre', 'Pago movil banesco +58 414-123.98.76 CI V-27.000.222', 'PM | 04141239876 | V27000222 | '],
  ['sin datos de pago', 'Hola, te mando 50.000 ahora', 'nada'],
];
casos.forEach(([nombre, msj, esperado]) => { const r = leer(msj); ver(nombre, r === esperado, r); });
const ceroAdelante = ctx.leerDatosPago_('0102 0000 1111 2222 3333\nV01234567\nAna Perez');
ver('18/12: cédula "V01234567" queda V1234567 (sin el 0)', ceroAdelante && ceroAdelante.cedula === 'V1234567', JSON.stringify(ceroAdelante));
ver('al mostrar, una cédula agendada con 0 adelante sale sin el 0',
    ctx.camposCuenta_({ tipo: 'TRANSF', banco: '0102', numero: '0', cedula: 'V-01.234.567', titular: '' })[3] === 'V1234567');
ver('normCedula_: E y sin letra', ctx.normCedula_('e 0081234567') === 'E81234567' && ctx.normCedula_(12345678) === 'V12345678');
ver('al mostrar, un titular viejo que era una frase queda vacío',
    ctx.camposCuenta_({ tipo: 'PM', banco: '0134', numero: '04141110000', cedula: 'V1', titular: 'A Esa Cta Por Favor' })[4] === '');
ver('al mostrar, dobles espacios del nombre se limpian',
    ctx.camposCuenta_({ tipo: 'TRANSF', banco: '0102', numero: '0', cedula: 'V1', titular: 'Rosa  Lopez' })[4] === 'Rosa Lopez');

// "eliminar": hoja falsa de la Agenda
function agenda(filas) {
  const sh = { filas: [ctx.ENC_AGENDA.slice()].concat(filas), borradas: [],
    getLastRow() { return this.filas.length; },
    getRange(r, c, nr, nc) { const s = this; return {
      getValues() { return s.filas.slice(r - 1, r - 1 + (nr || 1)).map(f => f.slice(c - 1, c - 1 + (nc || 1))); },
      setValue(v) { s.filas[r - 1][c - 1] = v; } }; },
    deleteRow(r) { this.borradas.push(this.filas[r - 1][0]); this.filas.splice(r - 1, 1); } };
  ctx.hojaAgenda_ = () => sh;
  return sh;
}
const fila = (clave, clientes, de) => [clave, 'PM', '0102', clave.slice(3), 'V1', '', clientes, 'NUEVA', 0, '', '', de];
let sh = agenda([fila('PM:04141111111', 'Bexo Ana', 'Bexo Ana'), fila('PM:04142222222', 'Bexo Ana | Bexo Luis', 'Bexo Ana')]);
ctx.eliminarCuentaAgenda_('Bexo Ana', 'PM:04141111111');
ver('eliminar una cuenta que solo usa ese cliente: borra la fila', sh.borradas.join() === 'PM:04141111111' && sh.filas.length === 2);
ctx.eliminarCuentaAgenda_('Bexo Ana', 'PM:04142222222');
ver('eliminar una cuenta compartida: queda para el otro cliente y deja de ser "mandó ahora"',
    sh.borradas.length === 1 && sh.filas[1][6] === 'Bexo Luis' && sh.filas[1][11] === '', JSON.stringify(sh.filas[1]));
ver('eliminar una que no está: no hace nada', ctx.eliminarCuentaAgenda_('Bexo Ana', 'PM:000') === false);

console.log(bien + ' de ' + n + ' bien');
process.exit(bien === n ? 0 : 1);
