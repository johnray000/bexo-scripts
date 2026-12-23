// Prueba sin Google la tarjeta del comprobante y el botón "Armar en Binance":
//   node pruebas/probar_tarjeta_ntfy_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
function cargar() {
  const props = { NTFY_TOPIC: 'bexo-prueba', RELAY_URL: 'http://vps:8082', RELAY_TOKEN: 't', P2P_CLAVE: 'clave123', WEBAPP_URL: 'https://script.google.com/macros/s/X/exec' };
  const cache = {}, pedidos = [];
  const ctx = { console, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
    PropertiesService: { getScriptProperties: () => ({ getProperties: () => props, getProperty: k => props[k] || null,
                                                       setProperty: (k, v) => { props[k] = v; }, deleteProperty: k => { delete props[k]; } }) },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    CacheService: { getScriptCache: () => ({ get: k => cache[k] || null, put: (k, v) => { cache[k] = v; } }) },
    UrlFetchApp: { fetch: (url, o) => { pedidos.push({ url, o }); return { getResponseCode: () => 200, getContentText: () => '' }; } },
    logError_: (a, b) => console.log('logError_', a, b) };
  vm.createContext(ctx);
  ctx.propsBot_ = () => ctx.PropertiesService.getScriptProperties();   // 26_EstadoBot.gs: en las pruebas, el estado va a las mismas Propiedades falsas
  for (const f of ['0_Config', '4_LeerComprobantes', '9_P2P', '10_AgendaCuentas', '11_PreOrden', '21_Ntfy', '23_IntakeVivo', '24_Reparto'])
    vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
  ctx.textoChatCliente_ = () => '';
  ctx.operacionDe_ = () => null;          // 24_Reparto.gs (qué cuenta va con cada comprobante): probar_reparto_appscript.js
  // las fechas se crean dentro del contexto del Apps Script (si no, instanceof Date da false)
  const FechaGs = vm.runInContext('Date', ctx);
  ctx.leerAgenda_ = () => AGENDA.map(c => Object.assign({}, c, { msj: new FechaGs(c.msj.getTime()) }));
  return { ctx, pedidos, props };
}
const ahora = new Date();
// Agenda de prueba: Juan mandó recién un Pago Móvil Banesco; Ana tiene una transferencia Mercantil de siempre.
const AGENDA = [
  { clave: 'a', tipo: 'PM', banco: '0134', numero: '04141234567', cedula: 'V12345678', titular: 'Juan Perez', clientes: ['BEXO Juan Pérez'],
    veces: 1, msj: ahora, de: 'BEXO Juan Pérez' },
  { clave: 'b', tipo: 'TRANSF', banco: '0105', numero: '01050000000000009876', titular: 'Rosa Diaz', clientes: ['BEXO Ana'],
    veces: 3, msj: new Date(ahora - 30 * 864e5), de: 'BEXO Ana' }];
let bien = 0, n = 0;
function ver(nombre, ok, detalle) { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (detalle ? ' · ' + detalle : '')); }
{ // sin datos en la Agenda: el segundo botón pide la cuenta
  const { ctx, pedidos } = cargar();
  ctx.avisarComprobanteNtfy_({ id: 'MOV-88', nombre: 'BEXO Nadie', monto: 70000, hora: '12:00' }, 0.585);
  const c = JSON.parse(pedidos[0].o.payload);
  ver('sin cuenta: avisa y el botón es "Pedir cuenta"', /Sin datos de cuenta/.test(c.message) && c.actions[1].label === '💬 Pedir cuenta' &&
      /\?intake=cuenta&id=MOV-88/.test(c.actions[1].url), c.actions[1].label);
}
const L = 'https://c2c.binance.com/es-LA/adv?code=1295&monto=59000&pago=PagoMovil&alt=11,22';
{ // la tarjeta
  const { ctx, pedidos } = cargar();
  const ok = ctx.avisarComprobanteNtfy_({ id: 'MOV-77', nombre: 'BEXO Juan Pérez', monto: 100000, institucion: 'Mercado Pago',
    ref: '0123456789', confianza: 0.98, driveId: 'DRV1', hora: '14:32', telefono: '59899123456' }, 0.59);
  const c = JSON.parse(pedidos[0].o.payload), todo = JSON.stringify(c);
  ver('tarjeta enviada al tema, por el relay', ok && c.topic === 'bexo-prueba' && c.priority === 4 &&
      pedidos[0].url === 'http://vps:8082/ntfy?token=t', pedidos[0].url);
  ver('título: nombre sin BEXO y un solo emoji (la etiqueta)', c.title === 'Juan Pérez · 100.000 ARS → 59.000 Bs' &&
      JSON.stringify(c.tags) === '["moneybag"]', c.title);
  const largo = ctx.nombreTarjeta_('BEXO - María Fernanda Gutiérrez Rodríguez');
  ver('nombre largo: cortado con …', largo === 'María Fernanda Gutiér…' && largo.length <= 22, largo);
  ver('sin prefijo BEXO queda igual', ctx.nombreTarjeta_('bexo:Ana') === 'Ana' && ctx.nombreTarjeta_('Pedro') === 'Pedro');
  ver('detalle recortado', c.message === 'Mercado Pago · 14:32 · ref …6789 · lectura 98 %\n→ PM Banesco …4567 · mandó ahora',
      JSON.stringify(c.message));
  ver('sin datos de más', !/BEXO|0123456|59899/.test(todo));
  ver('Pago Móvil: botones cortos "✅ Binance" y "📲 PM Mercantil", uno al lado del otro, y Ok fino',
      JSON.stringify(c.actions.map(a => a.label)) === '["✅ Binance","📲 PM Mercantil","💬 Ok fino"]', c.actions.map(a => a.label));
  ver('botón Armar llama al Apps Script con id y clave', c.actions[0].action === 'http' && c.actions[0].method === 'GET' &&
      c.actions[0].url === 'https://script.google.com/macros/s/X/exec?p2p=armar&id=MOV-77&k=clave123', c.actions[0].url);
  ver('el botón Armar queda después de tocarlo (sirve para reintentar)', c.actions[0].clear === false);
  ver('botón Mercantil llama al Apps Script con id y clave', c.actions[1].action === 'http' && c.actions[1].method === 'GET' &&
      c.actions[1].url === 'https://script.google.com/macros/s/X/exec?p2p=pm&id=MOV-77&k=clave123', c.actions[1].url);
  ver('botón Ok fino llama al intake con el id', c.actions[2].action === 'http' &&
      c.actions[2].url === 'https://script.google.com/macros/s/X/exec?intake=okfino&id=MOV-77&k=clave123', c.actions[2].url);
  ver('tocar la notificación abre la página de la pre-orden (comprobante y cambiar cuenta)',
      c.click === 'https://script.google.com/macros/s/X/exec?p2p=pre&mov=MOV-77&k=clave123', c.click);
}
{ // transferencia (Ana): 15/12, Mercantil también la paga → "🏦 Transf Mercantil"
  const { ctx, pedidos } = cargar();
  ctx.avisarComprobanteNtfy_({ id: 'MOV-78', nombre: 'BEXO Ana', monto: 100000, driveId: 'DRV2', hora: '14:00' }, 0.59);
  const c = JSON.parse(pedidos[0].o.payload);
  ver('transferencia: "✅ Binance", "🏦 Transf Mercantil" y Ok fino',
      JSON.stringify(c.actions.map(a => a.label)) === '["✅ Binance","🏦 Transf Mercantil","💬 Ok fino"]' &&
      /p2p=pm&id=MOV-78&k=/.test(c.actions[1].url), c.actions.map(a => a.label));
  ver('Mercantil paga PM y cuentas de 20 dígitos; una cuenta rara, no',
      ctx.pagaMercantil_({ tipo: 'PM', numero: '04141234567' }) && ctx.pagaMercantil_({ tipo: 'TRANSF', numero: '01020000000000001234' }) &&
      !ctx.pagaMercantil_({ tipo: 'TRANSF', numero: '0102000000' }) && !ctx.pagaMercantil_(null));
}
{ // botón "📲 Mercantil" y los datos que pide el teléfono
  const pm = (nombre, moneda) => {
    const r = cargar();
    r.props.ORDENES_TOKEN = 'tok';
    r.ctx.hojaMovimientos_ = () => ({});
    r.ctx.filaPorId_ = (sh, i) => i === 'MOV-77' ? { fila: 5, datos: fila(moneda || 'ARS', nombre) } : null;
    r.ctx.tasaNetaActual_ = () => 0.59;
    r.ctx.ContentService = { MimeType: { JSON: 'j' }, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) };
    r.cuerpos = () => r.pedidos.map(p => JSON.parse(p.o.payload));
    return r;
  };
  const r = pm();
  ver('Mercantil: le manda al teléfono solo "mercantil <id>"', r.ctx.pagarPmDesdeNtfy_('MOV-77') === 'ok' &&
      r.cuerpos().filter(c => /-cmd$/.test(c.topic)).map(c => c.message).join() === 'mercantil MOV-77');
  const av = r.cuerpos().filter(c => !/-cmd$/.test(c.topic))[0];
  ver('Mercantil: avisa monto en Bs y destino, sin datos completos', av && av.title === 'Mercantil · Juan Pérez · 59.000 Bs' &&
      /PM Banesco …4567/.test(av.message) && !/04141234567/.test(JSON.stringify(r.cuerpos())), av && av.title);
  ver('Mercantil: doble toque no arma otro pago', r.ctx.pagarPmDesdeNtfy_('MOV-77') === 'ya estaba' &&
      r.cuerpos().filter(c => /-cmd$/.test(c.topic)).length === 1);
  // 18/12: llegó la tarjeta nueva con otra cuenta (la que mandó el cliente): ahí sí lo manda
  r.ctx.destinoDelCliente_ = () => ({ cuenta: { clave: 'nueva', tipo: 'TRANSF', banco: '0102', numero: '01020000000000008276' }, motivo: 'reciente' });
  ver('Mercantil: otro toque pero a OTRA cuenta → lo manda', r.ctx.pagarPmDesdeNtfy_('MOV-77') === 'ok' &&
      r.cuerpos().filter(c => /-cmd$/.test(c.topic)).length === 2);
  ver('y un tercer toque a esa misma cuenta, no', r.ctx.pagarPmDesdeNtfy_('MOV-77') === 'ya estaba');
  const t = pm('BEXO Ana');
  ver('Mercantil con transferencia: le manda al teléfono "mercantil <id>" y avisa Transf', t.ctx.pagarPmDesdeNtfy_('MOV-77') === 'ok' &&
      t.cuerpos().filter(c => /-cmd$/.test(c.topic)).map(c => c.message).join() === 'mercantil MOV-77' &&
      /Transf Mercantil …9876/.test(JSON.stringify(t.cuerpos())) && !/01050000000000009876/.test(JSON.stringify(t.cuerpos())),
      JSON.stringify(t.cuerpos().map(c => c.message)));
  ver('Mercantil con comprobante en VES: no lo arma', pm('BEXO Juan Pérez', 'VES').ctx.pagarPmDesdeNtfy_('MOV-77') === 'no');
  const d = pm().ctx.datosPagoMovil_({ pagoMovil: 'MOV-77', token: 'tok' });
  ver('datos para el teléfono: teléfono, cédula, banco, Bs y FIN', d.ok && d.telefono === '04141234567' && d.cedula === '12345678' &&
      d.banco === '0134' && d.monto === 59000 && d.fin === 'https://script.google.com/macros/s/X/exec?p2p=fin&id=MOV-77&k=clave123',
      JSON.stringify(d));
  ver('datos sin token: no autorizado', pm().ctx.datosPagoMovil_({ pagoMovil: 'MOV-77', token: 'otro' }).error === 'no autorizado');
  const dt = pm('BEXO Ana').ctx.datosPagoMovil_({ pagoMovil: 'MOV-77', token: 'tok' });
  ver('datos de una transferencia: tipo, cuenta, cédula, titular, Bs y FIN (sin teléfono)', dt.ok && dt.tipo === 'TRANSF' &&
      dt.cuenta === '01050000000000009876' && dt.titular === 'Rosa Diaz' && !dt.telefono && dt.monto === 59000 && /p2p=fin/.test(dt.fin),
      JSON.stringify(dt));
  ver('datos de un Pago Móvil dicen tipo PM', d.tipo === 'PM');
}
function fila(moneda, nombre) { const d = []; d[2] = nombre || 'BEXO Juan Pérez'; d[3] = 100000; d[4] = moneda; d[5] = 'Mercado Pago'; return d; }
function armar(moneda, texto, id, nombre) {
  const r = cargar();
  r.ctx.hojaMovimientos_ = () => ({});
  r.ctx.filaPorId_ = (sh, i) => i === 'MOV-77' ? { fila: 5, datos: fila(moneda, nombre) } : null;
  r.ctx.tasaNetaActual_ = () => 0.59;
  r.ctx.textoAnuncio_ = (monto, nom, cuenta, enc, salt, tasa) => { r.tasaUsada = tasa; r.cuentaUsada = cuenta; r.props.P2P_ULTIMA = JSON.stringify({ apodo: 'CARI7', precio: 1069 }); return texto; };
  r.resultado = r.ctx.armarDesdeNtfy_(id || 'MOV-77');
  const cuerpos = r.pedidos.map(p => JSON.parse(p.o.payload));
  r.cmd = cuerpos.filter(c => /-cmd$/.test(c.topic));
  r.avisos = cuerpos.filter(c => !/-cmd$/.test(c.topic));
  r.porRelay = r.pedidos.every(p => p.url.indexOf('http://vps:8082/ntfy?token=t') === 0);
  return r;
}
{ // el botón
  const r = armar('ARS', 'algo\n' + L + '\n🔁 Reservas: RonalditoP2P 1.069');
  const FIN = 'https://script.google.com/macros/s/X/exec?p2p=fin&id=MOV-77&k=clave123';
  ver('Armar: manda el link al teléfono, con el id y el botón FIN', r.resultado === 'ok' && r.cmd.length === 1 &&
      r.cmd[0].message === L + '&mov=MOV-77&fin=' + encodeURIComponent(FIN) + '&seq=rec-MOV-77', r.cmd[0] && r.cmd[0].message);
  // 21/12: el aviso "Armando" y los del teléfono comparten id: ntfy deja UNA notificación por recorrido
  ver('Armar: el aviso va con el id del recorrido (una sola notificación)', r.avisos[0] && r.avisos[0].sequence_id === 'rec-MOV-77',
      r.avisos[0] && r.avisos[0].sequence_id);
  ver('id del recorrido igual al del teléfono (reparto: "#2" → "-2")', r.ctx.secuenciaRecorrido_('MOV-77', 2) === 'rec-MOV-77-2');
  ver('todo pasa por el relay del VPS', r.porRelay);
  ver('Armar: avisa qué eligió', r.avisos.length === 1 && r.avisos[0].title === 'Armando · CARI7 · 59000 Bs' &&
      /RonalditoP2P/.test(r.avisos[0].message), r.avisos[0] && r.avisos[0].title);
  const otra = r.ctx.armarDesdeNtfy_('MOV-77');
  ver('doble toque: no busca otra vez', otra === 'ya estaba armando' && r.pedidos.filter(p => /-cmd$/.test(JSON.parse(p.o.payload).topic)).length === 1);
  const s = armar('ARS', 'No hay anuncios VES con Pago Movil');
  ver('sin anuncio: avisa y no manda nada al teléfono', s.resultado === 'sin anuncio' && !s.cmd.length && s.avisos[0].priority === 4);
  const v = armar('VES', L);
  ver('comprobante en VES: no arma', v.resultado === 'no ARS' && !v.cmd.length);
  const x = armar('ARS', L, 'NO-EXISTE');
  ver('id inexistente: no arma', x.resultado === 'no encontrado' && !x.cmd.length);
}
{ // método: sale de la cuenta del cliente (17/11: caía en Banco de Venezuela)
  const j = armar('ARS', 'x\n' + L);
  ver('Juan: usa su Pago Móvil Banesco → método PagoMovil', j.cuentaUsada && j.cuentaUsada.clave === 'a' &&
      JSON.stringify(j.ctx.metodosParaCuenta_(j.cuentaUsada)) === '["PagoMovil"]');
  ver('nunca usa tu cuenta de cobro (columna CUENTA)', typeof j.cuentaUsada !== 'string');
  ver('el aviso "Armando" dice a qué cuenta', /→ PM Banesco …4567/.test(j.avisos[0].message), j.avisos[0].message);
  const a2 = armar('ARS', 'x\n' + L, 'MOV-77', 'BEXO Ana');
  ver('Ana: la de siempre (transferencia Mercantil) → método Mercantil', a2.cuentaUsada && a2.cuentaUsada.clave === 'b' &&
      JSON.stringify(a2.ctx.metodosParaCuenta_(a2.cuentaUsada)) === '["Mercantil"]' && /la de siempre/.test(a2.avisos[0].message));
  const z = armar('ARS', 'x\n' + L, 'MOV-77', 'BEXO Nadie');
  ver('sin datos de cuenta: lo avisa', z.cuentaUsada === null && /Sin datos de cuenta/.test(z.avisos[0].message));
}
{ // FIN: lo mismo que Confirmar en la página, con la cuenta usada para armar
  const r = cargar(), llamadas = [];
  r.ctx.hojaMovimientos_ = () => ({});
  r.ctx.filaPorId_ = (sh, i) => i === 'MOV-77' ? { fila: 5, datos: fila('ARS') } : null;
  r.ctx.confirmarPreOrdenWeb = (k, id, monto, clave, texto) => {
    llamadas.push([k, id, monto, clave]);
    if (llamadas.length > 1) throw new Error('Ya estaba confirmada');
    return {};
  };
  ver('FIN confirma con la cuenta del cliente', r.ctx.finDesdeNtfy_('MOV-77') === 'contado' &&
      JSON.stringify(llamadas[0]) === '["clave123","MOV-77",100000,"a"]', JSON.stringify(llamadas[0]));
  const aviso = JSON.parse(r.pedidos[r.pedidos.length - 1].o.payload);
  ver('FIN avisa "Contado"', /^Contado · Juan Pérez · 100.000 ARS/.test(aviso.title), aviso.title);
  ver('segundo FIN: ya estaba', r.ctx.finDesdeNtfy_('MOV-77') === 'ya estaba');
  ver('FIN con id inexistente', r.ctx.finDesdeNtfy_('NO') === 'no encontrado');
}
{ // el relay no responde: último recurso, directo a ntfy.sh
  const r = cargar();
  r.ctx.UrlFetchApp.fetch = (url, o) => { r.pedidos.push({ url, o });
    return { getResponseCode: () => (url.indexOf('http://vps') === 0 ? 502 : 200), getContentText: () => '' }; };
  const ok = r.ctx.avisarNtfy_('t', 'x');
  ver('relay caído: prueba directo a ntfy.sh', ok && r.pedidos.length === 2 && r.pedidos[1].url === 'https://ntfy.sh');
}
{ // cuenta elegida en la página de la pre-orden ("Usar esta", "✅ Binance", "📲 Mercantil")
  const elegir = () => {
    const r = cargar();
    r.props.ORDENES_TOKEN = 'tok';
    r.ctx.hojaMovimientos_ = () => ({});
    r.ctx.filaPorId_ = (sh, i) => i === 'MOV-77' ? { fila: 5, datos: fila('ARS') } : null;
    r.ctx.tasaNetaActual_ = () => 0.59;
    r.ctx.ContentService = { MimeType: { JSON: 'j' }, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) };
    r.guardadas = [];
    r.ctx.guardarCuenta_ = (cli, p, cuando) => { r.guardadas.push([cli, p.clave, cuando]);
      AGENDA.push({ clave: p.clave, tipo: p.tipo, banco: p.banco, numero: p.numero, cedula: p.cedula, titular: p.titular || '',
                    clientes: [cli], veces: 0, msj: new Date(), de: cli });
      return r.ctx.leerAgenda_().filter(c => c.clave === p.clave)[0]; };
    r.cmds = () => r.pedidos.map(p => JSON.parse(p.o.payload)).filter(c => /-cmd$/.test(c.topic)).map(c => c.message);
    return r;
  };
  AGENDA.push({ clave: 'c', tipo: 'PM', banco: '0102', numero: '04249998877', cedula: 'V7654321', titular: 'Maria Perez',
                clientes: ['BEXO Juan Pérez'], veces: 2, msj: new Date(ahora - 40 * 864e5), de: 'BEXO Juan Pérez' });
  const r = elegir();
  ver('sin elegir: la sugerida (mandó ahora) y avisa que hay 1 más', r.ctx.lineaDestino_(r.ctx.destinoDelCliente_('BEXO Juan Pérez', 'MOV-77')) ===
      '→ PM Banesco …4567 · mandó ahora · +1 cuenta', r.ctx.lineaDestino_(r.ctx.destinoDelCliente_('BEXO Juan Pérez', 'MOV-77')));
  const u = r.ctx.elegirCuentaWeb('clave123', 'MOV-77', 'c', '', '');
  ver('Usar esta: guarda la elegida para la operación', u.ok && r.props.CTA_ELEGIDA_MOV_77 === undefined &&
      r.props['CTA_ELEGIDA_MOV-77'] === 'c' && /Elegida: PM Venezuela …8877/.test(u.msg) && !r.cmds().length, u.msg);
  ver('la tarjeta y los botones pasan a usar la elegida',
      r.ctx.lineaDestino_(r.ctx.destinoDelCliente_('BEXO Juan Pérez', 'MOV-77')) === '→ PM Venezuela …8877 · elegida por vos · +1 cuenta',
      r.ctx.lineaDestino_(r.ctx.destinoDelCliente_('BEXO Juan Pérez', 'MOV-77')));
  ver('otra operación del mismo cliente no se toca', r.ctx.destinoDelCliente_('BEXO Juan Pérez', 'MOV-99').cuenta.clave === 'a');
  const d = r.ctx.datosPagoMovil_({ pagoMovil: 'MOV-77', token: 'tok' });
  ver('Mercantil paga a la elegida', d.telefono === '04249998877' && d.cedula === '7654321' && d.banco === '0102', JSON.stringify(d));
  const html = r.ctx.htmlCuentasPend_('BEXO Juan Pérez', 'MOV-77');
  ver('la página la muestra marcada', /value="c" checked/.test(html) && !/value="a" checked/.test(html) &&
      /la que elegiste/.test(html) && /id="abin"/.test(html) && /id="amer"/.test(html));
  const m = r.ctx.elegirCuentaWeb('clave123', 'MOV-77', 'c', '', 'mercantil');
  ver('📲 Mercantil desde la página: elige y manda "mercantil <id>"', m.ok && /Pagando por Mercantil/.test(m.msg) &&
      r.cmds().join() === 'mercantil MOV-77', m.msg);
  const t = r.ctx.elegirCuentaWeb('clave123', 'MOV-77', '', 'Banesco 0134 04141112233 V9876543 Pedro Gil', 'mercantil');
  ver('datos pegados sin formato: se guardan en la Agenda y quedan elegidos', t.ok && r.guardadas.length === 1 &&
      r.guardadas[0][0] === 'BEXO Juan Pérez' && r.guardadas[0][1] === 'PM:04141112233' &&
      r.props['CTA_ELEGIDA_MOV-77'] === 'PM:04141112233' && /guardada en la Agenda/.test(t.msg) && /value="PM:04141112233" checked/.test(t.html),
      t.msg + ' | ' + JSON.stringify(r.guardadas));
  ver('datos pegados que no se entienden: avisa qué falta', /falta teléfono o cuenta/.test(r.ctx.elegirCuentaWeb('clave123', 'MOV-77', '', 'hola', '').msg));
  ver('Mercantil con una transferencia elegida: ahora la paga (15/12)', r.ctx.elegirCuentaWeb('clave123', 'MOV-77', 'b', '', 'mercantil').ok);
  ver('sin clave de la página: no autorizado', (() => { try { r.ctx.elegirCuentaWeb('x', 'MOV-77', 'c', '', ''); } catch (e) { return /No autorizado/.test(e.message); } })());
  // 15/12: el botón de Mercantil de la página dice PM o Transf según la marcada, y cada cuenta tiene "eliminar"
  const h2 = r.ctx.htmlCuentasPend_('BEXO Juan Pérez', 'MOV-77');
  ver('cada cuenta lleva qué dice Mercantil (PM) y un "eliminar"', /data-m="📲 PM Mercantil" value="c"/.test(h2) &&
      (h2.match(/class="del" data-c="/g) || []).length === (h2.match(/name="cta"/g) || []).length);
  AGENDA.push({ clave: 'TR:01020000000000005555', tipo: 'TRANSF', banco: '0102', numero: '01020000000000005555', cedula: 'V21000333',
                titular: 'Lucia Mendez', clientes: ['BEXO Juan Pérez'], veces: 0, msj: new Date(ahora - 50 * 864e5), de: 'BEXO Juan Pérez' });
  ver('una cuenta de transferencia: el botón dice Transf Mercantil',
      /data-m="🏦 Transf Mercantil" value="TR:01020000000000005555"/.test(r.ctx.htmlCuentasPend_('BEXO Juan Pérez', 'MOV-77')));
  const borradas = [];
  r.ctx.eliminarCuentaAgenda_ = (cli, clave) => { borradas.push([cli, clave]); AGENDA.splice(AGENDA.findIndex(c => c.clave === clave), 1); return true; };
  r.props['CTA_ELEGIDA_MOV-77'] = 'c';
  const e = r.ctx.eliminarCuentaWeb('clave123', 'MOV-77', 'c');
  ver('eliminar la elegida: la borra de la Agenda del cliente, la desmarca y redibuja sin ella', e.ok &&
      e.msg === 'Eliminada: PM Venezuela …8877.' && borradas[0].join() === 'BEXO Juan Pérez,c' && !r.props['CTA_ELEGIDA_MOV-77'] &&
      !/value="c"/.test(e.html), e.msg);
  ver('eliminar una que ya no está: avisa', !r.ctx.eliminarCuentaWeb('clave123', 'MOV-77', 'zzz').ok);
  ver('eliminar sin clave de la página: no autorizado', (() => { try { r.ctx.eliminarCuentaWeb('x', 'MOV-77', 'a'); } catch (er) { return /No autorizado/.test(er.message); } })());
  AGENDA.splice(2);
}
{ // 16/12: la pre-orden en ARS ya no va por WhatsApp; llega la tarjeta (tocándola se abre la página)
  const { ctx, pedidos } = cargar();
  const FechaGs = vm.runInContext('Date', ctx), wa = [], celdas = {};
  const fila = []; fila[ctx.C.ESTADO - 1] = ctx.E_LEID; fila[ctx.C.MONEDA - 1] = 'ARS'; fila[ctx.C.MONTO - 1] = 21400;
  fila[ctx.C.ID - 1] = 'MOV-90'; fila[ctx.C.NOMBRE - 1] = 'BEXO Juan Pérez'; fila[ctx.C.RECIBIDO - 1] = new FechaGs(); fila[29] = '';
  const hoja = { getLastRow: () => 2, getLastColumn: () => 40, getRange: (r, c) => ({ getValues: () => [[], fila], setValue: v => { celdas[r + ',' + c] = v; },
                                                                                       getValue: () => celdas[r + ',' + c] || '' }) };
  hoja.getRange = ((g) => (r, c, nr, nc) => nr ? { getValues: () => [[]].concat([fila]) } : g(r, c))(hoja.getRange);
  ctx.hojaMovimientos_ = () => hoja; ctx.colOrden_ = () => 30; ctx.colEncabezado_ = () => 31;
  ctx.preOrdenActiva_ = () => true; ctx.tasaNetaActual_ = () => 0.56; ctx.SpreadsheetApp = { flush: () => {} };
  ctx.Utilities = { formatDate: () => '21:15' }; ctx.filaPorId_ = () => ({ fila: 2, datos: fila });
  ctx.whatsAppConfirmado_ = t => { wa.push(t); return true; };
  ctx.COL_TASA_VES = 'Tasa'; ctx.COL_ARS_VES = 'ARS'; ctx.esCuentaVe_ = () => false;
  ctx.marcarEnviada_ = id => { celdas['2,30'] = 'ENVIADA ' + id; };
  ctx.mensajePreOrden_ = () => { throw new Error('no tendría que armar el mensaje de WhatsApp'); };
  ctx.enviarPreOrdenes(true);
  const c = pedidos.map(p => JSON.parse(p.o.payload)).filter(x => / ARS /.test(x.title || ''))[0];
  ver('pre-orden: solo la tarjeta, nada por WhatsApp', wa.length === 0 && c && /p2p=pre&mov=MOV-90/.test(c.click), JSON.stringify(wa));
  ver('Bs arriba a la centena: 21.400 × 0,56 = 11.984 → 12.000', c && / → 12\.000 Bs$/.test(c.title), c && c.title);
  ver('queda ENVIADA', /^ENVIADA/.test(celdas['2,30'] || ''), celdas['2,30']);
}
{ // reenviar la tarjeta desde el teléfono (telefono/reenviar_tarjeta.py)
  const r = cargar();
  r.props.ORDENES_TOKEN = 'tok';
  r.ctx.tasaNetaActual_ = () => 0.59;
  r.ctx.ContentService = { MimeType: { JSON: 'j' }, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) };
  const pend = [{ id: 'MOV-77', nombre: 'BEXO Juan Pérez', monto: 50000, driveId: 'D', hora: '12:40' },
                { id: 'MOV-76', nombre: 'BEXO Juan Pérez', monto: 30000, driveId: 'E', hora: '12:39' }];
  r.ctx.ultimosComprobantesArs_ = (solo, k) => solo ? pend.slice(0, k || 1) : [];
  const x = r.ctx.reenviarTarjetaWeb_({ reenviarTarjeta: true, token: 'tok' });
  const c = JSON.parse(r.pedidos[0].o.payload);
  ver('reenviar: manda la tarjeta de verdad con la página al tocar', x.ok && x.msg === 'Tarjeta reenviada: Juan Pérez · 50.000 ARS · 12:40' &&
      /p2p=pre&mov=MOV-77/.test(c.click) && c.tags[0] === 'moneybag', x.msg);
  r.pedidos.length = 0;
  const y = r.ctx.reenviarTarjetaWeb_({ reenviarTarjeta: true, token: 'tok', cuantas: 2 });
  const ids = r.pedidos.map(p => (JSON.parse(p.o.payload).click || '').match(/mov=(MOV-\d+)/)[1]);
  ver('reenviar 2: las dos, la más vieja primero', y.ok && ids.join() === 'MOV-76,MOV-77' &&
      y.msg === 'Tarjetas reenviadas:\nJuan Pérez · 30.000 ARS · 12:39\nJuan Pérez · 50.000 ARS · 12:40', y.msg + ' ' + ids);
  ver('reenviar sin token: no autorizado', r.ctx.reenviarTarjetaWeb_({ reenviarTarjeta: true, token: 'no' }).error === 'no autorizado');
}
{ // 20/12 (4 tarjetas por 2 comprobantes): la tarjeta reenviada del mismo comprobante reemplaza a la anterior
  const { ctx, pedidos } = cargar();
  ctx.avisarComprobanteNtfy_({ id: 'MOV-90', nombre: 'BEXO Nadie', monto: 70000, hora: '12:00' }, 0.585);
  ctx.avisarComprobanteNtfy_({ id: 'MOV-90', nombre: 'BEXO Nadie', monto: 70000, hora: '12:00' }, 0.585);
  ctx.avisarComprobanteNtfy_({ id: 'MOV-91', nombre: 'BEXO Nadie', monto: 70000, hora: '12:01' }, 0.585);
  const s = pedidos.map(p => JSON.parse(p.o.payload).sequence_id);
  ver('reenviada: misma secuencia (ntfy la reemplaza); otro comprobante, otra', s[0] === 'comp-MOV-90' && s[1] === s[0] && s[2] === 'comp-MOV-91', s.join());
}
{ // 21/12: "✅ Binance" después de "Saltar" en la página: no vuelve al que saltaste
  const { ctx, props } = cargar();
  let args = null;
  ctx.filaPorId_ = () => ({ fila: 2, datos: Object.assign([], { [ctx.C.NOMBRE - 1]: 'BEXO Ana', [ctx.C.MONTO - 1]: 100000, [ctx.C.MONEDA - 1]: 'ARS' }) });
  ctx.hojaMovimientos_ = () => ({});
  ctx.repartoDe_ = () => null;
  ctx.tasaNetaActual_ = () => 0.59;
  ctx.textoAnuncio_ = (...a) => { args = a; return 'sin anuncio'; };
  props['SALTADOS_MOV-55'] = JSON.stringify(['Pepe']);
  ctx.armarDesdeNtfy_('MOV-55');
  ver('arma sin el que saltaste en la página', args && JSON.stringify(args[4]) === '["Pepe"]', JSON.stringify(args && args[4]));
}
{ // 21/12: cada comprobante usa la tasa de cuando llegó, aunque la tasa neta cambie después
  const r = cargar();
  let actual = 0.570;
  r.ctx.tasaNetaActual_ = () => actual;
  const t1 = r.ctx.tasaComprobante_('MOV-90');
  actual = 0.565;
  ver('tasa del comprobante: la de cuando llegó, aunque la neta cambie', t1 === 0.570 && r.ctx.tasaComprobante_('MOV-90') === 0.570 &&
      r.ctx.tasaComprobante_('MOV-91') === 0.565, r.props.TASAS_COMP);
  ver('Mercantil paga con esa misma tasa', r.ctx.montoBsPm_(120000, 'MOV-90') === 68400, r.ctx.montoBsPm_(120000, 'MOV-90'));
  const viejo = JSON.parse(r.props.TASAS_COMP); viejo['MOV-1'] = [0.5, Date.now() - 5 * 86400000];
  r.props.TASAS_COMP = JSON.stringify(viejo);
  r.ctx.tasaComprobante_('MOV-92');
  ver('las de más de 4 días se borran', !JSON.parse(r.props.TASAS_COMP)['MOV-1'], r.props.TASAS_COMP);
  const a = armar('ARS', 'algo\nhttps://c2c.binance.com/es-LA/adv?code=1295&monto=59000&pago=PagoMovil');
  ver('✅ Binance arma con la tasa del comprobante', a.tasaUsada === 0.59, a.tasaUsada);
}
{ // 23/12: el teléfono pide los datos de la cuenta para copiarlos al portapapeles (doPost {datosCuenta})
  const r = cargar();
  r.props.ORDENES_TOKEN = 'tok';
  r.ctx.ContentService = { MimeType: { JSON: 'j' }, createTextOutput: t => ({ setMimeType: () => JSON.parse(t) }) };
  r.ctx.parteReparto_ = (id, n) => id === 'MOV-7' && n === 2 ? { cuenta: { tipo: 'TRANSF', banco: '0102', numero: '01020000000000004444', cedula: 'V30000001', titular: 'Ana Gil' } } : null;
  const d = r.ctx.datosCuentaWeb_({ datosCuenta: 'MOV-7#2', token: 'tok' });
  ver('datos de la cuenta del pago 2, en líneas con el nombre', d.ok && /01020000000000004444/.test(d.texto) && /Ana Gil/.test(d.texto), JSON.stringify(d));
  ver('sin token: no autorizado', r.ctx.datosCuentaWeb_({ datosCuenta: 'MOV-7#2', token: 'x' }).error === 'no autorizado');
}
console.log(bien + ' de ' + n + ' bien');
process.exit(bien === n ? 0 : 1);
