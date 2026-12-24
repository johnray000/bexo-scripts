// Prueba sin Google el intake en vivo (apps-script/23_IntakeVivo.gs): hoja Intake, estado de cada chat,
// borradores en ntfy, botón "📤 Enviar" (un solo uso) y "💬 Ok fino" (una vez por operación).
//   node pruebas/probar_intake_vivo_appscript.js   (desde la raíz del repo)
const fs = require('fs'), vm = require('vm');
let bien = 0, n = 0;
function ver(nombre, ok, detalle) { n++; bien += ok ? 1 : 0; console.log((ok ? 'BIEN ' : 'MAL  ') + nombre + (detalle ? ' · ' + detalle : '')); }

function cargar(modo) {
  const props = { NTFY_TOPIC: 'bexo-prueba', RELAY_URL: 'http://vps:8082', RELAY_TOKEN: 't', P2P_CLAVE: 'k1',
                  WEBAPP_URL: 'https://script.google.com/macros/s/X/exec', MI_TELEFONO: '5491100000000', TASA_BCV: '900' };
  if (modo) props.INTAKE_MODO = modo;
  const cache = {}, hojas = {}, ntfy = [], waha = [], activadores = [];
  const hoja = nombre => hojas[nombre] || (hojas[nombre] = {
    filas: [], appendRow(r) { this.filas.push(r); }, getRange: () => ({ setFontWeight() { return this; } }), setFrozenRows() {},
    getDataRange() { return { getValues: () => this.filas }; },
    getLastColumn() { return Math.max(1, ...this.filas.map(f => f.length)); }, getLastRow() { return this.filas.length; } });
  hoja('Directorio').filas.push(['Teléfono', 'Nombre'], ['5491155550001', 'BEXO Ana'], ['5491155550002', 'BEXO Juan Pérez']);
  hoja('Movimientos');
  const ctx = {
    console, Logger: { log: () => {} }, Session: { getScriptTimeZone: () => 'America/Montevideo' },
    PropertiesService: { getScriptProperties: () => ({ getProperties: () => props, getProperty: k => props[k] || null,
      setProperty: (k, v) => { props[k] = v; } }) },
    CacheService: { getScriptCache: () => ({ get: k => (k in cache ? cache[k] : null), put: (k, v) => { cache[k] = v; }, remove: k => { delete cache[k]; } }) },
    SpreadsheetApp: { getActiveSpreadsheet: () => ({ getSheetByName: k => hojas[k] || null, insertSheet: hoja }) },
    UrlFetchApp: { fetch: (url, o) => {
      if (/ntfy/.test(url)) ntfy.push(JSON.parse(o.payload));
      else if (/sendText/.test(url)) waha.push(JSON.parse(o.payload));
      return { getResponseCode: () => (/dolarapi|yadio/.test(url) ? 503 : 200), getContentText: () => '{}' };
    } },
    Utilities: { sleep: () => {}, formatDate: () => '15', getUuid: () => 'u' },
    ContentService: { createTextOutput: t => ({ texto: t }) },
    ScriptApp: { getService: () => ({ getUrl: () => 'https://x' }), getProjectTriggers: () => activadores.slice(),
      deleteTrigger: t => activadores.splice(activadores.indexOf(t), 1),
      newTrigger: f => ({ timeBased: () => ({ after: ms => ({ create: () => activadores.push({ getHandlerFunction: () => f, ms }) }),
        onWeekDay: d => ({ atHour: h => ({ create: () => activadores.push({ getHandlerFunction: () => f, semanal: d + ' ' + h }) }) }) }) }),
      WeekDay: { MONDAY: 'MONDAY' } },
    logError_: (a, b) => console.log('logError_', a, b)
  };
  vm.createContext(ctx);
  ctx.propsBot_ = () => ctx.PropertiesService.getScriptProperties();   // 26_EstadoBot.gs: en las pruebas, el estado va a las mismas Propiedades falsas
  for (const f of ['0_Config', '1_Identidad', '4_LeerComprobantes', '9_P2P', '11_PreOrden', '21_Ntfy', '22_Intake', '23_IntakeVivo'])
    vm.runInContext(fs.readFileSync('apps-script/' + f + '.gs', 'utf8'), ctx);
  ctx.limpiarPropiedadesSiToca_ = () => {};   // 6_Mantenimiento.gs
  ctx.revisarOperacionesDe_ = () => 0;   // 24_Reparto.gs: se prueba en probar_reparto_appscript.js
  // sendWhatsAppMessage_ de 3_Operativa (el archivo entero necesita más de Google)
  const op = fs.readFileSync('apps-script/3_Operativa.gs', 'utf8');
  vm.runInContext('var WAHA_URL = "http://waha"; var WAHA_API_KEY = "w";\n' + op.match(/function sendWhatsAppMessage_[\s\S]*?\n}\n/)[0], ctx);
  ctx.tasaNetaActual_ = () => 0.52;
  vm.runInContext("var BUFFER_SHEET = 'Buffer'; var WINDOW_SEC = 60;", ctx);
  ctx.cuentasParaCobrar_ = () => ['APJ', 'NJ'];
  ctx.hojaMovimientos_ = () => hojas.Movimientos;   // sin mapear columnas: la prueba usa el orden por defecto
  return { ctx, hojas, ntfy, waha, props, activadores, hoja };
}
const tuyo = (tel, body, extra) => Object.assign({ fromMe: true, body, hasMedia: false,
  _data: { Info: { Chat: tel + '@s.whatsapp.net', Sender: '5491100000000@s.whatsapp.net', IsFromMe: true } } }, extra || {});
const hace = s => new Date(Date.now() - s * 1000);
const urlId = u => decodeURIComponent(u.match(/id=([^&]+)/)[1]);

{ // 1. pide tasa sin saludo previo: borrador con saludo + tasa; Enviar manda los dos; segundo toque no repite
  const { ctx, hojas, ntfy, waha } = cargar();
  const r = ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'Hola buenas tardes\nA cómo la tasa?', false, true, hace(70));
  ver('tanda registrada en Intake', hojas.Intake.filas.length === 2 && hojas.Intake.filas[1][3] === 'cliente');
  ver('sugiere saludo + tasa', JSON.stringify(r.tipos) === '["saludo","tasa"]', JSON.stringify(r.mensajes));
  const b = ntfy[0] || {};
  ver('borrador en ntfy con botón Enviar', b.title === 'Ana' && b.actions && b.actions[0].label === '📤 Enviar' &&
      /\?intake=enviar&id=IK/.test(b.actions[0].url), b.title);
  ver('el borrador muestra lo que se va a mandar', /→ Hola buenas tardes como estás\n→ 0.52/.test(b.message), JSON.stringify(b.message));
  const id = urlId(b.actions[0].url);
  const out = ctx.rutaIntake_({ intake: 'enviar', id, k: 'k1' });
  ver('Enviar manda los 2 mensajes por WAHA al cliente', out.texto === 'enviado' && waha.length === 2 &&
      waha[0].chatId === '5491155550001@c.us' && waha[1].text === '0.52', JSON.stringify(waha.map(w => w.text)));
  ver('segundo toque no manda nada', ctx.rutaIntake_({ intake: 'enviar', id, k: 'k1' }).texto === 'vencida o ya enviada' && waha.length === 2);
}
{ // 2. ya saludaste vos: la tasa sola; alias con mitad y mitad
  const { ctx, ntfy, hojas } = cargar();
  ctx.registrarMensajeTuyo_(tuyo('5491155550002', 'Buenas tardes hermano como estás'));
  ver('tu mensaje queda en Intake como "vos"', hojas.Intake.filas[1][3] === 'vos' && hojas.Intake.filas[1][8] === 'saludo');
  const r = ctx.registrarTandaIntake_('5491155550002', 'BEXO Juan Pérez', 'Me pasas el alias? son 300.000 pesos', false, true, hace(400));
  ver('sin saludo (ya saludaste) y alias mitad y mitad', JSON.stringify(r.tipos) === '["alias"]' &&
      r.mensajes.includes('Envía mitad y mitad') && r.mensajes.includes('John.ray.astro') && r.mensajes.includes('John.ray.naranja'),
      JSON.stringify(r.mensajes));
  ver('igual llega el borrador', ntfy.length === 1);
  ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'A cómo la tasa?', false, true, hace(5 * 3600));
  ver('tanda de hace 5 h (Buffer atrasado): se registra sin borrador', ntfy.length === 1 &&
      hojas.Intake.filas[hojas.Intake.filas.length - 1][7] === '0.52');
}
{ // 3. contestaste vos mientras la tanda esperaba: no hay borrador
  const { ctx, ntfy } = cargar();
  ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'Hola', false, true, hace(4000));
  ctx.registrarMensajeTuyo_(tuyo('5491155550001', '0.52'));
  ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'A cómo la tasa?', false, true, hace(90));
  ver('sin borrador si ya contestaste', ntfy.length === 0, ntfy.length + ' borradores');
}
{ // 4. foto, no cliente, solo saludo, modo registro y apagado
  const { ctx, ntfy, hojas } = cargar();
  ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', '[Mensaje sin texto]', true, true, hace(70));
  ver('la foto no genera borrador (lo hace la tarjeta)', ntfy.length === 0);
  ctx.registrarTandaIntake_('5491199999999', 'Amigo', 'Hola a cómo la tasa', false, false, hace(70));
  ver('no cliente: ni hoja ni ntfy', hojas.Intake.filas.length === 2 && ntfy.length === 0);
  ctx.registrarTandaIntake_('5491155550002', 'BEXO Juan Pérez', 'Hola buenas', false, true, hace(70));
  ver('solo saludo: queda registrado, sin borrador', ntfy.length === 0 && hojas.Intake.filas.length === 3);
  ctx.registrarMensajeTuyo_(tuyo('5491199999999', 'hola'));
  ver('tus mensajes a quien no es cliente no se registran', hojas.Intake.filas.length === 3);
  const reg = cargar('registro');
  reg.ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'A cómo la tasa?', false, true, hace(70));
  ver('modo registro: hoja sí, ntfy no', reg.hojas.Intake.filas.length === 2 && reg.ntfy.length === 0);
  const ap = cargar('apagado');
  ap.ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'A cómo la tasa?', false, true, hace(70));
  ver('modo apagado: nada', !ap.hojas.Intake && ap.ntfy.length === 0);
}
{ // 5. "Ok fino" de la tarjeta: una vez por operación; tu "Listo" cierra y vuelve a habilitar
  const { ctx, hojas, waha } = cargar();
  const fila = []; fila[ctx.C.ID - 1] = 'MOV-1'; fila[ctx.C.TELEFONO - 1] = '5491155550002';
  hojas.Movimientos.filas.push(ctx.ENCABEZADOS, fila);
  ver('Ok fino se manda', ctx.rutaIntake_({ intake: 'okfino', id: 'MOV-1' }).texto === 'enviado' &&
      waha[0].text === 'Ok fino te aviso apenas tenga el capturé');
  ver('no se repite en la misma operación', ctx.rutaIntake_({ intake: 'okfino', id: 'MOV-1' }).texto === 'ya estaba dicho' && waha.length === 1);
  ctx.registrarMensajeTuyo_(tuyo('5491155550002', 'Listo, un abrazo! 🙌🏼'));
  ver('después de tu despedida se puede de nuevo', ctx.rutaIntake_({ intake: 'okfino', id: 'MOV-1' }).texto === 'enviado' && waha.length === 2);
  ver('Pedir cuenta con Ok fino ya dicho: solo la pregunta', ctx.rutaIntake_({ intake: 'cuenta', id: 'MOV-1' }).texto === 'enviado' &&
      waha.length === 3 && waha[2].text === 'Confírmame a qué cuenta', JSON.stringify(waha.map(w => w.text)));
  ver('Pedir cuenta no se repite', ctx.rutaIntake_({ intake: 'cuenta', id: 'MOV-1' }).texto === 'ya estaba dicho' && waha.length === 3);
  ver('id desconocido', ctx.rutaIntake_({ intake: 'okfino', id: 'MOV-9' }).texto === 'no encontrado');
}
{ // 6. datos en ntfy tapados; tu número no cuenta como chat
  const { ctx } = cargar();
  ver('números largos tapados en ntfy', ctx.textoCortoIntake_('Banesco 0412-555-0101 cédula 12.345.678') === 'Banesco ••• cédula •••',
      ctx.textoCortoIntake_('Banesco 0412-555-0101 cédula 12.345.678'));
  ver('el chat de tu mensaje es el cliente, no vos', ctx.telefonoChat_(tuyo('5491155550001', 'x')) === '5491155550001');
}
{ // 7. activador de una sola vez (no processBuffer): evalúa tandas cerradas una vez, se reagenda si hay abiertas
  const { ctx, hojas, ntfy, activadores, hoja } = cargar();
  ctx.agendarIntake_(); ctx.agendarIntake_();
  ver('con varios mensajes se agenda un solo activador a 75 s', activadores.length === 1 && activadores[0].ms === 75000);
  const b = hoja('Buffer');
  b.filas.push(['Teléfono', 'Nombre', 'Mensajes', 'Última', 'Int', 'Pri', 'Img', 'Cliente', 'Drive'],
    ['5491155550001', 'BEXO Ana', 'Hola corazón\nMe dices la tasa por favor', hace(80), '', '', false, true, ''],
    ['5491155550002', 'BEXO Juan Pérez', 'Me pasas el alias', hace(20), '', '', false, true, ''],
    ['5491155550001', 'BEXO Ana', 'A cómo está?', hace(5 * 3600), '', '', false, true, ''],
    ['5491199999999', 'Amigo', 'Hola a cómo la tasa', hace(80), '', '', false, false, '']);
  ctx.intakePorMensaje();
  const filas = (hojas.Intake || { filas: [] }).filas;
  ver('evalúa solo la tanda cerrada del cliente (no la abierta, la vieja ni el no cliente)', filas.length === 2 &&
      filas[1][2] === 'BEXO Ana' && ntfy.length === 1, filas.length + ' filas · ' + ntfy.length + ' borradores');
  const deUnaVez = activadores.filter(a => a.ms);
  ver('se borró y se reagendó para cuando cierre la abierta', deUnaVez.length === 1 && deUnaVez[0].ms <= 60000 && deUnaVez[0].ms >= 50000,
      deUnaVez.map(a => a.ms).join());
  ctx.intakePorMensaje();
  const semanal = activadores.filter(a => a.getHandlerFunction() === 'resumenIntake');
  ver('el resumen semanal se instala solo, una vez (lunes 9 h)', semanal.length === 1 && semanal[0].semanal === 'MONDAY 9', JSON.stringify(semanal));
  ver('la misma tanda no se evalúa dos veces', hojas.Intake.filas.length === 2 && ntfy.length === 1);
}
{ // 8. cuánto acierta: sugerido vs lo que contestaste en 30 min
  const { ctx } = cargar();
  const H = ['Fecha', 'Teléfono', 'Nombre', 'Quién', 'Texto', 'Foto', 'Intenciones', 'Sugerido', 'Tipos', 'A mano'];
  const f = (hm, tel, q, tipos, mano) => ['26/11/2026 ' + hm, tel, 'x', q, '', false, '', '', tipos, mano || ''];
  const filas = [H,
    f('10:00:00', '1', 'cliente', 'saludo tasa'), f('10:02:00', '1', 'vos', 'saludo'), f('10:03:00', '1', 'vos', 'tasa'),
    f('11:00:00', '2', 'cliente', 'calculo'), f('11:05:00', '2', 'vos', 'otro'),
    f('12:00:00', '3', 'cliente', '', 'otra ruta'), f('12:01:00', '3', 'vos', 'saludo'),
    f('13:00:00', '4', 'cliente', 'alias')];
  const r = ctx.medirIntake_(filas, 7, new Date(2026, 10, 26, 18).getTime());
  ver('mide aciertos, faltas y sobras', r.tandas === 4 && r.vos === 4 && r.tipos.saludo.ok === 1 && r.tipos.tasa.ok === 1 &&
      r.tipos.calculo.sobro === 1 && r.tipos.saludo.falto === 1 && r.sinRespuesta === 1 && r.aMano['otra ruta'] === 1, JSON.stringify(r));
  const sinVos = ctx.textoMedicionIntake_(ctx.medirIntake_([H, f('10:00:00', '1', 'cliente', 'tasa')], 7, new Date(2026, 10, 26, 18).getTime()), 7);
  ver('sin tus mensajes avisa cómo arreglarlo', /No llegan tus mensajes/.test(sinVos), sinVos);
  ver('lee la fecha como la muestra la hoja', ctx.fechaIntake_('26/11/2026 8:21:11') === new Date(2026, 10, 26, 8, 21, 11).getTime());
}
{ // 8. activador colgado (26/11: disparó contra una versión sin intakePorMensaje y bloqueó 3 horas)
  const { ctx, activadores, props } = cargar();
  ctx.agendarIntake_();
  ver('agenda y anota la hora', activadores.length === 1 && Number(props.IK_AGENDADO) > 0);
  ctx.agendarIntake_();
  ver('uno reciente: no agenda otro', activadores.length === 1);
  props.IK_AGENDADO = String(Date.now() - 20 * 60e3);
  ctx.agendarIntake_();
  ver('uno de hace 20 min está colgado: lo cambia por uno nuevo', activadores.length === 1 &&
      Date.now() - Number(props.IK_AGENDADO) < 5000);
}
{ // 9. Dayana 26/11: un capture tuyo NO cierra (varios captures, falta plata, dividido), pero un cálculo nuevo igual sale
  const { ctx, ntfy } = cargar();
  ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', '[Mensaje sin texto]', true, true, hace(4000));
  ctx.registrarMensajeTuyo_(tuyo('5491155550001', '', { hasMedia: true }));
  ver('tu capture no cierra la operación', !!ctx.estadoChat_('5491155550001').foto);
  const r = ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'Me dices porfa cuanto es 20 usd en pesos', false, true, hace(-2));
  ver('con la operación abierta, una pregunta de cálculo igual da el cálculo (no "Ok fino")', JSON.stringify(r.tipos) === '["calculo"]' &&
      ntfy.length === 1, JSON.stringify(r.mensajes));
}
{ // 10. tus despedidas cierran la operación
  const { ctx } = cargar();
  for (const [frase, esperado] of [['Listo que estes muy bien! 👍🏻', 'cierre'], ['Quedó Listo, saludos! 👋🏻', 'cierre'],
                                   ['Listo, un abrazo! 🙌🏼', 'cierre'], ['listo un abrazo', 'cierre'], ['LISTO QUE ESTÉS MUY BIEN', 'cierre'],
                                   ['Listo mí pana 👍🏼', 'cierre'], ['Listo, un abrazo! 🙌🏼 y mañana te paso lo otro', 'cierre'],
                                   ['Listo', 'otro'], ['listo, ahí te mando la cuenta', 'otro'], ['saludos a tu mamá', 'otro'],
                                   ['Falta otra, ya te la paso', 'falta'],
                                   ['Ok fino te aviso apenas tenga el capturé', 'en_proceso'], ['Ya te digo', 'otro']])
    ver('"' + frase + '" → ' + esperado, ctx.tipoTuyo_(frase, false) === esperado, ctx.tipoTuyo_(frase, false));
  ctx.guardarEstadoChat_('5491155550001', { enProceso: Date.now(), foto: Date.now() });
  ctx.registrarMensajeTuyo_(tuyo('5491155550001', 'Quedó Listo, saludos! 👋🏻'));
  ver('después de la despedida, la operación quedó cerrada', !ctx.estadoChat_('5491155550001').enProceso);
  ctx.guardarEstadoChat_('5491155550002', { enProceso: Date.now(), foto: Date.now() });
  ctx.cerrarOperacionIntake_('+54 9 11 5555-0002');
  ver('FIN cierra la operación', !ctx.estadoChat_('5491155550002').enProceso && !ctx.estadoChat_('5491155550002').foto);
}
{ // 11. capture + 1 h de silencio cierra; un "Falta…" lo mantiene abierto; una operación nueva no se cierra con el capture viejo
  const { ctx, props } = cargar();
  const T = '5491155550001', ahora = Date.now(), min = 60e3, poner = e => { props['IK_' + T] = JSON.stringify(e); };
  poner({ enProceso: ahora - 90 * min, ultCaptura: ahora - 70 * min });
  ver('capture hace 70 min sin nada más: cerrada', !ctx.estadoChat_(T).enProceso);
  poner({ enProceso: ahora - 90 * min, ultCaptura: ahora - 20 * min });
  ver('capture hace 20 min: sigue abierta (puede venir otro)', !!ctx.estadoChat_(T).enProceso);
  poner({ enProceso: ahora - 200 * min, ultCaptura: ahora - 150 * min, ultFalta: ahora - 140 * min });
  ver('capture y después "Falta…": sigue abierta', !!ctx.estadoChat_(T).enProceso);
  poner({ enProceso: ahora - 5 * min, foto: ahora - 6 * min, ultCaptura: ahora - 300 * min });
  ver('operación nueva: el capture de la anterior no la cierra', !!ctx.estadoChat_(T).enProceso);
  ctx.guardarEstadoChat_(T, { enProceso: ahora - 30 * min });
  ctx.registrarMensajeTuyo_(tuyo(T, '', { hasMedia: true }));
  ver('tu capture queda anotado', Math.abs(JSON.parse(props['IK_' + T]).ultCaptura - Date.now()) < 5000);
}
{ // 12. cotización con la tasa del cliente (Barbara 2/12: "Tendrás para enviar 40$ a 1000bs?")
  const { ctx, hojas, ntfy } = cargar();
  ctx.tasaNetaActual_ = () => 0.58;
  const r = ctx.registrarTandaIntake_('5491155550001', 'BEXO Ana', 'Hola John cómo estás?? Tendrás para enviar 40$ a 1000bs?', false, true, hace(70));
  ver('saludo + disponible + 69.000 pesos', JSON.stringify(r.mensajes) === '["Hola buenas tardes como estás","Si tengo disponibilidad","69.000 pesos"]', JSON.stringify(r.mensajes));
  const b = ntfy[0] || {};
  ver('el borrador muestra la cuenta que hizo', /🧮 40 \$ × 1\.000 \(tasa del cliente\) = 40\.000 Bs → 69\.000 pesos/.test(b.message), JSON.stringify(b.message));
  ver('la cuenta queda en la columna Cuenta', /69\.000 pesos/.test(hojas.Intake.filas[1][10] || ''), hojas.Intake.filas[1][10]);
  ctx.registrarTandaIntake_('5491155550002', 'BEXO Juan Pérez', 'Necesito enviar 40$ a 100', false, true, hace(70));
  const b2 = ntfy[1] || {};
  ver('tasa rara: llega "revisar" sin botón Enviar y sin número', / · revisar$/.test(b2.title) && !(b2.actions || []).length &&
      /tasa del cliente rara/.test(b2.message) && !/pesos\n|→/.test(b2.message), JSON.stringify(b2));
}
{ // 13. la lista semanal: cálculos que el bot no hizo o hizo distinto
  const { ctx } = cargar();
  const H = ['Fecha', 'Teléfono', 'Nombre', 'Quién', 'Texto', 'Foto', 'Intenciones', 'Sugerido', 'Tipos', 'A mano', 'Cuenta'];
  const f = (hm, tel, q, texto, sug, tipos) => ['2/12/2026 ' + hm, tel, 'x', q, texto, false, '', sug || '', tipos, '', ''];
  const filas = [H,
    f('10:00:00', '1', 'cliente', 'Tendrás para enviar 40$ a 1000bs?', 'Si tengo disponibilidad', 'disponible'), f('10:02:00', '1', 'vos', '69.000 pesos', '', 'calculo'),
    f('11:00:00', '2', 'cliente', 'cuanto es 50$', '80.400 pesos', 'calculo'), f('11:01:00', '2', 'vos', '80.400 pesos', '', 'calculo'),
    f('12:00:00', '3', 'cliente', 'cuanto es 100 mil', '58.000 bs', 'calculo'), f('12:01:00', '3', 'vos', '61.000 bs', '', 'calculo')];
  const r = ctx.medirIntake_(filas, 7, new Date(2026, 11, 2, 18).getTime());
  ver('junta el que faltó y el distinto, no el que coincidió', r.calculos.length === 2 && r.calculos[0].bot === '' && r.calculos[1].bot === '58.000 bs', JSON.stringify(r.calculos));
  const t = ctx.textoMedicionIntake_(r, 7);
  ver('el resumen los lista', /Cálculos que el bot no hizo o hizo distinto \(2\)/.test(t) && /bot: nada · vos: 69\.000 pesos/.test(t), t);
  ver('mismo cálculo con "pesos argentinos" y 0,3 % de diferencia', ctx.mismoCalculoIntake_('307.000 pesos', '307.900 pesos argentinos') && !ctx.mismoCalculoIntake_('307.000 pesos', '307.000 bs'));
}
{ // audio transcripto (✍️): pasa por el mismo armado; la notificación del audio trae la respuesta y "📤 Enviar"
  const { ctx, hojas, ntfy, waha } = cargar();
  vm.runInContext(fs.readFileSync('apps-script/25_NotasDeVoz.gs', 'utf8'), ctx);
  ctx.transcribirAudio_ = () => 'Hola, ¿cómo estás? ¿Me podrías decir cuántos serían en pesos para que me lleguen 20 dólares a Venezuela?';
  ctx.resumirAudio_ = () => '';
  const fila = [new Date(), '5491155550001', 'BEXO Ana', 9, 'false_x@lid_AB', 'drive1', 'PEDIDO', '', ''];
  const escritas = [];
  const sh = { getRange: (f, c) => ({ setValue: v => escritas.push([c, v]), setValues: v => escritas.push([c, v[0]]) }) };
  ctx.procesarFilaAudio_(sh, 2, fila);
  const b = ntfy[ntfy.length - 1] || {};
  ver('audio de cliente: queda LISTO', escritas.some(e => e[1][0] === 'LISTO'));
  ver('audio de cliente: la notificación trae la respuesta', /— Respuesta —/.test(b.message) && /→ 34\.600 pesos/.test(b.message) &&
      /→ Hola buenas tardes como estás/.test(b.message), JSON.stringify(b.message));
  ver('audio de cliente: botón Enviar primero y Escuchar después', b.actions && b.actions[0].label === '📤 Enviar' && b.actions[1].label === '🎧 Escuchar');
  const ik = hojas.Intake.filas[hojas.Intake.filas.length - 1];
  ver('audio en la hoja Intake con 🎙️ y el cálculo', /^🎙️ Hola/.test(ik[4]) && ik[3] === 'cliente' && /\(BCV\)/.test(ik[10]), JSON.stringify(ik));
  const out = ctx.rutaIntake_({ intake: 'enviar', id: urlId(b.actions[0].url), k: 'k1' });
  ver('Enviar manda saludo + la cuenta (en la prueba no hay tasa USDT)', out.texto === 'enviado' && waha.length === 2 && waha[1].text === '34.600 pesos', JSON.stringify(waha.map(w => w.text)));

  const antes = ntfy.length, filasIk = hojas.Intake.filas.length;
  ctx.procesarFilaAudio_(sh, 3, [new Date(), '5492664700000', 'Marcos', 39, 'false_y@lid_CD', 'drive2', 'PEDIDO', '', '']);
  const m = ntfy[ntfy.length - 1];
  ver('audio de alguien que no es cliente: solo la transcripción, sin Enviar ni fila en Intake', ntfy.length === antes + 1 &&
      !/— Respuesta —/.test(m.message) && m.actions.length === 1 && hojas.Intake.filas.length === filasIk);
}
{ // con INTAKE_MODO 'registro': respuesta en la notificación pero sin botón Enviar
  const { ctx } = cargar('registro');
  const r = ctx.respuestaAudioIntake_('5491155550001', 'BEXO Ana', 'cuánto es 100 mil pesos?');
  ver('modo registro: arma la respuesta pero sin id para Enviar', r && r.r.mensajes.length && r.id === null);
  ver('modo apagado: nada', cargar('apagado').ctx.respuestaAudioIntake_('5491155550001', 'BEXO Ana', 'hola') === null);
}
console.log(`${bien} de ${n} bien`);
process.exit(bien === n ? 0 : 1);
