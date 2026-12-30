// Prueba sin Google (30/12): datos pegados a mano en la pre-orden con un nombre de una sola palabra.
//   node pruebas/probar_nombre_a_mano_appscript.js   (desde la raíz del repo)
// Datos inventados.
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
const ver = (nombre, ok, det) => { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (det ? ' · ' + det : '')); };
const ctx = { console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('apps-script/10_AgendaCuentas.gs', 'utf8'), ctx);

const pegado = 'Diego\n01340000111122223333\n8000111\n0134 Banesco\nTransfer';
const p = ctx.leerDatosPago_(pegado, true);
ver('a mano: "Diego" queda como titular', p && p.titular === 'Diego', JSON.stringify(p));
ver('a mano: "Transfer" y "Banesco" no son nombre', ctx.leerDatosPago_('01340000111122223333\n8000111\n0134 Banesco\nTransfer', true).titular === '');
ver('a mano: en minúscula se formatea', ctx.leerDatosPago_('diego perez\n04141110000\n8000111\n0102', true).titular === 'Diego Perez');
ver('a mano: el nombre abajo de todo también', ctx.leerDatosPago_('01340000111122223333\n8000111\nTransfer\nDiego', true).titular === 'Diego');
ver('mensaje del cliente: una palabra suelta sigue sin ser nombre', ctx.leerDatosPago_(pegado).titular === '');
ver('mensaje del cliente: "Hola" no', ctx.leerDatosPago_('Hola\n04141110000 banesco 12000666', true).titular === '');
const lineas = ctx.lineasCuenta_(Object.assign({}, p));
ver('la tarjeta muestra el nombre en la 2.ª línea', lineas[1] === 'Diego', JSON.stringify(lineas));
ver('Destino lleva el nombre', ctx.textoCuenta_(p).split(' · ')[4] === 'Diego', ctx.textoCuenta_(p));
ver('.map(leerDatosPago_) no se toma como a mano', ['Diego\n04141110000\n8000111\n0102'].map(ctx.leerDatosPago_)[0].titular === '');

// guardarCuenta_: el nombre pegado a mano pisa al agendado
const filas = [ctx.ENC_AGENDA.slice()];
const sh = { getLastRow() { return filas.length; },
  getRange(r, c, nr, nc) { return {
    getValues() { return filas.slice(r - 1, r - 1 + (nr || 1)).map(f => f.slice(c - 1, c - 1 + (nc || 1))); },
    setValues(v) { v.forEach((f, i) => f.forEach((x, j) => { filas[r - 1 + i][c - 1 + j] = x; })); },
    setValue(v) { filas[r - 1][c - 1] = v; } }; },
  appendRow(f) { filas.push(f.slice()); } };
ctx.hojaAgenda_ = () => sh;
ctx.guardarCuenta_('Bexo Ana', ctx.leerDatosPago_('Luis Rojas\n01340000111122223333\n8000111'), 'mensaje');
let c = ctx.guardarCuenta_('Bexo Ana', p, 'mensaje');
ver('el nombre pegado a mano reemplaza al agendado', c.titular === 'Diego' && filas[1][ctx.AG.TIT] === 'Diego', c.titular);
c = ctx.guardarCuenta_('Bexo Ana', ctx.leerDatosPago_('01340000111122223333\n8000111\n0134', true), 'mensaje');
ver('pegada sin nombre no borra el agendado', c.titular === 'Diego');

console.log(bien + ' de ' + n + ' bien');
