// Filtro de descripciones de anuncios (9_P2P.gs, motivoDescarte_): ¿el anuncio rechaza pagos a terceros?
//   node pruebas/probar_filtro_terceros_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
const ctx = { console, Logger: { log() {} },
  PropertiesService: { getScriptProperties: () => ({ getProperties: () => ({}), getProperty: () => null }) } };
vm.createContext(ctx);
for (const f of ['0_Config', '9_P2P']) vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
const sinFrases = { bloquear: [], permitir: [] };
let bien = 0, n = 0;
const casos = [
  // [descripción, true = se descarta]
  ['Proceda solo si es titular, no acepto pago de terceros bajo ningun termino. Solo de Mercantil a Mercantil', true],
  ['No acepto pago de terceros bajo ningún término', true],          // 20/12: "termino" pasaba por "permiso"
  ['solo titulares.. no recibo de tercero si no es su cuenta propia no oferte', true],
  ['cero terceros porfavor', true],
  ['Solo tiltular', true],
  ['NO ACEPTO CUENTAS DE TERCEROS', true],
  ['Activo pagos de terceros', false],
  ['Acepto terceros sin problema', false],
  ['Pago desde tercero, si no leiste los terminos antes de tomar la orden no me culpes', false],
  ['Terceros con autorización por el chat', false],
  ['Soy titular, pago rápido', false],
  ['', false],
];
for (const [d, descarta] of casos) {
  n++;
  const m = ctx.motivoDescarte_(d, sinFrases);
  const ok = !!m === descarta;
  bien += ok;
  console.log((ok ? 'BIEN ' : 'MAL  ') + (descarta ? 'descarta' : 'pasa    ') + ' · ' + d.slice(0, 70) + (m ? ' → ' + m : ''));
}
n++;
const p = ctx.parecida_('termino', 'permiso') || ctx.parecida_('ternino', 'permiso');
bien += !p;
console.log((!p ? 'BIEN ' : 'MAL  ') + 'con tipeo la primera letra tiene que coincidir (termino ≠ permiso)');
console.log(bien + ' de ' + n + ' bien');
process.exit(bien === n ? 0 : 1);
