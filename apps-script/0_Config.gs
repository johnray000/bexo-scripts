// ==========================================
// 0_Config.gs — Datos privados del bot (claves, IPs, teléfonos, ids)
// ==========================================
// El código vive en un repo PÚBLICO de GitHub, así que acá no va ningún dato privado.
// Los valores están en: editor → ⚙️ Configuración del proyecto → Propiedades de la secuencia de comandos.
// Para revisar que estén todos: ejecutá revisarConfiguracion() y mirá el registro.
// Acá van SOLO claves y configuración. Lo que el bot va recordando (marcas, memoria de chats) va en la hoja oculta
// Estado_Bot (26_EstadoBot.gs): en el código se usa propsBot_() y la clave decide adónde va.
//
// Este archivo tiene que ir PRIMERO (lo asegura filePushOrder en .clasp.json): los demás usan CONFIG al cargar.

var CONFIG = PropertiesService.getScriptProperties().getProperties();

/** Lista separada por comas en una propiedad → array sin espacios ni vacíos. */
function listaConfig_(clave) {
  return String(CONFIG[clave] || '').split(',').map(function (s) { return s.trim(); }).filter(String);
}

var CONFIG_CLAVES = {
  WAHA_URL: 'URL de WAHA/GOWS en el VPS, sin barra al final (http://IP:8080)',
  WAHA_API_KEY: 'X-Api-Key de WAHA',
  RELAY_URL: 'URL del relay de Binance en el VPS (http://IP:8082)',
  RELAY_TOKEN: 'token del relay (ya estaba cargado de antes)',
  OPENCLAW_URL: 'webhook de OpenClaw en Digital Ocean (http://IP:5000/webhook_orquestador)',
  OPENCLAW_KEY: 'X-Api-Key de OpenClaw',
  DEEPSEEK_KEY: 'clave de DeepSeek para leer comprobantes (ya estaba cargada de antes)',
  MI_TELEFONO: 'tu número, sin + ni espacios',
  ESTADO_TEST_TEL: 'a quién va la prueba de estados',
  BLACKLIST_TELEFONOS: 'números bloqueados en la recepción, separados por coma',
  ESC_IGNORAR_NUMEROS: 'números que el escáner no revisa (familia, amigos), separados por coma',
  REGISTRO_BEXO_ID: 'id de la planilla Registro Bexo (Movs UY)',
  DASH_TOKEN: 'clave de la Brújula P2P del VPS (la crea configurarTableroP2P en 20_DashboardP2P.gs)',
  NTFY_TOPIC: 'tema de ntfy (el contenido de ~/.bexo-ntfy en el teléfono; ver 21_Ntfy.gs)',
  GROQ_KEY: 'clave de Groq para pasar a texto los audios que marcás con ✍️ (console.groq.com → API Keys; ver 25_NotasDeVoz.gs)'
};

/** Ejecutala desde el editor: dice qué propiedades faltan. No cambia nada. */
function revisarConfiguracion() {
  var faltan = Object.keys(CONFIG_CLAVES).filter(function (k) { return !CONFIG[k]; });
  Logger.log(faltan.length ? '❌ Faltan: ' + faltan.map(function (k) { return k + ' (' + CONFIG_CLAVES[k] + ')'; }).join('; ')
                           : '✅ Están todas las propiedades (' + Object.keys(CONFIG_CLAVES).length + ').');
  return faltan;
}

/**
 * Cargar o cambiar una propiedad sin el editor (que con más de 50 queda en solo lectura).
 * 1. En la planilla, creá una hoja llamada CargarClave. 2. En A1 el nombre (por ejemplo GROQ_KEY), en B1 el valor.
 * 3. Ejecutá cargarClaveDesdeHoja. Guarda la propiedad y BORRA la hoja, para que la clave no quede a la vista.
 */
function cargarClaveDesdeHoja() {
  var ss = SpreadsheetApp.getActiveSpreadsheet(), sh = ss.getSheetByName('CargarClave');
  if (!sh) { Logger.log('❌ No hay una hoja llamada CargarClave. Creala con el nombre en A1 y el valor en B1.'); return; }
  var nombre = String(sh.getRange('A1').getValue()).trim().toUpperCase(), valor = String(sh.getRange('B1').getValue()).trim();
  if (!/^[A-Z0-9_]+$/.test(nombre) || !valor) { Logger.log('❌ En A1 va el nombre (letras, números y _) y en B1 el valor. No guardé nada.'); return; }
  PropertiesService.getScriptProperties().setProperty(nombre, valor);
  ss.deleteSheet(sh);
  Logger.log('✅ Guardada ' + nombre + ' (termina en …' + valor.slice(-4) + '). Borré la hoja CargarClave.');
}
