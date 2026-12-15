// Prueba sin Google: CVU partido en dos renglones (4_LeerComprobantes.gs, inferirCuenta_).
//   node pruebas/probar_cvu_partido_appscript.js   (desde la raíz del repo)
// Caso 15/12 (Santander, números cambiados): el lector trajo 21 dígitos, sin el último que quedó solo abajo.
const fs = require('fs'), vm = require('vm');
const src = fs.readFileSync('apps-script/4_LeerComprobantes.gs', 'utf8');
const ctx = {}; vm.createContext(ctx);
vm.runInContext(src.match(/var MAPA_CUENTAS = \{[\s\S]*?\n\};/)[0], ctx);
vm.runInContext(src.match(/function normAlias_[\s\S]*?\n}\n/)[0], ctx);
vm.runInContext(src.match(/function inferirCuenta_[\s\S]*?\n}\n/)[0], ctx);
let bien = 0, n = 0;
const ver = (nombre, obtenido, esperado) => { n++; const ok = obtenido === esperado; bien += ok;
  console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + ' · ' + obtenido); };
ver('CVU de BBD completo (22)', ctx.inferirCuenta_('0000000000000000009894'), 'BBD');
ver('CVU de BBD sin el último dígito (21)', ctx.inferirCuenta_('000000000000000000989'), 'BBD');
ver('CBU completo de LJ sigue igual', ctx.inferirCuenta_('0000000000000000003664'), 'LJ');
ver('21 dígitos que no coinciden con nada', ctx.inferirCuenta_('000000000000000000123'), null);
ver('21 dígitos ambiguos (001 → BBD y BBJ): no adivina', ctx.inferirCuenta_('000000000000000000001'), null);
ver('alias sigue andando', ctx.inferirCuenta_('john.ray.lemon'), 'LJ');
console.log(bien + '/' + n);
process.exit(bien === n ? 0 : 1);
