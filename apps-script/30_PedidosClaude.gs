// ==========================================
// 30_PedidosClaude.gs — Claude lee y manda WhatsApp por la planilla, A PEDIDO
// ==========================================
// Claude (desde el chat de Claude Duet) escribe pedidos en la hoja "Claude" de esta planilla y pone una marca en H1.
// No hay activador de fondo: doPost (cada mensaje que entra o sale por el webhook de WAHA, y el chequeo del teléfono
// cada ~15 min) mira solo la celda H1. Si tiene marca, agenda revisarPedidosClaude una vez, a los pocos segundos.
// Sin pedidos no se hace nada más que leer esa celda. Usa WAHA igual que las cotizaciones (WAHA_URL, WAHA_API_KEY,
// sesión default). No toca WAHA ni el VPS: solo le pide cosas.
//
// Columnas de la hoja "Claude":
//   A Pedido   → enviar | leer
//   B Chat     → número sin + (5989…), un chatId (…@c.us) o "yo" (tu MI_TELEFONO)
//   C Texto    → enviar: el mensaje. leer: cuántos mensajes traer (por defecto 20, máximo 50)
//   D Estado   → vacío = pendiente. El script pone: enviado | leído | error
//   E Hora     → cuándo lo hizo
//   F Resultado → enviar: id del mensaje o el error. leer: los mensajes, uno por línea
//   H1         → marca de "hay pedidos" (la pone Claude, la borra el script cuando no queda ninguno)
//
// Para apagarlo del todo: borrá la hoja "Claude" (o vaciá H1). apagarPedidosClaude saca cualquier activador suyo.

var PC_HOJA = 'Claude';
var PC_FILAS_MIRADAS = 60;     // solo mira las últimas filas: la hoja puede crecer sin hacerse lenta
var PC_MAX_POR_VUELTA = 10;    // como mucho 10 pedidos por minuto
var PC_TZ = 'America/Montevideo';

var PC_MARCA = 'H1';
var PC_ESPERA_SEG = 5;

/** Opcional: crea la hoja "Claude" si no existe y saca activadores viejos de esta función. */
function instalarPedidosClaude() {
  var ss = SpreadsheetApp.getActiveSpreadsheet(), sh = ss.getSheetByName(PC_HOJA);
  if (!sh) {
    sh = ss.insertSheet(PC_HOJA);
    sh.appendRow(['Pedido', 'Chat', 'Texto', 'Estado', 'Hora', 'Resultado']);
    sh.getRange('A1:F1').setFontWeight('bold');
    sh.setFrozenRows(1);
  }
  apagarPedidosClaude();
  Logger.log('✅ Listo: la hoja "' + PC_HOJA + '" existe. Corre a pedido, sin activador de fondo.');
}

function apagarPedidosClaude() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'revisarPedidosClaude') ScriptApp.deleteTrigger(t);
  });
}

/** doPost: rapidísimo. Lee H1 de la hoja Claude; si hay marca, agenda una revisión (si no hay una en camino). */
function avisoPedidosClaude_(ss) {
  try {
    var sh = (ss || SpreadsheetApp.getActiveSpreadsheet()).getSheetByName(PC_HOJA);
    if (!sh || !String(sh.getRange(PC_MARCA).getValue()).trim()) return;
    var cache = CacheService.getScriptCache();
    if (cache.get('PC_AGENDADO')) return;   // ya hay una en camino (o recién corrió)
    cache.put('PC_AGENDADO', '1', 120);
    apagarPedidosClaude();   // uno que quedó de hace más de 2 min ya debió correr: se borra y se agenda de nuevo
    ScriptApp.newTrigger('revisarPedidosClaude').timeBased().after(PC_ESPERA_SEG * 1000).create();
  } catch (e) {
    logError_('PEDIDOS_CLAUDE', e.message || e);
  }
}

function revisarPedidosClaude() {
  apagarPedidosClaude();   // el activador de una vez ya corrió (y saca el de cada minuto, si quedó de antes)
  CacheService.getScriptCache().remove('PC_AGENDADO');
  var sh = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(PC_HOJA);
  if (!sh) return;
  var ultima = sh.getLastRow();
  if (ultima < 2) { sh.getRange(PC_MARCA).clearContent(); return; }
  var desde = Math.max(2, ultima - PC_FILAS_MIRADAS + 1);
  var filas = sh.getRange(desde, 1, ultima - desde + 1, 4).getValues();
  var pendientes = [];
  filas.forEach(function (f, i) {
    if (String(f[0]).trim() && String(f[1]).trim() && !String(f[3]).trim()) pendientes.push({ fila: desde + i, f: f });
  });
  if (!pendientes.length) { sh.getRange(PC_MARCA).clearContent(); return; }

  var lock = LockService.getScriptLock();
  if (!lock.tryLock(5000)) return;   // otra vuelta sigue trabajando
  try {
    pendientes.slice(0, PC_MAX_POR_VUELTA).forEach(function (p, n) {
      // Releo el estado: si otra vuelta ya lo hizo, no lo repito
      if (String(sh.getRange(p.fila, 4).getValue()).trim()) return;
      var r;
      try {
        var pedido = String(p.f[0]).trim().toLowerCase(), chat = chatIdClaude_(p.f[1]);
        if (!chat) r = ['error', 'no entiendo el chat "' + p.f[1] + '"'];
        else if (pedido === 'enviar') { if (n) Utilities.sleep(700); r = enviarClaude_(chat, String(p.f[2])); }
        else if (pedido === 'leer') r = leerClaude_(chat, p.f[2]);
        else r = ['error', 'pedido desconocido: usá enviar o leer'];
      } catch (e) {
        r = ['error', String(e.message || e).slice(0, 300)];
      }
      sh.getRange(p.fila, 4, 1, 3).setValues([[r[0], new Date(), r[1]]]);
    });
    // Si quedaron más de PC_MAX_POR_VUELTA, la marca sigue y el próximo aviso los toma
    if (pendientes.length <= PC_MAX_POR_VUELTA) sh.getRange(PC_MARCA).clearContent();
  } finally { lock.releaseLock(); }
}

/** "yo" → MI_TELEFONO; "5989…" → 5989…@c.us; "…@c.us" / "…@lid" se usa tal cual. */
function chatIdClaude_(v) {
  var s = String(v || '').trim();
  if (/^yo$/i.test(s)) s = String(MI_TELEFONO || '');   // 4_LeerComprobantes.gs
  if (s.indexOf('@') > 0) return s;
  var d = s.replace(/\D/g, '');
  return d.length >= 8 ? d + '@c.us' : '';
}

function enviarClaude_(chat, texto) {
  if (!texto.trim()) return ['error', 'texto vacío'];
  var res = UrlFetchApp.fetch(WAHA_URL + '/api/sendText', {   // 3_Operativa.gs
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: { 'X-Api-Key': WAHA_API_KEY },
    payload: JSON.stringify({ session: 'default', chatId: chat, text: texto })
  });
  var c = res.getResponseCode(), cuerpo = res.getContentText();
  if (c < 200 || c >= 300) return ['error', 'WAHA ' + c + ': ' + cuerpo.slice(0, 200)];
  var id = '';
  try { var j = JSON.parse(cuerpo), x = j.id || (j.key || {}).id || ''; id = typeof x === 'object' ? x._serialized || x.id || '' : x; } catch (e) {}
  return ['enviado', id || 'ok'];
}

function leerClaude_(chat, cuantos) {
  var n = Math.min(50, Math.max(1, parseInt(cuantos, 10) || 20));
  var res = UrlFetchApp.fetch(WAHA_URL + '/api/default/chats/' + encodeURIComponent(chat) +
                              '/messages?limit=' + n + '&downloadMedia=false',
                              { headers: { 'X-Api-Key': WAHA_API_KEY }, muteHttpExceptions: true });
  var c = res.getResponseCode();
  if (c !== 200) return ['error', 'WAHA ' + c + ': ' + res.getContentText().slice(0, 200)];
  var ms = JSON.parse(res.getContentText()) || [];
  ms.sort(function (a, b) { return Number(a.timestamp) - Number(b.timestamp); });
  var lineas = ms.map(function (m) {
    var hora = Utilities.formatDate(new Date(Number(m.timestamp) * 1000), PC_TZ, 'dd/MM HH:mm');
    var txt = String(m.body || (m.hasMedia ? '[foto o archivo]' : '[sin texto]')).replace(/\s+/g, ' ').slice(0, 600);
    return hora + ' ' + (m.fromMe ? 'Yo' : 'Contacto') + ': ' + txt;
  });
  return ['leído', lineas.join('\n').slice(0, 45000) || '(sin mensajes)'];
}
