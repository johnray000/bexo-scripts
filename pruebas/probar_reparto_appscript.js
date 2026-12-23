// Prueba sin Google qué cuenta va con cada comprobante y cuándo se divide (24_Reparto.gs), con conversaciones como
// las del historial (datos inventados).   node pruebas/probar_reparto_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
function ver(nombre, ok, detalle) { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (detalle ? ' · ' + detalle : '')); }

const TEL = '5492230000001';
const A = '0102 04141112233 11222333', B = '0134 04249998877 14555666', Cta = '0105 04161234567 9876543';
const FOTO = '[Mensaje sin texto]';

// conv: [[minutos desde ahora (negativo), 'cl'|'vos', texto, foto?]]; comps: [[id, minutos, monto, estado?]]
function cargar(conv, comps, nombre) {
  nombre = nombre || 'Bexo Cliente';
  const props = { NTFY_TOPIC: 'bexo-prueba', P2P_CLAVE: 'clave123', WEBAPP_URL: 'https://script.google.com/macros/s/X/exec', ORDENES_TOKEN: 'tok' };
  const cache = {}, pedidos = [], agenda = [], celdas = {};
  const ctx = { console, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
    Utilities: { formatDate: () => '10:36' },
    PropertiesService: { getScriptProperties: () => ({ getProperties: () => props, getProperty: k => props[k] || null,
                                                       setProperty: (k, v) => { props[k] = v; }, deleteProperty: k => { delete props[k]; } }) },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    CacheService: { getScriptCache: () => ({ get: k => cache[k] || null, put: (k, v) => { cache[k] = v; }, remove: k => { delete cache[k]; } }) },
    UrlFetchApp: { fetch: (url, o) => { pedidos.push({ url, o }); return { getResponseCode: () => 200, getContentText: () => '' }; } },
    SpreadsheetApp: { flush: () => {} },
    ContentService: { MimeType: { JSON: 'j' }, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) },
    logError_: (a, b) => console.log('logError_', a, b) };
  vm.createContext(ctx);
  ctx.propsBot_ = () => ctx.PropertiesService.getScriptProperties();   // 26_EstadoBot.gs: en las pruebas, el estado va a las mismas Propiedades falsas
  for (const f of ['0_Config', '4_LeerComprobantes', '9_P2P', '10_AgendaCuentas', '11_PreOrden', '21_Ntfy', '23_IntakeVivo', '24_Reparto'])
    vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
  const F = vm.runInContext('Date', ctx), ahora = Date.now();
  ctx.tasaNetaActual_ = () => 0.565;
  ctx.tasaUsdtActual_ = () => 1100;
  ctx.agendaJohn_ = () => [];
  ctx.leerAgenda_ = () => agenda.map(c => Object.assign({}, c));
  ctx.guardarCuenta_ = (cli, p, cuando) => {
    let c = agenda.filter(x => x.clave === p.clave)[0];
    if (!c) { c = Object.assign({ clientes: [], veces: 0 }, p); agenda.push(c); }
    if (c.clientes.indexOf(cli) === -1) c.clientes.push(cli);
    if (cuando === 'uso') c.veces++; else { c.msj = new F(); c.de = cli; }
    return Object.assign({}, c);
  };
  const intake = [];
  const agregar = (min, quien, texto, foto) => intake.push([new F(ahora + min * 60000), TEL, nombre, quien === 'vos' ? 'vos' : 'cliente', texto, !!foto]);
  conv.forEach(c => agregar(c[0], c[1], c[2], c[3]));
  ctx.hojaIntake_ = () => ({ getLastRow: () => intake.length + 1, getRange: () => ({ getValues: () => intake.slice() }) });
  const filas = comps.map(c => {
    const f = [];
    f[ctx.C.ESTADO - 1] = c[3] || ctx.E_LEID; f[ctx.C.RECIBIDO - 1] = new F(ahora + c[1] * 60000);
    f[ctx.C.NOMBRE - 1] = nombre; f[ctx.C.TELEFONO - 1] = TEL; f[ctx.C.MONTO - 1] = c[2]; f[ctx.C.MONEDA - 1] = 'ARS';
    f[ctx.C.ID - 1] = c[0]; f[ctx.C.INSTITUCION - 1] = 'BNA+';
    return f;
  });
  ctx.hojaMovimientos_ = () => ({ getDataRange: () => ({ getValues: () => [[]].concat(filas) }),
                                  getRange: (r, c) => ({ setValue: v => { celdas[r + ',' + c] = v; } }) });
  ctx.filaPorId_ = (sh, i) => { const k = filas.findIndex(f => f[ctx.C.ID - 1] === i); return k < 0 ? null : { fila: k + 2, datos: filas[k] }; };
  ctx.colOrden_ = () => 30; ctx.colEncabezado_ = () => 31;
  const cuerpos = () => pedidos.map(p => JSON.parse(p.o.payload));
  return { ctx, props, cache, agenda, celdas, agregar, cuerpos,
           cmds: () => cuerpos().filter(c => /-cmd$/.test(c.topic)).map(c => c.message),
           tarjetas: () => cuerpos().filter(c => / ARS /.test(c.title || '') && c.tags && c.tags[0] === 'moneybag'),
           res: () => ctx.analizarTelefono_(TEL) };
}
const corta = c => c ? c.banco + '…' + c.numero.slice(-4) : '-';
const desc = x => !x ? 'nada' : x.tipo === 'una' ? 'una ' + corta(x.cuenta) : x.tipo === 'reparto' ? x.partes.map(p => p.ars + '→' + corta(p.cuenta)).join(' + ')
               : x.tipo + ' ' + (x.cuentas || []).map(corta).join(' | ') + (x.error ? ' (' + x.error + ')' : '');

{ // Alida (03/12): el total antes de la foto y, después de la foto, un mensaje con dos pagos móviles
  const R = cargar([[-30, 'cl', 'Buen día John\nNecesito enviar 150 mil pesos a Venezuela\nEs para enviar a dos personas'],
                    [-20, 'vos', 'John.ray.astro'], [-14, 'cl', FOTO, true],
                    [-12, 'cl', 'Son 50 mil pesos para este pago móvil \n\nProvincial: 0108\nTeléfono: 04141112233\nCI: 11222333\n' +
                                'Son 100 pesos para este pago móvil:\n\n0102\n04249998877\n14555666']],
                   [['MOV-A', -13.5, 150000]]);
  ver('Alida: dividido 50 mil + 100 mil ("100 pesos" con un total de 150 mil)', desc(R.res()['MOV-A']) === '50000→0108…2233 + 100000→0102…8877',
      desc(R.res()['MOV-A']));
  ver('con cada tanda: reenvía la tarjeta dividida', R.ctx.revisarOperacionesDe_(TEL) === 1 && R.tarjetas().length === 1 &&
      R.tarjetas()[0].title === 'Cliente · 150.000 ARS ÷ 2 → 84.800 Bs', R.tarjetas()[0] && R.tarjetas()[0].title);
  const t = R.tarjetas()[0];
  ver('una línea por pago con la tasa del día', /1\) 50\.000 ARS = 28\.300 Bs → PM Provincial …2233/.test(t.message) &&
      /2\) 100\.000 ARS = 56\.500 Bs → PM Venezuela …8877/.test(t.message), t.message);
  ver('botones 📲 PM 1, 📲 PM 2 y Ok fino', JSON.stringify(t.actions.map(a => a.label)) === '["📲 PM 1","📲 PM 2","💬 Ok fino"]' &&
      /p2p=pm&id=MOV-A&parte=2&k=clave123/.test(t.actions[1].url));
  ver('nada completo del cliente en ntfy', !/04141112233|04249998877|11222333|14555666/.test(JSON.stringify(R.cuerpos())));
  ver('otra tanda que no cambia nada: no reenvía', R.ctx.revisarOperacionesDe_(TEL) === 0 && R.tarjetas().length === 1);
  ver('las dos cuentas quedan en la Agenda', R.agenda.length === 2);
  ver('📲 Pago 2 → "mercantil MOV-A#2"', R.ctx.pagarPmDesdeNtfy_('MOV-A', '2') === 'ok' && R.cmds().join() === 'mercantil MOV-A#2');
  const d = R.ctx.datosPagoMovil_({ pagoMovil: 'MOV-A#2', token: 'tok' });
  ver('datos del pago 2', d.ok && d.telefono === '04249998877' && d.cedula === '14555666' && d.banco === '0102' && d.monto === 56500 &&
      d.partes === 2, JSON.stringify(d));
  ver('página: bloque dividido', /DIVIDIDO EN 2 PAGOS/.test(R.ctx.htmlReparto_('MOV-A')));
  R.ctx.confirmarPreOrdenWeb('clave123', 'MOV-A', 150000, '', '');
  ver('Confirmar: Destino con las dos cuentas y se borra', /^50\.000 ARS → .*0108.* \| 100\.000 ARS → .*0102/.test(R.celdas['2,31'] || '') &&
      !R.cache['REPARTO_MOV-A'] && R.agenda.every(c => c.veces === 1), R.celdas['2,31']);
}
{ // El Panita: foto + cuenta, tu capture, foto + otra cuenta → cada comprobante con la suya
  const R = cargar([[-60, 'cl', FOTO, true], [-59, 'cl', A], [-50, 'vos', '[foto]', true], [-40, 'cl', FOTO, true], [-39, 'cl', B]],
                   [['MOV-1', -60, 50000, 'CONTADO'], ['MOV-2', -40, 30000]]);
  const r = R.res();
  ver('operaciones seguidas: cada una con su cuenta', desc(r['MOV-1']) === 'una 0102…2233' && desc(r['MOV-2']) === 'una 0134…8877',
      desc(r['MOV-1']) + ' / ' + desc(r['MOV-2']));
  R.ctx.revisarOperacionesDe_(TEL);
  ver('la tarjeta del segundo va a su cuenta', R.ctx.lineaDestino_(R.ctx.destinoDelCliente_('Bexo Cliente', 'MOV-2')) === '→ PM Banesco …8877 · mandó ahora',
      R.ctx.lineaDestino_(R.ctx.destinoDelCliente_('Bexo Cliente', 'MOV-2')));
}
{ // Dayana: dos fotos seguidas y una cuenta → las dos con esa cuenta
  const R = cargar([[-30, 'cl', FOTO + '\n' + FOTO, true], [-29, 'cl', A]], [['MOV-1', -30, 20000], ['MOV-2', -30, 20000]]);
  const r = R.res();
  ver('dos fotos seguidas: la misma cuenta', desc(r['MOV-1']) === 'una 0102…2233' && desc(r['MOV-2']) === 'una 0102…2233');
}
{ // la cuenta antes de la foto
  const R = cargar([[-20, 'cl', 'Hola\n' + A], [-18, 'cl', FOTO, true]], [['MOV-1', -18, 20000]]);
  ver('cuenta mandada antes de la foto', desc(R.res()['MOV-1']) === 'una 0102…2233');
}
{ // Alex: corrección del cliente
  const R = cargar([[-20, 'cl', FOTO + '\nHola pana para mandar esto\n' + A, true], [-15, 'cl', 'Mejor para esta cuenta pana disculpa\n' + B]],
                   [['MOV-1', -20, 20000]]);
  ver('"Mejor para esta cuenta": gana la nueva', desc(R.res()['MOV-1']) === 'una 0134…8877');
}
{ // un "disculpa" que no corrige
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', A], [-18, 'cl', 'Disculpa la hora']], [['MOV-1', -20, 20000]]);
  ver('"Disculpa la hora" no es corrección', desc(R.res()['MOV-1']) === 'una 0102…2233');
}
{ // vos: "está bloqueada, que mande otra"
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', A], [-10, 'vos', 'Está cuenta está bloqueada'], [-10, 'vos', 'Que mande otra']],
                   [['MOV-1', -20, 20000]]);
  R.ctx.revisarOperacionesDe_(TEL);
  ver('pediste otra cuenta: queda en duda (avisa)', R.res()['MOV-1'].tipo === 'dudosa' && /Pediste otra cuenta/.test(R.tarjetas().slice(-1)[0].message),
      R.tarjetas().slice(-1)[0] && R.tarjetas().slice(-1)[0].message);
  R.agregar(-5, 'cl', B);
  R.ctx.revisarOperacionesDe_(TEL);
  ver('llega la nueva: es esa', desc(R.res()['MOV-1']) === 'una 0134…8877' && /PM Banesco …8877/.test(R.tarjetas().slice(-1)[0].message));
}
{ // Gustavo: monto antes de cada cuenta, en mensajes separados
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', '16mil para esa cuenta mi brot'], [-19, 'cl', 'Ci:11222333\nTelf:04141112233\nBanco: Provincial 0108'],
                    [-18, 'cl', 'Los otros 80 mil para esta cue ta'], [-18, 'cl', 'Rómulo Olivo\n0134-04249998877\nCI : 14555666\nPago móvil']],
                   [['MOV-1', -20, 96000]]);
  ver('Gustavo: 16 mil + 80 mil', desc(R.res()['MOV-1']) === '16000→0108…2233 + 80000→0134…8877', desc(R.res()['MOV-1']));
}
{ // Riki: tres pagos
  const R = cargar([[-20, 'cl', 'Mano tengo q mandar 100'], [-19, 'cl', FOTO, true], [-18, 'cl', 'Ya te paso donde lo van enviar'],
                    [-18, 'cl', '60.000 a esta'], [-18, 'cl', A], [-17, 'cl', '20.000 a esta'], [-17, 'cl', B], [-16, 'cl', '20.000 a esta'], [-16, 'cl', Cta]],
                   [['MOV-1', -19, 100000]]);
  ver('Riki: 60 + 20 + 20 mil', desc(R.res()['MOV-1']) === '60000→0102…2233 + 20000→0134…8877 + 20000→0105…4567', desc(R.res()['MOV-1']));
}
{ // Klei (17/12): la tarjeta salió y la cuenta llegó un minuto después → se reenvía con la cuenta
  const R = cargar([[-3, 'cl', FOTO + '\nBuen diaaaa', true]], [['MOV-K', -3, 50000]]);
  R.ctx.avisarComprobanteNtfy_(R.ctx.comprobantesDe_(TEL)[0], 0.565, false);
  R.agregar(0, 'cl', 'Te paso por acá\nBanco De Venezuela \nC.I: 3713650\nNombre: Héctor Rivas\nNúmero de cuenta: 01020234570100011101');
  ver('Klei: la cuenta llega después de la tarjeta → la reenvía', R.ctx.revisarOperacionesDe_(TEL) === 1 && R.tarjetas().length === 2 &&
      /Transf Venezuela …1101/.test(R.tarjetas()[1].message), R.tarjetas().length + ' tarjetas');
  const S = cargar([[-3, 'cl', FOTO, true], [-2, 'cl', A]], [['MOV-K', -3, 50000]]);
  ver('si la cuenta llega antes de la tarjeta, no hay nada que reenviar', S.ctx.revisarOperacionesDe_(TEL) === 0 && S.tarjetas().length === 0);
}
{ // Gudy (17/12): "Bancaamiga", "envíame el comprobante para avisarle a mi hermana" y "Da error esos datos" → la nueva
  const R = cargar([[-5, 'cl', 'Pago móvil:\n04141112233\n11222333\nBancaamiga\n' + FOTO + '\nListo, envíame el comprobante cuando esté para avisarle a mi hermana, please', true],
                    [-3, 'vos', '[foto]', true], [-3, 'vos', 'Da error esos datos'], [0, 'cl', 'Pago móvil:\n04141112233\n11222334\nBancaamiga']],
                   [['MOV-G', -5, 134000]]);
  const x = R.res()['MOV-G'];
  ver('Gudy: corrigió la cédula después de "Da error" → una, la nueva', desc(x) === 'una 0172…2233' && x.cuenta.cedula === 'V11222334', JSON.stringify(x));
}
{ // Riki (16/12): reenvió dos cuentas pegadas sin renglón en blanco, cada una con su monto
  const R = cargar([[-5, 'cl', 'Mano tengo q mandar 50\n30 a 1 \nY 20 a otra'], [-4, 'vos', 'Si dale está bien'],
                    [-2, 'cl', FOTO + '\n30.000 pesos aesta\n0102 04141112233 11222333\n14555666\n04249998877\n0102\n20.000 pesos a esta', true]],
                   [['MOV-1', -2, 50000]]);
  ver('Riki: dos cuentas seguidas, 30 + 20 mil', desc(R.res()['MOV-1']) === '30000→0102…2233 + 20000→0102…8877', desc(R.res()['MOV-1']));
  const W = cargar([[-2, 'cl', FOTO, true], [-2, 'cl', '0102 04141112233 11222333'], [-2, 'cl', '30.000 pesos aesta'],
                    [-2, 'cl', '14555666\n04249998877\n0102'], [-2, 'cl', '20.000 pesos a esta']], [['MOV-1', -2, 50000]]);
  ver('en el orden de WhatsApp (monto después de cada cuenta) da lo mismo', desc(W.res()['MOV-1']) === '30000→0102…2233 + 20000→0102…8877',
      desc(W.res()['MOV-1']));
  const { ctx } = R;
  ver('una cuenta con nombre abajo sigue siendo una', ctx.cuentasSeguidas_(['0102 04141112233 11222333', 'Rómulo Olivo']).length === 0 &&
      ctx.piezasDeMensaje_('Rómulo Olivo\n0134-04249998877\nCI : 14555666').filter(p => p.k === 'A').length === 1);
  ver('dos seguidas con nombre al final: el nombre va con la segunda',
      ctx.cuentasSeguidas_(['0102 04141112233 11222333', '0134 04249998877 14555666', 'Rómulo Olivo']).map(c => c.titular).join('|') === '|Rómulo Olivo');
}
{ // El Panita: monto después de la cuenta y "lo demás"
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', A], [-19, 'cl', 'A este pago móvil vas a pasar 9 mil bro'], [-18, 'cl', B],
                    [-18, 'cl', 'Lo demás a este último']], [['MOV-1', -20, 50000]]);
  ver('El Panita: 9 mil + lo demás', desc(R.res()['MOV-1']) === '9000→0102…2233 + 41000→0134…8877', desc(R.res()['MOV-1']));
}
{ // Silvany: en dólares → en proporción
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'vos', 'Confírmame a qué cuenta'], [-18, 'cl', A], [-18, 'cl', 'A esa puedes pasar 20$'],
                    [-17, 'cl', B], [-17, 'cl', 'Y a esta los 10$']], [['MOV-1', -20, 90000]]);
  ver('Silvany: 20$ y 10$ → 2/3 y 1/3 del total', desc(R.res()['MOV-1']) === '60000→0102…2233 + 30000→0134…8877', desc(R.res()['MOV-1']));
}
{ // mitad y mitad
  const R = cargar([[-25, 'cl', '¿Puedes pasar mitad y mitad a dos cuentas diferentes?'], [-20, 'cl', FOTO, true], [-19, 'cl', A + '\n\n' + B]],
                   [['MOV-1', -20, 100000]]);
  const R2 = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', 'mitad y mitad'], [-19, 'cl', A], [-18, 'cl', B]], [['MOV-1', -20, 100000]]);
  ver('"mitad y mitad" después de la foto', desc(R2.res()['MOV-1']) === '50000→0102…2233 + 50000→0134…8877', desc(R2.res()['MOV-1']));
  ver('"mitad" antes de la foto: dos cuentas sin montos = en duda', R.res()['MOV-1'].tipo === 'dudosa', desc(R.res()['MOV-1']));
}
{ // Nathaly: dos cuentas, ningún monto → en duda, la tarjeta avisa
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', 'A esa cuenta'], [-19, 'cl', A], [-18, 'cl', B]], [['MOV-1', -20, 30000]]);
  R.ctx.revisarOperacionesDe_(TEL);
  const t = R.tarjetas().slice(-1)[0];
  ver('dos cuentas sin montos: tarjeta normal con aviso', t && !/÷/.test(t.title) && /Mandó 2 cuentas sin montos: PM Venezuela …2233 \/ PM Banesco …8877/.test(t.message),
      t && t.message);
}
{ // montos que no cierran
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', 'Son 50 mil para ' + A + '\nSon 80 mil para ' + B]], [['MOV-1', -20, 150000]]);
  ver('no cierran: lo dice', R.res()['MOV-1'].tipo === 'error' && /50\.000 \+ 80\.000 y el comprobante es de 150\.000/.test(R.res()['MOV-1'].error),
      desc(R.res()['MOV-1']));
}
{ // ✖ No dividir y pegar en la página
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', '60.000 a esta\n' + A + '\n40.000 a esta\n' + B]], [['MOV-1', -20, 100000]]);
  R.ctx.revisarOperacionesDe_(TEL);
  R.ctx.quitarRepartoWeb('clave123', 'MOV-1');
  R.agregar(-5, 'cl', 'gracias');
  ver('✖ No dividir: no se vuelve a dividir solo', R.ctx.revisarOperacionesDe_(TEL) === 0 && R.ctx.repartoDe_('MOV-1') === null);
  const P = cargar([[-20, 'cl', FOTO, true]], [['MOV-1', -20, 150000]]);
  const x = P.ctx.elegirCuentaWeb('clave123', 'MOV-1', '', 'Son 50 mil para este\n' + A + '\nSon 100 para este\n' + B, '');
  ver('pegar el reparto en la página divide', x.ok && /Dividido en 2/.test(x.msg) && P.ctx.repartoDe_('MOV-1').partes.map(p => p.ars).join() === '50000,100000', x.msg);
  ver('y no lo pisa el cálculo', P.ctx.revisarOperacionesDe_(TEL) === 0 && P.ctx.repartoDe_('MOV-1').partes.length === 2);
}
{ // 15/12: dos transferencias, "120 usdt a mi cuenta / Y el resto a mi viejo / <nombre> por favor", sin
  // mandar los datos: las dos cuentas están en tu AGENDA de Registro Bexo (mismo grupo) y la suya en la del bot
  const CLI = 'Bexo Pedro Pérez Lara', SUYA = '01050011220011223344', PAPA = '01050055660055667788';
  const filasJohn = [['tito', SUYA + ' Pedro lara 12345678 '], ['tito', PAPA + ' ramon lara 4567890 '],
                     ['otro', '01020099880000112233 Ramón Ernesto Gil 9988776'], ['luis', '01340000111122223333 lara gomez 7654321']];
  const conv = [[-200, 'cl', 'Hola\nMe pasas la tasa necesito enviar 180 usd'], [-190, 'vos', '345.900 pesos a tasa USDT'],
                [-120, 'cl', 'Usdt'], [-20, 'cl', FOTO + '\n' + FOTO + '\n120 usdt a mi cuenta\nY el resto a mi viejo\nRamón Ernesto por favor', true]];
  const comps = [['MOV-1', -21, 175000], ['MOV-2', -20.5, 175000]];
  const R = cargar(conv, comps, CLI);
  R.agenda.push({ clave: 'TR:' + SUYA, tipo: 'TRANSF', banco: '0105', numero: SUYA, cedula: 'V12345678', titular: '', clientes: [CLI], veces: 3 });
  R.ctx.agendaJohn_ = () => R.ctx.cuentasAgendaJohn_(filasJohn);
  const j = R.ctx.cuentasAgendaJohn_(filasJohn);
  ver('tu AGENDA: cuenta, cédula y nombre de "cuenta nombre cédula"', j.length === 4 && j[1].cuenta.numero === PAPA &&
      j[1].cuenta.cedula === 'V4567890' && j[1].cuenta.titular === 'Ramon Lara' && j[1].grupo === 'tito', JSON.stringify(j[1]));
  ver('"120 usdt a mi cuenta" y "el resto a mi viejo" + el nombre abajo',
      JSON.stringify(R.ctx.piezasDeMensaje_('120 usdt a mi cuenta\nY el resto a mi viejo\nRamón Ernesto por favor')) ===
      '[{"k":"M","valor":120,"unidad":"usdt","resto":false},{"k":"R","ref":{"propia":true}},{"k":"M","resto":true},' +
      '{"k":"R","ref":{"quien":"viejo","nombre":["ramon","ernesto"]}}]',
      JSON.stringify(R.ctx.piezasDeMensaje_('120 usdt a mi cuenta\nY el resto a mi viejo\nRamón Ernesto por favor')));
  const r = R.res();
  // una operación de 350.000 (2 × 175.000) y 2 transferencias en Bs, no 3: 120 USDT × 1100 Bs (tu USDT VES) =
  // 132.000 Bs = 233.628 pesos a tu tasa 0,565 para él; el resto (116.372 pesos = 65.750 Bs) al papá (Ramón Lara:
  // mismo grupo, su nombre y el apellido del cliente). La primera tarjeta lleva todo; la segunda va con ella.
  ver('la primera lleva la operación entera: 2 pagos', desc(r['MOV-1']) === '233628→0105…3344 + 116372→0105…7788' &&
      JSON.stringify(r['MOV-1'].junto) === '["MOV-2"]', desc(r['MOV-1']));
  ver('la segunda va junto con la primera', r['MOV-2'].tipo === 'junto' && r['MOV-2'].con === 'MOV-1', JSON.stringify(r['MOV-2']));
  const rp = R.ctx.repartoDe_('MOV-1');
  ver('120 USDT × tu tasa USDT para él y el resto al papá (cada pago arriba a la centena)',
      rp.partes[0].bs === 132000 && rp.partes[1].bs === 65800 && rp.partes[0].bs + rp.partes[1].bs === 197800,
      rp.partes.map(p => p.bs).join(' + '));
  R.ctx.revisarOperacionesDe_(TEL);
  const t = R.tarjetas().filter(x => /÷ 2/.test(x.title)).slice(-1)[0];
  ver('tarjeta de la operación: 350.000 ARS, 🏦 Transf 1 y 🏦 Transf 2', t && /350\.000 ARS \(2 comprobantes\) ÷ 2 → 197\.800 Bs/.test(t.title) &&
      JSON.stringify(t.actions.map(a => a.label)) === '["🏦 Transf 1","🏦 Transf 2","💬 Ok fino"]' &&
      /1\) 233\.628 ARS = 132\.000 Bs/.test(t.message) && /2\) 116\.372 ARS = 65\.800 Bs/.test(t.message), t && (t.title + '\n' + t.message));
  const tj = R.cuerpos().filter(c => /va con la de/.test(c.title || '')).slice(-1)[0];
  ver('tarjeta de la segunda: "va con la de …", sin pagar nada', tj && /175\.000 ARS · va con la de/.test(tj.title) &&
      JSON.stringify(tj.actions.map(a => a.label)) === '["💬 Ok fino"]', tj && JSON.stringify(tj));
  ver('la segunda no se paga sola por Mercantil', R.ctx.pagoMovilDe_('MOV-2').error === 'Va junto con la de 10:36: pagala desde esa tarjeta');
  ver('la cuenta del papá queda en la Agenda del bot, con su nombre', R.agenda.some(c => c.numero === PAPA && c.titular === 'Ramon Lara' && c.clientes.indexOf(CLI) !== -1));
  const d = R.ctx.datosPagoMovil_({ pagoMovil: 'MOV-1#2', token: 'tok' });
  ver('Transf 2 → Mercantil con cuenta, cédula y titular del papá', d.ok && d.tipo === 'TRANSF' && d.cuenta === PAPA && d.cedula === '4567890' &&
      d.titular === 'Ramon Lara' && d.monto === 65800, JSON.stringify(d));
  ver('página de la segunda: es la misma operación', /misma operación que la de 10:36/.test(R.ctx.htmlReparto_('MOV-2')));
  const c = R.ctx.confirmarPreOrdenWeb('clave123', 'MOV-1', 175000, '', '');
  ver('Confirmar la primera confirma las dos', /Confirmada \(con 1 comprobante más/.test(c.msg) && R.celdas['3,31'] === 'Junto con MOV-1' &&
      R.celdas['3,' + R.ctx.C.ESTADO] === R.ctx.E_CONT, c.msg + ' / ' + R.celdas['3,31']);
}
{ // sin cotización en la charla: los USDT van a la tasa de ahora (1100 Bs / 0,565 = 1.946,9 pesos por dólar)
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', '20 usdt a esta\n' + A + '\nY el resto a esta\n' + B]], [['MOV-1', -20, 100000]]);
  ver('20 USDT a la tasa de ahora y el resto', desc(R.res()['MOV-1']) === '38938→0102…2233 + 61062→0134…8877', desc(R.res()['MOV-1']));
}
{ // el pariente no está en ninguna agenda: lo dice; cuando manda los datos, es esa
  const CLI = 'Bexo Pedro Pérez Lara', SUYA = '01050011220011223344';
  const R = cargar([[-20, 'cl', FOTO, true], [-19, 'cl', '50 mil a mi cuenta\nY el resto a mi hermana Lucía']], [['MOV-1', -20, 80000]], CLI);
  R.agenda.push({ clave: 'TR:' + SUYA, tipo: 'TRANSF', banco: '0105', numero: SUYA, cedula: 'V12345678', titular: '', clientes: [CLI], veces: 1 });
  ver('no está: "no tengo la cuenta de su hermana Lucia"', R.res()['MOV-1'].tipo === 'error' &&
      /no tengo la cuenta de su hermana Lucia en la Agenda: pedile los datos/.test(R.res()['MOV-1'].error), desc(R.res()['MOV-1']));
  R.ctx.revisarOperacionesDe_(TEL);
  ver('la tarjeta lo avisa', /No pude dividir: no tengo la cuenta de su hermana Lucia/.test((R.tarjetas().slice(-1)[0] || {}).message || ''));
  R.agregar(-5, 'cl', B);
  ver('manda los datos: 50 mil a la suya y 30 mil a esa', desc(R.res()['MOV-1']) === '50000→0105…3344 + 30000→0134…8877', desc(R.res()['MOV-1']));
}
{ // "a mi cuenta" solo: su cuenta (8/12: "A mi cuenta" + la foto)
  const CLI = 'Bexo Pedro Pérez Lara', SUYA = '01050011220011223344';
  const R = cargar([[-20, 'cl', 'A mi cuenta\n' + FOTO + '\nPor favor', true]], [['MOV-1', -20, 30000]], CLI);
  R.agenda.push({ clave: 'TR:' + SUYA, tipo: 'TRANSF', banco: '0105', numero: SUYA, cedula: 'V12345678', titular: '', clientes: [CLI], veces: 1 });
  ver('"A mi cuenta": la suya', desc(R.res()['MOV-1']) === 'una 0105…3344', desc(R.res()['MOV-1']));
  const { ctx } = R;
  ver('"a esta", "a esa cuenta" y "mi viejo me dijo" no nombran cuentas', ctx.referenciaDe_('20.000 a esta') === null &&
      ctx.referenciaDe_('A esa cuenta') === null && ctx.referenciaDe_('mi viejo me dijo que te pase') === null);
  ver('un nombre suelto de otro cliente no alcanza', ctx.buscarReferencia_({ quien: 'tio', nombre: ['ramon'] }, CLI, [],
      ctx.cuentasAgendaJohn_([['otro', '01020099880000112233 Ramón Gil 9988776']])) === null);
}
{ // 21/12: "por favor transferir a Rosa Méndez" (foto + texto), sin datos: la cuenta con ese nombre en tu AGENDA,
  // aunque el cliente tenga otras suyas en la del bot. Otra "Mendez" de otro cliente no confunde (falta el nombre).
  const CLI = 'Bexo Pedro Gil', SUYA = '01020011220011223344', ROSA = '01050055660055669999';
  const filasJohn = [['pedro', ROSA + ' rosa Mendez 12345670'], ['otro', '01340099880000112233 Ana Mendez 9988776']];
  const R = cargar([[-20, 'cl', 'Buen día Amigo, por favor transferir a Rosa Méndez', true]], [['MOV-1', -20, 200000]], CLI);
  R.agenda.push({ clave: 'TR:' + SUYA, tipo: 'TRANSF', banco: '0102', numero: SUYA, cedula: 'V22334455', titular: '', clientes: [CLI], veces: 2 });
  R.ctx.agendaJohn_ = () => R.ctx.cuentasAgendaJohn_(filasJohn);
  ver('"transferir a Rosa Méndez": la de Rosa (no la de siempre)', desc(R.res()['MOV-1']) === 'una 0105…9999' &&
      R.res()['MOV-1'].cuenta.titular === 'Rosa Mendez', desc(R.res()['MOV-1']));
  const { ctx } = R;
  ver('"manda a Venezuela", "transferir a esta cuenta" y "te paso a tu cuenta" no nombran a nadie',
      ctx.referenciaDe_('manda a Venezuela') === null && ctx.referenciaDe_('transferir a esta cuenta') === null &&
      ctx.referenciaDe_('te paso a tu cuenta') === null);
  R.ctx.agendaJohn_ = () => [];
  ver('si no está: avisa que falta la cuenta de Rosa Mendez (no marca la de siempre callado)', R.res()['MOV-1'].tipo === 'error' &&
      /no tengo la cuenta de Rosa Mendez en la Agenda/.test(R.res()['MOV-1'].error), desc(R.res()['MOV-1']));
}
{ // los montos: lo que no es monto
  const { ctx } = cargar([], []);
  ver('Bs siempre arriba a la centena: 11.984 → 12.000, 11.384 → 11.400, 11.400 queda', ctx.bsAEnviar_(21400, 0.56) === 12000 &&
      ctx.bsAEnviar_(20328.57, 0.56) === 11400 && ctx.bsAEnviar_(20000, 0.57) === 11400 && ctx.bsAEnviar_(0, 0.56) === 0,
      [ctx.bsAEnviar_(21400, 0.56), ctx.bsAEnviar_(20328.57, 0.56), ctx.bsAEnviar_(20000, 0.57)].join());
  ver('teléfono, cédula y banco no son montos', ctx.montoDeLinea_(A) === null && ctx.montoDeLinea_('0102') === null);
  ver('montos y unidades', JSON.stringify([ctx.montoDeLinea_('Son 100 pesos'), ctx.montoDeLinea_('16mil para esa'), ctx.montoDeLinea_('A esa puedes pasar 20$'),
      ctx.montoDeLinea_('Es 7881 bss'), ctx.montoDeLinea_('Lo demás a este último')]) ===
      '[{"valor":100,"unidad":"ars"},{"valor":16000,"unidad":"ars"},{"valor":20,"unidad":"usd"},{"valor":7881,"unidad":"bs"},{"resto":true}]');
}
{ // 23/12: una transferencia para 4 personas, por nombre y con su monto ("para Ana Gil , 50 Rosa Mendez 50, …"),
  // sin datos: cada una de tu AGENDA. Rosa tiene 3 cuentas (misma cédula): la última. Lucía está solo con su nombre,
  // en el grupo del cliente ("pedro"). Carla, como Pago Móvil.
  const CLI = 'Bexo Pedro Gil';
  const R1 = '01340000000000001111', R2 = '01020000000000002222', R3 = '01050000000000003333', AG = '01020000000000004444', LU = '01050000000000005555';
  const filasJohn = [['', AG + ' Ana Gil 30000001'], ['pedro', R1 + ' ROSA MENDEZ 30000002'], ['pedro', R2 + ' ROSA MENDEZ 30000002'],
                     ['pedro', 'carla diaz 0102 04120000001 30000004'], ['pedro', R3 + ' rosa mendez 30000002'], ['pedro', LU + ' lucia 30000003'],
                     ['otro', '01340000000000009999 Lucia Perez 30000009']];
  const MSJ = 'Buen día Amigo por favor para Ana Gil , 50 Rosa Mendez 50, Lucia Gil 50, Carla Diaz 25';
  const R = cargar([[-20, 'cl', MSJ, true]], [['MOV-1', -20, 175000]], CLI);
  R.ctx.agendaJohn_ = () => R.ctx.cuentasAgendaJohn_(filasJohn);
  ver('4 personas por nombre: 50 + 50 + 50 + 25 mil, cada una con su cuenta', desc(R.res()['MOV-1']) ===
      '50000→0102…4444 + 50000→0105…3333 + 50000→0105…5555 + 25000→0102…0001', desc(R.res()['MOV-1']));
  ver('la que está solo como "lucia" lleva el nombre que dijo el cliente (Lucia Gil)',
      R.res()['MOV-1'].partes[2].cuenta.titular === 'Lucia Gil', R.res()['MOV-1'].partes[2].cuenta.titular);
  const { ctx } = R;
  const nom = p => p.filter(x => x.k === 'R').map(x => x.ref.nombre.join(' ')).join(' | ');
  ver('el saludo no entra en el primer nombre', nom(ctx.piezasDeMensaje_(MSJ)) === 'ana gil | rosa mendez | lucia gil | carla diaz',
      nom(ctx.piezasDeMensaje_(MSJ)));
  ver('también con el monto antes: "50 mil Ana Gil, 25 mil Carla Diaz"',
      nom(ctx.piezasDeMensaje_('50 mil Ana Gil, 25 mil Carla Diaz')) === 'ana gil | carla diaz');
  ver('un solo monto o mensajes con datos no son una lista', ctx.listaNombresMontos_('Hola voy a mandar 70 mil pesos para jhonnito') === null &&
      ctx.listaNombresMontos_('Son 50 mil para Ana\n0102 04141112233 11222333') === null &&
      ctx.listaNombresMontos_('Tendrás para enviar 40$ a 1000bs?') === null);
  const R2b = cargar([[-20, 'cl', 'para Ana Gil 50, Marta Ruiz 25', true]], [['MOV-2', -20, 75000]], CLI);
  R2b.ctx.agendaJohn_ = () => R2b.ctx.cuentasAgendaJohn_(filasJohn);
  ver('si falta una persona en la Agenda, lo avisa (no reparte a medias)', R2b.res()['MOV-2'].tipo === 'error' &&
      /Marta Ruiz/.test(R2b.res()['MOV-2'].error), desc(R2b.res()['MOV-2']));
}
{ // 23/12: el capture con los datos no bajó, le pediste el nombre y mandó
  // "nombre  cédula" sin cuenta. La cuenta con esa cédula está en tu AGENDA, en el grupo con el nombre del cliente.
  const CLI = 'Bexo Pedro Gil Luna', SUYA = '01050000000000006666';
  const filasJohn = [['pedro', '01020000000000007777 Jose Perez 19000001'], ['pedro gil', SUYA + '  ana gil 15000002 '],
                     ['otro', '01340000000000008888 Ana Gil Ruiz 18000003']];
  const conv = [[-30, 'cl', FOTO + '\nA nombre  de esta persona', true],
                [-20, 'vos', 'No me descarga el capture, dime el nombre o pásame los datos de vuelta'],
                [-18, 'cl', 'Ana del valle Gil Luna  15000002']];
  const R = cargar(conv, [['MOV-1', -30, 100000]], CLI);
  R.ctx.agendaJohn_ = () => R.ctx.cuentasAgendaJohn_(filasJohn);
  const { ctx } = R;
  const ref = ctx.referenciaDe_('Ana del valle Gil Luna  15000002');
  ver('"nombre  cédula" solo: es la persona a la que va', ref && ref.cedula === 'V15000002' && ref.texto === 'Ana Del Valle Gil Luna',
      JSON.stringify(ref));
  ver('también con la cédula antes y "CI"', (ctx.referenciaDe_('CI 15.000.002 Ana Gil') || {}).cedula === 'V15000002');
  ver('"a nombre de esta persona", un monto o un nombre solo no son eso', ctx.referenciaDe_('A nombre  de esta persona') === null &&
      ctx.conCedula_('Son 150000 pesos') === null && ctx.conCedula_('Ana 15000002') === null && ctx.conCedula_('Ana Gil') === null);
  const x = R.res()['MOV-1'];
  ver('la cuenta con esa cédula, con el nombre entero que dijo', desc(x) === 'una 0105…6666' &&
      x.cuenta.titular === 'Ana Del Valle Gil Luna', desc(x) + ' ' + (x && x.cuenta && x.cuenta.titular));
  ver('si en tu AGENDA está la cédula, gana aunque haya otra Ana Gil', ctx.buscarReferencia_({ quien: 'nombre', nombre: ['ana', 'gil'], cedula: 'V15000002' },
      CLI, [], ctx.cuentasAgendaJohn_(filasJohn)).numero === SUYA);
  // la página: las de su grupo en tu AGENDA aparecen aunque el bot no tenga ninguna suya
  const dj = ctx.cuentasAgendaDelCliente_(CLI, [], ctx.cuentasAgendaJohn_(filasJohn));
  ver('página: las de sus grupos de tu AGENDA ("pedro gil" y "pedro"), no las de otro', dj.map(c => c.numero.slice(-4)).join() === '6666,7777' &&
      dj[0].deAgendaJohn === 'pedro gil', dj.map(c => c.numero.slice(-4) + ' ' + c.deAgendaJohn).join());
  ver('página: sin repetir las que ya están en la Agenda del bot', ctx.cuentasAgendaDelCliente_(CLI, [{ numero: SUYA }],
      ctx.cuentasAgendaJohn_(filasJohn)).map(c => c.numero.slice(-4)).join() === '7777');
  const html = ctx.htmlCuentasPend_(CLI, 'MOV-1');
  ver('página: la de tu AGENDA se ve como las demás (agendada, con "eliminar")', !/de tu AGENDA/.test(html) &&
      /✅ agendada/.test(html) && /class="del" data-c="TR:01020000000000007777"/.test(html), html.slice(0, 300));
  const el = ctx.eliminarCuentaWeb('clave123', 'MOV-1', 'TR:01020000000000007777');
  ver('"eliminar" una de tu AGENDA: deja de salir para este cliente (tu planilla no se toca)', el.ok &&
      el.html.indexOf('7777') === -1 && el.html.indexOf('6666') !== -1, el.msg);
  const e = ctx.elegirCuentaWeb('clave123', 'MOV-1', 'TR:' + SUYA, '', '');
  ver('"Usar esta" con una de tu AGENDA: queda elegida y pasa a la Agenda del bot', e.ok && R.props['CTA_ELEGIDA_MOV-1'] === 'TR:' + SUYA &&
      R.agenda.some(c => c.numero === SUYA && c.clientes.indexOf(CLI) !== -1), e.msg);
}
console.log(bien + ' de ' + n + ' bien');
