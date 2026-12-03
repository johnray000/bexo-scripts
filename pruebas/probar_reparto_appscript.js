// Prueba sin Google el reparto: un comprobante para dos pagos móviles (24_Reparto.gs). Datos inventados.
//   node pruebas/probar_reparto_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
function ver(nombre, ok, detalle) { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (detalle ? ' · ' + detalle : '')); }

// El mensaje de Alida (03/12) con datos inventados: "100 pesos" son 100 mil (el comprobante es de 150 mil)
const ALIDA = 'Son 50 mil pesos para este pago móvil \n\nProvincial: 0108\nTeléfono: 04141112233\nCI: 11222333\n' +
              'Son 100 pesos para este pago móvil:\n\n0102\n04249998877\n14555666';

function cargar(opc) {
  opc = opc || {};
  const props = { NTFY_TOPIC: 'bexo-prueba', P2P_CLAVE: 'clave123', WEBAPP_URL: 'https://script.google.com/macros/s/X/exec', ORDENES_TOKEN: 'tok' };
  const cache = {}, pedidos = [], agenda = [], celdas = {};
  const ctx = { console, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
    Utilities: { formatDate: () => '10:36' },
    PropertiesService: { getScriptProperties: () => ({ getProperties: () => props, getProperty: k => props[k] || null,
                                                       setProperty: (k, v) => { props[k] = v; }, deleteProperty: k => { delete props[k]; } }) },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    CacheService: { getScriptCache: () => ({ get: k => cache[k] || null, put: (k, v) => { cache[k] = v; } }) },
    UrlFetchApp: { fetch: (url, o) => { pedidos.push({ url, o }); return { getResponseCode: () => 200, getContentText: () => '' }; } },
    SpreadsheetApp: { flush: () => {} },
    ContentService: { MimeType: { JSON: 'j' }, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) },
    logError_: (a, b) => console.log('logError_', a, b) };
  vm.createContext(ctx);
  for (const f of ['0_Config', '4_LeerComprobantes', '9_P2P', '10_AgendaCuentas', '11_PreOrden', '21_Ntfy', '23_IntakeVivo', '24_Reparto'])
    vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
  const FechaGs = vm.runInContext('Date', ctx);
  ctx.tasaNetaActual_ = () => 0.59;
  ctx.leerAgenda_ = () => agenda.map(c => Object.assign({}, c));
  ctx.guardarCuenta_ = (cli, p, cuando) => {
    let c = agenda.filter(x => x.clave === p.clave)[0];
    if (!c) { c = Object.assign({ clientes: [], veces: 0 }, p); agenda.push(c); }
    if (c.clientes.indexOf(cli) === -1) c.clientes.push(cli);
    if (cuando === 'uso') c.veces++; else { c.msj = new FechaGs(); c.de = cli; }
    return Object.assign({}, c);
  };
  // Movimientos: el comprobante de Alida (LEIDO, 150.000 ARS)
  const fila = [];
  fila[ctx.C.ESTADO - 1] = opc.estado || ctx.E_LEID; fila[ctx.C.RECIBIDO - 1] = new FechaGs(Date.now() - 2 * 60000);
  fila[ctx.C.NOMBRE - 1] = 'Bexo Alida'; fila[ctx.C.MONTO - 1] = 150000; fila[ctx.C.MONEDA - 1] = 'ARS';
  fila[ctx.C.ID - 1] = 'MOV-A'; fila[ctx.C.INSTITUCION - 1] = 'BNA+'; fila[ctx.C.DRIVE_ID - 1] = 'D1';
  const hoja = { getDataRange: () => ({ getValues: () => opc.sinComprobante ? [[]] : [[], fila] }),
                 getRange: (r, c) => ({ setValue: v => { celdas[r + ',' + c] = v; } }) };
  ctx.hojaMovimientos_ = () => hoja;
  ctx.filaPorId_ = (sh, i) => i === 'MOV-A' ? { fila: 2, datos: fila } : null;
  ctx.colOrden_ = () => 30; ctx.colEncabezado_ = () => 31;
  const cuerpos = () => pedidos.map(p => JSON.parse(p.o.payload));
  return { ctx, props, cuerpos, agenda, celdas, cmds: () => cuerpos().filter(c => /-cmd$/.test(c.topic)).map(c => c.message),
           tarjetas: () => cuerpos().filter(c => /ARS/.test(c.title || '') && c.tags[0] === 'moneybag') };
}

{ // el lector
  const { ctx } = cargar();
  const p = ctx.leerReparto_(ALIDA), a = ctx.ajustarReparto_(p, 150000);
  ver('Alida: dos pagos móviles, 50 mil y "100 pesos" = 100 mil', JSON.stringify(a.partes.map(x => [x.ars, x.cuenta.banco, x.cuenta.numero])) ===
      '[[50000,"0108","04141112233"],[100000,"0102","04249998877"]]', JSON.stringify(a));
  const g = ctx.leerReparto_('16mil para esa cuenta mi brother\nCi: 11222333\nTelf: 04141112233\nBanco: Provincial 0108\n\n' +
                             'Los otros 80 mil para esta cuenta\nRómulo\n0134-04249998877\nCI : 14555666\nPago móvil');
  ver('Gustavo (historial): 16 mil + 80 mil', JSON.stringify(ctx.ajustarReparto_(g, 96000).partes.map(x => [x.ars, x.cuenta.banco])) ===
      '[[16000,"0108"],[80000,"0134"]]');
  const r = ctx.leerReparto_('60.000 a esta\n0102 04141112233 11222333\n20.000 a esta\n0102 04249998877 14555666\n20.000 a esta\n0134 04161234567 9876543');
  ver('Riki (historial): tres pagos', JSON.stringify(ctx.ajustarReparto_(r, 100000).partes.map(x => x.ars)) === '[60000,20000,20000]');
  const m = ctx.leerReparto_('Puedes pasar mitad y mitad a dos cuentas diferentes?\n\n0102 04141112233 11222333\n\n0134 04249998877 14555666');
  ver('mitad y mitad', JSON.stringify(ctx.ajustarReparto_(m, 100001).partes.map(x => x.ars)) === '[50001,50000]');
  const e = ctx.leerReparto_('30.000 para Maria 0102 04141112233 11222333\nel resto para 0105 04161234567 9876543');
  ver('"el resto": se lleva lo que falta', JSON.stringify(ctx.ajustarReparto_(e, 100000).partes.map(x => x.ars)) === '[30000,70000]');
  ver('montos que no cierran: error claro', /suman 50.000 \+ 80.000 y el comprobante es de 150.000/.test(
      ctx.ajustarReparto_(ctx.leerReparto_('Son 50 mil para 0102 04141112233 11222333\nSon 80 mil para 0134 04249998877 14555666'), 150000).error));
  ver('una sola cuenta: no reparte', ctx.leerReparto_('Te mando 50 mil\n0102 04141112233 11222333') === null);
  ver('cambia de cuenta ("mejor a esta"): no reparte',
      ctx.leerReparto_('Te mando 50 mil\n\n0102 04141112233 11222333\n\nmejor a esta\n0134 04249998877 14555666') === null);
  ver('teléfonos, cédulas y bancos no son montos', ctx.montoDeLinea_('0102 04141112233 11222333') === null &&
      ctx.montoDeLinea_('Son 100 pesos para este pago móvil:') === 100 && ctx.montoDeLinea_('Son 50 mil pesos') === 50000);
}
{ // llega el mensaje con el comprobante ya leído: la tarjeta sale de nuevo, dividida
  const R = cargar();
  R.ctx.anotarReparto_('Bexo Alida', 'Necesito enviar 150 mil pesos a Venezuela\nEs para enviar a dos personas');
  ver('el primer mensaje (total y "dos personas") solo se junta', R.tarjetas().length === 0 && /dos personas/.test(R.props['REPARTO_TXT_Bexo Alida']));
  R.ctx.anotarReparto_('Bexo Alida', ALIDA);
  const t = R.tarjetas();
  ver('tarjeta dividida', t.length === 1 && t[0].title === 'Alida · 150.000 ARS ÷ 2 → 88.500 Bs', t[0] && t[0].title);
  ver('una línea por pago', t[0] && /1\) 50\.000 ARS = 29\.500 Bs → PM Provincial …2233/.test(t[0].message) &&
      /2\) 100\.000 ARS = 59\.000 Bs → PM Venezuela …8877/.test(t[0].message), t[0] && t[0].message);
  ver('botones: 📲 Pago 1, 📲 Pago 2 y Ok fino', t[0] && JSON.stringify(t[0].actions.map(a => a.label)) === '["📲 Pago 1","📲 Pago 2","💬 Ok fino"]' &&
      /p2p=pm&id=MOV-A&parte=2&k=clave123/.test(t[0].actions[1].url) && /p2p=pre&mov=MOV-A/.test(t[0].click));
  ver('sin datos completos del cliente en ntfy', !/04141112233|04249998877|11222333|14555666/.test(JSON.stringify(R.cuerpos())));
  ver('las dos cuentas quedan en la Agenda de Alida', R.agenda.length === 2 && R.agenda.every(c => c.clientes[0] === 'Bexo Alida'));
  R.ctx.anotarReparto_('Bexo Alida', 'Gracias 0102 04249998877 14555666');
  ver('un mensaje más que no cambia el reparto: no reenvía la tarjeta', R.tarjetas().length === 1);

  ver('📲 Pago 2: le manda al teléfono "mercantil MOV-A#2"', R.ctx.pagarPmDesdeNtfy_('MOV-A', '2') === 'ok' &&
      R.cmds().join() === 'mercantil MOV-A#2', R.cmds().join());
  const av = R.cuerpos().filter(c => /^Mercantil/.test(c.title || ''))[0];
  ver('aviso: pago 2 de 2 con sus Bs', av && av.title === 'Mercantil pago 2 de 2 · Alida · 59.000 Bs', av && av.title);
  ver('Pago 1 y Pago 2 tienen bloqueos separados', R.ctx.pagarPmDesdeNtfy_('MOV-A', '1') === 'ok' &&
      R.ctx.pagarPmDesdeNtfy_('MOV-A', '2') === 'ya estaba');
  const d = R.ctx.datosPagoMovil_({ pagoMovil: 'MOV-A#2', token: 'tok' });
  ver('datos del pago 2 para el teléfono', d.ok && d.telefono === '04249998877' && d.cedula === '14555666' && d.banco === '0102' &&
      d.monto === 59000 && d.partes === 2 && /p2p=fin&id=MOV-A&/.test(d.fin), JSON.stringify(d));
  const d1 = R.ctx.datosPagoMovil_({ pagoMovil: 'MOV-A#1', token: 'tok' });
  ver('datos del pago 1', d1.telefono === '04141112233' && d1.banco === '0108' && d1.monto === 29500, JSON.stringify(d1));
  ver('pago 3 (no existe): error', /No encontré el pago 3/.test(R.ctx.datosPagoMovil_({ pagoMovil: 'MOV-A#3', token: 'tok' }).error));

  const html = R.ctx.htmlReparto_('MOV-A', 'Bexo Alida', 150000);
  ver('página: bloque dividido con botones por pago', /DIVIDIDO EN 2 PAGOS/.test(html) && /parte\(this,1,'mercantil'\)/.test(html) &&
      /parte\(this,2,'binance'\)/.test(html) && /No dividir/.test(html));

  R.ctx.confirmarPreOrdenWeb('clave123', 'MOV-A', 150000, '', '');
  const destino = R.celdas['2,31'];
  ver('FIN/Confirmar: Destino con las dos cuentas', /^50\.000 ARS → .*0108.* \| 100\.000 ARS → .*0102/.test(destino), destino);
  ver('cada cuenta suma un uso y se borra el reparto', R.agenda.every(c => c.veces === 1) && !R.props['REPARTO_MOV-A'] &&
      !R.props['REPARTO_TXT_Bexo Alida']);
}
{ // primero el mensaje y después el comprobante: la tarjeta sale dividida de entrada
  const R = cargar({ sinComprobante: true });
  R.ctx.anotarReparto_('Bexo Alida', ALIDA);
  ver('sin comprobante todavía: no manda tarjeta', R.tarjetas().length === 0);
  R.ctx.avisarComprobanteNtfy_({ id: 'MOV-A', nombre: 'Bexo Alida', monto: 150000, hora: '10:40' }, 0.59);
  ver('al llegar el comprobante: dividida', R.tarjetas().length === 1 && /÷ 2/.test(R.tarjetas()[0].title));
  R.ctx.quitarRepartoWeb('clave123', 'MOV-A');
  R.ctx.avisarComprobanteNtfy_({ id: 'MOV-A', nombre: 'Bexo Alida', monto: 150000, hora: '10:40' }, 0.59);
  ver('✖ No dividir: vuelve a la tarjeta de una sola cuenta', !/÷/.test(R.tarjetas()[1].title), R.tarjetas()[1].title);
}
{ // montos que no cierran: tarjeta normal con aviso
  const R = cargar();
  R.ctx.anotarReparto_('Bexo Alida', 'Son 50 mil para 0102 04141112233 11222333\nSon 80 mil para 0134 04249998877 14555666');
  const t = R.tarjetas()[0];
  ver('no cierra: tarjeta de una cuenta con el aviso', t && !/÷/.test(t.title) && /no pude dividir: Las partes suman 50\.000 \+ 80\.000/.test(t.message),
      t && t.message);
}
{ // el mensaje pegado en la página ("Otra cuenta: pegá los datos")
  const R = cargar();
  const x = R.ctx.elegirCuentaWeb('clave123', 'MOV-A', '', ALIDA, '');
  ver('pegar el mensaje con dos cuentas divide la operación', x.ok && /Dividido en 2 pagos/.test(x.msg) &&
      JSON.parse(R.props['REPARTO_MOV-A']).partes.map(p => p.ars).join() === '50000,100000', x.msg);
  const y = cargar().ctx.elegirCuentaWeb('clave123', 'MOV-A', '', 'Son 50 mil para 0102 04141112233 11222333\nSon 80 mil para 0134 04249998877 14555666', '');
  ver('pegado que no cierra: lo dice y no divide', !y.ok && /no pude dividir: Las partes suman/.test(y.msg), y.msg);
}
console.log(bien + ' de ' + n + ' bien');
