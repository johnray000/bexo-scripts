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
// 21/12 (john): a los conocidos se les sigue confiando aunque digan "solo titulares": se eligen igual, y la pre-orden
// avisa que fue por confianza. La búsqueda trae la descripción vacía (''): se lee del detalle para poder avisarlo.
function preparar(ads, detalle) {
  const leidos = [];
  ctx.leerAnunciosP2P_ = () => ads.map(a => Object.assign({}, a));
  ctx.anunciosValidos_ = x => x;
  ctx.leerDescripcion_ = ad => { leidos.push(ad); return detalle[ad]; };
  ctx.leerMemoriaDescartes_ = () => ({});
  ctx.guardarMemoriaDescartes_ = () => {};
  ctx.registrarFiltro_ = () => {};
  return leidos;
}
function caso(texto, ok, extra) {
  n++;
  bien += ok ? 1 : 0;
  console.log((ok ? 'BIEN ' : 'MAL  ') + texto + (extra ? ' · ' + extra : ''));
}
{
  const ads = [{ adNo: '1', apodo: 'Conocido', precio: 1000, min: 1, max: 1e9, pagos: ['PagoMovil'], descripcion: '' },
               { adNo: '2', apodo: 'Otro', precio: 999, min: 1, max: 1e9, pagos: ['PagoMovil'], descripcion: '' },
               { adNo: '3', apodo: 'Reserva', precio: 998, min: 1, max: 1e9, pagos: ['PagoMovil'], descripcion: '' }];
  const leidos = preparar(ads, { '1': 'Saludos, SOLO TITULARES', '2': 'Pago rápido', '3': '' });
  const r = ctx.elegirAnuncioVesMetodo_(10000, 'PagoMovil', { Conocido: 5 }, sinFrases, []);
  const a = r.anuncio || {};
  caso('conocido "SOLO TITULARES": se elige igual, por confianza', a.apodo === 'Conocido' && a.confianza === true, a.apodo);
  caso('se lee su descripción para avisar qué dice', leidos.indexOf('1') !== -1 && /titular/.test(a.avisoConfianza), a.avisoConfianza);
  const linea = ctx.lineaConfianza_(a);
  caso('la pre-orden lo dice: de confianza, órdenes con vos y lo que dice su anuncio',
       /⭐ De confianza: 5 órdenes con vos/.test(linea) && /lo elegí igual por confianza/.test(linea), linea);
  const link = ctx.linkAlternativas_(r);
  caso('el link le dice al teléfono que es de confianza (conf=)', /&conf=1(&|$)/.test(link), link);
  const res = (r.alternativas || []).map(x => x.apodo);
  caso('las reservas nuevas siguen pasando por el filtro', res.join() === 'Otro,Reserva', res.join());
}
{
  const ads = [{ adNo: '2', apodo: 'Nuevo', precio: 1000, min: 1, max: 1e9, pagos: ['PagoMovil'], descripcion: '' },
               { adNo: '1', apodo: 'Conocido', precio: 990, min: 1, max: 1e9, pagos: ['PagoMovil'], descripcion: '' },
               { adNo: '3', apodo: 'Otro', precio: 989, min: 1, max: 1e9, pagos: ['PagoMovil'], descripcion: '' }];
  preparar(ads, { '1': 'SOLO TITULARES', '2': 'Solo titulares', '3': 'Pago rápido' });
  const r = ctx.elegirAnuncioVesMetodo_(10000, 'PagoMovil', { Conocido: 2 }, sinFrases, []);
  caso('un nuevo con "solo titulares" se sigue descartando', r.anuncio && r.anuncio.apodo === 'Otro' &&
       r.descartados.some(d => d.apodo === 'Nuevo'), r.anuncio && r.anuncio.apodo);
  const res = (r.alternativas || []);
  caso('un conocido de reserva va por confianza (y en conf=)', res.some(x => x.apodo === 'Conocido' && x.confianza) &&
       /&conf=1(&|$)/.test(ctx.linkAlternativas_(r)), res.map(x => x.apodo).join() + ' ' + ctx.linkAlternativas_(r));
  caso('un nuevo elegido no tiene línea de confianza', ctx.lineaConfianza_(r.anuncio) === '');
}
console.log(bien + ' de ' + n + ' bien');
process.exit(bien === n ? 0 : 1);
